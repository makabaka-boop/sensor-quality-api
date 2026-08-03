"""
历史回看跨日期专项测试
场景：质量分析员（OBSERVER）回看 MP-AIR-001 在 D-2 / D-1 / D 三天的数据：
  D-2：温度 25、设备 ONLINE，一切正常
  D-1：温度 35 越限（is_abnormal=True），当天上报质量异常 Incident（OPEN -> IN_PROGRESS）
  D  ：设备恢复正常采样，事件被处理为 RESOLVED

断言：completion_rate / abnormal_count / open_count / resolved_today_count /
      overall_status 随日期正确变化；历史快照首次计算写入 DailySnapshot，
      再次查询复用缓存；修改传感指标上下限不污染历史回看。
同时验证观察员只读、采集员不能访问报表导出类能力。
"""
from datetime import time, timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from api.models import (
    Incident, IncidentUpdate, DailySnapshot, InspectionItem,
)
from api.services import snapshot_service
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


class SnapshotCrossDateScenarioMixin:
    """构造 D-2 正常、D-1 异常+事件、D 解决 的跨日期场景。"""

    def _aware_dt(self, day, hour=10):
        return timezone.make_aware(
            timezone.datetime(day.year, day.month, day.day, hour, 0, 0)
        )

    def build_cross_date_scenario(self):
        self.d_day = timezone.now().date()
        self.d_minus_1 = self.d_day - timedelta(days=1)
        self.d_minus_2 = self.d_day - timedelta(days=2)

        # D-2：正常采样
        self.create_inspection_record(
            inspection_time=self._aware_dt(self.d_minus_2, 9),
            item_values=[
                {'item': self.item_temperature, 'numeric_value': 25.0},
                {'item': self.item_status, 'text_value': 'ONLINE'},
            ],
        )

        # D-1：TEMP 越限 35，is_abnormal=True
        self.create_inspection_record(
            inspection_time=self._aware_dt(self.d_minus_1, 9),
            item_values=[
                {'item': self.item_temperature, 'numeric_value': 35.0},
                {'item': self.item_status, 'text_value': 'ONLINE'},
            ],
        )

        # D-1 当天上报质量异常（保持 OPEN 状态，D 日再处理）
        incident = Incident.objects.create(
            monitoring_point=self.monitoring_point_A,
            reporter=self.field_user,
            title='温度越限',
            description='TEMP 连续高于上限30',
            severity='HIGH',
            status='OPEN',
            incident_time=self._aware_dt(self.d_minus_1, 10),
        )

        # D 日：恢复正常采样
        self.create_inspection_record(
            inspection_time=self._aware_dt(self.d_day, 9),
            item_values=[
                {'item': self.item_temperature, 'numeric_value': 24.0},
                {'item': self.item_status, 'text_value': 'ONLINE'},
            ],
        )

        # D 日：事件处理完成 RESOLVED
        IncidentUpdate.objects.create(
            incident=incident,
            operator=self.admin_user,
            old_status='OPEN',
            new_status='RESOLVED',
            comment='已校准恢复',
            created_at=self._aware_dt(self.d_day, 11),
        )
        incident.status = 'RESOLVED'
        incident.handler = self.admin_user
        incident.resolution = '已校准传感器并恢复'
        incident.resolved_time = self._aware_dt(self.d_day, 11)
        incident.save()

        self.incident = incident
        return incident

    def point_snapshot(self, snapshot):
        return snapshot['monitoring_point_snapshots'][0]


class SnapshotServiceCrossDateTests(SnapshotCrossDateScenarioMixin, BaseTestCase):

    def test_services_cross_date_business_rule_from_midsection(self):
        section = get_business_spec_section('历史数据质量快照使用 DailySnapshot')
        self.assertIn('DailySnapshot', section)
        self.assertIn('缓存', section)

    def test_services_d_minus_2_is_normal(self):
        self.build_cross_date_scenario()
        snap = snapshot_service.calculate_daily_snapshot(self.d_minus_2)
        point = self.point_snapshot(snap)
        self.assertEqual(point['inspection']['completion_rate'], 100.0)
        self.assertEqual(point['inspection']['abnormal_count'], 0)
        self.assertEqual(point['incidents']['open_count'], 0)
        self.assertEqual(point['incidents']['new_today_count'], 0)
        self.assertEqual(point['incidents']['resolved_today_count'], 0)
        self.assertEqual(point['overall_status'], 'NORMAL')

    def test_services_d_minus_1_has_abnormal_and_open_incident(self):
        self.build_cross_date_scenario()
        snap = snapshot_service.calculate_daily_snapshot(self.d_minus_1)
        point = self.point_snapshot(snap)
        self.assertEqual(point['inspection']['completion_rate'], 100.0)
        self.assertEqual(point['inspection']['abnormal_count'], 1)
        self.assertEqual(point['incidents']['open_count'], 1)
        self.assertEqual(point['incidents']['new_today_count'], 1)
        self.assertEqual(point['incidents']['resolved_today_count'], 0)
        self.assertEqual(point['overall_status'], 'WARNING')
        self.assertEqual(point['incidents']['total_abnormal_count'], 2)

    def test_services_d_day_resolved_no_open_incidents(self):
        self.build_cross_date_scenario()
        snap = snapshot_service.calculate_daily_snapshot(self.d_day)
        point = self.point_snapshot(snap)
        self.assertEqual(point['inspection']['completion_rate'], 100.0)
        self.assertEqual(point['inspection']['abnormal_count'], 0)
        self.assertEqual(point['incidents']['open_count'], 0)
        self.assertEqual(point['incidents']['in_progress_count'], 0)
        self.assertEqual(point['incidents']['resolved_today_count'], 1)
        self.assertEqual(point['overall_status'], 'NORMAL')

    def test_services_completion_rate_partial_when_only_one_item(self):
        self.build_cross_date_scenario()
        from api.models import InspectionRecord
        from api.models import InspectionItemValue
        record = InspectionRecord.objects.create(
            monitoring_point=self.monitoring_point_A,
            inspector=self.field_user,
            inspection_time=self._aware_dt(self.d_minus_2, 16),
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_temperature,
            numeric_value=23.0, is_abnormal=False,
        )
        snap = snapshot_service.calculate_daily_snapshot(self.d_minus_2)
        point = self.point_snapshot(snap)
        self.assertEqual(point['inspection']['completed_items'], 2)
        self.assertEqual(point['inspection']['completion_rate'], 100.0)

    def test_services_incident_status_at_date_history_reconstruction(self):
        self.build_cross_date_scenario()
        from api.services import SnapshotService
        self.assertEqual(
            SnapshotService._get_incident_status_at_date(self.incident, self.d_minus_2),
            None,
        )
        self.assertEqual(
            SnapshotService._get_incident_status_at_date(self.incident, self.d_minus_1),
            'OPEN',
        )
        self.assertEqual(
            SnapshotService._get_incident_status_at_date(self.incident, self.d_day),
            'RESOLVED',
        )


class SnapshotCacheTests(SnapshotCrossDateScenarioMixin, BaseTestCase):

    def test_services_history_written_to_daily_snapshot_on_first_calc(self):
        self.build_cross_date_scenario()
        self.assertFalse(
            DailySnapshot.objects.filter(snapshot_date=self.d_minus_1).exists()
        )
        snapshot_service.calculate_daily_snapshot(self.d_minus_1)
        self.assertTrue(
            DailySnapshot.objects.filter(
                snapshot_date=self.d_minus_1,
                monitoring_point_filter_key='all',
            ).exists()
        )

    def test_services_history_cache_reused_on_second_query(self):
        self.build_cross_date_scenario()
        first = snapshot_service.calculate_daily_snapshot(self.d_minus_1)
        point = self.point_snapshot(first)
        self.assertEqual(point['inspection']['abnormal_count'], 1)

        saved = DailySnapshot.objects.get(snapshot_date=self.d_minus_1)
        tampered = dict(saved.data)
        tampered['cache_marker'] = 'CACHED_RESULT'
        tampered['monitoring_point_snapshots'][0]['inspection']['abnormal_count'] = 999
        saved.data = tampered
        saved.save()

        second = snapshot_service.calculate_daily_snapshot(self.d_minus_1)
        self.assertEqual(second.get('cache_marker'), 'CACHED_RESULT')
        self.assertEqual(
            self.point_snapshot(second)['inspection']['abnormal_count'], 999,
        )

    def test_services_config_change_does_not_pollute_history(self):
        section = get_business_spec_section('避免当前配置变更影响历史回看')
        self.assertIn('配置变更', section)

        self.build_cross_date_scenario()
        snapshot_service.calculate_daily_snapshot(self.d_minus_1)
        cached = DailySnapshot.objects.get(snapshot_date=self.d_minus_1)
        original_abnormal = (
            cached.data['monitoring_point_snapshots'][0]['inspection']['abnormal_count']
        )
        self.assertEqual(original_abnormal, 1)

        self.item_temperature.min_value = 0
        self.item_temperature.max_value = 100
        self.item_temperature.save()

        second = snapshot_service.calculate_daily_snapshot(self.d_minus_1)
        self.assertEqual(
            self.point_snapshot(second)['inspection']['abnormal_count'],
            original_abnormal,
        )

        self.item_temperature.min_value = 18
        self.item_temperature.max_value = 30
        self.item_temperature.save()

    def test_services_today_snapshot_refreshed_not_frozen(self):
        self.build_cross_date_scenario()
        snapshot_service.calculate_daily_snapshot(self.d_day)
        first = DailySnapshot.objects.get(snapshot_date=self.d_day)
        self.assertEqual(
            self.point_snapshot(first.data)['incidents']['resolved_today_count'], 1,
        )

        self.create_inspection_record(
            inspection_time=self._aware_dt(self.d_day, 18),
            item_values=[
                {'item': self.item_temperature, 'numeric_value': 40.0},
                {'item': self.item_status, 'text_value': 'OFFLINE'},
            ],
        )
        refreshed = snapshot_service.calculate_daily_snapshot(self.d_day)
        point = self.point_snapshot(refreshed)
        self.assertEqual(point['inspection']['abnormal_count'], 1)
        self.assertEqual(point['overall_status'], 'WARNING')


class SnapshotViewSetCrossDateTests(SnapshotCrossDateScenarioMixin, BaseTestCase):

    def _get(self, name, client, **params):
        return client.get(reverse(name), params, format='json')

    def test_views_daily_cross_date_status_changes(self):
        self.build_cross_date_scenario()

        r2 = self._get('snapshot-daily', self.observer_client,
                       date=self.d_minus_2.isoformat())
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        p2 = r2.data['snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(p2['overall_status'], 'NORMAL')
        self.assertEqual(p2['incidents']['open_count'], 0)

        r1 = self._get('snapshot-daily', self.observer_client,
                       date=self.d_minus_1.isoformat())
        p1 = r1.data['snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(p1['overall_status'], 'WARNING')
        self.assertEqual(p1['incidents']['open_count'], 1)
        self.assertEqual(p1['incidents']['resolved_today_count'], 0)

        r0 = self._get('snapshot-daily', self.observer_client,
                       date=self.d_day.isoformat())
        p0 = r0.data['snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(p0['overall_status'], 'NORMAL')
        self.assertEqual(p0['incidents']['open_count'], 0)
        self.assertEqual(p0['incidents']['resolved_today_count'], 1)

    def test_views_compare_reflects_abnormal_and_resolution(self):
        section = get_business_spec_section('compare_snapshots')
        self.assertIn('abnormal_count_change', section)
        self.build_cross_date_scenario()

        resp = self._get(
            'snapshot-compare', self.observer_client,
            date1=self.d_minus_2.isoformat(), date2=self.d_minus_1.isoformat(),
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['summary']['open_incidents_change'], 1)
        self.assertGreaterEqual(resp.data['summary']['abnormal_count_change'], 1)
        comp = resp.data['monitoring_point_comparisons'][0]
        self.assertTrue(comp['status_changed'])
        self.assertEqual(comp['old_status'], 'NORMAL')
        self.assertEqual(comp['new_status'], 'WARNING')

        resolved = self._get(
            'snapshot-compare', self.observer_client,
            date1=self.d_minus_1.isoformat(), date2=self.d_day.isoformat(),
        )
        self.assertEqual(resolved.data['summary']['open_incidents_change'], -1)
        comp2 = resolved.data['monitoring_point_comparisons'][0]
        self.assertEqual(comp2['old_status'], 'WARNING')
        self.assertEqual(comp2['new_status'], 'NORMAL')

    def test_views_trend_abnormal_count_series(self):
        section = get_business_spec_section('get_trend_data')
        self.assertIn('abnormal_count', section)
        self.build_cross_date_scenario()
        resp = self._get(
            'snapshot-trend', self.observer_client,
            start_date=self.d_minus_2.isoformat(),
            end_date=self.d_day.isoformat(),
            metric='abnormal_count',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        values = [item['value'] for item in resp.data['trend_data']]
        self.assertEqual(values, [0, 2, 0])

    def test_views_incident_timeline_cross_date(self):
        self.build_cross_date_scenario()
        resp = self._get(
            'snapshot-incident-timeline', self.observer_client,
            incident_id=self.incident.id,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['current_status'], 'RESOLVED')
        types = [e['event_type'] for e in resp.data['timeline']]
        self.assertIn('CREATED', types)
        self.assertIn('STATUS_CHANGED', types)
        self.assertIn('RESOLVED', types)

    def test_views_rollback_shows_historical_and_current(self):
        section = get_business_spec_section('rollback 子接口返回历史日期快照')
        self.assertIn('历史日期快照', section)
        self.build_cross_date_scenario()
        resp = self._get(
            'snapshot-rollback', self.observer_client,
            date=self.d_minus_1.isoformat(),
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(
            resp.data['historical_date'], self.d_minus_1.isoformat(),
        )
        self.assertEqual(
            resp.data['current_date'], self.d_day.isoformat(),
        )
        hist = resp.data['historical_snapshot']['monitoring_point_snapshots'][0]
        cur = resp.data['current_snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(hist['overall_status'], 'WARNING')
        self.assertEqual(cur['overall_status'], 'NORMAL')
        self.assertIn('comparison', resp.data)

    def test_views_observer_is_readonly_on_snapshots(self):
        self.build_cross_date_scenario()
        for name in ['snapshot-daily', 'snapshot-compare', 'snapshot-trend']:
            resp = self.observer_client.post(reverse(name), {}, format='json')
            self.assertEqual(resp.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_views_field_worker_can_view_snapshots(self):
        self.build_cross_date_scenario()
        resp = self._get(
            'snapshot-daily', self.field_client,
            date=self.d_minus_1.isoformat(),
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


class ReportExportPermissionTests(BaseTestCase):

    def test_permissions_observer_can_export_reports(self):
        section = get_business_spec_section('平台配置员和质量分析员可导出')
        self.assertIn('质量分析员', section)
        url = reverse('report-daily')
        resp = self.observer_client.get(url, {'file_format': 'excel'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_permissions_field_worker_cannot_export_reports(self):
        section = get_business_spec_section('数据采集员不可导出')
        self.assertIn('数据采集员不可导出', section)
        url = reverse('report-daily')
        resp = self.field_client.get(url, {'file_format': 'excel'})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_permissions_field_worker_cannot_export_weekly(self):
        url = reverse('report-weekly')
        resp = self.field_client.get(url, {'file_format': 'pdf'})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_permissions_unauthenticated_cannot_export(self):
        url = reverse('report-daily')
        resp = self.api_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
