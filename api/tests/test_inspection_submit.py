"""
现场采样提交流程专项高强度测试
数据采集员向 MP-AIR-001 提交温度（TEMP, NUMERIC, 18~30）、
设备状态（STATUS, CHOICE, ONLINE/OFFLINE）和备注（remarks）。

三层覆盖：
  1. InspectionItem.is_value_normal          —— 数值边界判定
  2. InspectionRecordCreateSerializer        —— is_abnormal 自动落库 + 可读校验错误
  3. InspectionRecordViewSet (POST 接口)     —— 201 创建 / 400 可读错误信息 / 权限

业务依据来自 BUSINESS_SPEC_TEXT 中段“采样异常规则”。
"""
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from api.models import InspectionRecord, InspectionItemValue
from api.serializers import InspectionRecordCreateSerializer
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


class InspectionItemValueNormalTests(BaseTestCase):
    """InspectionItem.is_value_normal 边界与类型判定。"""

    def test_item_value_normal_business_rule_from_midsection(self):
        section = get_business_spec_section('数值低于 min_value 或高于 max_value')
        self.assertIn('18.0', section)
        self.assertIn('30.0', section)
        self.assertIn('边界值视为正常', section)
        self.assertIn('is_abnormal=True', section)

    def test_item_value_normal_25_is_normal(self):
        self.assertTrue(self.item_temperature.is_value_normal(25))

    def test_item_value_normal_lower_boundary_18_is_normal(self):
        self.assertTrue(self.item_temperature.is_value_normal(18))
        self.assertTrue(self.item_temperature.is_value_normal(18.0))

    def test_item_value_normal_upper_boundary_30_is_normal(self):
        self.assertTrue(self.item_temperature.is_value_normal(30))
        self.assertTrue(self.item_temperature.is_value_normal(30.0))

    def test_item_value_normal_17_9_is_abnormal(self):
        self.assertFalse(self.item_temperature.is_value_normal(17.9))

    def test_item_value_normal_30_1_is_abnormal(self):
        self.assertFalse(self.item_temperature.is_value_normal(30.1))

    def test_item_value_normal_extreme_values(self):
        self.assertFalse(self.item_temperature.is_value_normal(-100))
        self.assertFalse(self.item_temperature.is_value_normal(1000))

    def test_item_value_normal_none_for_numeric_is_abnormal(self):
        self.assertFalse(self.item_temperature.is_value_normal(None))

    def test_item_value_normal_choice_type_always_true(self):
        self.assertTrue(self.item_status.is_value_normal('ONLINE'))
        self.assertTrue(self.item_status.is_value_normal('OFFLINE'))
        self.assertTrue(self.item_status.is_value_normal(None))

    def test_item_value_normal_string_numeric_is_comparable(self):
        self.assertTrue(self.item_temperature.is_value_normal('25'))
        self.assertFalse(self.item_temperature.is_value_normal('5'))


class InspectionRecordCreateSerializerTests(BaseTestCase):
    """InspectionRecordCreateSerializer 自动异常判定与校验错误。"""

    def _payload(self, temp=25.0, status_text='ONLINE', remarks='现场采样',
                 include_temp=True, include_status=True,
                 temp_value='__present__', duplicate_temp=False):
        item_values = []
        if include_temp:
            entry = {'inspection_item_id': self.item_temperature.id}
            if temp_value != '__present__':
                entry['numeric_value'] = temp_value
            elif include_temp:
                entry['numeric_value'] = temp
            item_values.append(entry)
            if duplicate_temp:
                item_values.append({'inspection_item_id': self.item_temperature.id,
                                    'numeric_value': 26.0})
        if include_status:
            entry = {'inspection_item_id': self.item_status.id}
            if status_text is not None:
                entry['text_value'] = status_text
            item_values.append(entry)
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'inspection_time': timezone.now().isoformat(),
            'remarks': remarks,
            'item_values': item_values,
        }

    def _serialize(self, payload):
        request = type('R', (), {'user': self.field_user})()
        return InspectionRecordCreateSerializer(
            data=payload, context={'request': request},
        )

    def test_serializer_temp_25_creates_normal_value(self):
        serializer = self._serialize(self._payload(temp=25.0))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertEqual(temp_value.numeric_value, 25.0)
        self.assertFalse(temp_value.is_abnormal)

    def test_serializer_temp_17_9_marks_abnormal(self):
        section = get_business_spec_section('数值低于 18 或高于 30')
        self.assertIn('is_abnormal=True', section)

        serializer = self._serialize(self._payload(temp=17.9))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(temp_value.is_abnormal)

    def test_serializer_temp_30_1_marks_abnormal(self):
        serializer = self._serialize(self._payload(temp=30.1))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(temp_value.is_abnormal)

    def test_serializer_remarks_persisted(self):
        serializer = self._serialize(self._payload(remarks='设备运行平稳'))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        self.assertEqual(record.remarks, '设备运行平稳')

    def test_serializer_inspector_is_field_worker(self):
        serializer = self._serialize(self._payload())
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        self.assertEqual(record.inspector, self.field_user)

    def test_serializer_missing_numeric_value_returns_readable_error(self):
        payload = self._payload(include_temp=True, temp_value=None)
        serializer = self._serialize(payload)
        self.assertFalse(serializer.is_valid())
        messages = repr(serializer.errors)
        self.assertIn('需要数值', messages)

    def test_serializer_numeric_value_omitted_returns_readable_error(self):
        class _Omit:
            pass
        payload = self._payload()
        payload['item_values'][0].pop('numeric_value', None)
        serializer = self._serialize(payload)
        self.assertFalse(serializer.is_valid())
        self.assertIn('需要数值', repr(serializer.errors))

    def test_serializer_status_missing_text_value_returns_readable_error(self):
        payload = self._payload(status_text=None)
        serializer = self._serialize(payload)
        self.assertFalse(serializer.is_valid())
        messages = repr(serializer.errors)
        self.assertIn('需要文本值', messages)
        self.assertIn('设备状态', messages)

    def test_serializer_duplicate_inspection_item_id_rejected(self):
        section = get_business_spec_section('不能出现重复 inspection_item_id')
        self.assertIn('重复', section)

        payload = self._payload(duplicate_temp=True)
        serializer = self._serialize(payload)
        self.assertFalse(serializer.is_valid())
        self.assertIn('重复', repr(serializer.errors))

    def test_serializer_empty_item_values_rejected(self):
        payload = self._payload(include_temp=False, include_status=False)
        serializer = self._serialize(payload)
        self.assertFalse(serializer.is_valid())
        self.assertIn('至少需要填写一个', repr(serializer.errors))


class InspectionRecordViewSetApiTests(BaseTestCase):
    """InspectionRecordViewSet POST 接口测试。"""

    def _api_payload(self, temp=25.0, status_text='ONLINE', remarks='现场采样',
                     with_temp_value=True, with_status_text=True,
                     duplicate_temp=False):
        temp_entry = {'inspection_item_id': self.item_temperature.id}
        if with_temp_value:
            temp_entry['numeric_value'] = temp
        item_values = [temp_entry]
        if duplicate_temp:
            item_values.append({'inspection_item_id': self.item_temperature.id,
                                'numeric_value': 26.0})
        status_entry = {'inspection_item_id': self.item_status.id}
        if with_status_text:
            status_entry['text_value'] = status_text
        item_values.append(status_entry)
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'inspection_time': timezone.now().isoformat(),
            'remarks': remarks,
            'item_values': item_values,
        }

    def test_api_field_worker_temp_25_creates_normal_record(self):
        url = reverse('inspectionrecord-list')
        payload = self._api_payload(temp=25.0, remarks='正常采样')
        resp = self.field_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        record = InspectionRecord.objects.filter(
            monitoring_point=self.monitoring_point_A,
        ).latest('id')
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        status_value = record.item_values.get(inspection_item=self.item_status)
        self.assertEqual(temp_value.numeric_value, 25.0)
        self.assertFalse(temp_value.is_abnormal)
        self.assertEqual(status_value.text_value, 'ONLINE')
        self.assertEqual(record.remarks, '正常采样')

    def test_api_field_worker_temp_17_9_is_abnormal(self):
        section = get_business_spec_section('低于 min_value')
        self.assertIn('is_abnormal=True', section)

        url = reverse('inspectionrecord-list')
        resp = self.field_client.post(
            url, self._api_payload(temp=17.9), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        record = InspectionRecord.objects.filter(
            monitoring_point=self.monitoring_point_A,
        ).latest('id')
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(temp_value.is_abnormal)

    def test_api_field_worker_temp_30_1_is_abnormal(self):
        url = reverse('inspectionrecord-list')
        resp = self.field_client.post(
            url, self._api_payload(temp=30.1), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        record = InspectionRecord.objects.filter(
            monitoring_point=self.monitoring_point_A,
        ).latest('id')
        temp_value = record.item_values.get(inspection_item=self.item_temperature)
        self.assertTrue(temp_value.is_abnormal)

    def test_api_missing_numeric_value_returns_400_readable(self):
        url = reverse('inspectionrecord-list')
        payload = self._api_payload(with_temp_value=False)
        resp = self.field_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('需要数值', resp.content.decode())

    def test_api_status_missing_text_value_returns_400_readable(self):
        url = reverse('inspectionrecord-list')
        payload = self._api_payload(with_status_text=False)
        resp = self.field_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        body = resp.content.decode()
        self.assertIn('需要文本值', body)
        self.assertIn('设备状态', body)

    def test_api_duplicate_item_returns_400_readable(self):
        url = reverse('inspectionrecord-list')
        payload = self._api_payload(duplicate_temp=True)
        resp = self.field_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('重复', resp.content.decode())

    def test_api_observer_cannot_submit_returns_403(self):
        section = get_business_spec_section('数据采集员（FIELD_WORKER）')
        self.assertIn('提交采样记录', section)

        url = reverse('inspectionrecord-list')
        resp = self.observer_client.post(
            url, self._api_payload(), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_api_admin_can_submit(self):
        url = reverse('inspectionrecord-list')
        resp = self.admin_client.post(
            url, self._api_payload(temp=22.0), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)

    def test_api_unauthenticated_returns_401(self):
        url = reverse('inspectionrecord-list')
        resp = self.api_client.post(
            url, self._api_payload(), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_api_monitoring_point_is_mp_air_001(self):
        url = reverse('inspectionrecord-list')
        resp = self.field_client.post(
            url, self._api_payload(), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        record = InspectionRecord.objects.filter(
            monitoring_point=self.monitoring_point_A,
        ).latest('id')
        self.assertEqual(record.monitoring_point.code, 'MP-AIR-001')
