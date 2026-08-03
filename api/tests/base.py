"""
测试基类与统一测试数据夹具。

所有测试模块共享同一套测试数据：
- 三类用户：admin_user（平台配置员）、field_user（数据采集员）、observer_user（质量分析员）
- 监测点：monitoring_point_A(code="MP-AIR-001", data_domain="气体站", capacity=10, current_count=7)
- 传感指标：
    item_temperature(code="TEMP", value_type="NUMERIC", min_value=18, max_value=30)
    item_status(code="STATUS", value_type="CHOICE", choice_options=["ONLINE","OFFLINE"])

接口字段沿用现有 serializer 命名：monitoring_point_id / item_values / is_abnormal /
risk_level / overall_status / today_health_score 等。
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from api.models import MonitoringPoint, InspectionItem
from api.tests.business_spec import spec_rule, BUSINESS_SPEC_TEXT  # noqa: F401  (re-export for convenience)

User = get_user_model()


class BaseDataMixin:
    """构造统一测试数据的混入类。"""

    @classmethod
    def create_core_fixtures(cls):
        # --- 三类用户 ---
        cls.admin_user = User.objects.create_user(
            username='admin_user', password='pass12345', real_name='平台配置员',
            role=User.Role.ADMIN, is_staff=True,
        )
        cls.field_user = User.objects.create_user(
            username='field_user', password='pass12345', real_name='数据采集员',
            role=User.Role.FIELD_WORKER,
        )
        cls.observer_user = User.objects.create_user(
            username='observer_user', password='pass12345', real_name='质量分析员',
            role=User.Role.OBSERVER,
        )

        # --- 监测点 ---
        cls.monitoring_point_A = MonitoringPoint.objects.create(
            code='MP-AIR-001', name='气体站A', data_domain='气体站',
            capacity=10, current_count=7, is_active=True,
        )

        # --- 传感指标 ---
        cls.item_temperature = InspectionItem.objects.create(
            code='TEMP', name='温度', value_type=InspectionItem.ValueType.NUMERIC,
            unit=InspectionItem.Unit.CELSIUS, min_value=18, max_value=30,
            sort_order=1, is_active=True,
        )
        cls.item_status = InspectionItem.objects.create(
            code='STATUS', name='在线状态', value_type=InspectionItem.ValueType.CHOICE,
            choice_options=['ONLINE', 'OFFLINE'], sort_order=2, is_active=True,
        )


class ServiceTestCase(BaseDataMixin, TestCase):
    """面向 models / serializers / services / export_service 的非接口测试基类。"""

    @classmethod
    def setUpTestData(cls):
        cls.create_core_fixtures()


class ApiTestCase(BaseDataMixin, APITestCase):
    """面向 views 层的接口测试基类，提供按角色鉴权的便捷方法。"""

    @classmethod
    def setUpTestData(cls):
        cls.create_core_fixtures()

    def authenticate(self, user):
        """以指定用户身份进行 JWT 鉴权。"""
        token = AccessToken.for_user(user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        return user

    def as_admin(self):
        return self.authenticate(self.admin_user)

    def as_field(self):
        return self.authenticate(self.field_user)

    def as_observer(self):
        return self.authenticate(self.observer_user)

    def logout(self):
        self.client.credentials()

    # --- 常用采样 payload 构造 ---
    def sampling_payload(self, temperature=25, status_value='ONLINE', **extra):
        """构造一条采样记录提交体，字段沿用 serializer 命名。"""
        item_values = []
        if temperature is not None or 'force_temp' in extra:
            item_values.append({
                'inspection_item_id': self.item_temperature.id,
                'numeric_value': temperature,
            })
        if status_value is not None:
            item_values.append({
                'inspection_item_id': self.item_status.id,
                'text_value': status_value,
            })
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'inspection_time': timezone.now().isoformat(),
            'item_values': item_values,
        }
        payload.update({k: v for k, v in extra.items() if k != 'force_temp'})
        return payload
