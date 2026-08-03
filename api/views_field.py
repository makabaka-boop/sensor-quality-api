"""
数据采集员接口
权限：平台配置员和数据采集员可写入，质量分析员只读
包含：采样记录提交、校准记录、维护记录、质量异常上报和处理
"""
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db.models import Q
from django.utils import timezone
from datetime import datetime, timedelta
from .models import (
    InspectionRecord, CalibrationRecord, MaintenanceRecord, Incident
)
from .serializers import (
    InspectionRecordSerializer, InspectionRecordCreateSerializer,
    CalibrationRecordSerializer, CalibrationRecordCreateSerializer,
    MaintenanceRecordSerializer, MaintenanceRecordCreateSerializer,
    IncidentSerializer, IncidentCreateSerializer, IncidentStatusUpdateSerializer
)
from .permissions import CanSubmitRecords, IsAdminOrFieldWorker
from .services import health_score_service


class InspectionRecordViewSet(viewsets.ModelViewSet):
    """采样记录管理"""
    queryset = InspectionRecord.objects.all().select_related(
        'monitoring_point', 'inspector'
    ).prefetch_related('item_values__inspection_item').order_by('-inspection_time')
    permission_classes = [IsAuthenticated, CanSubmitRecords]
    filterset_fields = ['monitoring_point_id', 'inspector_id']
    search_fields = ['monitoring_point__code', 'monitoring_point__name', 'inspector__real_name', 'remarks']
    http_method_names = ['get', 'post', 'head', 'options']

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return InspectionRecordCreateSerializer
        return InspectionRecordSerializer

    def get_queryset(self):
        queryset = super().get_queryset()

        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')
        has_abnormal = self.request.query_params.get('has_abnormal')

        if date_from:
            start_dt = datetime.strptime(date_from, '%Y-%m-%d')
            queryset = queryset.filter(inspection_time__gte=start_dt)
        if date_to:
            end_dt = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            queryset = queryset.filter(inspection_time__lt=end_dt)

        if has_abnormal == 'true':
            queryset = queryset.filter(item_values__is_abnormal=True).distinct()
        elif has_abnormal == 'false':
            queryset = queryset.exclude(item_values__is_abnormal=True).distinct()

        return queryset

    def create(self, request, *args, **kwargs):
        """提交采样记录"""
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        monitoring_point_id = serializer.instance.monitoring_point_id
        inspection_time = serializer.instance.inspection_time
        if monitoring_point_id and inspection_time:
            health_score_service.recalculate_on_data_change(monitoring_point_id, inspection_time.date())
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    @action(detail=False, methods=['get'])
    def today(self, request):
        """获取今日采样记录"""
        today = timezone.now().date()
        start_dt = datetime.combine(today, datetime.min.time())
        end_dt = start_dt + timedelta(days=1)
        queryset = self.get_queryset().filter(
            inspection_time__gte=start_dt,
            inspection_time__lt=end_dt
        )
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def my_records(self, request):
        """获取当前用户提交的采样记录"""
        queryset = self.get_queryset().filter(inspector=request.user)
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


class CalibrationRecordViewSet(viewsets.ModelViewSet):
    """校准记录管理"""
    queryset = CalibrationRecord.objects.all().select_related(
        'monitoring_point', 'calibrator'
    ).order_by('-calibration_time')
    permission_classes = [IsAuthenticated, CanSubmitRecords]
    filterset_fields = ['monitoring_point_id', 'calibrator_id', 'calibration_medium']
    search_fields = ['monitoring_point__code', 'monitoring_point__name', 'calibration_medium', 'calibrator__real_name']
    http_method_names = ['get', 'post', 'head', 'options']

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return CalibrationRecordCreateSerializer
        return CalibrationRecordSerializer

    def get_queryset(self):
        queryset = super().get_queryset()

        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')

        if date_from:
            start_dt = datetime.strptime(date_from, '%Y-%m-%d')
            queryset = queryset.filter(calibration_time__gte=start_dt)
        if date_to:
            end_dt = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            queryset = queryset.filter(calibration_time__lt=end_dt)

        return queryset

    def create(self, request, *args, **kwargs):
        """提交校准记录"""
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        monitoring_point_id = serializer.instance.monitoring_point_id
        calibration_time = serializer.instance.calibration_time
        if monitoring_point_id and calibration_time:
            health_score_service.recalculate_on_data_change(monitoring_point_id, calibration_time.date())
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    @action(detail=False, methods=['get'])
    def today(self, request):
        """获取今日校准记录"""
        today = timezone.now().date()
        start_dt = datetime.combine(today, datetime.min.time())
        end_dt = start_dt + timedelta(days=1)
        queryset = self.get_queryset().filter(
            calibration_time__gte=start_dt,
            calibration_time__lt=end_dt
        )
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """校准记录汇总"""
        date_from = request.query_params.get('date_from')
        date_to = request.query_params.get('date_to', timezone.now().date().isoformat())
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        queryset = self.get_queryset()
        if date_from:
            queryset = queryset.filter(calibration_time__gte=datetime.strptime(date_from, '%Y-%m-%d'))
        queryset = queryset.filter(calibration_time__lt=datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1))
        if monitoring_point_id:
            queryset = queryset.filter(monitoring_point_id=monitoring_point_id)

        from django.db.models import Sum, Count
        summary = queryset.order_by().values('monitoring_point_id', 'monitoring_point__code', 'monitoring_point__name').annotate(
            total_amount=Sum('calibration_amount'),
            record_count=Count('id'),
            calibration_mediums=Count('calibration_medium', distinct=True)
        )

        return Response(list(summary))


class MaintenanceRecordViewSet(viewsets.ModelViewSet):
    """维护记录管理"""
    queryset = MaintenanceRecord.objects.all().select_related(
        'monitoring_point', 'maintainer'
    ).order_by('-maintenance_time')
    permission_classes = [IsAuthenticated, CanSubmitRecords]
    filterset_fields = ['monitoring_point_id', 'maintainer_id', 'maintenance_type']
    search_fields = ['monitoring_point__code', 'monitoring_point__name', 'maintainer__real_name', 'reagent_used']
    http_method_names = ['get', 'post', 'head', 'options']

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return MaintenanceRecordCreateSerializer
        return MaintenanceRecordSerializer

    def get_queryset(self):
        queryset = super().get_queryset()

        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')

        if date_from:
            start_dt = datetime.strptime(date_from, '%Y-%m-%d')
            queryset = queryset.filter(maintenance_time__gte=start_dt)
        if date_to:
            end_dt = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            queryset = queryset.filter(maintenance_time__lt=end_dt)

        return queryset

    def create(self, request, *args, **kwargs):
        """提交维护记录"""
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        monitoring_point_id = serializer.instance.monitoring_point_id
        maintenance_time = serializer.instance.maintenance_time
        if monitoring_point_id and maintenance_time:
            health_score_service.recalculate_on_data_change(monitoring_point_id, maintenance_time.date())
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    @action(detail=False, methods=['get'])
    def today(self, request):
        """获取今日维护记录"""
        today = timezone.now().date()
        start_dt = datetime.combine(today, datetime.min.time())
        end_dt = start_dt + timedelta(days=1)
        queryset = self.get_queryset().filter(
            maintenance_time__gte=start_dt,
            maintenance_time__lt=end_dt
        )
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


class IncidentViewSet(viewsets.ModelViewSet):
    """质量异常管理"""
    queryset = Incident.objects.all().select_related(
        'monitoring_point', 'reporter', 'handler'
    ).prefetch_related('updates__operator').order_by('-incident_time')
    permission_classes = [IsAuthenticated, CanSubmitRecords]
    filterset_fields = ['monitoring_point_id', 'reporter_id', 'handler_id', 'severity', 'status']
    search_fields = ['title', 'description', 'monitoring_point__code', 'monitoring_point__name', 'reporter__real_name']
    http_method_names = ['get', 'post', 'head', 'options']

    def get_serializer_class(self):
        if self.action in ['create']:
            return IncidentCreateSerializer
        if self.action in ['update', 'partial_update']:
            return IncidentStatusUpdateSerializer
        return IncidentSerializer

    def get_queryset(self):
        queryset = super().get_queryset()

        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')

        if date_from:
            start_dt = datetime.strptime(date_from, '%Y-%m-%d')
            queryset = queryset.filter(incident_time__gte=start_dt)
        if date_to:
            end_dt = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            queryset = queryset.filter(incident_time__lt=end_dt)

        return queryset

    def create(self, request, *args, **kwargs):
        """上报质量异常"""
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        monitoring_point_id = serializer.instance.monitoring_point_id
        incident_time = serializer.instance.incident_time
        if monitoring_point_id and incident_time:
            health_score_service.recalculate_on_data_change(monitoring_point_id, incident_time.date())
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def update(self, request, *args, **kwargs):
        """更新事件状态（处理事件）"""
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        monitoring_point_id = instance.monitoring_point_id
        incident_date = instance.incident_time.date()
        serializer = self.get_serializer(instance, data=request.data, partial=partial, context={'request': request})
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        health_score_service.recalculate_on_data_change(monitoring_point_id, incident_date)
        from django.utils import timezone
        today = timezone.now().date()
        if incident_date != today:
            health_score_service.recalculate_on_data_change(monitoring_point_id, today)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def open(self, request):
        """获取所有待处理和处理中的事件"""
        queryset = self.get_queryset().filter(status__in=['OPEN', 'IN_PROGRESS'])
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def my_reported(self, request):
        """获取我上报的事件"""
        queryset = self.get_queryset().filter(reporter=request.user)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def my_handled(self, request):
        """获取我处理的事件"""
        queryset = self.get_queryset().filter(handler=request.user)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def update_status(self, request, pk=None):
        """更新事件状态"""
        instance = self.get_object()
        monitoring_point_id = instance.monitoring_point_id
        incident_date = instance.incident_time.date()
        serializer = IncidentStatusUpdateSerializer(
            instance, data=request.data, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        health_score_service.recalculate_on_data_change(monitoring_point_id, incident_date)
        from django.utils import timezone
        today = timezone.now().date()
        if incident_date != today:
            health_score_service.recalculate_on_data_change(monitoring_point_id, today)
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def timeline(self, request, pk=None):
        """获取事件完整时间线"""
        from .services import snapshot_service
        timeline_data = snapshot_service.get_incident_timeline(pk)
        if timeline_data is None:
            return Response({'error': '事件不存在'}, status=status.HTTP_404_NOT_FOUND)
        return Response(timeline_data)
