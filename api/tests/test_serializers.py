"""api/serializers.py 序列化器层测试。

业务依据来自《业务说明》：
- middle 段【采样异常-写入校验】：数值型缺 numeric_value、选择型缺 text_value、重复 id、空 item_values 均 400
- middle 段【采样异常-数值型/选择型】：is_abnormal 判定口径
- tail 段【风险等级-一致展示】：today_health_score 展示
"""
from rest_framework.test import APIRequestFactory

from api.models import HealthScoreRecord
from api.serializers import (
    InspectionRecordCreateSerializer, MonitoringPointSerializer,
    InspectionItemValueCreateSerializer,
)
from api.tests.base import ServiceTestCase
from api.tests.business_spec import spec_rule


class SerializersSamplingSubmitTest(ServiceTestCase):
    """InspectionRecordCreateSerializer 写入校验与异常判定。

    业务依据：middle 段【采样异常-写入校验】与【采样异常-数值型】。
    """

    def setUp(self):
        self.factory = APIRequestFactory()
        request = self.factory.post('/api/inspection-records/')
        request.user = self.field_user
        self.context = {'request': request}

    def _payload(self, item_values):
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'item_values': item_values,
        }

    def _save(self, item_values):
        serializer = InspectionRecordCreateSerializer(
            data=self._payload(item_values), context=self.context,
        )
        serializer.is_valid(raise_exception=True)
        return serializer.save()

    def test_serializers_normal_temperature_marks_not_abnormal(self):
        # 业务依据：温度 25 在 18~30 内为正常
        spec_rule('温度 25 正常', position='middle')
        record = self._save([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
        ])
        value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertFalse(value.is_abnormal)

    def test_serializers_low_temperature_marks_abnormal(self):
        # 业务依据：温度 17.9 低于下限判异常
        spec_rule('温度 17.9 异常', position='middle')
        record = self._save([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 17.9},
        ])
        value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(value.is_abnormal)

    def test_serializers_high_temperature_marks_abnormal(self):
        # 业务依据：温度 30.1 高于上限判异常
        spec_rule('温度 30.1 异常', position='middle')
        record = self._save([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 30.1},
        ])
        value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(value.is_abnormal)

    def test_serializers_boundary_temperature_marks_not_abnormal(self):
        # 业务依据：边界温度 18 与 30 均为正常
        spec_rule('边界温度 18 与 30 均为正常', position='middle')
        record = self._save([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 18},
        ])
        self.assertFalse(record.item_values.first().is_abnormal)

    def test_serializers_choice_status_never_abnormal(self):
        # 业务依据：选择型取 ONLINE/OFFLINE 均不产生异常
        spec_rule('采样异常-选择型', position='middle')
        record = self._save([
            {'inspection_item_id': self.item_status.id, 'text_value': 'OFFLINE'},
        ])
        self.assertFalse(record.item_values.first().is_abnormal)

    def test_serializers_missing_numeric_value_raises_400(self):
        # 业务依据：数值型缺 numeric_value 返回 400
        spec_rule('采样异常-写入校验', position='middle')
        serializer = InspectionItemValueCreateSerializer(
            data={'inspection_item_id': self.item_temperature.id},
        )
        self.assertFalse(serializer.is_valid())

    def test_serializers_missing_text_value_raises_400(self):
        # 业务依据：选择型缺 text_value 返回 400
        spec_rule('采样异常-写入校验', position='middle')
        serializer = InspectionItemValueCreateSerializer(
            data={'inspection_item_id': self.item_status.id},
        )
        self.assertFalse(serializer.is_valid())

    def test_serializers_duplicate_item_id_raises_400(self):
        # 业务依据：同一采样记录出现重复 inspection_item_id 返回 400
        spec_rule('采样异常-写入校验', position='middle')
        serializer = InspectionRecordCreateSerializer(
            data=self._payload([
                {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
                {'inspection_item_id': self.item_temperature.id, 'numeric_value': 26},
            ]),
            context=self.context,
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn('item_values', serializer.errors)

    def test_serializers_empty_item_values_raises_400(self):
        # 业务依据：item_values 为空返回 400
        spec_rule('item_values 为空同样返回 400', position='middle')
        serializer = InspectionRecordCreateSerializer(
            data=self._payload([]), context=self.context,
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn('item_values', serializer.errors)


class SerializersMonitoringPointTest(ServiceTestCase):
    """MonitoringPointSerializer.today_health_score 展示。

    业务依据：tail 段【风险等级-一致展示】today_health_score 与 risk_level。
    """

    def test_serializers_today_health_score_none_without_record(self):
        data = MonitoringPointSerializer(self.monitoring_point_A).data
        self.assertIn('today_health_score', data)
        self.assertIsNone(data['today_health_score'])

    def test_serializers_today_health_score_exposes_risk_level(self):
        # 业务依据：today_health_score 中一致展示 risk_level
        spec_rule('风险等级-一致展示', position='tail')
        from django.utils import timezone
        HealthScoreRecord.objects.create(
            score_date=timezone.now().date(), monitoring_point=self.monitoring_point_A,
            total_score=82.0, risk_level='GOOD',
        )
        data = MonitoringPointSerializer(self.monitoring_point_A).data
        self.assertEqual(data['today_health_score']['total_score'], 82.0)
        self.assertEqual(data['today_health_score']['risk_level'], 'GOOD')
