"""
平台配置员接口测试
测试 api/views_admin.py 中的所有 ViewSet
业务依据来源于 api/tests/business_spec.py
"""
from api.models import (
    User, MonitoringPoint, InspectionItem,
    HealthScoreConfig, HealthScoreInspectionItem, HealthScoreRiskThreshold
)


# ============================================================
# 业务规格整体断言
# ============================================================

def test_views_admin_business_spec_contains_all_sections(business_spec):
    assert '[SECTION-01]' in business_spec
    assert '[SECTION-02]' in business_spec
    assert '[SECTION-03]' in business_spec
    assert '平台配置员' in business_spec
    assert '监测点' in business_spec
    assert '传感指标' in business_spec


def test_views_admin_business_spec_three_roles(business_spec):
    assert 'ADMIN' in business_spec
    assert 'FIELD_WORKER' in business_spec
    assert 'OBSERVER' in business_spec


# ============================================================
# [SECTION-01] 角色权限体系 - 业务规格断言
# ============================================================

def test_views_admin_section01_admin_has_full_config_permission(spec_section):
    section = spec_section('[SECTION-01]')
    assert '平台配置员' in section
    assert 'ADMIN' in section
    assert '用户管理' in section
    assert '监测点CRUD' in section
    assert '传感指标CRUD' in section


def test_views_admin_section01_field_worker_cannot_access_config(spec_section):
    section = spec_section('[SECTION-01]')
    assert '数据采集员' in section
    assert 'FIELD_WORKER' in section
    assert '不能访问系统配置接口' in section


def test_views_admin_section01_observer_is_readonly(spec_section):
    section = spec_section('[SECTION-01]')
    assert '质量分析员' in section
    assert 'OBSERVER' in section
    assert '只读权限' in section
    assert '不能修改系统配置' in section


# ============================================================
# UserViewSet (/api/users/)
# ============================================================

def test_views_admin_user_list_as_admin_returns_200(admin_client):
    response = admin_client.get('/api/users/')
    assert response.status_code == 200


def test_views_admin_user_list_as_field_worker_returns_403(field_client):
    response = field_client.get('/api/users/')
    assert response.status_code == 403


def test_views_admin_user_list_as_observer_returns_403(observer_client):
    response = observer_client.get('/api/users/')
    assert response.status_code == 403


def test_views_admin_user_create_as_admin_returns_201(admin_client):
    data = {
        'username': 'new_observer',
        'password': 'pass123456',
        'real_name': '新分析员',
        'role': 'OBSERVER',
        'phone': '13900000010'
    }
    response = admin_client.post('/api/users/', data, format='json')
    assert response.status_code == 201
    assert response.data['username'] == 'new_observer'
    assert response.data['role'] == 'OBSERVER'
    assert response.data['real_name'] == '新分析员'
    assert User.objects.filter(username='new_observer').exists()


def test_views_admin_user_create_as_field_worker_returns_403(field_client):
    data = {
        'username': 'hacker',
        'password': 'pass123456',
        'real_name': '黑客',
        'role': 'ADMIN'
    }
    response = field_client.post('/api/users/', data, format='json')
    assert response.status_code == 403


def test_views_admin_user_create_as_observer_returns_403(observer_client):
    data = {
        'username': 'hacker2',
        'password': 'pass123456',
        'real_name': '黑客2',
        'role': 'ADMIN'
    }
    response = observer_client.post('/api/users/', data, format='json')
    assert response.status_code == 403


def test_views_admin_user_update_as_admin_returns_200(admin_client):
    user = User.objects.create_user(
        username='edit_target',
        password='pass123456',
        real_name='待编辑用户',
        role='OBSERVER'
    )
    data = {'real_name': '已编辑用户', 'phone': '13900000099'}
    response = admin_client.patch(f'/api/users/{user.id}/', data, format='json')
    assert response.status_code == 200
    assert response.data['real_name'] == '已编辑用户'
    user.refresh_from_db()
    assert user.real_name == '已编辑用户'


def test_views_admin_user_update_as_observer_returns_403(observer_client, admin_user):
    data = {'real_name': '被篡改'}
    response = observer_client.patch(f'/api/users/{admin_user.id}/', data, format='json')
    assert response.status_code == 403


def test_views_admin_user_delete_as_admin_returns_204(admin_client):
    user = User.objects.create_user(
        username='delete_target',
        password='pass123456',
        real_name='待删除用户',
        role='OBSERVER'
    )
    response = admin_client.delete(f'/api/users/{user.id}/')
    assert response.status_code == 204
    assert not User.objects.filter(id=user.id).exists()


def test_views_admin_user_delete_as_field_worker_returns_403(field_client, observer_user):
    response = field_client.delete(f'/api/users/{observer_user.id}/')
    assert response.status_code == 403


def test_views_admin_user_current_as_admin_returns_user_info(admin_client, admin_user):
    response = admin_client.get('/api/users/current/')
    assert response.status_code == 200
    assert response.data['username'] == admin_user.username
    assert response.data['role'] == 'ADMIN'
    assert response.data['real_name'] == admin_user.real_name


def test_views_admin_user_current_as_observer_returns_403(observer_client):
    response = observer_client.get('/api/users/current/')
    assert response.status_code == 403


# ============================================================
# [SECTION-02] 监测点配置接口 - 业务规格断言
# ============================================================

def test_views_admin_section02_monitoring_point_code_unique(spec_section):
    section = spec_section('[SECTION-02]')
    assert 'code' in section
    assert '全局唯一' in section
    assert 'data_domain' in section


def test_views_admin_section02_admin_only_write(spec_section):
    section = spec_section('[SECTION-02]')
    assert '仅平台配置员可创建、修改、删除监测点' in section


def test_views_admin_section02_active_endpoint(spec_section):
    section = spec_section('[SECTION-02]')
    assert 'is_active=True' in section
    assert 'active' in section


# ============================================================
# MonitoringPointViewSet (/api/monitoring-points/)
# ============================================================

def test_views_admin_monitoring_point_list_as_admin_returns_200(admin_client, monitoring_point_a):
    response = admin_client.get('/api/monitoring-points/')
    assert response.status_code == 200
    assert response.data['count'] >= 1


def test_views_admin_monitoring_point_list_as_field_worker_returns_200(field_client, monitoring_point_a):
    response = field_client.get('/api/monitoring-points/')
    assert response.status_code == 200


def test_views_admin_monitoring_point_list_as_observer_returns_200(observer_client, monitoring_point_a):
    response = observer_client.get('/api/monitoring-points/')
    assert response.status_code == 200


def test_views_admin_monitoring_point_create_as_admin_returns_201(admin_client):
    data = {
        'code': 'MP-TEST-001',
        'name': '测试监测点',
        'data_domain': '气体站',
        'location': '测试位置',
        'capacity': 10,
        'current_count': 5,
        'description': '测试用监测点',
        'is_active': True
    }
    response = admin_client.post('/api/monitoring-points/', data, format='json')
    assert response.status_code == 201
    assert response.data['code'] == 'MP-TEST-001'
    assert response.data['data_domain'] == '气体站'
    assert response.data['capacity'] == 10
    assert MonitoringPoint.objects.filter(code='MP-TEST-001').exists()


def test_views_admin_monitoring_point_create_duplicate_code_returns_400(admin_client, monitoring_point_a):
    data = {
        'code': monitoring_point_a.code,
        'name': '重复编号监测点',
        'data_domain': '温湿度站'
    }
    response = admin_client.post('/api/monitoring-points/', data, format='json')
    assert response.status_code == 400


def test_views_admin_monitoring_point_create_as_field_worker_returns_403(field_client):
    data = {
        'code': 'MP-HACK-001',
        'name': '非法监测点',
        'data_domain': '气体站'
    }
    response = field_client.post('/api/monitoring-points/', data, format='json')
    assert response.status_code == 403


def test_views_admin_monitoring_point_create_as_observer_returns_403(observer_client):
    data = {
        'code': 'MP-HACK-002',
        'name': '非法监测点2',
        'data_domain': '气体站'
    }
    response = observer_client.post('/api/monitoring-points/', data, format='json')
    assert response.status_code == 403


def test_views_admin_monitoring_point_update_as_admin_returns_200(admin_client, monitoring_point_a):
    data = {'name': '更新后的监测点', 'capacity': 20}
    response = admin_client.patch(
        f'/api/monitoring-points/{monitoring_point_a.id}/', data, format='json'
    )
    assert response.status_code == 200
    assert response.data['name'] == '更新后的监测点'
    assert response.data['capacity'] == 20


def test_views_admin_monitoring_point_update_as_observer_returns_403(observer_client, monitoring_point_a):
    data = {'name': '被篡改'}
    response = observer_client.patch(
        f'/api/monitoring-points/{monitoring_point_a.id}/', data, format='json'
    )
    assert response.status_code == 403


def test_views_admin_monitoring_point_delete_as_admin_returns_204(admin_client):
    point = MonitoringPoint.objects.create(
        code='MP-DEL-001',
        name='待删除监测点',
        data_domain='视觉站'
    )
    response = admin_client.delete(f'/api/monitoring-points/{point.id}/')
    assert response.status_code == 204
    assert not MonitoringPoint.objects.filter(id=point.id).exists()


def test_views_admin_monitoring_point_delete_as_field_worker_returns_403(field_client, monitoring_point_a):
    response = field_client.delete(f'/api/monitoring-points/{monitoring_point_a.id}/')
    assert response.status_code == 403


def test_views_admin_monitoring_point_active_returns_only_active(admin_client, monitoring_point_a):
    MonitoringPoint.objects.create(
        code='MP-INACTIVE-001',
        name='已禁用监测点',
        data_domain='气体站',
        is_active=False
    )
    response = admin_client.get('/api/monitoring-points/active/')
    assert response.status_code == 200
    codes = [item['code'] for item in response.data]
    assert monitoring_point_a.code in codes
    assert 'MP-INACTIVE-001' not in codes
    for item in response.data:
        assert item['is_active'] is True


# ============================================================
# [SECTION-03] 传感指标配置接口 - 业务规格断言
# ============================================================

def test_views_admin_section03_item_code_unique(spec_section):
    section = spec_section('[SECTION-03]')
    assert 'code' in section
    assert '全局唯一' in section
    assert 'value_type' in section


def test_views_admin_section03_numeric_range(spec_section):
    section = spec_section('[SECTION-03]')
    assert 'min_value' in section
    assert 'max_value' in section


def test_views_admin_section03_batch_update_order(spec_section):
    section = spec_section('[SECTION-03]')
    assert 'batch_update_order' in section
    assert 'sort_order' in section


def test_views_admin_section03_admin_only_write(spec_section):
    section = spec_section('[SECTION-03]')
    assert '仅平台配置员可写入' in section


# ============================================================
# InspectionItemViewSet (/api/inspection-items/)
# ============================================================

def test_views_admin_inspection_item_list_as_admin_returns_200(admin_client, item_temperature):
    response = admin_client.get('/api/inspection-items/')
    assert response.status_code == 200
    assert response.data['count'] >= 1


def test_views_admin_inspection_item_list_as_observer_returns_200(observer_client, item_temperature):
    response = observer_client.get('/api/inspection-items/')
    assert response.status_code == 200


def test_views_admin_inspection_item_create_as_admin_returns_201(admin_client):
    data = {
        'code': 'HUMIDITY',
        'name': '湿度',
        'value_type': 'NUMERIC',
        'unit': '%',
        'min_value': 40.0,
        'max_value': 70.0,
        'sort_order': 3,
        'is_active': True
    }
    response = admin_client.post('/api/inspection-items/', data, format='json')
    assert response.status_code == 201
    assert response.data['code'] == 'HUMIDITY'
    assert response.data['value_type'] == 'NUMERIC'
    assert response.data['min_value'] == 40.0
    assert response.data['max_value'] == 70.0


def test_views_admin_inspection_item_create_temp_verifies_fields(admin_client):
    data = {
        'code': 'TEMP',
        'name': '温度',
        'value_type': 'NUMERIC',
        'unit': '°C',
        'min_value': 18.0,
        'max_value': 30.0,
        'sort_order': 1,
        'is_active': True
    }
    response = admin_client.post('/api/inspection-items/', data, format='json')
    assert response.status_code == 201
    assert response.data['code'] == 'TEMP'
    assert response.data['value_type'] == 'NUMERIC'
    assert response.data['min_value'] == 18.0
    assert response.data['max_value'] == 30.0


def test_views_admin_inspection_item_create_as_field_worker_returns_403(field_client):
    data = {
        'code': 'HACK_ITEM',
        'name': '非法指标',
        'value_type': 'NUMERIC'
    }
    response = field_client.post('/api/inspection-items/', data, format='json')
    assert response.status_code == 403


def test_views_admin_inspection_item_create_as_observer_returns_403(observer_client):
    data = {
        'code': 'HACK_ITEM2',
        'name': '非法指标2',
        'value_type': 'NUMERIC'
    }
    response = observer_client.post('/api/inspection-items/', data, format='json')
    assert response.status_code == 403


def test_views_admin_inspection_item_update_as_admin_returns_200(admin_client, item_temperature):
    data = {'name': '环境温度', 'max_value': 35.0}
    response = admin_client.patch(
        f'/api/inspection-items/{item_temperature.id}/', data, format='json'
    )
    assert response.status_code == 200
    assert response.data['name'] == '环境温度'
    assert response.data['max_value'] == 35.0


def test_views_admin_inspection_item_update_as_observer_returns_403(observer_client, item_temperature):
    data = {'name': '被篡改'}
    response = observer_client.patch(
        f'/api/inspection-items/{item_temperature.id}/', data, format='json'
    )
    assert response.status_code == 403


def test_views_admin_inspection_item_delete_as_admin_returns_204(admin_client):
    item = InspectionItem.objects.create(
        code='DEL_ITEM',
        name='待删除指标',
        value_type='NUMERIC'
    )
    response = admin_client.delete(f'/api/inspection-items/{item.id}/')
    assert response.status_code == 204
    assert not InspectionItem.objects.filter(id=item.id).exists()


def test_views_admin_inspection_item_delete_as_field_worker_returns_403(field_client, item_status):
    response = field_client.delete(f'/api/inspection-items/{item_status.id}/')
    assert response.status_code == 403


def test_views_admin_inspection_item_active_returns_only_active(admin_client, item_temperature):
    InspectionItem.objects.create(
        code='INACTIVE_ITEM',
        name='已禁用指标',
        value_type='NUMERIC',
        is_active=False
    )
    response = admin_client.get('/api/inspection-items/active/')
    assert response.status_code == 200
    codes = [item['code'] for item in response.data]
    assert item_temperature.code in codes
    assert 'INACTIVE_ITEM' not in codes
    for item in response.data:
        assert item['is_active'] is True


def test_views_admin_inspection_item_batch_update_order_as_admin_returns_200(
    admin_client, item_temperature, item_status
):
    data = {
        'items': [
            {'id': item_temperature.id, 'sort_order': 10},
            {'id': item_status.id, 'sort_order': 20}
        ]
    }
    response = admin_client.post(
        '/api/inspection-items/batch_update_order/', data, format='json'
    )
    assert response.status_code == 200
    item_temperature.refresh_from_db()
    item_status.refresh_from_db()
    assert item_temperature.sort_order == 10
    assert item_status.sort_order == 20


def test_views_admin_inspection_item_batch_update_order_as_observer_returns_403(
    observer_client, item_temperature
):
    data = {'items': [{'id': item_temperature.id, 'sort_order': 99}]}
    response = observer_client.post(
        '/api/inspection-items/batch_update_order/', data, format='json'
    )
    assert response.status_code == 403


def test_views_admin_inspection_item_fixture_temp_values(item_temperature):
    assert item_temperature.code == 'TEMP'
    assert item_temperature.value_type == InspectionItem.ValueType.NUMERIC
    assert item_temperature.min_value == 18.0
    assert item_temperature.max_value == 30.0


def test_views_admin_user_fixtures_have_correct_roles(admin_user, field_user, observer_user):
    assert admin_user.role == User.Role.ADMIN
    assert field_user.role == User.Role.FIELD_WORKER
    assert observer_user.role == User.Role.OBSERVER


# ============================================================
# HealthScoreConfigViewSet (/api/health-score-configs/)
# ============================================================

def test_views_admin_health_score_config_list_as_admin_returns_200(
    admin_client, health_score_configs
):
    response = admin_client.get('/api/health-score-configs/')
    assert response.status_code == 200
    assert response.data['count'] == 5


def test_views_admin_health_score_config_list_as_observer_returns_200(
    observer_client, health_score_configs
):
    response = observer_client.get('/api/health-score-configs/')
    assert response.status_code == 200


def test_views_admin_health_score_config_create_as_admin_returns_201(admin_client):
    data = {
        'dimension_key': 'inspection_abnormal',
        'weight': 30.0,
        'is_enabled': True,
        'sort_order': 1
    }
    response = admin_client.post('/api/health-score-configs/', data, format='json')
    assert response.status_code == 201
    assert response.data['dimension_key'] == 'inspection_abnormal'
    assert response.data['weight'] == 30.0


def test_views_admin_health_score_config_create_as_observer_returns_403(observer_client):
    data = {
        'dimension_key': 'capacity_ratio',
        'weight': 20.0,
        'sort_order': 10
    }
    response = observer_client.post('/api/health-score-configs/', data, format='json')
    assert response.status_code == 403


def test_views_admin_health_score_config_update_as_admin_returns_200(
    admin_client, health_score_configs
):
    config = health_score_configs[0]
    data = {'weight': 35.0, 'is_enabled': False}
    response = admin_client.patch(
        f'/api/health-score-configs/{config.id}/', data, format='json'
    )
    assert response.status_code == 200
    assert response.data['weight'] == 35.0
    assert response.data['is_enabled'] is False


def test_views_admin_health_score_config_update_as_field_worker_returns_403(
    field_client, health_score_configs
):
    config = health_score_configs[0]
    data = {'weight': 99.0}
    response = field_client.patch(
        f'/api/health-score-configs/{config.id}/', data, format='json'
    )
    assert response.status_code == 403


def test_views_admin_health_score_config_delete_as_admin_returns_204(admin_client):
    config = HealthScoreConfig.objects.create(
        dimension_key='capacity_ratio',
        weight=15.0,
        sort_order= 10
    )
    response = admin_client.delete(f'/api/health-score-configs/{config.id}/')
    assert response.status_code == 204


def test_views_admin_health_score_config_batch_update_weights_as_admin_returns_200(
    admin_client, health_score_configs
):
    config1 = health_score_configs[0]
    config2 = health_score_configs[1]
    data = {
        'configs': [
            {'id': config1.id, 'weight': 40.0, 'sort_order': 1},
            {'id': config2.id, 'weight': 20.0, 'is_enabled': False}
        ]
    }
    response = admin_client.post(
        '/api/health-score-configs/batch_update_weights/', data, format='json'
    )
    assert response.status_code == 200
    config1.refresh_from_db()
    config2.refresh_from_db()
    assert config1.weight == 40.0
    assert config2.weight == 20.0
    assert config2.is_enabled is False


def test_views_admin_health_score_config_batch_update_weights_as_observer_returns_403(
    observer_client, health_score_configs
):
    config = health_score_configs[0]
    data = {'configs': [{'id': config.id, 'weight': 99.0}]}
    response = observer_client.post(
        '/api/health-score-configs/batch_update_weights/', data, format='json'
    )
    assert response.status_code == 403


def test_views_admin_health_score_config_initialize_defaults_as_admin_returns_200(admin_client):
    HealthScoreConfig.objects.all().delete()
    HealthScoreRiskThreshold.objects.all().delete()
    response = admin_client.post('/api/health-score-configs/initialize_defaults/')
    assert response.status_code == 200
    assert HealthScoreConfig.objects.count() == 5
    assert HealthScoreRiskThreshold.objects.count() == 5


def test_views_admin_health_score_config_initialize_defaults_as_observer_returns_403(observer_client):
    response = observer_client.post('/api/health-score-configs/initialize_defaults/')
    assert response.status_code == 403


# ============================================================
# HealthScoreInspectionItemViewSet (/api/health-score-inspection-items/)
# ============================================================

def test_views_admin_score_item_list_as_admin_returns_200(admin_client, item_temperature):
    HealthScoreInspectionItem.objects.create(
        inspection_item=item_temperature,
        penalty_per_abnormal=5.0,
        is_enabled=True
    )
    response = admin_client.get('/api/health-score-inspection-items/')
    assert response.status_code == 200
    assert response.data['count'] >= 1


def test_views_admin_score_item_list_as_observer_returns_200(observer_client, item_temperature):
    HealthScoreInspectionItem.objects.create(
        inspection_item=item_temperature,
        penalty_per_abnormal=5.0,
        is_enabled=True
    )
    response = observer_client.get('/api/health-score-inspection-items/')
    assert response.status_code == 200


def test_views_admin_score_item_create_via_initialize_defaults(admin_client, item_temperature, item_status):
    HealthScoreInspectionItem.objects.all().delete()
    response = admin_client.post('/api/health-score-configs/initialize_defaults/')
    assert response.status_code == 200
    assert HealthScoreInspectionItem.objects.count() >= 2


def test_views_admin_score_item_create_as_observer_returns_403(observer_client, item_temperature):
    data = {
        'inspection_item_id': item_temperature.id,
        'penalty_per_abnormal': 5.0
    }
    response = observer_client.post(
        '/api/health-score-inspection-items/', data, format='json'
    )
    assert response.status_code == 403


def test_views_admin_score_item_update_as_admin_returns_200(admin_client, item_temperature):
    score_item = HealthScoreInspectionItem.objects.create(
        inspection_item=item_temperature,
        penalty_per_abnormal=5.0,
        is_enabled=True
    )
    data = {'penalty_per_abnormal': 8.0, 'is_enabled': False}
    response = admin_client.patch(
        f'/api/health-score-inspection-items/{score_item.id}/', data, format='json'
    )
    assert response.status_code == 200
    assert response.data['penalty_per_abnormal'] == 8.0
    assert response.data['is_enabled'] is False


def test_views_admin_score_item_delete_as_admin_returns_204(admin_client, item_status):
    score_item = HealthScoreInspectionItem.objects.create(
        inspection_item=item_status,
        penalty_per_abnormal=3.0
    )
    response = admin_client.delete(
        f'/api/health-score-inspection-items/{score_item.id}/'
    )
    assert response.status_code == 204


def test_views_admin_score_item_batch_update_as_admin_returns_200(
    admin_client, item_temperature, item_status
):
    si1 = HealthScoreInspectionItem.objects.create(
        inspection_item=item_temperature, penalty_per_abnormal=5.0, is_enabled=True
    )
    si2 = HealthScoreInspectionItem.objects.create(
        inspection_item=item_status, penalty_per_abnormal=5.0, is_enabled=True
    )
    data = {
        'items': [
            {'id': si1.id, 'penalty_per_abnormal': 10.0},
            {'id': si2.id, 'is_enabled': False}
        ]
    }
    response = admin_client.post(
        '/api/health-score-inspection-items/batch_update/', data, format='json'
    )
    assert response.status_code == 200
    si1.refresh_from_db()
    si2.refresh_from_db()
    assert si1.penalty_per_abnormal == 10.0
    assert si2.is_enabled is False


def test_views_admin_score_item_batch_update_as_field_worker_returns_403(
    field_client, item_temperature
):
    si = HealthScoreInspectionItem.objects.create(
        inspection_item=item_temperature, penalty_per_abnormal=5.0
    )
    data = {'items': [{'id': si.id, 'penalty_per_abnormal': 99.0}]}
    response = field_client.post(
        '/api/health-score-inspection-items/batch_update/', data, format='json'
    )
    assert response.status_code == 403


# ============================================================
# HealthScoreRiskThresholdViewSet (/api/health-score-risk-thresholds/)
# ============================================================

def test_views_admin_risk_threshold_list_as_admin_returns_200(
    admin_client, health_score_risk_thresholds
):
    response = admin_client.get('/api/health-score-risk-thresholds/')
    assert response.status_code == 200
    assert response.data['count'] == 5


def test_views_admin_risk_threshold_list_as_observer_returns_200(
    observer_client, health_score_risk_thresholds
):
    response = observer_client.get('/api/health-score-risk-thresholds/')
    assert response.status_code == 200


def test_views_admin_risk_threshold_create_as_admin_returns_201(admin_client):
    HealthScoreRiskThreshold.objects.all().delete()
    data = {
        'risk_level': 'WARNING',
        'min_score': 40.0,
        'max_score': 60.0,
        'color': '#FF9100',
        'description': '存在风险，需整改'
    }
    response = admin_client.post(
        '/api/health-score-risk-thresholds/', data, format='json'
    )
    assert response.status_code == 201
    assert response.data['risk_level'] == 'WARNING'
    assert response.data['min_score'] == 40.0
    assert response.data['max_score'] == 60.0


def test_views_admin_risk_threshold_create_as_observer_returns_403(observer_client):
    data = {
        'risk_level': 'DANGER',
        'min_score': 0.0,
        'max_score': 40.0,
        'color': '#FF1744'
    }
    response = observer_client.post(
        '/api/health-score-risk-thresholds/', data, format='json'
    )
    assert response.status_code == 403


def test_views_admin_risk_threshold_update_as_admin_returns_200(
    admin_client, health_score_risk_thresholds
):
    threshold = health_score_risk_thresholds[0]
    data = {'color': '#NEWCOLOR', 'description': '更新后的描述'}
    response = admin_client.patch(
        f'/api/health-score-risk-thresholds/{threshold.id}/', data, format='json'
    )
    assert response.status_code == 200
    assert response.data['description'] == '更新后的描述'


def test_views_admin_risk_threshold_update_as_field_worker_returns_403(
    field_client, health_score_risk_thresholds
):
    threshold = health_score_risk_thresholds[0]
    data = {'color': '#HACKED'}
    response = field_client.patch(
        f'/api/health-score-risk-thresholds/{threshold.id}/', data, format='json'
    )
    assert response.status_code == 403


def test_views_admin_risk_threshold_delete_as_admin_returns_204(admin_client):
    threshold = HealthScoreRiskThreshold.objects.create(
        risk_level='DANGER',
        min_score=0.0,
        max_score=40.0,
        color='#FF1744'
    )
    response = admin_client.delete(
        f'/api/health-score-risk-thresholds/{threshold.id}/'
    )
    assert response.status_code == 204
    assert not HealthScoreRiskThreshold.objects.filter(id=threshold.id).exists()


def test_views_admin_risk_threshold_delete_as_observer_returns_403(
    observer_client, health_score_risk_thresholds
):
    threshold = health_score_risk_thresholds[0]
    response = observer_client.delete(
        f'/api/health-score-risk-thresholds/{threshold.id}/'
    )
    assert response.status_code == 403


def test_views_admin_risk_threshold_fixture_values(health_score_risk_thresholds):
    levels = {t.risk_level: t for t in health_score_risk_thresholds}
    assert 'EXCELLENT' in levels
    assert levels['EXCELLENT'].min_score == 90
    assert levels['EXCELLENT'].max_score == 101
    assert levels['DANGER'].min_score == 0
    assert levels['DANGER'].max_score == 40
