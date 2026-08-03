"""api/views_field.py 数据采集员接口测试。

业务依据来自《业务说明》：
- head 段【角色-数据采集员】：对 /api/inspection-records/ 有写入权限
- head 段【角色-质量分析员】：无写入权限，写操作 403
- middle 段【采样异常-数值型/写入校验/标记落库】：is_abnormal、400 校验
"""
from rest_framework import status

from api.models import InspectionRecord
from api.tests.base import ApiTestCase
from api.tests.business_spec import spec_rule


class ViewsFieldSamplingSubmitTest(ApiTestCase):
    """采样记录提交。业务依据：head 段角色权限 + middle 段采样异常。"""

    URL = '/api/inspection-records/'

    def test_views_field_field_worker_submit_returns_201(self):
        # 业务依据：数据采集员对采样记录接口有写入权限
        spec_rule('角色-数据采集员', position='head')
        self.as_field()
        resp = self.client.post(self.URL, self.sampling_payload(temperature=25), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(InspectionRecord.objects.count(), 1)

    def test_views_field_admin_submit_returns_201(self):
        # 业务依据：平台配置员同样可提交原始记录
        spec_rule('平台配置员可以提交采样', position='head')
        self.as_admin()
        resp = self.client.post(self.URL, self.sampling_payload(temperature=25), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_views_field_observer_submit_returns_403(self):
        # 业务依据：质量分析员不能提交采样记录
        spec_rule('不能提交采样记录', position='head')
        self.as_observer()
        resp = self.client.post(self.URL, self.sampling_payload(temperature=25), format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_field_unauthenticated_submit_returns_401(self):
        self.logout()
        resp = self.client.post(self.URL, self.sampling_payload(temperature=25), format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_views_field_normal_temperature_is_abnormal_false(self):
        # 业务依据：温度 25 正常，is_abnormal 落库为 False
        spec_rule('温度 25 正常', position='middle')
        self.as_field()
        resp = self.client.post(self.URL, self.sampling_payload(temperature=25), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        record = InspectionRecord.objects.latest('created_at')
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertFalse(temp_value.is_abnormal)

    def test_views_field_high_temperature_is_abnormal_true(self):
        # 业务依据：温度 30.1 超上限，is_abnormal 落库为 True
        spec_rule('温度 30.1 异常', position='middle')
        self.as_field()
        resp = self.client.post(self.URL, self.sampling_payload(temperature=30.1), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        record = InspectionRecord.objects.latest('created_at')
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(temp_value.is_abnormal)

    def test_views_field_missing_numeric_value_returns_400(self):
        # 业务依据：数值型缺 numeric_value 返回 400
        spec_rule('采样异常-写入校验', position='middle')
        self.as_field()
        payload = self.sampling_payload(temperature=None, status_value=None)
        payload['item_values'] = [{'inspection_item_id': self.item_temperature.id}]
        resp = self.client.post(self.URL, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_field_duplicate_item_returns_400(self):
        # 业务依据：重复 inspection_item_id 返回 400
        spec_rule('采样异常-写入校验', position='middle')
        self.as_field()
        payload = self.sampling_payload(temperature=None, status_value=None)
        payload['item_values'] = [
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 26},
        ]
        resp = self.client.post(self.URL, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_field_has_abnormal_filter_returns_only_abnormal(self):
        # 业务依据：异常项进入快照，可按 has_abnormal 过滤
        spec_rule('采样异常-标记落库', position='middle')
        self.as_field()
        self.client.post(self.URL, self.sampling_payload(temperature=25), format='json')
        self.client.post(self.URL, self.sampling_payload(temperature=35), format='json')
        resp = self.client.get(f'{self.URL}?has_abnormal=true')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        results = resp.data['results'] if 'results' in resp.data else resp.data
        self.assertEqual(len(results), 1)


class ViewsFieldIncidentTest(ApiTestCase):
    """质量异常上报与处置。业务依据：head 段数据采集员上报处置权限。"""

    URL = '/api/incidents/'

    def _create_incident(self):
        self.as_field()
        return self.client.post(self.URL, {
            'monitoring_point_id': self.monitoring_point_A.id,
            'title': '气体读数漂移', 'description': '温度传感异常抖动',
            'severity': 'HIGH',
        }, format='json')

    def test_views_field_incident_report_returns_201(self):
        spec_rule('数据采集员', position='head')
        resp = self._create_incident()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_views_field_incident_observer_report_returns_403(self):
        self.as_observer()
        resp = self.client.post(self.URL, {
            'monitoring_point_id': self.monitoring_point_A.id,
            'title': 'x', 'description': 'y', 'severity': 'LOW',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_field_incident_status_update_records_timeline(self):
        # 业务依据：middle 段【趋势对比-事件时间线】还原状态变更
        spec_rule('趋势对比-事件时间线', position='middle')
        create_resp = self._create_incident()
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        from api.models import Incident
        incident_id = Incident.objects.latest('created_at').id
        self.as_field()
        resp = self.client.post(f'{self.URL}{incident_id}/update_status/', {
            'status': 'RESOLVED', 'resolution': '已复位并校准', 'comment': '处理完成',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        timeline_resp = self.client.get(f'{self.URL}{incident_id}/timeline/')
        self.assertEqual(timeline_resp.status_code, status.HTTP_200_OK)
        event_types = [e['event_type'] for e in timeline_resp.data['timeline']]
        self.assertIn('CREATED', event_types)
        self.assertIn('STATUS_CHANGED', event_types)


class ViewsFieldCalibrationMaintenanceTest(ApiTestCase):
    """校准与维护记录提交。业务依据：head 段数据采集员写入权限。"""

    def test_views_field_calibration_submit_returns_201(self):
        spec_rule('角色-数据采集员', position='head')
        self.as_field()
        resp = self.client.post('/api/calibration-records/', {
            'monitoring_point_id': self.monitoring_point_A.id,
            'calibration_medium': '标准气体', 'calibration_amount': 1.5,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_views_field_maintenance_submit_returns_201(self):
        spec_rule('角色-数据采集员', position='head')
        self.as_field()
        resp = self.client.post('/api/maintenance-records/', {
            'monitoring_point_id': self.monitoring_point_A.id,
            'maintenance_type': 'DAILY', 'duration_minutes': 30,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_views_field_calibration_observer_submit_returns_403(self):
        self.as_observer()
        resp = self.client.post('/api/calibration-records/', {
            'monitoring_point_id': self.monitoring_point_A.id,
            'calibration_medium': '标准气体', 'calibration_amount': 1.0,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
