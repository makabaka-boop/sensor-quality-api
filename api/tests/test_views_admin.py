"""
api/views_admin.py 接口测试
命名规范：test_views_admin_<scenario>_<expected>
业务依据：开头段角色权限三条 + 监测点/传感指标配置接口字段。
"""


from .base import BaseSensorQualityTestCase


class MonitoringPointViewTest(BaseSensorQualityTestCase):
    URL = '/api/monitoring-points/'

    def test_views_admin_admin_creates_monitoring_point_returns_201(self):
        # 依据：开头段“平台配置员（ADMIN）拥有……监测点配置接口……写入权限”
        self.spec_rule('写入权限', position='opening')
        payload = {
            'code': 'MP-AIR-002', 'name': '气体监测点B', 'data_domain': '气体站',
            'capacity': 8, 'current_count': 5,
        }
        response = self.as_admin().post(self.URL, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['code'], 'MP-AIR-002')
        self.assertIn('today_health_score', response.data)

    def test_views_admin_field_user_creates_monitoring_point_returns_403(self):
        # 依据：开头段“数据采集员……无权修改监测点与传感指标配置”
        self.spec_rule('无权修改监测点与传感指标配置', position='opening')
        payload = {'code': 'MP-AIR-003', 'name': '气体监测点C', 'data_domain': '气体站'}
        response = self.as_field().post(self.URL, payload, format='json')
        self.assertEqual(response.status_code, 403)

    def test_views_admin_observer_lists_monitoring_points_returns_readonly_data(self):
        # 依据：开头段“平台配置员可写，其余角色只读”
        self.spec_rule('其余角色只读', position='opening')
        response = self.as_observer().get(self.URL)
        self.assertEqual(response.status_code, 200)
        results = self.get_results(response)
        codes = [item['code'] for item in results]
        self.assertIn('MP-AIR-001', codes)
        target = next(item for item in results if item['code'] == 'MP-AIR-001')
        self.assertEqual(target['data_domain'], '气体站')
        self.assertEqual(target['capacity'], 10)
        self.assertEqual(target['current_count'], 7)

    def test_views_admin_anonymous_access_returns_401(self):
        # 依据：开头段“未认证用户访问任意业务接口一律返回 401”
        self.spec_rule('返回 401', position='opening')
        from rest_framework.test import APIClient
        response = APIClient().get(self.URL)
        self.assertEqual(response.status_code, 401)


class InspectionItemViewTest(BaseSensorQualityTestCase):
    URL = '/api/inspection-items/'

    def test_views_admin_admin_creates_choice_item_returns_201(self):
        # 依据：开头段“选择型（CHOICE）指标必须给出 choice_options 选择项列表”
        self.spec_rule('选择项列表', position='opening')
        payload = {
            'code': 'MODE', 'name': '运行模式', 'value_type': 'CHOICE',
            'choice_options': ['AUTO', 'MANUAL'],
        }
        response = self.as_admin().post(self.URL, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['choice_options'], ['AUTO', 'MANUAL'])

    def test_views_admin_observer_creates_inspection_item_returns_403(self):
        # 依据：开头段“质量分析员（OBSERVER）……不具备任何写入权限”
        self.spec_rule('不具备任何写入权限', position='opening')
        payload = {'code': 'HUM', 'name': '湿度', 'value_type': 'NUMERIC',
                   'min_value': 30, 'max_value': 70}
        response = self.as_observer().post(self.URL, payload, format='json')
        self.assertEqual(response.status_code, 403)

    def test_views_admin_active_action_returns_only_active_items(self):
        self.item_status.is_active = False
        self.item_status.save()
        response = self.as_observer().get(f'{self.URL}active/')
        self.assertEqual(response.status_code, 200)
        codes = [item['code'] for item in response.data]
        self.assertIn('TEMP', codes)
        self.assertNotIn('STATUS', codes)


class UserViewTest(BaseSensorQualityTestCase):
    def test_views_admin_current_endpoint_admin_gets_own_role(self):
        # 依据：开头段三级角色权限体系（用户管理接口仅平台配置员可访问）
        self.spec_rule('三级角色权限体系', position='opening')
        response = self.as_admin().get('/api/users/current/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['username'], 'admin_user')
        self.assertEqual(response.data['role'], 'ADMIN')

    def test_views_admin_observer_lists_users_returns_403(self):
        # 依据：开头段“用户管理……写入权限”仅平台配置员
        self.spec_rule('用户管理', position='opening')
        response = self.as_observer().get('/api/users/')
        self.assertEqual(response.status_code, 403)
