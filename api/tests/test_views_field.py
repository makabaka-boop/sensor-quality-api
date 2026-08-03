"""
api/views_field.py 测试
覆盖采样记录、校准记录、维护记录、质量异常的提交/查询/处理。
权限：ADMIN/FIELD_WORKER 可写，OBSERVER 只读被禁止（403）。
"""
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from api.models import (
    InspectionRecord, CalibrationRecord, MaintenanceRecord, Incident,
    IncidentUpdate, HealthScoreRecord,
)
from api.tests.base import BaseTestCase
from api.tests.business_spec import get_business_spec_section


class ViewsFieldInspectionRecordTests(BaseTestCase):

    def _valid_payload(self, temp=25.0, status_text='ONLINE'):
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'inspection_time': timezone.now().isoformat(),
            'remarks': 'field test',
            'item_values': [
                {'inspection_item_id': self.item_temperature.id, 'numeric_value': temp},
                {'inspection_item_id': self.item_status.id, 'text_value': status_text},
            ],
        }

    def test_views_field_inspection_record_create_by_field_worker(self):
        section = get_business_spec_section('数据采集员（FIELD_WORKER）')
        self.assertIn('提交采样记录', section)

        url = reverse('inspectionrecord-list')
        resp = self.field_client.post(url, self._valid_payload(temp=35.0), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        record = InspectionRecord.objects.filter(
            monitoring_point=self.monitoring_point_A,
            inspector=self.field_user,
        ).latest('id')
        self.assertEqual(record.inspector, self.field_user)
        values = {v.inspection_item.code: v for v in record.item_values.all()}
        self.assertTrue(values['TEMP'].is_abnormal)
        self.assertFalse(values['STATUS'].is_abnormal)

    def test_views_field_inspection_record_observer_cannot_create(self):
        url = reverse('inspectionrecord-list')
        resp = self.observer_client.post(url, self._valid_payload(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_field_inspection_record_admin_can_create(self):
        url = reverse('inspectionrecord-list')
        resp = self.admin_client.post(url, self._valid_payload(temp=20.0), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_views_field_inspection_record_list_filter_by_monitoring_point(self):
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
        ])
        url = reverse('inspectionrecord-list')
        resp = self.field_client.get(url, {'monitoring_point_id': self.monitoring_point_A.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(resp.data['count'], 1)

    def test_views_field_inspection_record_today_endpoint(self):
        self.create_inspection_record(item_values=[
            {'item': self.item_temperature, 'numeric_value': 25.0},
        ])
        url = reverse('inspectionrecord-today')
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(resp.data), 1)

    def test_views_field_inspection_record_my_records(self):
        self.create_inspection_record(inspector=self.field_user, item_values=[
            {'item': self.item_temperature, 'numeric_value': 22.0},
        ])
        url = reverse('inspectionrecord-my-records')
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(resp.data['count'], 1)

    def test_views_field_inspection_record_triggers_score_recalc(self):
        section = get_business_spec_section('recalculate_on_data_change')
        self.assertIn('当日质量评分', section)

        url = reverse('inspectionrecord-list')
        resp = self.field_client.post(url, self._valid_payload(temp=35.0), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        score = HealthScoreRecord.objects.filter(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
        ).first()
        self.assertIsNotNone(score)
        self.assertTrue(score.is_calculated)


class ViewsFieldCalibrationRecordTests(BaseTestCase):

    def test_views_field_calibration_create_by_field_worker(self):
        url = reverse('calibrationrecord-list')
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'calibration_medium': '标准气体',
            'calibration_amount': 2.5,
            'calibration_time': timezone.now().isoformat(),
        }
        resp = self.field_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        rec = CalibrationRecord.objects.filter(
            monitoring_point=self.monitoring_point_A,
            calibrator=self.field_user,
        ).latest('id')
        self.assertEqual(rec.calibrator, self.field_user)

    def test_views_field_calibration_observer_forbidden(self):
        url = reverse('calibrationrecord-list')
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'calibration_medium': '标准气体', 'calibration_amount': 1.0,
        }
        resp = self.observer_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_field_calibration_today_endpoint(self):
        self.create_calibration_record(amount=1.0)
        url = reverse('calibrationrecord-today')
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(resp.data), 1)

    def test_views_field_calibration_summary(self):
        self.create_calibration_record(medium='标准气体', amount=1.5)
        self.create_calibration_record(medium='标准气体', amount=2.5)
        url = reverse('calibrationrecord-summary')
        resp = self.field_client.get(url, {
            'monitoring_point_id': self.monitoring_point_A.id,
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        rows = [r for r in resp.data
                if r['monitoring_point_id'] == self.monitoring_point_A.id]
        total_amount = sum(r['total_amount'] for r in rows)
        total_count = sum(r['record_count'] for r in rows)
        self.assertGreaterEqual(len(rows), 1)
        self.assertEqual(total_amount, 4.0)
        self.assertEqual(total_count, 2)


class ViewsFieldMaintenanceRecordTests(BaseTestCase):

    def test_views_field_maintenance_create_by_field_worker(self):
        url = reverse('maintenancerecord-list')
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'maintenance_type': 'DEEP_CLEAN',
            'duration_minutes': 45,
            'maintenance_time': timezone.now().isoformat(),
        }
        resp = self.field_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        rec = MaintenanceRecord.objects.filter(
            monitoring_point=self.monitoring_point_A,
            maintainer=self.field_user,
        ).latest('id')
        self.assertEqual(rec.maintainer, self.field_user)
        self.assertEqual(rec.maintenance_type, 'DEEP_CLEAN')

    def test_views_field_maintenance_observer_forbidden(self):
        url = reverse('maintenancerecord-list')
        payload = {
            'monitoring_point_id': self.monitoring_point_A.id,
            'maintenance_type': 'DAILY', 'duration_minutes': 10,
        }
        resp = self.observer_client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_field_maintenance_today_endpoint(self):
        self.create_maintenance_record(mtype='DAILY', duration=15)
        url = reverse('maintenancerecord-today')
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(resp.data), 1)


class ViewsFieldIncidentTests(BaseTestCase):

    def _create_payload(self, title='温度异常', severity='HIGH'):
        return {
            'monitoring_point_id': self.monitoring_point_A.id,
            'title': title,
            'description': '温度连续超上限',
            'severity': severity,
            'incident_time': timezone.now().isoformat(),
        }

    def test_views_field_incident_create_by_field_worker(self):
        section = get_business_spec_section('可上报和处理质量异常')
        self.assertIn('上报', section)

        url = reverse('incident-list')
        resp = self.field_client.post(url, self._create_payload(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        incident = Incident.objects.filter(
            monitoring_point=self.monitoring_point_A,
            reporter=self.field_user,
        ).latest('id')
        self.assertEqual(incident.reporter, self.field_user)
        self.assertEqual(incident.status, 'OPEN')

    def test_views_field_incident_observer_cannot_create(self):
        url = reverse('incident-list')
        resp = self.observer_client.post(url, self._create_payload(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_field_incident_update_status_creates_log(self):
        incident = self.create_incident(status='OPEN')
        url = reverse('incident-update-status', args=[incident.id])
        resp = self.field_client.post(url, {
            'status': 'IN_PROGRESS', 'comment': '正在现场处理',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        incident.refresh_from_db()
        self.assertEqual(incident.status, 'IN_PROGRESS')
        self.assertEqual(incident.updates.count(), 1)

    def test_views_field_incident_resolve_requires_resolution(self):
        incident = self.create_incident(status='OPEN')
        url = reverse('incident-update-status', args=[incident.id])
        resp = self.field_client.post(url, {
            'status': 'RESOLVED',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_views_field_incident_resolve_with_resolution(self):
        incident = self.create_incident(status='OPEN')
        url = reverse('incident-update-status', args=[incident.id])
        resp = self.field_client.post(url, {
            'status': 'RESOLVED',
            'resolution': '已校准并恢复正常',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        incident.refresh_from_db()
        self.assertEqual(incident.status, 'RESOLVED')
        self.assertIsNotNone(incident.resolved_time)

    def test_views_field_incident_update_status_action(self):
        incident = self.create_incident(status='OPEN')
        url = reverse('incident-update-status', args=[incident.id])
        resp = self.field_client.post(url, {
            'status': 'IN_PROGRESS', 'comment': 'via action',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(IncidentUpdate.objects.filter(incident=incident).count(), 1)

    def test_views_field_incident_open_endpoint(self):
        self.create_incident(title='待处理1', status='OPEN')
        self.create_incident(title='处理中', status='IN_PROGRESS')
        self.create_incident(title='已解决', status='RESOLVED')
        url = reverse('incident-open')
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        titles = [i['title'] for i in resp.data['results']]
        self.assertIn('待处理1', titles)
        self.assertIn('处理中', titles)
        self.assertNotIn('已解决', titles)

    def test_views_field_incident_my_reported(self):
        self.create_incident(reporter=self.field_user, title='我上报的')
        url = reverse('incident-my-reported')
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['title'], '我上报的')

    def test_views_field_incident_timeline(self):
        incident = self.create_incident(title='时间线事件', status='OPEN')
        IncidentUpdate.objects.create(
            incident=incident, operator=self.admin_user,
            old_status='OPEN', new_status='IN_PROGRESS', comment='处理中',
        )
        url = reverse('incident-timeline', args=[incident.id])
        resp = self.field_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('timeline', resp.data)
        self.assertGreaterEqual(len(resp.data['timeline']), 2)
