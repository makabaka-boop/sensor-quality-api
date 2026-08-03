"""api/views_observer.py 质量分析员查询接口测试。

业务依据来自《业务说明》：
- middle 段【快照缓存】【快照指标】【趋势对比】：快照、趋势、对比
- tail 段【风险等级】【人工调整】【重算-权限】：评分展示、人工调整、权限
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status

from api.models import HealthScoreRecord, InspectionRecord, InspectionItemValue
from api.tests.base import ApiTestCase
from api.tests.business_spec import spec_rule


class ViewsObserverSnapshotTest(ApiTestCase):
    """快照查询接口。业务依据：middle 段【快照指标】overall_status。"""

    def _make_abnormal_sample(self):
        record = InspectionRecord.objects.create(
            monitoring_point=self.monitoring_point_A, inspector=self.field_user,
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_temperature,
            numeric_value=35, is_abnormal=True,
        )

    def test_views_observer_today_snapshot_returns_200(self):
        spec_rule('快照指标', position='middle')
        self.as_observer()
        resp = self.client.get('/api/snapshots/today/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('snapshot', resp.data)

    def test_views_observer_snapshot_reports_overall_status(self):
        # 业务依据：存在异常项时 overall_status 为 WARNING
        rule = spec_rule('整体状态', position='middle')
        self.assertIn('WARNING', rule)
        self._make_abnormal_sample()
        self.as_observer()
        resp = self.client.get('/api/snapshots/today/')
        snap = resp.data['snapshot']['monitoring_point_snapshots'][0]
        self.assertIn('overall_status', snap)
        self.assertEqual(snap['overall_status'], 'WARNING')

    def test_views_observer_snapshot_contains_abnormal_count(self):
        # 业务依据：快照包含 abnormal_count
        spec_rule('异常数量 abnormal_count', position='middle')
        self._make_abnormal_sample()
        self.as_observer()
        resp = self.client.get('/api/snapshots/today/')
        snap = resp.data['snapshot']['monitoring_point_snapshots'][0]
        self.assertEqual(snap['inspection']['abnormal_count'], 1)

    def test_views_observer_snapshot_unauthenticated_returns_401(self):
        self.logout()
        resp = self.client.get('/api/snapshots/today/')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class ViewsObserverTrendCompareTest(ApiTestCase):
    """趋势与对比接口。业务依据：middle 段【趋势对比-口径】。"""

    def test_views_observer_trend_requires_start_date(self):
        spec_rule('趋势对比-口径', position='middle')
        self.as_observer()
        resp = self.client.get('/api/snapshots/trend/')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_observer_trend_invalid_metric_returns_400(self):
        self.as_observer()
        today = timezone.now().date().isoformat()
        resp = self.client.get(f'/api/snapshots/trend/?start_date={today}&metric=bogus')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_observer_trend_returns_daily_series(self):
        # 业务依据：趋势接口按天逐日计算指定 metric
        spec_rule('趋势对比-口径', position='middle')
        self.as_observer()
        end = timezone.now().date()
        start = end - timedelta(days=2)
        resp = self.client.get(
            f'/api/snapshots/trend/?start_date={start.isoformat()}&end_date={end.isoformat()}&metric=completion_rate'
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data['trend_data']), 3)

    def test_views_observer_compare_requires_two_dates(self):
        self.as_observer()
        resp = self.client.get('/api/snapshots/compare/?date1=2026-08-01')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class ViewsObserverHealthScoreTest(ApiTestCase):
    """质量评分查看。业务依据：tail 段【风险等级-一致展示】。"""

    def _make_score(self, total_score=82.0, risk_level='GOOD', date=None):
        return HealthScoreRecord.objects.create(
            score_date=date or timezone.now().date(),
            monitoring_point=self.monitoring_point_A,
            total_score=total_score, base_score=100.0, risk_level=risk_level,
        )

    def test_views_observer_health_score_list_shows_risk_level(self):
        # 业务依据：评分列表一致展示 risk_level
        spec_rule('风险等级-一致展示', position='tail')
        self._make_score()
        self.as_observer()
        resp = self.client.get('/api/health-scores/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        results = resp.data['results'] if 'results' in resp.data else resp.data
        self.assertEqual(results[0]['risk_level'], 'GOOD')

    def test_views_observer_health_score_filter_by_risk_level(self):
        self._make_score(total_score=30.0, risk_level='DANGER')
        self.as_observer()
        resp = self.client.get('/api/health-scores/?risk_level=DANGER')
        results = resp.data['results'] if 'results' in resp.data else resp.data
        self.assertTrue(all(r['risk_level'] == 'DANGER' for r in results))
        self.assertEqual(len(results), 1)

    def test_views_observer_dashboard_summary_returns_risk_distribution(self):
        # 业务依据：仪表盘汇总一致展示 risk_level 分布
        spec_rule('仪表盘汇总', position='tail')
        self._make_score()
        self.as_observer()
        resp = self.client.get('/api/health-scores/dashboard-summary/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('risk_distribution', resp.data)

    def test_views_observer_health_score_details_returns_record(self):
        record = self._make_score()
        self.as_observer()
        resp = self.client.get(f'/api/health-scores/{record.id}/details/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['risk_level'], 'GOOD')


class ViewsObserverManualAdjustTest(ApiTestCase):
    """人工调整与重算权限。业务依据：tail 段【人工调整-权限与钳制】【重算-权限】。"""

    def _make_score(self, total_score=80.0):
        return HealthScoreRecord.objects.create(
            score_date=timezone.now().date(), monitoring_point=self.monitoring_point_A,
            total_score=total_score, base_score=100.0, deduction=20.0, risk_level='GOOD',
        )

    def test_views_observer_manual_adjust_admin_applies_addition(self):
        # 业务依据：人工调整仅限平台配置员，正数加分
        spec_rule('人工调整-权限与钳制', position='tail')
        record = self._make_score(total_score=80.0)
        self.as_admin()
        resp = self.client.post(f'/api/health-scores/{record.id}/manual-adjust/', {
            'score_value': 5, 'description': '现场复核加分',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        record.refresh_from_db()
        self.assertGreater(record.total_score, 80.0)

    def test_views_observer_manual_adjust_observer_returns_403(self):
        # 业务依据：质量分析员调用人工调整返回 403
        spec_rule('质量分析员调用返回 403', position='tail')
        record = self._make_score()
        self.as_observer()
        resp = self.client.post(f'/api/health-scores/{record.id}/manual-adjust/', {
            'score_value': 5, 'description': 'x',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_observer_manual_adjust_clamps_to_100(self):
        # 业务依据：调整后总分钳制在 0 到 100 之间
        spec_rule('钳制在 0 到 100 之间', position='tail')
        record = self._make_score(total_score=98.0)
        self.as_admin()
        resp = self.client.post(f'/api/health-scores/{record.id}/manual-adjust/', {
            'score_value': 50, 'description': '大幅加分',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertLessEqual(resp.data['new_score'], 100)

    def test_views_observer_recalculate_admin_returns_200(self):
        # 业务依据：评分重算仅限平台配置员
        spec_rule('重算-权限', position='tail')
        self.as_admin()
        resp = self.client.post('/api/health-scores/recalculate/', {
            'date': timezone.now().date().isoformat(),
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_views_observer_recalculate_observer_returns_403(self):
        spec_rule('重算-权限', position='tail')
        self.as_observer()
        resp = self.client.post('/api/health-scores/recalculate/', {
            'date': timezone.now().date().isoformat(),
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


class ViewsObserverReportPermissionTest(ApiTestCase):
    """日报导出权限。业务依据：tail 段【日报导出-权限】。"""

    def test_views_observer_report_field_worker_returns_403(self):
        # 业务依据：数据采集员无导出权限
        spec_rule('日报导出-权限', position='tail')
        self.as_field()
        resp = self.client.get('/api/reports/daily/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_observer_report_observer_returns_excel(self):
        # 业务依据：质量分析员可导出日报
        spec_rule('日报导出-权限', position='tail')
        self.as_observer()
        resp = self.client.get('/api/reports/daily/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
