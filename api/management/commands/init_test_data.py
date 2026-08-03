"""
初始化测试数据命令
创建测试用户、监测点、传感指标和历史测试数据
"""
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.contrib.auth import get_user_model
from api.models import (
    MonitoringPoint, InspectionItem, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident
)
from datetime import datetime, timedelta
import random

User = get_user_model()


class Command(BaseCommand):
    help = '初始化测试数据'

    def handle(self, *args, **options):
        self.stdout.write('开始初始化测试数据...')

        self.create_users()
        self.create_monitoring_points()
        self.create_inspection_items()
        self.create_historical_data(days=7)

        self.stdout.write(self.style.SUCCESS('测试数据初始化完成！'))

    def create_users(self):
        """创建三级权限测试用户"""
        self.stdout.write('创建测试用户...')

        users_data = [
            {'username': 'admin', 'real_name': '系统平台配置员', 'role': 'ADMIN', 'password': 'admin123', 'is_staff': True},
            {'username': 'worker1', 'real_name': '张三', 'role': 'FIELD_WORKER', 'password': '123456'},
            {'username': 'worker2', 'real_name': '李四', 'role': 'FIELD_WORKER', 'password': '123456'},
            {'username': 'observer1', 'real_name': '王质量分析员', 'role': 'OBSERVER', 'password': '123456'},
            {'username': 'observer2', 'real_name': '赵分析员', 'role': 'OBSERVER', 'password': '123456'},
        ]

        for user_data in users_data:
            if not User.objects.filter(username=user_data['username']).exists():
                user = User.objects.create_user(
                    username=user_data['username'],
                    real_name=user_data['real_name'],
                    role=user_data['role'],
                    password=user_data['password'],
                    is_staff=user_data.get('is_staff', False)
                )
                self.stdout.write(f'  创建用户: {user.username} ({user.get_role_display()})')
            else:
                self.stdout.write(f'  用户已存在: {user_data["username"]}')

    def create_monitoring_points(self):
        """创建测试监测点"""
        self.stdout.write('创建测试监测点...')

        monitoring_points_data = [
            {'code': 'A-01', 'name': '温湿度采集点-01', 'data_domain': '温湿度站', 'capacity': 50, 'current_count': 45},
            {'code': 'A-02', 'name': '温湿度采集点-02', 'data_domain': '温湿度站', 'capacity': 50, 'current_count': 48},
            {'code': 'A-03', 'name': '温湿度采集点-03', 'data_domain': '温湿度站', 'capacity': 50, 'current_count': 42},
            {'code': 'B-01', 'name': '边缘网关-01', 'data_domain': '温湿度站', 'capacity': 60, 'current_count': 55},
            {'code': 'B-02', 'name': '边缘网关-02', 'data_domain': '温湿度站', 'capacity': 60, 'current_count': 58},
            {'code': 'C-01', 'name': '气体采集点-01', 'data_domain': '气体站', 'capacity': 30, 'current_count': 25},
            {'code': 'C-02', 'name': '气体采集点-02', 'data_domain': '气体站', 'capacity': 30, 'current_count': 28},
        ]

        for monitoring_point_data in monitoring_points_data:
            if not MonitoringPoint.objects.filter(code=monitoring_point_data['code']).exists():
                monitoring_point = MonitoringPoint.objects.create(**monitoring_point_data)
                self.stdout.write(f'  创建监测点: {monitoring_point.code} - {monitoring_point.name}')
            else:
                self.stdout.write(f'  监测点已存在: {monitoring_point_data["code"]}')

    def create_inspection_items(self):
        """创建测试传感指标"""
        self.stdout.write('创建测试传感指标...')

        items_data = [
            {'code': 'TEMP', 'name': '温度', 'value_type': 'NUMERIC', 'unit': '°C', 'min_value': 18.0, 'max_value': 28.0, 'sort_order': 1},
            {'code': 'HUMIDITY', 'name': '湿度', 'value_type': 'NUMERIC', 'unit': '%', 'min_value': 40.0, 'max_value': 70.0, 'sort_order': 2},
            {'code': 'CALIBRATION_REMAIN', 'name': '校准液余量', 'value_type': 'NUMERIC', 'unit': 'kg', 'min_value': 10.0, 'sort_order': 3},
            {'code': 'WATER', 'name': '液位探头温度', 'value_type': 'NUMERIC', 'unit': '°C', 'min_value': 10.0, 'max_value': 25.0, 'sort_order': 4},
            {'code': 'AMMONIA', 'name': '挥发性气体浓度', 'value_type': 'NUMERIC', 'unit': 'ppm', 'max_value': 20.0, 'sort_order': 5},
            {'code': 'HEALTH', 'name': '通道有效性', 'value_type': 'BOOLEAN', 'sort_order': 6},
            {'code': 'EQUIPMENT', 'name': '设备状态', 'value_type': 'CHOICE', 'choice_options': ['正常', '需维护', '故障'], 'sort_order': 7},
            {'code': 'REMARKS', 'name': '其他备注', 'value_type': 'TEXT', 'sort_order': 8},
        ]

        for item_data in items_data:
            if not InspectionItem.objects.filter(code=item_data['code']).exists():
                item = InspectionItem.objects.create(**item_data)
                self.stdout.write(f'  创建传感指标: {item.code} - {item.name}')
            else:
                self.stdout.write(f'  传感指标已存在: {item_data["code"]}')

    def create_historical_data(self, days=7):
        """创建历史测试数据"""
        self.stdout.write(f'创建过去 {days} 天的历史数据...')

        field_workers = User.objects.filter(role='FIELD_WORKER')
        monitoring_points = MonitoringPoint.objects.filter(is_active=True)
        inspection_items = InspectionItem.objects.filter(is_active=True)

        base_date = timezone.now().date()

        for day_offset in range(days):
            current_date = base_date - timedelta(days=day_offset)
            self.stdout.write(f'  创建 {current_date.isoformat()} 的数据...')

            for monitoring_point in monitoring_points:
                for worker in field_workers:
                    if random.random() < 0.8:
                        self._create_daily_records(current_date, monitoring_point, worker, inspection_items)

            if random.random() < 0.4:
                self._create_incident(current_date, random.choice(list(monitoring_points)), random.choice(list(field_workers)))

    def _create_daily_records(self, date, monitoring_point, worker, inspection_items):
        """创建单日记录"""
        inspection_count = random.randint(1, 3)

        for i in range(inspection_count):
            hour = random.randint(6, 18)
            minute = random.randint(0, 59)
            inspection_time = datetime.combine(date, datetime.min.time()) + timedelta(hours=hour, minutes=minute)

            record = InspectionRecord.objects.create(
                monitoring_point=monitoring_point,
                inspector=worker,
                inspection_time=inspection_time,
                remarks=f'日常采样' if random.random() < 0.3 else ''
            )

            for item in inspection_items:
                if random.random() < 0.95:
                    is_abnormal = False
                    numeric_value = None
                    boolean_value = None
                    text_value = ''

                    if item.value_type == 'NUMERIC':
                        if item.min_value and item.max_value:
                            base = (item.min_value + item.max_value) / 2
                            variance = (item.max_value - item.min_value) * 0.3
                            numeric_value = round(random.uniform(base - variance, base + variance), 2)
                            if random.random() < 0.1:
                                numeric_value = random.choice([
                                    item.min_value - random.uniform(1, 5),
                                    item.max_value + random.uniform(1, 5)
                                ])
                                is_abnormal = True
                        else:
                            numeric_value = round(random.uniform(5, 50), 2)
                    elif item.value_type == 'BOOLEAN':
                        boolean_value = random.random() < 0.9
                        if not boolean_value:
                            is_abnormal = True
                    elif item.value_type == 'CHOICE':
                        choices = item.choice_options or ['正常']
                        text_value = random.choice(choices)
                        if text_value != '正常':
                            is_abnormal = True
                    elif item.value_type == 'TEXT':
                        if random.random() < 0.3:
                            text_value = '一切正常'

                    InspectionItemValue.objects.create(
                        record=record,
                        inspection_item=item,
                        numeric_value=numeric_value,
                        boolean_value=boolean_value,
                        text_value=text_value,
                        is_abnormal=is_abnormal
                    )

        calibration_count = random.randint(2, 4)
        for i in range(calibration_count):
            hour = random.choice([6, 10, 14, 18])
            minute = random.randint(0, 30)
            calibration_time = datetime.combine(date, datetime.min.time()) + timedelta(hours=hour, minutes=minute)

            CalibrationRecord.objects.create(
                monitoring_point=monitoring_point,
                calibrator=worker,
                calibration_medium=random.choice(['标准校准液', '零点基准', '跨度基准']),
                calibration_amount=round(random.uniform(20, 50), 2),
                calibration_time=calibration_time
            )

        if random.random() < 0.7:
            hour = random.randint(8, 16)
            minute = random.randint(0, 59)
            maintenance_time = datetime.combine(date, datetime.min.time()) + timedelta(hours=hour, minutes=minute)

            MaintenanceRecord.objects.create(
                monitoring_point=monitoring_point,
                maintainer=worker,
                maintenance_type=random.choice(['DAILY', 'DISINFECTION', 'WASTE_REMOVAL']),
                maintenance_time=maintenance_time,
                duration_minutes=random.randint(20, 60),
                reagent_used=random.choice(['触点清洗剂', '传感膜复位液', '']) if random.random() < 0.5 else ''
            )

    def _create_incident(self, date, monitoring_point, reporter):
        """创建质量异常"""
        hour = random.randint(8, 18)
        minute = random.randint(0, 59)
        incident_time = datetime.combine(date, datetime.min.time()) + timedelta(hours=hour, minutes=minute)

        incident_titles = [
            ('采样通道响应迟滞', 'LOW'),
            ('边缘网关上报中断', 'HIGH'),
            ('温度异常偏高', 'MEDIUM'),
            ('关键指标漂移失准', 'CRITICAL'),
            ('采集器外壳进水', 'LOW'),
            ('挥发性气体浓度超标', 'MEDIUM'),
        ]

        title, severity = random.choice(incident_titles)

        status_choices = ['OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED']
        status_weights = [0.3, 0.2, 0.3, 0.2]
        status = random.choices(status_choices, weights=status_weights)[0]

        handler = User.objects.filter(role__in=['ADMIN', 'FIELD_WORKER']).order_by('?').first()

        incident = Incident.objects.create(
            monitoring_point=monitoring_point,
            reporter=reporter,
            title=title,
            description=f'在采样中发现：{title}，请及时处理。',
            severity=severity,
            status=status,
            incident_time=incident_time,
            handler=handler if status != 'OPEN' else None,
            resolution=f'已妥善处理，情况已控制。' if status in ['RESOLVED', 'CLOSED'] else '',
            resolved_time=incident_time + timedelta(hours=random.randint(1, 6)) if status in ['RESOLVED', 'CLOSED'] else None
        )

        self.stdout.write(f'    创建事件: {monitoring_point.code} - {title} ({severity})')
