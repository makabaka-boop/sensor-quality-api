"""api/models.py 模型层测试。

业务依据来自《业务说明》head/middle 段：
- 角色定义与监测点、传感指标配置（head）
- 采样异常数值型/选择型判定口径（middle）
"""
from api.models import (
    InspectionItem, InspectionRecord, InspectionItemValue, MonitoringPoint,
)
from api.tests.base import ServiceTestCase, User
from api.tests.business_spec import spec_rule


class ModelsUserRoleTest(ServiceTestCase):
    """用户与角色模型。业务依据：head 段角色权限定义。"""

    def test_models_three_roles_are_distinct(self):
        # 业务依据：head 段声明三类角色
        spec_rule('角色-平台配置员', position='head')
        spec_rule('角色-数据采集员', position='head')
        spec_rule('角色-质量分析员', position='head')
        self.assertEqual(self.admin_user.role, User.Role.ADMIN)
        self.assertEqual(self.field_user.role, User.Role.FIELD_WORKER)
        self.assertEqual(self.observer_user.role, User.Role.OBSERVER)

    def test_models_user_password_is_hashed_and_checkable(self):
        self.assertTrue(self.admin_user.check_password('pass12345'))
        self.assertNotEqual(self.admin_user.password, 'pass12345')


class ModelsConfigFixtureTest(ServiceTestCase):
    """监测点与传感指标配置。业务依据：head 段配置接口约定。"""

    def test_models_monitoring_point_fixture_matches_spec_fields(self):
        # 业务依据：head 段监测点具备 code/data_domain/capacity/current_count
        spec_rule('配置接口-监测点', position='head')
        mp = MonitoringPoint.objects.get(code='MP-AIR-001')
        self.assertEqual(mp.data_domain, '气体站')
        self.assertEqual(mp.capacity, 10)
        self.assertEqual(mp.current_count, 7)

    def test_models_monitoring_point_code_is_unique(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MonitoringPoint.objects.create(
                    code='MP-AIR-001', name='重复站', data_domain='气体站',
                )

    def test_models_inspection_item_numeric_bounds_configured(self):
        # 业务依据：head 段数值型通过 min_value/max_value 界定合格区间
        spec_rule('数值型 NUMERIC', position='head')
        self.assertEqual(self.item_temperature.value_type, InspectionItem.ValueType.NUMERIC)
        self.assertEqual(self.item_temperature.min_value, 18)
        self.assertEqual(self.item_temperature.max_value, 30)

    def test_models_inspection_item_choice_options_configured(self):
        # 业务依据：head 段选择型通过 choice_options 约束可选值
        spec_rule('选择型 CHOICE', position='head')
        self.assertEqual(self.item_status.value_type, InspectionItem.ValueType.CHOICE)
        self.assertEqual(self.item_status.choice_options, ['ONLINE', 'OFFLINE'])


class ModelsIsValueNormalTest(ServiceTestCase):
    """InspectionItem.is_value_normal 数值越界判定。

    业务依据：middle 段【采样异常-数值型】温度正常区间 18~30，
    边界视为正常，越界与缺失视为异常。
    """

    def setUp(self):
        # 每个断言都以业务说明中段为依据
        self.rule = spec_rule('采样异常-数值型', position='middle')
        # 温度区间口径写在紧随其后的示例行，单独定位以确认 18~30 区间
        self.assertIn('18 到 30', spec_rule('正常区间为 18 到 30', position='middle'))

    def test_models_is_value_normal_within_range_returns_true(self):
        self.assertTrue(self.item_temperature.is_value_normal(25))

    def test_models_is_value_normal_lower_boundary_returns_true(self):
        self.assertTrue(self.item_temperature.is_value_normal(18))

    def test_models_is_value_normal_upper_boundary_returns_true(self):
        self.assertTrue(self.item_temperature.is_value_normal(30))

    def test_models_is_value_normal_below_min_returns_false(self):
        self.assertFalse(self.item_temperature.is_value_normal(17.9))

    def test_models_is_value_normal_above_max_returns_false(self):
        self.assertFalse(self.item_temperature.is_value_normal(30.1))

    def test_models_is_value_normal_none_returns_false(self):
        self.assertFalse(self.item_temperature.is_value_normal(None))

    def test_models_is_value_normal_choice_type_always_true(self):
        # 业务依据：middle 段【采样异常-选择型】选择型不参与数值越界判定
        spec_rule('采样异常-选择型', position='middle')
        self.assertTrue(self.item_status.is_value_normal('ONLINE'))
        self.assertTrue(self.item_status.is_value_normal('OFFLINE'))
        self.assertTrue(self.item_status.is_value_normal(None))


class ModelsInspectionValueDisplayTest(ServiceTestCase):
    """采样值落库与显示。业务依据：middle 段【采样异常-标记落库】。"""

    def _make_record(self):
        return InspectionRecord.objects.create(
            monitoring_point=self.monitoring_point_A, inspector=self.field_user,
        )

    def test_models_numeric_value_display_returns_number_string(self):
        record = self._make_record()
        value = InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_temperature, numeric_value=25,
        )
        self.assertEqual(value.get_display_value(), '25')

    def test_models_choice_value_display_returns_text(self):
        record = self._make_record()
        value = InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_status, text_value='ONLINE',
        )
        self.assertEqual(value.get_display_value(), 'ONLINE')

    def test_models_item_value_default_is_abnormal_false(self):
        # 业务依据：middle 段 is_abnormal 字段落库
        spec_rule('采样异常-标记落库', position='middle')
        record = self._make_record()
        value = InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_temperature, numeric_value=25,
        )
        self.assertFalse(value.is_abnormal)
