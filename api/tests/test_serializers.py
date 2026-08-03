"""
序列化器层测试
覆盖所有序列化器的序列化、创建、验证逻辑
"""
import pytest
from datetime import timedelta
from django.utils import timezone
from rest_framework import serializers as drf_serializers

from api.models import (
    User, MonitoringPoint, InspectionItem, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident,
    HealthScoreConfig, HealthScoreInspectionItem, HealthScoreRiskThreshold,
    HealthScoreRecord, HealthScoreDetail,
)
from api.serializers import (
    UserSerializer, UserCreateSerializer,
    MonitoringPointSerializer,
    InspectionItemSerializer,
    InspectionItemValueSerializer, InspectionItemValueCreateSerializer,
    InspectionRecordSerializer, InspectionRecordCreateSerializer,
    CalibrationRecordSerializer, CalibrationRecordCreateSerializer,
    MaintenanceRecordSerializer, MaintenanceRecordCreateSerializer,
    IncidentSerializer, IncidentCreateSerializer, IncidentStatusUpdateSerializer,
    HealthScoreConfigSerializer,
    HealthScoreInspectionItemSerializer,
    HealthScoreRiskThresholdSerializer,
    HealthScoreRecordSerializer, HealthScoreRecordListSerializer,
    HealthScoreDetailSerializer,
    HealthScoreManualAdjustSerializer,
)


class MockRequest:
    def __init__(self, user):
        self.user = user


def make_request(user):
    return MockRequest(user)


# ──────────────────────────────────────────────
# UserSerializer / UserCreateSerializer
# ──────────────────────────────────────────────

def test_serializers_user_serialize_contains_role_display(admin_user, spec_section):
    section = spec_section('[SECTION-01]')
    assert 'ADMIN' in section
    assert '平台配置员' in section

    data = UserSerializer(admin_user).data
    assert data['username'] == 'admin_user'
    assert data['real_name'] == '平台管理员'
    assert data['role'] == 'ADMIN'
    assert data['role_display'] == '平台配置员'
    assert 'password' not in data


def test_serializers_user_create_encrypts_password(db, spec_section):
    section = spec_section('[SECTION-01]')
    assert 'FIELD_WORKER' in section

    serializer = UserCreateSerializer(data={
        'username': 'new_field',
        'real_name': '新采集员',
        'role': 'FIELD_WORKER',
        'phone': '13900000000',
        'password': 'secret123456',
    })
    assert serializer.is_valid(), serializer.errors
    user = serializer.save()

    assert user.username == 'new_field'
    assert user.password != 'secret123456'
    assert user.check_password('secret123456') is True
    assert user.role == 'FIELD_WORKER'


def test_serializers_user_create_role_display_field(observer_user, spec_section):
    section = spec_section('[SECTION-01]')
    assert 'OBSERVER' in section
    assert '质量分析员' in section

    data = UserSerializer(observer_user).data
    assert data['role'] == 'OBSERVER'
    assert data['role_display'] == '质量分析员'


# ──────────────────────────────────────────────
# MonitoringPointSerializer
# ──────────────────────────────────────────────

def test_serializers_monitoring_point_serialize_contains_key_fields(monitoring_point_a, spec_section):
    section = spec_section('[SECTION-02]')
    assert 'code' in section
    assert 'name' in section
    assert 'data_domain' in section
    assert 'capacity' in section

    data = MonitoringPointSerializer(monitoring_point_a).data
    assert data['code'] == 'MP-AIR-001'
    assert data['name'] == '气体站A区监测点'
    assert data['data_domain'] == '气体站'
    assert data['data_domain_display'] == '气体站'
    assert data['capacity'] == 10
    assert data['current_count'] == 7
    assert 'today_health_score' in data


def test_serializers_monitoring_point_today_health_score_none_when_no_score(monitoring_point_a, spec_section):
    section = spec_section('[SECTION-10]')
    assert 'today_health_score' in section

    data = MonitoringPointSerializer(monitoring_point_a).data
    assert data['today_health_score'] is None


def test_serializers_monitoring_point_today_health_score_dict_when_score_exists(monitoring_point_a, spec_section):
    section = spec_section('[SECTION-10]')
    assert 'total_score' in section
    assert 'risk_level' in section
    assert 'deduction' in section
    assert 'addition' in section

    today = timezone.now().date()
    HealthScoreRecord.objects.create(
        score_date=today,
        monitoring_point=monitoring_point_a,
        total_score=85.5,
        risk_level='GOOD',
        deduction=10.0,
        addition=0.0,
        is_calculated=True,
        calculated_at=timezone.now(),
    )

    data = MonitoringPointSerializer(monitoring_point_a).data
    score = data['today_health_score']
    assert score is not None
    assert score['total_score'] == 85.5
    assert score['risk_level'] == 'GOOD'
    assert score['risk_level_display'] == '良好'
    assert score['deduction'] == 10.0
    assert score['addition'] == 0.0


# ──────────────────────────────────────────────
# InspectionItemSerializer
# ──────────────────────────────────────────────

def test_serializers_inspection_item_serialize_contains_display_fields(item_temperature, spec_section):
    section = spec_section('[SECTION-03]')
    assert 'NUMERIC' in section
    assert 'value_type' in section
    assert 'min_value' in section
    assert 'max_value' in section

    data = InspectionItemSerializer(item_temperature).data
    assert data['code'] == 'TEMP'
    assert data['name'] == '温度'
    assert data['value_type'] == 'NUMERIC'
    assert data['value_type_display'] == '数值型'
    assert data['min_value'] == 18.0
    assert data['max_value'] == 30.0
    assert 'unit_display' in data


def test_serializers_inspection_item_unit_display_preset_unit(item_temperature):
    data = InspectionItemSerializer(item_temperature).data
    assert data['unit'] == '°C'
    assert data['unit_display'] == '摄氏度'


def test_serializers_inspection_item_unit_display_custom_unit(db):
    item = InspectionItem.objects.create(
        code='CUSTOM_ITEM',
        name='自定义指标',
        value_type=InspectionItem.ValueType.NUMERIC,
        unit=InspectionItem.Unit.CUSTOM,
        custom_unit='个/立方米',
        is_active=True,
    )
    data = InspectionItemSerializer(item).data
    assert data['unit'] == 'CUSTOM'
    assert data['unit_display'] == '个/立方米'


def test_serializers_inspection_item_choice_type(item_status, spec_section):
    section = spec_section('[SECTION-03]')
    assert 'CHOICE' in section
    assert 'choice_options' in section

    data = InspectionItemSerializer(item_status).data
    assert data['value_type'] == 'CHOICE'
    assert data['value_type_display'] == '选择型'
    assert data['choice_options'] == ['ONLINE', 'OFFLINE']


# ──────────────────────────────────────────────
# InspectionItemValueSerializer / InspectionItemValueCreateSerializer
# ──────────────────────────────────────────────

def test_serializers_item_value_serialize_contains_fields(normal_inspection_record, spec_section):
    section = spec_section('[SECTION-04]')
    assert 'is_abnormal' in section
    assert 'numeric_value' in section

    value = normal_inspection_record.item_values.first()
    data = InspectionItemValueSerializer(value).data
    assert data['inspection_item_id'] is not None
    assert 'inspection_item_code' in data
    assert 'inspection_item_name' in data
    assert 'numeric_value' in data
    assert 'boolean_value' in data
    assert 'text_value' in data
    assert 'is_abnormal' in data
    assert 'display_value' in data


def test_serializers_item_value_create_numeric_requires_numeric_value(item_temperature, spec_section):
    section = spec_section('[SECTION-03]')
    assert 'NUMERIC' in section

    serializer = InspectionItemValueCreateSerializer(data={
        'inspection_item_id': item_temperature.id,
    })
    with pytest.raises(drf_serializers.ValidationError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert '需要数值' in str(exc_info.value)


def test_serializers_item_value_create_boolean_requires_boolean_value(db, spec_section):
    section = spec_section('[SECTION-03]')
    assert 'BOOLEAN' in section

    item = InspectionItem.objects.create(
        code='BOOL_ITEM',
        name='布尔指标',
        value_type=InspectionItem.ValueType.BOOLEAN,
        unit=InspectionItem.Unit.NONE,
        is_active=True,
    )
    serializer = InspectionItemValueCreateSerializer(data={
        'inspection_item_id': item.id,
    })
    with pytest.raises(drf_serializers.ValidationError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert '需要布尔值' in str(exc_info.value)


def test_serializers_item_value_create_text_requires_text_value(db, spec_section):
    section = spec_section('[SECTION-03]')
    assert 'TEXT' in section

    item = InspectionItem.objects.create(
        code='TEXT_ITEM',
        name='文本指标',
        value_type=InspectionItem.ValueType.TEXT,
        unit=InspectionItem.Unit.NONE,
        is_active=True,
    )
    serializer = InspectionItemValueCreateSerializer(data={
        'inspection_item_id': item.id,
    })
    with pytest.raises(drf_serializers.ValidationError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert '需要文本值' in str(exc_info.value)


def test_serializers_item_value_create_choice_requires_text_value(item_status, spec_section):
    section = spec_section('[SECTION-03]')
    assert 'CHOICE' in section

    serializer = InspectionItemValueCreateSerializer(data={
        'inspection_item_id': item_status.id,
    })
    with pytest.raises(drf_serializers.ValidationError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert '需要文本值' in str(exc_info.value)


def test_serializers_item_value_create_numeric_valid(item_temperature):
    serializer = InspectionItemValueCreateSerializer(data={
        'inspection_item_id': item_temperature.id,
        'numeric_value': 25.0,
    })
    assert serializer.is_valid(), serializer.errors


# ──────────────────────────────────────────────
# InspectionRecordSerializer / InspectionRecordCreateSerializer
# ──────────────────────────────────────────────

def test_serializers_inspection_record_serialize_contains_nested_item_values(normal_inspection_record, spec_section):
    section = spec_section('[SECTION-04]')
    assert 'item_values' in section
    assert 'monitoring_point_id' in section

    data = InspectionRecordSerializer(normal_inspection_record).data
    assert data['monitoring_point_id'] is not None
    assert data['monitoring_point_code'] == 'MP-AIR-001'
    assert data['monitoring_point_name'] == '气体站A区监测点'
    assert data['inspector_name'] == '采集员张三'
    assert isinstance(data['item_values'], list)
    assert len(data['item_values']) == 2


def test_serializers_inspection_record_create_validates_empty_item_values(monitoring_point_a, field_user, spec_section):
    section = spec_section('[SECTION-04]')
    assert '至少包含一个传感指标值' in section

    serializer = InspectionRecordCreateSerializer(
        data={
            'monitoring_point_id': monitoring_point_a.id,
            'inspection_time': timezone.now().isoformat(),
            'item_values': [],
        },
        context={'request': make_request(field_user)},
    )
    with pytest.raises(drf_serializers.ValidationError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert '至少需要填写一个传感指标' in str(exc_info.value)


def test_serializers_inspection_record_create_validates_duplicate_items(
    monitoring_point_a, field_user, item_temperature, spec_section
):
    section = spec_section('[SECTION-04]')
    assert '不能出现重复的inspection_item_id' in section

    serializer = InspectionRecordCreateSerializer(
        data={
            'monitoring_point_id': monitoring_point_a.id,
            'inspection_time': timezone.now().isoformat(),
            'item_values': [
                {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
                {'inspection_item_id': item_temperature.id, 'numeric_value': 26.0},
            ],
        },
        context={'request': make_request(field_user)},
    )
    with pytest.raises(drf_serializers.ValidationError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert '存在重复的传感指标' in str(exc_info.value)


def test_serializers_inspection_record_create_sets_inspector_from_request(
    monitoring_point_a, field_user, item_temperature
):
    serializer = InspectionRecordCreateSerializer(
        data={
            'monitoring_point_id': monitoring_point_a.id,
            'inspection_time': timezone.now().isoformat(),
            'item_values': [
                {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            ],
        },
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()

    assert record.inspector == field_user
    assert record.monitoring_point == monitoring_point_a


def test_serializers_inspection_record_create_numeric_abnormal_marks_is_abnormal(
    monitoring_point_a, field_user, item_temperature, spec_section
):
    section = spec_section('[SECTION-04]')
    assert '高于max_value时' in section
    assert 'is_abnormal标记为True' in section

    serializer = InspectionRecordCreateSerializer(
        data={
            'monitoring_point_id': monitoring_point_a.id,
            'inspection_time': timezone.now().isoformat(),
            'item_values': [
                {'inspection_item_id': item_temperature.id, 'numeric_value': 35.0},
            ],
        },
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()

    item_value = record.item_values.first()
    assert item_value.numeric_value == 35.0
    assert item_value.is_abnormal is True


def test_serializers_inspection_record_create_numeric_normal_marks_is_abnormal_false(
    monitoring_point_a, field_user, item_temperature, spec_section
):
    section = spec_section('[SECTION-04]')
    assert 'min_value' in section
    assert 'max_value' in section

    serializer = InspectionRecordCreateSerializer(
        data={
            'monitoring_point_id': monitoring_point_a.id,
            'inspection_time': timezone.now().isoformat(),
            'item_values': [
                {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            ],
        },
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()

    item_value = record.item_values.first()
    assert item_value.numeric_value == 25.0
    assert item_value.is_abnormal is False


# ──────────────────────────────────────────────
# CalibrationRecordSerializer / CalibrationRecordCreateSerializer
# ──────────────────────────────────────────────

def test_serializers_calibration_record_serialize_contains_fields(
    db, monitoring_point_a, field_user, spec_section
):
    record = CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准气体',
        calibration_amount=500.0,
        calibration_time=timezone.now(),
        remarks='例行校准',
    )
    data = CalibrationRecordSerializer(record).data
    assert data['monitoring_point_id'] == monitoring_point_a.id
    assert data['monitoring_point_code'] == 'MP-AIR-001'
    assert data['calibrator_name'] == '采集员张三'
    assert data['calibration_medium'] == '标准气体'
    assert data['calibration_amount'] == 500.0


def test_serializers_calibration_record_create_sets_calibrator_from_request(
    db, monitoring_point_a, field_user
):
    serializer = CalibrationRecordCreateSerializer(
        data={
            'monitoring_point_id': monitoring_point_a.id,
            'calibration_medium': '标准液',
            'calibration_amount': 200.0,
            'calibration_time': timezone.now().isoformat(),
            'remarks': '',
        },
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()
    assert record.calibrator == field_user
    assert record.calibration_medium == '标准液'


# ──────────────────────────────────────────────
# MaintenanceRecordSerializer / MaintenanceRecordCreateSerializer
# ──────────────────────────────────────────────

def test_serializers_maintenance_record_serialize_contains_fields(
    db, monitoring_point_a, field_user, spec_section
):
    record = MaintenanceRecord.objects.create(
        monitoring_point=monitoring_point_a,
        maintainer=field_user,
        maintenance_type=MaintenanceRecord.MaintenanceType.DAILY,
        maintenance_time=timezone.now(),
        duration_minutes=30,
        reagent_used='清洗剂A',
        remarks='日常维护',
    )
    data = MaintenanceRecordSerializer(record).data
    assert data['monitoring_point_id'] == monitoring_point_a.id
    assert data['maintainer_name'] == '采集员张三'
    assert data['maintenance_type'] == 'DAILY'
    assert data['maintenance_type_display'] == '日常维护'
    assert data['duration_minutes'] == 30
    assert data['reagent_used'] == '清洗剂A'


def test_serializers_maintenance_record_create_sets_maintainer_from_request(
    db, monitoring_point_a, field_user
):
    serializer = MaintenanceRecordCreateSerializer(
        data={
            'monitoring_point_id': monitoring_point_a.id,
            'maintenance_type': 'DEEP_CLEAN',
            'maintenance_time': timezone.now().isoformat(),
            'duration_minutes': 60,
            'reagent_used': '',
            'remarks': '',
        },
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()
    assert record.maintainer == field_user
    assert record.maintenance_type == 'DEEP_CLEAN'


# ──────────────────────────────────────────────
# IncidentSerializer / IncidentCreateSerializer / IncidentStatusUpdateSerializer
# ──────────────────────────────────────────────

def test_serializers_incident_serialize_contains_duration_and_updates(open_incident, spec_section):
    section = spec_section('[SECTION-05]')
    assert '质量异常' in section

    data = IncidentSerializer(open_incident).data
    assert data['monitoring_point_id'] is not None
    assert data['monitoring_point_code'] == 'MP-AIR-001'
    assert data['reporter_name'] == '采集员张三'
    assert data['severity'] == 'MEDIUM'
    assert data['severity_display'] == '中'
    assert data['status'] == 'OPEN'
    assert data['status_display'] == '待处理'
    assert 'duration' in data
    assert isinstance(data['duration'], (int, float))
    assert isinstance(data['updates'], list)


def test_serializers_incident_duration_for_resolved_incident(db, monitoring_point_a, field_user):
    incident_time = timezone.now() - timedelta(hours=5)
    resolved_time = timezone.now() - timedelta(hours=2)
    incident = Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=field_user,
        title='已解决事件',
        description='测试',
        severity=Incident.Severity.LOW,
        status=Incident.Status.RESOLVED,
        incident_time=incident_time,
        resolution='已修复',
        resolved_time=resolved_time,
    )
    data = IncidentSerializer(incident).data
    assert data['duration'] == 3.0


def test_serializers_incident_create_sets_reporter_from_request(
    db, monitoring_point_a, field_user
):
    serializer = IncidentCreateSerializer(
        data={
            'monitoring_point_id': monitoring_point_a.id,
            'title': '新异常事件',
            'description': '事件描述',
            'severity': 'HIGH',
            'incident_time': timezone.now().isoformat(),
        },
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    incident = serializer.save()
    assert incident.reporter == field_user
    assert incident.title == '新异常事件'
    assert incident.status == Incident.Status.OPEN


def test_serializers_incident_status_update_resolved_requires_resolution(open_incident, field_user, spec_section):
    section = spec_section('[SECTION-09]')
    assert '整改' in section or '解决' in section

    serializer = IncidentStatusUpdateSerializer(
        open_incident,
        data={'status': 'RESOLVED', 'resolution': '', 'comment': '处理中'},
        context={'request': make_request(field_user)},
        partial=True,
    )
    with pytest.raises(drf_serializers.ValidationError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert '解决状态必须填写处理方案' in str(exc_info.value)


def test_serializers_incident_status_update_creates_incident_update(open_incident, field_user):
    assert open_incident.updates.count() == 0

    serializer = IncidentStatusUpdateSerializer(
        open_incident,
        data={
            'status': 'IN_PROGRESS',
            'handler_id': field_user.id,
            'resolution': '',
            'comment': '开始处理',
        },
        context={'request': make_request(field_user)},
        partial=True,
    )
    assert serializer.is_valid(), serializer.errors
    incident = serializer.save()

    assert incident.status == 'IN_PROGRESS'
    assert incident.handler == field_user
    assert incident.updates.count() == 1

    update = incident.updates.first()
    assert update.old_status == 'OPEN'
    assert update.new_status == 'IN_PROGRESS'
    assert update.operator == field_user
    assert update.comment == '开始处理'


def test_serializers_incident_status_update_resolved_sets_resolved_time(open_incident, field_user):
    serializer = IncidentStatusUpdateSerializer(
        open_incident,
        data={
            'status': 'RESOLVED',
            'resolution': '已更换传感器',
            'comment': '处理完成',
        },
        context={'request': make_request(field_user)},
        partial=True,
    )
    assert serializer.is_valid(), serializer.errors
    incident = serializer.save()

    assert incident.status == 'RESOLVED'
    assert incident.resolved_time is not None
    assert incident.updates.count() == 1


def test_serializers_incident_status_update_no_change_no_update_record(open_incident, field_user):
    serializer = IncidentStatusUpdateSerializer(
        open_incident,
        data={
            'status': 'OPEN',
            'comment': '补充备注',
        },
        context={'request': make_request(field_user)},
        partial=True,
    )
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    assert open_incident.updates.count() == 0


# ──────────────────────────────────────────────
# HealthScoreConfigSerializer
# ──────────────────────────────────────────────

def test_serializers_health_score_config_serialize_contains_fields(db, spec_section):
    section = spec_section('[SECTION-07]')
    assert 'inspection_abnormal' in section
    assert '权重' in section

    config = HealthScoreConfig.objects.create(
        dimension_key='inspection_abnormal',
        weight=30.0,
        is_enabled=True,
        sort_order=1,
    )
    data = HealthScoreConfigSerializer(config).data
    assert data['dimension_key'] == 'inspection_abnormal'
    assert data['dimension_key_display'] == '采样异常数量'
    assert data['weight'] == 30.0
    assert data['is_enabled'] is True


# ──────────────────────────────────────────────
# HealthScoreInspectionItemSerializer
# ──────────────────────────────────────────────

def test_serializers_health_score_inspection_item_serialize_contains_fields(
    db, item_temperature, spec_section
):
    section = spec_section('[SECTION-07]')
    assert 'penalty_per_abnormal' in section

    si = HealthScoreInspectionItem.objects.create(
        inspection_item=item_temperature,
        penalty_per_abnormal=5.0,
        is_enabled=True,
    )
    data = HealthScoreInspectionItemSerializer(si).data
    assert data['inspection_item_id'] == item_temperature.id
    assert data['inspection_item_code'] == 'TEMP'
    assert data['inspection_item_name'] == '温度'
    assert data['penalty_per_abnormal'] == 5.0
    assert data['is_enabled'] is True


# ──────────────────────────────────────────────
# HealthScoreRiskThresholdSerializer
# ──────────────────────────────────────────────

def test_serializers_health_score_risk_threshold_serialize_contains_fields(db, spec_section):
    section = spec_section('[SECTION-10]')
    assert 'EXCELLENT' in section
    assert 'min_score' in section
    assert 'max_score' in section
    assert 'color' in section

    threshold = HealthScoreRiskThreshold.objects.create(
        risk_level='EXCELLENT',
        min_score=90.0,
        max_score=101.0,
        color='#00C853',
        description='状态优秀',
    )
    data = HealthScoreRiskThresholdSerializer(threshold).data
    assert data['risk_level'] == 'EXCELLENT'
    assert data['risk_level_display'] == '优秀'
    assert data['min_score'] == 90.0
    assert data['max_score'] == 101.0
    assert data['color'] == '#00C853'
    assert data['description'] == '状态优秀'


# ──────────────────────────────────────────────
# HealthScoreRecordSerializer / HealthScoreRecordListSerializer
# ──────────────────────────────────────────────

def test_serializers_health_score_record_serialize_contains_details(
    db, monitoring_point_a, spec_section
):
    section = spec_section('[SECTION-07]')
    assert '总分' in section
    assert '基础分' in section
    assert '扣分' in section
    assert '加分' in section

    record = HealthScoreRecord.objects.create(
        score_date=timezone.now().date(),
        monitoring_point=monitoring_point_a,
        total_score=85.0,
        base_score=100.0,
        deduction=15.0,
        addition=0.0,
        risk_level='GOOD',
        is_calculated=True,
        calculated_at=timezone.now(),
    )
    data = HealthScoreRecordSerializer(record).data
    assert data['monitoring_point_id'] == monitoring_point_a.id
    assert data['monitoring_point_code'] == 'MP-AIR-001'
    assert data['total_score'] == 85.0
    assert data['base_score'] == 100.0
    assert data['deduction'] == 15.0
    assert data['addition'] == 0.0
    assert data['risk_level'] == 'GOOD'
    assert data['risk_level_display'] == '良好'
    assert 'details' in data
    assert isinstance(data['details'], list)


def test_serializers_health_score_record_list_serialize_no_details(
    db, monitoring_point_a
):
    record = HealthScoreRecord.objects.create(
        score_date=timezone.now().date(),
        monitoring_point=monitoring_point_a,
        total_score=70.0,
        deduction=30.0,
        risk_level='NORMAL',
        is_calculated=True,
        calculated_at=timezone.now(),
    )
    data = HealthScoreRecordListSerializer(record).data
    assert data['monitoring_point_id'] == monitoring_point_a.id
    assert data['total_score'] == 70.0
    assert data['risk_level'] == 'NORMAL'
    assert data['risk_level_display'] == '一般'
    assert 'details' not in data


# ──────────────────────────────────────────────
# HealthScoreDetailSerializer
# ──────────────────────────────────────────────

def test_serializers_health_score_detail_serialize_contains_fields(
    db, monitoring_point_a, field_user, item_temperature, spec_section
):
    section = spec_section('[SECTION-09]')
    assert 'manual_adjust' in section
    assert 'score_type' in section
    assert 'source_type' in section

    score_record = HealthScoreRecord.objects.create(
        score_date=timezone.now().date(),
        monitoring_point=monitoring_point_a,
        total_score=90.0,
        is_calculated=True,
        calculated_at=timezone.now(),
    )
    detail = HealthScoreDetail.objects.create(
        score_record=score_record,
        score_type=HealthScoreDetail.ScoreType.DEDUCTION,
        source_type=HealthScoreDetail.SourceType.INSPECTION_ABNORMAL,
        score_value=-5.0,
        description='温度异常扣分',
        inspection_item=item_temperature,
        operator=field_user,
    )
    data = HealthScoreDetailSerializer(detail).data
    assert data['score_type'] == 'DEDUCTION'
    assert data['score_type_display'] == '扣分'
    assert data['source_type'] == 'inspection_abnormal'
    assert data['source_type_display'] == '采样异常'
    assert data['score_value'] == -5.0
    assert data['description'] == '温度异常扣分'
    assert data['inspection_item_code'] == 'TEMP'
    assert data['inspection_item_name'] == '温度'
    assert data['operator_name'] == '采集员张三'


# ──────────────────────────────────────────────
# HealthScoreManualAdjustSerializer
# ──────────────────────────────────────────────

def test_serializers_manual_adjust_valid_positive_score(spec_section):
    section = spec_section('[SECTION-09]')
    assert 'score_value' in section
    assert '正数加分' in section
    assert 'description' in section

    serializer = HealthScoreManualAdjustSerializer(data={
        'score_value': 5.0,
        'description': '整改完成加分',
    })
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data['score_value'] == 5.0
    assert serializer.validated_data['description'] == '整改完成加分'


def test_serializers_manual_adjust_valid_negative_score(spec_section):
    section = spec_section('[SECTION-09]')
    assert '负数扣分' in section

    serializer = HealthScoreManualAdjustSerializer(data={
        'score_value': -3.0,
        'description': '漏检扣分',
    })
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data['score_value'] == -3.0


def test_serializers_manual_adjust_missing_score_value_fails():
    serializer = HealthScoreManualAdjustSerializer(data={
        'description': '缺少分值',
    })
    assert not serializer.is_valid()
    assert 'score_value' in serializer.errors


def test_serializers_manual_adjust_missing_description_fails():
    serializer = HealthScoreManualAdjustSerializer(data={
        'score_value': 5.0,
    })
    assert not serializer.is_valid()
    assert 'description' in serializer.errors


def test_serializers_manual_adjust_description_max_length():
    long_desc = 'x' * 501
    serializer = HealthScoreManualAdjustSerializer(data={
        'score_value': 1.0,
        'description': long_desc,
    })
    assert not serializer.is_valid()
    assert 'description' in serializer.errors


def test_serializers_manual_adjust_description_at_max_length():
    desc = 'x' * 500
    serializer = HealthScoreManualAdjustSerializer(data={
        'score_value': 1.0,
        'description': desc,
    })
    assert serializer.is_valid(), serializer.errors


# ============================================================
# 高强度校验测试：InspectionRecordCreateSerializer
# 业务依据：[SECTION-04] 采样异常判定规则
# 数据：MP-AIR-001, TEMP(NUMERIC,18~30), STATUS(CHOICE,ONLINE/OFFLINE)
# ============================================================

def _build_record_payload(monitoring_point_a, item_values, remarks=None):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'inspection_time': timezone.now().isoformat(),
        'item_values': item_values,
    }
    if remarks is not None:
        payload['remarks'] = remarks
    return payload


def test_serializers_record_create_temp_missing_numeric_value_raises_readable_error(
    monitoring_point_a, field_user, item_temperature, spec_section
):
    section = spec_section('[SECTION-04]')
    assert '数值型指标' in section
    assert 'numeric_value低于min_value' in section or '高于max_value' in section

    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, [
            {'inspection_item_id': item_temperature.id},
        ]),
        context={'request': make_request(field_user)},
    )
    assert not serializer.is_valid()
    assert 'item_values' in serializer.errors
    errors = serializer.errors['item_values']
    assert isinstance(errors, list)
    first_item_errors = errors[0]
    all_error_text = str(first_item_errors)
    assert '温度' in all_error_text
    assert '数值' in all_error_text


def test_serializers_record_create_status_missing_text_value_raises_readable_error(
    monitoring_point_a, field_user, item_status, spec_section
):
    section = spec_section('[SECTION-04]')
    assert '非数值型指标' in section

    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, [
            {'inspection_item_id': item_status.id},
        ]),
        context={'request': make_request(field_user)},
    )
    assert not serializer.is_valid()
    assert 'item_values' in serializer.errors
    errors = serializer.errors['item_values']
    first_item_errors = errors[0]
    all_error_text = str(first_item_errors)
    assert '设备状态' in all_error_text
    assert '文本值' in all_error_text


def test_serializers_record_create_duplicate_item_ids_raises_readable_error(
    monitoring_point_a, field_user, item_temperature, spec_section
):
    section = spec_section('[SECTION-04]')
    assert '不能出现重复的inspection_item_id' in section

    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            {'inspection_item_id': item_temperature.id, 'numeric_value': 26.0},
        ]),
        context={'request': make_request(field_user)},
    )
    assert not serializer.is_valid()
    error_text = str(serializer.errors)
    assert '重复' in error_text


def test_serializers_record_create_empty_item_values_raises_readable_error(
    monitoring_point_a, field_user, spec_section
):
    section = spec_section('[SECTION-04]')
    assert 'item_values至少包含一个传感指标值' in section

    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, []),
        context={'request': make_request(field_user)},
    )
    assert not serializer.is_valid()
    error_text = str(serializer.errors)
    assert '至少' in error_text


def test_serializers_record_create_temp_17_9_marks_is_abnormal_true(
    monitoring_point_a, field_user, item_temperature, spec_section
):
    section = spec_section('[SECTION-04]')
    assert '低于min_value' in section

    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 17.9},
        ]),
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()
    val = record.item_values.get(inspection_item=item_temperature)
    assert val.numeric_value == 17.9
    assert val.is_abnormal is True


def test_serializers_record_create_temp_30_1_marks_is_abnormal_true(
    monitoring_point_a, field_user, item_temperature, spec_section
):
    section = spec_section('[SECTION-04]')
    assert '高于max_value' in section

    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 30.1},
        ]),
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()
    val = record.item_values.get(inspection_item=item_temperature)
    assert val.numeric_value == 30.1
    assert val.is_abnormal is True


def test_serializers_record_create_temp_18_boundary_is_not_abnormal(
    monitoring_point_a, field_user, item_temperature
):
    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 18.0},
        ]),
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()
    val = record.item_values.get(inspection_item=item_temperature)
    assert val.numeric_value == 18.0
    assert val.is_abnormal is False


def test_serializers_record_create_temp_30_boundary_is_not_abnormal(
    monitoring_point_a, field_user, item_temperature
):
    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 30.0},
        ]),
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()
    val = record.item_values.get(inspection_item=item_temperature)
    assert val.numeric_value == 30.0
    assert val.is_abnormal is False


def test_serializers_record_create_temp_25_normal_with_both_items_and_remarks(
    monitoring_point_a, field_user, item_temperature, item_status
):
    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(
            monitoring_point_a,
            [
                {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
                {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
            ],
            remarks='现场巡检一切正常',
        ),
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()

    assert record.remarks == '现场巡检一切正常'
    assert record.item_values.count() == 2

    temp_val = record.item_values.get(inspection_item=item_temperature)
    status_val = record.item_values.get(inspection_item=item_status)
    assert temp_val.numeric_value == 25.0
    assert temp_val.is_abnormal is False
    assert status_val.text_value == 'ONLINE'
    assert status_val.is_abnormal is False


def test_serializers_record_create_status_offline_not_auto_abnormal(
    monitoring_point_a, field_user, item_status, spec_section
):
    section = spec_section('[SECTION-04]')
    assert 'BOOLEAN' in section or 'CHOICE' in section
    assert 'is_abnormal默认为False' in section

    serializer = InspectionRecordCreateSerializer(
        data=_build_record_payload(monitoring_point_a, [
            {'inspection_item_id': item_status.id, 'text_value': 'OFFLINE'},
        ]),
        context={'request': make_request(field_user)},
    )
    assert serializer.is_valid(), serializer.errors
    record = serializer.save()
    val = record.item_values.get(inspection_item=item_status)
    assert val.text_value == 'OFFLINE'
    assert val.is_abnormal is False


# ============================================================
# 高强度验收测试：today_health_score 风险等级一致性
# 业务依据：[SECTION-10] 风险等级展示规则
# ============================================================

def test_serializers_today_health_score_matches_db_record(
    monitoring_point_a, health_score_risk_thresholds, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert 'today_health_score' in spec
    assert 'risk_level' in spec

    today = timezone.now().date()
    score_record = HealthScoreRecord.objects.create(
        score_date=today,
        monitoring_point=monitoring_point_a,
        total_score=92.5,
        base_score=100.0,
        deduction=7.5,
        addition=0.0,
        risk_level='EXCELLENT',
        is_calculated=True,
        calculated_at=timezone.now(),
    )

    data = MonitoringPointSerializer(monitoring_point_a).data
    score = data['today_health_score']
    assert score is not None
    assert score['total_score'] == 92.5
    assert score['risk_level'] == 'EXCELLENT'
    assert score['risk_level_display'] == '优秀'
    assert score['deduction'] == 7.5
    assert score['addition'] == 0.0


def test_serializers_today_health_score_risk_level_warning(
    monitoring_point_a, health_score_risk_thresholds
):
    today = timezone.now().date()
    HealthScoreRecord.objects.create(
        score_date=today,
        monitoring_point=monitoring_point_a,
        total_score=45.0,
        base_score=100.0,
        deduction=55.0,
        risk_level='WARNING',
        is_calculated=True,
        calculated_at=timezone.now(),
    )

    data = MonitoringPointSerializer(monitoring_point_a).data
    assert data['today_health_score']['risk_level'] == 'WARNING'
    assert data['today_health_score']['risk_level_display'] == '警告'


def test_serializers_today_health_score_danger_level(
    monitoring_point_a, health_score_risk_thresholds
):
    today = timezone.now().date()
    HealthScoreRecord.objects.create(
        score_date=today,
        monitoring_point=monitoring_point_a,
        total_score=20.0,
        base_score=100.0,
        deduction=80.0,
        risk_level='DANGER',
        is_calculated=True,
        calculated_at=timezone.now(),
    )

    data = MonitoringPointSerializer(monitoring_point_a).data
    assert data['today_health_score']['risk_level'] == 'DANGER'
    assert data['today_health_score']['risk_level_display'] == '危险'


def test_serializers_today_health_score_consistent_with_detail_serializer(
    monitoring_point_a, health_score_risk_thresholds
):
    today = timezone.now().date()
    record = HealthScoreRecord.objects.create(
        score_date=today,
        monitoring_point=monitoring_point_a,
        total_score=78.0,
        base_score=100.0,
        deduction=22.0,
        risk_level='GOOD',
        is_calculated=True,
        calculated_at=timezone.now(),
    )

    mp_data = MonitoringPointSerializer(monitoring_point_a).data
    record_data = HealthScoreRecordListSerializer(record).data

    assert mp_data['today_health_score']['total_score'] == record_data['total_score']
    assert mp_data['today_health_score']['risk_level'] == record_data['risk_level']
    assert mp_data['today_health_score']['deduction'] == record_data['deduction']
    assert mp_data['today_health_score']['addition'] == record_data['addition']
