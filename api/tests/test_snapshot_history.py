"""
跨日期历史回看测试 - SnapshotService + SnapshotViewSet
（daily / compare / trend / incident_timeline / rollback）

场景时间轴（D = 今天）：
  D-2：正常日（全部指标正常采样，无事件）
  D-1：TEMP 异常（35℃）并产生 Incident，当日未处理
  D  ：事件处理完成（RESOLVED），采样恢复正常

命名规范：test_services_* / test_views_observer_*（沿用 test_<module>_<scenario>_<expected>）
业务依据取自业务说明中段（快照缓存/趋势对比/整体状态）与结尾段（导出权限）。
"""
from datetime import timedelta

from django.utils import timezone

from api.models import DailySnapshot, IncidentUpdate
from api.services import snapshot_service
from .base import BaseSensorQualityTestCase


class CrossDateScenarioMixin(BaseSensorQualityTestCase):
    """构造 D-2 正常 / D-1 异常+事件 / D 处理完成 的三天时间轴"""

    def setUp(self):
        today = timezone.now().date()
        self.d0 = today
        self.d1 = today - timedelta(days=1)
        self.d2 = today - timedelta(days=2)

        # D-2 正常日：全指标正常采样
        self.create_inspection(when=self.aware_dt(self.d2, hour=9), temp_value=25)

        # D-1 异常日：TEMP=35 越界 + 产生 Incident
        self.create_inspection(when=self.aware_dt(self.d1, hour=9), temp_value=35)
        self.incident = self.create_incident(
            when=self.aware_dt(self.d1, hour=10), title='D-1温度越界事件',
        )

        # D 日：采样恢复正常，事件处理完成（OPEN -> RESOLVED）
        self.create_inspection(when=self.aware_dt(self.d0, hour=9), temp_value=25)
        IncidentUpdate.objects.create(
            incident=self.incident, operator=self.field_user,
            old_status='OPEN', new_status='RESOLVED', comment='已复核传感器读数',
        )
        self.incident.status = 'RESOLVED'
        self.incident.resolved_time = timezone.now()
        self.incident.save()

    def _point_snap(self, snapshot):
        snaps = snapshot['monitoring_point_snapshots']
        self.assertEqual(len(snaps), 1)
        self.assertEqual(snaps[0]['monitoring_point_code'], 'MP-AIR-001')
        return snaps[0]


class SnapshotServiceCrossDateTest(CrossDateScenarioMixin):
    def test_services_d2_normal_day_metrics_all_clear(self):
        # 依据：中段“采样完成率达到 100% 且无异常时 overall_status 为 NORMAL”
        self.spec_rule('为 NORMAL', position='middle')
        snap = self._point_snap(snapshot_service.calculate_daily_snapshot(self.d2))
        self.assertEqual(snap['inspection']['completion_rate'], 100.0)
        self.assertEqual(snap['inspection']['abnormal_count'], 0)
        self.assertEqual(snap['incidents']['open_count'], 0)
        self.assertEqual(snap['incidents']['resolved_today_count'], 0)
        self.assertEqual(snap['incidents']['total_abnormal_count'], 0)
        self.assertEqual(snap['overall_status'], 'NORMAL')

    def test_services_d1_abnormal_day_metrics_flag_warning(self):
        # 依据：中段“存在待处理事件或采样异常时 overall_status 为 WARNING”
        self.spec_rule('为 WARNING', position='middle')
        snap = self._point_snap(snapshot_service.calculate_daily_snapshot(self.d1))
        self.assertEqual(snap['inspection']['completion_rate'], 100.0)
        self.assertEqual(snap['inspection']['abnormal_count'], 1)
        self.assertEqual(snap['incidents']['open_count'], 1)
        self.assertEqual(snap['incidents']['new_today_count'], 1)
        self.assertEqual(snap['incidents']['resolved_today_count'], 0)
        # 异常总数 = 采样异常 1 + 当日新增事件 1
        self.assertEqual(snap['incidents']['total_abnormal_count'], 2)
        self.assertEqual(snap['overall_status'], 'WARNING')

    def test_services_d0_resolved_day_metrics_recover_normal(self):
        snap = self._point_snap(snapshot_service.calculate_daily_snapshot(self.d0))
        self.assertEqual(snap['inspection']['completion_rate'], 100.0)
        self.assertEqual(snap['inspection']['abnormal_count'], 0)
        self.assertEqual(snap['incidents']['open_count'], 0)
        self.assertEqual(snap['incidents']['resolved_today_count'], 1)
        self.assertEqual(snap['overall_status'], 'NORMAL')

    def test_services_history_snapshot_written_to_daily_snapshot_cache(self):
        # 依据：中段“历史日期（早于今日）的快照在首次生成后写入 DailySnapshot 缓存”
        self.spec_rule('首次生成后写入 DailySnapshot 缓存', position='middle')
        snapshot_service.calculate_daily_snapshot(self.d1)
        snapshot_service.calculate_daily_snapshot(self.d2)
        cached_keys = set(
            DailySnapshot.objects.values_list('snapshot_date', 'monitoring_point_filter_key')
        )
        self.assertIn((self.d1, 'all'), cached_keys)
        self.assertIn((self.d2, 'all'), cached_keys)

    def test_services_second_query_reuses_cached_result(self):
        # 依据：中段“历史回看仍返回首次生成的缓存快照”
        self.spec_rule('返回首次生成的缓存快照', position='middle')
        first = snapshot_service.calculate_daily_snapshot(self.d1)
        cache_count = DailySnapshot.objects.filter(snapshot_date=self.d1).count()
        second = snapshot_service.calculate_daily_snapshot(self.d1)
        self.assertEqual(first, second)
        self.assertEqual(
            DailySnapshot.objects.filter(snapshot_date=self.d1).count(), cache_count,
        )

    def test_services_item_range_change_does_not_pollute_history(self):
        # 依据：中段“此后即使当日数据或监测点配置发生变更，
        #       历史回看仍返回首次生成的缓存快照，保证历史数据不被后续操作污染”
        self.spec_rule('不被后续操作污染', position='middle')
        first = self._point_snap(snapshot_service.calculate_daily_snapshot(self.d1))
        self.assertEqual(first['inspection']['abnormal_count'], 1)
        # 平台配置员事后放宽 TEMP 上下限并补录 D-1 正常采样
        self.item_temperature.min_value = 0
        self.item_temperature.max_value = 100
        self.item_temperature.save()
        self.create_inspection(when=self.aware_dt(self.d1, hour=15), temp_value=22)
        second = self._point_snap(snapshot_service.calculate_daily_snapshot(self.d1))
        self.assertEqual(second['inspection']['abnormal_count'], 1)
        self.assertEqual(second['incidents']['open_count'], 1)
        self.assertEqual(second, first)

    def test_services_compare_d2_to_d1_shows_abnormal_increase(self):
        # 依据：中段快照对比规则三项差异指标
        self.spec_rule('abnormal_count_change', position='middle')
        comparison = snapshot_service.compare_snapshots(self.d2, self.d1)
        summary = comparison['summary']
        self.assertEqual(summary['completion_rate_change'], 0.0)
        self.assertEqual(summary['abnormal_count_change'], 2)
        self.assertEqual(summary['open_incidents_change'], 1)

    def test_services_compare_d1_to_d0_shows_recovery(self):
        comparison = snapshot_service.compare_snapshots(self.d1, self.d0)
        summary = comparison['summary']
        self.assertEqual(summary['abnormal_count_change'], -2)
        self.assertEqual(summary['open_incidents_change'], -1)
        point_comp = comparison['monitoring_point_comparisons'][0]
        self.assertTrue(point_comp['status_changed'])
        self.assertEqual(point_comp['old_status'], 'WARNING')
        self.assertEqual(point_comp['new_status'], 'NORMAL')

    def test_services_trend_abnormal_and_open_incidents_by_day(self):
        # 依据：中段“趋势结果按日期逐日返回数据点”
        self.spec_rule('逐日返回数据点', position='middle')
        abnormal = snapshot_service.get_trend_data(self.d2, self.d0, metric='abnormal_count')
        self.assertEqual([p['value'] for p in abnormal['trend_data']], [0, 2, 0])
        open_incidents = snapshot_service.get_trend_data(self.d2, self.d0, metric='open_incidents')
        self.assertEqual([p['value'] for p in open_incidents['trend_data']], [0, 1, 0])

    def test_services_incident_timeline_covers_full_lifecycle(self):
        timeline = snapshot_service.get_incident_timeline(self.incident.id)
        self.assertEqual(timeline['monitoring_point_code'], 'MP-AIR-001')
        self.assertEqual(timeline['current_status'], 'RESOLVED')
        event_types = [e['event_type'] for e in timeline['timeline']]
        self.assertEqual(event_types[0], 'CREATED')
        self.assertIn('STATUS_CHANGED', event_types)
        self.assertEqual(event_types[-1], 'RESOLVED')


class SnapshotViewCrossDateTest(CrossDateScenarioMixin):
    def test_views_observer_daily_returns_per_date_status_changes(self):
        # 依据：中段整体状态展示规则
        self.spec_rule('整体状态展示规则', position='middle')
        client = self.as_observer()
        expected = {
            self.d2: ('NORMAL', 0, 0, 0),
            self.d1: ('WARNING', 1, 1, 0),
            self.d0: ('NORMAL', 0, 0, 1),
        }
        for day, (status_val, abnormal, open_count, resolved) in expected.items():
            response = client.get(f'/api/snapshots/daily/?date={day.isoformat()}')
            self.assertEqual(response.status_code, 200)
            snap = response.data['snapshot']['monitoring_point_snapshots'][0]
            self.assertEqual(snap['overall_status'], status_val, f'{day} 状态不符')
            self.assertEqual(snap['inspection']['abnormal_count'], abnormal, f'{day} 采样异常数不符')
            self.assertEqual(snap['incidents']['open_count'], open_count, f'{day} 待处理数不符')
            self.assertEqual(
                snap['incidents']['resolved_today_count'], resolved, f'{day} 当日解决数不符',
            )

    def test_views_observer_compare_across_days_returns_change_summary(self):
        # 依据：中段“compare 接口汇总返回 completion_rate_change、
        #       open_incidents_change、abnormal_count_change 三项差异指标”
        self.spec_rule('三项差异指标', position='middle')
        response = self.as_observer().get(
            f'/api/snapshots/compare/?date1={self.d2}&date2={self.d1}'
        )
        self.assertEqual(response.status_code, 200)
        summary = response.data['summary']
        self.assertEqual(summary['completion_rate_change'], 0.0)
        self.assertEqual(summary['abnormal_count_change'], 2)
        self.assertEqual(summary['open_incidents_change'], 1)

    def test_views_observer_trend_returns_three_day_values(self):
        # 依据：中段“趋势结果按日期逐日返回数据点”
        self.spec_rule('逐日返回数据点', position='middle')
        response = self.as_observer().get(
            f'/api/snapshots/trend/?start_date={self.d2}&end_date={self.d0}&metric=abnormal_count'
        )
        self.assertEqual(response.status_code, 200)
        values = [p['value'] for p in response.data['trend_data']]
        self.assertEqual(values, [0, 2, 0])

    def test_views_observer_incident_timeline_returns_lifecycle_events(self):
        response = self.as_observer().get(
            f'/api/snapshots/incident-timeline/?incident_id={self.incident.id}'
        )
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(data['current_status'], 'RESOLVED')
        event_types = [e['event_type'] for e in data['timeline']]
        self.assertEqual(event_types[0], 'CREATED')
        self.assertIn('STATUS_CHANGED', event_types)
        self.assertEqual(event_types[-1], 'RESOLVED')

    def test_views_observer_rollback_compares_history_with_current(self):
        # 依据：中段快照缓存规则（历史回看）与对比规则
        self.spec_rule('历史回看', position='middle')
        response = self.as_observer().get(
            f'/api/snapshots/rollback/?date={self.d1.isoformat()}'
        )
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(data['historical_date'], self.d1.isoformat())
        self.assertEqual(data['current_date'], self.d0.isoformat())
        history_snap = data['historical_snapshot']['monitoring_point_snapshots'][0]
        current_snap = data['current_snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(history_snap['overall_status'], 'WARNING')
        self.assertEqual(history_snap['incidents']['open_count'], 1)
        self.assertEqual(current_snap['overall_status'], 'NORMAL')
        self.assertEqual(data['comparison']['summary']['open_incidents_change'], -1)

    def test_views_observer_history_query_uses_cache_not_live_data(self):
        # 依据：中段“历史回看仍返回首次生成的缓存快照”
        self.spec_rule('返回首次生成的缓存快照', position='middle')
        client = self.as_observer()
        url = f'/api/snapshots/daily/?date={self.d1.isoformat()}'
        first = client.get(url).data['snapshot']
        # 事后补录 D-1 数据，缓存结果不应变化
        self.create_inspection(when=self.aware_dt(self.d1, hour=16), temp_value=40)
        second = client.get(url).data['snapshot']
        self.assertEqual(first, second)

    def test_views_observer_snapshot_endpoints_are_read_only(self):
        # 依据：开头段“质量分析员（OBSERVER）仅可查看历史报表……不具备任何写入权限”
        self.spec_rule('仅可查看历史报表', position='opening')
        response = self.as_observer().post(
            f'/api/snapshots/daily/?date={self.d1.isoformat()}', {}, format='json',
        )
        self.assertEqual(response.status_code, 405)

    def test_views_observer_field_worker_cannot_access_report_export(self):
        # 依据：结尾段“数据采集员请求导出接口将被拒绝（403）”
        self.spec_rule('导出接口将被拒绝（403）', position='ending')
        client = self.as_field()
        daily = client.get(f'/api/reports/daily/?date={self.d1.isoformat()}')
        weekly = client.get(f'/api/reports/weekly/?end_date={self.d0.isoformat()}')
        self.assertEqual(daily.status_code, 403)
        self.assertEqual(weekly.status_code, 403)

    def test_views_observer_observer_can_export_history_report(self):
        # 依据：结尾段“仅平台配置员与质量分析员可导出”
        self.spec_rule('仅平台配置员与质量分析员', position='ending')
        response = self.as_observer().get(
            f'/api/reports/daily/?date={self.d1.isoformat()}&file_format=excel'
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('spreadsheetml', response['Content-Type'])
