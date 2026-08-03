"""
api/models.py 单元测试
命名规范：test_models_<scenario>_<expected>
业务依据统一取自 fixtures.BUSINESS_SPEC_TEXT 开头段（角色权限/配置接口）
与中段（采样异常判定规则）。
"""
import re

from django.db import IntegrityError
from django.utils import timezone

from api.models import DailySnapshot, InspectionItemValue
from .base import BaseSensorQualityTestCase


class UserModelTest(BaseSensorQualityTestCase):
    def test_models_three_role_users_match_spec_opening(self):
        # 依据：开头段“三级角色权限体系”
        self.spec_rule('三级角色权限体系', position='opening')
        self.assertEqual(self.admin_user.role, 'ADMIN')
        self.assertEqual(self.field_user.role, 'FIELD_WORKER')
        self.assertEqual(self.observer_user.role, 'OBSERVER')

    def test_models_monitoring_point_fixture_matches_spec_opening(self):
        # 依据：开头段基线监测点 MP-AIR-001 配置
        self.spec_rule('MP-AIR-001', position='opening')
        mp = self.monitoring_point_A
        self.assertEqual(mp.code, 'MP-AIR-001')
        self.assertEqual(mp.data_domain, '气体站')
        self.assertEqual(mp.capacity, 10)
        self.assertEqual(mp.current_count, 7)
        self.assertIn('MP-AIR-001', str(mp))


class InspectionItemModelTest(BaseSensorQualityTestCase):
    def _spec_bounds(self):
        """从中段规则解析温度正常范围 18~30"""
        rule = self.spec_rule('18~30', position='middle')
        low, high = re.search(r'(\d+)~(\d+)', rule).groups()
        return float(low), float(high)

    def test_models_temperature_within_spec_range_returns_normal(self):
        low, high = self._spec_bounds()
        # 依据：中段“采样值 25 判定为正常”
        self.spec_rule('采样值 25 判定为正常', position='middle')
        self.assertEqual((low, high), (18.0, 30.0))
        self.assertTrue(self.item_temperature.is_value_normal(25))

    def test_models_temperature_above_spec_range_returns_abnormal(self):
        low, high = self._spec_bounds()
        # 依据：中段“采样值 35 判定为异常”
        rule = self.spec_rule('采样值 35 判定为异常', position='middle')
        self.assertGreater(35, high)
        self.assertFalse(self.item_temperature.is_value_normal(35))
        self.assertGreaterEqual(low, 0)  # 下限存在
        self.assertIn('35', rule)

    def test_models_temperature_at_spec_boundary_returns_normal(self):
        low, high = self._spec_bounds()
        # 依据：中段“[min_value, max_value] 闭区间”
        self.spec_rule('闭区间', position='middle')
        self.assertTrue(self.item_temperature.is_value_normal(low))
        self.assertTrue(self.item_temperature.is_value_normal(high))

    def test_models_choice_item_any_value_returns_normal(self):
        # 依据：中段“选择型与文本型指标不参与数值越界判定”
        self.spec_rule('不参与数值越界判定', position='middle')
        self.assertTrue(self.item_status.is_value_normal('ONLINE'))
        self.assertTrue(self.item_status.is_value_normal(None))

    def test_models_item_value_display_matches_value_type(self):
        record = self.create_inspection(temp_value=25, status_text='ONLINE')
        values = {v.inspection_item.code: v for v in record.item_values.all()}
        self.assertEqual(values['TEMP'].get_display_value(), '25.0')
        self.assertEqual(values['STATUS'].get_display_value(), 'ONLINE')


class SamplingAbnormalModelTest(BaseSensorQualityTestCase):
    """InspectionItem.is_value_normal 高强度边界测试
    判定口径统一取自业务说明中段：TEMP 正常范围 18~30 闭区间。
    """

    def _spec_bounds(self):
        rule = self.spec_rule('18~30', position='middle')
        low, high = re.search(r'(\d+)~(\d+)', rule).groups()
        return float(low), float(high)

    def test_models_temperature_25_submission_creates_normal_value(self):
        # 依据：中段“采样值 25 判定为正常”
        self.spec_rule('采样值 25 判定为正常', position='middle')
        record = self.create_inspection(temp_value=25)
        value = InspectionItemValue.objects.get(
            record=record, inspection_item=self.item_temperature,
        )
        self.assertFalse(value.is_abnormal)
        self.assertEqual(value.numeric_value, 25)

    def test_models_temperature_17_9_below_range_marks_abnormal(self):
        # 依据：中段“超出 [min_value, max_value] 闭区间即判定采样异常”
        rule = self.spec_rule('闭区间', position='middle')
        low, _ = self._spec_bounds()
        self.assertLess(17.9, low)
        self.assertIn('is_abnormal', rule)
        record = self.create_inspection(temp_value=17.9)
        value = InspectionItemValue.objects.get(
            record=record, inspection_item=self.item_temperature,
        )
        self.assertTrue(value.is_abnormal)

    def test_models_temperature_30_1_above_range_marks_abnormal(self):
        _, high = self._spec_bounds()
        self.assertGreater(30.1, high)
        record = self.create_inspection(temp_value=30.1)
        value = InspectionItemValue.objects.get(
            record=record, inspection_item=self.item_temperature,
        )
        self.assertTrue(value.is_abnormal)

    def test_models_temperature_exact_bounds_stay_normal(self):
        low, high = self._spec_bounds()
        self.assertTrue(self.item_temperature.is_value_normal(low))
        self.assertTrue(self.item_temperature.is_value_normal(high))

    def test_models_numeric_missing_value_returns_abnormal(self):
        # 依据：中段“数值型指标缺少 numeric_value……必须校验拒绝”（模型层 None 视为异常）
        self.spec_rule('缺少 numeric_value', position='middle')
        self.assertFalse(self.item_temperature.is_value_normal(None))

    def test_models_status_choice_never_abnormal_by_value(self):
        # 依据：中段“选择型与文本型指标不参与数值越界判定”
        self.spec_rule('不参与数值越界判定', position='middle')
        for option in self.item_status.choice_options:
            self.assertTrue(self.item_status.is_value_normal(option))


class DailySnapshotModelTest(BaseSensorQualityTestCase):
    def test_models_daily_snapshot_duplicate_key_raises_integrity_error(self):
        # 依据：中段“唯一约束为 snapshot_date + monitoring_point_filter_key”
        self.spec_rule('snapshot_date + monitoring_point_filter_key', position='middle')
        today = timezone.now().date()
        DailySnapshot.objects.create(
            snapshot_date=today, monitoring_point_filter_key='all', data={'v': 1},
        )
        with self.assertRaises(IntegrityError):
            DailySnapshot.objects.create(
                snapshot_date=today, monitoring_point_filter_key='all', data={'v': 2},
            )
