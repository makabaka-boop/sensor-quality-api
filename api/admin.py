"""
Django admin 配置
"""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import (
    User, MonitoringPoint, InspectionItem, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident, IncidentUpdate, DailySnapshot
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'real_name', 'role', 'is_active', 'created_at')
    list_filter = ('role', 'is_active')
    search_fields = ('username', 'real_name')
    ordering = ('-created_at',)
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('个人信息', {'fields': ('real_name', 'role', 'phone')}),
        ('权限', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('重要日期', {'fields': ('last_login', 'created_at')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'real_name', 'role', 'password1', 'password2'),
        }),
    )
    readonly_fields = ('created_at', 'last_login')


@admin.register(MonitoringPoint)
class PenAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'data_domain', 'current_count', 'capacity', 'is_active')
    list_filter = ('data_domain', 'is_active')
    search_fields = ('code', 'name', 'location')
    ordering = ('code',)


@admin.register(InspectionItem)
class InspectionItemAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'value_type', 'unit', 'min_value', 'max_value', 'sort_order', 'is_active')
    list_filter = ('value_type', 'unit', 'is_active')
    search_fields = ('code', 'name')
    ordering = ('sort_order', 'code')


class InspectionItemValueInline(admin.TabularInline):
    model = InspectionItemValue
    extra = 0
    readonly_fields = ('created_at',)


@admin.register(InspectionRecord)
class InspectionRecordAdmin(admin.ModelAdmin):
    list_display = ('monitoring_point', 'inspector', 'inspection_time', 'created_at')
    list_filter = ('monitoring_point', 'inspector', 'inspection_time')
    search_fields = ('monitoring_point__code', 'monitoring_point__name', 'inspector__real_name')
    date_hierarchy = 'inspection_time'
    ordering = ('-inspection_time',)
    inlines = [InspectionItemValueInline]
    readonly_fields = ('created_at',)


@admin.register(CalibrationRecord)
class CalibrationRecordAdmin(admin.ModelAdmin):
    list_display = ('monitoring_point', 'calibrator', 'calibration_medium', 'calibration_amount', 'calibration_time')
    list_filter = ('monitoring_point', 'calibrator', 'calibration_medium', 'calibration_time')
    search_fields = ('monitoring_point__code', 'monitoring_point__name', 'calibration_medium')
    date_hierarchy = 'calibration_time'
    ordering = ('-calibration_time',)
    readonly_fields = ('created_at',)


@admin.register(MaintenanceRecord)
class MaintenanceRecordAdmin(admin.ModelAdmin):
    list_display = ('monitoring_point', 'maintainer', 'maintenance_type', 'maintenance_time', 'duration_minutes')
    list_filter = ('monitoring_point', 'maintainer', 'maintenance_type', 'maintenance_time')
    search_fields = ('monitoring_point__code', 'monitoring_point__name')
    date_hierarchy = 'maintenance_time'
    ordering = ('-maintenance_time',)
    readonly_fields = ('created_at',)


class IncidentUpdateInline(admin.TabularInline):
    model = IncidentUpdate
    extra = 0
    readonly_fields = ('created_at',)


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ('monitoring_point', 'title', 'severity', 'status', 'reporter', 'incident_time', 'resolved_time')
    list_filter = ('monitoring_point', 'severity', 'status', 'incident_time')
    search_fields = ('title', 'description', 'monitoring_point__code', 'monitoring_point__name')
    date_hierarchy = 'incident_time'
    ordering = ('-incident_time',)
    inlines = [IncidentUpdateInline]
    readonly_fields = ('created_at', 'updated_at')


@admin.register(DailySnapshot)
class DailySnapshotAdmin(admin.ModelAdmin):
    list_display = ('snapshot_date', 'monitoring_point_filter_key', 'created_at', 'updated_at')
    list_filter = ('snapshot_date',)
    search_fields = ('monitoring_point_filter_key',)
    ordering = ('-snapshot_date', 'monitoring_point_filter_key')
    readonly_fields = ('snapshot_date', 'monitoring_point_filter_key', 'data', 'created_at', 'updated_at')
