"""
管理端验收：质量评分与数据质量日报专项测试
覆盖：
  - HealthScoreRecord / HealthScoreDetail 扣分明细与风险等级
  - HealthScoreViewSet.recalculate / manual_adjust / dashboard_summary
  - ExportService.export_daily_report_excel / pdf
场景：MP-AIR-001 当日 TEMP 异常、存在未处理事件、校准缺失、维护缺失、容量占比 70%。
业务依据引用 BUSINESS_SPEC_TEXT 结尾的评分与导出口径。
"""
from io import BytesIO

from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework import status

from api.models import (
    HealthScoreRecord, HealthScoreDetail, Incident,
)
from api.serializers import MonitoringPointSerializer
from api.services import health_score_service
from api.export_service import export_service
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


class HealthScoreDeductionScenarioMixin:
    """构造扣分场景：TEMP 异常 + 未处理事件 + 校准/维护缺失 + 容量 70%。"""

    def build_deduction_scenario(self, temp_value=100.0, incident_severity='HIGH',
                                 create_calibration=False, create_maintenance=False):
        # 容量 current_count=7 / capacity=10 => 70%，处于最优区间，不扣分
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': temp_value},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])
        self.create_incident(
            title='TEMP 越限未处理',
            description='高温持续',
            severity=incident_severity,
            status='OPEN',
        )
        if create_calibration:
            self.create_calibration_record(amount=1.0)
        if create_maintenance:
            self.create_maintenance_record(mtype='DAILY', duration=20)
        return health_score_service.calculate_and_save_daily_scores(
            self.today, self.monitoring_point_A.id,
        )[0]


class HealthScoreRecordDetailTests(HealthScoreDeductionScenarioMixin, BaseTestCase):

    def test_score_business_rule_from_tail_section(self):
        section = get_business_spec_section('质量评分基础分为 100 分')
        self.assertIn('inspection_abnormal', section)
        self.assertIn('open_incidents', section)
        self.assertIn('calibration_completion', section)
        self.assertIn('maintenance_completion', section)
        self.assertIn('capacity_ratio', section)

    def test_score_record_deduction_breakdown_covers_all_dimensions(self):
        record = self.build_deduction_scenario()
        self.assertTrue(record.is_calculated)
        self.assertGreater(record.deduction, 0)
        self.assertLess(record.total_score, 100)
        self.assertGreaterEqual(record.total_score, 0)

        self.assertEqual(record.inspection_abnormal_count, 1)
        self.assertEqual(record.open_incidents_count, 1)
        self.assertEqual(record.calibration_completion_rate, 0)
        self.assertEqual(record.maintenance_completion_rate, 0)
        self.assertEqual(record.capacity_ratio, 70.0)

        detail_types = set(record.details.values_list('source_type', flat=True))
        self.assertIn('inspection_abnormal', detail_types)
        self.assertIn('open_incident', detail_types)
        self.assertIn('calibration_incomplete', detail_types)
        self.assertIn('maintenance_incomplete', detail_types)
        # 70% 在 60-90 最优区间，不应有容量扣分
        self.assertNotIn('capacity_abnormal', detail_types)

    def test_score_detail_sum_matches_record_deduction(self):
        record = self.build_deduction_scenario()
        deduction_sum = sum(
            d.score_value for d in record.details.filter(score_type='DEDUCTION')
        )
        self.assertAlmostEqual(deduction_sum, record.deduction, places=1)

    def test_score_risk_level_consistent_with_thresholds(self):
        section = get_business_spec_section('EXCELLENT 优秀：90')
        self.assertIn('WARNING', section)
        self.assertIn('DANGER', section)

        record = self.build_deduction_scenario(incident_severity='CRITICAL')
        self.assertTrue(HealthScoreDetail.objects.filter(
            score_record=record, source_type='open_incident',
        ).exists())
        self.assertIn(record.risk_level,
                      {'EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER'})
        self.assertEqual(record.get_risk_level_display_cn(),
                         dict(HealthScoreRecord.RiskLevel.choices)[record.risk_level])

    def test_score_perfect_day_no_deduction(self):
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])
        self.create_calibration_record(amount=1.0)
        self.create_calibration_record(amount=1.0)
        self.create_maintenance_record(mtype='DAILY', duration=20)
        record = health_score_service.calculate_and_save_daily_scores(
            self.today, self.monitoring_point_A.id,
        )[0]
        self.assertEqual(record.deduction, 0)
        self.assertEqual(record.total_score, 100)
        self.assertEqual(record.risk_level, 'EXCELLENT')

    def test_capacity_abnormal_when_overloaded(self):
        self.monitoring_point_A.current_count = 10
        self.monitoring_point_A.save()
        record = health_score_service.calculate_monitoring_point_score(
            self.monitoring_point_A, self.today,
        )
        self.assertGreater(record['deduction'], 0)
        self.assertEqual(record['dimension_counts']['capacity_ratio'], 100.0)


class HealthScoreViewSetTests(HealthScoreDeductionScenarioMixin, BaseTestCase):

    def test_views_recalculate_by_admin(self):
        section = get_business_spec_section('重新计算评分')
        self.assertIn('重新计算评分', section)
        self.build_deduction_scenario()
        url = reverse('healthscore-recalculate')
        resp = self.admin_client.post(url, {
            'date': self.today.isoformat(),
            'monitoring_point_id': self.monitoring_point_A.id,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertIn('records_count', resp.data)
        self.assertEqual(resp.data['records_count'], 1)
        self.assertTrue(HealthScoreRecord.objects.filter(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
        ).exists())

    def test_views_recalculate_forbidden_for_observer(self):
        url = reverse('healthscore-recalculate')
        resp = self.observer_client.post(url, {
            'date': self.today.isoformat(),
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_manual_adjust_by_admin_updates_score(self):
        section = get_business_spec_section('manual-adjust')
        self.assertIn('score_value', section)
        self.assertIn('description', section)
        record = self.build_deduction_scenario()
        before = record.total_score
        url = reverse('healthscore-manual-adjust', args=[record.id])
        resp = self.admin_client.post(url, {
            'score_value': -5, 'description': '管理端核减5分',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        record.refresh_from_db()
        self.assertEqual(record.total_score, round(max(0, before - 5), 2))
        self.assertTrue(HealthScoreDetail.objects.filter(
            score_record=record, source_type='manual_adjust',
            score_type='DEDUCTION',
        ).exists())
        self.assertEqual(resp.data['new_score'], record.total_score)

    def test_views_manual_adjust_positive_addition(self):
        record = self.build_deduction_scenario()
        url = reverse('healthscore-manual-adjust', args=[record.id])
        resp = self.admin_client.post(url, {
            'score_value': 3, 'description': '嘉奖',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        record.refresh_from_db()
        self.assertGreater(record.addition, 0)
        self.assertTrue(HealthScoreDetail.objects.filter(
            score_record=record, source_type='manual_adjust',
            score_type='ADDITION',
        ).exists())

    def test_views_manual_adjust_forbidden_for_observer(self):
        record = self.build_deduction_scenario()
        url = reverse('healthscore-manual-adjust', args=[record.id])
        resp = self.observer_client.post(url, {
            'score_value': -5, 'description': '越权',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_manual_adjust_forbidden_for_field_worker(self):
        record = self.build_deduction_scenario()
        url = reverse('healthscore-manual-adjust', args=[record.id])
        resp = self.field_client.post(url, {
            'score_value': -5, 'description': '越权',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_dashboard_summary_consistent_with_record(self):
        section = get_business_spec_section('仪表板返回')
        self.assertIn('health_score_summary', section)
        record = self.build_deduction_scenario()
        url = reverse('healthscore-dashboard-summary')
        resp = self.admin_client.get(url, {'date': self.today.isoformat()})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['date'], self.today.isoformat())
        self.assertEqual(resp.data['total_monitoring_points'], 1)
        self.assertAlmostEqual(
            resp.data['average_score'], record.total_score, places=1,
        )
        self.assertIn(record.get_risk_level_display(),
                      resp.data['risk_distribution'])
        self.assertEqual(len(resp.data['top_issues']), 1)
        issue = resp.data['top_issues'][0]
        self.assertEqual(issue['monitoring_point_code'], 'MP-AIR-001')
        self.assertEqual(issue['risk_level'], record.risk_level)

    def test_views_today_health_score_in_monitoring_point_serializer(self):
        record = self.build_deduction_scenario()
        data = MonitoringPointSerializer(self.monitoring_point_A).data
        self.assertIsNotNone(data['today_health_score'])
        self.assertEqual(data['today_health_score']['total_score'],
                         record.total_score)
        self.assertEqual(data['today_health_score']['risk_level'],
                         record.risk_level)
        self.assertEqual(data['today_health_score']['deduction'],
                         record.deduction)

    def test_views_health_score_details_endpoint(self):
        record = self.build_deduction_scenario()
        url = reverse('healthscore-details', args=[record.id])
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['risk_level'], record.risk_level)
        self.assertGreater(len(resp.data['details']), 0)

    def test_views_health_score_list_filter_by_risk_level(self):
        self.build_deduction_scenario()
        record = HealthScoreRecord.objects.get(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
        )
        url = reverse('healthscore-list')
        resp = self.observer_client.get(url, {'risk_level': record.risk_level})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for row in resp.data['results']:
            self.assertEqual(row['risk_level'], record.risk_level)


class DailyReportExportTests(HealthScoreDeductionScenarioMixin, BaseTestCase):

    def _excel_rows(self, response):
        wb = load_workbook(BytesIO(response.content))
        ws = wb.active
        return [
            [c for c in row if c is not None]
            for row in ws.iter_rows(values_only=True)
        ]

    def test_export_excel_contains_required_content(self):
        section = get_business_spec_section('Excel 日报使用 openpyxl')
        self.assertIn('监测点详情', section)
        self.assertIn('质量异常详情', section)

        self.build_deduction_scenario()
        response = export_service.export_daily_report_excel(
            self.today, self.monitoring_point_A.id,
        )
        self.assertEqual(response.status_code, 200)
        flat = ' '.join(
            str(cell) for row in self._excel_rows(response) for cell in row
        )
        self.assertIn('MP-AIR-001', flat)
        self.assertIn('平均质量评分', flat)
        self.assertIn('整体状态', flat)
        # 异常事件标题应出现在质量异常详情
        self.assertIn('TEMP 越限未处理', flat)
        record = HealthScoreRecord.objects.get(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
        )
        self.assertIn(record.get_risk_level_display(), flat)

    def test_export_excel_contains_risk_distribution(self):
        section = get_business_spec_section('风险等级在')
        self.assertIn('风险等级', section)
        self.build_deduction_scenario()
        response = export_service.export_daily_report_excel(self.today)
        flat = ' '.join(
            str(cell) for row in self._excel_rows(response) for cell in row
        )
        self.assertIn('风险分布', flat)
        self.assertIn('平均质量评分', flat)

    def test_export_pdf_contains_required_content(self):
        import re
        import zlib
        section = get_business_spec_section('PDF 日报使用 reportlab')
        self.assertIn('application/pdf', section)
        self.build_deduction_scenario()
        response = export_service.export_daily_report_pdf(
            self.today, self.monitoring_point_A.id,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        content = b''.join(response.streaming_content) if hasattr(
            response, 'streaming_content') else response.content
        self.assertTrue(content.startswith(b'%PDF'))
        self.assertIn(b'%%EOF', content)

        decoded_parts = []
        for match in re.finditer(rb'stream\r?\n(.*?)endstream',
                                  content, re.DOTALL):
            raw = match.group(1).strip()
            try:
                import base64
                de85 = base64.a85decode(raw, adobe=True)
                decoded_parts.append(zlib.decompress(de85))
            except Exception:
                try:
                    decoded_parts.append(zlib.decompress(raw))
                except zlib.error:
                    decoded_parts.append(raw)
        decoded = b''.join(decoded_parts)
        self.assertIn(b'MP-AIR-001', decoded)

    def test_export_dispatch_formats(self):
        self.build_deduction_scenario()
        excel = export_service.export_daily_report(self.today, 'excel')
        self.assertIn('spreadsheetml', excel['Content-Type'])
        pdf = export_service.export_daily_report(self.today, 'pdf')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')

    def test_export_report_endpoint_permissions(self):
        self.build_deduction_scenario()
        url = reverse('report-daily')

        resp = self.observer_client.get(url, {'file_format': 'excel'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        resp = self.admin_client.get(url, {'file_format': 'pdf'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        section = get_business_spec_section('数据采集员不可导出')
        self.assertIn('数据采集员不可导出', section)
        resp = self.field_client.get(url, {'file_format': 'excel'})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
