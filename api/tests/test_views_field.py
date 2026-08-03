"""
api/views_field.py 接口测试
命名规范：test_views_field_<scenario>_<expected>
业务依据：开头段角色权限第二条/第三条、中段采样异常与提交约束、
结尾段评分联动（数据变更触发重算）。
"""
from django.utils import timezone

from api.models import HealthScoreRecord, Incident, IncidentUpdate
from .base import BaseSensorQualityTestCase


class InspectionRecordViewTest(BaseSensorQualityTestCase):
    URL = '/api/inspection-records/'

    def _payload(self, temp_value=25, status_text='ONLINE'):
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'remarks': '班次例行采样',
            'item_values': [
                {'inspection_item_id': self.item_temperature.id, 'numeric_value': temp_value},
                {'inspection_item_id': self.item_status.id, 'text_value': status_text},
            ],
        }

    def test_views_field_field_worker_submits_record_returns_201(self):
        # 依据：开头段“数据采集员（FIELD_WORKER）可提交采样记录”
        self.spec_rule('可提交采样记录', position='opening')
        response = self.as_field().post(self.URL, self._payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)

    def test_views_field_response_uses_contract_field_names(self):
        # 依据：开头段契约字段 monitoring_point_id / item_values
        self.spec_rule('monitoring_point_id、item_values', position='opening')
        response = self.as_field().post(self.URL, self._payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIn('monitoring_point_id', response.data)
        self.assertIn('item_values', response.data)
        self.assertEqual(response.data['monitoring_point_id'], self.monitoring_point_A.id)
        self.assertEqual(len(response.data['item_values']), 2)

    def test_views_field_observer_submits_record_returns_403(self):
        # 依据：开头段“质量分析员……提交采样记录将被拒绝（403）”
        self.spec_rule('提交采样记录将被拒绝', position='opening')
        response = self.as_observer().post(self.URL, self._payload(), format='json')
        self.assertEqual(response.status_code, 403)

    def test_views_field_abnormal_temperature_submission_flags_is_abnormal(self):
        # 依据：中段“采样值 35 判定为异常，is_abnormal 置为 True”
        self.spec_rule('35 判定为异常', position='middle')
        response = self.as_field().post(self.URL, self._payload(temp_value=35), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        from api.models import InspectionItemValue
        value = InspectionItemValue.objects.get(
            record__monitoring_point=self.monitoring_point_A,
            inspection_item=self.item_temperature,
        )
        self.assertTrue(value.is_abnormal)

    def test_views_field_submission_triggers_same_day_score_recalculate(self):
        # 依据：结尾段质量评分规则（数据变更后当日评分联动重算）
        self.spec_rule('质量评分规则', position='ending')
        response = self.as_field().post(self.URL, self._payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        record = HealthScoreRecord.objects.filter(
            score_date=timezone.now().date(),
            monitoring_point=self.monitoring_point_A,
        ).first()
        self.assertIsNotNone(record)
        self.assertTrue(record.is_calculated)
        self.assertIn(record.risk_level, ['EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER'])

    def test_views_field_today_action_lists_submitted_record(self):
        self.create_inspection()
        response = self.as_field().get(f'{self.URL}today/')
        self.assertEqual(response.status_code, 200)
        results = self.get_results(response)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['monitoring_point_code'], 'MP-AIR-001')


class SamplingSubmitApiTest(BaseSensorQualityTestCase):
    """InspectionRecordViewSet 现场提交高强度接口测试
    场景：数据采集员向 MP-AIR-001 提交温度、设备状态和备注。
    判定口径取自业务说明中段采样异常判定与提交约束。
    """
    URL = '/api/inspection-records/'

    def _payload(self, item_values):
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'remarks': '现场提交：温度、设备状态和备注',
            'item_values': item_values,
        }

    def _full_items(self, temp_value=25, status_text='ONLINE'):
        return [
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': temp_value},
            {'inspection_item_id': self.item_status.id, 'text_value': status_text},
        ]

    def _created_temp_value(self):
        from api.models import InspectionItemValue
        return InspectionItemValue.objects.get(
            record__monitoring_point=self.monitoring_point_A,
            inspection_item=self.item_temperature,
        )

    def test_views_field_temp_25_submission_returns_201_normal_value(self):
        # 依据：中段“采样值 25 判定为正常”
        self.spec_rule('采样值 25 判定为正常', position='middle')
        response = self.as_field().post(
            self.URL, self._payload(self._full_items(temp_value=25)), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(self._created_temp_value().is_abnormal)

    def test_views_field_temp_17_9_submission_returns_201_abnormal_true(self):
        # 依据：中段“超出 [min_value, max_value] 闭区间即判定采样异常”
        self.spec_rule('闭区间', position='middle')
        response = self.as_field().post(
            self.URL, self._payload(self._full_items(temp_value=17.9)), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(self._created_temp_value().is_abnormal)

    def test_views_field_temp_30_1_submission_returns_201_abnormal_true(self):
        self.spec_rule('闭区间', position='middle')
        response = self.as_field().post(
            self.URL, self._payload(self._full_items(temp_value=30.1)), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(self._created_temp_value().is_abnormal)

    def test_views_field_missing_numeric_value_returns_400_readable_error(self):
        # 依据：中段“数值型指标缺少 numeric_value……必须校验拒绝”
        self.spec_rule('缺少 numeric_value', position='middle')
        payload = self._payload([
            {'inspection_item_id': self.item_temperature.id},
            {'inspection_item_id': self.item_status.id, 'text_value': 'ONLINE'},
        ])
        response = self.as_field().post(self.URL, payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('需要数值', str(response.data))

    def test_views_field_duplicate_item_id_returns_400_readable_error(self):
        # 依据：中段“item_values 中不允许出现重复指标”
        self.spec_rule('不允许出现重复指标', position='middle')
        payload = self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 26},
        ])
        response = self.as_field().post(self.URL, payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('重复', str(response.data))

    def test_views_field_status_missing_text_returns_400_readable_error(self):
        # 依据：中段“选择型指标缺少 text_value……必须校验拒绝”
        self.spec_rule('缺少 text_value', position='middle')
        payload = self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_status.id},
        ])
        response = self.as_field().post(self.URL, payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('需要文本值', str(response.data))

    def test_views_field_admin_can_also_submit_sampling(self):
        # 依据：开头段三级角色权限（平台配置员同属可提交角色）
        self.spec_rule('三级角色权限体系', position='opening')
        response = self.as_admin().post(
            self.URL, self._payload(self._full_items()), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)

    def test_views_field_observer_sampling_submission_returns_403(self):
        # 依据：开头段“质量分析员……提交采样记录将被拒绝（403）”
        self.spec_rule('提交采样记录将被拒绝', position='opening')
        response = self.as_observer().post(
            self.URL, self._payload(self._full_items()), format='json',
        )
        self.assertEqual(response.status_code, 403)


class IncidentViewTest(BaseSensorQualityTestCase):
    URL = '/api/incidents/'

    def _payload(self):
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'title': '气体传感器读数漂移',
            'description': '采样值持续偏高',
            'severity': 'HIGH',
        }

    def test_views_field_field_worker_reports_incident_returns_201(self):
        # 依据：开头段“可上报并处理质量异常”
        self.spec_rule('可上报并处理质量异常', position='opening')
        response = self.as_field().post(self.URL, self._payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['monitoring_point_id'], self.monitoring_point_A.id)
        self.assertEqual(Incident.objects.count(), 1)

    def test_views_field_observer_reports_incident_returns_403(self):
        # 依据：开头段“质量分析员……不具备任何写入权限”
        self.spec_rule('不具备任何写入权限', position='opening')
        response = self.as_observer().post(self.URL, self._payload(), format='json')
        self.assertEqual(response.status_code, 403)

    def test_views_field_resolve_without_resolution_returns_400(self):
        incident = self.create_incident()
        response = self.as_field().post(
            f'{self.URL}{incident.id}/update_status/',
            {'status': 'RESOLVED'}, format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_views_field_resolve_with_resolution_updates_status(self):
        incident = self.create_incident()
        response = self.as_field().post(
            f'{self.URL}{incident.id}/update_status/',
            {'status': 'RESOLVED', 'resolution': '已重新校准传感器'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        incident.refresh_from_db()
        self.assertEqual(incident.status, 'RESOLVED')
        self.assertIsNotNone(incident.resolved_time)
        update = IncidentUpdate.objects.get(incident=incident)
        self.assertEqual(update.old_status, 'OPEN')
        self.assertEqual(update.new_status, 'RESOLVED')

    def test_views_field_open_action_excludes_resolved_incidents(self):
        open_incident = self.create_incident(title='待处理事件')
        resolved = self.create_incident(title='已解决事件')
        self.as_field().post(
            f'{self.URL}{resolved.id}/update_status/',
            {'status': 'RESOLVED', 'resolution': '处理完毕'}, format='json',
        )
        response = self.as_field().get(f'{self.URL}open/')
        self.assertEqual(response.status_code, 200)
        ids = [item['id'] for item in self.get_results(response)]
        self.assertIn(open_incident.id, ids)
        self.assertNotIn(resolved.id, ids)
