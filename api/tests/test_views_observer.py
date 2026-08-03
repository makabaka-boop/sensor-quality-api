"""
api/views_observer.py 接口测试
命名规范：test_views_observer_<scenario>_<expected>
业务依据：中段（快照缓存/趋势对比/整体状态规则）、
结尾段（评分、日报导出、人工调整、风险等级展示）。
"""
from datetime import timedelta

from django.utils import timezone

from api.models import HealthScoreRecord
from api.services import health_score_service
from .base import BaseSensorQualityTestCase


class SnapshotViewTest(BaseSensorQualityTestCase):
    def test_views_observer_daily_snapshot_contains_overall_status(self):
        # 依据：中段“整体状态展示规则”与开头段契约字段 overall_status
        self.spec_rule('整体状态展示规则', position='middle')
        self.spec_rule('overall_status', position='opening')
        self.create_inspection()
        today = timezone.now().date().isoformat()
        response = self.as_observer().get(f'/api/snapshots/daily/?date={today}')
        self.assertEqual(response.status_code, 200)
        snaps = response.data['snapshot']['monitoring_point_snapshots']
        self.assertEqual(len(snaps), 1)
        self.assertIn('overall_status', snaps[0])

    def test_views_observer_full_completion_day_snapshot_status_normal(self):
        # 依据：中段“采样完成率达到 100% 且无异常时 overall_status 为 NORMAL”
        self.spec_rule('为 NORMAL', position='middle')
        self.create_inspection(temp_value=25)  # TEMP + STATUS 全部完成且无异常
        today = timezone.now().date().isoformat()
        response = self.as_observer().get(f'/api/snapshots/daily/?date={today}')
        snap = response.data['snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(snap['inspection']['completion_rate'], 100.0)
        self.assertEqual(snap['overall_status'], 'NORMAL')

    def test_views_observer_abnormal_day_snapshot_status_warning(self):
        # 依据：中段“存在待处理事件或采样异常时 overall_status 为 WARNING”
        self.spec_rule('为 WARNING', position='middle')
        self.create_inspection(temp_value=35)
        today = timezone.now().date().isoformat()
        response = self.as_observer().get(f'/api/snapshots/daily/?date={today}')
        snap = response.data['snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(snap['overall_status'], 'WARNING')
        self.assertEqual(snap['inspection']['abnormal_count'], 1)

    def test_views_observer_low_completion_snapshot_status_attention(self):
        # 依据：中段“采样完成率低于 80% 且无异常时 overall_status 为 ATTENTION”
        self.spec_rule('为 ATTENTION', position='middle')
        self.create_inspection(temp_value=25, include_status=False)
        today = timezone.now().date().isoformat()
        response = self.as_observer().get(f'/api/snapshots/daily/?date={today}')
        snap = response.data['snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(snap['inspection']['completion_rate'], 50.0)
        self.assertEqual(snap['overall_status'], 'ATTENTION')

    def test_views_observer_compare_returns_three_change_metrics(self):
        # 依据：中段快照对比规则三项差异指标
        rule = self.spec_rule('completion_rate_change', position='middle')
        self.assertIn('open_incidents_change', rule)
        self.assertIn('abnormal_count_change', rule)
        today = timezone.now().date()
        yesterday = today - timedelta(days=1)
        self.create_inspection(when=self.aware_dt(yesterday), include_status=False)
        self.create_inspection(when=self.aware_dt(today))
        response = self.as_observer().get(
            f'/api/snapshots/compare/?date1={yesterday}&date2={today}'
        )
        self.assertEqual(response.status_code, 200)
        summary = response.data['summary']
        self.assertIn('completion_rate_change', summary)
        self.assertIn('open_incidents_change', summary)
        self.assertIn('abnormal_count_change', summary)
        self.assertEqual(summary['completion_rate_change'], 50.0)

    def test_views_observer_trend_invalid_metric_returns_400(self):
        # 依据：中段“传入其他值返回 400”
        self.spec_rule('传入其他值返回 400', position='middle')
        today = timezone.now().date().isoformat()
        response = self.as_observer().get(
            f'/api/snapshots/trend/?start_date={today}&metric=not_a_metric'
        )
        self.assertEqual(response.status_code, 400)

    def test_views_observer_trend_valid_metric_returns_daily_points(self):
        # 依据：中段“趋势结果按日期逐日返回数据点”
        self.spec_rule('逐日返回数据点', position='middle')
        today = timezone.now().date()
        start = (today - timedelta(days=2)).isoformat()
        response = self.as_observer().get(
            f'/api/snapshots/trend/?start_date={start}&metric=completion_rate'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['trend_data']), 3)


class HealthScoreViewTest(BaseSensorQualityTestCase):
    def test_views_observer_health_score_today_contains_risk_level(self):
        # 依据：结尾段“接口以 risk_level 字段返回等级编码”
        self.spec_rule('risk_level 字段返回', position='ending')
        self.create_inspection()
        response = self.as_observer().get('/api/health-scores/today/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['records']), 1)
        record = response.data['records'][0]
        self.assertIn('risk_level', record)
        self.assertIn('risk_level_display', record)
        self.assertIn(record['risk_level'],
                      ['EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER'])

    def test_views_observer_daily_score_out_of_range_day_shows_deduction(self):
        # 依据：结尾段“每个启用指标每次采样异常默认扣 5 分（按维度权重折算）”
        self.spec_rule('默认扣 5 分', position='ending')
        self.create_inspection(temp_value=35)
        today = timezone.now().date()
        health_score_service.calculate_and_save_daily_scores(today)
        record = HealthScoreRecord.objects.get(
            score_date=today, monitoring_point=self.monitoring_point_A,
        )
        self.assertGreater(record.deduction, 0)
        self.assertEqual(record.inspection_abnormal_count, 1)

    def test_views_observer_manual_adjust_by_observer_returns_403(self):
        # 依据：结尾段“质量分析员请求人工调整返回 403”
        self.spec_rule('人工调整返回 403', position='ending')
        today = timezone.now().date()
        health_score_service.calculate_and_save_daily_scores(today)
        record = HealthScoreRecord.objects.get(
            score_date=today, monitoring_point=self.monitoring_point_A,
        )
        response = self.as_observer().post(
            f'/api/health-scores/{record.id}/manual-adjust/',
            {'score_value': 5, 'description': '尝试调整'}, format='json',
        )
        self.assertEqual(response.status_code, 403)

    def test_views_observer_manual_adjust_by_admin_updates_score_and_risk(self):
        # 依据：结尾段“仅平台配置员可执行人工调整，score_value 正数加分、负数扣分，
        #       调整后总分重新限定在 0~100 并同步重算 risk_level”
        self.spec_rule('score_value 正数加分、负数扣分', position='ending')
        self.spec_rule('WARNING 对应 40~60 分', position='ending')
        today = timezone.now().date()
        health_score_service.calculate_and_save_daily_scores(today)  # 空日得分 70（NORMAL）
        record = HealthScoreRecord.objects.get(
            score_date=today, monitoring_point=self.monitoring_point_A,
        )
        self.assertEqual(record.total_score, 70.0)
        response = self.as_admin().post(
            f'/api/health-scores/{record.id}/manual-adjust/',
            {'score_value': -15, 'description': '验收扣减'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['new_score'], 55.0)
        self.assertEqual(response.data['risk_level'], 'WARNING')
        detail = record.details.get(source_type='manual_adjust')
        self.assertEqual(detail.rectification_status, 'rectified')

    def test_views_observer_anonymous_health_score_returns_401(self):
        from rest_framework.test import APIClient
        response = APIClient().get('/api/health-scores/today/')
        self.assertEqual(response.status_code, 401)


class ReportViewTest(BaseSensorQualityTestCase):
    def test_views_observer_report_daily_excel_returns_xlsx(self):
        # 依据：结尾段“数据质量日报支持 excel 与 pdf 两种格式，
        #       仅平台配置员与质量分析员可导出”
        self.spec_rule('仅平台配置员与质量分析员', position='ending')
        today = timezone.now().date().isoformat()
        response = self.as_observer().get(
            f'/api/reports/daily/?date={today}&file_format=excel'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    def test_views_observer_report_daily_pdf_returns_pdf(self):
        today = timezone.now().date().isoformat()
        response = self.as_observer().get(
            f'/api/reports/daily/?date={today}&file_format=pdf'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')

    def test_views_observer_field_worker_export_report_returns_403(self):
        # 依据：结尾段“数据采集员请求导出接口将被拒绝（403）”
        self.spec_rule('导出接口将被拒绝（403）', position='ending')
        today = timezone.now().date().isoformat()
        response = self.as_field().get(
            f'/api/reports/daily/?date={today}&file_format=excel'
        )
        self.assertEqual(response.status_code, 403)
