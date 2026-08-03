"""
api/serializers.py 单元测试
命名规范：test_serializers_<scenario>_<expected>
业务依据：开头段（配置接口字段、接口契约字段命名）、
中段（采样提交约束）、结尾段（today_health_score 展示）。
"""
from types import SimpleNamespace

from django.utils import timezone

from api.models import InspectionItemValue
from api.serializers import (
    MonitoringPointSerializer, InspectionItemSerializer,
    InspectionRecordCreateSerializer, InspectionRecordSerializer,
)
from api.services import health_score_service
from .base import BaseSensorQualityTestCase


class MonitoringPointSerializerTest(BaseSensorQualityTestCase):
    def test_serializers_monitoring_point_fields_follow_spec_contract(self):
        # 依据：开头段接口契约字段命名（含 today_health_score）
        rule = self.spec_rule('monitoring_point_id', position='opening')
        self.assertIn('today_health_score', rule)
        data = MonitoringPointSerializer(self.monitoring_point_A).data
        for field in ['id', 'code', 'data_domain', 'capacity', 'current_count',
                      'is_active', 'today_health_score']:
            self.assertIn(field, data)
        self.assertEqual(data['code'], 'MP-AIR-001')
        self.assertEqual(data['capacity'], 10)
        self.assertEqual(data['current_count'], 7)

    def test_serializers_today_health_score_without_record_returns_none(self):
        data = MonitoringPointSerializer(self.monitoring_point_A).data
        self.assertIsNone(data['today_health_score'])

    def test_serializers_today_health_score_with_record_contains_risk_level(self):
        # 依据：结尾段“today_health_score 字段汇总展示当日总分、风险等级与加扣分”
        self.spec_rule('today_health_score', position='ending')
        health_score_service.calculate_and_save_daily_scores(timezone.now().date())
        data = MonitoringPointSerializer(self.monitoring_point_A).data
        score = data['today_health_score']
        self.assertIsNotNone(score)
        self.assertIn('total_score', score)
        self.assertIn('risk_level', score)
        self.assertIn('deduction', score)
        self.assertIn('addition', score)


class InspectionItemSerializerTest(BaseSensorQualityTestCase):
    def test_serializers_choice_item_exposes_choice_options(self):
        # 依据：开头段“选择型（CHOICE）指标必须给出 choice_options 选择项列表”
        self.spec_rule('choice_options', position='opening')
        data = InspectionItemSerializer(self.item_status).data
        self.assertEqual(data['value_type'], 'CHOICE')
        self.assertEqual(data['choice_options'], ['ONLINE', 'OFFLINE'])

    def test_serializers_numeric_item_exposes_min_max_range(self):
        # 依据：开头段“数值型（NUMERIC）指标必须给出正常值上下限”
        self.spec_rule('正常值上下限', position='opening')
        data = InspectionItemSerializer(self.item_temperature).data
        self.assertEqual(data['min_value'], 18)
        self.assertEqual(data['max_value'], 30)


class InspectionRecordCreateSerializerTest(BaseSensorQualityTestCase):
    def _serializer(self, payload):
        request = SimpleNamespace(user=self.field_user)
        return InspectionRecordCreateSerializer(
            data=payload, context={'request': request},
        )

    def _payload(self, item_values):
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'remarks': '验收测试采样',
            'item_values': item_values,
        }

    def test_serializers_valid_payload_creates_record_with_item_values(self):
        serializer = self._serializer(self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_status.id, 'text_value': 'ONLINE'},
        ]))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        self.assertEqual(record.item_values.count(), 2)
        output = InspectionRecordSerializer(record).data
        # 依据：开头段契约字段 monitoring_point_id / item_values / is_abnormal
        self.spec_rule('is_abnormal', position='opening')
        self.assertEqual(output['monitoring_point_id'], self.monitoring_point_A.id)
        self.assertIn('item_values', output)
        self.assertIn('is_abnormal', output['item_values'][0])

    def test_serializers_out_of_range_temperature_marks_is_abnormal(self):
        # 依据：中段“采样值 35 判定为异常，is_abnormal 置为 True”
        self.spec_rule('is_abnormal 置为 True', position='middle')
        serializer = self._serializer(self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 35},
        ]))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(value.is_abnormal)

    def test_serializers_in_range_temperature_marks_not_abnormal(self):
        serializer = self._serializer(self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
        ]))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertFalse(value.is_abnormal)

    def test_serializers_numeric_item_missing_value_raises_validation_error(self):
        # 依据：中段“数值型指标缺少 numeric_value……序列化器必须校验拒绝”
        self.spec_rule('缺少 numeric_value', position='middle')
        serializer = self._serializer(self._payload([
            {'inspection_item_id': self.item_temperature.id},
        ]))
        self.assertFalse(serializer.is_valid())

    def test_serializers_choice_item_missing_text_raises_validation_error(self):
        # 依据：中段“选择型指标缺少 text_value……必须校验拒绝”
        self.spec_rule('缺少 text_value', position='middle')
        serializer = self._serializer(self._payload([
            {'inspection_item_id': self.item_status.id},
        ]))
        self.assertFalse(serializer.is_valid())

    def test_serializers_duplicate_items_rejected(self):
        # 依据：中段“item_values 中不允许出现重复指标”
        self.spec_rule('不允许出现重复指标', position='middle')
        serializer = self._serializer(self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 26},
        ]))
        self.assertFalse(serializer.is_valid())

    def test_serializers_empty_item_values_rejected(self):
        # 依据：中段“单条采样记录至少包含一个传感指标值”
        self.spec_rule('至少包含一个传感指标值', position='middle')
        serializer = self._serializer(self._payload([]))
        self.assertFalse(serializer.is_valid())


class SamplingSubmitSerializerTest(BaseSensorQualityTestCase):
    """InspectionRecordCreateSerializer 高强度校验测试（现场提交温度/设备状态/备注场景）
    校验口径取自业务说明中段采样提交约束。
    """

    def _serializer(self, item_values):
        request = SimpleNamespace(user=self.field_user)
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'remarks': '现场提交：温度、设备状态和备注',
            'item_values': item_values,
        }
        return InspectionRecordCreateSerializer(
            data=payload, context={'request': request},
        )

    def _full_items(self, temp_value=25, status_text='ONLINE'):
        return [
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': temp_value},
            {'inspection_item_id': self.item_status.id, 'text_value': status_text},
        ]

    def test_serializers_temp_25_and_status_submission_creates_normal_values(self):
        # 依据：中段“采样值 25 判定为正常”
        self.spec_rule('采样值 25 判定为正常', position='middle')
        serializer = self._serializer(self._full_items(temp_value=25))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        self.assertEqual(record.remarks, '现场提交：温度、设备状态和备注')
        self.assertEqual(record.inspector, self.field_user)
        temp_value_obj = record.item_values.get(inspection_item=self.item_temperature)
        self.assertFalse(temp_value_obj.is_abnormal)

    def test_serializers_temp_17_9_submission_creates_abnormal_value(self):
        # 依据：中段“超出 [min_value, max_value] 闭区间即判定采样异常，is_abnormal 置为 True”
        self.spec_rule('is_abnormal 置为 True', position='middle')
        serializer = self._serializer(self._full_items(temp_value=17.9))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        temp_value_obj = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(temp_value_obj.is_abnormal)

    def test_serializers_temp_30_1_submission_creates_abnormal_value(self):
        self.spec_rule('is_abnormal 置为 True', position='middle')
        serializer = self._serializer(self._full_items(temp_value=30.1))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        temp_value_obj = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(temp_value_obj.is_abnormal)

    def test_serializers_missing_numeric_value_error_message_readable(self):
        # 依据：中段“数值型指标缺少 numeric_value……序列化器必须校验拒绝”
        self.spec_rule('缺少 numeric_value', position='middle')
        serializer = self._serializer([
            {'inspection_item_id': self.item_temperature.id},
            {'inspection_item_id': self.item_status.id, 'text_value': 'ONLINE'},
        ])
        self.assertFalse(serializer.is_valid())
        error_text = str(serializer.errors)
        self.assertIn('需要数值', error_text)
        self.assertIn('温度', error_text)

    def test_serializers_duplicate_item_id_error_message_readable(self):
        # 依据：中段“item_values 中不允许出现重复指标”
        self.spec_rule('不允许出现重复指标', position='middle')
        serializer = self._serializer([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 26},
        ])
        self.assertFalse(serializer.is_valid())
        self.assertIn('重复', str(serializer.errors))

    def test_serializers_status_missing_text_error_message_readable(self):
        # 依据：中段“选择型指标缺少 text_value……必须校验拒绝”
        self.spec_rule('缺少 text_value', position='middle')
        serializer = self._serializer([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_status.id},
        ])
        self.assertFalse(serializer.is_valid())
        error_text = str(serializer.errors)
        self.assertIn('需要文本值', error_text)
        self.assertIn('在线状态', error_text)

    def test_serializers_abnormal_flag_only_set_by_numeric_range(self):
        # 依据：中段“选择型与文本型指标不参与数值越界判定”
        self.spec_rule('不参与数值越界判定', position='middle')
        serializer = self._serializer(self._full_items(temp_value=30.1, status_text='OFFLINE'))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        status_value_obj = record.item_values.get(inspection_item=self.item_status)
        self.assertFalse(status_value_obj.is_abnormal)
        self.assertEqual(status_value_obj.text_value, 'OFFLINE')
