"""跨日期历史回看测试。

质量分析员回看历史数据时，围绕 SnapshotService 及 SnapshotViewSet 的
daily / compare / trend / incident_timeline / rollback 补齐跨日期测试。

场景（以今日为 D）：
- D-2：MP-AIR-001 采样正常（TEMP=25、STATUS=ONLINE），无异常、无事件；
- D-1：TEMP=35 越界产生采样异常，并上报一条 Incident（当日 OPEN）；
- D  ：事件被处理为 RESOLVED，采样恢复正常。

断言 completion_rate / abnormal_count / open_count / resolved_today_count /
overall_status 随日期正确变化；并验证历史快照缓存复用、指标上下限变更不污染历史，
以及“观察员只能读、采集员不能访问报表导出”的权限边界。

采样异常判定口径统一从《业务说明》middle 段读取。
"""
from datetime import datetime, timedelta

from django.utils import timezone
from rest_framework import status

from api.models import (
    DailySnapshot, Incident, IncidentUpdate,
    InspectionRecord, InspectionItemValue,
)
from api.services import snapshot_service
from api.tests.base import ApiTestCase, ServiceTestCase
from api.tests.business_spec import spec_rule


class CrossDateScenarioMixin:
    """构造 D-2 正常 / D-1 异常+事件 / D 处理完成 的三日时间轴。"""

    @classmethod
    def build_cross_date_scenario(cls):
        cls.today = timezone.now().date()
        cls.d_minus_2 = cls.today - timedelta(days=2)
        cls.d_minus_1 = cls.today - timedelta(days=1)
        cls.d_day = cls.today

        # D-2：正常采样（TEMP=25、STATUS=ONLINE）
        cls._make_sample(cls.d_minus_2, temperature=25, status_value='ONLINE', hour=10)

        # D-1：TEMP=35 越界异常 + STATUS 正常，并上报一条事件
        cls._make_sample(cls.d_minus_1, temperature=35, status_value='ONLINE', hour=10)
        cls.incident = Incident.objects.create(
            monitoring_point=cls.monitoring_point_A,
            reporter=cls.field_user,
            title='TEMP 采样越界',
            description='D-1 温度采样值 35 超出上限 30',
            severity='HIGH',
            status=Incident.Status.OPEN,
            incident_time=cls._aware(cls.d_minus_1, 11),
        )

        # D：事件处理完成（RESOLVED），采样恢复正常
        cls._make_sample(cls.d_day, temperature=25, status_value='ONLINE', hour=9)
        resolved_at = cls._aware(cls.d_day, 10)
        IncidentUpdate.objects.create(
            incident=cls.incident,
            operator=cls.field_user,
            old_status=Incident.Status.OPEN,
            new_status=Incident.Status.RESOLVED,
            comment='现场复位并重新校准',
            created_at=resolved_at,
        )
        cls.incident.status = Incident.Status.RESOLVED
        cls.incident.handler = cls.field_user
        cls.incident.resolution = '现场复位并重新校准'
        cls.incident.resolved_time = resolved_at
        cls.incident.save()

    @staticmethod
    def _aware(day, hour):
        return timezone.make_aware(datetime.combine(day, datetime.min.time()).replace(hour=hour))

    @classmethod
    def _make_sample(cls, day, temperature, status_value, hour):
        record = InspectionRecord.objects.create(
            monitoring_point=cls.monitoring_point_A,
            inspector=cls.field_user,
            inspection_time=cls._aware(day, hour),
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=cls.item_temperature,
            numeric_value=temperature,
            is_abnormal=not cls.item_temperature.is_value_normal(temperature),
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=cls.item_status,
            text_value=status_value, is_abnormal=False,
        )
        return record

    def mp_snapshot(self, day):
        """取指定日期 MP-AIR-001 的监测点快照片段。"""
        snapshot = snapshot_service.calculate_daily_snapshot(day, self.monitoring_point_A.id)
        return snapshot['monitoring_point_snapshots'][0]


class SnapshotServiceCrossDateTest(CrossDateScenarioMixin, ServiceTestCase):
    """SnapshotService 跨日期指标变化。业务依据：middle 段快照指标与采样异常。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_cross_date_scenario()

    def test_services_snapshot_d_minus_2_is_all_normal(self):
        # 业务依据：D-2 采样完成且无异常，整体状态 NORMAL
        rule = spec_rule('完成率达到 100 为 NORMAL', position='middle')
        self.assertIn('NORMAL', rule)
        snap = self.mp_snapshot(self.d_minus_2)
        self.assertEqual(snap['inspection']['completion_rate'], 100.0)
        self.assertEqual(snap['inspection']['abnormal_count'], 0)
        self.assertEqual(snap['incidents']['open_count'], 0)
        self.assertEqual(snap['incidents']['resolved_today_count'], 0)
        self.assertEqual(snap['overall_status'], 'NORMAL')

    def test_services_snapshot_d_minus_1_shows_abnormal_and_open_incident(self):
        # 业务依据：D-1 TEMP=35 越界异常，事件当日 OPEN，整体状态 WARNING
        spec_rule('温度 30.1 异常', position='middle')
        rule = spec_rule('存在待处理事件或异常项时为 WARNING', position='middle')
        self.assertIn('WARNING', rule)
        snap = self.mp_snapshot(self.d_minus_1)
        self.assertEqual(snap['inspection']['abnormal_count'], 1)
        self.assertEqual(snap['incidents']['open_count'], 1)
        self.assertEqual(snap['incidents']['resolved_today_count'], 0)
        self.assertEqual(snap['overall_status'], 'WARNING')

    def test_services_snapshot_d_day_incident_resolved_recovers(self):
        # 业务依据：D 日事件处理完成，open_count 归零、resolved_today_count 记 1，恢复 NORMAL
        spec_rule('温度 25 正常', position='middle')
        snap = self.mp_snapshot(self.d_day)
        self.assertEqual(snap['inspection']['abnormal_count'], 0)
        self.assertEqual(snap['incidents']['open_count'], 0)
        self.assertEqual(snap['incidents']['resolved_today_count'], 1)
        self.assertEqual(snap['overall_status'], 'NORMAL')

    def test_services_abnormal_count_changes_across_dates(self):
        # 采样异常数随日期 0 → 1 → 0 变化
        spec_rule('采样异常-数值型', position='middle')
        counts = [self.mp_snapshot(d)['inspection']['abnormal_count']
                  for d in (self.d_minus_2, self.d_minus_1, self.d_day)]
        self.assertEqual(counts, [0, 1, 0])

    def test_services_open_count_changes_across_dates(self):
        # 待处理事件数随日期 0 → 1 → 0 变化
        counts = [self.mp_snapshot(d)['incidents']['open_count']
                  for d in (self.d_minus_2, self.d_minus_1, self.d_day)]
        self.assertEqual(counts, [0, 1, 0])


class SnapshotServiceCacheTest(CrossDateScenarioMixin, ServiceTestCase):
    """历史快照缓存复用与不可污染。业务依据：middle 段【快照缓存-历史冻结】。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_cross_date_scenario()

    def test_services_historical_snapshot_is_written_to_cache(self):
        # 业务依据：历史日期首次计算即写入 DailySnapshot
        spec_rule('快照缓存-历史冻结', position='middle')
        key = str(self.monitoring_point_A.id)
        self.assertFalse(
            DailySnapshot.objects.filter(snapshot_date=self.d_minus_1, monitoring_point_filter_key=key).exists()
        )
        snapshot_service.calculate_daily_snapshot(self.d_minus_1, self.monitoring_point_A.id)
        self.assertEqual(
            DailySnapshot.objects.filter(snapshot_date=self.d_minus_1, monitoring_point_filter_key=key).count(),
            1,
        )

    def test_services_historical_snapshot_reuses_cache(self):
        # 业务依据：再次查询复用缓存结果（snapshot_time 不变、不新增缓存行）
        spec_rule('复用缓存结果', position='middle')
        key = str(self.monitoring_point_A.id)
        first = snapshot_service.calculate_daily_snapshot(self.d_minus_1, self.monitoring_point_A.id)
        second = snapshot_service.calculate_daily_snapshot(self.d_minus_1, self.monitoring_point_A.id)
        self.assertEqual(first['snapshot_time'], second['snapshot_time'])
        self.assertEqual(
            DailySnapshot.objects.filter(snapshot_date=self.d_minus_1, monitoring_point_filter_key=key).count(),
            1,
        )

    def test_services_changing_bounds_does_not_pollute_history(self):
        # 业务依据：缓存生成后修改指标上下限不污染历史回看
        spec_rule('不会污染历史回看数据', position='middle')
        first_full = snapshot_service.calculate_daily_snapshot(self.d_minus_1, self.monitoring_point_A.id)
        before = first_full['monitoring_point_snapshots'][0]
        self.assertEqual(before['inspection']['abnormal_count'], 1)

        # 放宽温度上下限，使 35 落入“正常”区间
        self.item_temperature.min_value = 0
        self.item_temperature.max_value = 100
        self.item_temperature.save()

        after_full = snapshot_service.calculate_daily_snapshot(self.d_minus_1, self.monitoring_point_A.id)
        after = after_full['monitoring_point_snapshots'][0]
        self.assertEqual(after['inspection']['abnormal_count'], 1)
        self.assertEqual(first_full['snapshot_time'], after_full['snapshot_time'])


class SnapshotViewSetCrossDateTest(CrossDateScenarioMixin, ApiTestCase):
    """SnapshotViewSet daily/compare/trend/incident_timeline/rollback 接口跨日期测试。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_cross_date_scenario()

    def _mp_snap_from_response(self, snapshot):
        return snapshot['monitoring_point_snapshots'][0]

    def test_views_observer_daily_reflects_historical_open_incident(self):
        # daily：D-1 历史快照体现异常与待处理事件
        spec_rule('存在待处理事件或异常项时为 WARNING', position='middle')
        self.as_observer()
        resp = self.client.get(
            f'/api/snapshots/daily/?date={self.d_minus_1.isoformat()}&monitoring_point_id={self.monitoring_point_A.id}'
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        snap = self._mp_snap_from_response(resp.data['snapshot'])
        self.assertEqual(snap['inspection']['abnormal_count'], 1)
        self.assertEqual(snap['incidents']['open_count'], 1)
        self.assertEqual(snap['overall_status'], 'WARNING')

    def test_views_observer_daily_with_comparison_shows_open_incident_change(self):
        # daily?with_comparison：D-1 相对 D-2 待处理事件 +1
        rule = spec_rule('change = 新值 - 旧值', position='middle')
        self.assertIn('新值 - 旧值', rule)
        self.as_observer()
        resp = self.client.get(
            f'/api/snapshots/daily/?date={self.d_minus_1.isoformat()}'
            f'&monitoring_point_id={self.monitoring_point_A.id}&with_comparison=true'
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['comparison']['summary']['open_incidents_change'], 1)

    def test_views_observer_compare_d2_vs_d1_open_incident_increases(self):
        # compare：D-2 → D-1 open_incidents 变化 +1
        spec_rule('趋势对比-口径', position='middle')
        self.as_observer()
        resp = self.client.get(
            f'/api/snapshots/compare/?date1={self.d_minus_2.isoformat()}'
            f'&date2={self.d_minus_1.isoformat()}&monitoring_point_id={self.monitoring_point_A.id}'
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['summary']['open_incidents_change'], 1)
        mp_comp = resp.data['monitoring_point_comparisons'][0]
        self.assertEqual(mp_comp['differences']['open_incidents']['change'], 1)

    def test_views_observer_compare_d1_vs_d_open_incident_decreases(self):
        # compare：D-1 → D open_incidents 变化 -1（事件被处理）
        self.as_observer()
        resp = self.client.get(
            f'/api/snapshots/compare/?date1={self.d_minus_1.isoformat()}'
            f'&date2={self.d_day.isoformat()}&monitoring_point_id={self.monitoring_point_A.id}'
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['summary']['open_incidents_change'], -1)

    def test_views_observer_trend_abnormal_count_peaks_on_d_minus_1(self):
        # trend：abnormal_count 序列在 D-1 达到峰值
        spec_rule('趋势对比-口径', position='middle')
        self.as_observer()
        resp = self.client.get(
            f'/api/snapshots/trend/?start_date={self.d_minus_2.isoformat()}'
            f'&end_date={self.d_day.isoformat()}'
            f'&monitoring_point_id={self.monitoring_point_A.id}&metric=abnormal_count'
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        values = [point['value'] for point in resp.data['trend_data']]
        self.assertEqual(len(values), 3)
        self.assertEqual(values[0], 0)
        self.assertGreater(values[1], values[0])
        self.assertGreater(values[1], values[2])

    def test_views_observer_incident_timeline_covers_full_lifecycle(self):
        # incident_timeline：还原上报到解决的全过程
        spec_rule('趋势对比-事件时间线', position='middle')
        self.as_observer()
        resp = self.client.get(f'/api/snapshots/incident-timeline/?incident_id={self.incident.id}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        event_types = [e['event_type'] for e in resp.data['timeline']]
        self.assertIn('CREATED', event_types)
        self.assertIn('STATUS_CHANGED', event_types)
        self.assertIn('RESOLVED', event_types)

    def test_views_observer_rollback_contrasts_history_with_today(self):
        # rollback：回滚到 D-1 并与今日对比，历史待处理、今日已清零
        self.as_observer()
        resp = self.client.get(
            f'/api/snapshots/rollback/?date={self.d_minus_1.isoformat()}'
            f'&monitoring_point_id={self.monitoring_point_A.id}'
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        hist = self._mp_snap_from_response(resp.data['historical_snapshot'])
        current = self._mp_snap_from_response(resp.data['current_snapshot'])
        self.assertEqual(hist['incidents']['open_count'], 1)
        self.assertEqual(current['incidents']['open_count'], 0)
        self.assertEqual(current['incidents']['resolved_today_count'], 1)


class SnapshotAndReportPermissionTest(CrossDateScenarioMixin, ApiTestCase):
    """权限边界：观察员只读、采集员不可导出报表。业务依据：head/tail 段角色权限。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_cross_date_scenario()

    def test_views_observer_can_read_all_snapshot_endpoints(self):
        # 业务依据：质量分析员可查看历史快照、趋势
        spec_rule('角色-质量分析员', position='head')
        self.as_observer()
        endpoints = [
            f'/api/snapshots/daily/?date={self.d_minus_1.isoformat()}',
            f'/api/snapshots/compare/?date1={self.d_minus_2.isoformat()}&date2={self.d_minus_1.isoformat()}',
            f'/api/snapshots/trend/?start_date={self.d_minus_2.isoformat()}&end_date={self.d_day.isoformat()}',
            f'/api/snapshots/incident-timeline/?incident_id={self.incident.id}',
            f'/api/snapshots/rollback/?date={self.d_minus_1.isoformat()}',
        ]
        for url in endpoints:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

    def test_views_observer_report_export_returns_200(self):
        # 业务依据：日报导出仅限平台配置员与质量分析员
        spec_rule('日报导出-权限', position='tail')
        self.as_observer()
        resp = self.client.get(f'/api/reports/daily/?date={self.d_minus_1.isoformat()}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_views_field_report_export_returns_403(self):
        # 业务依据：数据采集员无导出权限
        spec_rule('数据采集员无导出权限', position='tail')
        self.as_field()
        resp = self.client.get(f'/api/reports/daily/?date={self.d_minus_1.isoformat()}')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_field_weekly_report_export_returns_403(self):
        spec_rule('数据采集员无导出权限', position='tail')
        self.as_field()
        resp = self.client.get(f'/api/reports/weekly/?end_date={self.d_day.isoformat()}')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_observer_snapshot_read_but_cannot_write_config(self):
        # 业务依据：质量分析员没有任何写入权限
        spec_rule('没有任何写入权限', position='head')
        self.as_observer()
        read_resp = self.client.get(f'/api/snapshots/daily/?date={self.d_minus_1.isoformat()}')
        self.assertEqual(read_resp.status_code, status.HTTP_200_OK)
        write_resp = self.client.post('/api/monitoring-points/', {
            'code': 'MP-AIR-999', 'name': 'X', 'data_domain': '气体站',
        }, format='json')
        self.assertEqual(write_resp.status_code, status.HTTP_403_FORBIDDEN)
