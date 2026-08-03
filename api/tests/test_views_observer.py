"""
api/views_observer.py 测试
覆盖快照查询、趋势对比、仪表板、质量评分查看、人工调整（权限）、报表导出入口。
"""
from email.message import Message
from email.header import decode_header as _decode_header
from urllib.parse import unquote
import re
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from rest_framework import status

from api.models import (
    HealthScoreRecord, HealthScoreDetail, DailySnapshot, Incident,
)
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


def _decode_filename(content_disposition):
    """从 Content-Disposition 中解析 MIME 编码或明文的 filename。"""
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


class ViewsObserverSnapshotTests(BaseTestCase):

    def setUp(self):
        super().setUp()
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])

    def test_views_observer_snapshot_today_contains_required_fields(self):
        section = get_business_spec_section('overall_status')
        self.assertIn('NORMAL', section)
        self.assertIn('WARNING', section)

        url = reverse('snapshot-today')
        resp = self.observer_client.get(url, {'monitoring_point_id': self.monitoring_point_A.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        snap = resp.data['snapshot']
        self.assertIn('monitoring_point_snapshots', snap)
        point = snap['monitoring_point_snapshots'][0]
        self.assertEqual(point['monitoring_point_id'], self.monitoring_point_A.id)
        self.assertIn('overall_status', point)
        self.assertIn('inspection', point)
        self.assertIn('incidents', point)
        self.assertIn('health_score', point)
        self.assertEqual(point['inspection']['completed_items'], 2)
        self.assertEqual(point['inspection']['completion_rate'], 100.0)

    def test_views_observer_snapshot_daily_with_date(self):
        url = reverse('snapshot-daily')
        target = (timezone.now().date() - timedelta(days=1)).isoformat()
        resp = self.observer_client.get(url, {'date': target})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('snapshot', resp.data)

    def test_views_observer_snapshot_daily_invalid_date(self):
        url = reverse('snapshot-daily')
        resp = self.observer_client.get(url, {'date': 'not-a-date'})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_observer_snapshot_compare_returns_changes(self):
        section = get_business_spec_section('compare_snapshots')
        self.assertIn('completion_rate_change', section)

        url = reverse('snapshot-compare')
        d1 = (self.today - timedelta(days=2)).isoformat()
        d2 = (self.today - timedelta(days=1)).isoformat()
        resp = self.observer_client.get(url, {'date1': d1, 'date2': d2})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('summary', resp.data)
        self.assertIn('completion_rate_change', resp.data['summary'])

    def test_views_observer_snapshot_compare_missing_dates(self):
        url = reverse('snapshot-compare')
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_observer_snapshot_trend(self):
        section = get_business_spec_section('get_trend_data')
        self.assertIn('completion_rate', section)

        url = reverse('snapshot-trend')
        start = (self.today - timedelta(days=3)).isoformat()
        resp = self.observer_client.get(url, {
            'start_date': start, 'metric': 'completion_rate',
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['metric'], 'completion_rate')
        self.assertGreaterEqual(len(resp.data['trend_data']), 1)

    def test_views_observer_snapshot_trend_invalid_metric(self):
        url = reverse('snapshot-trend')
        resp = self.observer_client.get(url, {
            'start_date': self.today.isoformat(), 'metric': 'unknown',
        })
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_observer_snapshot_weekly_trend(self):
        url = reverse('snapshot-weekly-trend')
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data['trend_data']), 7)

    def test_views_observer_snapshot_rollback(self):
        section = get_business_spec_section('rollback 子接口返回历史日期快照')
        self.assertIn('历史日期快照', section)
        self.assertIn('当前日期快照', section)

        url = reverse('snapshot-rollback')
        target = (self.today - timedelta(days=2)).isoformat()
        resp = self.observer_client.get(url, {'date': target})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('historical_snapshot', resp.data)
        self.assertIn('current_snapshot', resp.data)
        self.assertIn('comparison', resp.data)

    def test_views_observer_snapshot_incident_timeline(self):
        incident = self.create_incident(title='快照异常')
        url = reverse('snapshot-incident-timeline')
        resp = self.observer_client.get(url, {'incident_id': incident.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('timeline', resp.data)

    def test_views_observer_snapshot_unauthenticated_401(self):
        url = reverse('snapshot-today')
        resp = self.api_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class ViewsObserverDashboardTests(BaseTestCase):

    def test_views_observer_dashboard_returns_summary(self):
        section = get_business_spec_section('仪表板返回')
        self.assertIn('health_score_summary', section)

        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
        ])
        url = reverse('dashboard')
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for field in ['today', 'today_snapshot', 'yesterday_snapshot',
                      'weekly_trend', 'open_incidents',
                      'health_score_summary', 'health_score_trend']:
            self.assertIn(field, resp.data)


class ViewsObserverHealthScoreTests(BaseTestCase):

    def test_views_observer_health_score_today_auto_calculates(self):
        section = get_business_spec_section('today_health_score 字段必须返回')
        self.assertIn('risk_level', section)

        url = reverse('healthscore-today')
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('records', resp.data)
        self.assertTrue(HealthScoreRecord.objects.filter(score_date=self.today).exists())

    def test_views_observer_health_score_list_filter_by_risk_level(self):
        HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=50, base_score=100, deduction=50, risk_level='WARNING',
        )
        url = reverse('healthscore-list')
        resp = self.observer_client.get(url, {'risk_level': 'WARNING'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for r in resp.data['results']:
            self.assertEqual(r['risk_level'], 'WARNING')

    def test_views_observer_health_score_details(self):
        record = HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=80, base_score=100, deduction=20, risk_level='GOOD',
        )
        HealthScoreDetail.objects.create(
            score_record=record, score_type='DEDUCTION',
            source_type='inspection_abnormal', score_value=10, description='温度异常',
        )
        url = reverse('healthscore-details', args=[record.id])
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data['details']), 1)

    def test_views_observer_health_score_trend(self):
        url = reverse('healthscore-trend')
        start = (self.today - timedelta(days=3)).isoformat()
        resp = self.observer_client.get(url, {'start_date': start})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('trend_data', resp.data)

    def test_views_observer_health_score_recalculate_forbidden_for_observer(self):
        url = reverse('healthscore-recalculate')
        resp = self.observer_client.post(url, {'date': self.today.isoformat()}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_observer_health_score_recalculate_allowed_for_admin(self):
        url = reverse('healthscore-recalculate')
        resp = self.admin_client.post(url, {'date': self.today.isoformat()}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('records_count', resp.data)

    def test_views_observer_manual_adjust_forbidden_for_observer(self):
        record = HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=90, base_score=100, deduction=10, risk_level='EXCELLENT',
        )
        url = reverse('healthscore-manual-adjust', args=[record.id])
        resp = self.observer_client.post(url, {
            'score_value': -5, 'description': '违规扣分',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_observer_manual_adjust_admin_updates_score(self):
        section = get_business_spec_section('manual-adjust')
        self.assertIn('score_value', section)
        self.assertIn('description', section)

        record = HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=90, base_score=100, deduction=10, risk_level='EXCELLENT',
        )
        url = reverse('healthscore-manual-adjust', args=[record.id])
        resp = self.admin_client.post(url, {
            'score_value': -5, 'description': '人工核减5分',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        record.refresh_from_db()
        self.assertEqual(record.total_score, 85.0)
        self.assertEqual(record.deduction, 15.0)
        self.assertTrue(
            HealthScoreDetail.objects.filter(
                score_record=record, source_type='manual_adjust',
            ).exists()
        )

    def test_views_observer_manual_adjust_positive_adds(self):
        record = HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=80, base_score=100, deduction=20, addition=0, risk_level='GOOD',
        )
        url = reverse('healthscore-manual-adjust', args=[record.id])
        resp = self.admin_client.post(url, {
            'score_value': 5, 'description': '人工嘉奖',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        record.refresh_from_db()
        self.assertEqual(record.total_score, 85.0)
        self.assertEqual(record.addition, 5.0)


class ViewsObserverHealthScoreDetailTests(BaseTestCase):

    def test_views_observer_score_detail_list_filter(self):
        record = HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=70, base_score=100, deduction=30, risk_level='NORMAL',
        )
        HealthScoreDetail.objects.create(
            score_record=record, score_type='DEDUCTION',
            source_type='open_incident', score_value=10, description='未处理事件',
        )
        url = reverse('healthscoredetail-list')
        resp = self.observer_client.get(url, {
            'score_record_id': record.id, 'source_type': 'open_incident',
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data['results']), 1)

    def test_views_observer_score_detail_update_rectification(self):
        record = HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=70, base_score=100, deduction=30, risk_level='NORMAL',
        )
        detail = HealthScoreDetail.objects.create(
            score_record=record, score_type='DEDUCTION',
            source_type='inspection_abnormal', score_value=5, description='温度异常',
        )
        url = reverse('healthscoredetail-update-rectification', args=[detail.id])
        resp = self.field_client.post(url, {'rectification_status': 'rectified'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        detail.refresh_from_db()
        self.assertEqual(detail.rectification_status, 'rectified')
        self.assertIsNotNone(detail.rectified_at)


class ViewsObserverReportTests(BaseTestCase):

    def test_views_observer_report_daily_excel(self):
        section = get_business_spec_section('数据质量日报导出路径')
        self.assertIn('excel', section)
        self.assertIn('pdf', section)

        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
        ])
        url = reverse('report-daily')
        resp = self.observer_client.get(url, {'file_format': 'excel'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('spreadsheetml', resp['Content-Type'])
        filename = _decode_filename(resp['Content-Disposition'])
        self.assertIn('数据质量日报', filename)

    def test_views_observer_report_daily_pdf(self):
        url = reverse('report-daily')
        resp = self.observer_client.get(url, {'file_format': 'pdf'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp['Content-Type'], 'application/pdf')

    def test_views_observer_report_invalid_format(self):
        url = reverse('report-daily')
        resp = self.observer_client.get(url, {'file_format': 'word'})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_observer_report_weekly_excel(self):
        url = reverse('report-weekly')
        resp = self.observer_client.get(url, {'file_format': 'excel'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        filename = _decode_filename(resp['Content-Disposition'])
        self.assertIn('数据质量周报', filename)

    def test_views_observer_report_field_worker_forbidden(self):
        section = get_business_spec_section('平台配置员和质量分析员可导出')
        self.assertIn('数据采集员不可导出', section)

        url = reverse('report-daily')
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_observer_report_available_dates(self):
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
        ])
        url = reverse('report-available-dates')
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('available_dates', resp.data)
        self.assertIn(self.today.isoformat(), resp.data['available_dates'])

    def test_views_observer_daily_snapshot_cache_for_history(self):
        section = get_business_spec_section('历史日期')
        self.assertIn('DailySnapshot', section)

        past = self.today - timedelta(days=5)
        DailySnapshot.objects.create(
            snapshot_date=past, monitoring_point_filter_key='all',
            data={'date': past.isoformat(), 'cached': True,
                  'total_monitoring_points': 0, 'monitoring_point_snapshots': []},
        )
        url = reverse('snapshot-daily')
        resp = self.observer_client.get(url, {'date': past.isoformat()})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data['snapshot'].get('cached'))
