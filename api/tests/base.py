"""
测试基础类：统一构建三类用户、监测点、传感指标、默认评分配置等测试数据，
并提供已认证的 APIClient 工厂。所有模块测试均继承 BaseTestCase。
"""
from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from api.models import (
    User, MonitoringPoint, InspectionItem,
    InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident,
    HealthScoreConfig, HealthScoreInspectionItem, HealthScoreRiskThreshold,
)


class BaseTestCase(TestCase):
    """所有测试用例的基础类，负责统一夹具数据。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_user(
            username='admin_user',
            password='Admin@12345',
            real_name='平台管理员',
            role=User.Role.ADMIN,
            phone='13800000001',
            is_staff=True,
        )
        cls.field_user = User.objects.create_user(
            username='field_user',
            password='Field@12345',
            real_name='现场采集员',
            role=User.Role.FIELD_WORKER,
            phone='13800000002',
        )
        cls.observer_user = User.objects.create_user(
            username='observer_user',
            password='Observer@12345',
            real_name='质量分析员',
            role=User.Role.OBSERVER,
            phone='13800000003',
        )

        cls.monitoring_point_A = MonitoringPoint.objects.create(
            code='MP-AIR-001',
            name='一号气体站',
            location='A 区气体监测站',
            data_domain='气体站',
            capacity=10,
            current_count=7,
            description='验收用监测点 A',
            is_active=True,
        )

        cls.item_temperature = InspectionItem.objects.create(
            code='TEMP',
            name='温度',
            value_type=InspectionItem.ValueType.NUMERIC,
            unit=InspectionItem.Unit.CELSIUS,
            min_value=18,
            max_value=30,
            sort_order=1,
            is_active=True,
            description='温度指标，18~30 为正常',
        )
        cls.item_status = InspectionItem.objects.create(
            code='STATUS',
            name='设备状态',
            value_type=InspectionItem.ValueType.CHOICE,
            unit=InspectionItem.Unit.NONE,
            choice_options=['ONLINE', 'OFFLINE'],
            sort_order=2,
            is_active=True,
            description='设备在线状态',
        )

        cls._create_default_health_configs()

    @classmethod
    def _create_default_health_configs(cls):
        dims = [
            ('inspection_abnormal', 30, 1),
            ('open_incidents', 25, 2),
            ('calibration_completion', 15, 3),
            ('maintenance_completion', 15, 4),
            ('capacity_ratio', 15, 5),
        ]
        for key, weight, order in dims:
            HealthScoreConfig.objects.get_or_create(
                dimension_key=key,
                defaults={'weight': weight, 'sort_order': order, 'is_enabled': True},
            )

        thresholds = [
            ('EXCELLENT', 90, 101, '#00C853', '优秀'),
            ('GOOD', 75, 90, '#64DD17', '良好'),
            ('NORMAL', 60, 75, '#FFD600', '一般'),
            ('WARNING', 40, 60, '#FF9100', '警告'),
            ('DANGER', 0, 40, '#FF1744', '危险'),
        ]
        for level, mn, mx, color, desc in thresholds:
            HealthScoreRiskThreshold.objects.get_or_create(
                risk_level=level,
                defaults={'min_score': mn, 'max_score': mx, 'color': color, 'description': desc},
            )

        for item in [cls.item_temperature, cls.item_status]:
            HealthScoreInspectionItem.objects.get_or_create(
                inspection_item=item,
                defaults={'penalty_per_abnormal': 5.0, 'is_enabled': True},
            )

    def setUp(self):
        self.api_client = APIClient()
        self.admin_client = self._auth_client(self.admin_user)
        self.field_client = self._auth_client(self.field_user)
        self.observer_client = self._auth_client(self.observer_user)
        self.today = timezone.now().date()
        self.yesterday = self.today - timedelta(days=1)

    def _auth_client(self, user):
        client = APIClient()
        refresh = RefreshToken.for_user(user)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
        return client

    def create_inspection_record(self, monitoring_point=None, inspector=None,
                                 item_values=None, inspection_time=None, remarks=''):
        """创建一条采样记录及其指标值。

        item_values: [{'item': item, 'numeric_value': 25.0}, ...]
        """
        if monitoring_point is None:
            monitoring_point = self.monitoring_point_A
        if inspector is None:
            inspector = self.field_user
        if item_values is None:
            item_values = []
        if inspection_time is None:
            inspection_time = timezone.now()

        record = InspectionRecord.objects.create(
            monitoring_point=monitoring_point,
            inspector=inspector,
            inspection_time=inspection_time,
            remarks=remarks,
        )
        for iv in item_values:
            item = iv['item']
            is_abnormal = iv.get('is_abnormal')
            kwargs = {
                'record': record,
                'inspection_item': item,
                'text_value': iv.get('text_value', ''),
            }
            if item.value_type == InspectionItem.ValueType.NUMERIC:
                kwargs['numeric_value'] = iv.get('numeric_value')
                if is_abnormal is None:
                    is_abnormal = not item.is_value_normal(iv.get('numeric_value'))
            elif item.value_type == InspectionItem.ValueType.BOOLEAN:
                kwargs['boolean_value'] = iv.get('boolean_value')
                if is_abnormal is None:
                    is_abnormal = False
            else:
                kwargs['text_value'] = iv.get('text_value', '')
                if is_abnormal is None:
                    is_abnormal = False
            kwargs['is_abnormal'] = bool(is_abnormal)
            InspectionItemValue.objects.create(**kwargs)
        return record

    def create_calibration_record(self, monitoring_point=None, calibrator=None,
                                  medium='标准气体', amount=1.5,
                                  calibration_time=None, remarks=''):
        if monitoring_point is None:
            monitoring_point = self.monitoring_point_A
        if calibrator is None:
            calibrator = self.field_user
        if calibration_time is None:
            calibration_time = timezone.now()
        return CalibrationRecord.objects.create(
            monitoring_point=monitoring_point,
            calibrator=calibrator,
            calibration_medium=medium,
            calibration_amount=amount,
            calibration_time=calibration_time,
            remarks=remarks,
        )

    def create_maintenance_record(self, monitoring_point=None, maintainer=None,
                                  mtype='DAILY', duration=30,
                                  maintenance_time=None, reagent='', remarks=''):
        if monitoring_point is None:
            monitoring_point = self.monitoring_point_A
        if maintainer is None:
            maintainer = self.field_user
        if maintenance_time is None:
            maintenance_time = timezone.now()
        return MaintenanceRecord.objects.create(
            monitoring_point=monitoring_point,
            maintainer=maintainer,
            maintenance_type=mtype,
            maintenance_time=maintenance_time,
            duration_minutes=duration,
            reagent_used=reagent,
            remarks=remarks,
        )

    def create_incident(self, monitoring_point=None, reporter=None,
                        title='测试异常', description='异常描述',
                        severity='MEDIUM', status='OPEN',
                        incident_time=None, handler=None, resolution=''):
        if monitoring_point is None:
            monitoring_point = self.monitoring_point_A
        if reporter is None:
            reporter = self.field_user
        if incident_time is None:
            incident_time = timezone.now()
        return Incident.objects.create(
            monitoring_point=monitoring_point,
            reporter=reporter,
            title=title,
            description=description,
            severity=severity,
            status=status,
            incident_time=incident_time,
            handler=handler,
            resolution=resolution,
        )
