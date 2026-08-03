"""
序列化器定义
"""
from rest_framework import serializers
from django.contrib.auth import get_user_model
from django.utils import timezone
from .models import (
    MonitoringPoint, InspectionItem, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident, IncidentUpdate,
    HealthScoreConfig, HealthScoreInspectionItem, HealthScoreRiskThreshold,
    HealthScoreRecord, HealthScoreDetail
)

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    role_display = serializers.CharField(source='get_role_display', read_only=True)

    class Meta:
        model = User
        fields = ['id', 'username', 'real_name', 'role', 'role_display', 'phone', 'is_active', 'created_at']
        read_only_fields = ['created_at']


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=True)

    class Meta:
        model = User
        fields = ['username', 'real_name', 'role', 'phone', 'password']

    def create(self, validated_data):
        password = validated_data.pop('password')
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class MonitoringPointSerializer(serializers.ModelSerializer):
    data_domain_display = serializers.CharField(source='data_domain', read_only=True)
    today_health_score = serializers.SerializerMethodField()

    class Meta:
        model = MonitoringPoint
        fields = [
            'id', 'code', 'name', 'location', 'data_domain', 'data_domain_display',
            'capacity', 'current_count', 'description', 'is_active', 'created_at', 'updated_at',
            'today_health_score'
        ]
        read_only_fields = ['created_at', 'updated_at', 'today_health_score']

    def get_today_health_score(self, obj):
        from django.utils import timezone
        today = timezone.now().date()
        score = obj.health_scores.filter(score_date=today).first()
        if score:
            return {
                'total_score': score.total_score,
                'risk_level': score.risk_level,
                'risk_level_display': score.get_risk_level_display(),
                'deduction': score.deduction,
                'addition': score.addition,
            }
        return None


class InspectionItemSerializer(serializers.ModelSerializer):
    value_type_display = serializers.CharField(source='get_value_type_display', read_only=True)
    unit_display = serializers.SerializerMethodField()

    class Meta:
        model = InspectionItem
        fields = [
            'id', 'code', 'name', 'value_type', 'value_type_display',
            'unit', 'unit_display', 'custom_unit', 'min_value', 'max_value',
            'choice_options', 'description', 'sort_order', 'is_active', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']

    def get_unit_display(self, obj):
        if obj.unit == 'CUSTOM':
            return obj.custom_unit
        return obj.get_unit_display()


class InspectionItemValueSerializer(serializers.ModelSerializer):
    inspection_item_code = serializers.CharField(source='inspection_item.code', read_only=True)
    inspection_item_name = serializers.CharField(source='inspection_item.name', read_only=True)
    display_value = serializers.CharField(read_only=True)

    class Meta:
        model = InspectionItemValue
        fields = [
            'id', 'inspection_item_id', 'inspection_item_code', 'inspection_item_name',
            'numeric_value', 'boolean_value', 'text_value', 'is_abnormal', 'display_value'
        ]


class InspectionItemValueCreateSerializer(serializers.ModelSerializer):
    # 显式声明可写字段（保持接口契约字段名 inspection_item_id 不变）
    inspection_item_id = serializers.PrimaryKeyRelatedField(
        source='inspection_item', queryset=InspectionItem.objects.all()
    )

    class Meta:
        model = InspectionItemValue
        fields = ['inspection_item_id', 'numeric_value', 'boolean_value', 'text_value']

    def validate(self, attrs):
        inspection_item = attrs['inspection_item']
        value_type = inspection_item.value_type

        if value_type == InspectionItem.ValueType.NUMERIC and attrs.get('numeric_value') is None:
            raise serializers.ValidationError(f'传感指标 {inspection_item.name} 需要数值')
        if value_type == InspectionItem.ValueType.BOOLEAN and attrs.get('boolean_value') is None:
            raise serializers.ValidationError(f'传感指标 {inspection_item.name} 需要布尔值')
        if value_type in [InspectionItem.ValueType.TEXT, InspectionItem.ValueType.CHOICE] and not attrs.get('text_value'):
            raise serializers.ValidationError(f'传感指标 {inspection_item.name} 需要文本值')

        return attrs


class InspectionRecordSerializer(serializers.ModelSerializer):
    monitoring_point_code = serializers.CharField(source='monitoring_point.code', read_only=True)
    monitoring_point_name = serializers.CharField(source='monitoring_point.name', read_only=True)
    inspector_name = serializers.CharField(source='inspector.real_name', read_only=True)
    item_values = InspectionItemValueSerializer(many=True, read_only=True)

    class Meta:
        model = InspectionRecord
        fields = [
            'id', 'monitoring_point_id', 'monitoring_point_code', 'monitoring_point_name', 'inspector_id', 'inspector_name',
            'inspection_time', 'remarks', 'item_values', 'created_at'
        ]
        read_only_fields = ['created_at', 'inspector_id']


class InspectionRecordCreateSerializer(serializers.ModelSerializer):
    # 显式声明可写字段（保持接口契约字段名 monitoring_point_id 不变）
    monitoring_point_id = serializers.PrimaryKeyRelatedField(
        source='monitoring_point', queryset=MonitoringPoint.objects.all()
    )
    item_values = InspectionItemValueCreateSerializer(many=True, required=True)

    class Meta:
        model = InspectionRecord
        fields = ['monitoring_point_id', 'inspection_time', 'remarks', 'item_values']

    def validate_item_values(self, value):
        if not value:
            raise serializers.ValidationError('至少需要填写一个传感指标')

        item_ids = [v['inspection_item'].id for v in value]
        if len(item_ids) != len(set(item_ids)):
            raise serializers.ValidationError('存在重复的传感指标')

        return value

    def create(self, validated_data):
        item_values_data = validated_data.pop('item_values')
        validated_data['inspector'] = self.context['request'].user
        record = InspectionRecord.objects.create(**validated_data)

        for item_value_data in item_values_data:
            inspection_item = item_value_data['inspection_item']
            is_abnormal = False

            if inspection_item.value_type == InspectionItem.ValueType.NUMERIC:
                is_abnormal = not inspection_item.is_value_normal(item_value_data.get('numeric_value'))

            InspectionItemValue.objects.create(
                record=record,
                inspection_item=inspection_item,
                numeric_value=item_value_data.get('numeric_value'),
                boolean_value=item_value_data.get('boolean_value'),
                text_value=item_value_data.get('text_value', ''),
                is_abnormal=is_abnormal
            )

        return record


class CalibrationRecordSerializer(serializers.ModelSerializer):
    monitoring_point_code = serializers.CharField(source='monitoring_point.code', read_only=True)
    monitoring_point_name = serializers.CharField(source='monitoring_point.name', read_only=True)
    calibrator_name = serializers.CharField(source='calibrator.real_name', read_only=True)

    class Meta:
        model = CalibrationRecord
        fields = [
            'id', 'monitoring_point_id', 'monitoring_point_code', 'monitoring_point_name', 'calibrator_id', 'calibrator_name',
            'calibration_medium', 'calibration_amount', 'calibration_time', 'remarks', 'created_at'
        ]
        read_only_fields = ['created_at', 'calibrator_id']


class CalibrationRecordCreateSerializer(serializers.ModelSerializer):
    monitoring_point_id = serializers.PrimaryKeyRelatedField(
        source='monitoring_point', queryset=MonitoringPoint.objects.all()
    )

    class Meta:
        model = CalibrationRecord
        fields = ['monitoring_point_id', 'calibration_medium', 'calibration_amount', 'calibration_time', 'remarks']

    def create(self, validated_data):
        validated_data['calibrator'] = self.context['request'].user
        return super().create(validated_data)


class MaintenanceRecordSerializer(serializers.ModelSerializer):
    monitoring_point_code = serializers.CharField(source='monitoring_point.code', read_only=True)
    monitoring_point_name = serializers.CharField(source='monitoring_point.name', read_only=True)
    maintainer_name = serializers.CharField(source='maintainer.real_name', read_only=True)
    maintenance_type_display = serializers.CharField(source='get_maintenance_type_display', read_only=True)

    class Meta:
        model = MaintenanceRecord
        fields = [
            'id', 'monitoring_point_id', 'monitoring_point_code', 'monitoring_point_name', 'maintainer_id', 'maintainer_name',
            'maintenance_type', 'maintenance_type_display', 'maintenance_time', 'duration_minutes',
            'reagent_used', 'remarks', 'created_at'
        ]
        read_only_fields = ['created_at', 'maintainer_id']


class MaintenanceRecordCreateSerializer(serializers.ModelSerializer):
    monitoring_point_id = serializers.PrimaryKeyRelatedField(
        source='monitoring_point', queryset=MonitoringPoint.objects.all()
    )

    class Meta:
        model = MaintenanceRecord
        fields = ['monitoring_point_id', 'maintenance_type', 'maintenance_time', 'duration_minutes', 'reagent_used', 'remarks']

    def create(self, validated_data):
        validated_data['maintainer'] = self.context['request'].user
        return super().create(validated_data)


class IncidentUpdateSerializer(serializers.ModelSerializer):
    operator_name = serializers.CharField(source='operator.real_name', read_only=True)
    old_status_display = serializers.CharField(source='get_old_status_display', read_only=True)
    new_status_display = serializers.CharField(source='get_new_status_display', read_only=True)

    class Meta:
        model = IncidentUpdate
        fields = [
            'id', 'operator_id', 'operator_name', 'old_status', 'old_status_display',
            'new_status', 'new_status_display', 'comment', 'created_at'
        ]
        read_only_fields = ['created_at', 'operator_id', 'old_status']


class IncidentSerializer(serializers.ModelSerializer):
    monitoring_point_code = serializers.CharField(source='monitoring_point.code', read_only=True)
    monitoring_point_name = serializers.CharField(source='monitoring_point.name', read_only=True)
    reporter_name = serializers.CharField(source='reporter.real_name', read_only=True)
    handler_name = serializers.CharField(source='handler.real_name', read_only=True, allow_null=True)
    severity_display = serializers.CharField(source='get_severity_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    updates = IncidentUpdateSerializer(many=True, read_only=True)
    duration = serializers.SerializerMethodField()

    class Meta:
        model = Incident
        fields = [
            'id', 'monitoring_point_id', 'monitoring_point_code', 'monitoring_point_name', 'reporter_id', 'reporter_name',
            'title', 'description', 'severity', 'severity_display', 'status', 'status_display',
            'incident_time', 'inspection_record_id', 'handler_id', 'handler_name',
            'resolution', 'resolved_time', 'duration', 'updates', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at', 'reporter_id']

    def get_duration(self, obj):
        """获取事件持续时间（小时）"""
        if obj.resolved_time:
            duration = obj.resolved_time - obj.incident_time
            return round(duration.total_seconds() / 3600, 2)
        duration = timezone.now() - obj.incident_time
        return round(duration.total_seconds() / 3600, 2)


class IncidentCreateSerializer(serializers.ModelSerializer):
    monitoring_point_id = serializers.PrimaryKeyRelatedField(
        source='monitoring_point', queryset=MonitoringPoint.objects.all()
    )
    inspection_record_id = serializers.PrimaryKeyRelatedField(
        source='inspection_record', queryset=InspectionRecord.objects.all(),
        required=False, allow_null=True
    )

    class Meta:
        model = Incident
        fields = [
            'monitoring_point_id', 'title', 'description', 'severity', 'incident_time',
            'inspection_record_id'
        ]

    def create(self, validated_data):
        validated_data['reporter'] = self.context['request'].user
        return super().create(validated_data)


class IncidentStatusUpdateSerializer(serializers.ModelSerializer):
    comment = serializers.CharField(required=False, allow_blank=True)
    handler_id = serializers.PrimaryKeyRelatedField(
        source='handler', queryset=User.objects.all(), required=False, allow_null=True
    )

    class Meta:
        model = Incident
        fields = ['status', 'handler_id', 'resolution', 'comment']

    def update(self, instance, validated_data):
        comment = validated_data.pop('comment', '')
        old_status = instance.status
        new_status = validated_data.get('status', old_status)

        if new_status in [Incident.Status.RESOLVED, Incident.Status.CLOSED]:
            if not validated_data.get('resolution'):
                raise serializers.ValidationError('解决状态必须填写处理方案')
            validated_data['resolved_time'] = timezone.now()

        instance = super().update(instance, validated_data)

        if old_status != new_status:
            IncidentUpdate.objects.create(
                incident=instance,
                operator=self.context['request'].user,
                old_status=old_status,
                new_status=new_status,
                comment=comment
            )

        return instance


class HealthScoreConfigSerializer(serializers.ModelSerializer):
    dimension_key_display = serializers.CharField(source='get_dimension_key_display', read_only=True)

    class Meta:
        model = HealthScoreConfig
        fields = [
            'id', 'dimension_key', 'dimension_key_display', 'weight',
            'is_enabled', 'sort_order', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']


class HealthScoreInspectionItemSerializer(serializers.ModelSerializer):
    inspection_item_id = serializers.PrimaryKeyRelatedField(
        source='inspection_item', queryset=InspectionItem.objects.all()
    )
    inspection_item_code = serializers.CharField(source='inspection_item.code', read_only=True)
    inspection_item_name = serializers.CharField(source='inspection_item.name', read_only=True)

    class Meta:
        model = HealthScoreInspectionItem
        fields = [
            'id', 'inspection_item_id', 'inspection_item_code', 'inspection_item_name',
            'penalty_per_abnormal', 'is_enabled', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']


class HealthScoreRiskThresholdSerializer(serializers.ModelSerializer):
    risk_level_display = serializers.CharField(source='get_risk_level_display', read_only=True)

    class Meta:
        model = HealthScoreRiskThreshold
        fields = [
            'id', 'risk_level', 'risk_level_display', 'min_score', 'max_score',
            'color', 'description', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']


class HealthScoreDetailSerializer(serializers.ModelSerializer):
    score_type_display = serializers.CharField(source='get_score_type_display', read_only=True)
    source_type_display = serializers.CharField(source='get_source_type_display', read_only=True)
    inspection_item_code = serializers.CharField(source='inspection_item.code', read_only=True, allow_null=True)
    inspection_item_name = serializers.CharField(source='inspection_item.name', read_only=True, allow_null=True)
    incident_title = serializers.CharField(source='incident.title', read_only=True, allow_null=True)
    operator_name = serializers.CharField(source='operator.real_name', read_only=True, allow_null=True)

    class Meta:
        model = HealthScoreDetail
        fields = [
            'id', 'score_type', 'score_type_display', 'source_type', 'source_type_display',
            'score_value', 'description', 'source_id',
            'inspection_item_id', 'inspection_item_code', 'inspection_item_name',
            'incident_id', 'incident_title',
            'rectification_status', 'rectified_at',
            'operator_id', 'operator_name',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']


class HealthScoreRecordSerializer(serializers.ModelSerializer):
    monitoring_point_code = serializers.CharField(source='monitoring_point.code', read_only=True)
    monitoring_point_name = serializers.CharField(source='monitoring_point.name', read_only=True)
    risk_level_display = serializers.CharField(source='get_risk_level_display', read_only=True)
    details = HealthScoreDetailSerializer(many=True, read_only=True)

    class Meta:
        model = HealthScoreRecord
        fields = [
            'id', 'score_date', 'monitoring_point_id', 'monitoring_point_code', 'monitoring_point_name',
            'total_score', 'base_score', 'deduction', 'addition',
            'risk_level', 'risk_level_display',
            'inspection_abnormal_score', 'open_incidents_score',
            'calibration_completion_score', 'maintenance_completion_score', 'capacity_ratio_score',
            'inspection_abnormal_count', 'open_incidents_count',
            'calibration_completion_rate', 'maintenance_completion_rate', 'capacity_ratio',
            'is_calculated', 'calculated_at', 'created_at', 'updated_at',
            'details'
        ]
        read_only_fields = [
            'created_at', 'updated_at', 'is_calculated', 'calculated_at',
            'total_score', 'base_score', 'deduction', 'addition', 'risk_level',
            'inspection_abnormal_score', 'open_incidents_score',
            'calibration_completion_score', 'maintenance_completion_score', 'capacity_ratio_score',
            'inspection_abnormal_count', 'open_incidents_count',
            'calibration_completion_rate', 'maintenance_completion_rate', 'capacity_ratio'
        ]


class HealthScoreRecordListSerializer(serializers.ModelSerializer):
    monitoring_point_code = serializers.CharField(source='monitoring_point.code', read_only=True)
    monitoring_point_name = serializers.CharField(source='monitoring_point.name', read_only=True)
    risk_level_display = serializers.CharField(source='get_risk_level_display', read_only=True)

    class Meta:
        model = HealthScoreRecord
        fields = [
            'id', 'score_date', 'monitoring_point_id', 'monitoring_point_code', 'monitoring_point_name',
            'total_score', 'deduction', 'addition',
            'risk_level', 'risk_level_display',
            'inspection_abnormal_count', 'open_incidents_count',
            'calibration_completion_rate', 'maintenance_completion_rate', 'capacity_ratio',
            'is_calculated', 'calculated_at'
        ]


class HealthScoreManualAdjustSerializer(serializers.Serializer):
    score_value = serializers.FloatField(help_text='调整分值，正数加分，负数扣分')
    description = serializers.CharField(max_length=500, help_text='调整原因')
