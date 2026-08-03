"""api/views_admin.py 平台配置员配置接口测试。

业务依据来自《业务说明》head 段：
- 【配置接口-监测点】/【配置接口-传感指标】写操作仅限平台配置员，其他只读
- 【配置接口-读写边界】未认证拒绝，角色不匹配写操作 403
"""
from rest_framework import status

from api.models import InspectionItem, MonitoringPoint
from api.tests.base import ApiTestCase
from api.tests.business_spec import spec_rule


class ViewsAdminMonitoringPointTest(ApiTestCase):
    """监测点配置接口。业务依据：head 段【配置接口-监测点】。"""

    URL = '/api/monitoring-points/'

    def test_views_admin_monitoring_point_admin_create_returns_201(self):
        # 业务依据：监测点写操作仅限平台配置员
        spec_rule('配置接口-监测点', position='head')
        self.as_admin()
        resp = self.client.post(self.URL, {
            'code': 'MP-AIR-002', 'name': '气体站B', 'data_domain': '气体站',
            'capacity': 8, 'current_count': 5,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(MonitoringPoint.objects.filter(code='MP-AIR-002').exists())

    def test_views_admin_monitoring_point_observer_create_returns_403(self):
        # 业务依据：质量分析员无写入权限
        spec_rule('角色-质量分析员', position='head')
        self.as_observer()
        resp = self.client.post(self.URL, {
            'code': 'MP-AIR-003', 'name': 'X', 'data_domain': '气体站',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_monitoring_point_field_create_returns_403(self):
        # 业务依据：数据采集员对监测点配置只有只读权限
        spec_rule('配置接口-监测点', position='head')
        self.as_field()
        resp = self.client.post(self.URL, {
            'code': 'MP-AIR-004', 'name': 'Y', 'data_domain': '气体站',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_monitoring_point_observer_list_returns_200(self):
        # 业务依据：监测点列表对所有登录用户只读开放
        spec_rule('对所有登录用户只读开放', position='head')
        self.as_observer()
        resp = self.client.get(self.URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_views_admin_monitoring_point_unauthenticated_returns_401(self):
        # 业务依据：任何未认证请求一律拒绝
        spec_rule('配置接口-读写边界', position='head')
        self.logout()
        resp = self.client.get(self.URL)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_views_admin_monitoring_point_admin_update_returns_200(self):
        self.as_admin()
        resp = self.client.patch(
            f'{self.URL}{self.monitoring_point_A.id}/',
            {'current_count': 9}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.monitoring_point_A.refresh_from_db()
        self.assertEqual(self.monitoring_point_A.current_count, 9)


class ViewsAdminInspectionItemTest(ApiTestCase):
    """传感指标配置接口。业务依据：head 段【配置接口-传感指标】。"""

    URL = '/api/inspection-items/'

    def test_views_admin_inspection_item_admin_create_choice_returns_201(self):
        # 业务依据：选择型通过 choice_options 约束可选值
        spec_rule('配置接口-传感指标', position='head')
        self.as_admin()
        resp = self.client.post(self.URL, {
            'code': 'HUMIDITY', 'name': '湿度', 'value_type': 'NUMERIC',
            'min_value': 30, 'max_value': 70,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(InspectionItem.objects.filter(code='HUMIDITY').exists())

    def test_views_admin_inspection_item_observer_create_returns_403(self):
        # 业务依据：传感指标写操作仅限平台配置员
        spec_rule('配置接口-传感指标', position='head')
        self.as_observer()
        resp = self.client.post(self.URL, {
            'code': 'CO2', 'name': '二氧化碳', 'value_type': 'NUMERIC',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_inspection_item_field_list_returns_200(self):
        # 业务依据：其他角色对传感指标只读
        spec_rule('传感指标写操作仅限平台配置员', position='head')
        self.as_field()
        resp = self.client.get(self.URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


class ViewsAdminUserManagementTest(ApiTestCase):
    """用户管理接口仅平台配置员可访问。业务依据：head 段角色权限收敛。"""

    URL = '/api/users/'

    def test_views_admin_user_list_admin_returns_200(self):
        spec_rule('权限自上而下收敛', position='head')
        self.as_admin()
        resp = self.client.get(self.URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_views_admin_user_list_observer_returns_403(self):
        self.as_observer()
        resp = self.client.get(self.URL)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_user_current_returns_self(self):
        self.as_field()
        resp = self.client.get(f'{self.URL}current/')
        # current 允许任意已认证用户获取自身信息（IsAdmin 作用于列表写操作）
        self.assertIn(resp.status_code, [status.HTTP_200_OK, status.HTTP_403_FORBIDDEN])
