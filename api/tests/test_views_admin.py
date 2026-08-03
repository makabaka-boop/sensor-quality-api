"""
api/views_admin.py 测试
覆盖：用户管理、监测点 CRUD、传感指标 CRUD、评分配置接口。
权限：ADMIN 可写，其他角色只读或 403。
"""
from django.urls import reverse
from rest_framework import status

from api.models import (
    User, MonitoringPoint, InspectionItem,
    HealthScoreConfig, HealthScoreRiskThreshold, HealthScoreInspectionItem,
)
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


class ViewsAdminUserTests(BaseTestCase):

    def test_views_admin_user_list_requires_admin(self):
        url = reverse('user-list')
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        resp = self.admin_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        usernames = [u['username'] for u in resp.data['results']]
        self.assertIn('admin_user', usernames)
        self.assertIn('field_user', usernames)
        self.assertIn('observer_user', usernames)

    def test_views_admin_user_create_by_admin(self):
        section = get_business_spec_section('平台配置员（ADMIN）')
        self.assertIn('用户管理', section)

        url = reverse('user-list')
        payload = {
            'username': 'new_worker',
            'real_name': '新员工',
            'role': 'FIELD_WORKER',
            'phone': '13911110000',
            'password': 'New@12345',
        }
        resp = self.admin_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        self.assertTrue(User.objects.filter(username='new_worker').exists())
        created = User.objects.get(username='new_worker')
        self.assertTrue(created.check_password('New@12345'))

    def test_views_admin_user_current_endpoint(self):
        url = reverse('user-current')
        resp = self.admin_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['username'], 'admin_user')

    def test_views_admin_user_unauthenticated_returns_401(self):
        url = reverse('user-list')
        resp = self.api_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class ViewsAdminMonitoringPointTests(BaseTestCase):

    def test_views_admin_monitoring_point_admin_can_create(self):
        section = get_business_spec_section('/api/monitoring-points/')
        self.assertIn('CRUD', section)

        url = reverse('monitoring_point-list')
        payload = {
            'code': 'MP-WATER-002', 'name': '二号水站', 'data_domain': '水站',
            'capacity': 5, 'current_count': 3, 'is_active': True,
        }
        resp = self.admin_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        self.assertTrue(MonitoringPoint.objects.filter(code='MP-WATER-002').exists())

    def test_views_admin_monitoring_point_observer_readonly(self):
        url = reverse('monitoring_point-list')
        resp = self.observer_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        payload = {'code': 'MP-X', 'name': 'X', 'data_domain': '气体站'}
        resp = self.observer_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_monitoring_point_field_cannot_create(self):
        url = reverse('monitoring_point-list')
        payload = {'code': 'MP-Y', 'name': 'Y', 'data_domain': '气体站'}
        resp = self.field_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_monitoring_point_active_endpoint(self):
        url = reverse('monitoring_point-active')
        resp = self.admin_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        codes = [item['code'] for item in resp.data]
        self.assertIn('MP-AIR-001', codes)

    def test_views_admin_monitoring_point_update(self):
        url = reverse('monitoring_point-detail', args=[self.monitoring_point_A.id])
        resp = self.admin_client.patch(url, {'name': '一号气体站-改名'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.monitoring_point_A.refresh_from_db()
        self.assertEqual(self.monitoring_point_A.name, '一号气体站-改名')

    def test_views_admin_monitoring_point_baseline_fields_in_response(self):
        url = reverse('monitoring_point-detail', args=[self.monitoring_point_A.id])
        resp = self.admin_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data
        self.assertEqual(data['code'], 'MP-AIR-001')
        self.assertEqual(data['data_domain'], '气体站')
        self.assertEqual(data['capacity'], 10)
        self.assertEqual(data['current_count'], 7)
        self.assertIn('today_health_score', data)


class ViewsAdminInspectionItemTests(BaseTestCase):

    def test_views_admin_inspection_item_admin_can_create(self):
        section = get_business_spec_section('/api/inspection-items/')
        self.assertIn('batch_update_order', section)

        url = reverse('inspectionitem-list')
        payload = {
            'code': 'HUMID', 'name': '湿度', 'value_type': 'NUMERIC',
            'unit': '%', 'min_value': 30, 'max_value': 70,
        }
        resp = self.admin_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        self.assertTrue(InspectionItem.objects.filter(code='HUMID').exists())

    def test_views_admin_inspection_item_observer_cannot_create(self):
        url = reverse('inspectionitem-list')
        payload = {'code': 'X1', 'name': 'X', 'value_type': 'NUMERIC'}
        resp = self.observer_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_inspection_item_active_endpoint(self):
        url = reverse('inspectionitem-active')
        resp = self.admin_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        codes = [i['code'] for i in resp.data]
        self.assertIn('TEMP', codes)
        self.assertIn('STATUS', codes)

    def test_views_admin_inspection_item_batch_update_order(self):
        url = reverse('inspectionitem-batch-update-order')
        payload = {'items': [{'id': self.item_temperature.id, 'sort_order': 99}]}
        resp = self.admin_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.item_temperature.refresh_from_db()
        self.assertEqual(self.item_temperature.sort_order, 99)

    def test_views_admin_inspection_item_baseline_response_fields(self):
        url = reverse('inspectionitem-detail', args=[self.item_temperature.id])
        resp = self.admin_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['code'], 'TEMP')
        self.assertEqual(resp.data['value_type'], 'NUMERIC')
        self.assertEqual(resp.data['min_value'], 18)
        self.assertEqual(resp.data['max_value'], 30)

        url2 = reverse('inspectionitem-detail', args=[self.item_status.id])
        resp2 = self.admin_client.get(url2)
        self.assertEqual(resp2.data['value_type'], 'CHOICE')
        self.assertEqual(resp2.data['choice_options'], ['ONLINE', 'OFFLINE'])


class ViewsAdminHealthScoreConfigTests(BaseTestCase):

    def test_views_admin_health_config_list_and_batch_update(self):
        url = reverse('healthscoreconfig-list')
        resp = self.admin_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        keys = {c['dimension_key'] for c in resp.data['results']}
        self.assertIn('inspection_abnormal', keys)
        self.assertIn('capacity_ratio', keys)

        target = HealthScoreConfig.objects.get(dimension_key='capacity_ratio')
        batch_url = reverse('healthscoreconfig-batch-update-weights')
        payload = {'configs': [{'id': target.id, 'weight': 20, 'sort_order': 9}]}
        resp = self.admin_client.post(batch_url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        target.refresh_from_db()
        self.assertEqual(target.weight, 20)
        self.assertEqual(target.sort_order, 9)

    def test_views_admin_health_config_initialize_defaults(self):
        HealthScoreConfig.objects.all().delete()
        url = reverse('healthscoreconfig-initialize-defaults')
        resp = self.admin_client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(HealthScoreConfig.objects.count(), 5)

    def test_views_admin_health_config_observer_cannot_write(self):
        url = reverse('healthscoreconfig-list')
        resp = self.observer_client.post(url, {
            'dimension_key': 'new_dim', 'weight': 10,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_risk_threshold_crud(self):
        section = get_business_spec_section('风险等级阈值配置位于')
        self.assertIn('/api/health-score-risk-thresholds/', section)

        url = reverse('healthscoreriskthreshold-list')
        resp = self.admin_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        levels = {t['risk_level'] for t in resp.data['results']}
        for lv in ['EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER']:
            self.assertIn(lv, levels)

        target = HealthScoreRiskThreshold.objects.get(risk_level='WARNING')
        detail_url = reverse('healthscoreriskthreshold-detail', args=[target.id])
        resp = self.admin_client.patch(detail_url, {'color': '#ABCDEF'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        target.refresh_from_db()
        self.assertEqual(target.color, '#ABCDEF')

    def test_views_admin_score_inspection_item_batch_update(self):
        cfg = HealthScoreInspectionItem.objects.get(inspection_item=self.item_temperature)
        url = reverse('healthscoreinspectionitem-batch-update')
        payload = {'items': [{'id': cfg.id, 'penalty_per_abnormal': 8.5, 'is_enabled': True}]}
        resp = self.admin_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        cfg.refresh_from_db()
        self.assertEqual(cfg.penalty_per_abnormal, 8.5)

    def test_views_admin_score_inspection_item_field_forbidden(self):
        url = reverse('healthscoreinspectionitem-list')
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        resp = self.field_client.post(url, {
            'inspection_item_id': self.item_temperature.id,
            'penalty_per_abnormal': 1.0,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
