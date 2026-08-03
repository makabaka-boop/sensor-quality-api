"""
api/export_service.py 单元测试
命名规范：test_export_service_<scenario>_<expected>
业务依据：结尾段日报导出规则（格式、必含列、状态着色展示）。
"""
import re
from datetime import timedelta
from io import BytesIO

from django.utils import timezone
from openpyxl import load_workbook

from api.export_service import export_service, ExportService
from .base import BaseSensorQualityTestCase


class DailyReportExportTest(BaseSensorQualityTestCase):
    def setUp(self):
        self.create_clean_day()
        self.today = timezone.now().date()

    def _load_excel(self, response):
        return load_workbook(BytesIO(response.content))

    def test_export_service_daily_excel_content_type_and_attachment(self):
        # 依据：结尾段“数据质量日报支持 excel 与 pdf 两种格式”
        self.spec_rule('excel 与 pdf 两种格式', position='ending')
        response = export_service.export_daily_report(self.today, 'excel')
        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        self.assertTrue(response.has_header('Content-Disposition'))

    def test_export_service_daily_pdf_returns_pdf_bytes(self):
        response = export_service.export_daily_report(self.today, 'pdf')
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_export_service_unified_entry_defaults_to_excel(self):
        response = export_service.export_daily_report(self.today)
        self.assertIn('spreadsheetml', response['Content-Type'])

    def test_export_service_daily_excel_contains_monitoring_point_code(self):
        # 依据：结尾段“日报内容必须包含监测点编号……”
        self.spec_rule('必须包含监测点编号', position='ending')
        response = export_service.export_daily_report(self.today, 'excel')
        wb = self._load_excel(response)
        texts = [
            str(cell.value) for row in wb.active.iter_rows()
            for cell in row if cell.value is not None
        ]
        self.assertTrue(any('MP-AIR-001' in t for t in texts))

    def test_export_service_daily_excel_contains_required_columns(self):
        # 依据：结尾段“必须包含监测点编号、采样完成率、质量评分与风险等级列”
        rule = self.spec_rule('采样完成率、质量评分与风险等级列', position='ending')
        self.assertIn('监测点编号', rule)
        response = export_service.export_daily_report(self.today, 'excel')
        wb = self._load_excel(response)
        texts = [
            str(cell.value) for row in wb.active.iter_rows()
            for cell in row if cell.value is not None
        ]
        for column in ['监测点编号', '采样完成率', '质量评分', '风险等级']:
            self.assertTrue(any(column in t for t in texts), f'缺少列: {column}')

    def test_export_service_daily_excel_contains_risk_level_display(self):
        # 依据：结尾段“以 risk_level_display 字段返回中文名称”
        self.spec_rule('risk_level_display', position='ending')
        from api.services import health_score_service
        health_score_service.calculate_and_save_daily_scores(self.today)  # 满分日 -> 优秀
        response = export_service.export_daily_report(self.today, 'excel')
        wb = self._load_excel(response)
        texts = [
            str(cell.value) for row in wb.active.iter_rows()
            for cell in row if cell.value is not None
        ]
        self.assertTrue(any('优秀' in t for t in texts))


class WeeklyReportExportTest(BaseSensorQualityTestCase):
    def test_export_service_weekly_excel_covers_seven_days(self):
        # 依据：中段“趋势结果按日期逐日返回数据点”（周报按日汇总 7 天）
        self.spec_rule('逐日返回数据点', position='middle')
        end_date = timezone.now().date()
        response = export_service.export_weekly_report(end_date, 'excel')
        wb = load_workbook(BytesIO(response.content))
        date_cells = {
            str(cell.value) for row in wb.active.iter_rows()
            for cell in row
            if cell.value is not None and re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(cell.value))
        }
        expected = {(end_date - timedelta(days=i)).isoformat() for i in range(7)}
        self.assertTrue(expected.issubset(date_cells))

    def test_export_service_weekly_pdf_returns_pdf(self):
        response = export_service.export_weekly_report(timezone.now().date(), 'pdf')
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_export_service_status_name_mapping_follows_spec(self):
        # 依据：中段整体状态展示规则（NORMAL/ATTENTION/WARNING/PARTIAL）
        self.spec_rule('整体状态展示规则', position='middle')
        names = ExportService.STATUS_NAMES
        self.assertEqual(names['NORMAL'], '正常')
        self.assertEqual(names['ATTENTION'], '需关注')
        self.assertEqual(names['WARNING'], '异常')
        self.assertEqual(names['PARTIAL'], '部分完成')
