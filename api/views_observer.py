"""
质量分析员查询接口
权限：所有登录用户可访问，无写入权限
包含：历史快照查询、时间轴回滚、差异对比、趋势分析、数据质量日报导出
"""
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from django.utils import timezone
from datetime import datetime, timedelta, date
from .models import (
    MonitoringPoint, HealthScoreRecord, HealthScoreDetail
)
from .serializers import (
    MonitoringPointSerializer, HealthScoreRecordSerializer,
    HealthScoreRecordListSerializer, HealthScoreDetailSerializer,
    HealthScoreManualAdjustSerializer
)
from .permissions import CanViewReports, CanExportReports, IsAdmin
from .services import snapshot_service, health_score_service
from .export_service import export_service


class SnapshotViewSet(viewsets.GenericViewSet):
    """快照查询接口 - 核心的时间轴回滚与快照功能"""
    permission_classes = [IsAuthenticated, CanViewReports]
    queryset = MonitoringPoint.objects.none()

    def list(self, request, *args, **kwargs):
        """默认返回今日快照
        """
        return self.today(request)

    @action(detail=False, methods=['get'])
    def daily(self, request):
        """
        获取指定日期的监测点状态快照
        参数:
            date: 日期 (YYYY-MM-DD)，默认今日
            monitoring_point_id: 监测点ID，可选，不填则返回所有监测点
            with_comparison: 是否返回与前一日的对比 (true/false)
        """
        target_date = request.query_params.get('date', timezone.now().date().isoformat())
        monitoring_point_id = request.query_params.get('monitoring_point_id')
        with_comparison = request.query_params.get('with_comparison', 'false').lower() == 'true'

        try:
            if isinstance(target_date, str):
                target_date_obj = datetime.strptime(target_date, '%Y-%m-%d').date()
            else:
                target_date_obj = target_date
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        snapshot = snapshot_service.calculate_daily_snapshot(target_date_obj, monitoring_point_id)

        result = {
            'snapshot': snapshot,
            'generated_at': timezone.now().isoformat()
        }

        if with_comparison:
            prev_date = target_date_obj - timedelta(days=1)
            prev_snapshot = snapshot_service.calculate_daily_snapshot(prev_date, monitoring_point_id)
            comparison = snapshot_service.compare_snapshots(prev_date, target_date_obj, monitoring_point_id)
            result['previous_snapshot'] = prev_snapshot
            result['comparison'] = comparison

        return Response(result)

    @action(detail=False, methods=['get'])
    def today(self, request):
        """获取今日快照（快捷方式）"""
        target_date = timezone.now().date()
        monitoring_point_id = request.query_params.get('monitoring_point_id')
        snapshot = snapshot_service.calculate_daily_snapshot(target_date, monitoring_point_id)
        return Response({
            'snapshot': snapshot,
            'generated_at': timezone.now().isoformat()
        })

    @action(detail=False, methods=['get'])
    def compare(self, request):
        """
        对比两个日期的快照差异
        参数:
            date1: 第一个日期 (YYYY-MM-DD)
            date2: 第二个日期 (YYYY-MM-DD)
            monitoring_point_id: 监测点ID，可选
        """
        date1 = request.query_params.get('date1')
        date2 = request.query_params.get('date2')
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        if not date1 or not date2:
            return Response(
                {'error': '必须提供 date1 和 date2 参数'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            date1_obj = datetime.strptime(date1, '%Y-%m-%d').date()
            date2_obj = datetime.strptime(date2, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        comparison = snapshot_service.compare_snapshots(date1_obj, date2_obj, monitoring_point_id)
        return Response(comparison)

    @action(detail=False, methods=['get'])
    def trend(self, request):
        """
        获取指定时间范围内的趋势数据
        参数:
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)，默认今日
            monitoring_point_id: 监测点ID，可选
            metric: 指标，可选值:
                completion_rate (采样完成率, 默认)
                open_incidents (待处理事件数)
                abnormal_count (异常总数)
                calibration_count (校准次数)
                maintenance_count (维护次数)
        """
        end_date = request.query_params.get('end_date', timezone.now().date().isoformat())
        start_date = request.query_params.get('start_date')
        monitoring_point_id = request.query_params.get('monitoring_point_id')
        metric = request.query_params.get('metric', 'completion_rate')

        if not start_date:
            return Response(
                {'error': '必须提供 start_date 参数'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
            end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if start_date_obj > end_date_obj:
            return Response(
                {'error': 'start_date 不能晚于 end_date'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        valid_metrics = ['completion_rate', 'open_incidents', 'abnormal_count', 'calibration_count', 'maintenance_count']
        if metric not in valid_metrics:
            return Response(
                {'error': f'无效的 metric 参数，可选值: {valid_metrics}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        trend_data = snapshot_service.get_trend_data(start_date_obj, end_date_obj, monitoring_point_id, metric)
        return Response(trend_data)

    @action(detail=False, methods=['get'])
    def weekly_trend(self, request):
        """获取过去7天的趋势（快捷方式）"""
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=6)
        monitoring_point_id = request.query_params.get('monitoring_point_id')
        metric = request.query_params.get('metric', 'completion_rate')

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        trend_data = snapshot_service.get_trend_data(start_date, end_date, monitoring_point_id, metric)
        return Response(trend_data)

    @action(detail=False, methods=['get'])
    def incident_timeline(self, request):
        """
        获取质量异常的完整时间线
        参数:
            incident_id: 事件ID
        """
        incident_id = request.query_params.get('incident_id')
        if not incident_id:
            return Response(
                {'error': '必须提供 incident_id 参数'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            incident_id = int(incident_id)
        except (ValueError, TypeError):
            return Response(
                {'error': 'incident_id 必须是整数'},
                status=status.HTTP_400_BAD_REQUEST
            )

        timeline_data = snapshot_service.get_incident_timeline(incident_id)
        if timeline_data is None:
            return Response(
                {'error': '事件不存在'},
                status=status.HTTP_404_NOT_FOUND
            )
        return Response(timeline_data)

    @action(detail=False, methods=['get'])
    def rollback(self, request):
        """
        时间轴回滚 - 获取指定历史日期的完整状态
        与 daily 类似，但会同时返回与当前状态的对比
        参数:
            date: 历史日期 (YYYY-MM-DD)
            monitoring_point_id: 监测点ID，可选
        """
        target_date = request.query_params.get('date')
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        if not target_date:
            return Response(
                {'error': '必须提供 date 参数'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            target_date_obj = datetime.strptime(target_date, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        today = timezone.now().date()
        historical_snapshot = snapshot_service.calculate_daily_snapshot(target_date_obj, monitoring_point_id)
        current_snapshot = snapshot_service.calculate_daily_snapshot(today, monitoring_point_id)
        comparison = snapshot_service.compare_snapshots(target_date_obj, today, monitoring_point_id)

        return Response({
            'historical_date': target_date_obj.isoformat(),
            'current_date': today.isoformat(),
            'historical_snapshot': historical_snapshot,
            'current_snapshot': current_snapshot,
            'comparison': comparison
        })


class ReportViewSet(viewsets.GenericViewSet):
    """报表导出接口"""
    permission_classes = [IsAuthenticated, CanExportReports]
    queryset = MonitoringPoint.objects.none()

    def list(self, request, *args, **kwargs):
        """默认导出今日Excel数据质量日报
        """
        return self.daily(request)

    @action(detail=False, methods=['get'])
    def daily(self, request):
        """
        导出数据质量日报
        参数:
            date: 日期 (YYYY-MM-DD)，默认今日
            file_format: 格式，可选 excel 或 pdf，默认 excel
            monitoring_point_id: 监测点ID，可选
        """
        target_date = request.query_params.get('date', timezone.now().date().isoformat())
        format_type = request.query_params.get('file_format', 'excel').lower()
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        try:
            target_date_obj = datetime.strptime(target_date, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if format_type not in ['excel', 'pdf']:
            return Response(
                {'error': '格式只能是 excel 或 pdf'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        return export_service.export_daily_report(target_date_obj, format_type, monitoring_point_id)

    @action(detail=False, methods=['get'])
    def weekly(self, request):
        """
        导出数据质量周报（汇总过去7天的数据）
        参数:
            end_date: 结束日期 (YYYY-MM-DD)，默认今日
            file_format: 格式，可选 excel 或 pdf，默认 excel
            monitoring_point_id: 监测点ID，可选
        """
        end_date = request.query_params.get('end_date', timezone.now().date().isoformat())
        format_type = request.query_params.get('file_format', 'excel').lower()
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        try:
            end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if format_type not in ['excel', 'pdf']:
            return Response(
                {'error': '格式只能是 excel 或 pdf'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        from .export_service import export_service
        return export_service.export_weekly_report(end_date_obj, format_type, monitoring_point_id)

    @action(detail=False, methods=['get'])
    def available_dates(self, request):
        """
        获取有数据的日期列表
        参数:
            start_date: 开始日期，可选
            end_date: 结束日期，可选
        """
        from .models import InspectionRecord, CalibrationRecord, MaintenanceRecord, Incident
        from django.db.models import DateField
        from django.db.models.functions import Cast

        end_date = request.query_params.get('end_date', timezone.now().date().isoformat())
        start_date = request.query_params.get('start_date', (timezone.now().date() - timedelta(days=30)).isoformat())

        try:
            start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
            end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        dates = set()

        models_to_check = [
            (InspectionRecord, 'inspection_time'),
            (CalibrationRecord, 'calibration_time'),
            (MaintenanceRecord, 'maintenance_time'),
            (Incident, 'incident_time'),
        ]

        for model, field_name in models_to_check:
            queryset = model.objects.filter(
                **{f'{field_name}__date__gte': start_date_obj, f'{field_name}__date__lte': end_date_obj}
            ).annotate(
                date=Cast(field_name, output_field=DateField())
            ).values_list('date', flat=True).distinct()

            for d in queryset:
                if isinstance(d, date):
                    dates.add(d.isoformat())

        return Response({
            'start_date': start_date,
            'end_date': end_date,
            'available_dates': sorted(list(dates), reverse=True),
            'count': len(dates)
        })


class DashboardView(APIView):
    """仪表板数据接口 - 首页概览"""
    permission_classes = [IsAuthenticated, CanViewReports]

    def get(self, request):
        """获取仪表板概览数据"""
        today = timezone.now().date()
        yesterday = today - timedelta(days=1)

        today_snapshot = snapshot_service.calculate_daily_snapshot(today)
        yesterday_snapshot = snapshot_service.calculate_daily_snapshot(yesterday)

        week_start = today - timedelta(days=6)
        week_trend = snapshot_service.get_trend_data(week_start, today, None, 'completion_rate')

        health_score_summary = health_score_service.get_dashboard_summary(today)
        health_score_trend = health_score_service.get_score_trend(week_start, today)

        from .models import Incident
        open_incidents = Incident.objects.filter(status__in=['OPEN', 'IN_PROGRESS']).count()
        high_priority = Incident.objects.filter(
            status__in=['OPEN', 'IN_PROGRESS'],
            severity__in=['HIGH', 'CRITICAL']
        ).count()

        return Response({
            'today': today.isoformat(),
            'today_snapshot': today_snapshot,
            'yesterday_snapshot': yesterday_snapshot,
            'weekly_trend': week_trend,
            'open_incidents': open_incidents,
            'high_priority_incidents': high_priority,
            'health_score_summary': health_score_summary,
            'health_score_trend': health_score_trend,
        })


class HealthScoreViewSet(viewsets.GenericViewSet):
    """质量评分查看接口 - 质量分析员可查看筛选，平台配置员可手动调整"""
    permission_classes = [IsAuthenticated, CanViewReports]
    queryset = HealthScoreRecord.objects.none()

    def get_queryset(self):
        return HealthScoreRecord.objects.all().select_related('monitoring_point').order_by('-score_date', 'monitoring_point__code')

    def list(self, request, *args, **kwargs):
        """
        获取质量评分记录列表
        参数:
            date: 指定日期 (YYYY-MM-DD)
            date_from: 开始日期
            date_to: 结束日期
            monitoring_point_id: 监测点ID
            risk_level: 风险等级 (EXCELLENT/GOOD/NORMAL/WARNING/DANGER)
        """
        queryset = self.get_queryset()

        target_date = request.query_params.get('date')
        date_from = request.query_params.get('date_from')
        date_to = request.query_params.get('date_to')
        monitoring_point_id = request.query_params.get('monitoring_point_id')
        risk_level = request.query_params.get('risk_level')

        if target_date:
            try:
                date_obj = datetime.strptime(target_date, '%Y-%m-%d').date()
                queryset = queryset.filter(score_date=date_obj)
            except ValueError:
                return Response(
                    {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if date_from:
            try:
                date_obj = datetime.strptime(date_from, '%Y-%m-%d').date()
                queryset = queryset.filter(score_date__gte=date_obj)
            except ValueError:
                return Response(
                    {'error': '日期格式错误'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if date_to:
            try:
                date_obj = datetime.strptime(date_to, '%Y-%m-%d').date()
                queryset = queryset.filter(score_date__lte=date_obj)
            except ValueError:
                return Response(
                    {'error': '日期格式错误'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if monitoring_point_id:
            try:
                queryset = queryset.filter(monitoring_point_id=int(monitoring_point_id))
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if risk_level:
            queryset = queryset.filter(risk_level=risk_level)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = HealthScoreRecordListSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = HealthScoreRecordListSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def today(self, request):
        """获取今日所有监测点的质量评分"""
        today = timezone.now().date()
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        records = HealthScoreRecord.objects.filter(
            score_date=today
        ).select_related('monitoring_point').order_by('monitoring_point__code')

        if monitoring_point_id:
            try:
                records = records.filter(monitoring_point_id=int(monitoring_point_id))
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if not records.exists():
            health_score_service.calculate_and_save_daily_scores(today, monitoring_point_id)
            records = HealthScoreRecord.objects.filter(
                score_date=today
            ).select_related('monitoring_point').order_by('monitoring_point__code')
            if monitoring_point_id:
                records = records.filter(monitoring_point_id=int(monitoring_point_id))

        serializer = HealthScoreRecordListSerializer(records, many=True)
        return Response({
            'date': today.isoformat(),
            'records': serializer.data
        })

    @action(detail=False, methods=['get'])
    def daily(self, request):
        """
        获取指定日期的质量评分
        参数:
            date: 日期 (YYYY-MM-DD)，默认今日
            monitoring_point_id: 监测点ID，可选
        """
        target_date = request.query_params.get('date', timezone.now().date().isoformat())
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        try:
            date_obj = datetime.strptime(target_date, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        records = HealthScoreRecord.objects.filter(
            score_date=date_obj
        ).select_related('monitoring_point').order_by('monitoring_point__code')

        if monitoring_point_id:
            try:
                records = records.filter(monitoring_point_id=int(monitoring_point_id))
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if not records.exists():
            health_score_service.calculate_and_save_daily_scores(date_obj, monitoring_point_id)
            records = HealthScoreRecord.objects.filter(
                score_date=date_obj
            ).select_related('monitoring_point').order_by('monitoring_point__code')
            if monitoring_point_id:
                records = records.filter(monitoring_point_id=int(monitoring_point_id))

        serializer = HealthScoreRecordSerializer(records, many=True)
        return Response({
            'date': date_obj.isoformat(),
            'records': serializer.data
        })

    @action(detail=True, methods=['get'])
    def details(self, request, pk=None):
        """获取单条评分记录的完整详情（含扣分明细）"""
        try:
            record = HealthScoreRecord.objects.select_related('monitoring_point').prefetch_related(
                'details__inspection_item', 'details__incident', 'details__operator'
            ).get(id=pk)
        except HealthScoreRecord.DoesNotExist:
            return Response(
                {'error': '评分记录不存在'},
                status=status.HTTP_404_NOT_FOUND
            )
        serializer = HealthScoreRecordSerializer(record)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def trend(self, request):
        """
        获取质量评分趋势数据
        参数:
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)，默认今日
            monitoring_point_id: 监测点ID，可选
        """
        end_date = request.query_params.get('end_date', timezone.now().date().isoformat())
        start_date = request.query_params.get('start_date')
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        if not start_date:
            return Response(
                {'error': '必须提供 start_date 参数'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
            end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if start_date_obj > end_date_obj:
            return Response(
                {'error': 'start_date 不能晚于 end_date'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        trend_data = health_score_service.get_score_trend(start_date_obj, end_date_obj, monitoring_point_id)
        return Response(trend_data)

    @action(detail=False, methods=['get'])
    def weekly_trend(self, request):
        """获取过去7天的评分趋势"""
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=6)
        monitoring_point_id = request.query_params.get('monitoring_point_id')

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        trend_data = health_score_service.get_score_trend(start_date, end_date, monitoring_point_id)
        return Response(trend_data)

    @action(detail=False, methods=['get'])
    def dashboard_summary(self, request):
        """获取仪表板质量评分汇总"""
        target_date = request.query_params.get('date')
        date_obj = None
        if target_date:
            try:
                date_obj = datetime.strptime(target_date, '%Y-%m-%d').date()
            except ValueError:
                return Response(
                    {'error': '日期格式错误'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        summary = health_score_service.get_dashboard_summary(date_obj)
        return Response(summary)

    @action(detail=False, methods=['post'])
    def recalculate(self, request):
        """
        重新计算指定日期的质量评分（仅平台配置员）
        参数:
            date: 日期 (YYYY-MM-DD)
            monitoring_point_id: 监测点ID，可选，不填则重算所有监测点
        """
        if not IsAdmin().has_permission(request, self):
            return Response(
                {'error': '仅平台配置员可执行此操作'},
                status=status.HTTP_403_FORBIDDEN
            )

        target_date = request.data.get('date', timezone.now().date().isoformat())
        monitoring_point_id = request.data.get('monitoring_point_id')

        try:
            date_obj = datetime.strptime(target_date, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'error': '日期格式错误，请使用 YYYY-MM-DD 格式'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monitoring_point_id:
            try:
                monitoring_point_id = int(monitoring_point_id)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        records = health_score_service.calculate_and_save_daily_scores(date_obj, monitoring_point_id)
        serializer = HealthScoreRecordListSerializer(records, many=True)
        return Response({
            'message': '评分重算成功',
            'date': date_obj.isoformat(),
            'records_count': len(records),
            'records': serializer.data
        })

    @action(detail=True, methods=['post'])
    def manual_adjust(self, request, pk=None):
        """
        手动调整评分（仅平台配置员）
        参数:
            score_value: 调整分值，正数加分，负数扣分
            description: 调整原因
        """
        if not IsAdmin().has_permission(request, self):
            return Response(
                {'error': '仅平台配置员可执行此操作'},
                status=status.HTTP_403_FORBIDDEN
            )

        try:
            record = HealthScoreRecord.objects.get(id=pk)
        except HealthScoreRecord.DoesNotExist:
            return Response(
                {'error': '评分记录不存在'},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = HealthScoreManualAdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        score_value = serializer.validated_data['score_value']
        description = serializer.validated_data['description']

        from .models import HealthScoreDetail
        detail_type = 'ADDITION' if score_value >= 0 else 'DEDUCTION'

        HealthScoreDetail.objects.create(
            score_record=record,
            score_type=detail_type,
            source_type='manual_adjust',
            score_value=abs(score_value),
            description=description,
            rectification_status='rectified',
            rectified_at=timezone.now(),
            operator=request.user,
        )

        if score_value >= 0:
            record.addition += score_value
        else:
            record.deduction += abs(score_value)

        record.total_score = round(max(0, min(100, record.base_score - record.deduction + record.addition)), 2)
        record.risk_level = health_score_service._get_risk_level(record.total_score)
        record.save()

        return Response({
            'message': '评分调整成功',
            'record_id': record.id,
            'new_score': record.total_score,
            'risk_level': record.risk_level
        })


class HealthScoreDetailViewSet(viewsets.GenericViewSet):
    """质量评分明细查看接口 - 用于查看扣分原因和整改状态"""
    permission_classes = [IsAuthenticated, CanViewReports]
    queryset = HealthScoreDetail.objects.none()

    def list(self, request, *args, **kwargs):
        """
        获取评分明细列表
        参数:
            score_record_id: 评分记录ID
            source_type: 来源类型
            rectification_status: 整改状态 (pending/rectified)
            monitoring_point_id: 监测点ID
            date: 日期 (YYYY-MM-DD)
        """
        queryset = HealthScoreDetail.objects.all().select_related(
            'score_record__monitoring_point', 'inspection_item', 'incident', 'operator'
        ).order_by('-created_at')

        score_record_id = request.query_params.get('score_record_id')
        source_type = request.query_params.get('source_type')
        rectification_status = request.query_params.get('rectification_status')
        monitoring_point_id = request.query_params.get('monitoring_point_id')
        target_date = request.query_params.get('date')

        if score_record_id:
            try:
                queryset = queryset.filter(score_record_id=int(score_record_id))
            except (ValueError, TypeError):
                return Response(
                    {'error': 'score_record_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if source_type:
            queryset = queryset.filter(source_type=source_type)

        if rectification_status:
            queryset = queryset.filter(rectification_status=rectification_status)

        if monitoring_point_id:
            try:
                queryset = queryset.filter(score_record__monitoring_point_id=int(monitoring_point_id))
            except (ValueError, TypeError):
                return Response(
                    {'error': 'monitoring_point_id 必须是整数'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if target_date:
            try:
                date_obj = datetime.strptime(target_date, '%Y-%m-%d').date()
                queryset = queryset.filter(score_record__score_date=date_obj)
            except ValueError:
                return Response(
                    {'error': '日期格式错误'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = HealthScoreDetailSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = HealthScoreDetailSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def update_rectification(self, request, pk=None):
        """
        更新整改状态（平台配置员或数据采集员）
        参数:
            rectification_status: 整改状态
        """
        if not CanExportReports and not request.user.role == 'FIELD_WORKER':
            pass

        try:
            detail = HealthScoreDetail.objects.get(id=pk)
        except HealthScoreDetail.DoesNotExist:
            return Response(
                {'error': '评分明细不存在'},
                status=status.HTTP_404_NOT_FOUND
            )

        new_status = request.data.get('rectification_status')
        if not new_status:
            return Response(
                {'error': '必须提供 rectification_status'},
                status=status.HTTP_400_BAD_REQUEST
            )

        detail.rectification_status = new_status
        if new_status == 'rectified':
            detail.rectified_at = timezone.now()
            detail.operator = request.user
        detail.save()

        serializer = HealthScoreDetailSerializer(detail)
        return Response(serializer.data)
