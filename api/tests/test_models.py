"""
api/models.py 测试
覆盖 User / MonitoringPoint / InspectionItem / InspectionRecord / InspectionItemValue
以及评分相关模型的核心字段与方法。
"""
from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from django.db import IntegrityError

from api.models import (
    User, MonitoringPoint, InspectionItem, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident, IncidentUpdate,
    DailySnapshot, HealthScoreConfig, HealthScoreInspectionItem,
    HealthScoreRiskThreshold, HealthScoreRecord, HealthScoreDetail,
)
from api.tests.business_spec import BUSINESS_SPEC_TEXT, get_business_spec_section


class ModelsUserTests(TestCase):
    """用户模型测试。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username='admin_user', password='Admin@12345',
            real_name='平台管理员', role=User.Role.ADMIN, is_staff=True,
        )
        cls.field = User.objects.create_user(
            username='field_user', password='Field@12345',
            real_name='现场采集员', role=User.Role.FIELD_WORKER,
        )
        cls.observer = User.objects.create_user(
            username='observer_user', password='Observer@12345',
            real_name='质量分析员', role=User.Role.OBSERVER,
        )

    def test_models_user_roles_match_business_spec(self):
        section = get_business_spec_section('三级角色权限体系')
        self.assertIn('平台配置员', section)
        self.assertIn('数据采集员', section)
        self.assertIn('质量分析员', section)
        self.assertEqual(self.admin.role, User.Role.ADMIN)
        self.assertEqual(self.field.role, User.Role.FIELD_WORKER)
        self.assertEqual(self.observer.role, User.Role.OBSERVER)

    def test_models_user_str_and_role_display(self):
        self.assertEqual(str(self.admin), '平台管理员 (平台配置员)')
        self.assertEqual(str(self.field), '现场采集员 (数据采集员)')
        self.assertEqual(str(self.observer), '质量分析员 (质量分析员)')

    def test_models_user_create_superuser_sets_admin_role(self):
        su = User.objects.create_superuser(username='root', password='Root@12345', real_name='Root')
        self.assertEqual(su.role, User.Role.ADMIN)
        self.assertTrue(su.is_staff)
        self.assertTrue(su.is_superuser)

    def test_models_user_username_required(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(username='', password='x')

    def test_models_user_username_unique(self):
        with self.assertRaises(IntegrityError):
            User.objects.create_user(username='admin_user', password='X@12345', real_name='Dup')


class ModelsMonitoringPointTests(TestCase):
    """监测点模型测试，验收基准数据 monitoring_point_A。"""

    @classmethod
    def setUpTestData(cls):
        cls.mp = MonitoringPoint.objects.create(
            code='MP-AIR-001', name='一号气体站', data_domain='气体站',
            capacity=10, current_count=7, is_active=True,
        )

    def test_models_monitoring_point_baseline_matches_spec(self):
        section = get_business_spec_section('monitoring_point_A')
        self.assertIn('MP-AIR-001', section)
        self.assertIn('气体站', section)
        self.assertIn('capacity=10', section)
        self.assertIn('current_count=7', section)

        self.assertEqual(self.mp.code, 'MP-AIR-001')
        self.assertEqual(self.mp.data_domain, '气体站')
        self.assertEqual(self.mp.capacity, 10)
        self.assertEqual(self.mp.current_count, 7)
        self.assertTrue(self.mp.is_active)

    def test_models_monitoring_point_str(self):
        self.assertEqual(str(self.mp), 'MP-AIR-001 - 一号气体站')

    def test_models_monitoring_point_code_unique(self):
        with self.assertRaises(IntegrityError):
            MonitoringPoint.objects.create(
                code='MP-AIR-001', name='Dup', data_domain='气体站',
            )


class ModelsInspectionItemTests(TestCase):
    """传感指标模型测试：NUMERIC 与 CHOICE 两类指标。"""

    @classmethod
    def setUpTestData(cls):
        cls.temp = InspectionItem.objects.create(
            code='TEMP', name='温度', value_type=InspectionItem.ValueType.NUMERIC,
            unit=InspectionItem.Unit.CELSIUS, min_value=18, max_value=30,
        )
        cls.status = InspectionItem.objects.create(
            code='STATUS', name='设备状态', value_type=InspectionItem.ValueType.CHOICE,
            choice_options=['ONLINE', 'OFFLINE'],
        )

    def test_models_inspection_item_baseline_matches_spec(self):
        section = get_business_spec_section('item_temperature')
        self.assertIn('TEMP', section)
        self.assertIn('NUMERIC', section)
        self.assertIn('min_value=18', section)
        self.assertIn('max_value=30', section)

        self.assertEqual(self.temp.value_type, InspectionItem.ValueType.NUMERIC)
        self.assertEqual(self.temp.min_value, 18)
        self.assertEqual(self.temp.max_value, 30)
        self.assertEqual(self.status.value_type, InspectionItem.ValueType.CHOICE)
        self.assertEqual(self.status.choice_options, ['ONLINE', 'OFFLINE'])

    def test_models_is_value_normal_numeric_boundaries(self):
        section = get_business_spec_section('等于边界值视为正常')
        self.assertIn('18.0', section)
        self.assertIn('30.0', section)
        self.assertTrue(self.temp.is_value_normal(18))
        self.assertTrue(self.temp.is_value_normal(30))
        self.assertTrue(self.temp.is_value_normal(25))
        self.assertFalse(self.temp.is_value_normal(17.9))
        self.assertFalse(self.temp.is_value_normal(30.1))

    def test_models_is_value_normal_non_numeric_always_true(self):
        self.assertTrue(self.status.is_value_normal('ONLINE'))
        self.assertTrue(self.status.is_value_normal(None))

    def test_models_is_value_normal_none_for_numeric_is_abnormal(self):
        self.assertFalse(self.temp.is_value_normal(None))

    def test_models_inspection_item_str_and_unit_display(self):
        self.assertIn('TEMP', str(self.temp))
        self.assertIn('摄氏度', str(self.temp))
        custom = InspectionItem.objects.create(
            code='CUSTOM1', name='自定义', value_type='NUMERIC',
            unit='CUSTOM', custom_unit='ppmX',
        )
        self.assertIn('ppmX', str(custom))


class ModelsInspectionRecordTests(TestCase):
    """采样记录与指标值模型测试。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username='field_user', password='Field@12345',
            real_name='现场', role=User.Role.FIELD_WORKER,
        )
        cls.mp = MonitoringPoint.objects.create(
            code='MP-AIR-001', name='一号气体站', data_domain='气体站',
            capacity=10, current_count=7,
        )
        cls.temp = InspectionItem.objects.create(
            code='TEMP', name='温度', value_type='NUMERIC',
            min_value=18, max_value=30,
        )
        cls.status_item = InspectionItem.objects.create(
            code='STATUS', name='设备状态', value_type='CHOICE',
            choice_options=['ONLINE', 'OFFLINE'],
        )

    def _create_record(self, temp_value, status_text='ONLINE'):
        record = InspectionRecord.objects.create(
            monitoring_point=self.mp, inspector=self.user,
            inspection_time=timezone.now(), remarks='',
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=self.temp,
            numeric_value=temp_value,
            is_abnormal=not self.temp.is_value_normal(temp_value),
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=self.status_item,
            text_value=status_text, is_abnormal=False,
        )
        return record

    def test_models_record_str_contains_code_and_time(self):
        record = self._create_record(25)
        self.assertIn('MP-AIR-001', str(record))

    def test_models_item_value_display_value_per_type(self):
        record = self._create_record(25, 'ONLINE')
        values = {v.inspection_item.code: v for v in record.item_values.all()}
        self.assertEqual(values['TEMP'].get_display_value(), '25.0')
        self.assertEqual(values['STATUS'].get_display_value(), 'ONLINE')

        bool_item = InspectionItem.objects.create(
            code='BOOL', name='布尔', value_type='BOOLEAN',
        )
        bool_val = InspectionItemValue.objects.create(
            record=record, inspection_item=bool_item, boolean_value=True,
        )
        self.assertEqual(bool_val.get_display_value(), '是')

    def test_models_record_related_names(self):
        record = self._create_record(35)
        self.assertEqual(self.mp.inspection_records.count(), 1)
        abnormal = record.item_values.filter(is_abnormal=True)
        self.assertEqual(abnormal.count(), 1)
        self.assertEqual(abnormal.first().inspection_item.code, 'TEMP')


class ModelsOtherRecordsTests(TestCase):
    """校准、维护、异常及更新记录模型测试。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username='field_user', password='Field@12345',
            real_name='现场', role=User.Role.FIELD_WORKER,
        )
        cls.mp = MonitoringPoint.objects.create(
            code='MP-AIR-001', name='一号气体站', data_domain='气体站',
            capacity=10, current_count=7,
        )

    def test_models_calibration_record_str(self):
        rec = CalibrationRecord.objects.create(
            monitoring_point=self.mp, calibrator=self.user,
            calibration_medium='标准气体', calibration_amount=2.5,
        )
        self.assertIn('MP-AIR-001', str(rec))
        self.assertIn('标准气体', str(rec))

    def test_models_maintenance_record_str(self):
        rec = MaintenanceRecord.objects.create(
            monitoring_point=self.mp, maintainer=self.user,
            maintenance_type='DEEP_CLEAN', duration_minutes=45,
        )
        self.assertIn('MP-AIR-001', str(rec))
        self.assertEqual(rec.get_maintenance_type_display(), '深度维护')

    def test_models_incident_and_update_str(self):
        incident = Incident.objects.create(
            monitoring_point=self.mp, reporter=self.user,
            title='温度超限', description='连续高温',
            severity='HIGH', status='OPEN',
        )
        self.assertIn('高', str(incident))
        self.assertIn('温度超限', str(incident))

        update = IncidentUpdate.objects.create(
            incident=incident, operator=self.user,
            old_status='OPEN', new_status='IN_PROGRESS', comment='处理中',
        )
        self.assertIn('OPEN', str(update))
        self.assertIn('IN_PROGRESS', str(update))


class ModelsSnapshotAndScoreTests(TestCase):
    """快照、评分配置、评分记录与明细模型测试。"""

    @classmethod
    def setUpTestData(cls):
        cls.mp = MonitoringPoint.objects.create(
            code='MP-AIR-001', name='一号气体站', data_domain='气体站',
            capacity=10, current_count=7,
        )
        cls.item = InspectionItem.objects.create(
            code='TEMP', name='温度', value_type='NUMERIC',
            min_value=18, max_value=30,
        )
        cls.today = timezone.now().date()

    def test_models_daily_snapshot_unique_constraint(self):
        DailySnapshot.objects.create(
            snapshot_date=self.yesterday_date(),
            monitoring_point_filter_key='all',
            data={'k': 'v'},
        )
        with self.assertRaises(IntegrityError):
            DailySnapshot.objects.create(
                snapshot_date=self.yesterday_date(),
                monitoring_point_filter_key='all',
                data={'k': 'v2'},
            )

    def yesterday_date(self):
        return self.today - timedelta(days=1)

    def test_models_health_score_config_defaults(self):
        section = get_business_spec_section('inspection_abnormal')
        self.assertIn('权重 30%', section)
        cfg = HealthScoreConfig.objects.create(
            dimension_key='inspection_abnormal', weight=30, sort_order=1,
        )
        self.assertIn('采样异常数量', str(cfg))
        self.assertEqual(cfg.weight, 30)

    def test_models_health_score_risk_threshold_str(self):
        t = HealthScoreRiskThreshold.objects.create(
            risk_level='WARNING', min_score=40, max_score=60, color='#FF9100',
        )
        self.assertIn('警告', str(t))
        self.assertIn('40', str(t))

    def test_models_health_score_record_and_detail(self):
        section = get_business_spec_section('EXCELLENT 优秀')
        self.assertIn('EXCELLENT', section)
        self.assertIn('DANGER', section)

        record = HealthScoreRecord.objects.create(
            score_date=self.today, monitoring_point=self.mp,
            total_score=88.5, base_score=100, deduction=11.5, addition=0,
            risk_level='GOOD',
        )
        self.assertIn('MP-AIR-001', str(record))
        self.assertEqual(record.get_risk_level_display_cn(), '良好')

        detail = HealthScoreDetail.objects.create(
            score_record=record, score_type='DEDUCTION',
            source_type='inspection_abnormal', score_value=5.0,
            description='温度异常',
        )
        self.assertIn('扣分', str(detail))
        self.assertEqual(record.details.count(), 1)

    def test_models_health_score_inspection_item_str(self):
        cfg = HealthScoreInspectionItem.objects.create(
            inspection_item=self.item, penalty_per_abnormal=5.0,
        )
        self.assertIn('温度', str(cfg))
        self.assertIn('5.0', str(cfg))
