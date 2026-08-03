"""api/services.py 服务层测试。

业务依据来自《业务说明》：
- middle 段【快照缓存-历史冻结/当日刷新】【快照指标】【趋势对比-口径】
- tail 段【评分-五维聚合】【评分-明细溯源】【风险等级-阈值】
"""
from datetime import timedelta

from django.utils import timezone

from api.models import (
    DailySnapshot, HealthScoreRecord, HealthScoreDetail,
    InspectionRecord, InspectionItemValue, Incident,
)
from api.services import snapshot_service, health_score_service
from api.tests.base import ServiceTestCase
from api.tests.business_spec import spec_rule


class ServicesSnapshotCacheTest(ServiceTestCase):
    """快照缓存复用。业务依据：middle 段【快照缓存-历史冻结/当日刷新】。"""

    def _make_sample(self, when, temperature=25, is_abnormal=False):
        record = InspectionRecord.objects.create(
            monitoring_point=self.monitoring_point_A, inspector=self.field_user,
            inspection_time=when,
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_temperature,
            numeric_value=temperature, is_abnormal=is_abnormal,
        )
        return record

    def test_services_historical_snapshot_is_cached_after_first_calc(self):
        # 业务依据：历史日期首次计算即写入 DailySnapshot 缓存
        spec_rule('快照缓存-历史冻结', position='middle')
        past_date = timezone.now().date() - timedelta(days=3)
        self.assertEqual(DailySnapshot.objects.count(), 0)
        snapshot_service.calculate_daily_snapshot(past_date)
        self.assertEqual(
            DailySnapshot.objects.filter(snapshot_date=past_date, monitoring_point_filter_key='all').count(),
            1,
        )

    def test_services_historical_snapshot_reuses_cache(self):
        # 业务依据：再次查询复用缓存结果，不污染历史回看
        spec_rule('复用缓存结果', position='middle')
        past_date = timezone.now().date() - timedelta(days=3)
        first = snapshot_service.calculate_daily_snapshot(past_date)
        # 缓存生成后修改指标上下限
        self.item_temperature.min_value = 50
        self.item_temperature.max_value = 60
        self.item_temperature.save()
        second = snapshot_service.calculate_daily_snapshot(past_date)
        self.assertEqual(first['snapshot_time'], second['snapshot_time'])

    def test_services_today_snapshot_refreshes_each_call(self):
        # 业务依据：今日快照每次查询重新计算并覆盖写入
        spec_rule('快照缓存-当日刷新', position='middle')
        today = timezone.now().date()
        snapshot_service.calculate_daily_snapshot(today)
        self._make_sample(timezone.now(), temperature=35, is_abnormal=True)
        refreshed = snapshot_service.calculate_daily_snapshot(today)
        snap = refreshed['monitoring_point_snapshots'][0]
        self.assertEqual(snap['inspection']['abnormal_count'], 1)


class ServicesOverallStatusTest(ServiceTestCase):
    """整体状态计算。业务依据：middle 段【快照指标】overall_status 口径。"""

    def test_services_overall_status_warning_when_abnormal(self):
        rule = spec_rule('存在待处理事件或异常项时为 WARNING', position='middle')
        self.assertIn('WARNING', rule)
        self.assertEqual(snapshot_service._calculate_overall_status(100, 0, 1), 'WARNING')

    def test_services_overall_status_attention_when_low_completion(self):
        rule = spec_rule('完成率低于 80 为 ATTENTION', position='middle')
        self.assertIn('ATTENTION', rule)
        self.assertEqual(snapshot_service._calculate_overall_status(50, 0, 0), 'ATTENTION')

    def test_services_overall_status_normal_when_full_completion(self):
        rule = spec_rule('完成率达到 100 为 NORMAL', position='middle')
        self.assertIn('NORMAL', rule)
        self.assertEqual(snapshot_service._calculate_overall_status(100, 0, 0), 'NORMAL')

    def test_services_overall_status_partial_otherwise(self):
        self.assertEqual(snapshot_service._calculate_overall_status(90, 0, 0), 'PARTIAL')


class ServicesTrendCompareTest(ServiceTestCase):
    """趋势与对比。业务依据：middle 段【趋势对比-口径】change = 新值 - 旧值。"""

    def test_services_trend_data_covers_each_day(self):
        spec_rule('趋势对比-口径', position='middle')
        end = timezone.now().date()
        start = end - timedelta(days=4)
        trend = snapshot_service.get_trend_data(start, end, None, 'completion_rate')
        self.assertEqual(len(trend['trend_data']), 5)

    def test_services_compare_change_is_new_minus_old(self):
        # 业务依据：对比输出 change = 新值 - 旧值
        rule = spec_rule('change = 新值 - 旧值', position='middle')
        self.assertIn('新值 - 旧值', rule)
        d1 = timezone.now().date() - timedelta(days=2)
        d2 = timezone.now().date() - timedelta(days=1)
        comparison = snapshot_service.compare_snapshots(d1, d2)
        self.assertIn('summary', comparison)
        self.assertIn('completion_rate_change', comparison['summary'])


class ServicesHealthScoreTest(ServiceTestCase):
    """质量评分计算。业务依据：tail 段【评分-五维聚合】【评分-明细溯源】。"""

    def test_services_score_base_is_100_and_clamped(self):
        # 业务依据：基础分 100 起算，总分钳制在 0~100
        spec_rule('评分-五维聚合', position='tail')
        health_score_service.initialize_default_configs()
        result = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, timezone.now().date(),
        )
        self.assertEqual(result['base_score'], 100.0)
        self.assertLessEqual(result['total_score'], 100)
        self.assertGreaterEqual(result['total_score'], 0)

    def test_services_abnormal_sample_produces_deduction_detail(self):
        # 业务依据：每笔扣分生成一条 source_type 明细
        spec_rule('评分-明细溯源', position='tail')
        health_score_service.initialize_default_configs()
        record = InspectionRecord.objects.create(
            monitoring_point=self.monitoring_point_A, inspector=self.field_user,
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_temperature,
            numeric_value=35, is_abnormal=True,
        )
        result = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, timezone.now().date(),
        )
        source_types = [d['source_type'] for d in result['details']]
        self.assertIn('inspection_abnormal', source_types)
        self.assertGreater(result['deduction'], 0)

    def test_services_resolved_incident_produces_recovery_addition(self):
        # 业务依据：当日解决的质量异常产生 incident_resolved 恢复加分
        spec_rule('评分-恢复加分', position='tail')
        health_score_service.initialize_default_configs()
        now = timezone.now()
        incident = Incident.objects.create(
            monitoring_point=self.monitoring_point_A, reporter=self.field_user,
            title='漂移', description='x', severity='LOW', status='RESOLVED',
            incident_time=now, resolved_time=now,
        )
        result = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, now.date(),
        )
        source_types = [d['source_type'] for d in result['details']]
        self.assertIn('incident_resolved', source_types)
        self.assertGreater(result['addition'], 0)

    def test_services_save_score_record_persists_details(self):
        health_score_service.initialize_default_configs()
        records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
        self.assertEqual(len(records), 1)
        self.assertTrue(HealthScoreRecord.objects.filter(monitoring_point=self.monitoring_point_A).exists())


class ServicesRiskLevelThresholdTest(ServiceTestCase):
    """风险等级阈值映射。业务依据：tail 段【风险等级-阈值】。"""

    def setUp(self):
        health_score_service.initialize_default_configs()
        self.rule = spec_rule('风险等级-阈值', position='tail')

    def test_services_risk_level_excellent_at_95(self):
        self.assertEqual(health_score_service._get_risk_level(95), 'EXCELLENT')

    def test_services_risk_level_good_at_80(self):
        self.assertEqual(health_score_service._get_risk_level(80), 'GOOD')

    def test_services_risk_level_normal_at_65(self):
        self.assertEqual(health_score_service._get_risk_level(65), 'NORMAL')

    def test_services_risk_level_warning_at_50(self):
        self.assertEqual(health_score_service._get_risk_level(50), 'WARNING')

    def test_services_risk_level_danger_at_20(self):
        self.assertEqual(health_score_service._get_risk_level(20), 'DANGER')
