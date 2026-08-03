"""
数据库模型定义
包含：用户模型（三级权限）、监测点、传感指标、采样记录、校准记录、维护记录、质量异常
"""
from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.utils import timezone


class UserManager(BaseUserManager):
    """用户管理器"""
    def create_user(self, username, password=None, **extra_fields):
        if not username:
            raise ValueError('用户名必须提供')
        user = self.model(username=username, **extra_fields)
        if password:
            user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault('role', User.Role.ADMIN)
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(username, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    用户模型 - 三级权限系统
    ADMIN(平台配置员): 监测点和传感指标配置权限
    FIELD_WORKER(数据采集员): 提交日常采样记录、标记质量异常
    OBSERVER(质量分析员): 查看历史报表、下载数据质量日报，无写入权限
    """
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', '平台配置员'
        FIELD_WORKER = 'FIELD_WORKER', '数据采集员'
        OBSERVER = 'OBSERVER', '质量分析员'

    username = models.CharField(max_length=50, unique=True, verbose_name='用户名')
    real_name = models.CharField(max_length=50, verbose_name='真实姓名')
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.OBSERVER, verbose_name='角色')
    phone = models.CharField(max_length=20, blank=True, verbose_name='联系电话')
    is_active = models.BooleanField(default=True, verbose_name='是否激活')
    is_staff = models.BooleanField(default=False, verbose_name='是否可登录后台')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    objects = UserManager()

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = ['real_name']

    class Meta:
        verbose_name = '用户'
        verbose_name_plural = verbose_name
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.real_name} ({self.get_role_display()})'


class MonitoringPoint(models.Model):
    """
    监测点表 - 监测网络的各个监测点
    """
    code = models.CharField(max_length=50, unique=True, verbose_name='监测点编号')
    name = models.CharField(max_length=100, verbose_name='监测点名称')
    location = models.CharField(max_length=200, blank=True, verbose_name='位置描述')
    data_domain = models.CharField(max_length=50, verbose_name='数据域类型')  # 如：温湿度站、气体站、视觉站等
    capacity = models.IntegerField(default=0, verbose_name='通道容量')
    current_count = models.IntegerField(default=0, verbose_name='接入通道数')
    description = models.TextField(blank=True, verbose_name='备注')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '监测点'
        verbose_name_plural = verbose_name
        ordering = ['code']

    def __str__(self):
        return f'{self.code} - {self.name}'


class InspectionItem(models.Model):
    """
    传感指标表 - 定义需要采样的指标
    如：温度、湿度、校准液余量、饮水量、空气质量等
    """
    class ValueType(models.TextChoices):
        NUMERIC = 'NUMERIC', '数值型'
        BOOLEAN = 'BOOLEAN', '布尔型'
        TEXT = 'TEXT', '文本型'
        CHOICE = 'CHOICE', '选择型'

    class Unit(models.TextChoices):
        CELSIUS = '°C', '摄氏度'
        PERCENT = '%', '百分比'
        KG = 'kg', '千克'
        LITER = 'L', '升'
        PPM = 'ppm', '百万分比'
        NONE = '', '无'
        CUSTOM = 'CUSTOM', '自定义'

    code = models.CharField(max_length=50, unique=True, verbose_name='传感指标编码')
    name = models.CharField(max_length=100, verbose_name='传感指标名称')
    value_type = models.CharField(max_length=20, choices=ValueType.choices, default=ValueType.NUMERIC, verbose_name='值类型')
    unit = models.CharField(max_length=20, choices=Unit.choices, default=Unit.NONE, verbose_name='单位')
    custom_unit = models.CharField(max_length=20, blank=True, verbose_name='自定义单位')
    min_value = models.FloatField(null=True, blank=True, verbose_name='正常值下限')
    max_value = models.FloatField(null=True, blank=True, verbose_name='正常值上限')
    choice_options = models.JSONField(default=list, blank=True, verbose_name='选择项列表')
    description = models.TextField(blank=True, verbose_name='采样说明')
    sort_order = models.IntegerField(default=0, verbose_name='排序')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '传感指标'
        verbose_name_plural = verbose_name
        ordering = ['sort_order', 'code']

    def __str__(self):
        unit_display = self.custom_unit if self.unit == 'CUSTOM' else self.get_unit_display()
        return f'{self.code} - {self.name} ({unit_display})'

    def is_value_normal(self, value):
        """检查值是否在正常范围内"""
        if self.value_type != self.ValueType.NUMERIC:
            return True
        if value is None:
            return False
        if self.min_value is not None and float(value) < self.min_value:
            return False
        if self.max_value is not None and float(value) > self.max_value:
            return False
        return True


class InspectionRecord(models.Model):
    """
    采样记录表 - 数据采集员提交的采样记录
    每条记录对应一个监测点在某个时间点的一次采样，包含多个传感指标值
    """
    monitoring_point = models.ForeignKey(MonitoringPoint, on_delete=models.PROTECT, related_name='inspection_records', verbose_name='监测点')
    inspector = models.ForeignKey(User, on_delete=models.PROTECT, related_name='inspection_records', verbose_name='采样人')
    inspection_time = models.DateTimeField(default=timezone.now, verbose_name='采样时间')
    remarks = models.TextField(blank=True, verbose_name='采样备注')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '采样记录'
        verbose_name_plural = verbose_name
        ordering = ['-inspection_time']
        indexes = [
            models.Index(fields=['monitoring_point', 'inspection_time']),
            models.Index(fields=['inspection_time']),
        ]

    def __str__(self):
        return f'{self.monitoring_point.code} - {self.inspection_time.strftime("%Y-%m-%d %H:%M")}'


class InspectionItemValue(models.Model):
    """
    传感指标值 - 每条采样记录中各个传感指标的具体值
    """
    record = models.ForeignKey(InspectionRecord, on_delete=models.CASCADE, related_name='item_values', verbose_name='采样记录')
    inspection_item = models.ForeignKey(InspectionItem, on_delete=models.PROTECT, related_name='values', verbose_name='传感指标')
    numeric_value = models.FloatField(null=True, blank=True, verbose_name='数值')
    boolean_value = models.BooleanField(null=True, blank=True, verbose_name='布尔值')
    text_value = models.TextField(blank=True, verbose_name='文本值')
    is_abnormal = models.BooleanField(default=False, verbose_name='是否异常')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '传感指标值'
        verbose_name_plural = verbose_name
        ordering = ['record', 'inspection_item__sort_order']
        indexes = [
            models.Index(fields=['record', 'inspection_item']),
        ]

    def __str__(self):
        return f'{self.record} - {self.inspection_item.name}'

    def get_display_value(self):
        """获取显示值"""
        if self.inspection_item.value_type == InspectionItem.ValueType.NUMERIC:
            return str(self.numeric_value)
        elif self.inspection_item.value_type == InspectionItem.ValueType.BOOLEAN:
            return '是' if self.boolean_value else '否'
        elif self.inspection_item.value_type == InspectionItem.ValueType.TEXT:
            return self.text_value
        elif self.inspection_item.value_type == InspectionItem.ValueType.CHOICE:
            return self.text_value
        return ''


class CalibrationRecord(models.Model):
    """
    校准记录表
    """
    monitoring_point = models.ForeignKey(MonitoringPoint, on_delete=models.PROTECT, related_name='calibration_records', verbose_name='监测点')
    calibrator = models.ForeignKey(User, on_delete=models.PROTECT, related_name='calibration_records', verbose_name='校准人')
    calibration_medium = models.CharField(max_length=100, verbose_name='校准介质类型')
    calibration_amount = models.FloatField(verbose_name='校准用量')
    calibration_time = models.DateTimeField(default=timezone.now, verbose_name='校准时间')
    remarks = models.TextField(blank=True, verbose_name='备注')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '校准记录'
        verbose_name_plural = verbose_name
        ordering = ['-calibration_time']
        indexes = [
            models.Index(fields=['monitoring_point', 'calibration_time']),
            models.Index(fields=['calibration_time']),
        ]

    def __str__(self):
        return f'{self.monitoring_point.code} - {self.calibration_medium} {self.calibration_amount}'


class MaintenanceRecord(models.Model):
    """
    维护记录表
    """
    class MaintenanceType(models.TextChoices):
        DAILY = 'DAILY', '日常维护'
        DISINFECTION = 'DISINFECTION', '复位'
        DEEP_CLEAN = 'DEEP_CLEAN', '深度维护'
        WASTE_REMOVAL = 'WASTE_REMOVAL', '缓存清理'

    monitoring_point = models.ForeignKey(MonitoringPoint, on_delete=models.PROTECT, related_name='maintenance_records', verbose_name='监测点')
    maintainer = models.ForeignKey(User, on_delete=models.PROTECT, related_name='maintenance_records', verbose_name='维护人')
    maintenance_type = models.CharField(max_length=30, choices=MaintenanceType.choices, default=MaintenanceType.DAILY, verbose_name='维护类型')
    maintenance_time = models.DateTimeField(default=timezone.now, verbose_name='维护时间')
    duration_minutes = models.IntegerField(default=0, verbose_name='耗时(分钟)')
    reagent_used = models.CharField(max_length=100, blank=True, verbose_name='使用复位剂')
    remarks = models.TextField(blank=True, verbose_name='备注')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        verbose_name = '维护记录'
        verbose_name_plural = verbose_name
        ordering = ['-maintenance_time']
        indexes = [
            models.Index(fields=['monitoring_point', 'maintenance_time']),
            models.Index(fields=['maintenance_time']),
        ]

    def __str__(self):
        return f'{self.monitoring_point.code} - {self.get_maintenance_type_display()}'


class Incident(models.Model):
    """
    质量异常表
    """
    class Severity(models.TextChoices):
        LOW = 'LOW', '低'
        MEDIUM = 'MEDIUM', '中'
        HIGH = 'HIGH', '高'
        CRITICAL = 'CRITICAL', '紧急'

    class Status(models.TextChoices):
        OPEN = 'OPEN', '待处理'
        IN_PROGRESS = 'IN_PROGRESS', '处理中'
        RESOLVED = 'RESOLVED', '已解决'
        CLOSED = 'CLOSED', '已关闭'

    monitoring_point = models.ForeignKey(MonitoringPoint, on_delete=models.PROTECT, related_name='incidents', verbose_name='监测点')
    reporter = models.ForeignKey(User, on_delete=models.PROTECT, related_name='reported_incidents', verbose_name='上报人')
    title = models.CharField(max_length=200, verbose_name='事件标题')
    description = models.TextField(verbose_name='事件描述')
    severity = models.CharField(max_length=20, choices=Severity.choices, default=Severity.MEDIUM, verbose_name='严重程度')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, verbose_name='处理状态')
    incident_time = models.DateTimeField(default=timezone.now, verbose_name='发生时间')
    inspection_record = models.ForeignKey(InspectionRecord, null=True, blank=True, on_delete=models.SET_NULL, related_name='incidents', verbose_name='关联采样记录')
    handler = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name='handled_incidents', verbose_name='处理人')
    resolution = models.TextField(blank=True, verbose_name='处理方案')
    resolved_time = models.DateTimeField(null=True, blank=True, verbose_name='解决时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '质量异常'
        verbose_name_plural = verbose_name
        ordering = ['-incident_time']
        indexes = [
            models.Index(fields=['monitoring_point', 'incident_time']),
            models.Index(fields=['status', 'incident_time']),
            models.Index(fields=['incident_time']),
        ]

    def __str__(self):
        return f'[{self.get_severity_display()}] {self.monitoring_point.code} - {self.title}'


class IncidentUpdate(models.Model):
    """
    质量异常更新记录 - 记录事件处理过程中的每一次状态变更
    """
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name='updates', verbose_name='质量异常')
    operator = models.ForeignKey(User, on_delete=models.PROTECT, related_name='incident_updates', verbose_name='操作人')
    old_status = models.CharField(max_length=20, choices=Incident.Status.choices, verbose_name='原状态')
    new_status = models.CharField(max_length=20, choices=Incident.Status.choices, verbose_name='新状态')
    comment = models.TextField(blank=True, verbose_name='备注')
    created_at = models.DateTimeField(default=timezone.now, verbose_name='操作时间')

    class Meta:
        verbose_name = '事件更新记录'
        verbose_name_plural = verbose_name
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.incident.title} - {self.old_status} -> {self.new_status}'


class DailySnapshot(models.Model):
    """
    历史数据质量快照缓存 - 保存首次生成的历史快照，避免当前配置变更影响历史回看
    """
    snapshot_date = models.DateField(verbose_name='快照日期')
    monitoring_point_filter_key = models.CharField(max_length=50, default='all', verbose_name='监测点筛选键')
    data = models.JSONField(verbose_name='快照数据')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '历史数据质量快照'
        verbose_name_plural = verbose_name
        ordering = ['-snapshot_date', 'monitoring_point_filter_key']
        constraints = [
            models.UniqueConstraint(fields=['snapshot_date', 'monitoring_point_filter_key'], name='unique_daily_snapshot_filter'),
        ]
        indexes = [
            models.Index(fields=['snapshot_date', 'monitoring_point_filter_key']),
        ]

    def __str__(self):
        return f'{self.snapshot_date} - {self.monitoring_point_filter_key}'


class HealthScoreConfig(models.Model):
    """
    质量评分配置 - 平台配置员可配置权重、风险等级阈值和纳入评分的传感指标
    """
    class DimensionKey(models.TextChoices):
        INSPECTION_ABNORMAL = 'inspection_abnormal', '采样异常数量'
        OPEN_INCIDENTS = 'open_incidents', '未处理质量异常'
        FEEDING_COMPLETION = 'calibration_completion', '校准完成情况'
        CLEANING_COMPLETION = 'maintenance_completion', '维护完成情况'
        CAPACITY_RATIO = 'capacity_ratio', '负载容量占比'

    class RiskLevel(models.TextChoices):
        EXCELLENT = 'EXCELLENT', '优秀'
        GOOD = 'GOOD', '良好'
        NORMAL = 'NORMAL', '一般'
        WARNING = 'WARNING', '警告'
        DANGER = 'DANGER', '危险'

    dimension_key = models.CharField(max_length=50, choices=DimensionKey.choices, unique=True, verbose_name='评分维度')
    weight = models.FloatField(default=20.0, verbose_name='权重(%)')
    is_enabled = models.BooleanField(default=True, verbose_name='是否启用')
    sort_order = models.IntegerField(default=0, verbose_name='排序')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '质量评分维度配置'
        verbose_name_plural = verbose_name
        ordering = ['sort_order', 'dimension_key']

    def __str__(self):
        return f'{self.get_dimension_key_display()} (权重: {self.weight}%)'


class HealthScoreInspectionItem(models.Model):
    """
    纳入评分的传感指标配置 - 平台配置员可选择哪些传感指标参与评分计算
    """
    inspection_item = models.ForeignKey(InspectionItem, on_delete=models.CASCADE, related_name='score_configs', verbose_name='传感指标')
    penalty_per_abnormal = models.FloatField(default=5.0, verbose_name='每次异常扣分')
    is_enabled = models.BooleanField(default=True, verbose_name='是否启用')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '评分传感指标配置'
        verbose_name_plural = verbose_name
        ordering = ['inspection_item__sort_order']

    def __str__(self):
        return f'{self.inspection_item.name} (扣{self.penalty_per_abnormal}分/次)'


class HealthScoreRiskThreshold(models.Model):
    """
    风险等级阈值配置 - 定义不同评分范围对应的风险等级
    """
    class RiskLevel(models.TextChoices):
        EXCELLENT = 'EXCELLENT', '优秀'
        GOOD = 'GOOD', '良好'
        NORMAL = 'NORMAL', '一般'
        WARNING = 'WARNING', '警告'
        DANGER = 'DANGER', '危险'

    risk_level = models.CharField(max_length=20, choices=RiskLevel.choices, unique=True, verbose_name='风险等级')
    min_score = models.FloatField(verbose_name='最低分(含)')
    max_score = models.FloatField(verbose_name='最高分(不含)')
    color = models.CharField(max_length=20, default='#00FF00', verbose_name='显示颜色')
    description = models.TextField(blank=True, verbose_name='描述')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '风险等级阈值配置'
        verbose_name_plural = verbose_name
        ordering = ['-min_score']

    def __str__(self):
        return f'{self.get_risk_level_display()} ({self.min_score}-{self.max_score})'


class HealthScoreRecord(models.Model):
    """
    监测点每日质量评分记录 - 系统自动计算，每日每个监测点一条记录
    """
    class RiskLevel(models.TextChoices):
        EXCELLENT = 'EXCELLENT', '优秀'
        GOOD = 'GOOD', '良好'
        NORMAL = 'NORMAL', '一般'
        WARNING = 'WARNING', '警告'
        DANGER = 'DANGER', '危险'

    score_date = models.DateField(verbose_name='评分日期')
    monitoring_point = models.ForeignKey(MonitoringPoint, on_delete=models.CASCADE, related_name='health_scores', verbose_name='监测点')
    total_score = models.FloatField(default=100.0, verbose_name='总分')
    base_score = models.FloatField(default=100.0, verbose_name='基础分')
    deduction = models.FloatField(default=0.0, verbose_name='总扣分')
    addition = models.FloatField(default=0.0, verbose_name='总加分')
    risk_level = models.CharField(max_length=20, choices=RiskLevel.choices, default=RiskLevel.GOOD, verbose_name='风险等级')

    inspection_abnormal_score = models.FloatField(default=0.0, verbose_name='采样异常扣分')
    open_incidents_score = models.FloatField(default=0.0, verbose_name='未处理事件扣分')
    calibration_completion_score = models.FloatField(default=100.0, verbose_name='校准完成得分')
    maintenance_completion_score = models.FloatField(default=100.0, verbose_name='维护完成得分')
    capacity_ratio_score = models.FloatField(default=100.0, verbose_name='负载容量得分')

    inspection_abnormal_count = models.IntegerField(default=0, verbose_name='采样异常数量')
    open_incidents_count = models.IntegerField(default=0, verbose_name='未处理事件数量')
    calibration_completion_rate = models.FloatField(default=0.0, verbose_name='校准完成率(%)')
    maintenance_completion_rate = models.FloatField(default=0.0, verbose_name='维护完成率(%)')
    capacity_ratio = models.FloatField(default=0.0, verbose_name='负载容量占比(%)')

    is_calculated = models.BooleanField(default=False, verbose_name='是否已计算')
    calculated_at = models.DateTimeField(null=True, blank=True, verbose_name='计算时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '监测点质量评分记录'
        verbose_name_plural = verbose_name
        ordering = ['-score_date', 'monitoring_point__code']
        constraints = [
            models.UniqueConstraint(fields=['score_date', 'monitoring_point'], name='unique_daily_monitoring_point_score'),
        ]
        indexes = [
            models.Index(fields=['score_date', 'monitoring_point']),
            models.Index(fields=['risk_level']),
        ]

    def __str__(self):
        return f'{self.monitoring_point.code} - {self.score_date} ({self.total_score}分)'

    def get_risk_level_display_cn(self):
        return dict(HealthScoreRecord.RiskLevel.choices).get(self.risk_level, '未知')


class HealthScoreDetail(models.Model):
    """
    质量评分明细 - 记录每一项扣分/加分的具体原因和关联记录
    """
    class ScoreType(models.TextChoices):
        DEDUCTION = 'DEDUCTION', '扣分'
        ADDITION = 'ADDITION', '加分'
        RECOVERY = 'RECOVERY', '恢复加分'

    class SourceType(models.TextChoices):
        INSPECTION_ABNORMAL = 'inspection_abnormal', '采样异常'
        OPEN_INCIDENT = 'open_incident', '未处理质量异常'
        INCIDENT_RESOLVED = 'incident_resolved', '质量异常解决'
        FEEDING_INCOMPLETE = 'calibration_incomplete', '校准未完成'
        CLEANING_INCOMPLETE = 'maintenance_incomplete', '维护未完成'
        CAPACITY_ABNORMAL = 'capacity_abnormal', '负载容量异常'
        MANUAL_ADJUST = 'manual_adjust', '人工调整'

    score_record = models.ForeignKey(HealthScoreRecord, on_delete=models.CASCADE, related_name='details', verbose_name='评分记录')
    score_type = models.CharField(max_length=20, choices=ScoreType.choices, verbose_name='类型')
    source_type = models.CharField(max_length=30, choices=SourceType.choices, verbose_name='来源类型')
    score_value = models.FloatField(default=0.0, verbose_name='分值')
    description = models.CharField(max_length=500, verbose_name='描述')
    source_id = models.IntegerField(null=True, blank=True, verbose_name='关联源记录ID')
    inspection_item = models.ForeignKey(InspectionItem, null=True, blank=True, on_delete=models.SET_NULL, related_name='score_details', verbose_name='关联传感指标')
    incident = models.ForeignKey(Incident, null=True, blank=True, on_delete=models.SET_NULL, related_name='score_details', verbose_name='关联质量异常')
    rectification_status = models.CharField(max_length=50, default='pending', verbose_name='整改状态')
    rectified_at = models.DateTimeField(null=True, blank=True, verbose_name='整改时间')
    operator = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='score_details', verbose_name='操作人')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        verbose_name = '质量评分明细'
        verbose_name_plural = verbose_name
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['score_record']),
            models.Index(fields=['source_type']),
            models.Index(fields=['rectification_status']),
        ]

    def __str__(self):
        return f'{self.get_score_type_display()} {abs(self.score_value)}分 - {self.description}'
