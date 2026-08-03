"""
api/serializers.py 测试
覆盖 User / MonitoringPoint / InspectionItem / InspectionRecord 等序列化器字段命名
以及创建/校验逻辑（is_abnormal、monitoring_point_id、item_values 等）。
"""
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from api.models import (
    InspectionRecord, InspectionItemValue, Incident, HealthScoreRecord,
    HealthScoreDetail,
)
from api.serializers import (
    UserSerializer, UserCreateSerializer,
    MonitoringPointSerializer, InspectionItemSerializer,
    InspectionItemValueSerializer, InspectionItemValueCreateSerializer,
    InspectionRecordSerializer, InspectionRecordCreateSerializer,
    CalibrationRecordSerializer, CalibrationRecordCreateSerializer,
    MaintenanceRecordSerializer, IncidentSerializer, IncidentCreateSerializer,
    IncidentStatusUpdateSerializer, HealthScoreRecordSerializer,
    HealthScoreManualAdjustSerializer,
)
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


class SerializerUserTests(BaseTestCase):

    def test_serializers_user_output_fields(self):
        data = UserSerializer(self.admin_user).data
        for field in ['id', 'username', 'real_name', 'role', 'role_display', 'phone', 'is_active']:
            self.assertIn(field, data)
        self.assertEqual(data['role'], 'ADMIN')
        self.assertEqual(data['role_display'], '平台配置员')

    def test_serializers_user_create_sets_password(self):
        payload = {
            'username': 'new_field', 'real_name': '新采集员',
            'role': 'FIELD_WORKER', 'phone': '13900000000', 'password': 'New@12345',
        }
        serializer = UserCreateSerializer(data=payload)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        user = serializer.save()
        self.assertTrue(user.check_password('New@12345'))
        self.assertEqual(user.role, 'FIELD_WORKER')


class SerializerMonitoringPointTests(BaseTestCase):

    def test_serializers_monitoring_point_fields_match_naming(self):
        section = get_business_spec_section('监测点的序列化字段必须包含')
        self.assertIn('monitoring_point_id', section)
        self.assertIn('today_health_score', section)

        data = MonitoringPointSerializer(self.monitoring_point_A).data
        for field in ['id', 'code', 'name', 'data_domain', 'capacity',
                      'current_count', 'is_active', 'today_health_score']:
            self.assertIn(field, data)
        self.assertEqual(data['code'], 'MP-AIR-001')
        self.assertEqual(data['data_domain'], '气体站')
        self.assertEqual(data['capacity'], 10)
        self.assertEqual(data['current_count'], 7)
        self.assertIsNone(data['today_health_score'])

    def test_serializers_monitoring_point_today_health_score(self):
        HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=88.0, base_score=100, deduction=12, addition=0,
            risk_level='GOOD',
        )
        data = MonitoringPointSerializer(self.monitoring_point_A).data
        self.assertIsNotNone(data['today_health_score'])
        self.assertEqual(data['today_health_score']['total_score'], 88.0)
        self.assertEqual(data['today_health_score']['risk_level'], 'GOOD')


class SerializerInspectionItemTests(BaseTestCase):

    def test_serializers_inspection_item_fields(self):
        section = get_business_spec_section('传感指标必须包含')
        self.assertIn('value_type', section)
        self.assertIn('min_value', section)
        self.assertIn('choice_options', section)

        data = InspectionItemSerializer(self.item_temperature).data
        for field in ['id', 'code', 'name', 'value_type', 'value_type_display',
                      'min_value', 'max_value', 'choice_options', 'unit_display']:
            self.assertIn(field, data)
        self.assertEqual(data['code'], 'TEMP')
        self.assertEqual(data['value_type'], 'NUMERIC')
        self.assertEqual(data['min_value'], 18)
        self.assertEqual(data['max_value'], 30)

    def test_serializers_choice_item_options(self):
        data = InspectionItemSerializer(self.item_status).data
        self.assertEqual(data['value_type'], 'CHOICE')
        self.assertEqual(data['choice_options'], ['ONLINE', 'OFFLINE'])


class SerializerInspectionRecordTests(BaseTestCase):

    def test_serializers_record_create_marks_numeric_abnormal(self):
        section = get_business_spec_section('若数值低于 min_value 或高于 max_value')
        self.assertIn('is_abnormal=True', section)

        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'inspection_time': timezone.now().isoformat(),
            'remarks': '高温采样',
            'item_values': [
                {'inspection_item_id': self.item_temperature.id, 'numeric_value': 35.0},
                {'inspection_item_id': self.item_status.id, 'text_value': 'ONLINE'},
            ],
        }
        request = type('R', (), {'user': self.field_user})()
        serializer = InspectionRecordCreateSerializer(data=payload, context={'request': request})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()

        values = {v.inspection_item.code: v for v in record.item_values.all()}
        self.assertTrue(values['TEMP'].is_abnormal)
        self.assertFalse(values['STATUS'].is_abnormal)

    def test_serializers_record_create_normal_value(self):
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'inspection_time': timezone.now().isoformat(),
            'item_values': [
                {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25.0},
            ],
        }
        request = type('R', (), {'user': self.field_user})()
        serializer = InspectionRecordCreateSerializer(data=payload, context={'request': request})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        record = serializer.save()
        self.assertFalse(record.item_values.first().is_abnormal)

    def test_serializers_record_create_rejects_empty_item_values(self):
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'item_values': [],
        }
        request = type('R', (), {'user': self.field_user})()
        serializer = InspectionRecordCreateSerializer(data=payload, context={'request': request})
        self.assertFalse(serializer.is_valid())

    def test_serializers_record_create_rejects_duplicate_items(self):
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'item_values': [
                {'inspection_item_id': self.item_temperature.id, 'numeric_value': 25.0},
                {'inspection_item_id': self.item_temperature.id, 'numeric_value': 26.0},
            ],
        }
        request = type('R', (), {'user': self.field_user})()
        serializer = InspectionRecordCreateSerializer(data=payload, context={'request': request})
        self.assertFalse(serializer.is_valid())

    def test_serializers_item_value_create_validates_numeric_required(self):
        serializer = InspectionItemValueCreateSerializer(data={
            'inspection_item_id': self.item_temperature.id,
        })
        self.assertFalse(serializer.is_valid())

    def test_serializers_item_value_create_validates_text_required(self):
        serializer = InspectionItemValueCreateSerializer(data={
            'inspection_item_id': self.item_status.id,
        })
        self.assertFalse(serializer.is_valid())

    def test_serializers_record_output_naming(self):
        record = self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
            {'item': self.item_status, 'text_value': 'ONLINE'},
        ])
        data = InspectionRecordSerializer(record).data
        for field in ['monitoring_point_id', 'monitoring_point_code', 'inspector_name',
                      'item_values', 'inspection_time']:
            self.assertIn(field, data)
        self.assertEqual(data['monitoring_point_id'], self.monitoring_point_A.id)
        self.assertEqual(len(data['item_values']), 2)
        first = data['item_values'][0]
        for field in ['inspection_item_id', 'inspection_item_code',
                      'numeric_value', 'is_abnormal', 'display_value']:
            self.assertIn(field, first)


class SerializerOtherRecordTests(BaseTestCase):

    def test_serializers_calibration_create_assigns_calibrator(self):
        request = type('R', (), {'user': self.field_user})()
        serializer = CalibrationRecordCreateSerializer(data={
            'monitoring_point_id': self.monitoring_point_A.id,
            'calibration_medium': '标准气体',
            'calibration_amount': 2.0,
            'calibration_time': timezone.now().isoformat(),
        }, context={'request': request})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        rec = serializer.save()
        self.assertEqual(rec.calibrator, self.field_user)
        data = CalibrationRecordSerializer(rec).data
        self.assertIn('monitoring_point_id', data)
        self.assertEqual(data['calibrator_name'], '现场采集员')

    def test_serializers_maintenance_output_fields(self):
        rec = self.create_maintenance_record(mtype='DAILY', duration=20)
        data = MaintenanceRecordSerializer(rec).data
        self.assertIn('maintenance_type_display', data)
        self.assertEqual(data['maintenance_type'], 'DAILY')
        self.assertEqual(data['maintenance_type_display'], '日常维护')

    def test_serializers_incident_create_assigns_reporter(self):
        request = type('R', (), {'user': self.field_user})()
        serializer = IncidentCreateSerializer(data={
            'monitoring_point_id': self.monitoring_point_A.id,
            'title': '温度异常', 'description': '高温',
            'severity': 'HIGH',
        }, context={'request': request})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        incident = serializer.save()
        self.assertEqual(incident.reporter, self.field_user)
        data = IncidentSerializer(incident).data
        self.assertIn('status_display', data)
        self.assertIn('severity_display', data)

    def test_serializers_incident_status_requires_resolution_when_resolved(self):
        incident = self.create_incident(status='OPEN')
        request = type('R', (), {'user': self.admin_user})()
        serializer = IncidentStatusUpdateSerializer(
            incident, data={'status': 'RESOLVED'}, context={'request': request},
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with self.assertRaises(ValidationError):
            serializer.save()

    def test_serializers_incident_status_creates_update_log(self):
        incident = self.create_incident(status='OPEN')
        request = type('R', (), {'user': self.admin_user})()
        serializer = IncidentStatusUpdateSerializer(
            incident,
            data={'status': 'IN_PROGRESS', 'comment': '开始处理'},
            context={'request': request},
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        incident.refresh_from_db()
        self.assertEqual(incident.status, 'IN_PROGRESS')
        self.assertEqual(incident.updates.count(), 1)


class SerializerHealthScoreTests(BaseTestCase):

    def test_serializers_health_score_record_fields(self):
        section = get_business_spec_section('评分字段必须包含')
        self.assertIn('total_score', section)
        self.assertIn('risk_level', section)

        record = HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
            total_score=55.0, base_score=100, deduction=45, risk_level='WARNING',
        )
        HealthScoreDetail.objects.create(
            score_record=record, score_type='DEDUCTION',
            source_type='inspection_abnormal', score_value=10, description='温度异常',
        )
        data = HealthScoreRecordSerializer(record).data
        for field in ['monitoring_point_id', 'total_score', 'base_score',
                      'deduction', 'addition', 'risk_level', 'risk_level_display',
                      'inspection_abnormal_count', 'open_incidents_count',
                      'calibration_completion_rate', 'maintenance_completion_rate',
                      'capacity_ratio', 'details']:
            self.assertIn(field, data)
        self.assertEqual(data['risk_level'], 'WARNING')
        self.assertEqual(len(data['details']), 1)

    def test_serializers_manual_adjust_validates_inputs(self):
        serializer = HealthScoreManualAdjustSerializer(data={
            'score_value': -5, 'description': '人工扣分',
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)

        bad = HealthScoreManualAdjustSerializer(data={'score_value': 5})
        self.assertFalse(bad.is_valid())
