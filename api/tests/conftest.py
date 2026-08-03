import pytest
from django.utils import timezone
from datetime import datetime, timedelta
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from api.models import (
    User, MonitoringPoint, InspectionItem, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident, IncidentUpdate,
    HealthScoreConfig, HealthScoreInspectionItem, HealthScoreRiskThreshold,
    HealthScoreRecord, HealthScoreDetail, DailySnapshot
)
from api.tests.business_spec import BUSINESS_SPEC, get_section, get_spec_text


@pytest.fixture
def business_spec():
    return BUSINESS_SPEC


@pytest.fixture
def spec_section():
    def _get(marker):
        return get_section(marker)
    return _get


@pytest.fixture
def admin_user(db):
    return User.objects.create_user(
        username='admin_user',
        password='admin123456',
        real_name='平台管理员',
        role=User.Role.ADMIN,
        phone='13800000001',
        is_staff=True
    )


@pytest.fixture
def field_user(db):
    return User.objects.create_user(
        username='field_user',
        password='field123456',
        real_name='采集员张三',
        role=User.Role.FIELD_WORKER,
        phone='13800000002'
    )


@pytest.fixture
def observer_user(db):
    return User.objects.create_user(
        username='observer_user',
        password='observer123456',
        real_name='分析员李四',
        role=User.Role.OBSERVER,
        phone='13800000003'
    )


@pytest.fixture
def monitoring_point_a(db):
    return MonitoringPoint.objects.create(
        code='MP-AIR-001',
        name='气体站A区监测点',
        location='A区1号楼',
        data_domain='气体站',
        capacity=10,
        current_count=7,
        description='气体站核心监测点',
        is_active=True
    )


@pytest.fixture
def item_temperature(db):
    return InspectionItem.objects.create(
        code='TEMP',
        name='温度',
        value_type=InspectionItem.ValueType.NUMERIC,
        unit=InspectionItem.Unit.CELSIUS,
        min_value=18.0,
        max_value=30.0,
        sort_order=1,
        is_active=True,
        description='环境温度采样'
    )


@pytest.fixture
def item_status(db):
    return InspectionItem.objects.create(
        code='STATUS',
        name='设备状态',
        value_type=InspectionItem.ValueType.CHOICE,
        unit=InspectionItem.Unit.NONE,
        choice_options=["ONLINE", "OFFLINE"],
        sort_order=2,
        is_active=True,
        description='设备运行状态'
    )


@pytest.fixture
def all_inspection_items(item_temperature, item_status):
    return [item_temperature, item_status]


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def admin_client(api_client, admin_user):
    refresh = RefreshToken.for_user(admin_user)
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
    return api_client


@pytest.fixture
def field_client(api_client, field_user):
    refresh = RefreshToken.for_user(field_user)
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
    return api_client


@pytest.fixture
def observer_client(api_client, observer_user):
    refresh = RefreshToken.for_user(observer_user)
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
    return api_client


@pytest.fixture
def health_score_configs(db):
    configs = []
    defaults = [
        ('inspection_abnormal', 30, 1),
        ('open_incidents', 25, 2),
        ('calibration_completion', 15, 3),
        ('maintenance_completion', 15, 4),
        ('capacity_ratio', 15, 5),
    ]
    for key, weight, order in defaults:
        config = HealthScoreConfig.objects.create(
            dimension_key=key,
            weight=weight,
            is_enabled=True,
            sort_order=order
        )
        configs.append(config)
    return configs


@pytest.fixture
def health_score_risk_thresholds(db):
    thresholds = []
    defaults = [
        ('EXCELLENT', 90, 101, '#00C853', '状态优秀，一切正常'),
        ('GOOD', 75, 90, '#64DD17', '状态良好，需保持'),
        ('NORMAL', 60, 75, '#FFD600', '状态一般，需关注'),
        ('WARNING', 40, 60, '#FF9100', '存在风险，需整改'),
        ('DANGER', 0, 40, '#FF1744', '严重风险，需立即处理'),
    ]
    for level, min_s, max_s, color, desc in defaults:
        t = HealthScoreRiskThreshold.objects.create(
            risk_level=level,
            min_score=min_s,
            max_score=max_s,
            color=color,
            description=desc
        )
        thresholds.append(t)
    return thresholds


@pytest.fixture
def score_inspection_items(db, item_temperature, item_status):
    items = []
    for item in [item_temperature, item_status]:
        si = HealthScoreInspectionItem.objects.create(
            inspection_item=item,
            penalty_per_abnormal=5.0,
            is_enabled=True
        )
        items.append(si)
    return items


@pytest.fixture
def normal_inspection_record(db, monitoring_point_a, field_user, item_temperature, item_status):
    record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=timezone.now(),
        remarks='日常巡检'
    )
    InspectionItemValue.objects.create(
        record=record,
        inspection_item=item_temperature,
        numeric_value=25.0,
        is_abnormal=False
    )
    InspectionItemValue.objects.create(
        record=record,
        inspection_item=item_status,
        text_value='ONLINE',
        is_abnormal=False
    )
    return record


@pytest.fixture
def abnormal_inspection_record(db, monitoring_point_a, field_user, item_temperature, item_status):
    record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=timezone.now(),
        remarks='发现温度异常'
    )
    InspectionItemValue.objects.create(
        record=record,
        inspection_item=item_temperature,
        numeric_value=35.0,
        is_abnormal=True
    )
    InspectionItemValue.objects.create(
        record=record,
        inspection_item=item_status,
        text_value='ONLINE',
        is_abnormal=False
    )
    return record


@pytest.fixture
def open_incident(db, monitoring_point_a, field_user):
    return Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=field_user,
        title='温度传感器读数异常',
        description='温度持续超过30度',
        severity=Incident.Severity.MEDIUM,
        status=Incident.Status.OPEN,
        incident_time=timezone.now()
    )


@pytest.fixture
def cross_date_scenario(
    db, monitoring_point_a, item_temperature, item_status, field_user, admin_user
):
    """
    跨日期场景：MP-AIR-001 在三天内的状态演变
      D-2: 正常采样（TEMP=25, STATUS=ONLINE），无异常
      D-1: 异常采样（TEMP=35 超限），并上报 Incident（OPEN）
      D  : 正常采样（TEMP=25），Incident 被处理为 RESOLVED
    返回字典包含各日期对象和记录，便于测试断言。
    """
    from datetime import time, datetime, date, timedelta

    today = timezone.now().date()
    d_minus_1 = today - timedelta(days=1)
    d_minus_2 = today - timedelta(days=2)

    def _dt(d, hour=10, minute=0):
        return timezone.make_aware(datetime.combine(d, time(hour, minute)))

    # ── D-2: 正常 ──
    rec_d2 = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=_dt(d_minus_2),
        remarks='D-2 日常巡检正常',
    )
    InspectionItemValue.objects.create(
        record=rec_d2, inspection_item=item_temperature,
        numeric_value=25.0, is_abnormal=False,
    )
    InspectionItemValue.objects.create(
        record=rec_d2, inspection_item=item_status,
        text_value='ONLINE', is_abnormal=False,
    )

    # ── D-1: 异常 + 事件 ──
    rec_d1 = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=_dt(d_minus_1),
        remarks='D-1 发现温度异常',
    )
    InspectionItemValue.objects.create(
        record=rec_d1, inspection_item=item_temperature,
        numeric_value=35.0, is_abnormal=True,
    )
    InspectionItemValue.objects.create(
        record=rec_d1, inspection_item=item_status,
        text_value='ONLINE', is_abnormal=False,
    )

    incident = Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=field_user,
        title='D-1 温度超限异常',
        description='温度达到35度，超过上限30度',
        severity=Incident.Severity.HIGH,
        status=Incident.Status.OPEN,
        incident_time=_dt(d_minus_1, 10, 30),
        inspection_record=rec_d1,
    )

    # ── D: 正常 + 事件解决 ──
    rec_d0 = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=_dt(today),
        remarks='D 日复查正常',
    )
    InspectionItemValue.objects.create(
        record=rec_d0, inspection_item=item_temperature,
        numeric_value=25.0, is_abnormal=False,
    )
    InspectionItemValue.objects.create(
        record=rec_d0, inspection_item=item_status,
        text_value='ONLINE', is_abnormal=False,
    )

    resolved_time = _dt(today, 14, 0)
    incident.status = Incident.Status.RESOLVED
    incident.handler = admin_user
    incident.resolution = '已校准传感器，温度恢复正常'
    incident.resolved_time = resolved_time
    incident.save()

    IncidentUpdate.objects.create(
        incident=incident,
        operator=admin_user,
        old_status=Incident.Status.OPEN,
        new_status=Incident.Status.RESOLVED,
        comment='现场校准后恢复正常',
        created_at=resolved_time,
    )

    return {
        'today': today,
        'd_minus_1': d_minus_1,
        'd_minus_2': d_minus_2,
        'record_d2': rec_d2,
        'record_d1': rec_d1,
        'record_d0': rec_d0,
        'incident': incident,
        'monitoring_point': monitoring_point_a,
        'item_temperature': item_temperature,
        'item_status': item_status,
    }
