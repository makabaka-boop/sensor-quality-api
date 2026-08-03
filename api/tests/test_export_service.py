"""
api/export_service.py 测试
覆盖 Excel/PDF 日报、周报导出以及统一分发方法。
"""
from email.message import Message
from email.header import decode_header as _decode_header
from io import BytesIO
from urllib.parse import unquote
import re
from django.utils import timezone
from datetime import timedelta
from openpyxl import load_workbook

from api.export_service import export_service
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


def _decode_filename(content_disposition):
    if not content_disposition:
        return ''
    decoded_parts = _decode_header(content_disposition)
    decoded = ''.join(
        part.decode(charset or 'utf-8') if isinstance(part, bytes) else str(part)
        for part, charset in decoded_parts
    )
    match = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', decoded, re.IGNORECASE)
    if match:
        return unquote(match.group(1))
    return decoded


class ExportDailyExcelTests(BaseTestCase):

    def setUp(self):
        super().setUp()
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])
        self.create_calibration_record(medium='标准气体', amount=2.0)
        self.create_maintenance_record(mtype='DAILY', duration=30)
        self.create_incident(title='导出测试异常', severity='LOW', status='OPEN')

    def test_export_daily_excel_response_headers(self):
        section = get_business_spec_section('Excel 日报使用 openpyxl')
        self.assertIn('spreadsheetml', section)
        self.assertIn('数据质量日报', section)

        response = export_service.export_daily_report_excel(self.today)
        self.assertEqual(response.status_code, 200)
        self.assertIn('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                      response['Content-Type'])
        filename = _decode_filename(response['Content-Disposition'])
        self.assertIn(f'数据质量日报_{self.today}.xlsx', filename)

    def test_export_daily_excel_workbook_content(self):
        response = export_service.export_daily_report_excel(self.today)
        wb = load_workbook(BytesIO(b''.join(response.streaming_content) if hasattr(response, 'streaming_content') else response.content))
        ws = wb.active
        self.assertIn('数据质量日报', ws['A1'].value)
        self.assertEqual(ws.title, f'数据质量日报_{self.today}')

        found_code = False
        for row in ws.iter_rows(values_only=True):
            if row and 'MP-AIR-001' in [str(c) for c in row if c is not None]:
                found_code = True
                break
        self.assertTrue(found_code)

    def test_export_daily_excel_monitoring_point_filter(self):
        response = export_service.export_daily_report_excel(
            self.today, self.monitoring_point_A.id,
        )
        self.assertEqual(response.status_code, 200)
        wb = load_workbook(BytesIO(response.content))
        ws = wb.active
        self.assertIsNotNone(ws)


class ExportDailyPdfTests(BaseTestCase):

    def setUp(self):
        super().setUp()
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 22.0},
        ])

    def test_export_daily_pdf_response_headers(self):
        section = get_business_spec_section('PDF 日报使用 reportlab')
        self.assertIn('application/pdf', section)

        response = export_service.export_daily_report_pdf(self.today)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        filename = _decode_filename(response['Content-Disposition'])
        self.assertIn(f'数据质量日报_{self.today}.pdf', filename)
        content = b''.join(response.streaming_content) if hasattr(response, 'streaming_content') else response.content
        self.assertTrue(content.startswith(b'%PDF'))


class ExportWeeklyTests(BaseTestCase):

    def setUp(self):
        super().setUp()
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 24.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])

    def test_export_weekly_excel(self):
        section = get_business_spec_section('周报路径')
        self.assertIn('周报', section)

        response = export_service.export_weekly_report_excel(self.today)
        self.assertEqual(response.status_code, 200)
        self.assertIn('spreadsheetml', response['Content-Type'])
        filename = _decode_filename(response['Content-Disposition'])
        self.assertIn('数据质量周报', filename)
        wb = load_workbook(BytesIO(response.content))
        ws = wb.active
        self.assertIn('每日汇总', ws.cell(row=5, column=1).value)

    def test_export_weekly_pdf(self):
        response = export_service.export_weekly_report_pdf(self.today)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        content = b''.join(response.streaming_content) if hasattr(response, 'streaming_content') else response.content
        self.assertTrue(content.startswith(b'%PDF'))


class ExportDispatcherTests(BaseTestCase):

    def test_export_daily_dispatch_formats(self):
        excel = export_service.export_daily_report(self.today, 'excel')
        self.assertIn('spreadsheetml', excel['Content-Type'])
        pdf = export_service.export_daily_report(self.today, 'pdf')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')

    def test_export_weekly_dispatch_formats(self):
        excel = export_service.export_weekly_report(self.today, 'excel')
        self.assertIn('spreadsheetml', excel['Content-Type'])
        pdf = export_service.export_weekly_report(self.today, 'pdf')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')

    def test_export_daily_default_is_excel(self):
        response = export_service.export_daily_report(self.today)
        self.assertIn('spreadsheetml', response['Content-Type'])
