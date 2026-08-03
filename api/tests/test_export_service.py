"""api/export_service.py 数据质量日报导出测试。

业务依据来自《业务说明》tail 段【日报导出-格式】：
- excel content-type 为 application/vnd.openxmlformats-officedocument.spreadsheetml.sheet
- pdf content-type 为 application/pdf 且字节流以 %PDF 开头
"""
from django.utils import timezone

from api.export_service import export_service
from api.models import InspectionRecord, InspectionItemValue
from api.tests.base import ServiceTestCase
from api.tests.business_spec import spec_rule

EXCEL_CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


class ExportServiceDailyReportTest(ServiceTestCase):
    """日报导出。业务依据：tail 段【日报导出-格式】。"""

    def setUp(self):
        self.rule = spec_rule('日报导出-格式', position='tail')
        # 造一点当日数据，让报表有内容
        record = InspectionRecord.objects.create(
            monitoring_point=self.monitoring_point_A, inspector=self.field_user,
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_temperature,
            numeric_value=25, is_abnormal=False,
        )

    def test_export_daily_report_excel_returns_spreadsheet_content_type(self):
        # 业务依据：excel content-type 为 spreadsheetml.sheet
        spec_rule('spreadsheetml.sheet', position='tail')
        response = export_service.export_daily_report(
            timezone.now().date(), format_type='excel',
        )
        self.assertEqual(response['Content-Type'], EXCEL_CONTENT_TYPE)
        self.assertGreater(len(response.content), 0)

    def test_export_daily_report_excel_has_xlsx_zip_signature(self):
        # xlsx 本质是 zip，字节以 PK 开头
        response = export_service.export_daily_report(
            timezone.now().date(), format_type='excel',
        )
        self.assertEqual(response.content[:2], b'PK')

    def test_export_daily_report_pdf_returns_pdf_content_type(self):
        # 业务依据：pdf content-type 为 application/pdf
        rule = spec_rule('application/pdf', position='tail')
        self.assertIn('application/pdf', rule)
        response = export_service.export_daily_report(
            timezone.now().date(), format_type='pdf',
        )
        self.assertEqual(response['Content-Type'], 'application/pdf')

    def test_export_daily_report_pdf_starts_with_pdf_magic(self):
        # 业务依据：pdf 字节流以 %PDF 开头
        spec_rule('以 %PDF 开头', position='tail')
        response = export_service.export_daily_report(
            timezone.now().date(), format_type='pdf',
        )
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_export_daily_report_scoped_to_single_monitoring_point(self):
        response = export_service.export_daily_report(
            timezone.now().date(), format_type='excel',
            monitoring_point_id=self.monitoring_point_A.id,
        )
        self.assertEqual(response['Content-Type'], EXCEL_CONTENT_TYPE)
        self.assertGreater(len(response.content), 0)


class ExportServiceWeeklyReportTest(ServiceTestCase):
    """周报导出复用同样的格式口径。业务依据：tail 段【日报导出-格式】。"""

    def test_export_weekly_report_excel_returns_spreadsheet_content_type(self):
        spec_rule('日报导出-格式', position='tail')
        response = export_service.export_weekly_report(
            timezone.now().date(), format_type='excel',
        )
        self.assertEqual(response['Content-Type'], EXCEL_CONTENT_TYPE)
        self.assertGreater(len(response.content), 0)

    def test_export_weekly_report_pdf_starts_with_pdf_magic(self):
        spec_rule('以 %PDF 开头', position='tail')
        response = export_service.export_weekly_report(
            timezone.now().date(), format_type='pdf',
        )
        self.assertTrue(response.content.startswith(b'%PDF'))
