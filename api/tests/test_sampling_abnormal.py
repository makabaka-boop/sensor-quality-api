"""采样异常判定高强度测试。

聚焦数据采集员向 MP-AIR-001 提交温度(TEMP)、设备状态(STATUS)与备注的场景，
针对三个目标做高强度单元测试与接口测试：
- InspectionItem.is_value_normal（模型层判定）
- InspectionRecordCreateSerializer（序列化器层校验与异常标记）
- InspectionRecordViewSet（接口层提交与错误码/错误信息）

所有采样异常判定口径均从《业务说明》中段（middle）读取，作为断言的业务依据。
统一复用 admin_user/field_user/observer_user、MP-AIR-001、TEMP、STATUS 这组数据。
"""
from rest_framework import status
from rest_framework.test import APIRequestFactory

from api.models import InspectionItem, InspectionRecord, InspectionItemValue
from api.serializers import InspectionRecordCreateSerializer
from api.tests.base import ApiTestCase, ServiceTestCase
from api.tests.business_spec import spec_rule


# 采样异常判定的温度取值（含边界），每个用例都对应中段业务说明的一条示例口径。
# (温度值, 期望是否异常 is_abnormal, 定位业务依据用的关键词)
TEMPERATURE_CASES = [
    (25, False, '温度 25 正常'),
    (18, False, '边界温度 18 与 30 均为正常'),
    (30, False, '边界温度 18 与 30 均为正常'),
    (17.9, True, '温度 17.9 异常'),
    (30.1, True, '温度 30.1 异常'),
]


class SamplingAbnormalModelTest(ServiceTestCase):
    """目标一：InspectionItem.is_value_normal 温度越界判定。

    业务依据：middle 段【采样异常-数值型】温度正常区间 18~30，
    闭区间边界视为正常，严格越界与缺失（None）视为异常。
    """

    def test_models_is_value_normal_temperature_matrix_matches_spec(self):
        # 逐个温度值断言，每个期望值都能在中段业务说明里找到对应口径
        # is_value_normal 与 is_abnormal 互为相反：正常即非异常
        for temperature, expected_abnormal, keyword in TEMPERATURE_CASES:
            spec_rule(keyword, position='middle')
            with self.subTest(temperature=temperature):
                self.assertEqual(
                    self.item_temperature.is_value_normal(temperature),
                    not expected_abnormal,
                )

    def test_models_is_value_normal_missing_value_is_abnormal(self):
        # 业务依据：采样缺失数值（None）视为异常
        spec_rule('缺失数值（None）视为异常', position='middle')
        self.assertFalse(self.item_temperature.is_value_normal(None))

    def test_models_is_value_normal_choice_status_never_abnormal(self):
        # 业务依据：选择型状态取 ONLINE/OFFLINE 不产生异常，不参与数值越界判定
        spec_rule('采样异常-选择型', position='middle')
        for value in ['ONLINE', 'OFFLINE', None]:
            with self.subTest(value=value):
                self.assertTrue(self.item_status.is_value_normal(value))


class SamplingAbnormalSerializerTest(ServiceTestCase):
    """目标二：InspectionRecordCreateSerializer 采样异常标记与写入校验。

    业务依据：middle 段【采样异常-数值型】判定 is_abnormal，
    以及【采样异常-写入校验】数值型缺 numeric_value / 重复 id / 选择型缺 text_value 返回 400。
    """

    def setUp(self):
        self.factory = APIRequestFactory()
        request = self.factory.post('/api/inspection-records/')
        request.user = self.field_user
        self.context = {'request': request}

    def _serializer(self, item_values, **extra):
        data = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'remarks': '现场巡检',
            'item_values': item_values,
        }
        data.update(extra)
        return InspectionRecordCreateSerializer(data=data, context=self.context)

    def test_serializers_temperature_matrix_sets_is_abnormal(self):
        # 逐个温度值提交，验证 is_abnormal 落库与中段口径一致
        for temperature, expected_abnormal, keyword in TEMPERATURE_CASES:
            spec_rule(keyword, position='middle')
            with self.subTest(temperature=temperature):
                serializer = self._serializer([
                    {'inspection_item_id': self.item_temperature.id, 'numeric_value': temperature},
                    {'inspection_item_id': self.item_status.id, 'text_value': 'ONLINE'},
                ])
                self.assertTrue(serializer.is_valid(), serializer.errors)
                record = serializer.save()
                temp_value = record.item_values.get(inspection_item=self.item_temperature)
                self.assertEqual(temp_value.is_abnormal, expected_abnormal)
                # 选择型状态永不异常
                status_value = record.item_values.get(inspection_item=self.item_status)
                self.assertFalse(status_value.is_abnormal)

    def test_serializers_temperature_25_creates_normal_item_value(self):
        # 业务依据：温度 25 应创建正常 InspectionItemValue
        spec_rule('温度 25 正常', position='middle')
        serializer = self._serializer([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
        ])
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertIsInstance(value, InspectionItemValue)
        self.assertFalse(value.is_abnormal)
        self.assertEqual(value.numeric_value, 25)

    def test_serializers_missing_numeric_value_returns_readable_error(self):
        # 业务依据：数值型缺 numeric_value 返回 400，错误信息需可读（点名指标并说明需要数值）
        spec_rule('采样异常-写入校验', position='middle')
        serializer = self._serializer([
            {'inspection_item_id': self.item_temperature.id},
        ])
        self.assertFalse(serializer.is_valid())
        message = str(serializer.errors)
        self.assertIn(self.item_temperature.name, message)
        self.assertIn('需要数值', message)

    def test_serializers_duplicate_item_id_returns_readable_error(self):
        # 业务依据：同一采样记录重复 inspection_item_id 返回 400，错误信息说明重复
        spec_rule('采样异常-写入校验', position='middle')
        serializer = self._serializer([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 26},
        ])
        self.assertFalse(serializer.is_valid())
        self.assertIn('item_values', serializer.errors)
        self.assertIn('重复', str(serializer.errors['item_values']))

    def test_serializers_status_missing_text_value_returns_readable_error(self):
        # 业务依据：选择型 STATUS 缺 text_value 返回 400，错误信息点名指标并说明需要文本值
        spec_rule('选择型指标缺 text_value', position='middle')
        serializer = self._serializer([
            {'inspection_item_id': self.item_status.id},
        ])
        self.assertFalse(serializer.is_valid())
        message = str(serializer.errors)
        self.assertIn(self.item_status.name, message)
        self.assertIn('需要文本值', message)

    def test_serializers_empty_item_values_returns_readable_error(self):
        # 业务依据：item_values 为空返回 400
        spec_rule('item_values 为空同样返回 400', position='middle')
        serializer = self._serializer([])
        self.assertFalse(serializer.is_valid())
        self.assertIn('item_values', serializer.errors)
        self.assertIn('至少', str(serializer.errors['item_values']))


class SamplingAbnormalApiTest(ApiTestCase):
    """目标三：InspectionRecordViewSet 采样提交接口。

    业务依据：head 段角色写入权限 + middle 段采样异常判定与写入校验。
    场景固定为数据采集员向 MP-AIR-001 提交温度、设备状态与备注。
    """

    URL = '/api/inspection-records/'

    def _payload(self, item_values, remarks='现场巡检备注'):
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'remarks': remarks,
            'item_values': item_values,
        }

    def test_views_field_temperature_25_creates_normal_value(self):
        # 业务依据：温度 25 创建正常 InspectionItemValue（is_abnormal=False）
        spec_rule('温度 25 正常', position='middle')
        self.as_field()
        resp = self.client.post(self.URL, self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_status.id, 'text_value': 'ONLINE'},
        ]), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        record = InspectionRecord.objects.latest('created_at')
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertFalse(temp_value.is_abnormal)
        self.assertEqual(record.remarks, '现场巡检备注')

    def test_views_field_temperature_out_of_range_marks_abnormal(self):
        # 业务依据：温度 17.9 / 30.1 自动 is_abnormal=True
        for temperature, keyword in [(17.9, '温度 17.9 异常'), (30.1, '温度 30.1 异常')]:
            spec_rule(keyword, position='middle')
            with self.subTest(temperature=temperature):
                self.as_field()
                resp = self.client.post(self.URL, self._payload([
                    {'inspection_item_id': self.item_temperature.id, 'numeric_value': temperature},
                    {'inspection_item_id': self.item_status.id, 'text_value': 'OFFLINE'},
                ]), format='json')
                self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
                record = InspectionRecord.objects.latest('created_at')
                temp_value = record.item_values.get(inspection_item=self.item_temperature)
                self.assertTrue(temp_value.is_abnormal)

    def test_views_field_missing_numeric_value_returns_400_readable(self):
        # 业务依据：缺 numeric_value 返回 400 且错误信息可读
        spec_rule('采样异常-写入校验', position='middle')
        self.as_field()
        resp = self.client.post(self.URL, self._payload([
            {'inspection_item_id': self.item_temperature.id},
        ]), format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        message = str(resp.data)
        self.assertIn(self.item_temperature.name, message)
        self.assertIn('需要数值', message)

    def test_views_field_duplicate_item_id_returns_400_readable(self):
        # 业务依据：重复 inspection_item_id 返回 400 且错误信息可读
        spec_rule('采样异常-写入校验', position='middle')
        self.as_field()
        resp = self.client.post(self.URL, self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 26},
        ]), format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('item_values', resp.data)
        self.assertIn('重复', str(resp.data['item_values']))

    def test_views_field_status_missing_text_value_returns_400_readable(self):
        # 业务依据：STATUS 未传 text_value 返回 400 且错误信息可读
        spec_rule('选择型指标缺 text_value', position='middle')
        self.as_field()
        resp = self.client.post(self.URL, self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
            {'inspection_item_id': self.item_status.id},
        ]), format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        message = str(resp.data)
        self.assertIn(self.item_status.name, message)
        self.assertIn('需要文本值', message)

    def test_views_field_observer_submit_returns_403(self):
        # 业务依据：head 段质量分析员不能提交采样记录
        spec_rule('不能提交采样记录', position='head')
        self.as_observer()
        resp = self.client.post(self.URL, self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
        ]), format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_field_admin_submit_returns_201(self):
        # 业务依据：head 段平台配置员也可提交原始记录
        spec_rule('平台配置员可以提交采样', position='head')
        self.as_admin()
        resp = self.client.post(self.URL, self._payload([
            {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25},
        ]), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
