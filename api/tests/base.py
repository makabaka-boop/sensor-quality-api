"""
测试基类 - 统一提供三类用户、监测点、传感指标夹具与通用工具

夹具规范（与 fixtures.BUSINESS_SPEC_TEXT 开头段一致）：
  admin_user    平台配置员 ADMIN
  field_user    数据采集员 FIELD_WORKER
  observer_user 质量分析员 OBSERVER
  monitoring_point_A  code="MP-AIR-001", data_domain="气体站", capacity=10, current_count=7
  item_temperature    code="TEMP",   value_type="NUMERIC", min_value=18, max_value=30
  item_status         code="STATUS", value_type="CHOICE",  choice_options=["ONLINE","OFFLINE"]
"""
from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from api.models import (
    MonitoringPoint, InspectionItem, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident,
)
from .fixtures import get_business_rule, get_spec_section, get_spec_text

User = get_user_model()


class BaseSensorQualityTestCase(TestCase):
    """所有测试用例的统一基类"""

    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_user(
            username='admin_user', password='Admin@123',
            real_name='平台配置员甲', role=User.Role.ADMIN,
        )
        cls.field_user = User.objects.create_user(
            username='field_user', password='Field@123',
            real_name='数据采集员乙', role=User.Role.FIELD_WORKER,
        )
        cls.observer_user = User.objects.create_user(
            username='observer_user', password='Observer@123',
            real_name='质量分析员丙', role=User.Role.OBSERVER,
        )
        cls.monitoring_point_A = MonitoringPoint.objects.create(
            code='MP-AIR-001', name='气体监测点A', data_domain='气体站',
            capacity=10, current_count=7, is_active=True,
        )
        cls.item_temperature = InspectionItem.objects.create(
            code='TEMP', name='温度', value_type=InspectionItem.ValueType.NUMERIC,
            min_value=18, max_value=30, sort_order=1, is_active=True,
        )
        cls.item_status = InspectionItem.objects.create(
            code='STATUS', name='在线状态', value_type=InspectionItem.ValueType.CHOICE,
            choice_options=['ONLINE', 'OFFLINE'], sort_order=2, is_active=True,
        )

    # ---------- 认证客户端 ----------
    def auth_client(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def as_admin(self):
        return self.auth_client(self.admin_user)

    def as_field(self):
        return self.auth_client(self.field_user)

    def as_observer(self):
        return self.auth_client(self.observer_user)

    # ---------- 业务说明文本取数 ----------
    def spec_rule(self, keyword, position=None):
        """从业务说明文本指定位置取一条规则作为断言依据"""
        return get_business_rule(keyword, position)

    def spec_section(self, position):
        return get_spec_section(position)

    def spec_text(self):
        return get_spec_text()

    # ---------- 响应解包 ----------
    def get_results(self, response):
        """兼容分页与非分页列表响应，返回结果列表"""
        data = response.data
        if isinstance(data, dict) and 'results' in data:
            return data['results']
        return data

    # ---------- 业务数据构造 ----------
    def aware_dt(self, target_date, hour=10):
        return timezone.make_aware(datetime.combine(target_date, datetime.min.time())) + timedelta(hours=hour)

    def create_inspection(self, when=None, temp_value=25, status_text='ONLINE',
                          include_status=True, monitoring_point=None):
        """创建一条采样记录及指标值，is_abnormal 按指标规则计算"""
        monitoring_point = monitoring_point or self.monitoring_point_A
        when = when or timezone.now()
        record = InspectionRecord.objects.create(
            monitoring_point=monitoring_point, inspector=self.field_user,
            inspection_time=when,
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=self.item_temperature,
            numeric_value=temp_value,
            is_abnormal=not self.item_temperature.is_value_normal(temp_value),
        )
        if include_status:
            InspectionItemValue.objects.create(
                record=record, inspection_item=self.item_status,
                text_value=status_text, is_abnormal=False,
            )
        return record

    def create_calibration(self, when=None, monitoring_point=None):
        return CalibrationRecord.objects.create(
            monitoring_point=monitoring_point or self.monitoring_point_A,
            calibrator=self.field_user, calibration_medium='标准校准液',
            calibration_amount=100.0, calibration_time=when or timezone.now(),
        )

    def create_maintenance(self, when=None, monitoring_point=None):
        return MaintenanceRecord.objects.create(
            monitoring_point=monitoring_point or self.monitoring_point_A,
            maintainer=self.field_user,
            maintenance_type=MaintenanceRecord.MaintenanceType.DAILY,
            duration_minutes=30, maintenance_time=when or timezone.now(),
        )

    def create_incident(self, when=None, severity=Incident.Severity.MEDIUM, title='传感器漂移'):
        return Incident.objects.create(
            monitoring_point=self.monitoring_point_A, reporter=self.field_user,
            title=title, description='验收测试事件', severity=severity,
            incident_time=when or timezone.now(),
        )

    def create_clean_day(self, when=None):
        """构造一个无异常满分日：正常采样（全部指标）+ 2 次校准 + 1 次维护"""
        self.create_inspection(when=when, temp_value=25)
        self.create_calibration(when=when)
        self.create_calibration(when=when)
        self.create_maintenance(when=when)
