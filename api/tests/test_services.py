import pytest
from datetime import datetime, timedelta

from django.utils import timezone

from api.models import (
    MonitoringPoint, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident, IncidentUpdate,
    HealthScoreConfig, HealthScoreRiskThreshold, HealthScoreInspectionItem,
    HealthScoreRecord, HealthScoreDetail, DailySnapshot,
)
from api.services import snapshot_service, health_score_service


# ---------------------------------------------------------------------------
# SnapshotService.calculate_daily_snapshot
# ---------------------------------------------------------------------------

def test_services_daily_snapshot_structure_contains_required_fields(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '快照数据包含' in spec
    assert '平均采样完成率' in spec

    today = timezone.now().date()
    result = snapshot_service.calculate_daily_snapshot(today)

    expected_keys = {
        'date', 'total_monitoring_points', 'snapshot_time',
        'average_inspection_completion_rate', 'total_open_incidents',
        'total_abnormal_count', 'average_health_score',
        'health_score_risk_distribution', 'monitoring_point_snapshots',
    }
    assert expected_keys.issubset(set(result.keys()))
    assert result['date'] == today.isoformat()
    assert result['total_monitoring_points'] >= 1
    assert isinstance(result['monitoring_point_snapshots'], list)


def test_services_daily_snapshot_monitoring_point_structure_complete(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '每个监测点快照包含' in spec

    today = timezone.now().date()
    result = snapshot_service.calculate_daily_snapshot(today)
    mp_snapshot = result['monitoring_point_snapshots'][0]

    assert 'monitoring_point_id' in mp_snapshot
    assert 'inspection' in mp_snapshot
    inspection = mp_snapshot['inspection']
    assert 'completion_rate' in inspection
    assert 'abnormal_items' in inspection
    assert 'abnormal_count' in inspection
    assert 'calibration' in mp_snapshot
    assert 'maintenance' in mp_snapshot
    assert 'incidents' in mp_snapshot
    assert 'overall_status' in mp_snapshot
    assert 'health_score' in mp_snapshot


def test_services_daily_snapshot_with_abnormal_items_returns_warning(
    db, monitoring_point_a, item_temperature, item_status,
    abnormal_inspection_record, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert '有未处理事件或异常指标时为WARNING' in spec

    today = timezone.now().date()
    result = snapshot_service.calculate_daily_snapshot(today)
    mp_snapshot = result['monitoring_point_snapshots'][0]

    assert mp_snapshot['inspection']['abnormal_count'] > 0
    assert mp_snapshot['overall_status'] == 'WARNING'


def test_services_daily_snapshot_with_open_incident_returns_warning(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, open_incident, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert 'WARNING' in spec

    today = timezone.now().date()
    result = snapshot_service.calculate_daily_snapshot(today)
    mp_snapshot = result['monitoring_point_snapshots'][0]

    assert mp_snapshot['incidents']['open_count'] > 0
    assert mp_snapshot['overall_status'] == 'WARNING'


def test_services_daily_snapshot_no_data_completion_rate_zero(
    db, monitoring_point_a, item_temperature, item_status, spec_section
):
    yesterday = timezone.now().date() - timedelta(days=1)
    result = snapshot_service.calculate_daily_snapshot(yesterday)
    mp_snapshot = result['monitoring_point_snapshots'][0]

    assert mp_snapshot['inspection']['completion_rate'] == 0.0
    assert mp_snapshot['inspection']['completed_items'] == 0


def test_services_daily_snapshot_historical_date_cached_in_daily_snapshot(
    db, monitoring_point_a, item_temperature, item_status, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '历史日期' in spec
    assert '缓存' in spec

    yesterday = timezone.now().date() - timedelta(days=1)

    snapshot_service.calculate_daily_snapshot(yesterday)
    assert DailySnapshot.objects.filter(
        snapshot_date=yesterday,
        monitoring_point_filter_key='all'
    ).exists()

    saved = DailySnapshot.objects.get(
        snapshot_date=yesterday,
        monitoring_point_filter_key='all'
    )
    saved.data['total_monitoring_points'] = 999
    saved.save()

    cached_result = snapshot_service.calculate_daily_snapshot(yesterday)
    assert cached_result['total_monitoring_points'] == 999


def test_services_daily_snapshot_today_uses_update_or_create(
    db, monitoring_point_a, item_temperature, item_status, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '今日' in spec
    assert 'update_or_create' in spec

    today = timezone.now().date()

    snapshot_service.calculate_daily_snapshot(today)
    snapshot_service.calculate_daily_snapshot(today)

    assert DailySnapshot.objects.filter(
        snapshot_date=today,
        monitoring_point_filter_key='all'
    ).count() == 1

    saved = DailySnapshot.objects.get(
        snapshot_date=today,
        monitoring_point_filter_key='all'
    )
    saved.data['total_monitoring_points'] = 999
    saved.save()

    recalculated = snapshot_service.calculate_daily_snapshot(today)
    assert recalculated['total_monitoring_points'] != 999


def test_services_daily_snapshot_monitoring_point_id_filters_single_point(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record
):
    monitoring_point_b = MonitoringPoint.objects.create(
        code='MP-AIR-002',
        name='气体站B区监测点',
        location='B区2号楼',
        data_domain='气体站',
        capacity=8,
        current_count=4,
        is_active=True,
    )

    today = timezone.now().date()
    result = snapshot_service.calculate_daily_snapshot(
        today, monitoring_point_id=monitoring_point_a.id
    )

    assert result['total_monitoring_points'] == 1
    assert result['monitoring_point_snapshots'][0]['monitoring_point_id'] == monitoring_point_a.id
    assert result['monitoring_point_snapshots'][0]['monitoring_point_id'] != monitoring_point_b.id


# ---------------------------------------------------------------------------
# SnapshotService.compare_snapshots
# ---------------------------------------------------------------------------

def test_services_compare_snapshots_structure_contains_summary_and_comparisons(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, field_user, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert 'compare_snapshots' in spec
    assert '汇总差异' in spec

    today = timezone.now().date()
    yesterday = today - timedelta(days=1)
    yesterday_dt = timezone.make_aware(
        datetime.combine(yesterday, datetime.min.time()) + timedelta(hours=12)
    )

    yesterday_record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=yesterday_dt,
        remarks='昨日巡检'
    )
    InspectionItemValue.objects.create(
        record=yesterday_record,
        inspection_item=item_temperature,
        numeric_value=24.0,
        is_abnormal=False
    )

    result = snapshot_service.compare_snapshots(yesterday, today)

    assert 'date1' in result
    assert 'date2' in result
    assert result['date1'] == yesterday.isoformat()
    assert result['date2'] == today.isoformat()

    summary = result['summary']
    assert 'completion_rate_change' in summary
    assert 'open_incidents_change' in summary
    assert 'abnormal_count_change' in summary
    assert isinstance(result['monitoring_point_comparisons'], list)


def test_services_compare_snapshots_comparison_contains_differences_and_status_changed(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, field_user, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert 'status_changed' in spec
    assert 'old_status' in spec
    assert 'new_status' in spec

    today = timezone.now().date()
    yesterday = today - timedelta(days=1)
    yesterday_dt = timezone.make_aware(
        datetime.combine(yesterday, datetime.min.time()) + timedelta(hours=12)
    )

    yesterday_record = InspectionRecord.objects.create(
        monitoring_point=monitoring_point_a,
        inspector=field_user,
        inspection_time=yesterday_dt,
    )
    InspectionItemValue.objects.create(
        record=yesterday_record,
        inspection_item=item_temperature,
        numeric_value=24.0,
        is_abnormal=False
    )

    result = snapshot_service.compare_snapshots(yesterday, today)
    comp = result['monitoring_point_comparisons'][0]

    assert 'differences' in comp
    diff = comp['differences']
    assert 'inspection_completion_rate' in diff
    assert 'calibration_count' in diff
    assert 'maintenance_count' in diff
    assert 'open_incidents' in diff
    assert 'new_incidents' in diff
    assert 'status_changed' in comp
    assert 'old_status' in comp
    assert 'new_status' in comp

    assert diff['inspection_completion_rate']['old'] == 50.0
    assert diff['inspection_completion_rate']['new'] == 100.0
    assert diff['inspection_completion_rate']['change'] == 50.0


# ---------------------------------------------------------------------------
# SnapshotService.get_trend_data
# ---------------------------------------------------------------------------

def test_services_trend_data_structure_contains_daily_records(
    db, monitoring_point_a, item_temperature, item_status, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert 'get_trend_data' in spec
    assert '逐日趋势' in spec

    today = timezone.now().date()
    start = today - timedelta(days=2)

    result = snapshot_service.get_trend_data(start, today, metric='completion_rate')

    assert result['start_date'] == start.isoformat()
    assert result['end_date'] == today.isoformat()
    assert result['metric'] == 'completion_rate'
    assert len(result['trend_data']) == 3

    for entry in result['trend_data']:
        assert 'date' in entry
        assert 'value' in entry
        assert 'snapshot_summary' in entry
        summary = entry['snapshot_summary']
        assert 'average_completion_rate' in summary
        assert 'total_open_incidents' in summary
        assert 'total_abnormal_count' in summary
        assert 'total_monitoring_points' in summary


@pytest.mark.parametrize('metric', [
    'completion_rate',
    'open_incidents',
    'abnormal_count',
    'calibration_count',
    'maintenance_count',
])
def test_services_trend_data_supports_all_metrics(
    db, monitoring_point_a, item_temperature, item_status, metric, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert metric in spec

    today = timezone.now().date()
    start = today - timedelta(days=1)

    result = snapshot_service.get_trend_data(start, today, metric=metric)

    assert result['metric'] == metric
    assert len(result['trend_data']) == 2
    for entry in result['trend_data']:
        assert entry['value'] is not None


# ---------------------------------------------------------------------------
# SnapshotService.get_incident_timeline
# ---------------------------------------------------------------------------

def test_services_incident_timeline_nonexistent_returns_none(db):
    result = snapshot_service.get_incident_timeline(999999)
    assert result is None


def test_services_incident_timeline_existing_contains_created_event(
    db, open_incident, field_user
):
    result = snapshot_service.get_incident_timeline(open_incident.id)

    assert result is not None
    assert result['incident_id'] == open_incident.id
    assert result['title'] == open_incident.title
    assert 'timeline' in result
    assert 'total_duration_hours' in result

    event_types = [e['event_type'] for e in result['timeline']]
    assert 'CREATED' in event_types

    created_event = result['timeline'][0]
    assert created_event['event_type'] == 'CREATED'
    assert created_event['operator'] == field_user.real_name


def test_services_incident_timeline_status_changes_included(
    db, open_incident, admin_user, field_user
):
    IncidentUpdate.objects.create(
        incident=open_incident,
        operator=admin_user,
        old_status=Incident.Status.OPEN,
        new_status=Incident.Status.IN_PROGRESS,
        comment='开始处理'
    )

    result = snapshot_service.get_incident_timeline(open_incident.id)
    event_types = [e['event_type'] for e in result['timeline']]

    assert 'CREATED' in event_types
    assert 'STATUS_CHANGED' in event_types

    status_events = [e for e in result['timeline'] if e['event_type'] == 'STATUS_CHANGED']
    assert len(status_events) == 1
    assert status_events[0]['details']['new_status'] == Incident.Status.IN_PROGRESS


# ---------------------------------------------------------------------------
# SnapshotService._calculate_overall_status
# ---------------------------------------------------------------------------

def test_services_overall_status_with_incidents_or_abnormal_returns_warning(
    db, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert '有未处理事件或异常指标时为WARNING' in spec

    assert snapshot_service._calculate_overall_status(100, 1, 0) == 'WARNING'
    assert snapshot_service._calculate_overall_status(100, 0, 1) == 'WARNING'
    assert snapshot_service._calculate_overall_status(100, 2, 3) == 'WARNING'


def test_services_overall_status_low_completion_returns_attention(db):
    assert snapshot_service._calculate_overall_status(79.9, 0, 0) == 'ATTENTION'
    assert snapshot_service._calculate_overall_status(0, 0, 0) == 'ATTENTION'


def test_services_overall_status_full_completion_returns_normal(db):
    assert snapshot_service._calculate_overall_status(100, 0, 0) == 'NORMAL'


def test_services_overall_status_partial_completion_returns_partial(db):
    assert snapshot_service._calculate_overall_status(80, 0, 0) == 'PARTIAL'
    assert snapshot_service._calculate_overall_status(99.9, 0, 0) == 'PARTIAL'


# ---------------------------------------------------------------------------
# HealthScoreService.initialize_default_configs
# ---------------------------------------------------------------------------

def test_services_initialize_configs_creates_five_dimensions(
    db, item_temperature, item_status, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '评分维度' in spec
    assert 'inspection_abnormal' in spec
    assert 'open_incidents' in spec
    assert 'calibration_completion' in spec
    assert 'maintenance_completion' in spec
    assert 'capacity_ratio' in spec

    health_score_service.initialize_default_configs()

    configs = HealthScoreConfig.objects.all()
    assert configs.count() == 5
    keys = set(configs.values_list('dimension_key', flat=True))
    assert keys == {
        'inspection_abnormal', 'open_incidents', 'calibration_completion',
        'maintenance_completion', 'capacity_ratio',
    }
    total_weight = sum(c.weight for c in configs)
    assert total_weight == 100


def test_services_initialize_configs_creates_five_thresholds(
    db, item_temperature, item_status, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert '五级' in spec

    health_score_service.initialize_default_configs()

    thresholds = HealthScoreRiskThreshold.objects.all()
    assert thresholds.count() == 5
    levels = set(thresholds.values_list('risk_level', flat=True))
    assert levels == {'EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER'}


def test_services_initialize_configs_creates_inspection_items(
    db, item_temperature, item_status
):
    health_score_service.initialize_default_configs()

    score_items = HealthScoreInspectionItem.objects.filter(is_enabled=True)
    assert score_items.count() == 2
    item_ids = set(score_items.values_list('inspection_item_id', flat=True))
    assert item_ids == {item_temperature.id, item_status.id}
    for si in score_items:
        assert si.penalty_per_abnormal == 5.0


# ---------------------------------------------------------------------------
# HealthScoreService.calculate_monitoring_point_score
# ---------------------------------------------------------------------------

def test_services_monitoring_point_score_structure_contains_required_fields(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '基础分为100分' in spec
    assert '扣分和加分' in spec

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )

    assert 'total_score' in result
    assert 'base_score' in result
    assert result['base_score'] == 100.0
    assert 'deduction' in result
    assert 'addition' in result
    assert 'risk_level' in result
    assert 'dimension_scores' in result
    assert 'dimension_counts' in result
    assert 'details' in result


def test_services_monitoring_point_score_normal_near_hundred(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, field_user
):
    today = timezone.now().date()
    today_dt = timezone.make_aware(
        datetime.combine(today, datetime.min.time()) + timedelta(hours=10)
    )

    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准气体',
        calibration_amount=5.0,
        calibration_time=today_dt,
    )
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准气体',
        calibration_amount=5.0,
        calibration_time=today_dt + timedelta(hours=1),
    )
    MaintenanceRecord.objects.create(
        monitoring_point=monitoring_point_a,
        maintainer=field_user,
        maintenance_type=MaintenanceRecord.MaintenanceType.DAILY,
        maintenance_time=today_dt + timedelta(hours=2),
        duration_minutes=30,
    )

    result = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )

    assert result['total_score'] == pytest.approx(100.0, abs=0.5)
    assert result['deduction'] == pytest.approx(0.0, abs=0.5)
    assert result['dimension_scores']['inspection_abnormal_score'] == 30.0
    assert result['dimension_scores']['open_incidents_score'] == 25.0
    assert result['dimension_scores']['calibration_completion_score'] == 15.0
    assert result['dimension_scores']['maintenance_completion_score'] == 15.0
    assert result['dimension_scores']['capacity_ratio_score'] == 15.0


def test_services_monitoring_point_score_abnormal_sampling_deducts(
    db, monitoring_point_a, item_temperature, item_status,
    abnormal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-04]')
    assert '高于max_value' in spec
    assert 'is_abnormal' in spec

    spec07 = spec_section('[SECTION-07]')
    assert 'penalty_per_abnormal' in spec07

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )

    dim_scores = result['dimension_scores']
    assert dim_scores['inspection_abnormal_score'] < 30.0
    assert result['dimension_counts']['inspection_abnormal_count'] == 1
    assert result['deduction'] > 0

    abnormal_details = [
        d for d in result['details'] if d['source_type'] == 'inspection_abnormal'
    ]
    assert len(abnormal_details) == 1
    assert abnormal_details[0]['score_type'] == 'DEDUCTION'


def test_services_monitoring_point_score_open_incident_deducts(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, open_incident, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '未处理事件扣分' in spec
    assert 'MEDIUM' in spec

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )

    dim_scores = result['dimension_scores']
    assert dim_scores['open_incidents_score'] < 25.0
    assert result['dimension_counts']['open_incidents_count'] == 1
    assert result['deduction'] > 0

    incident_details = [
        d for d in result['details'] if d['source_type'] == 'open_incident'
    ]
    assert len(incident_details) == 1


def test_services_monitoring_point_score_low_score_danger(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, field_user
):
    monitoring_point_a.current_count = 0
    monitoring_point_a.save()

    today = timezone.now().date()
    today_dt = timezone.make_aware(
        datetime.combine(today, datetime.min.time()) + timedelta(hours=10)
    )
    for i in range(10):
        Incident.objects.create(
            monitoring_point=monitoring_point_a,
            reporter=field_user,
            title=f'事件{i}',
            description='测试',
            severity=Incident.Severity.MEDIUM,
            status=Incident.Status.OPEN,
            incident_time=today_dt + timedelta(minutes=i),
        )

    result = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )

    assert result['total_score'] < 40
    assert result['risk_level'] == 'DANGER'


def test_services_monitoring_point_score_high_score_excellent(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, field_user
):
    today = timezone.now().date()
    today_dt = timezone.make_aware(
        datetime.combine(today, datetime.min.time()) + timedelta(hours=10)
    )
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准气体',
        calibration_amount=5.0,
        calibration_time=today_dt,
    )
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a,
        calibrator=field_user,
        calibration_medium='标准气体',
        calibration_amount=5.0,
        calibration_time=today_dt + timedelta(hours=1),
    )
    MaintenanceRecord.objects.create(
        monitoring_point=monitoring_point_a,
        maintainer=field_user,
        maintenance_type=MaintenanceRecord.MaintenanceType.DAILY,
        maintenance_time=today_dt + timedelta(hours=2),
        duration_minutes=30,
    )

    result = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )

    assert result['total_score'] >= 90
    assert result['risk_level'] == 'EXCELLENT'


# ---------------------------------------------------------------------------
# HealthScoreService._get_risk_level
# ---------------------------------------------------------------------------

def test_services_risk_level_thresholds_five_levels(
    db, health_score_risk_thresholds, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert 'EXCELLENT' in spec
    assert 'GOOD' in spec
    assert 'NORMAL' in spec
    assert 'WARNING' in spec
    assert 'DANGER' in spec

    assert health_score_service._get_risk_level(95) == 'EXCELLENT'
    assert health_score_service._get_risk_level(80) == 'GOOD'
    assert health_score_service._get_risk_level(65) == 'NORMAL'
    assert health_score_service._get_risk_level(50) == 'WARNING'
    assert health_score_service._get_risk_level(20) == 'DANGER'
    assert health_score_service._get_risk_level(0) == 'DANGER'


# ---------------------------------------------------------------------------
# HealthScoreService.calculate_and_save_daily_scores
# ---------------------------------------------------------------------------

def test_services_calculate_save_daily_scores_creates_records(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    today = timezone.now().date()
    results = health_score_service.calculate_and_save_daily_scores(today)

    assert len(results) >= 1
    assert HealthScoreRecord.objects.filter(
        score_date=today,
        monitoring_point=monitoring_point_a
    ).exists()

    record = HealthScoreRecord.objects.get(
        score_date=today,
        monitoring_point=monitoring_point_a
    )
    assert record.is_calculated is True
    assert record.total_score > 0
    assert HealthScoreDetail.objects.filter(score_record=record).exists()


# ---------------------------------------------------------------------------
# HealthScoreService.save_score_record
# ---------------------------------------------------------------------------

def test_services_save_score_record_updates_existing_and_replaces_details(
    db, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds,
    score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-09]')
    assert '重算会覆盖已有评分记录并重建明细' in spec

    today = timezone.now().date()
    score_data = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )
    record1 = health_score_service.save_score_record(score_data)
    details_count_1 = record1.details.count()

    assert HealthScoreRecord.objects.filter(
        score_date=today, monitoring_point=monitoring_point_a
    ).count() == 1

    score_data_2 = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )
    record2 = health_score_service.save_score_record(score_data_2)

    assert record1.id == record2.id
    assert HealthScoreRecord.objects.filter(
        score_date=today, monitoring_point=monitoring_point_a
    ).count() == 1
    assert record2.details.count() == details_count_1


def test_services_save_score_record_deletes_old_details(
    db, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items
):
    today = timezone.now().date()
    score_data = health_score_service.calculate_monitoring_point_score(
        monitoring_point_a, today
    )
    record = health_score_service.save_score_record(score_data)
    original_detail_ids = set(record.details.values_list('id', flat=True))

    score_data['details'] = [
        {
            'score_type': 'DEDUCTION',
            'source_type': 'calibration_incomplete',
            'score_value': 1.0,
            'description': '测试替换明细',
            'source_id': None,
            'inspection_item': None,
            'incident': None,
            'rectification_status': 'pending',
        }
    ]
    health_score_service.save_score_record(score_data)

    record.refresh_from_db()
    new_detail_ids = set(record.details.values_list('id', flat=True))
    assert new_detail_ids.isdisjoint(original_detail_ids)
    assert record.details.count() == 1


# ---------------------------------------------------------------------------
# HealthScoreService.get_score_trend
# ---------------------------------------------------------------------------

def test_services_score_trend_returns_daily_data(
    db, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds, score_inspection_items
):
    today = timezone.now().date()
    yesterday = today - timedelta(days=1)

    health_score_service.calculate_and_save_daily_scores(yesterday)
    health_score_service.calculate_and_save_daily_scores(today)

    result = health_score_service.get_score_trend(yesterday, today)

    assert result['start_date'] == yesterday.isoformat()
    assert result['end_date'] == today.isoformat()
    assert len(result['trend_data']) == 2

    for entry in result['trend_data']:
        assert 'date' in entry
        assert 'average_score' in entry
        assert 'total_deduction' in entry
        assert 'total_addition' in entry
        assert 'monitoring_point_count' in entry
        assert 'risk_distribution' in entry
        assert 'monitoring_point_scores' in entry


# ---------------------------------------------------------------------------
# HealthScoreService.get_dashboard_summary
# ---------------------------------------------------------------------------

def test_services_dashboard_summary_structure_complete(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert '仪表板汇总' in spec
    assert 'top_issues' in spec

    today = timezone.now().date()
    health_score_service.calculate_and_save_daily_scores(today)

    result = health_score_service.get_dashboard_summary(today)

    assert 'date' in result
    assert result['date'] == today.isoformat()
    assert 'total_monitoring_points' in result
    assert result['total_monitoring_points'] >= 1
    assert 'average_score' in result
    assert 'risk_distribution' in result
    assert 'top_issues' in result
    assert isinstance(result['top_issues'], list)
    assert len(result['top_issues']) <= 5

    if result['top_issues']:
        issue = result['top_issues'][0]
        assert 'monitoring_point_id' in issue
        assert 'score' in issue
        assert 'risk_level' in issue


# ---------------------------------------------------------------------------
# HealthScoreService.recalculate_on_data_change
# ---------------------------------------------------------------------------

def test_services_recalculate_on_data_change_triggers_scoring(
    db, monitoring_point_a, item_temperature, item_status,
    health_score_configs, health_score_risk_thresholds,
    score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-04]')
    assert 'recalculate_on_data_change' in spec

    today = timezone.now().date()
    results = health_score_service.recalculate_on_data_change(
        monitoring_point_a.id
    )

    assert len(results) >= 1
    assert HealthScoreRecord.objects.filter(
        score_date=today,
        monitoring_point=monitoring_point_a
    ).exists()

    record = HealthScoreRecord.objects.get(
        score_date=today,
        monitoring_point=monitoring_point_a
    )
    assert record.is_calculated is True


# ===========================================================================
# 跨日期快照测试：D-2 正常 → D-1 异常+事件 → D 处理完成
# 业务依据：[SECTION-04] 采样异常判定、[SECTION-05] 快照缓存、[SECTION-06] 趋势对比
# ===========================================================================

def _mp_snapshot(snapshot_data, mp_id=None):
    snaps = snapshot_data['monitoring_point_snapshots']
    if mp_id is None:
        return snaps[0]
    for s in snaps:
        if s['monitoring_point_id'] == mp_id:
            return s
    raise AssertionError(f'monitoring_point_id={mp_id} not found in snapshot')


def test_services_cross_date_d2_normal_full_completion_no_abnormal(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert 'overall_status' in spec
    s = cross_date_scenario

    snap = snapshot_service.calculate_daily_snapshot(s['d_minus_2'])
    mp = _mp_snapshot(snap, s['monitoring_point'].id)

    assert mp['inspection']['completion_rate'] == 100.0
    assert mp['inspection']['abnormal_count'] == 0
    assert mp['inspection']['completed_items'] == 2
    assert mp['incidents']['open_count'] == 0
    assert mp['incidents']['new_today_count'] == 0
    assert mp['incidents']['resolved_today_count'] == 0
    assert mp['overall_status'] == 'NORMAL'


def test_services_cross_date_d1_abnormal_temp_and_open_incident(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-04]')
    assert '高于max_value' in spec
    spec5 = spec_section('[SECTION-05]')
    assert '异常指标列表' in spec5
    s = cross_date_scenario

    snap = snapshot_service.calculate_daily_snapshot(s['d_minus_1'])
    mp = _mp_snapshot(snap, s['monitoring_point'].id)

    assert mp['inspection']['completion_rate'] == 100.0
    assert mp['inspection']['abnormal_count'] == 1
    abnormal_codes = [a['inspection_item_code'] for a in mp['inspection']['abnormal_items']]
    assert 'TEMP' in abnormal_codes

    assert mp['incidents']['open_count'] == 1
    assert mp['incidents']['new_today_count'] == 1
    assert mp['incidents']['resolved_today_count'] == 0
    assert mp['incidents']['total_abnormal_count'] == 2

    assert mp['overall_status'] == 'WARNING'


def test_services_cross_date_d0_resolved_incident_returns_normal(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '整体状态' in spec
    s = cross_date_scenario

    snap = snapshot_service.calculate_daily_snapshot(s['today'])
    mp = _mp_snapshot(snap, s['monitoring_point'].id)

    assert mp['inspection']['completion_rate'] == 100.0
    assert mp['inspection']['abnormal_count'] == 0

    assert mp['incidents']['open_count'] == 0
    assert mp['incidents']['new_today_count'] == 0
    assert mp['incidents']['resolved_today_count'] == 1
    assert mp['incidents']['total_abnormal_count'] == 0

    assert mp['overall_status'] == 'NORMAL'


def test_services_cross_date_status_evolves_warning_to_normal(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert 'status_changed' in spec
    s = cross_date_scenario

    d1 = snapshot_service.calculate_daily_snapshot(s['d_minus_1'])
    d0 = snapshot_service.calculate_daily_snapshot(s['today'])

    mp_d1 = _mp_snapshot(d1, s['monitoring_point'].id)
    mp_d0 = _mp_snapshot(d0, s['monitoring_point'].id)

    assert mp_d1['overall_status'] == 'WARNING'
    assert mp_d0['overall_status'] == 'NORMAL'


def test_services_cross_date_compare_d1_to_d0_shows_improvement(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert 'open_incidents_change' in spec
    s = cross_date_scenario

    comparison = snapshot_service.compare_snapshots(
        s['d_minus_1'], s['today'], s['monitoring_point'].id
    )

    assert comparison['date1'] == s['d_minus_1'].isoformat()
    assert comparison['date2'] == s['today'].isoformat()
    assert comparison['summary']['open_incidents_change'] == -1
    assert comparison['summary']['abnormal_count_change'] == -2

    mp_comp = comparison['monitoring_point_comparisons'][0]
    assert mp_comp['status_changed'] is True
    assert mp_comp['old_status'] == 'WARNING'
    assert mp_comp['new_status'] == 'NORMAL'
    assert mp_comp['differences']['open_incidents']['change'] == -1
    assert mp_comp['differences']['new_incidents']['change'] == -1


def test_services_cross_date_trend_across_three_days(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert '逐日趋势' in spec
    s = cross_date_scenario

    trend = snapshot_service.get_trend_data(
        s['d_minus_2'], s['today'],
        monitoring_point_id=s['monitoring_point'].id,
        metric='abnormal_count',
    )

    assert trend['start_date'] == s['d_minus_2'].isoformat()
    assert trend['end_date'] == s['today'].isoformat()
    assert trend['metric'] == 'abnormal_count'
    assert len(trend['trend_data']) == 3

    values = [day['value'] for day in trend['trend_data']]
    assert values[0] == 0
    assert values[1] == 2
    assert values[2] == 0

    completion_trend = snapshot_service.get_trend_data(
        s['d_minus_2'], s['today'],
        monitoring_point_id=s['monitoring_point'].id,
        metric='completion_rate',
    )
    for day in completion_trend['trend_data']:
        assert day['value'] == 100.0


def test_services_cross_date_incident_timeline_shows_full_lifecycle(
    cross_date_scenario
):
    s = cross_date_scenario
    incident = s['incident']

    timeline_data = snapshot_service.get_incident_timeline(incident.id)

    assert timeline_data is not None
    assert timeline_data['incident_id'] == incident.id
    assert timeline_data['current_status'] == 'RESOLVED'
    assert timeline_data['total_duration_hours'] >= 0

    event_types = [e['event_type'] for e in timeline_data['timeline']]
    assert 'CREATED' in event_types
    assert 'STATUS_CHANGED' in event_types
    assert 'RESOLVED' in event_types

    created_event = next(e for e in timeline_data['timeline'] if e['event_type'] == 'CREATED')
    assert created_event['details']['status'] == 'OPEN'

    changed_event = next(e for e in timeline_data['timeline'] if e['event_type'] == 'STATUS_CHANGED')
    assert changed_event['details']['new_status'] == 'RESOLVED'


def test_services_cross_date_historical_snapshot_written_to_daily_snapshot(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '实时计算并缓存' in spec
    s = cross_date_scenario

    assert not DailySnapshot.objects.filter(
        snapshot_date=s['d_minus_2'],
        monitoring_point_filter_key=str(s['monitoring_point'].id),
    ).exists()

    snapshot_service.calculate_daily_snapshot(
        s['d_minus_2'], monitoring_point_id=s['monitoring_point'].id
    )

    cached = DailySnapshot.objects.get(
        snapshot_date=s['d_minus_2'],
        monitoring_point_filter_key=str(s['monitoring_point'].id),
    )
    assert cached.data['date'] == s['d_minus_2'].isoformat()


def test_services_cross_date_historical_snapshot_reuses_cache(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '优先从DailySnapshot表读取已缓存' in spec
    s = cross_date_scenario

    snap1 = snapshot_service.calculate_daily_snapshot(
        s['d_minus_1'], monitoring_point_id=s['monitoring_point'].id
    )
    assert snap1['total_abnormal_count'] >= 1

    cached = DailySnapshot.objects.get(
        snapshot_date=s['d_minus_1'],
        monitoring_point_filter_key=str(s['monitoring_point'].id),
    )
    cached.data['total_abnormal_count'] = 9999
    cached.save()

    snap2 = snapshot_service.calculate_daily_snapshot(
        s['d_minus_1'], monitoring_point_id=s['monitoring_point'].id
    )
    assert snap2['total_abnormal_count'] == 9999


def test_services_cross_date_changing_item_limits_does_not_pollute_history(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '不受当前配置变更影响' in spec
    s = cross_date_scenario

    snap_d1 = snapshot_service.calculate_daily_snapshot(
        s['d_minus_1'], monitoring_point_id=s['monitoring_point'].id
    )
    mp_before = _mp_snapshot(snap_d1, s['monitoring_point'].id)
    assert mp_before['inspection']['abnormal_count'] == 1

    s['item_temperature'].max_value = 40.0
    s['item_temperature'].save()

    snap_d1_cached = snapshot_service.calculate_daily_snapshot(
        s['d_minus_1'], monitoring_point_id=s['monitoring_point'].id
    )
    mp_after = _mp_snapshot(snap_d1_cached, s['monitoring_point'].id)
    assert mp_after['inspection']['abnormal_count'] == 1

    snap_d2 = snapshot_service.calculate_daily_snapshot(
        s['d_minus_2'], monitoring_point_id=s['monitoring_point'].id
    )
    mp_d2 = _mp_snapshot(snap_d2, s['monitoring_point'].id)
    assert mp_d2['inspection']['abnormal_count'] == 0


def test_services_cross_date_today_snapshot_always_recalculated(
    cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert 'update_or_create' in spec
    s = cross_date_scenario

    snap1 = snapshot_service.calculate_daily_snapshot(
        s['today'], monitoring_point_id=s['monitoring_point'].id
    )
    mp1 = _mp_snapshot(snap1, s['monitoring_point'].id)
    assert mp1['incidents']['resolved_today_count'] == 1

    cached = DailySnapshot.objects.get(
        snapshot_date=s['today'],
        monitoring_point_filter_key=str(s['monitoring_point'].id),
    )
    cached.data['monitoring_point_snapshots'][0]['incidents']['resolved_today_count'] = 888
    cached.save()

    snap2 = snapshot_service.calculate_daily_snapshot(
        s['today'], monitoring_point_id=s['monitoring_point'].id
    )
    mp2 = _mp_snapshot(snap2, s['monitoring_point'].id)
    assert mp2['incidents']['resolved_today_count'] == 1


# ===========================================================================
# 五维扣分明细验收测试
# 业务依据：[SECTION-07] 质量评分计算规则
# 基于 MP-AIR-001 (capacity=10, current_count=7) 的 TEMP 异常、未处理事件、
# 校准缺失、维护缺失、容量占比计算扣分明细
# ===========================================================================

def _today_dt(hour=10):
    today = timezone.now().date()
    return timezone.make_aware(datetime.combine(today, datetime.min.time()) + timedelta(hours=hour))


def test_services_score_detail_abnormal_temp_generates_inspection_deduction(
    db, monitoring_point_a, item_temperature, item_status,
    abnormal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '采样异常扣分' in spec
    assert 'penalty_per_abnormal' in spec

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)

    details = result['details']
    abnormal_details = [d for d in details if d['source_type'] == 'inspection_abnormal']
    assert len(abnormal_details) == 1
    d = abnormal_details[0]
    assert d['score_type'] == 'DEDUCTION'
    assert d['inspection_item'] == item_temperature
    assert '温度' in d['description']
    assert d['score_value'] > 0
    assert d['rectification_status'] == 'pending'
    assert result['dimension_counts']['inspection_abnormal_count'] == 1
    assert result['dimension_scores']['inspection_abnormal_score'] < 30.0


def test_services_score_detail_open_incident_generates_incident_deduction(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, open_incident, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '未处理事件扣分' in spec
    assert 'MEDIUM' in spec

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)

    incident_details = [d for d in result['details'] if d['source_type'] == 'open_incident']
    assert len(incident_details) == 1
    d = incident_details[0]
    assert d['score_type'] == 'DEDUCTION'
    assert d['incident'] == open_incident
    assert '未处理事件' in d['description']
    assert result['dimension_counts']['open_incidents_count'] == 1
    assert result['dimension_scores']['open_incidents_score'] < 25.0


def test_services_score_detail_missing_calibration_generates_deduction(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '每日期望校准2次' in spec

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)

    cal_details = [d for d in result['details'] if d['source_type'] == 'calibration_incomplete']
    assert len(cal_details) == 1
    d = cal_details[0]
    assert d['score_type'] == 'DEDUCTION'
    assert '校准未完成' in d['description']
    assert '0/2' in d['description']
    assert result['dimension_counts']['calibration_completion_rate'] == 0.0
    assert result['dimension_scores']['calibration_completion_score'] < 15.0


def test_services_score_detail_missing_maintenance_generates_deduction(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '每日期望维护1次' in spec

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)

    maint_details = [d for d in result['details'] if d['source_type'] == 'maintenance_incomplete']
    assert len(maint_details) == 1
    d = maint_details[0]
    assert '维护未完成' in d['description']
    assert result['dimension_counts']['maintenance_completion_rate'] == 0.0
    assert result['dimension_scores']['maintenance_completion_score'] < 15.0


def test_services_score_detail_capacity_ratio_optimal_no_deduction(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, field_user, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '60%-90%为最优区间' in spec

    assert monitoring_point_a.capacity == 10
    assert monitoring_point_a.current_count == 7
    assert (monitoring_point_a.current_count / monitoring_point_a.capacity) * 100 == 70.0

    today = timezone.now().date()
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a, calibrator=field_user,
        calibration_medium='标准气体', calibration_amount=5.0,
        calibration_time=_today_dt(9),
    )
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a, calibrator=field_user,
        calibration_medium='标准气体', calibration_amount=5.0,
        calibration_time=_today_dt(11),
    )
    MaintenanceRecord.objects.create(
        monitoring_point=monitoring_point_a, maintainer=field_user,
        maintenance_type=MaintenanceRecord.MaintenanceType.DAILY,
        maintenance_time=_today_dt(14), duration_minutes=20,
    )

    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)

    cap_details = [d for d in result['details'] if d['source_type'] == 'capacity_abnormal']
    assert len(cap_details) == 0
    assert result['dimension_counts']['capacity_ratio'] == 70.0
    assert result['dimension_scores']['capacity_ratio_score'] == 15.0


def test_services_score_detail_capacity_ratio_overload_generates_deduction(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '偏离此区间' in spec

    monitoring_point_a.current_count = 10
    monitoring_point_a.save()

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)

    cap_details = [d for d in result['details'] if d['source_type'] == 'capacity_abnormal']
    assert len(cap_details) == 1
    assert '过载' in cap_details[0]['description'] or '负载' in cap_details[0]['description']
    assert result['dimension_scores']['capacity_ratio_score'] < 15.0


def test_services_score_detail_resolved_incident_generates_recovery(
    db, monitoring_point_a, item_temperature, item_status, field_user, admin_user,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '恢复加分' in spec
    assert '3分' in spec

    today = timezone.now().date()
    incident = Incident.objects.create(
        monitoring_point=monitoring_point_a, reporter=field_user,
        title='已解决事件', description='测试',
        severity=Incident.Severity.LOW, status=Incident.Status.OPEN,
        incident_time=_today_dt(8),
    )
    incident.status = Incident.Status.RESOLVED
    incident.handler = admin_user
    incident.resolution = '已处理'
    incident.resolved_time = _today_dt(15)
    incident.save()
    IncidentUpdate.objects.create(
        incident=incident, operator=admin_user,
        old_status=Incident.Status.OPEN, new_status=Incident.Status.RESOLVED,
        comment='解决', created_at=_today_dt(15),
    )

    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)

    recovery_details = [d for d in result['details'] if d['source_type'] == 'incident_resolved']
    assert len(recovery_details) == 1
    assert recovery_details[0]['score_type'] == 'RECOVERY'
    assert recovery_details[0]['score_value'] == 3.0
    assert result['addition'] >= 3.0


def test_services_score_total_between_zero_and_hundred(
    db, monitoring_point_a, item_temperature, item_status,
    abnormal_inspection_record, open_incident, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, spec_section
):
    spec = spec_section('[SECTION-07]')
    assert '0-100分' in spec

    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)

    assert 0 <= result['total_score'] <= 100
    assert result['base_score'] == 100.0
    assert result['deduction'] >= 0
    assert result['addition'] >= 0


def test_services_saved_record_risk_level_matches_calculation(
    db, monitoring_point_a, item_temperature, item_status,
    abnormal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items
):
    today = timezone.now().date()
    result = health_score_service.calculate_monitoring_point_score(monitoring_point_a, today)
    record = health_score_service.save_score_record(result)

    assert record.total_score == result['total_score']
    assert record.risk_level == result['risk_level']
    assert record.deduction == result['deduction']
    assert record.addition == result['addition']
    assert record.is_calculated is True

    risk_levels = ['EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER']
    assert record.risk_level in risk_levels


def test_services_dashboard_summary_risk_distribution_consistent(
    db, monitoring_point_a, item_temperature, item_status,
    normal_inspection_record, health_score_configs,
    health_score_risk_thresholds, score_inspection_items, field_user
):
    today_dt = _today_dt(10)
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a, calibrator=field_user,
        calibration_medium='气体', calibration_amount=5.0,
        calibration_time=today_dt,
    )
    CalibrationRecord.objects.create(
        monitoring_point=monitoring_point_a, calibrator=field_user,
        calibration_medium='气体', calibration_amount=5.0,
        calibration_time=today_dt + timedelta(hours=1),
    )
    MaintenanceRecord.objects.create(
        monitoring_point=monitoring_point_a, maintainer=field_user,
        maintenance_type=MaintenanceRecord.MaintenanceType.DAILY,
        maintenance_time=today_dt + timedelta(hours=2), duration_minutes=15,
    )

    today = timezone.now().date()
    health_score_service.calculate_and_save_daily_scores(today)
    summary = health_score_service.get_dashboard_summary(today)

    record = HealthScoreRecord.objects.get(
        score_date=today, monitoring_point=monitoring_point_a
    )
    expected_display = record.get_risk_level_display()

    assert summary['total_monitoring_points'] == 1
    assert summary['average_score'] == record.total_score
    assert expected_display in summary['risk_distribution']
    assert summary['risk_distribution'][expected_display] == 1
    assert len(summary['top_issues']) == 1
    assert summary['top_issues'][0]['monitoring_point_id'] == monitoring_point_a.id
    assert summary['top_issues'][0]['risk_level'] == record.risk_level
