"""
快照计算核心服务
核心逻辑：按日期从记录表中动态计算出该日期的状态，使用内存汇总避免频繁数据库聚合
"""
from datetime import datetime, timedelta, date as date_type
from django.db.models import Count, Sum, Q, F
from django.utils import timezone
from collections import defaultdict
from .models import (
    MonitoringPoint, InspectionItem, InspectionRecord, InspectionItemValue,
    CalibrationRecord, MaintenanceRecord, Incident, IncidentUpdate, DailySnapshot
)


class SnapshotService:
    """快照计算服务"""

    @staticmethod
    def _get_date_range(target_date):
        """获取日期的时间范围：当天 00:00:00 到次日 00:00:00"""
        if isinstance(target_date, str):
            target_date = datetime.strptime(target_date, '%Y-%m-%d').date()
        start_dt = datetime.combine(target_date, datetime.min.time())
        end_dt = start_dt + timedelta(days=1)
        start_dt = timezone.make_aware(start_dt)
        end_dt = timezone.make_aware(end_dt)
        return target_date, start_dt, end_dt

    @staticmethod
    def _get_active_monitoring_points():
        """获取所有活跃的监测点"""
        return MonitoringPoint.objects.filter(is_active=True).order_by('code')

    @staticmethod
    def _get_active_inspection_items():
        """获取所有活跃的传感指标"""
        return InspectionItem.objects.filter(is_active=True).order_by('sort_order', 'code')

    @classmethod
    def calculate_daily_snapshot(cls, target_date, monitoring_point_id=None):
        target_date, start_dt, end_dt = cls._get_date_range(target_date)
        monitoring_point_filter_key = str(monitoring_point_id) if monitoring_point_id else 'all'

        today = timezone.now().date()
        if target_date < today:
            saved_snapshot = DailySnapshot.objects.filter(
                snapshot_date=target_date,
                monitoring_point_filter_key=monitoring_point_filter_key
            ).first()
            if saved_snapshot:
                return saved_snapshot.data

            snapshot = cls._calculate_daily_snapshot(target_date, start_dt, end_dt, monitoring_point_id)
            saved_snapshot, _ = DailySnapshot.objects.get_or_create(
                snapshot_date=target_date,
                monitoring_point_filter_key=monitoring_point_filter_key,
                defaults={'data': snapshot}
            )
            return saved_snapshot.data

        snapshot = cls._calculate_daily_snapshot(target_date, start_dt, end_dt, monitoring_point_id)
        if target_date == today:
            DailySnapshot.objects.update_or_create(
                snapshot_date=target_date,
                monitoring_point_filter_key=monitoring_point_filter_key,
                defaults={'data': snapshot}
            )
        return snapshot

    @classmethod
    def _calculate_daily_snapshot(cls, target_date, start_dt, end_dt, monitoring_point_id=None):
        """
        计算指定日期的快照
        核心逻辑：
        1. 查询当日所有相关记录（采样、校准、维护、异常）
        2. 内存中按监测点汇总统计
        3. 计算采样完成率（完成的传感指标数 / 总传感指标数）
        4. 返回每个监测点的完整状态快照

        注意：使用 select_related 和 prefetch_related 优化查询，然后在内存中聚合
        """
        monitoring_points = cls._get_active_monitoring_points()
        if monitoring_point_id:
            monitoring_points = monitoring_points.filter(id=monitoring_point_id)

        monitoring_point_ids = list(monitoring_points.values_list('id', flat=True))

        if not monitoring_point_ids:
            return {
                'date': target_date.isoformat(),
                'total_monitoring_points': 0,
                'snapshot_time': timezone.now().isoformat(),
                'monitoring_point_snapshots': []
            }

        total_inspection_items = cls._get_active_inspection_items().count()

        inspection_records = InspectionRecord.objects.filter(
            monitoring_point_id__in=monitoring_point_ids,
            inspection_time__gte=start_dt,
            inspection_time__lt=end_dt
        ).select_related('monitoring_point', 'inspector').prefetch_related(
            'item_values__inspection_item'
        )

        calibration_records = CalibrationRecord.objects.filter(
            monitoring_point_id__in=monitoring_point_ids,
            calibration_time__gte=start_dt,
            calibration_time__lt=end_dt
        ).select_related('monitoring_point', 'calibrator')

        maintenance_records = MaintenanceRecord.objects.filter(
            monitoring_point_id__in=monitoring_point_ids,
            maintenance_time__gte=start_dt,
            maintenance_time__lt=end_dt
        ).select_related('monitoring_point', 'maintainer')

        incidents = Incident.objects.filter(
            monitoring_point_id__in=monitoring_point_ids
        ).filter(
            incident_time__lt=end_dt
        ).select_related('monitoring_point', 'reporter', 'handler').prefetch_related('updates')

        inspection_by_point = defaultdict(list)
        for record in inspection_records:
            inspection_by_point[record.monitoring_point_id].append(record)

        calibration_by_point = defaultdict(list)
        for record in calibration_records:
            calibration_by_point[record.monitoring_point_id].append(record)

        maintenance_by_point = defaultdict(list)
        for record in maintenance_records:
            maintenance_by_point[record.monitoring_point_id].append(record)

        incidents_by_point = defaultdict(list)
        for incident in incidents:
            status_at_date = cls._get_incident_status_at_date(incident, target_date)
            if status_at_date:
                incidents_by_point[incident.monitoring_point_id].append({
                    'incident': incident,
                    'status_at_date': status_at_date
                })

        monitoring_point_snapshots = []
        for monitoring_point in monitoring_points:
            monitoring_point_inspections = inspection_by_point.get(monitoring_point.id, [])
            monitoring_point_calibrations = calibration_by_point.get(monitoring_point.id, [])
            monitoring_point_maintenances = maintenance_by_point.get(monitoring_point.id, [])
            monitoring_point_incidents_data = incidents_by_point.get(monitoring_point.id, [])

            completed_item_count = 0
            abnormal_items = []
            inspected_items_set = set()

            for record in monitoring_point_inspections:
                for item_value in record.item_values.all():
                    if item_value.inspection_item_id not in inspected_items_set:
                        inspected_items_set.add(item_value.inspection_item_id)
                        completed_item_count += 1
                    if item_value.is_abnormal:
                        abnormal_items.append({
                            'inspection_item_id': item_value.inspection_item_id,
                            'inspection_item_code': item_value.inspection_item.code,
                            'inspection_item_name': item_value.inspection_item.name,
                            'value': item_value.get_display_value(),
                            'record_time': record.inspection_time.isoformat()
                        })

            inspection_completion_rate = 0.0
            if total_inspection_items > 0:
                inspection_completion_rate = round(completed_item_count / total_inspection_items * 100, 2)

            total_calibration_amount = sum(r.calibration_amount for r in monitoring_point_calibrations)

            open_incidents = []
            in_progress_incidents = []
            resolved_incidents = []
            new_incidents_today = []

            for data in monitoring_point_incidents_data:
                incident = data['incident']
                status = data['status_at_date']

                incident_info = {
                    'id': incident.id,
                    'title': incident.title,
                    'description': incident.description,
                    'severity': incident.severity,
                    'severity_display': incident.get_severity_display(),
                    'status': status,
                    'status_display': dict(Incident.Status.choices)[status],
                    'incident_time': incident.incident_time.isoformat(),
                    'reporter_name': incident.reporter.real_name,
                }

                is_new_today = start_dt <= incident.incident_time < end_dt

                if status in [Incident.Status.OPEN, Incident.Status.IN_PROGRESS]:
                    if is_new_today:
                        new_incidents_today.append(incident_info)
                    if status == Incident.Status.OPEN:
                        open_incidents.append(incident_info)
                    else:
                        in_progress_incidents.append(incident_info)
                elif status in [Incident.Status.RESOLVED, Incident.Status.CLOSED]:
                    if is_new_today or (incident.resolved_time and
                                        start_dt <= incident.resolved_time < end_dt):
                        resolved_incidents.append(incident_info)

            total_abnormal_count = len(abnormal_items) + len(new_incidents_today)

            monitoring_point_snapshot = {
                'monitoring_point_id': monitoring_point.id,
                'monitoring_point_code': monitoring_point.code,
                'monitoring_point_name': monitoring_point.name,
                'data_domain': monitoring_point.data_domain,
                'current_count': monitoring_point.current_count,
                'capacity': monitoring_point.capacity,
                'health_score': None,
                'inspection': {
                    'total_items': total_inspection_items,
                    'completed_items': completed_item_count,
                    'completion_rate': inspection_completion_rate,
                    'inspection_count': len(monitoring_point_inspections),
                    'inspectors': list(set(r.inspector.real_name for r in monitoring_point_inspections)),
                    'abnormal_items': abnormal_items,
                    'abnormal_count': len(abnormal_items)
                },
                'calibration': {
                    'calibration_count': len(monitoring_point_calibrations),
                    'total_calibration_amount': round(total_calibration_amount, 2),
                    'calibration_mediums': list(set(r.calibration_medium for r in monitoring_point_calibrations)),
                    'last_calibration_time': max(
                        (r.calibration_time for r in monitoring_point_calibrations),
                        default=None
                    ).isoformat() if monitoring_point_calibrations else None
                },
                'maintenance': {
                    'maintenance_count': len(monitoring_point_maintenances),
                    'maintenance_types': list(set(r.get_maintenance_type_display() for r in monitoring_point_maintenances)),
                    'total_duration_minutes': sum(r.duration_minutes for r in monitoring_point_maintenances),
                    'last_maintenance_time': max(
                        (r.maintenance_time for r in monitoring_point_maintenances),
                        default=None
                    ).isoformat() if monitoring_point_maintenances else None
                },
                'incidents': {
                    'open_count': len(open_incidents),
                    'in_progress_count': len(in_progress_incidents),
                    'resolved_today_count': len(resolved_incidents),
                    'new_today_count': len(new_incidents_today),
                    'total_abnormal_count': total_abnormal_count,
                    'open_incidents': open_incidents,
                    'in_progress_incidents': in_progress_incidents,
                    'resolved_today_incidents': resolved_incidents,
                    'new_today_incidents': new_incidents_today,
                },
                'overall_status': cls._calculate_overall_status(
                    inspection_completion_rate,
                    len(open_incidents),
                    len(abnormal_items)
                )
            }
            from .models import HealthScoreRecord
            try:
                score_record = HealthScoreRecord.objects.filter(
                    score_date=target_date,
                    monitoring_point_id=monitoring_point.id
                ).first()
                if score_record:
                    monitoring_point_snapshot['health_score'] = {
                        'total_score': score_record.total_score,
                        'risk_level': score_record.risk_level,
                        'risk_level_display': score_record.get_risk_level_display(),
                        'deduction': score_record.deduction,
                        'addition': score_record.addition,
                    }
            except Exception:
                pass

            monitoring_point_snapshots.append(monitoring_point_snapshot)

        total_open_incidents = sum(s['incidents']['open_count'] for s in monitoring_point_snapshots)
        total_abnormal = sum(s['incidents']['total_abnormal_count'] for s in monitoring_point_snapshots)
        avg_completion_rate = round(
            sum(s['inspection']['completion_rate'] for s in monitoring_point_snapshots) / len(monitoring_point_snapshots),
            2
        ) if monitoring_point_snapshots else 0.0

        avg_health_score = 0.0
        health_score_count = 0
        risk_distribution = {}
        for s in monitoring_point_snapshots:
            if s['health_score'] and s['health_score']['total_score'] is not None:
                avg_health_score += s['health_score']['total_score']
                health_score_count += 1
                risk_level = s['health_score']['risk_level_display']
                risk_distribution[risk_level] = risk_distribution.get(risk_level, 0) + 1
        if health_score_count > 0:
            avg_health_score = round(avg_health_score / health_score_count, 2)

        return {
            'date': target_date.isoformat(),
            'total_monitoring_points': len(monitoring_point_snapshots),
            'snapshot_time': timezone.now().isoformat(),
            'average_inspection_completion_rate': avg_completion_rate,
            'total_open_incidents': total_open_incidents,
            'total_abnormal_count': total_abnormal,
            'average_health_score': avg_health_score,
            'health_score_risk_distribution': risk_distribution,
            'monitoring_point_snapshots': monitoring_point_snapshots
        }

    @staticmethod
    def _get_incident_status_at_date(incident, target_date):
        """
        计算质量异常在指定日期的状态
        通过 IncidentUpdate 记录来还原历史状态，确保快照准确
        """
        target_end = datetime.combine(target_date, datetime.max.time())
        target_end = timezone.make_aware(target_end)

        if incident.incident_time > target_end:
            return None

        last_update_before = None
        for update in incident.updates.all().order_by('created_at'):
            if update.created_at <= target_end:
                last_update_before = update

        if last_update_before:
            return last_update_before.new_status

        if incident.incident_time <= target_end:
            return Incident.Status.OPEN

        return None

    @staticmethod
    def _calculate_duration(incident):
        """计算事件持续时间（小时）"""
        if incident.resolved_time:
            duration = incident.resolved_time - incident.incident_time
            return round(duration.total_seconds() / 3600, 2)
        duration = timezone.now() - incident.incident_time
        return round(duration.total_seconds() / 3600, 2)

    @staticmethod
    def _calculate_overall_status(completion_rate, open_incidents, abnormal_items):
        """计算监测点整体状态"""
        if open_incidents > 0 or abnormal_items > 0:
            return 'WARNING'
        if completion_rate < 80:
            return 'ATTENTION'
        if completion_rate >= 100:
            return 'NORMAL'
        return 'PARTIAL'

    @classmethod
    def compare_snapshots(cls, date1, date2, monitoring_point_id=None):
        """
        对比两个日期的快照，返回差异
        用于：历史快照与当前数据差异对比、采样完成率变化趋势等
        """
        snapshot1 = cls.calculate_daily_snapshot(date1, monitoring_point_id)
        snapshot2 = cls.calculate_daily_snapshot(date2, monitoring_point_id)

        comparison = {
            'date1': snapshot1['date'],
            'date2': snapshot2['date'],
            'summary': {
                'completion_rate_change': round(
                    snapshot2['average_inspection_completion_rate'] - snapshot1['average_inspection_completion_rate'],
                    2
                ),
                'open_incidents_change': snapshot2['total_open_incidents'] - snapshot1['total_open_incidents'],
                'abnormal_count_change': snapshot2['total_abnormal_count'] - snapshot1['total_abnormal_count'],
            },
            'monitoring_point_comparisons': []
        }

        monitoring_point_map1 = {s['monitoring_point_id']: s for s in snapshot1['monitoring_point_snapshots']}
        monitoring_point_map2 = {s['monitoring_point_id']: s for s in snapshot2['monitoring_point_snapshots']}

        all_monitoring_point_ids = set(monitoring_point_map1.keys()) | set(monitoring_point_map2.keys())

        for monitoring_point_id in sorted(all_monitoring_point_ids):
            s1 = monitoring_point_map1.get(monitoring_point_id)
            s2 = monitoring_point_map2.get(monitoring_point_id)

            if not s1 or not s2:
                continue

            monitoring_point_comp = {
                'monitoring_point_id': monitoring_point_id,
                'monitoring_point_code': s2['monitoring_point_code'],
                'monitoring_point_name': s2['monitoring_point_name'],
                'differences': {
                    'inspection_completion_rate': {
                        'old': s1['inspection']['completion_rate'],
                        'new': s2['inspection']['completion_rate'],
                        'change': round(s2['inspection']['completion_rate'] - s1['inspection']['completion_rate'], 2)
                    },
                    'calibration_count': {
                        'old': s1['calibration']['calibration_count'],
                        'new': s2['calibration']['calibration_count'],
                        'change': s2['calibration']['calibration_count'] - s1['calibration']['calibration_count']
                    },
                    'maintenance_count': {
                        'old': s1['maintenance']['maintenance_count'],
                        'new': s2['maintenance']['maintenance_count'],
                        'change': s2['maintenance']['maintenance_count'] - s1['maintenance']['maintenance_count']
                    },
                    'open_incidents': {
                        'old': s1['incidents']['open_count'],
                        'new': s2['incidents']['open_count'],
                        'change': s2['incidents']['open_count'] - s1['incidents']['open_count']
                    },
                    'new_incidents': {
                        'old': s1['incidents']['new_today_count'],
                        'new': s2['incidents']['new_today_count'],
                        'change': s2['incidents']['new_today_count'] - s1['incidents']['new_today_count']
                    }
                },
                'status_changed': s1['overall_status'] != s2['overall_status'],
                'old_status': s1['overall_status'],
                'new_status': s2['overall_status']
            }
            comparison['monitoring_point_comparisons'].append(monitoring_point_comp)

        return comparison

    @classmethod
    def get_trend_data(cls, start_date, end_date, monitoring_point_id=None, metric='completion_rate'):
        """
        获取指定时间范围内的趋势数据
        用于展示变化趋势，如过去一周采样完成率的变化
        """
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()

        trend_data = []
        current_date = start_date

        while current_date <= end_date:
            snapshot = cls.calculate_daily_snapshot(current_date, monitoring_point_id)

            if metric == 'completion_rate':
                value = snapshot['average_inspection_completion_rate']
            elif metric == 'open_incidents':
                value = snapshot['total_open_incidents']
            elif metric == 'abnormal_count':
                value = snapshot['total_abnormal_count']
            elif metric == 'calibration_count':
                value = sum(s['calibration']['calibration_count'] for s in snapshot['monitoring_point_snapshots'])
            elif metric == 'maintenance_count':
                value = sum(s['maintenance']['maintenance_count'] for s in snapshot['monitoring_point_snapshots'])
            else:
                value = 0

            trend_data.append({
                'date': current_date.isoformat(),
                'value': value,
                'snapshot_summary': {
                    'average_completion_rate': snapshot['average_inspection_completion_rate'],
                    'total_open_incidents': snapshot['total_open_incidents'],
                    'total_abnormal_count': snapshot['total_abnormal_count'],
                    'total_monitoring_points': snapshot['total_monitoring_points']
                }
            })

            current_date += timedelta(days=1)

        return {
            'start_date': start_date.isoformat(),
            'end_date': end_date.isoformat(),
            'metric': metric,
            'trend_data': trend_data
        }

    @classmethod
    def get_incident_timeline(cls, incident_id):
        """
        获取质量异常的完整时间线
        展示从发生到关闭的全过程
        """
        try:
            incident = Incident.objects.select_related(
                'monitoring_point', 'reporter', 'handler'
            ).prefetch_related('updates__operator').get(id=incident_id)
        except Incident.DoesNotExist:
            return None

        timeline = []

        timeline.append({
            'timestamp': incident.incident_time.isoformat(),
            'event_type': 'CREATED',
            'event_description': '事件上报',
            'operator': incident.reporter.real_name,
            'details': {
                'title': incident.title,
                'description': incident.description,
                'severity': incident.severity,
                'severity_display': incident.get_severity_display(),
                'status': Incident.Status.OPEN,
                'status_display': '待处理'
            }
        })

        for update in incident.updates.order_by('created_at'):
            timeline.append({
                'timestamp': update.created_at.isoformat(),
                'event_type': 'STATUS_CHANGED',
                'event_description': f'{update.get_old_status_display()} → {update.get_new_status_display()}',
                'operator': update.operator.real_name,
                'details': {
                    'old_status': update.old_status,
                    'old_status_display': update.get_old_status_display(),
                    'new_status': update.new_status,
                    'new_status_display': update.get_new_status_display(),
                    'comment': update.comment
                }
            })

        if incident.resolved_time:
            timeline.append({
                'timestamp': incident.resolved_time.isoformat(),
                'event_type': 'RESOLVED',
                'event_description': '事件解决',
                'operator': incident.handler.real_name if incident.handler else '系统',
                'details': {
                    'resolution': incident.resolution,
                    'status': incident.status,
                    'status_display': incident.get_status_display()
                }
            })

        timeline.sort(key=lambda x: x['timestamp'])

        return {
            'incident_id': incident.id,
            'monitoring_point_code': incident.monitoring_point.code,
            'monitoring_point_name': incident.monitoring_point.name,
            'title': incident.title,
            'description': incident.description,
            'severity': incident.severity,
            'severity_display': incident.get_severity_display(),
            'current_status': incident.status,
            'current_status_display': incident.get_status_display(),
            'total_duration_hours': cls._calculate_duration(incident),
            'timeline': timeline
        }


snapshot_service = SnapshotService()


class HealthScoreService:
    """质量评分计算服务"""

    DEFAULT_DIMENSION_CONFIGS = [
        {'dimension_key': 'inspection_abnormal', 'weight': 30, 'sort_order': 1},
        {'dimension_key': 'open_incidents', 'weight': 25, 'sort_order': 2},
        {'dimension_key': 'calibration_completion', 'weight': 15, 'sort_order': 3},
        {'dimension_key': 'maintenance_completion', 'weight': 15, 'sort_order': 4},
        {'dimension_key': 'capacity_ratio', 'weight': 15, 'sort_order': 5},
    ]

    DEFAULT_RISK_THRESHOLDS = [
        {'risk_level': 'EXCELLENT', 'min_score': 90, 'max_score': 101, 'color': '#00C853', 'description': '状态优秀，一切正常'},
        {'risk_level': 'GOOD', 'min_score': 75, 'max_score': 90, 'color': '#64DD17', 'description': '状态良好，需保持'},
        {'risk_level': 'NORMAL', 'min_score': 60, 'max_score': 75, 'color': '#FFD600', 'description': '状态一般，需关注'},
        {'risk_level': 'WARNING', 'min_score': 40, 'max_score': 60, 'color': '#FF9100', 'description': '存在风险，需整改'},
        {'risk_level': 'DANGER', 'min_score': 0, 'max_score': 40, 'color': '#FF1744', 'description': '严重风险，需立即处理'},
    ]

    @classmethod
    def initialize_default_configs(cls):
        """初始化默认配置（如果不存在）"""
        for config in cls.DEFAULT_DIMENSION_CONFIGS:
            from .models import HealthScoreConfig
            HealthScoreConfig.objects.get_or_create(
                dimension_key=config['dimension_key'],
                defaults={
                    'weight': config['weight'],
                    'sort_order': config['sort_order'],
                    'is_enabled': True
                }
            )

        for threshold in cls.DEFAULT_RISK_THRESHOLDS:
            from .models import HealthScoreRiskThreshold
            HealthScoreRiskThreshold.objects.get_or_create(
                risk_level=threshold['risk_level'],
                defaults={
                    'min_score': threshold['min_score'],
                    'max_score': threshold['max_score'],
                    'color': threshold['color'],
                    'description': threshold['description']
                }
            )

        from .models import HealthScoreInspectionItem, InspectionItem
        active_items = InspectionItem.objects.filter(is_active=True)
        for item in active_items:
            HealthScoreInspectionItem.objects.get_or_create(
                inspection_item=item,
                defaults={
                    'penalty_per_abnormal': 5.0,
                    'is_enabled': True
                }
            )

    @classmethod
    def _get_date_range(cls, target_date):
        from datetime import datetime, timedelta
        if isinstance(target_date, str):
            target_date = datetime.strptime(target_date, '%Y-%m-%d').date()
        start_dt = datetime.combine(target_date, datetime.min.time())
        end_dt = start_dt + timedelta(days=1)
        from django.utils import timezone
        start_dt = timezone.make_aware(start_dt)
        end_dt = timezone.make_aware(end_dt)
        return target_date, start_dt, end_dt

    @classmethod
    def _get_active_monitoring_points(cls):
        from .models import MonitoringPoint
        return MonitoringPoint.objects.filter(is_active=True).order_by('code')

    @classmethod
    def _get_enabled_dimensions(cls):
        from .models import HealthScoreConfig
        return HealthScoreConfig.objects.filter(is_enabled=True)

    @classmethod
    def _get_risk_level(cls, score):
        from .models import HealthScoreRiskThreshold
        thresholds = HealthScoreRiskThreshold.objects.all().order_by('-min_score')
        for threshold in thresholds:
            if threshold.min_score <= score < threshold.max_score:
                return threshold.risk_level
        return 'NORMAL'

    @classmethod
    def _get_incident_status_at_date(cls, incident, target_date):
        """
        计算质量异常在指定日期的状态（基于 IncidentUpdate 历史记录）
        与 SnapshotService 保持一致，确保历史评分准确
        """
        from datetime import datetime
        from django.utils import timezone
        target_end = datetime.combine(target_date, datetime.max.time())
        target_end = timezone.make_aware(target_end)

        if incident.incident_time > target_end:
            return None

        last_update_before = None
        for update in incident.updates.all().order_by('created_at'):
            if update.created_at <= target_end:
                last_update_before = update

        if last_update_before:
            return last_update_before.new_status

        if incident.resolved_time and incident.resolved_time <= target_end:
            return incident.status

        if incident.incident_time <= target_end:
            return 'OPEN'

        return None

    @classmethod
    def _is_resolved_on_date(cls, incident, target_date):
        """判断事件是否在指定日期当天被解决/关闭"""
        from datetime import datetime, timedelta
        from django.utils import timezone

        if isinstance(target_date, str):
            target_date = datetime.strptime(target_date, '%Y-%m-%d').date()
        start_dt = datetime.combine(target_date, datetime.min.time())
        end_dt = start_dt + timedelta(days=1)
        start_dt = timezone.make_aware(start_dt)
        end_dt = timezone.make_aware(end_dt)

        if incident.resolved_time and start_dt <= incident.resolved_time < end_dt:
            return True

        for update in incident.updates.all().order_by('created_at'):
            if start_dt <= update.created_at < end_dt:
                if update.new_status in ['RESOLVED', 'CLOSED']:
                    return True

        return False

    @classmethod
    def calculate_monitoring_point_score(cls, monitoring_point, target_date):
        """计算单个监测点在指定日期的质量评分"""
        from .models import (
            InspectionRecord, InspectionItemValue, CalibrationRecord,
            MaintenanceRecord, Incident, HealthScoreInspectionItem,
            HealthScoreRecord, HealthScoreDetail
        )

        target_date, start_dt, end_dt = cls._get_date_range(target_date)
        dimensions = cls._get_enabled_dimensions()
        dim_map = {d.dimension_key: d for d in dimensions}

        total_weight = sum(d.weight for d in dimensions)
        if total_weight == 0:
            total_weight = 100

        base_score = 100.0
        total_deduction = 0.0
        total_addition = 0.0
        dimension_scores = {}
        dimension_counts = {}

        score_details_data = []

        # 1. 采样异常扣分
        if 'inspection_abnormal' in dim_map:
            dim_weight = dim_map['inspection_abnormal'].weight
            weighted_base = base_score * (dim_weight / total_weight)

            abnormal_items = InspectionItemValue.objects.filter(
                is_abnormal=True,
                record__monitoring_point=monitoring_point,
                record__inspection_time__gte=start_dt,
                record__inspection_time__lt=end_dt
            ).select_related('inspection_item', 'record')

            enabled_items = HealthScoreInspectionItem.objects.filter(
                is_enabled=True
            ).values_list('inspection_item_id', 'penalty_per_abnormal')
            penalty_map = dict(enabled_items)

            abnormal_count = 0
            inspection_deduction = 0.0

            for item_value in abnormal_items:
                if item_value.inspection_item_id not in penalty_map:
                    continue
                abnormal_count += 1
                penalty = penalty_map[item_value.inspection_item_id]
                actual_deduction = min(penalty * (dim_weight / 100), weighted_base / max(abnormal_count, 1))
                inspection_deduction += actual_deduction

                score_details_data.append({
                    'score_type': 'DEDUCTION',
                    'source_type': 'inspection_abnormal',
                    'score_value': round(actual_deduction, 2),
                    'description': f'采样异常: {item_value.inspection_item.name} = {item_value.get_display_value()}',
                    'source_id': item_value.record_id,
                    'inspection_item': item_value.inspection_item,
                    'incident': None,
                    'rectification_status': 'pending',
                })

            dimension_scores['inspection_abnormal_score'] = round(max(0, weighted_base - inspection_deduction), 2)
            dimension_counts['inspection_abnormal_count'] = abnormal_count
            total_deduction += inspection_deduction

        # 2. 未处理质量异常扣分（按历史日期状态计算）
        if 'open_incidents' in dim_map:
            dim_weight = dim_map['open_incidents'].weight
            weighted_base = base_score * (dim_weight / total_weight)

            all_incidents = Incident.objects.filter(
                monitoring_point=monitoring_point,
                incident_time__lt=end_dt
            ).select_related('reporter', 'handler').prefetch_related('updates')

            open_incidents = []
            for incident in all_incidents:
                status_at_date = cls._get_incident_status_at_date(incident, target_date)
                if status_at_date in ['OPEN', 'IN_PROGRESS']:
                    open_incidents.append(incident)

            open_count = len(open_incidents)
            incidents_deduction = 0.0
            penalty_per_incident = 10.0 * (dim_weight / 100)

            for incident in open_incidents:
                severity_multiplier = {
                    'LOW': 0.5,
                    'MEDIUM': 1.0,
                    'HIGH': 1.5,
                    'CRITICAL': 2.0
                }.get(incident.severity, 1.0)

                deduction = min(penalty_per_incident * severity_multiplier, weighted_base / max(open_count, 1))
                incidents_deduction += deduction

                score_details_data.append({
                    'score_type': 'DEDUCTION',
                    'source_type': 'open_incident',
                    'score_value': round(deduction, 2),
                    'description': f'未处理事件[{incident.get_severity_display()}]: {incident.title}',
                    'source_id': incident.id,
                    'inspection_item': None,
                    'incident': incident,
                    'rectification_status': 'pending',
                })

            dimension_scores['open_incidents_score'] = round(max(0, weighted_base - incidents_deduction), 2)
            dimension_counts['open_incidents_count'] = open_count
            total_deduction += incidents_deduction

        # 3. 校准完成情况得分
        if 'calibration_completion' in dim_map:
            dim_weight = dim_map['calibration_completion'].weight
            weighted_base = base_score * (dim_weight / total_weight)

            calibration_records = CalibrationRecord.objects.filter(
                monitoring_point=monitoring_point,
                calibration_time__gte=start_dt,
                calibration_time__lt=end_dt
            )
            calibration_count = calibration_records.count()
            expected_calibration = 2
            calibration_rate = min(calibration_count / expected_calibration * 100, 100) if expected_calibration > 0 else 100
            calibration_score = weighted_base * (calibration_rate / 100)

            if calibration_rate < 100:
                deduction = weighted_base - calibration_score
                score_details_data.append({
                    'score_type': 'DEDUCTION',
                    'source_type': 'calibration_incomplete',
                    'score_value': round(deduction, 2),
                    'description': f'校准未完成: {calibration_count}/{expected_calibration} 次',
                    'source_id': None,
                    'inspection_item': None,
                    'incident': None,
                    'rectification_status': 'pending',
                })
                total_deduction += deduction

            dimension_scores['calibration_completion_score'] = round(calibration_score, 2)
            dimension_counts['calibration_completion_rate'] = round(calibration_rate, 2)

        # 4. 维护完成情况得分
        if 'maintenance_completion' in dim_map:
            dim_weight = dim_map['maintenance_completion'].weight
            weighted_base = base_score * (dim_weight / total_weight)

            maintenance_records = MaintenanceRecord.objects.filter(
                monitoring_point=monitoring_point,
                maintenance_time__gte=start_dt,
                maintenance_time__lt=end_dt
            )
            maintenance_count = maintenance_records.count()
            expected_maintenance = 1
            maintenance_rate = min(maintenance_count / expected_maintenance * 100, 100) if expected_maintenance > 0 else 100
            maintenance_score = weighted_base * (maintenance_rate / 100)

            if maintenance_rate < 100:
                deduction = weighted_base - maintenance_score
                score_details_data.append({
                    'score_type': 'DEDUCTION',
                    'source_type': 'maintenance_incomplete',
                    'score_value': round(deduction, 2),
                    'description': f'维护未完成: {maintenance_count}/{expected_maintenance} 次',
                    'source_id': None,
                    'inspection_item': None,
                    'incident': None,
                    'rectification_status': 'pending',
                })
                total_deduction += deduction

            dimension_scores['maintenance_completion_score'] = round(maintenance_score, 2)
            dimension_counts['maintenance_completion_rate'] = round(maintenance_rate, 2)

        # 5. 负载容量占比得分
        if 'capacity_ratio' in dim_map:
            dim_weight = dim_map['capacity_ratio'].weight
            weighted_base = base_score * (dim_weight / total_weight)

            capacity_ratio = 0
            if monitoring_point.capacity > 0:
                capacity_ratio = (monitoring_point.current_count / monitoring_point.capacity) * 100

            optimal_min = 60
            optimal_max = 90
            if optimal_min <= capacity_ratio <= optimal_max:
                capacity_score = weighted_base
            else:
                deviation = max(optimal_min - capacity_ratio, capacity_ratio - optimal_max, 0)
                penalty_ratio = min(deviation / 50, 1.0)
                capacity_score = weighted_base * (1 - penalty_ratio * 0.5)

                if penalty_ratio > 0:
                    deduction = weighted_base - capacity_score
                    status = '负载不足' if capacity_ratio < optimal_min else '负载过载'
                    score_details_data.append({
                        'score_type': 'DEDUCTION',
                        'source_type': 'capacity_abnormal',
                        'score_value': round(deduction, 2),
                        'description': f'{status}: 当前{monitoring_point.current_count}/通道容量{monitoring_point.capacity} ({round(capacity_ratio, 1)}%)',
                        'source_id': None,
                        'inspection_item': None,
                        'incident': None,
                        'rectification_status': 'pending',
                    })
                    total_deduction += deduction

            dimension_scores['capacity_ratio_score'] = round(capacity_score, 2)
            dimension_counts['capacity_ratio'] = round(capacity_ratio, 2)

        # 检查当日已解决的质量异常，添加恢复加分（按历史状态判断）
        all_incidents = Incident.objects.filter(
            monitoring_point=monitoring_point,
            incident_time__lt=end_dt
        ).select_related('reporter', 'handler').prefetch_related('updates')

        for incident in all_incidents:
            if cls._is_resolved_on_date(incident, target_date):
                recovery_score = min(3.0, 5.0)
                total_addition += recovery_score
                score_details_data.append({
                    'score_type': 'RECOVERY',
                    'source_type': 'incident_resolved',
                    'score_value': round(recovery_score, 2),
                    'description': f'质量异常已解决: {incident.title}',
                    'source_id': incident.id,
                    'inspection_item': None,
                    'incident': incident,
                    'rectification_status': 'rectified',
                })

        total_score = round(max(0, min(100, base_score - total_deduction + total_addition)), 2)
        risk_level = cls._get_risk_level(total_score)

        return {
            'monitoring_point': monitoring_point,
            'score_date': target_date,
            'base_score': round(base_score, 2),
            'total_score': total_score,
            'deduction': round(total_deduction, 2),
            'addition': round(total_addition, 2),
            'risk_level': risk_level,
            'dimension_scores': dimension_scores,
            'dimension_counts': dimension_counts,
            'details': score_details_data,
        }

    @classmethod
    def save_score_record(cls, score_data):
        """保存评分记录和明细"""
        from .models import HealthScoreRecord, HealthScoreDetail
        from django.utils import timezone

        record, created = HealthScoreRecord.objects.update_or_create(
            score_date=score_data['score_date'],
            monitoring_point=score_data['monitoring_point'],
            defaults={
                'base_score': score_data['base_score'],
                'total_score': score_data['total_score'],
                'deduction': score_data['deduction'],
                'addition': score_data['addition'],
                'risk_level': score_data['risk_level'],
                'inspection_abnormal_score': score_data['dimension_scores'].get('inspection_abnormal_score', 0),
                'open_incidents_score': score_data['dimension_scores'].get('open_incidents_score', 0),
                'calibration_completion_score': score_data['dimension_scores'].get('calibration_completion_score', 100),
                'maintenance_completion_score': score_data['dimension_scores'].get('maintenance_completion_score', 100),
                'capacity_ratio_score': score_data['dimension_scores'].get('capacity_ratio_score', 100),
                'inspection_abnormal_count': score_data['dimension_counts'].get('inspection_abnormal_count', 0),
                'open_incidents_count': score_data['dimension_counts'].get('open_incidents_count', 0),
                'calibration_completion_rate': score_data['dimension_counts'].get('calibration_completion_rate', 0),
                'maintenance_completion_rate': score_data['dimension_counts'].get('maintenance_completion_rate', 0),
                'capacity_ratio': score_data['dimension_counts'].get('capacity_ratio', 0),
                'is_calculated': True,
                'calculated_at': timezone.now(),
            }
        )

        if not created:
            record.details.all().delete()

        details_to_create = []
        for detail_data in score_data['details']:
            details_to_create.append(HealthScoreDetail(
                score_record=record,
                score_type=detail_data['score_type'],
                source_type=detail_data['source_type'],
                score_value=detail_data['score_value'],
                description=detail_data['description'],
                source_id=detail_data['source_id'],
                inspection_item=detail_data['inspection_item'],
                incident=detail_data['incident'],
                rectification_status=detail_data['rectification_status'],
                rectified_at=timezone.now() if detail_data['rectification_status'] == 'rectified' else None,
            ))

        if details_to_create:
            HealthScoreDetail.objects.bulk_create(details_to_create)

        return record

    @classmethod
    def calculate_and_save_daily_scores(cls, target_date, monitoring_point_id=None):
        """计算并保存指定日期所有监测点的质量评分"""
        cls.initialize_default_configs()
        monitoring_points = cls._get_active_monitoring_points()
        if monitoring_point_id:
            monitoring_points = monitoring_points.filter(id=monitoring_point_id)

        results = []
        for monitoring_point in monitoring_points:
            score_data = cls.calculate_monitoring_point_score(monitoring_point, target_date)
            record = cls.save_score_record(score_data)
            results.append(record)

        return results

    @classmethod
    def recalculate_on_data_change(cls, monitoring_point_id, event_date=None):
        """当采样/校准/维护/质量异常数据变更时重新计算评分"""
        from django.utils import timezone
        if event_date is None:
            event_date = timezone.now().date()
        return cls.calculate_and_save_daily_scores(event_date, monitoring_point_id)

    @classmethod
    def get_score_trend(cls, start_date, end_date, monitoring_point_id=None):
        """获取评分趋势数据"""
        from datetime import timedelta
        from .models import HealthScoreRecord

        if isinstance(start_date, str):
            from datetime import datetime
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        if isinstance(end_date, str):
            from datetime import datetime
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()

        monitoring_points = cls._get_active_monitoring_points()
        if monitoring_point_id:
            monitoring_points = monitoring_points.filter(id=monitoring_point_id)

        monitoring_point_ids = list(monitoring_points.values_list('id', flat=True))

        records = HealthScoreRecord.objects.filter(
            score_date__gte=start_date,
            score_date__lte=end_date,
            monitoring_point_id__in=monitoring_point_ids
        ).select_related('monitoring_point').order_by('score_date', 'monitoring_point__code')

        from collections import defaultdict
        daily_summary = defaultdict(list)
        for record in records:
            daily_summary[record.score_date].append(record)

        trend_data = []
        current_date = start_date
        while current_date <= end_date:
            day_records = daily_summary.get(current_date, [])
            if day_records:
                avg_score = round(sum(r.total_score for r in day_records) / len(day_records), 2)
                total_deduction = round(sum(r.deduction for r in day_records), 2)
                total_addition = round(sum(r.addition for r in day_records), 2)
                by_risk = defaultdict(int)
                for r in day_records:
                    by_risk[r.risk_level] += 1
            else:
                avg_score = 0
                total_deduction = 0
                total_addition = 0
                by_risk = {}

            monitoring_point_scores = []
            for r in day_records:
                monitoring_point_scores.append({
                    'monitoring_point_id': r.monitoring_point_id,
                    'monitoring_point_code': r.monitoring_point.code,
                    'monitoring_point_name': r.monitoring_point.name,
                    'score': r.total_score,
                    'risk_level': r.risk_level,
                    'risk_level_display': r.get_risk_level_display(),
                    'deduction': r.deduction,
                    'addition': r.addition,
                })

            trend_data.append({
                'date': current_date.isoformat(),
                'average_score': avg_score,
                'total_deduction': total_deduction,
                'total_addition': total_addition,
                'monitoring_point_count': len(day_records),
                'risk_distribution': dict(by_risk),
                'monitoring_point_scores': monitoring_point_scores,
            })
            current_date += timedelta(days=1)

        return {
            'start_date': start_date.isoformat(),
            'end_date': end_date.isoformat(),
            'trend_data': trend_data,
        }

    @classmethod
    def get_dashboard_summary(cls, target_date=None):
        """获取仪表板评分汇总"""
        from django.utils import timezone
        from .models import HealthScoreRecord

        if target_date is None:
            target_date = timezone.now().date()

        monitoring_points = cls._get_active_monitoring_points()
        monitoring_point_ids = list(monitoring_points.values_list('id', flat=True))

        records = HealthScoreRecord.objects.filter(
            score_date=target_date,
            monitoring_point_id__in=monitoring_point_ids
        ).select_related('monitoring_point')

        if not records.exists():
            cls.calculate_and_save_daily_scores(target_date)
            records = HealthScoreRecord.objects.filter(
                score_date=target_date,
                monitoring_point_id__in=monitoring_point_ids
            ).select_related('monitoring_point')

        total_monitoring_points = records.count()
        if total_monitoring_points == 0:
            return {
                'date': target_date.isoformat(),
                'total_monitoring_points': 0,
                'average_score': 0,
                'risk_distribution': {},
                'top_issues': [],
            }

        avg_score = round(sum(r.total_score for r in records) / total_monitoring_points, 2)

        from collections import defaultdict
        by_risk = defaultdict(int)
        for r in records:
            by_risk[r.get_risk_level_display()] += 1

        low_score_monitoring_points = records.order_by('total_score')[:5]
        top_issues = []
        for r in low_score_monitoring_points:
            top_issues.append({
                'monitoring_point_id': r.monitoring_point_id,
                'monitoring_point_code': r.monitoring_point.code,
                'monitoring_point_name': r.monitoring_point.name,
                'score': r.total_score,
                'risk_level': r.risk_level,
                'risk_level_display': r.get_risk_level_display(),
                'deduction': r.deduction,
                'abnormal_count': r.inspection_abnormal_count + r.open_incidents_count,
            })

        return {
            'date': target_date.isoformat(),
            'total_monitoring_points': total_monitoring_points,
            'average_score': avg_score,
            'risk_distribution': dict(by_risk),
            'top_issues': top_issues,
        }


health_score_service = HealthScoreService()
