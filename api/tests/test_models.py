import pytest
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from api.models import (
    User,
    MonitoringPoint,
    InspectionItem,
    InspectionRecord,
    InspectionItemValue,
    CalibrationRecord,
    MaintenanceRecord,
    Incident,
    IncidentUpdate,
    DailySnapshot,
    HealthScoreConfig,
    HealthScoreRiskThreshold,
    HealthScoreRecord,
    HealthScoreDetail,
)


# ---------------------------------------------------------------------------
# User
# ---------------------------------------------------------------------------

def test_models_user_three_roles_created(
    admin_user, field_user, observer_user, spec_section
):
    spec = spec_section('[SECTION-01]')
    assert 'ADMIN' in spec
    assert 'FIELD_WORKER' in spec
    assert 'OBSERVER' in spec

    assert admin_user.role == User.Role.ADMIN
    assert field_user.role == User.Role.FIELD_WORKER
    assert observer_user.role == User.Role.OBSERVER

    assert User.objects.filter(role=User.Role.ADMIN).count() == 1
    assert User.objects.filter(role=User.Role.FIELD_WORKER).count() == 1
    assert User.objects.filter(role=User.Role.OBSERVER).count() == 1


def test_models_user_role_display_returns_chinese(admin_user, field_user, observer_user):
    assert admin_user.get_role_display() == '平台配置员'
    assert field_user.get_role_display() == '数据采集员'
    assert observer_user.get_role_display() == '质量分析员'


def test_models_user_str_includes_real_name_and_role(admin_user):
    assert str(admin_user) == '平台管理员 (平台配置员)'


# ---------------------------------------------------------------------------
# MonitoringPoint
# ---------------------------------------------------------------------------

def test_models_monitoring_point_create_with_expected_fields(monitoring_point_a, spec_section):
    spec = spec_section('[SECTION-02]')
    assert '唯一' in spec

    assert monitoring_point_a.code == 'MP-AIR-001'
    assert monitoring_point_a.name == '气体站A区监测点'
    assert monitoring_point_a.data_domain == '气体站'
    assert monitoring_point_a.capacity == 10
    assert monitoring_point_a.current_count == 7
    assert monitoring_point_a.is_active is True
    assert monitoring_point_a.current_count <= monitoring_point_a.capacity


def test_models_monitoring_point_code_unique_enforced(monitoring_point_a):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            MonitoringPoint.objects.create(
                code='MP-AIR-001',
                name='重复编号监测点',
                data_domain='气体站',
                capacity=5,
                current_count=0,
            )


def test_models_monitoring_point_str_format(monitoring_point_a):
    assert str(monitoring_point_a) == 'MP-AIR-001 - 气体站A区监测点'


# ---------------------------------------------------------------------------
# InspectionItem
# ---------------------------------------------------------------------------

def test_models_inspection_item_numeric_config(item_temperature, spec_section):
    spec = spec_section('[SECTION-03]')
    for value_type in ('NUMERIC', 'BOOLEAN', 'TEXT', 'CHOICE'):
        assert value_type in spec

    assert item_temperature.code == 'TEMP'
    assert item_temperature.value_type == InspectionItem.ValueType.NUMERIC
    assert item_temperature.unit == InspectionItem.Unit.CELSIUS
    assert item_temperature.min_value == 18.0
    assert item_temperature.max_value == 30.0


def test_models_inspection_item_choice_config(item_status):
    assert item_status.code == 'STATUS'
    assert item_status.value_type == InspectionItem.ValueType.CHOICE
    assert item_status.choice_options == ['ONLINE', 'OFFLINE']


def test_models_is_value_normal_numeric_within_range_returns_true(item_temperature):
    assert item_temperature.is_value_normal(25.0) is True


def test_models_is_value_normal_numeric_out_of_range_returns_false(item_temperature):
    assert item_temperature.is_value_normal(35.0) is False
    assert item_temperature.is_value_normal(10.0) is False


def test_models_is_value_normal_none_returns_false(item_temperature):
    assert item_temperature.is_value_normal(None) is False


def test_models_is_value_normal_non_numeric_returns_true(item_status):
    assert item_status.value_type == InspectionItem.ValueType.CHOICE
    assert item_status.is_value_normal('ANY_VALUE') is True
    assert item_status.is_value_normal(None) is True


def test_models_inspection_item_str_uses_preset_unit(item_temperature):
    assert str(item_temperature) == 'TEMP - 温度 (摄氏度)'


def test_models_inspection_item_str_uses_custom_unit(db):
    custom_item = InspectionItem.objects.create(
        code='CUSTOM_ITEM',
        name='设备数量',
        value_type=InspectionItem.ValueType.NUMERIC,
        unit=InspectionItem.Unit.CUSTOM,
        custom_unit='台',
    )
    assert str(custom_item) == 'CUSTOM_ITEM - 设备数量 (台)'


# ---------------------------------------------------------------------------
# InspectionRecord
# ---------------------------------------------------------------------------

def test_models_inspection_record_create_and_relations(
    db, monitoring_point_a, field_user
):
    record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=timezone.now(),
        remarks='日常巡检',
    )
    assert record.pk is not None
    assert record.monitoring_point == monitoring_point_a
    assert record.inspector == field_user
    assert monitoring_point_a.inspection_records.count() == 1
    assert field_user.inspection_records.count() == 1


def test_models_inspection_record_str_format(db, monitoring_point_a, field_user):
    fixed_time = timezone.now().replace(microsecond=0)
    record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=fixed_time,
    )
    expected = f'MP-AIR-001 - {fixed_time.strftime("%Y-%m-%d %H:%M")}'
    assert str(record) == expected


# ---------------------------------------------------------------------------
# InspectionItemValue
# ---------------------------------------------------------------------------

def _create_value(db, record, item, **kwargs):
    return InspectionItemValue.objects.create(
        record=record, inspection_item=item, **kwargs
    )


def test_models_get_display_value_numeric(
    db, monitoring_point_a, field_user, item_temperature
):
    record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a, inspector=field_user
    )
    value = _create_value(db, record, item_temperature, numeric_value=25.0)
    assert value.get_display_value() == '25.0'


def test_models_get_display_value_boolean(
    db, monitoring_point_a, field_user
):
    record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a, inspector=field_user
    )
    bool_item = InspectionItem.objects.create(
        code='BOOL_ITEM',
        name='开关状态',
        value_type=InspectionItem.ValueType.BOOLEAN,
    )
    true_value = _create_value(
        db, record, bool_item, boolean_value=True
    )
    false_value = _create_value(
        db, record, bool_item, boolean_value=False
    )
    assert true_value.get_display_value() == '是'
    assert false_value.get_display_value() == '否'


def test_models_get_display_value_text(
    db, monitoring_point_a, field_user
):
    record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a, inspector=field_user
    )
    text_item = InspectionItem.objects.create(
        code='TEXT_ITEM',
        name='备注文本',
        value_type=InspectionItem.ValueType.TEXT,
    )
    value = _create_value(db, record, text_item, text_value='运行正常')
    assert value.get_display_value() == '运行正常'


def test_models_get_display_value_choice(
    db, monitoring_point_a, field_user, item_status
):
    record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a, inspector=field_user
    )
    value = _create_value(db, record, item_status, text_value='ONLINE')
    assert value.get_display_value() == 'ONLINE'


# ---------------------------------------------------------------------------
# CalibrationRecord
# ---------------------------------------------------------------------------

def test_models_calibration_record_create(
    db, monitoring_point_a, field_user
):
    calibration = CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准气体',
        calibration_amount=5.0,
        calibration_time=timezone.now(),
        remarks='例行校准',
    )
    assert calibration.pk is not None
    assert calibration.monitoring_point == monitoring_point_a
    assert calibration.calibrator == field_user
    assert calibration.calibration_medium == '标准气体'
    assert calibration.calibration_amount == 5.0
    assert monitoring_point_a.calibration_records.count() == 1


# ---------------------------------------------------------------------------
# MaintenanceRecord
# ---------------------------------------------------------------------------

def test_models_maintenance_record_create_and_type_choices(
    db, monitoring_point_a, field_user
):
    maintenance = MaintenanceRecord.objects.create(
        monitoring_point=monitoring_point_a,
        maintainer=field_user,
        maintenance_type=MaintenanceRecord.MaintenanceType.DEEP_CLEAN,
        duration_minutes=30,
        reagent_used='清洁剂A',
    )
    assert maintenance.pk is not None
    assert maintenance.maintenance_type == 'DEEP_CLEAN'
    assert maintenance.get_maintenance_type_display() == '深度维护'

    type_codes = {c[0] for c in MaintenanceRecord.MaintenanceType.choices}
    assert type_codes == {'DAILY', 'DISINFECTION', 'DEEP_CLEAN', 'WASTE_REMOVAL'}


# ---------------------------------------------------------------------------
# Incident
# ---------------------------------------------------------------------------

def test_models_incident_create_and_choices(db, monitoring_point_a, field_user):
    incident = Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=field_user,
        title='温度读数异常',
        description='温度持续超过上限',
        severity=Incident.Severity.HIGH,
        status=Incident.Status.OPEN,
    )
    assert incident.pk is not None
    assert incident.severity == 'HIGH'
    assert incident.get_severity_display() == '高'
    assert incident.status == 'OPEN'
    assert incident.get_status_display() == '待处理'

    severity_codes = {c[0] for c in Incident.Severity.choices}
    assert severity_codes == {'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'}

    status_codes = {c[0] for c in Incident.Status.choices}
    assert status_codes == {'OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'}


def test_models_incident_str_format(db, monitoring_point_a, field_user):
    incident = Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=field_user,
        title='温度读数异常',
        description='温度持续超过上限',
        severity=Incident.Severity.HIGH,
    )
    assert str(incident) == '[高] MP-AIR-001 - 温度读数异常'


# ---------------------------------------------------------------------------
# IncidentUpdate
# ---------------------------------------------------------------------------

def test_models_incident_update_records_status_change(db, monitoring_point_a, field_user, admin_user):
    incident = Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=field_user,
        title='传感器故障',
        description='设备离线',
        severity=Incident.Severity.MEDIUM,
        status=Incident.Status.OPEN,
    )
    update = IncidentUpdate.objects.create(
        incident=incident,
        operator=admin_user,
        old_status=Incident.Status.OPEN,
        new_status=Incident.Status.IN_PROGRESS,
        comment='开始处理',
    )
    assert update.pk is not None
    assert update.old_status == 'OPEN'
    assert update.new_status == 'IN_PROGRESS'
    assert incident.updates.count() == 1
    assert str(update) == '传感器故障 - OPEN -> IN_PROGRESS'


# ---------------------------------------------------------------------------
# DailySnapshot
# ---------------------------------------------------------------------------

def test_models_daily_snapshot_create(db):
    snapshot = DailySnapshot.objects.create(
        snapshot_date=date(2024, 1, 1),
        monitoring_point_filter_key='all',
        data={'total': 1, 'avg_score': 88.0},
    )
    assert snapshot.pk is not None
    assert snapshot.snapshot_date == date(2024, 1, 1)
    assert snapshot.monitoring_point_filter_key == 'all'
    assert snapshot.data['avg_score'] == 88.0
    assert str(snapshot) == '2024-01-01 - all'


def test_models_daily_snapshot_unique_constraint_enforced(db):
    DailySnapshot.objects.create(
        snapshot_date=date(2024, 1, 2),
        monitoring_point_filter_key='all',
        data={},
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            DailySnapshot.objects.create(
                snapshot_date=date(2024, 1, 2),
                monitoring_point_filter_key='all',
                data={},
            )


# ---------------------------------------------------------------------------
# HealthScoreConfig
# ---------------------------------------------------------------------------

def test_models_health_score_config_create(db):
    config = HealthScoreConfig.objects.create(
        dimension_key=HealthScoreConfig.DimensionKey.INSPECTION_ABNORMAL,
        weight=30.0,
        is_enabled=True,
        sort_order=1,
    )
    assert config.pk is not None
    assert config.dimension_key == 'inspection_abnormal'
    assert config.weight == 30.0
    assert (
        str(config) == '采样异常数量 (权重: 30.0%)'
    )

    dimension_keys = {c[0] for c in HealthScoreConfig.DimensionKey.choices}
    assert dimension_keys == {
        'inspection_abnormal',
        'open_incidents',
        'calibration_completion',
        'maintenance_completion',
        'capacity_ratio',
    }


# ---------------------------------------------------------------------------
# HealthScoreRiskThreshold
# ---------------------------------------------------------------------------

def test_models_health_score_risk_threshold_create(db, spec_section):
    spec = spec_section('[SECTION-10]')
    for level in ('EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER'):
        assert level in spec

    threshold = HealthScoreRiskThreshold.objects.create(
        risk_level=HealthScoreRiskThreshold.RiskLevel.EXCELLENT,
        min_score=90.0,
        max_score=101.0,
        color='#00C853',
        description='状态优秀',
    )
    assert threshold.pk is not None
    assert threshold.risk_level == 'EXCELLENT'
    assert threshold.min_score == 90.0
    assert threshold.max_score == 101.0
    assert str(threshold) == '优秀 (90.0-101.0)'

    risk_levels = {c[0] for c in HealthScoreRiskThreshold.RiskLevel.choices}
    assert risk_levels == {'EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER'}


# ---------------------------------------------------------------------------
# HealthScoreRecord
# ---------------------------------------------------------------------------

def test_models_health_score_record_create(db, monitoring_point_a):
    score_date = timezone.now().date() - timedelta(days=1)
    record = HealthScoreRecord.objects.create(
        score_date=score_date,
        monitoring_point=monitoring_point_a,
        total_score=82.5,
        base_score=100.0,
        deduction=17.5,
        risk_level=HealthScoreRecord.RiskLevel.GOOD,
        is_calculated=True,
    )
    assert record.pk is not None
    assert record.monitoring_point == monitoring_point_a
    assert record.total_score == 82.5
    assert record.risk_level == 'GOOD'
    assert (
        str(record) == f'MP-AIR-001 - {score_date} (82.5分)'
    )


def test_models_health_score_record_get_risk_level_display_cn(db, monitoring_point_a):
    record = HealthScoreRecord.objects.create(
        score_date=timezone.now().date(),
        monitoring_point=monitoring_point_a,
        total_score=95.0,
        risk_level=HealthScoreRecord.RiskLevel.EXCELLENT,
    )
    assert record.get_risk_level_display_cn() == '优秀'

    record.risk_level = HealthScoreRecord.RiskLevel.DANGER
    assert record.get_risk_level_display_cn() == '危险'


# ---------------------------------------------------------------------------
# HealthScoreDetail
# ---------------------------------------------------------------------------

def test_models_health_score_detail_create(
    db, monitoring_point_a, field_user, item_temperature
):
    score_record = HealthScoreRecord.objects.create(
        score_date=timezone.now().date(),
        monitoring_point=monitoring_point_a,
        total_score=90.0,
        risk_level=HealthScoreRecord.RiskLevel.GOOD,
    )
    detail = HealthScoreDetail.objects.create(
        score_record=score_record,
        score_type=HealthScoreDetail.ScoreType.DEDUCTION,
        source_type=HealthScoreDetail.SourceType.INSPECTION_ABNORMAL,
        score_value=-5.0,
        description='温度超出正常范围',
        inspection_item=item_temperature,
        operator=field_user,
    )
    assert detail.pk is not None
    assert detail.score_record == score_record
    assert detail.score_type == 'DEDUCTION'
    assert detail.source_type == 'inspection_abnormal'
    assert detail.score_value == -5.0
    assert score_record.details.count() == 1
    assert (
        str(detail) == '扣分 5.0分 - 温度超出正常范围'
    )


# ============================================================
# 高强度边界测试：InspectionItem.is_value_normal
# 业务依据：[SECTION-04] 采样异常判定规则
# TEMP: min_value=18, max_value=30, value_type=NUMERIC
# ============================================================

def test_models_is_value_normal_boundary_lower_inclusive_18_returns_true(item_temperature, spec_section):
    section = spec_section('[SECTION-04]')
    assert 'min_value' in section
    assert item_temperature.min_value == 18.0
    assert item_temperature.is_value_normal(18.0) is True


def test_models_is_value_normal_boundary_lower_just_below_17_9_returns_false(item_temperature, spec_section):
    section = spec_section('[SECTION-04]')
    assert '低于min_value' in section
    assert item_temperature.is_value_normal(17.9) is False


def test_models_is_value_normal_boundary_upper_inclusive_30_returns_true(item_temperature, spec_section):
    section = spec_section('[SECTION-04]')
    assert 'max_value' in section
    assert item_temperature.max_value == 30.0
    assert item_temperature.is_value_normal(30.0) is True


def test_models_is_value_normal_boundary_upper_just_above_30_1_returns_false(item_temperature, spec_section):
    section = spec_section('[SECTION-04]')
    assert '高于max_value' in section
    assert item_temperature.is_value_normal(30.1) is False


def test_models_is_value_normal_midpoint_25_returns_true(item_temperature):
    assert item_temperature.is_value_normal(25.0) is True


def test_models_is_value_normal_just_above_lower_18_1_returns_true(item_temperature):
    assert item_temperature.is_value_normal(18.1) is True


def test_models_is_value_normal_just_below_upper_29_9_returns_true(item_temperature):
    assert item_temperature.is_value_normal(29.9) is True


def test_models_is_value_normal_zero_returns_false(item_temperature):
    assert item_temperature.is_value_normal(0) is False


def test_models_is_value_normal_negative_returns_false(item_temperature):
    assert item_temperature.is_value_normal(-5.0) is False


def test_models_is_value_normal_far_above_returns_false(item_temperature):
    assert item_temperature.is_value_normal(100.0) is False


def test_models_is_value_normal_choice_type_always_true_regardless_of_value(item_status, spec_section):
    section = spec_section('[SECTION-04]')
    assert '非数值型指标' in section
    assert '不进行自动异常判定' in section
    assert item_status.is_value_normal('ONLINE') is True
    assert item_status.is_value_normal('OFFLINE') is True
    assert item_status.is_value_normal('INVALID_CHOICE') is True
    assert item_status.is_value_normal(None) is True


# ============================================================
# 高强度验收测试：HealthScoreRecord / HealthScoreDetail 五维扣分明细
# 业务依据：[SECTION-07] 质量评分计算规则、[SECTION-10] 风险等级展示规则
# ============================================================

def _make_score_record(monitoring_point_a, total_score=85.0, risk_level='GOOD', **kwargs):
    return HealthScoreRecord.objects.create(
        score_date=timezone.now().date(),
        monitoring_point=monitoring_point_a,
        total_score=total_score,
        base_score=kwargs.get('base_score', 100.0),
        deduction=kwargs.get('deduction', 15.0),
        addition=kwargs.get('addition', 0.0),
        risk_level=risk_level,
        inspection_abnormal_score=kwargs.get('inspection_abnormal_score', 25.0),
        open_incidents_score=kwargs.get('open_incidents_score', 20.0),
        calibration_completion_score=kwargs.get('calibration_completion_score', 15.0),
        maintenance_completion_score=kwargs.get('maintenance_completion_score', 15.0),
        capacity_ratio_score=kwargs.get('capacity_ratio_score', 10.0),
        inspection_abnormal_count=kwargs.get('inspection_abnormal_count', 1),
        open_incidents_count=kwargs.get('open_incidents_count', 1),
        is_calculated=True,
        calculated_at=timezone.now(),
    )


def test_models_health_score_record_five_dimension_scores_persisted(
    db, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '采样异常数量' in spec
    assert '未处理质量异常' in spec
    assert '校准完成情况' in spec
    assert '维护完成情况' in spec
    assert '负载容量占比' in spec

    record = _make_score_record(monitoring_point_a)
    record.refresh_from_db()

    assert record.inspection_abnormal_score == 25.0
    assert record.open_incidents_score == 20.0
    assert record.calibration_completion_score == 15.0
    assert record.maintenance_completion_score == 15.0
    assert record.capacity_ratio_score == 10.0
    assert record.is_calculated is True


def test_models_health_score_record_risk_level_choices_five_levels(
    db, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert 'EXCELLENT' in spec
    assert 'GOOD' in spec
    assert 'NORMAL' in spec
    assert 'WARNING' in spec
    assert 'DANGER' in spec

    for level, _ in HealthScoreRecord.RiskLevel.choices:
        assert level in ('EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER')


def test_models_health_score_record_risk_level_display_cn_all_levels(
    db, monitoring_point_a
):
    mapping = {
        'EXCELLENT': '优秀',
        'GOOD': '良好',
        'NORMAL': '一般',
        'WARNING': '警告',
        'DANGER': '危险',
    }
    for level, expected_cn in mapping.items():
        record = _make_score_record(
            monitoring_point_a, total_score=50.0, risk_level=level
        )
        assert record.get_risk_level_display_cn() == expected_cn
        record.delete()


def test_models_health_score_detail_inspection_abnormal_deduction(
    db, monitoring_point_a, field_user, item_temperature, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert 'penalty_per_abnormal' in spec

    record = _make_score_record(monitoring_point_a, total_score=95.0, deduction=5.0)
    detail = HealthScoreDetail.objects.create(
        score_record=record,
        score_type=HealthScoreDetail.ScoreType.DEDUCTION,
        source_type=HealthScoreDetail.SourceType.INSPECTION_ABNORMAL,
        score_value=5.0,
        description='采样异常: 温度 = 35.0',
        source_id=1,
        inspection_item=item_temperature,
        rectification_status='pending',
    )

    assert detail.score_type == 'DEDUCTION'
    assert detail.source_type == 'inspection_abnormal'
    assert detail.score_value == 5.0
    assert '温度' in detail.description
    assert detail.inspection_item == item_temperature
    assert detail.rectification_status == 'pending'
    assert record.details.count() == 1


def test_models_health_score_detail_open_incident_deduction(
    db, monitoring_point_a, field_user, open_incident, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '严重程度乘以系数' in spec

    record = _make_score_record(monitoring_point_a, total_score=80.0, deduction=20.0)
    detail = HealthScoreDetail.objects.create(
        score_record=record,
        score_type=HealthScoreDetail.ScoreType.DEDUCTION,
        source_type=HealthScoreDetail.SourceType.OPEN_INCIDENT,
        score_value=10.0,
        description='未处理事件[中]: 温度传感器读数异常',
        source_id=open_incident.id,
        incident=open_incident,
        rectification_status='pending',
    )

    assert detail.source_type == 'open_incident'
    assert detail.incident == open_incident
    assert '未处理事件' in detail.description


def test_models_health_score_detail_calibration_incomplete_deduction(
    db, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '每日期望校准2次' in spec

    record = _make_score_record(monitoring_point_a, total_score=92.5)
    detail = HealthScoreDetail.objects.create(
        score_record=record,
        score_type=HealthScoreDetail.ScoreType.DEDUCTION,
        source_type=HealthScoreDetail.SourceType.FEEDING_INCOMPLETE,
        score_value=7.5,
        description='校准未完成: 1/2 次',
        rectification_status='pending',
    )
    assert detail.source_type == 'calibration_incomplete'
    assert '校准未完成' in detail.description


def test_models_health_score_detail_maintenance_incomplete_deduction(
    db, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '每日期望维护1次' in spec

    record = _make_score_record(monitoring_point_a)
    detail = HealthScoreDetail.objects.create(
        score_record=record,
        score_type=HealthScoreDetail.ScoreType.DEDUCTION,
        source_type=HealthScoreDetail.SourceType.CLEANING_INCOMPLETE,
        score_value=15.0,
        description='维护未完成: 0/1 次',
        rectification_status='pending',
    )
    assert detail.source_type == 'maintenance_incomplete'
    assert '维护未完成' in detail.description


def test_models_health_score_detail_capacity_abnormal_deduction(
    db, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '60%-90%为最优区间' in spec

    record = _make_score_record(monitoring_point_a, total_score=88.0)
    detail = HealthScoreDetail.objects.create(
        score_record=record,
        score_type=HealthScoreDetail.ScoreType.DEDUCTION,
        source_type=HealthScoreDetail.SourceType.CAPACITY_ABNORMAL,
        score_value=3.75,
        description='负载不足: 当前0/通道容量10 (0.0%)',
        rectification_status='pending',
    )
    assert detail.source_type == 'capacity_abnormal'
    assert '负载' in detail.description


def test_models_health_score_detail_manual_adjust_addition(
    db, monitoring_point_a, admin_user, spec_section
):
    spec = spec_section('[SECTION-09]')
    assert "source_type为'manual_adjust'" in spec
    assert 'ADDITION' in spec

    record = _make_score_record(monitoring_point_a, total_score=90.0, addition=5.0)
    detail = HealthScoreDetail.objects.create(
        score_record=record,
        score_type=HealthScoreDetail.ScoreType.ADDITION,
        source_type=HealthScoreDetail.SourceType.MANUAL_ADJUST,
        score_value=5.0,
        description='人工调整: 现场复核无误加分',
        rectification_status='rectified',
        rectified_at=timezone.now(),
        operator=admin_user,
    )
    assert detail.score_type == 'ADDITION'
    assert detail.source_type == 'manual_adjust'
    assert detail.operator == admin_user
    assert detail.rectification_status == 'rectified'
    assert detail.rectified_at is not None


def test_models_health_score_detail_recovery_addition(
    db, monitoring_point_a, open_incident, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '恢复加分' in spec
    assert '3分' in spec

    record = _make_score_record(monitoring_point_a, total_score=93.0, addition=3.0)
    detail = HealthScoreDetail.objects.create(
        score_record=record,
        score_type=HealthScoreDetail.ScoreType.RECOVERY,
        source_type=HealthScoreDetail.SourceType.INCIDENT_RESOLVED,
        score_value=3.0,
        description='质量异常已解决: 温度传感器读数异常',
        source_id=open_incident.id,
        incident=open_incident,
        rectification_status='rectified',
        rectified_at=timezone.now(),
    )
    assert detail.score_type == 'RECOVERY'
    assert detail.source_type == 'incident_resolved'
    assert detail.score_value == 3.0


def test_models_health_score_record_unique_per_date_and_point(
    db, monitoring_point_a
):
    from django.db import IntegrityError
    today = timezone.now().date()
    _make_score_record(monitoring_point_a, total_score=80.0)
    with pytest.raises(IntegrityError):
        HealthScoreRecord.objects.create(
            score_date=today,
            monitoring_point=monitoring_point_a,
            total_score=70.0,
            risk_level='WARNING',
        )
