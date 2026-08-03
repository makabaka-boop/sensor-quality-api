"""
api/services.py 单元测试（快照服务 + 质量评分服务）
命名规范：test_services_<scenario>_<expected>
业务依据：中段（快照缓存、趋势对比、整体状态、完成率口径）、
结尾段（评分权重、期望次数、最优负载区间、风险等级区间）。
"""
from datetime import timedelta

from django.utils import timezone

from api.models import DailySnapshot, HealthScoreRecord
from api.services import snapshot_service, health_score_service, SnapshotService
from .base import BaseSensorQualityTestCase


class SnapshotServiceTest(BaseSensorQualityTestCase):
    def test_services_overall_status_mapping_follows_spec_middle(self):
        # 依据：中段整体状态展示规则四种取值
        self.spec_rule('为 WARNING', position='middle')
        self.spec_rule('为 ATTENTION', position='middle')
        self.spec_rule('为 NORMAL', position='middle')
        self.spec_rule('为 PARTIAL', position='middle')
        calc = SnapshotService._calculate_overall_status
        self.assertEqual(calc(100, 1, 0), 'WARNING')
        self.assertEqual(calc(100, 0, 1), 'WARNING')
        self.assertEqual(calc(50, 0, 0), 'ATTENTION')
        self.assertEqual(calc(100, 0, 0), 'NORMAL')
        self.assertEqual(calc(90, 0, 0), 'PARTIAL')

    def test_services_history_snapshot_cached_after_first_generation(self):
        # 依据：中段“历史日期（早于今日）的快照在首次生成后写入 DailySnapshot 缓存”
        self.spec_rule('首次生成后写入 DailySnapshot 缓存', position='middle')
        yesterday = timezone.now().date() - timedelta(days=1)
        self.create_inspection(when=self.aware_dt(yesterday))
        snapshot_service.calculate_daily_snapshot(yesterday, self.monitoring_point_A.id)
        cached = DailySnapshot.objects.filter(
            snapshot_date=yesterday,
            monitoring_point_filter_key=str(self.monitoring_point_A.id),
        )
        self.assertTrue(cached.exists())

    def test_services_cached_snapshot_immune_to_later_data_change(self):
        # 依据：中段“此后即使当日数据或监测点配置发生变更，
        #       历史回看仍返回首次生成的缓存快照”
        self.spec_rule('返回首次生成的缓存快照', position='middle')
        yesterday = timezone.now().date() - timedelta(days=1)
        # 首次生成时只采 TEMP，完成率 50%
        self.create_inspection(when=self.aware_dt(yesterday, hour=9), include_status=False)
        first = snapshot_service.calculate_daily_snapshot(yesterday, self.monitoring_point_A.id)
        first_rate = first['monitoring_point_snapshots'][0]['inspection']['completion_rate']
        self.assertEqual(first_rate, 50.0)
        # 事后补录昨日 STATUS 采样并修改监测点配置
        self.create_inspection(when=self.aware_dt(yesterday, hour=11), temp_value=25)
        self.monitoring_point_A.current_count = 9
        self.monitoring_point_A.save()
        second = snapshot_service.calculate_daily_snapshot(yesterday, self.monitoring_point_A.id)
        second_snap = second['monitoring_point_snapshots'][0]
        self.assertEqual(second_snap['inspection']['completion_rate'], 50.0)
        self.assertEqual(second_snap['current_count'], 7)

    def test_services_compare_reports_completion_rate_change(self):
        # 依据：中段快照对比规则三项差异指标
        self.spec_rule('abnormal_count_change', position='middle')
        today = timezone.now().date()
        yesterday = today - timedelta(days=1)
        self.create_inspection(when=self.aware_dt(yesterday), include_status=False)
        self.create_inspection(when=self.aware_dt(today))
        comparison = snapshot_service.compare_snapshots(
            yesterday, today, self.monitoring_point_A.id,
        )
        self.assertEqual(comparison['summary']['completion_rate_change'], 50.0)
        self.assertEqual(comparison['summary']['open_incidents_change'], 0)
        self.assertEqual(comparison['summary']['abnormal_count_change'], 0)

    def test_services_trend_returns_one_point_per_day(self):
        # 依据：中段“趋势结果按日期逐日返回数据点”
        self.spec_rule('逐日返回数据点', position='middle')
        today = timezone.now().date()
        start = today - timedelta(days=6)
        trend = snapshot_service.get_trend_data(start, today, metric='completion_rate')
        self.assertEqual(len(trend['trend_data']), 7)
        self.assertEqual(trend['trend_data'][-1]['date'], today.isoformat())

    def test_services_incident_timeline_covers_status_changes(self):
        incident = self.create_incident()
        from api.models import IncidentUpdate
        IncidentUpdate.objects.create(
            incident=incident, operator=self.field_user,
            old_status='OPEN', new_status='IN_PROGRESS', comment='开始处理',
        )
        timeline = snapshot_service.get_incident_timeline(incident.id)
        self.assertEqual(timeline['monitoring_point_code'], 'MP-AIR-001')
        event_types = [e['event_type'] for e in timeline['timeline']]
        self.assertEqual(event_types[0], 'CREATED')
        self.assertIn('STATUS_CHANGED', event_types)


class HealthScoreServiceTest(BaseSensorQualityTestCase):
    def setUp(self):
        health_score_service.initialize_default_configs()

    def test_services_risk_threshold_intervals_match_spec_ending(self):
        # 依据：结尾段“风险等级按 min_score <= score < max_score 左闭右开区间匹配”
        self.spec_rule('左闭右开区间匹配', position='ending')
        self.spec_rule('EXCELLENT 对应 90 分及以上', position='ending')
        self.spec_rule('DANGER 对应 40 分以下', position='ending')
        get = health_score_service._get_risk_level
        self.assertEqual(get(95), 'EXCELLENT')
        self.assertEqual(get(90), 'EXCELLENT')
        self.assertEqual(get(80), 'GOOD')
        self.assertEqual(get(65), 'NORMAL')
        self.assertEqual(get(50), 'WARNING')
        self.assertEqual(get(20), 'DANGER')

    def test_services_clean_day_scores_100_excellent(self):
        # 依据：结尾段“每日期望校准 2 次、维护 1 次”且
        #       “MP-AIR-001 负载 7/10=70% 处于最优区间不扣分”
        self.spec_rule('每日期望校准 2 次、维护 1 次', position='ending')
        self.spec_rule('处于最优区间不扣分', position='ending')
        self.create_clean_day()
        today = timezone.now().date()
        health_score_service.calculate_and_save_daily_scores(today)
        record = HealthScoreRecord.objects.get(
            score_date=today, monitoring_point=self.monitoring_point_A,
        )
        self.assertEqual(record.total_score, 100.0)
        self.assertEqual(record.risk_level, 'EXCELLENT')
        self.assertEqual(record.deduction, 0.0)

    def test_services_abnormal_temperature_creates_deduction_detail(self):
        # 依据：结尾段“每个启用指标每次采样异常默认扣 5 分（按维度权重折算）”
        self.spec_rule('按维度权重折算', position='ending')
        self.create_clean_day()
        self.create_inspection(temp_value=35)
        today = timezone.now().date()
        health_score_service.calculate_and_save_daily_scores(today)
        record = HealthScoreRecord.objects.get(
            score_date=today, monitoring_point=self.monitoring_point_A,
        )
        # 采样异常权重 30%，5 分折算为 1.5 分
        self.assertEqual(record.inspection_abnormal_count, 1)
        self.assertEqual(record.deduction, 1.5)
        self.assertEqual(record.total_score, 98.5)
        detail = record.details.get(source_type='inspection_abnormal')
        self.assertEqual(detail.score_value, 1.5)
        self.assertEqual(detail.inspection_item, self.item_temperature)

    def test_services_missing_calibration_and_maintenance_deducts_30(self):
        # 依据：结尾段默认权重“校准完成 15%、维护完成 15%”，空日扣满 30 分
        self.spec_rule('校准完成 15%', position='ending')
        today = timezone.now().date()
        health_score_service.calculate_and_save_daily_scores(today)
        record = HealthScoreRecord.objects.get(
            score_date=today, monitoring_point=self.monitoring_point_A,
        )
        self.assertEqual(record.deduction, 30.0)
        self.assertEqual(record.total_score, 70.0)
        self.assertEqual(record.risk_level, 'NORMAL')

    def test_services_capacity_ratio_70_in_optimal_range_no_deduction(self):
        # 依据：结尾段“负载容量最优区间为 60%~90%……70% 处于最优区间不扣分”
        rule = self.spec_rule('60%~90%', position='ending')
        self.assertIn('70%', rule)
        today = timezone.now().date()
        score_data = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, today,
        )
        self.assertEqual(score_data['dimension_counts']['capacity_ratio'], 70.0)
        self.assertNotIn('capacity_abnormal',
                         [d['source_type'] for d in score_data['details']])

    def test_services_open_incident_creates_deduction_with_severity(self):
        # 依据：结尾段默认权重“未处理事件 25%”
        self.spec_rule('未处理事件 25%', position='ending')
        self.create_clean_day()
        self.create_incident(severity='MEDIUM')
        today = timezone.now().date()
        health_score_service.calculate_and_save_daily_scores(today)
        record = HealthScoreRecord.objects.get(
            score_date=today, monitoring_point=self.monitoring_point_A,
        )
        self.assertEqual(record.open_incidents_count, 1)
        self.assertTrue(
            record.details.filter(source_type='open_incident').exists()
        )

    def test_services_total_score_clamped_to_0_100(self):
        # 依据：结尾段“总分始终限定在 0~100 区间”
        self.spec_rule('0~100 区间', position='ending')
        self.create_clean_day()
        today = timezone.now().date()
        health_score_service.calculate_and_save_daily_scores(today)
        record = HealthScoreRecord.objects.get(
            score_date=today, monitoring_point=self.monitoring_point_A,
        )
        self.assertGreaterEqual(record.total_score, 0)
        self.assertLessEqual(record.total_score, 100)
