"""
质量分析员接口测试
测试 api/views_observer.py 中的所有 ViewSet 和 APIView
业务依据来源于 api/tests/business_spec.py
"""
from datetime import timedelta
from email.header import decode_header

from django.utils import timezone

from api.models import (
    HealthScoreRecord, HealthScoreDetail, DailySnapshot
)


def _decode_content_disposition(response):
    raw = response['Content-Disposition']
    decoded_parts = decode_header(raw)
    return ''.join(
        part.decode(charset or 'utf-8') if isinstance(part, bytes) else part
        for part, charset in decoded_parts
    )


# ============================================================
# 业务规格断言
# ============================================================

def test_views_observer_section05_snapshot_cache_mechanism(spec_section):
    section = spec_section('[SECTION-05]')
    assert 'DailySnapshot' in section
    assert '快照缓存机制' in section
    assert 'monitoring_point_filter_key' in section
    assert '历史日期' in section
    assert '今日快照' in section
    assert '实时计算' in section
    assert 'overall_status' in section


def test_views_observer_section06_trend_comparison_rules(spec_section):
    section = spec_section('[SECTION-06]')
    assert 'compare_snapshots' in section
    assert 'completion_rate_change' in section
    assert 'open_incidents_change' in section
    assert 'abnormal_count_change' in section
    assert 'status_changed' in section
    assert 'get_trend_data' in section
    assert 'completion_rate' in section
    assert 'rollback' in section


def test_views_observer_section08_report_export_rules(spec_section):
    section = spec_section('[SECTION-08]')
    assert 'Excel' in section
    assert 'PDF' in section
    assert 'xlsx' in section
    assert 'application/pdf' not in section
    assert '平台配置员和质量分析员可导出' in section
    assert 'Content-Disposition' not in section
    assert '周报' in section


def test_views_observer_section09_manual_adjust_rules(spec_section):
    section = spec_section('[SECTION-09]')
    assert 'manual_adjust' in section
    assert 'score_value' in section
    assert 'description' in section
    assert '正数加分，负数扣分' in section
    assert 'ADDITION' in section
    assert 'DEDUCTION' in section
    assert 'manual_adjust' in section
    assert 'recalculate' in section
    assert 'update_rectification' in section


def test_views_observer_section10_risk_level_display(spec_section):
    section = spec_section('[SECTION-10]')
    assert 'EXCELLENT' in section
    assert 'GOOD' in section
    assert 'NORMAL' in section
    assert 'WARNING' in section
    assert 'DANGER' in section
    assert 'risk_level_display' in section
    assert 'overall_status' in section
    assert 'dashboard_summary' in section
    assert 'today_health_score' in section


# ============================================================
# SnapshotViewSet (/api/snapshots/)
# ============================================================

def test_views_observer_snapshot_list_returns_today_snapshot(observer_client, normal_inspection_record):
    response = observer_client.get('/api/snapshots/')
    assert response.status_code == 200
    data = response.data
    assert 'snapshot' in data
    assert 'generated_at' in data
    snapshot = data['snapshot']
    assert 'monitoring_point_snapshots' in snapshot
    assert 'average_inspection_completion_rate' in snapshot
    assert 'total_open_incidents' in snapshot
    assert 'total_abnormal_count' in snapshot
    assert 'average_health_score' in snapshot
    assert 'health_score_risk_distribution' in snapshot
    assert 'total_monitoring_points' in snapshot
    assert snapshot['total_monitoring_points'] >= 1


def test_views_observer_snapshot_today_contains_required_fields(observer_client, normal_inspection_record):
    response = observer_client.get('/api/snapshots/today/')
    assert response.status_code == 200
    snapshot = response.data['snapshot']
    mp_snapshots = snapshot['monitoring_point_snapshots']
    assert len(mp_snapshots) > 0
    mp = mp_snapshots[0]
    assert 'overall_status' in mp
    assert 'inspection' in mp
    assert 'calibration' in mp
    assert 'maintenance' in mp
    assert 'incidents' in mp
    assert 'health_score' in mp
    assert mp['overall_status'] in ['NORMAL', 'PARTIAL', 'ATTENTION', 'WARNING']


def test_views_observer_snapshot_today_overall_status_warning_with_abnormal(
    observer_client, abnormal_inspection_record, open_incident
):
    response = observer_client.get('/api/snapshots/today/')
    assert response.status_code == 200
    snapshot = response.data['snapshot']
    mp = snapshot['monitoring_point_snapshots'][0]
    assert mp['overall_status'] == 'WARNING'
    assert mp['incidents']['open_count'] >= 1
    assert mp['inspection']['abnormal_count'] >= 1


def test_views_observer_snapshot_daily_with_date_param(observer_client, normal_inspection_record):
    today = timezone.now().date().isoformat()
    response = observer_client.get(f'/api/snapshots/daily/?date={today}')
    assert response.status_code == 200
    assert response.data['snapshot']['date'] == today


def test_views_observer_snapshot_daily_with_monitoring_point_id(
    observer_client, normal_inspection_record, monitoring_point_a
):
    response = observer_client.get(
        f'/api/snapshots/daily/?monitoring_point_id={monitoring_point_a.id}'
    )
    assert response.status_code == 200
    snapshot = response.data['snapshot']
    assert snapshot['total_monitoring_points'] == 1
    assert snapshot['monitoring_point_snapshots'][0]['monitoring_point_id'] == monitoring_point_a.id


def test_views_observer_snapshot_daily_with_comparison(
    observer_client, normal_inspection_record
):
    today = timezone.now().date().isoformat()
    response = observer_client.get(
        f'/api/snapshots/daily/?date={today}&with_comparison=true'
    )
    assert response.status_code == 200
    data = response.data
    assert 'previous_snapshot' in data
    assert 'comparison' in data
    comparison = data['comparison']
    assert 'summary' in comparison
    assert 'completion_rate_change' in comparison['summary']
    assert 'open_incidents_change' in comparison['summary']
    assert 'abnormal_count_change' in comparison['summary']
    assert 'monitoring_point_comparisons' in comparison


def test_views_observer_snapshot_daily_invalid_date_returns_400(observer_client):
    response = observer_client.get('/api/snapshots/daily/?date=invalid-date')
    assert response.status_code == 400
    assert 'error' in response.data


def test_views_observer_snapshot_compare_returns_diff(observer_client, normal_inspection_record):
    today = timezone.now().date()
    yesterday = (today - timedelta(days=1)).isoformat()
    today_str = today.isoformat()
    response = observer_client.get(
        f'/api/snapshots/compare/?date1={yesterday}&date2={today_str}'
    )
    assert response.status_code == 200
    data = response.data
    assert 'date1' in data
    assert 'date2' in data
    assert 'summary' in data
    assert 'monitoring_point_comparisons' in data
    summary = data['summary']
    assert 'completion_rate_change' in summary
    assert 'open_incidents_change' in summary
    assert 'abnormal_count_change' in summary


def test_views_observer_snapshot_compare_missing_params_returns_400(observer_client):
    response = observer_client.get('/api/snapshots/compare/?date1=2024-01-01')
    assert response.status_code == 400
    assert 'error' in response.data

    response2 = observer_client.get('/api/snapshots/compare/')
    assert response2.status_code == 400
    assert 'error' in response2.data


def test_views_observer_snapshot_trend_requires_start_date(observer_client):
    response = observer_client.get('/api/snapshots/trend/')
    assert response.status_code == 400
    assert 'error' in response.data


def test_views_observer_snapshot_trend_returns_data(observer_client, normal_inspection_record):
    today = timezone.now().date()
    start = (today - timedelta(days=2)).isoformat()
    end = today.isoformat()
    response = observer_client.get(
        f'/api/snapshots/trend/?start_date={start}&end_date={end}'
    )
    assert response.status_code == 200
    data = response.data
    assert 'start_date' in data
    assert 'end_date' in data
    assert 'metric' in data
    assert 'trend_data' in data
    assert len(data['trend_data']) == 3


def test_views_observer_snapshot_trend_start_after_end_returns_400(observer_client):
    response = observer_client.get(
        '/api/snapshots/trend/?start_date=2024-12-31&end_date=2024-01-01'
    )
    assert response.status_code == 400
    assert 'error' in response.data


def test_views_observer_snapshot_trend_invalid_metric_returns_400(observer_client):
    today = timezone.now().date().isoformat()
    response = observer_client.get(
        f'/api/snapshots/trend/?start_date={today}&metric=invalid_metric'
    )
    assert response.status_code == 400
    assert 'error' in response.data


def test_views_observer_snapshot_weekly_trend_returns_seven_days(observer_client, normal_inspection_record):
    response = observer_client.get('/api/snapshots/weekly-trend/')
    assert response.status_code == 200
    data = response.data
    assert 'trend_data' in data
    assert len(data['trend_data']) == 7
    assert data['metric'] == 'completion_rate'


def test_views_observer_snapshot_incident_timeline_requires_incident_id(observer_client):
    response = observer_client.get('/api/snapshots/incident-timeline/')
    assert response.status_code == 400
    assert 'error' in response.data


def test_views_observer_snapshot_incident_timeline_returns_timeline(
    observer_client, open_incident
):
    response = observer_client.get(
        f'/api/snapshots/incident-timeline/?incident_id={open_incident.id}'
    )
    assert response.status_code == 200
    data = response.data
    assert data['incident_id'] == open_incident.id
    assert 'timeline' in data
    assert len(data['timeline']) >= 1
    assert data['timeline'][0]['event_type'] == 'CREATED'
    assert 'monitoring_point_code' in data
    assert 'current_status' in data


def test_views_observer_snapshot_incident_timeline_nonexistent_returns_404(observer_client):
    response = observer_client.get(
        '/api/snapshots/incident-timeline/?incident_id=99999'
    )
    assert response.status_code == 404


def test_views_observer_snapshot_rollback_requires_date(observer_client):
    response = observer_client.get('/api/snapshots/rollback/')
    assert response.status_code == 400
    assert 'error' in response.data


def test_views_observer_snapshot_rollback_returns_comparison(
    observer_client, normal_inspection_record
):
    target = (timezone.now().date() - timedelta(days=1)).isoformat()
    response = observer_client.get(f'/api/snapshots/rollback/?date={target}')
    assert response.status_code == 200
    data = response.data
    assert 'historical_date' in data
    assert 'current_date' in data
    assert 'historical_snapshot' in data
    assert 'current_snapshot' in data
    assert 'comparison' in data
    assert data['historical_date'] == target


def test_views_observer_snapshot_history_cached_in_daily_snapshot(
    observer_client, normal_inspection_record
):
    target_date = timezone.now().date() - timedelta(days=5)
    observer_client.get(f'/api/snapshots/daily/?date={target_date.isoformat()}')
    assert DailySnapshot.objects.filter(
        snapshot_date=target_date,
        monitoring_point_filter_key='all'
    ).exists()


# ============================================================
# ReportViewSet (/api/reports/)
# ============================================================

def test_views_observer_report_daily_excel_returns_correct_content_type(
    observer_client, normal_inspection_record
):
    response = observer_client.get('/api/reports/daily/?file_format=excel')
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    cd = _decode_content_disposition(response)
    assert 'attachment' in cd
    assert '.xlsx' in cd


def test_views_observer_report_daily_pdf_returns_correct_content_type(
    observer_client, normal_inspection_record
):
    response = observer_client.get('/api/reports/daily/?file_format=pdf')
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/pdf'
    cd = _decode_content_disposition(response)
    assert 'attachment' in cd
    assert '.pdf' in cd


def test_views_observer_report_daily_invalid_format_returns_400(observer_client):
    response = observer_client.get('/api/reports/daily/?file_format=docx')
    assert response.status_code == 400
    assert 'error' in response.data


def test_views_observer_report_daily_default_is_excel(observer_client, normal_inspection_record):
    response = observer_client.get('/api/reports/daily/')
    assert response.status_code == 200
    assert 'spreadsheetml' in response['Content-Type']


def test_views_observer_report_weekly_excel_returns_200(observer_client, normal_inspection_record):
    response = observer_client.get('/api/reports/weekly/?file_format=excel')
    assert response.status_code == 200
    assert 'spreadsheetml' in response['Content-Type']
    cd = _decode_content_disposition(response)
    assert 'attachment' in cd
    assert '.xlsx' in cd


def test_views_observer_report_weekly_pdf_returns_200(observer_client, normal_inspection_record):
    response = observer_client.get('/api/reports/weekly/?file_format=pdf')
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/pdf'
    cd = _decode_content_disposition(response)
    assert 'attachment' in cd


def test_views_observer_report_available_dates_returns_list(
    observer_client, normal_inspection_record
):
    response = observer_client.get('/api/reports/available-dates/')
    assert response.status_code == 200
    data = response.data
    assert 'available_dates' in data
    assert 'count' in data
    assert 'start_date' in data
    assert 'end_date' in data
    assert isinstance(data['available_dates'], list)
    assert data['count'] >= 1


def test_views_observer_report_list_defaults_to_daily_excel(
    observer_client, normal_inspection_record
):
    response = observer_client.get('/api/reports/')
    assert response.status_code == 200
    assert 'spreadsheetml' in response['Content-Type']


# ============================================================
# DashboardView (/api/dashboard/)
# ============================================================

def test_views_observer_dashboard_accessible_by_observer(observer_client, normal_inspection_record):
    response = observer_client.get('/api/dashboard/')
    assert response.status_code == 200
    data = response.data
    assert 'today' in data
    assert 'today_snapshot' in data
    assert 'yesterday_snapshot' in data
    assert 'weekly_trend' in data
    assert 'open_incidents' in data
    assert 'high_priority_incidents' in data
    assert 'health_score_summary' in data
    assert 'health_score_trend' in data


def test_views_observer_dashboard_accessible_by_admin(admin_client, normal_inspection_record):
    response = admin_client.get('/api/dashboard/')
    assert response.status_code == 200
    assert 'today_snapshot' in response.data


def test_views_observer_dashboard_accessible_by_field_worker(field_client, normal_inspection_record):
    response = field_client.get('/api/dashboard/')
    assert response.status_code == 200
    assert 'today_snapshot' in response.data


def test_views_observer_dashboard_today_snapshot_structure(
    observer_client, normal_inspection_record
):
    response = observer_client.get('/api/dashboard/')
    snapshot = response.data['today_snapshot']
    assert 'monitoring_point_snapshots' in snapshot
    assert 'average_inspection_completion_rate' in snapshot
    assert 'total_open_incidents' in snapshot


# ============================================================
# HealthScoreViewSet (/api/health-scores/)
# ============================================================

def test_views_observer_health_score_list_returns_200(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    response = observer_client.get('/api/health-scores/')
    assert response.status_code == 200
    assert 'results' in response.data
    assert 'count' in response.data


def test_views_observer_health_score_list_filter_by_date(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    today = timezone.now().date()
    health_score_service.calculate_and_save_daily_scores(today)
    response = observer_client.get(
        f'/api/health-scores/?date={today.isoformat()}'
    )
    assert response.status_code == 200
    for record in response.data['results']:
        assert record['score_date'] == today.isoformat()


def test_views_observer_health_score_list_filter_by_date_range(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    today = timezone.now().date()
    health_score_service.calculate_and_save_daily_scores(today)
    date_from = (today - timedelta(days=7)).isoformat()
    date_to = today.isoformat()
    response = observer_client.get(
        f'/api/health-scores/?date_from={date_from}&date_to={date_to}'
    )
    assert response.status_code == 200
    assert response.data['count'] >= 1


def test_views_observer_health_score_list_filter_by_monitoring_point(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record, monitoring_point_a
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    response = observer_client.get(
        f'/api/health-scores/?monitoring_point_id={monitoring_point_a.id}'
    )
    assert response.status_code == 200
    for record in response.data['results']:
        assert record['monitoring_point_id'] == monitoring_point_a.id


def test_views_observer_health_score_list_filter_by_risk_level(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record, open_incident
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    response = observer_client.get('/api/health-scores/?risk_level=WARNING')
    assert response.status_code == 200
    for record in response.data['results']:
        assert record['risk_level'] == 'WARNING'


def test_views_observer_health_score_today_auto_calculates(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    assert not HealthScoreRecord.objects.filter(
        score_date=timezone.now().date()
    ).exists()
    response = observer_client.get('/api/health-scores/today/')
    assert response.status_code == 200
    data = response.data
    assert 'date' in data
    assert 'records' in data
    assert len(data['records']) >= 1
    assert HealthScoreRecord.objects.filter(
        score_date=timezone.now().date()
    ).exists()


def test_views_observer_health_score_daily_returns_specified_date(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    target = (timezone.now().date() - timedelta(days=3)).isoformat()
    response = observer_client.get(f'/api/health-scores/daily/?date={target}')
    assert response.status_code == 200
    assert response.data['date'] == target
    assert 'records' in response.data


def test_views_observer_health_score_daily_invalid_date_returns_400(observer_client):
    response = observer_client.get('/api/health-scores/daily/?date=bad')
    assert response.status_code == 400


def test_views_observer_health_score_details_returns_single_record(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record_id = records[0].id
    response = observer_client.get(f'/api/health-scores/{record_id}/details/')
    assert response.status_code == 200
    data = response.data
    assert data['id'] == record_id
    assert 'details' in data
    assert 'total_score' in data
    assert 'risk_level' in data
    assert 'risk_level_display' in data
    assert 'base_score' in data
    assert 'deduction' in data
    assert 'addition' in data


def test_views_observer_health_score_details_nonexistent_returns_404(observer_client):
    response = observer_client.get('/api/health-scores/99999/details/')
    assert response.status_code == 404


def test_views_observer_health_score_trend_requires_start_date(observer_client):
    response = observer_client.get('/api/health-scores/trend/')
    assert response.status_code == 400


def test_views_observer_health_score_trend_returns_data(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    today = timezone.now().date()
    start = (today - timedelta(days=2)).isoformat()
    end = today.isoformat()
    response = observer_client.get(
        f'/api/health-scores/trend/?start_date={start}&end_date={end}'
    )
    assert response.status_code == 200
    data = response.data
    assert 'start_date' in data
    assert 'end_date' in data
    assert 'trend_data' in data
    assert len(data['trend_data']) == 3


def test_views_observer_health_score_trend_start_after_end_returns_400(observer_client):
    response = observer_client.get(
        '/api/health-scores/trend/?start_date=2024-12-31&end_date=2024-01-01'
    )
    assert response.status_code == 400


def test_views_observer_health_score_weekly_trend_returns_data(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    response = observer_client.get('/api/health-scores/weekly-trend/')
    assert response.status_code == 200
    data = response.data
    assert 'trend_data' in data
    assert len(data['trend_data']) == 7


def test_views_observer_health_score_dashboard_summary(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    response = observer_client.get('/api/health-scores/dashboard-summary/')
    assert response.status_code == 200
    data = response.data
    assert 'date' in data
    assert 'total_monitoring_points' in data
    assert 'average_score' in data
    assert 'risk_distribution' in data
    assert 'top_issues' in data


def test_views_observer_health_score_recalculate_as_admin_returns_200(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    today = timezone.now().date().isoformat()
    response = admin_client.post(
        '/api/health-scores/recalculate/',
        {'date': today},
        format='json'
    )
    assert response.status_code == 200
    data = response.data
    assert data['message'] == '评分重算成功'
    assert 'records_count' in data
    assert 'records' in data
    assert data['date'] == today


def test_views_observer_health_score_recalculate_as_observer_returns_403(observer_client):
    response = observer_client.post(
        '/api/health-scores/recalculate/',
        {'date': timezone.now().date().isoformat()},
        format='json'
    )
    assert response.status_code == 403
    assert 'error' in response.data


def test_views_observer_health_score_manual_adjust_positive_as_admin(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record = records[0]
    original_score = record.total_score
    original_addition = record.addition

    response = admin_client.post(
        f'/api/health-scores/{record.id}/manual-adjust/',
        {'score_value': 5.0, 'description': '测试加分调整'},
        format='json'
    )
    assert response.status_code == 200
    data = response.data
    assert data['message'] == '评分调整成功'
    assert data['new_score'] > original_score
    assert data['new_score'] == min(100, round(original_score + 5.0, 2))

    record.refresh_from_db()
    assert record.addition == original_addition + 5.0
    assert HealthScoreDetail.objects.filter(
        score_record=record,
        source_type='manual_adjust',
        score_type='ADDITION'
    ).exists()


def test_views_observer_health_score_manual_adjust_negative_as_admin(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record = records[0]
    original_score = record.total_score
    original_deduction = record.deduction

    response = admin_client.post(
        f'/api/health-scores/{record.id}/manual-adjust/',
        {'score_value': -3.0, 'description': '测试扣分调整'},
        format='json'
    )
    assert response.status_code == 200
    data = response.data
    assert data['new_score'] < original_score
    assert data['new_score'] == max(0, round(original_score - 3.0, 2))

    record.refresh_from_db()
    assert record.deduction == original_deduction + 3.0
    assert HealthScoreDetail.objects.filter(
        score_record=record,
        source_type='manual_adjust',
        score_type='DEDUCTION'
    ).exists()


def test_views_observer_health_score_manual_adjust_description_required(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record = records[0]

    response = admin_client.post(
        f'/api/health-scores/{record.id}/manual-adjust/',
        {'score_value': 5.0},
        format='json'
    )
    assert response.status_code == 400


def test_views_observer_health_score_manual_adjust_as_observer_returns_403(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record = records[0]

    response = observer_client.post(
        f'/api/health-scores/{record.id}/manual-adjust/',
        {'score_value': 5.0, 'description': '越权操作'},
        format='json'
    )
    assert response.status_code == 403


def test_views_observer_health_score_manual_adjust_nonexistent_record_returns_404(
    admin_client
):
    response = admin_client.post(
        '/api/health-scores/99999/manual-adjust/',
        {'score_value': 5.0, 'description': '不存在的记录'},
        format='json'
    )
    assert response.status_code == 404


# ============================================================
# HealthScoreDetailViewSet (/api/health-score-details/)
# ============================================================

def test_views_observer_health_score_detail_list_returns_200(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    response = observer_client.get('/api/health-score-details/')
    assert response.status_code == 200
    assert 'results' in response.data


def test_views_observer_health_score_detail_filter_by_score_record(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record, open_incident
):
    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record_id = records[0].id
    expected_count = HealthScoreDetail.objects.filter(score_record_id=record_id).count()
    response = observer_client.get(
        f'/api/health-score-details/?score_record_id={record_id}'
    )
    assert response.status_code == 200
    assert response.data['count'] == expected_count
    assert len(response.data['results']) == expected_count


def test_views_observer_health_score_detail_filter_by_source_type(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    response = observer_client.get(
        '/api/health-score-details/?source_type=inspection_abnormal'
    )
    assert response.status_code == 200
    for detail in response.data['results']:
        assert detail['source_type'] == 'inspection_abnormal'


def test_views_observer_health_score_detail_filter_by_rectification_status(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    response = observer_client.get(
        '/api/health-score-details/?rectification_status=pending'
    )
    assert response.status_code == 200
    for detail in response.data['results']:
        assert detail['rectification_status'] == 'pending'


def test_views_observer_health_score_detail_filter_by_monitoring_point(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record, monitoring_point_a
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    response = observer_client.get(
        f'/api/health-score-details/?monitoring_point_id={monitoring_point_a.id}'
    )
    assert response.status_code == 200


def test_views_observer_health_score_detail_filter_by_date(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record
):
    from api.services import health_score_service
    today = timezone.now().date()
    health_score_service.calculate_and_save_daily_scores(today)
    response = observer_client.get(
        f'/api/health-score-details/?date={today.isoformat()}'
    )
    assert response.status_code == 200


def test_views_observer_health_score_detail_update_rectification(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    detail = HealthScoreDetail.objects.filter(
        source_type='inspection_abnormal'
    ).first()
    assert detail is not None

    response = admin_client.post(
        f'/api/health-score-details/{detail.id}/update-rectification/',
        {'rectification_status': 'rectified'},
        format='json'
    )
    assert response.status_code == 200
    data = response.data
    assert data['rectification_status'] == 'rectified'
    assert data['rectified_at'] is not None

    detail.refresh_from_db()
    assert detail.rectification_status == 'rectified'
    assert detail.rectified_at is not None


def test_views_observer_health_score_detail_update_rectification_requires_status(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record
):
    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    detail = HealthScoreDetail.objects.first()

    response = admin_client.post(
        f'/api/health-score-details/{detail.id}/update-rectification/',
        {},
        format='json'
    )
    assert response.status_code == 400
    assert 'error' in response.data


def test_views_observer_health_score_detail_update_nonexistent_returns_404(
    admin_client
):
    response = admin_client.post(
        '/api/health-score-details/99999/update-rectification/',
        {'rectification_status': 'rectified'},
        format='json'
    )
    assert response.status_code == 404


# ============================================================
# 权限测试 - observer 只读权限
# ============================================================

def test_views_observer_observer_can_access_all_readonly_endpoints(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    endpoints = [
        '/api/snapshots/',
        '/api/snapshots/today/',
        '/api/snapshots/weekly-trend/',
        '/api/reports/available-dates/',
        '/api/dashboard/',
        '/api/health-scores/',
        '/api/health-scores/today/',
        '/api/health-scores/weekly-trend/',
        '/api/health-scores/dashboard-summary/',
        '/api/health-score-details/',
    ]
    for endpoint in endpoints:
        response = observer_client.get(endpoint)
        assert response.status_code == 200, f'Endpoint {endpoint} returned {response.status_code}'


def test_views_observer_field_worker_cannot_export_reports(field_client):
    response = field_client.get('/api/reports/daily/?file_format=excel')
    assert response.status_code == 403


def test_views_observer_unauthenticated_returns_401(api_client):
    response = api_client.get('/api/snapshots/')
    assert response.status_code == 401


# ===========================================================================
# 跨日期快照接口测试：D-2 正常 → D-1 异常+事件 → D 处理完成
# 业务依据：[SECTION-05] 快照缓存、[SECTION-06] 趋势对比
# ===========================================================================

def _extract_mp_snapshot(response_data, mp_id):
    snaps = response_data['snapshot']['monitoring_point_snapshots']
    for s in snaps:
        if s['monitoring_point_id'] == mp_id:
            return s
    raise AssertionError(f'monitoring_point {mp_id} not found')


def test_views_observer_daily_d2_normal_returns_full_completion(
    observer_client, cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '每个监测点快照包含' in spec
    s = cross_date_scenario

    response = observer_client.get(
        f"/api/snapshots/daily/?date={s['d_minus_2'].isoformat()}"
        f"&monitoring_point_id={s['monitoring_point'].id}"
    )
    assert response.status_code == 200
    mp = _extract_mp_snapshot(response.data, s['monitoring_point'].id)

    assert mp['inspection']['completion_rate'] == 100.0
    assert mp['inspection']['abnormal_count'] == 0
    assert mp['incidents']['open_count'] == 0
    assert mp['incidents']['resolved_today_count'] == 0
    assert mp['overall_status'] == 'NORMAL'


def test_views_observer_daily_d1_abnormal_and_open_incident(
    observer_client, cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-04]')
    assert 'is_abnormal标记为True' in spec
    s = cross_date_scenario

    response = observer_client.get(
        f"/api/snapshots/daily/?date={s['d_minus_1'].isoformat()}"
        f"&monitoring_point_id={s['monitoring_point'].id}"
    )
    assert response.status_code == 200
    mp = _extract_mp_snapshot(response.data, s['monitoring_point'].id)

    assert mp['inspection']['abnormal_count'] == 1
    assert mp['incidents']['open_count'] == 1
    assert mp['incidents']['new_today_count'] == 1
    assert mp['incidents']['resolved_today_count'] == 0
    assert mp['overall_status'] == 'WARNING'


def test_views_observer_daily_d0_resolved_returns_normal(
    observer_client, cross_date_scenario
):
    s = cross_date_scenario

    response = observer_client.get(
        f"/api/snapshots/daily/?date={s['today'].isoformat()}"
        f"&monitoring_point_id={s['monitoring_point'].id}"
    )
    assert response.status_code == 200
    mp = _extract_mp_snapshot(response.data, s['monitoring_point'].id)

    assert mp['inspection']['abnormal_count'] == 0
    assert mp['incidents']['open_count'] == 0
    assert mp['incidents']['resolved_today_count'] == 1
    assert mp['overall_status'] == 'NORMAL'


def test_views_observer_daily_historical_cached_in_daily_snapshot(
    observer_client, cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-05]')
    assert '实时计算并缓存' in spec
    s = cross_date_scenario

    url = (
        f"/api/snapshots/daily/?date={s['d_minus_2'].isoformat()}"
        f"&monitoring_point_id={s['monitoring_point'].id}"
    )
    r1 = observer_client.get(url)
    assert r1.status_code == 200

    from api.models import DailySnapshot
    cached = DailySnapshot.objects.filter(
        snapshot_date=s['d_minus_2'],
        monitoring_point_filter_key=str(s['monitoring_point'].id),
    ).first()
    assert cached is not None

    cached.data['total_abnormal_count'] = 7777
    cached.save()

    r2 = observer_client.get(url)
    assert r2.data['snapshot']['total_abnormal_count'] == 7777


def test_views_observer_compare_d1_to_d0_shows_improvement(
    observer_client, cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert 'completion_rate_change' in spec
    s = cross_date_scenario

    response = observer_client.get(
        f"/api/snapshots/compare/"
        f"?date1={s['d_minus_1'].isoformat()}"
        f"&date2={s['today'].isoformat()}"
        f"&monitoring_point_id={s['monitoring_point'].id}"
    )
    assert response.status_code == 200
    data = response.data

    assert data['summary']['open_incidents_change'] == -1
    assert data['summary']['abnormal_count_change'] == -2

    mp_comp = data['monitoring_point_comparisons'][0]
    assert mp_comp['status_changed'] is True
    assert mp_comp['old_status'] == 'WARNING'
    assert mp_comp['new_status'] == 'NORMAL'


def test_views_observer_compare_missing_params_returns_400(observer_client):
    response = observer_client.get('/api/snapshots/compare/?date1=2024-01-01')
    assert response.status_code == 400


def test_views_observer_trend_across_three_days(
    observer_client, cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert 'completion_rate' in spec
    s = cross_date_scenario

    response = observer_client.get(
        f"/api/snapshots/trend/"
        f"?start_date={s['d_minus_2'].isoformat()}"
        f"&end_date={s['today'].isoformat()}"
        f"&monitoring_point_id={s['monitoring_point'].id}"
        f"&metric=abnormal_count"
    )
    assert response.status_code == 200
    data = response.data

    assert len(data['trend_data']) == 3
    values = [d['value'] for d in data['trend_data']]
    assert values == [0, 2, 0]


def test_views_observer_incident_timeline_full_lifecycle(
    observer_client, cross_date_scenario
):
    s = cross_date_scenario
    incident = s['incident']

    response = observer_client.get(
        f'/api/snapshots/incident-timeline/?incident_id={incident.id}'
    )
    assert response.status_code == 200
    data = response.data

    assert data['current_status'] == 'RESOLVED'
    event_types = [e['event_type'] for e in data['timeline']]
    assert 'CREATED' in event_types
    assert 'STATUS_CHANGED' in event_types
    assert 'RESOLVED' in event_types


def test_views_observer_incident_timeline_nonexistent_returns_404(observer_client):
    response = observer_client.get('/api/snapshots/incident-timeline/?incident_id=999999')
    assert response.status_code == 404


def test_views_observer_rollback_returns_historical_and_current(
    observer_client, cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-06]')
    assert '时间轴回滚' in spec
    s = cross_date_scenario

    response = observer_client.get(
        f"/api/snapshots/rollback/?date={s['d_minus_1'].isoformat()}"
        f"&monitoring_point_id={s['monitoring_point'].id}"
    )
    assert response.status_code == 200
    data = response.data

    assert data['historical_date'] == s['d_minus_1'].isoformat()
    assert data['current_date'] == s['today'].isoformat()

    hist_mp = _extract_mp_snapshot(
        {'snapshot': data['historical_snapshot']}, s['monitoring_point'].id
    )
    curr_mp = _extract_mp_snapshot(
        {'snapshot': data['current_snapshot']}, s['monitoring_point'].id
    )
    assert hist_mp['overall_status'] == 'WARNING'
    assert curr_mp['overall_status'] == 'NORMAL'

    assert data['comparison']['summary']['open_incidents_change'] == -1


def test_views_observer_snapshot_endpoints_observer_read_only(
    observer_client, cross_date_scenario
):
    s = cross_date_scenario
    response = observer_client.post('/api/snapshots/daily/', {}, format='json')
    assert response.status_code in (403, 405)


def test_views_observer_field_worker_cannot_access_snapshot_export(
    field_client, cross_date_scenario, spec_section
):
    spec = spec_section('[SECTION-08]')
    assert '平台配置员和质量分析员可导出' in spec
    s = cross_date_scenario

    r_excel = field_client.get('/api/reports/daily/?file_format=excel')
    assert r_excel.status_code == 403

    r_pdf = field_client.get('/api/reports/daily/?file_format=pdf')
    assert r_pdf.status_code == 403

    r_weekly = field_client.get('/api/reports/weekly/?file_format=excel')
    assert r_weekly.status_code == 403


def test_views_observer_can_export_daily_excel(
    observer_client, cross_date_scenario
):
    s = cross_date_scenario
    response = observer_client.get(
        f"/api/reports/daily/?date={s['today'].isoformat()}&file_format=excel"
    )
    assert response.status_code == 200
    assert 'spreadsheet' in response['Content-Type']


def test_views_observer_can_export_daily_pdf(
    observer_client, cross_date_scenario
):
    s = cross_date_scenario
    response = observer_client.get(
        f"/api/reports/daily/?date={s['today'].isoformat()}&file_format=pdf"
    )
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/pdf'
    assert b'%PDF' in response.content[:4]


# ===========================================================================
# 质量评分验收测试：recalculate / manual_adjust / dashboard_summary / 一致性
# 业务依据：[SECTION-07] 评分计算、[SECTION-09] 人工调整、[SECTION-10] 风险等级
# ===========================================================================

def test_views_observer_recalculate_with_monitoring_point_id(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-09]')
    assert '单个监测点' in spec
    today = timezone.now().date().isoformat()
    response = admin_client.post(
        '/api/health-scores/recalculate/',
        {'date': today, 'monitoring_point_id': monitoring_point_a.id},
        format='json',
    )
    assert response.status_code == 200
    assert response.data['records_count'] == 1
    assert response.data['records'][0]['monitoring_point_id'] == monitoring_point_a.id


def test_views_observer_recalculate_as_field_worker_returns_403(field_client):
    response = field_client.post(
        '/api/health-scores/recalculate/',
        {'date': timezone.now().date().isoformat()},
        format='json',
    )
    assert response.status_code == 403


def test_views_observer_manual_adjust_updates_risk_level(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-09]')
    assert '重新判定风险等级' in spec

    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record = records[0]
    original_risk = record.risk_level

    response = admin_client.post(
        f'/api/health-scores/{record.id}/manual-adjust/',
        {'score_value': -50.0, 'description': '严重质量问题扣分'},
        format='json',
    )
    assert response.status_code == 200
    assert response.data['new_score'] < record.total_score
    assert response.data['risk_level'] != original_risk or response.data['new_score'] < 40

    record.refresh_from_db()
    assert record.details.filter(source_type='manual_adjust').exists()


def test_views_observer_manual_adjust_as_field_worker_returns_403(
    field_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record = records[0]

    response = field_client.post(
        f'/api/health-scores/{record.id}/manual-adjust/',
        {'score_value': 5.0, 'description': '越权操作'},
        format='json',
    )
    assert response.status_code == 403


def test_views_observer_manual_adjust_as_observer_returns_403(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record
):
    from api.services import health_score_service
    records = health_score_service.calculate_and_save_daily_scores(timezone.now().date())
    record = records[0]

    response = observer_client.post(
        f'/api/health-scores/{record.id}/manual-adjust/',
        {'score_value': 5.0, 'description': '越权'},
        format='json',
    )
    assert response.status_code == 403


def test_views_observer_dashboard_summary_consistent_with_score_records(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert '仪表板汇总' in spec
    assert 'top_issues' in spec

    response = observer_client.get('/api/health-scores/dashboard-summary/')
    assert response.status_code == 200
    data = response.data

    assert data['total_monitoring_points'] >= 1
    assert 'average_score' in data
    assert 'risk_distribution' in data
    assert 'top_issues' in data
    assert len(data['top_issues']) <= 5

    list_resp = observer_client.get('/api/health-scores/today/')
    assert list_resp.status_code == 200
    records = list_resp.data['records']
    assert len(records) >= 1

    rec = records[0]
    detail_resp = observer_client.get(f"/api/health-scores/{rec['id']}/details/")
    assert detail_resp.status_code == 200
    assert detail_resp.data['risk_level'] == rec['risk_level']
    assert detail_resp.data['total_score'] == rec['total_score']


def test_views_observer_dashboard_summary_with_date_param(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items
):
    today = timezone.now().date().isoformat()
    response = observer_client.get(f'/api/health-scores/dashboard-summary/?date={today}')
    assert response.status_code == 200
    assert response.data['date'] == today


def test_views_observer_today_health_score_in_monitoring_point_serializer(
    admin_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, normal_inspection_record, monitoring_point_a, spec_section
):
    spec = spec_section('[SECTION-10]')
    assert 'today_health_score' in spec
    assert 'risk_level_display' in spec

    from api.services import health_score_service
    health_score_service.calculate_and_save_daily_scores(timezone.now().date())

    response = admin_client.get(f'/api/monitoring-points/{monitoring_point_a.id}/')
    assert response.status_code == 200
    score = response.data['today_health_score']
    assert score is not None
    assert 'total_score' in score
    assert 'risk_level' in score
    assert 'risk_level_display' in score
    assert 'deduction' in score
    assert 'addition' in score

    risk_levels = ['EXCELLENT', 'GOOD', 'NORMAL', 'WARNING', 'DANGER']
    assert score['risk_level'] in risk_levels


def test_views_observer_risk_level_consistent_across_list_detail_dashboard(
    observer_client, health_score_configs, health_score_risk_thresholds,
    score_inspection_items, abnormal_inspection_record, open_incident, monitoring_point_a
):
    today = timezone.now().date().isoformat()

    list_resp = observer_client.get(f'/api/health-scores/daily/?date={today}')
    assert list_resp.status_code == 200
    list_records = list_resp.data['records']
    assert len(list_records) >= 1
    list_rec = list_records[0]

    detail_resp = observer_client.get(f"/api/health-scores/{list_rec['id']}/details/")
    assert detail_resp.status_code == 200
    assert detail_resp.data['risk_level'] == list_rec['risk_level']
    assert detail_resp.data['total_score'] == list_rec['total_score']

    dash_resp = observer_client.get('/api/health-scores/dashboard-summary/')
    assert dash_resp.status_code == 200
    top_issue = dash_resp.data['top_issues'][0]
    assert top_issue['risk_level'] == list_rec['risk_level']
    assert top_issue['score'] == list_rec['total_score']
