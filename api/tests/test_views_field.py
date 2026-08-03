"""
数据采集员接口测试
测试 api/views_field.py 中的所有 ViewSet
业务依据来源于 api/tests/business_spec.py（重点 [SECTION-04]）
"""
from datetime import datetime, time, timedelta

from django.utils import timezone

from api.models import (
    InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord,
    Incident, HealthScoreRecord,
)


# ============================================================
# [SECTION-04] 采样异常判定规则 - 业务规格断言
# ============================================================

def test_views_field_section04_numeric_abnormal_when_out_of_range(spec_section):
    section = spec_section('[SECTION-04]')
    assert 'is_abnormal' in section
    assert 'min_value' in section
    assert 'max_value' in section
    assert '高于max_value' in section


def test_views_field_section04_non_numeric_not_auto_judged(spec_section):
    section = spec_section('[SECTION-04]')
    assert '非数值型指标' in section
    assert 'is_abnormal默认为False' in section


def test_views_field_section04_item_values_constraints(spec_section):
    section = spec_section('[SECTION-04]')
    assert 'item_values至少包含一个传感指标值' in section
    assert '不能出现重复的inspection_item_id' in section


def test_views_field_section04_submit_triggers_recalc(spec_section):
    section = spec_section('[SECTION-04]')
    assert 'recalculate_on_data_change' in section
    assert '自动触发' in section


def test_views_field_section04_filters_and_actions(spec_section):
    section = spec_section('[SECTION-04]')
    assert 'has_abnormal' in section
    assert 'date_from/date_to' in section
    assert 'my_records' in section
    assert 'today' in section


# ============================================================
# InspectionRecordViewSet (/api/inspection-records/)
# ============================================================

def test_views_field_inspection_record_create_normal_temp_is_not_abnormal(
    field_client, field_user, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'item_values': [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
        ],
        'remarks': '日常巡检',
    }
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201
    assert response.data['monitoring_point_id'] == monitoring_point_a.id

    record = InspectionRecord.objects.latest('id')
    assert record.inspector_id == field_user.id
    assert record.monitoring_point_id == monitoring_point_a.id

    temp_value = record.item_values.get(inspection_item=item_temperature)
    status_value = record.item_values.get(inspection_item=item_status)
    assert temp_value.numeric_value == 25.0
    assert temp_value.is_abnormal is False
    assert status_value.text_value == 'ONLINE'
    assert status_value.is_abnormal is False


def test_views_field_inspection_record_create_abnormal_temp_is_abnormal(
    field_client, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'item_values': [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 35.0},
            {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
        ],
    }
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    record = InspectionRecord.objects.latest('id')
    temp_value = record.item_values.get(inspection_item=item_temperature)
    assert temp_value.numeric_value == 35.0
    assert temp_value.is_abnormal is True

    status_value = record.item_values.get(inspection_item=item_status)
    assert status_value.is_abnormal is False


def test_views_field_inspection_record_create_empty_item_values_returns_400(
    field_client, monitoring_point_a,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'item_values': [],
    }
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 400


def test_views_field_inspection_record_create_duplicate_item_ids_returns_400(
    field_client, monitoring_point_a, item_temperature,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'item_values': [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            {'inspection_item_id': item_temperature.id, 'numeric_value': 26.0},
        ],
    }
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 400


def test_views_field_inspection_record_create_as_observer_returns_403(
    observer_client, monitoring_point_a, item_temperature,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'item_values': [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
        ],
    }
    response = observer_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 403


def test_views_field_inspection_record_list_as_observer_returns_200(
    observer_client, normal_inspection_record,
):
    response = observer_client.get('/api/inspection-records/')
    assert response.status_code == 200


def test_views_field_inspection_record_today_returns_todays_records(
    field_client, normal_inspection_record, abnormal_inspection_record,
):
    response = field_client.get('/api/inspection-records/today/')
    assert response.status_code == 200
    ids = [record['id'] for record in response.data['results']]
    assert normal_inspection_record.id in ids
    assert abnormal_inspection_record.id in ids


def test_views_field_inspection_record_my_records_returns_only_current_user(
    field_client, field_user, admin_user, monitoring_point_a,
    item_temperature, item_status, normal_inspection_record,
):
    other_record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=admin_user,
        inspection_time=timezone.now(),
        remarks='其他用户提交',
    )

    response = field_client.get('/api/inspection-records/my_records/')
    assert response.status_code == 200
    ids = [record['id'] for record in response.data['results']]
    assert normal_inspection_record.id in ids
    assert other_record.id not in ids
    for record in response.data['results']:
        assert record['inspector_id'] == field_user.id


def test_views_field_inspection_record_filter_has_abnormal_true(
    field_client, normal_inspection_record, abnormal_inspection_record,
):
    response = field_client.get('/api/inspection-records/?has_abnormal=true')
    assert response.status_code == 200
    ids = [record['id'] for record in response.data['results']]
    assert abnormal_inspection_record.id in ids
    assert normal_inspection_record.id not in ids


def test_views_field_inspection_record_filter_has_abnormal_false(
    field_client, normal_inspection_record, abnormal_inspection_record,
):
    response = field_client.get('/api/inspection-records/?has_abnormal=false')
    assert response.status_code == 200
    ids = [record['id'] for record in response.data['results']]
    assert normal_inspection_record.id in ids
    assert abnormal_inspection_record.id not in ids


def test_views_field_inspection_record_filter_date_from_date_to(
    db, field_client, monitoring_point_a, field_user,
    item_temperature, item_status,
):
    today = timezone.now().date()
    old_date = today - timedelta(days=10)
    new_date = today - timedelta(days=2)

    old_record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=timezone.make_aware(datetime.combine(old_date, time.min)),
        remarks='10天前',
    )
    InspectionItemValue.objects.create(
        record=old_record, inspection_item=item_temperature,
        numeric_value=25.0, is_abnormal=False,
    )
    new_record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=timezone.make_aware(datetime.combine(new_date, time.min)),
        remarks='2天前',
    )
    InspectionItemValue.objects.create(
        record=new_record, inspection_item=item_temperature,
        numeric_value=25.0, is_abnormal=False,
    )

    response = field_client.get(
        f'/api/inspection-records/?date_from={old_date.isoformat()}&date_to={new_date.isoformat()}'
    )
    assert response.status_code == 200
    ids = [record['id'] for record in response.data['results']]
    assert old_record.id in ids
    assert new_record.id in ids


def test_views_field_inspection_record_create_triggers_health_score_recalculation(
    field_client, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    today = timezone.now().date()
    assert not HealthScoreRecord.objects.filter(
        monitoring_point=monitoring_point_a, score_date=today
    ).exists()

    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'item_values': [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
        ],
    }
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    score_record = HealthScoreRecord.objects.filter(
        monitoring_point=monitoring_point_a, score_date=today
    ).first()
    assert score_record is not None
    assert score_record.is_calculated is True


def test_views_field_inspection_record_put_delete_not_allowed(
    field_client, normal_inspection_record,
):
    put_response = field_client.put(
        f'/api/inspection-records/{normal_inspection_record.id}/', {}, format='json'
    )
    assert put_response.status_code == 405

    delete_response = field_client.delete(
        f'/api/inspection-records/{normal_inspection_record.id}/'
    )
    assert delete_response.status_code == 405


# ============================================================
# CalibrationRecordViewSet (/api/calibration-records/)
# ============================================================

def test_views_field_calibration_record_create_as_field_worker_returns_201(
    field_client, monitoring_point_a, field_user,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'calibration_medium': '标准气体',
        'calibration_amount': 5.0,
        'remarks': '日常校准',
    }
    response = field_client.post('/api/calibration-records/', payload, format='json')
    assert response.status_code == 201
    assert response.data['monitoring_point_id'] == monitoring_point_a.id
    assert response.data['calibration_medium'] == '标准气体'
    assert response.data['calibration_amount'] == 5.0

    record = CalibrationRecord.objects.latest('id')
    assert record.calibrator_id == field_user.id
    assert record.monitoring_point_id == monitoring_point_a.id
    assert record.calibration_amount == 5.0


def test_views_field_calibration_record_create_as_observer_returns_403(
    observer_client, monitoring_point_a,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'calibration_medium': '标准气体',
        'calibration_amount': 5.0,
    }
    response = observer_client.post('/api/calibration-records/', payload, format='json')
    assert response.status_code == 403


def test_views_field_calibration_record_today_returns_todays_records(
    field_client, monitoring_point_a, field_user,
):
    record = CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准气体',
        calibration_amount=3.0,
        calibration_time=timezone.now(),
    )
    response = field_client.get('/api/calibration-records/today/')
    assert response.status_code == 200
    ids = [item['id'] for item in response.data]
    assert record.id in ids


def test_views_field_calibration_record_summary_returns_aggregated_data(
    field_client, monitoring_point_a, field_user,
):
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准气体',
        calibration_amount=3.0,
        calibration_time=timezone.now(),
    )
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准液体',
        calibration_amount=7.0,
        calibration_time=timezone.now(),
    )

    response = field_client.get('/api/calibration-records/summary/')
    assert response.status_code == 200
    assert len(response.data) >= 1

    summary = next(
        item for item in response.data
        if item['monitoring_point_id'] == monitoring_point_a.id
    )
    assert summary['record_count'] == 2
    assert summary['total_amount'] == 10.0
    assert summary['calibration_mediums'] == 2


# ============================================================
# MaintenanceRecordViewSet (/api/maintenance-records/)
# ============================================================

def test_views_field_maintenance_record_create_as_field_worker_returns_201(
    field_client, monitoring_point_a, field_user,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'maintenance_type': 'DAILY',
        'duration_minutes': 30,
        'reagent_used': '清洗剂A',
        'remarks': '日常维护',
    }
    response = field_client.post('/api/maintenance-records/', payload, format='json')
    assert response.status_code == 201
    assert response.data['monitoring_point_id'] == monitoring_point_a.id
    assert response.data['maintenance_type'] == 'DAILY'
    assert response.data['duration_minutes'] == 30

    record = MaintenanceRecord.objects.latest('id')
    assert record.maintainer_id == field_user.id
    assert record.monitoring_point_id == monitoring_point_a.id
    assert record.duration_minutes == 30
    assert record.reagent_used == '清洗剂A'


def test_views_field_maintenance_record_create_as_observer_returns_403(
    observer_client, monitoring_point_a,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'maintenance_type': 'DAILY',
        'duration_minutes': 20,
    }
    response = observer_client.post('/api/maintenance-records/', payload, format='json')
    assert response.status_code == 403


def test_views_field_maintenance_record_today_returns_todays_records(
    field_client, monitoring_point_a, field_user,
):
    record = MaintenanceRecord.objects.create(
        monitoring_point=monitoring_point_a,
        maintainer=field_user,
        maintenance_type='DAILY',
        maintenance_time=timezone.now(),
        duration_minutes=25,
    )
    response = field_client.get('/api/maintenance-records/today/')
    assert response.status_code == 200
    ids = [item['id'] for item in response.data]
    assert record.id in ids


# ============================================================
# IncidentViewSet (/api/incidents/)
# ============================================================

def test_views_field_incident_create_as_field_worker_returns_201(
    field_client, monitoring_point_a, field_user,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'title': '温度传感器读数异常',
        'description': '温度持续超过30度',
        'severity': 'MEDIUM',
    }
    response = field_client.post('/api/incidents/', payload, format='json')
    assert response.status_code == 201
    assert response.data['monitoring_point_id'] == monitoring_point_a.id
    assert response.data['title'] == '温度传感器读数异常'
    assert response.data['severity'] == 'MEDIUM'

    record = Incident.objects.latest('id')
    assert record.reporter_id == field_user.id
    assert record.monitoring_point_id == monitoring_point_a.id
    assert record.status == Incident.Status.OPEN
    assert record.severity == Incident.Severity.MEDIUM


def test_views_field_incident_create_as_observer_returns_403(
    observer_client, monitoring_point_a,
):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'title': '非法上报',
        'description': '观察者不能上报',
        'severity': 'LOW',
    }
    response = observer_client.post('/api/incidents/', payload, format='json')
    assert response.status_code == 403


def test_views_field_incident_list_as_observer_returns_200(
    observer_client, open_incident,
):
    response = observer_client.get('/api/incidents/')
    assert response.status_code == 200


def test_views_field_incident_open_returns_open_and_in_progress(
    field_client, monitoring_point_a, field_user, open_incident,
):
    in_progress = Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=field_user,
        title='处理中事件',
        description='正在处理',
        severity=Incident.Severity.LOW,
        status=Incident.Status.IN_PROGRESS,
        incident_time=timezone.now(),
    )
    resolved = Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=field_user,
        title='已解决事件',
        description='已解决',
        severity=Incident.Severity.LOW,
        status=Incident.Status.RESOLVED,
        incident_time=timezone.now(),
    )

    response = field_client.get('/api/incidents/open/')
    assert response.status_code == 200
    ids = [item['id'] for item in response.data['results']]
    assert open_incident.id in ids
    assert in_progress.id in ids
    assert resolved.id not in ids
    for item in response.data['results']:
        assert item['status'] in ['OPEN', 'IN_PROGRESS']


def test_views_field_incident_my_reported_returns_only_reporter(
    field_client, field_user, admin_user, monitoring_point_a, open_incident,
):
    other_incident = Incident.objects.create(
        monitoring_point=monitoring_point_a,
        reporter=admin_user,
        title='其他用户上报',
        description='不属于当前用户',
        severity=Incident.Severity.LOW,
        status=Incident.Status.OPEN,
        incident_time=timezone.now(),
    )

    response = field_client.get('/api/incidents/my_reported/')
    assert response.status_code == 200
    ids = [item['id'] for item in response.data]
    assert open_incident.id in ids
    assert other_incident.id not in ids
    for item in response.data:
        assert item['reporter_id'] == field_user.id


def test_views_field_incident_update_status_creates_incident_update(
    field_client, open_incident, field_user,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    assert open_incident.updates.count() == 0

    payload = {
        'status': 'IN_PROGRESS',
        'handler_id': field_user.id,
        'comment': '开始处理',
    }
    response = field_client.post(
        f'/api/incidents/{open_incident.id}/update_status/',
        payload, format='json',
    )
    assert response.status_code == 200
    assert response.data['status'] == 'IN_PROGRESS'
    assert response.data['handler_id'] == field_user.id

    open_incident.refresh_from_db()
    assert open_incident.status == Incident.Status.IN_PROGRESS
    assert open_incident.handler_id == field_user.id

    update = open_incident.updates.get()
    assert update.old_status == Incident.Status.OPEN
    assert update.new_status == Incident.Status.IN_PROGRESS
    assert update.comment == '开始处理'
    assert update.operator_id == field_user.id


def test_views_field_incident_update_status_resolved_requires_resolution(
    field_client, open_incident,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = {'status': 'RESOLVED'}
    response = field_client.post(
        f'/api/incidents/{open_incident.id}/update_status/',
        payload, format='json',
    )
    assert response.status_code == 400

    open_incident.refresh_from_db()
    assert open_incident.status == Incident.Status.OPEN
    assert open_incident.updates.count() == 0


def test_views_field_incident_update_status_resolved_with_resolution_succeeds(
    field_client, open_incident, field_user,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = {
        'status': 'RESOLVED',
        'resolution': '已更换传感器，恢复正常',
        'comment': '处理完成',
    }
    response = field_client.post(
        f'/api/incidents/{open_incident.id}/update_status/',
        payload, format='json',
    )
    assert response.status_code == 200
    assert response.data['status'] == 'RESOLVED'
    assert response.data['resolution'] == '已更换传感器，恢复正常'

    open_incident.refresh_from_db()
    assert open_incident.status == Incident.Status.RESOLVED
    assert open_incident.resolved_time is not None
    assert open_incident.updates.count() == 1


def test_views_field_incident_timeline_returns_timeline(
    field_client, open_incident, field_user,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    field_client.post(
        f'/api/incidents/{open_incident.id}/update_status/',
        {'status': 'IN_PROGRESS', 'comment': '开始处理'},
        format='json',
    )

    response = field_client.get(f'/api/incidents/{open_incident.id}/timeline/')
    assert response.status_code == 200
    assert response.data['incident_id'] == open_incident.id
    assert response.data['title'] == open_incident.title
    assert response.data['current_status'] == 'IN_PROGRESS'
    assert 'timeline' in response.data

    event_types = [event['event_type'] for event in response.data['timeline']]
    assert 'CREATED' in event_types
    assert 'STATUS_CHANGED' in event_types
    assert len(response.data['timeline']) >= 2


# ============================================================
# 高强度接口测试：InspectionRecordViewSet 采样提交
# 业务依据：[SECTION-04] 采样异常判定规则
# 监测点：MP-AIR-001 (气体站, capacity=10, current_count=7)
# 指标：TEMP(NUMERIC,18~30,°C), STATUS(CHOICE,ONLINE/OFFLINE)
# ============================================================

def _submit_payload(monitoring_point_a, item_values, remarks=None):
    payload = {
        'monitoring_point_id': monitoring_point_a.id,
        'item_values': item_values,
    }
    if remarks is not None:
        payload['remarks'] = remarks
    return payload


def test_views_field_submit_temp_25_creates_normal_item_value(
    field_client, field_user, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert 'is_abnormal标记为True' in section

    payload = _submit_payload(
        monitoring_point_a,
        [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
        ],
        remarks='日常巡检正常',
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201
    assert response.data['monitoring_point_id'] == monitoring_point_a.id
    assert response.data['remarks'] == '日常巡检正常'

    record = InspectionRecord.objects.latest('id')
    assert record.inspector_id == field_user.id
    assert record.monitoring_point.code == 'MP-AIR-001'
    assert record.monitoring_point.data_domain == '气体站'

    temp_val = record.item_values.get(inspection_item=item_temperature)
    assert temp_val.numeric_value == 25.0
    assert temp_val.is_abnormal is False

    status_val = record.item_values.get(inspection_item=item_status)
    assert status_val.text_value == 'ONLINE'
    assert status_val.is_abnormal is False


def test_views_field_submit_temp_17_9_below_min_marks_abnormal(
    field_client, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert '低于min_value' in section

    payload = _submit_payload(
        monitoring_point_a,
        [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 17.9},
            {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
        ],
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    record = InspectionRecord.objects.latest('id')
    temp_val = record.item_values.get(inspection_item=item_temperature)
    assert temp_val.numeric_value == 17.9
    assert temp_val.is_abnormal is True


def test_views_field_submit_temp_30_1_above_max_marks_abnormal(
    field_client, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert '高于max_value' in section

    payload = _submit_payload(
        monitoring_point_a,
        [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 30.1},
            {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
        ],
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    record = InspectionRecord.objects.latest('id')
    temp_val = record.item_values.get(inspection_item=item_temperature)
    assert temp_val.numeric_value == 30.1
    assert temp_val.is_abnormal is True


def test_views_field_submit_temp_18_boundary_not_abnormal(
    field_client, monitoring_point_a, item_temperature,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = _submit_payload(
        monitoring_point_a,
        [{'inspection_item_id': item_temperature.id, 'numeric_value': 18.0}],
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    record = InspectionRecord.objects.latest('id')
    temp_val = record.item_values.get(inspection_item=item_temperature)
    assert temp_val.numeric_value == 18.0
    assert temp_val.is_abnormal is False


def test_views_field_submit_temp_30_boundary_not_abnormal(
    field_client, monitoring_point_a, item_temperature,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = _submit_payload(
        monitoring_point_a,
        [{'inspection_item_id': item_temperature.id, 'numeric_value': 30.0}],
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    record = InspectionRecord.objects.latest('id')
    temp_val = record.item_values.get(inspection_item=item_temperature)
    assert temp_val.numeric_value == 30.0
    assert temp_val.is_abnormal is False


def test_views_field_submit_missing_numeric_value_returns_400_readable(
    field_client, monitoring_point_a, item_temperature,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert '数值型指标' in section

    payload = _submit_payload(
        monitoring_point_a,
        [{'inspection_item_id': item_temperature.id}],
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 400
    error_text = str(response.data)
    assert '温度' in error_text
    assert '数值' in error_text
    assert InspectionRecord.objects.count() == 0


def test_views_field_submit_status_missing_text_value_returns_400_readable(
    field_client, monitoring_point_a, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert '非数值型指标' in section

    payload = _submit_payload(
        monitoring_point_a,
        [{'inspection_item_id': item_status.id}],
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 400
    error_text = str(response.data)
    assert '设备状态' in error_text
    assert '文本值' in error_text
    assert InspectionRecord.objects.count() == 0


def test_views_field_submit_duplicate_item_ids_returns_400_readable(
    field_client, monitoring_point_a, item_temperature,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert '不能出现重复的inspection_item_id' in section

    payload = _submit_payload(
        monitoring_point_a,
        [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            {'inspection_item_id': item_temperature.id, 'numeric_value': 26.0},
        ],
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 400
    error_text = str(response.data)
    assert '重复' in error_text
    assert InspectionRecord.objects.count() == 0


def test_views_field_submit_empty_item_values_returns_400(
    field_client, monitoring_point_a,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert 'item_values至少包含一个传感指标值' in section

    payload = _submit_payload(monitoring_point_a, [])
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 400
    error_text = str(response.data)
    assert '至少' in error_text


def test_views_field_submit_as_observer_returns_403(
    observer_client, monitoring_point_a, item_temperature,
):
    payload = _submit_payload(
        monitoring_point_a,
        [{'inspection_item_id': item_temperature.id, 'numeric_value': 25.0}],
    )
    response = observer_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 403
    assert InspectionRecord.objects.count() == 0


def test_views_field_submit_as_admin_returns_201(
    admin_client, admin_user, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
):
    payload = _submit_payload(
        monitoring_point_a,
        [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
        ],
        remarks='管理员代提交',
    )
    response = admin_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    record = InspectionRecord.objects.latest('id')
    assert record.inspector_id == admin_user.id
    assert record.inspector.role == 'ADMIN'


def test_views_field_submit_triggers_health_score_recalculation(
    field_client, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert 'recalculate_on_data_change' in section
    assert '自动触发' in section

    payload = _submit_payload(
        monitoring_point_a,
        [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 25.0},
            {'inspection_item_id': item_status.id, 'text_value': 'ONLINE'},
        ],
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    today = timezone.now().date()
    score_record = HealthScoreRecord.objects.filter(
        monitoring_point=monitoring_point_a,
        score_date=today,
    ).first()
    assert score_record is not None
    assert score_record.is_calculated is True


def test_views_field_submit_status_offline_not_abnormal(
    field_client, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    spec_section,
):
    section = spec_section('[SECTION-04]')
    assert 'is_abnormal默认为False' in section

    payload = _submit_payload(
        monitoring_point_a,
        [
            {'inspection_item_id': item_temperature.id, 'numeric_value': 22.0},
            {'inspection_item_id': item_status.id, 'text_value': 'OFFLINE'},
        ],
        remarks='设备离线记录',
    )
    response = field_client.post('/api/inspection-records/', payload, format='json')
    assert response.status_code == 201

    record = InspectionRecord.objects.latest('id')
    status_val = record.item_values.get(inspection_item=item_status)
    assert status_val.text_value == 'OFFLINE'
    assert status_val.is_abnormal is False
