"""
api/services.py 测试
覆盖 SnapshotService（快照、对比、趋势、事件时间线）
和 HealthScoreService（评分计算、风险等级、趋势、仪表板汇总）。
"""
from django.utils import timezone
from datetime import timedelta

from api.models import (
    DailySnapshot, HealthScoreRecord, HealthScoreDetail, Incident,
)
from api.services import snapshot_service, health_score_service
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


class SnapshotServiceTests(BaseTestCase):

    def test_services_snapshot_calculate_today_structure(self):
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])
        snap = snapshot_service.calculate_daily_snapshot(self.today)
        self.assertEqual(snap['date'], self.today.isoformat())
        self.assertEqual(snap['total_monitoring_points'], 1)
        point = snap['monitoring_point_snapshots'][0]
        self.assertEqual(point['monitoring_point_id'], self.monitoring_point_A.id)
        self.assertEqual(point['monitoring_point_code'], 'MP-AIR-001')
        self.assertEqual(point['inspection']['completion_rate'], 100.0)
        self.assertIn('overall_status', point)

    def test_services_snapshot_overall_status_warning_on_abnormal(self):
        section = get_business_spec_section('overall_status 取值')
        self.assertIn('WARNING', section)

        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 40.0},
        ])
        snap = snapshot_service.calculate_daily_snapshot(self.today)
        point = snap['monitoring_point_snapshots'][0]
        self.assertEqual(point['overall_status'], 'WARNING')
        self.assertGreaterEqual(point['incidents']['total_abnormal_count'], 1)

    def test_services_snapshot_overall_status_normal_when_full(self):
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])
        snap = snapshot_service.calculate_daily_snapshot(self.today)
        point = snap['monitoring_point_snapshots'][0]
        self.assertEqual(point['overall_status'], 'NORMAL')

    def test_services_snapshot_history_cache(self):
        section = get_business_spec_section('查询历史日期')
        self.assertIn('缓存快照', section)

        past = self.today - timedelta(days=3)
        result1 = snapshot_service.calculate_daily_snapshot(past)
        self.assertTrue(DailySnapshot.objects.filter(snapshot_date=past).exists())

        DailySnapshot.objects.filter(snapshot_date=past).update(
            data={'date': past.isoformat(), 'cached_marker': True,
                  'total_monitoring_points': 0, 'monitoring_point_snapshots': []},
        )
        result2 = snapshot_service.calculate_daily_snapshot(past)
        self.assertTrue(result2.get('cached_marker'))
        self.assertNotEqual(result1, result2)

    def test_services_snapshot_compare_returns_summary(self):
        section = get_business_spec_section('compare_snapshots(date1, date2)')
        self.assertIn('open_incidents_change', section)

        d1 = self.today - timedelta(days=2)
        d2 = self.today - timedelta(days=1)
        comp = snapshot_service.compare_snapshots(d1, d2)
        self.assertIn('summary', comp)
        for field in ['completion_rate_change', 'open_incidents_change',
                      'abnormal_count_change']:
            self.assertIn(field, comp['summary'])

    def test_services_snapshot_trend_metrics(self):
        for metric in ['completion_rate', 'open_incidents', 'abnormal_count',
                       'calibration_count', 'maintenance_count']:
            data = snapshot_service.get_trend_data(
                self.today - timedelta(days=2), self.today, metric=metric,
            )
            self.assertEqual(data['metric'], metric)
            self.assertEqual(len(data['trend_data']), 3)

    def test_services_snapshot_incident_timeline(self):
        incident = self.create_incident(title='时间线测试')
        from api.models import IncidentUpdate
        IncidentUpdate.objects.create(
            incident=incident, operator=self.admin_user,
            old_status='OPEN', new_status='IN_PROGRESS', comment='c1',
        )
        timeline = snapshot_service.get_incident_timeline(incident.id)
        self.assertIsNotNone(timeline)
        self.assertEqual(timeline['incident_id'], incident.id)
        self.assertGreaterEqual(len(timeline['timeline']), 2)

    def test_services_snapshot_incident_timeline_nonexistent(self):
        self.assertIsNone(snapshot_service.get_incident_timeline(999999))

    def test_services_snapshot_filter_by_monitoring_point(self):
        snap = snapshot_service.calculate_daily_snapshot(
            self.today, self.monitoring_point_A.id,
        )
        self.assertEqual(snap['total_monitoring_points'], 1)


class HealthScoreServiceTests(BaseTestCase):

    def test_services_initialize_default_configs(self):
        HealthScoreRecord.objects.all().delete()
        from api.models import HealthScoreConfig, HealthScoreRiskThreshold
        HealthScoreConfig.objects.all().delete()
        HealthScoreRiskThreshold.objects.all().delete()
        health_score_service.initialize_default_configs()
        self.assertEqual(HealthScoreConfig.objects.count(), 5)
        self.assertEqual(HealthScoreRiskThreshold.objects.count(), 5)

    def test_services_risk_level_thresholds(self):
        section = get_business_spec_section('EXCELLENT 优秀：90')
        self.assertIn('EXCELLENT', section)
        self.assertIn('DANGER', section)

        self.assertEqual(health_score_service._get_risk_level(95), 'EXCELLENT')
        self.assertEqual(health_score_service._get_risk_level(80), 'GOOD')
        self.assertEqual(health_score_service._get_risk_level(65), 'NORMAL')
        self.assertEqual(health_score_service._get_risk_level(50), 'WARNING')
        self.assertEqual(health_score_service._get_risk_level(10), 'DANGER')

    def test_services_calculate_score_perfect_day(self):
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])
        self.create_calibration_record(amount=1.0)
        self.create_calibration_record(amount=1.0)
        self.create_maintenance_record(mtype='DAILY', duration=20)

        data = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, self.today,
        )
        self.assertEqual(data['base_score'], 100.0)
        self.assertEqual(data['deduction'], 0.0)
        self.assertEqual(data['total_score'], 100.0)
        self.assertEqual(data['risk_level'], 'EXCELLENT')

    def test_services_calculate_score_deducts_abnormal(self):
        section = get_business_spec_section('采样异常数量将作为质量评分的扣分维度')
        self.assertIn('penalty_per_abnormal', section)

        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 100.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])
        data = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, self.today,
        )
        self.assertGreater(data['deduction'], 0)
        self.assertLess(data['total_score'], 100)
        self.assertGreaterEqual(data['dimension_counts']['inspection_abnormal_count'], 1)

    def test_services_calculate_score_open_incident_deduction(self):
        self.create_incident(severity='HIGH', status='OPEN')
        data = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, self.today,
        )
        self.assertGreater(data['dimension_counts']['open_incidents_count'], 0)
        self.assertGreater(data['deduction'], 0)

    def test_services_calculate_score_capacity_ratio(self):
        section = get_business_spec_section('最优区间 60%-90%')
        self.assertIn('60%-90%', section)
        data = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, self.today,
        )
        self.assertEqual(data['dimension_counts']['capacity_ratio'], 70.0)
        cap_dim = data['dimension_scores'].get('capacity_ratio_score')
        self.assertAlmostEqual(cap_dim, 15.0, places=2)

    def test_services_calculate_score_recovery_on_resolved(self):
        incident = self.create_incident(severity='MEDIUM', status='RESOLVED')
        incident.resolved_time = timezone.now()
        incident.save()
        data = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, self.today,
        )
        self.assertGreaterEqual(data['addition'], 3.0)

    def test_services_save_score_record_creates_details(self):
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 0.0},
        ])
        data = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, self.today,
        )
        record = health_score_service.save_score_record(data)
        self.assertTrue(record.is_calculated)
        self.assertGreater(record.details.count(), 0)
        self.assertEqual(
            HealthScoreRecord.objects.filter(score_date=self.today).count(), 1,
        )

    def test_services_calculate_and_save_daily_scores(self):
        records = health_score_service.calculate_and_save_daily_scores(self.today)
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0].is_calculated)

    def test_services_score_trend(self):
        health_score_service.calculate_and_save_daily_scores(self.today)
        trend = health_score_service.get_score_trend(
            self.today - timedelta(days=2), self.today,
        )
        self.assertEqual(len(trend['trend_data']), 3)

    def test_services_dashboard_summary(self):
        health_score_service.calculate_and_save_daily_scores(self.today)
        summary = health_score_service.get_dashboard_summary(self.today)
        self.assertIn('total_monitoring_points', summary)
        self.assertGreaterEqual(summary['total_monitoring_points'], 1)

    def test_services_recalculate_on_data_change(self):
        record = health_score_service.recalculate_on_data_change(
            self.monitoring_point_A.id, self.today,
        )
        self.assertEqual(len(record), 1)
        self.assertTrue(HealthScoreRecord.objects.filter(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
        ).exists())

    def test_services_score_clamped_between_0_and_100(self):
        section = get_business_spec_section('总分 clamp 在 [0, 100]')
        self.assertIn('保留两位小数', section)
        for _ in range(5):
            self.create_incident(severity='CRITICAL', status='OPEN')
            self.create_inspection_record(item_values=[
                {'item': self.item_temperature, 'numeric_value': 0.0},
            ])
        data = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, self.today,
        )
        self.assertGreaterEqual(data['total_score'], 0)
        self.assertLessEqual(data['total_score'], 100)
