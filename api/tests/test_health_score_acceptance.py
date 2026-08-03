"""
管理端验收测试 - 质量评分 + 日报导出
覆盖：
  models: HealthScoreRecord / HealthScoreDetail 扣分明细
  views_observer: HealthScoreViewSet.recalculate / manual_adjust / dashboard_summary
  serializers: MonitoringPointSerializer.today_health_score 风险等级一致性
  export_service: export_daily_report_excel / pdf 日报内容

场景：MP-AIR-001 当日 TEMP 异常（35℃）+ 1 起未处理事件（MEDIUM）
      + 校准缺失（0/2）+ 维护缺失（0/1）+ 容量占比 70%（最优区间）
预期：扣分 1.5 + 2.5 + 15 + 15 = 34，总分 66，风险等级 NORMAL（60~75）

命名规范：test_<module>_<scenario>_<expected>
业务依据取自业务说明结尾段（评分规则、人工调整、风险等级展示、日报导出口径）。
"""
from io import BytesIO

from django.utils import timezone
from openpyxl import load_workbook

from api.export_service import export_service
from api.models import HealthScoreDetail, HealthScoreRecord
from api.serializers import MonitoringPointSerializer
from api.services import health_score_service
from .base import BaseSensorQualityTestCase


class HealthScoreScenarioMixin(BaseSensorQualityTestCase):
    """构造 TEMP 异常 + 未处理事件 + 校准缺失 + 维护缺失 + 容量 70% 的评分场景"""

    def setUp(self):
        # 依据：结尾段“每日期望校准 2 次、维护 1 次，未完成按维度权重比例扣分”
        self.spec_rule('每日期望校准 2 次、维护 1 次', position='ending')
        self.today = timezone.now().date()
        self.create_inspection(temp_value=35)          # TEMP 异常（含 STATUS 正常）
        self.incident = self.create_incident(severity='MEDIUM')  # 未处理事件
        # 故意不创建校准/维护记录
        health_score_service.calculate_and_save_daily_scores(self.today)
        self.record = HealthScoreRecord.objects.get(
            score_date=self.today, monitoring_point=self.monitoring_point_A,
        )


class HealthScoreRecordModelTest(HealthScoreScenarioMixin):
    def test_models_score_record_aggregates_four_dimension_deductions(self):
        # 依据：结尾段默认维度权重“采样异常 30%、未处理事件 25%、
        #       校准完成 15%、维护完成 15%、负载容量 15%”
        self.spec_rule('采样异常 30%', position='ending')
        self.spec_rule('未处理事件 25%', position='ending')
        record = self.record
        self.assertEqual(record.base_score, 100.0)
        self.assertEqual(record.inspection_abnormal_count, 1)
        self.assertEqual(record.open_incidents_count, 1)
        self.assertEqual(record.calibration_completion_rate, 0.0)
        self.assertEqual(record.maintenance_completion_rate, 0.0)
        self.assertEqual(record.capacity_ratio, 70.0)
        # 各维度得分
        self.assertEqual(record.inspection_abnormal_score, 28.5)   # 30 - 1.5
        self.assertEqual(record.open_incidents_score, 22.5)        # 25 - 2.5
        self.assertEqual(record.calibration_completion_score, 0.0)
        self.assertEqual(record.maintenance_completion_score, 0.0)
        self.assertEqual(record.capacity_ratio_score, 15.0)        # 70% 最优区间不扣分
        self.assertEqual(record.deduction, 34.0)
        self.assertEqual(record.total_score, 66.0)

    def test_models_risk_level_normal_for_score_66(self):
        # 依据：结尾段“NORMAL 对应 60~75 分”“左闭右开区间匹配”
        self.spec_rule('NORMAL 对应 60~75 分', position='ending')
        self.assertEqual(self.record.risk_level, 'NORMAL')
        self.assertEqual(self.record.get_risk_level_display_cn(), '一般')

    def test_models_score_details_record_each_deduction_source(self):
        # 依据：结尾段“每个启用指标每次采样异常默认扣 5 分（按维度权重折算）”
        self.spec_rule('按维度权重折算', position='ending')
        details = {d.source_type: d for d in self.record.details.all()}
        self.assertEqual(set(details), {
            'inspection_abnormal', 'open_incident',
            'calibration_incomplete', 'maintenance_incomplete',
        })
        abnormal = details['inspection_abnormal']
        self.assertEqual(abnormal.score_value, 1.5)  # 5 分按 30% 权重折算
        self.assertEqual(abnormal.score_type, 'DEDUCTION')
        self.assertEqual(abnormal.inspection_item, self.item_temperature)
        self.assertEqual(abnormal.rectification_status, 'pending')
        incident_detail = details['open_incident']
        self.assertEqual(incident_detail.score_value, 2.5)
        self.assertEqual(incident_detail.incident, self.incident)
        self.assertEqual(details['calibration_incomplete'].score_value, 15.0)
        self.assertEqual(details['maintenance_incomplete'].score_value, 15.0)

    def test_models_recalculate_is_idempotent_not_duplicate(self):
        # 依据：结尾段质量评分规则（每日每监测点一条记录）
        self.spec_rule('质量评分规则', position='ending')
        health_score_service.calculate_and_save_daily_scores(self.today)
        self.assertEqual(
            HealthScoreRecord.objects.filter(
                score_date=self.today, monitoring_point=self.monitoring_point_A,
            ).count(),
            1,
        )


class HealthScoreViewSetTest(HealthScoreScenarioMixin):
    def test_views_observer_recalculate_by_admin_returns_updated_records(self):
        # 依据：开头段“平台配置员（ADMIN）……可执行评分重算与人工调整”
        self.spec_rule('评分重算与人工调整', position='opening')
        response = self.as_admin().post(
            '/api/health-scores/recalculate/',
            {'date': self.today.isoformat()}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['records_count'], 1)
        self.assertEqual(response.data['records'][0]['risk_level'], 'NORMAL')
        self.assertEqual(response.data['records'][0]['total_score'], 66.0)

    def test_views_observer_recalculate_by_observer_returns_403(self):
        # 依据：开头段“质量分析员……不具备任何写入权限”
        self.spec_rule('不具备任何写入权限', position='opening')
        response = self.as_observer().post(
            '/api/health-scores/recalculate/',
            {'date': self.today.isoformat()}, format='json',
        )
        self.assertEqual(response.status_code, 403)

    def test_views_observer_manual_adjust_by_admin_updates_score_and_level(self):
        # 依据：结尾段“仅平台配置员可执行人工调整，score_value 正数加分、负数扣分，
        #       调整后总分重新限定在 0~100 并同步重算 risk_level”
        self.spec_rule('仅平台配置员可执行人工调整', position='ending')
        self.spec_rule('GOOD 对应 75~90 分', position='ending')
        response = self.as_admin().post(
            f'/api/health-scores/{self.record.id}/manual-adjust/',
            {'score_value': 10, 'description': '现场确认误报，补回分数'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['new_score'], 76.0)
        self.assertEqual(response.data['risk_level'], 'GOOD')
        detail = HealthScoreDetail.objects.get(
            score_record=self.record, source_type='manual_adjust',
        )
        # 依据：结尾段“调整明细 source_type 为 manual_adjust，整改状态直接置为 rectified”
        self.spec_rule('整改状态直接置为 rectified', position='ending')
        self.assertEqual(detail.score_type, 'ADDITION')
        self.assertEqual(detail.rectification_status, 'rectified')
        self.assertEqual(detail.operator, self.admin_user)

    def test_views_observer_manual_adjust_negative_clamps_to_zero(self):
        # 依据：结尾段“总分始终限定在 0~100 区间”“DANGER 对应 40 分以下”
        self.spec_rule('0~100 区间', position='ending')
        response = self.as_admin().post(
            f'/api/health-scores/{self.record.id}/manual-adjust/',
            {'score_value': -100, 'description': '严重违规清零'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['new_score'], 0)
        self.assertEqual(response.data['risk_level'], 'DANGER')

    def test_views_observer_manual_adjust_by_observer_returns_403(self):
        # 依据：结尾段“质量分析员请求人工调整返回 403”
        self.spec_rule('人工调整返回 403', position='ending')
        response = self.as_observer().post(
            f'/api/health-scores/{self.record.id}/manual-adjust/',
            {'score_value': 5, 'description': '越权尝试'}, format='json',
        )
        self.assertEqual(response.status_code, 403)
        self.record.refresh_from_db()
        self.assertEqual(self.record.total_score, 66.0)

    def test_views_observer_dashboard_summary_returns_risk_distribution(self):
        # 依据：结尾段“以 risk_level_display 字段返回中文名称”
        self.spec_rule('risk_level_display', position='ending')
        response = self.as_admin().get('/api/health-scores/dashboard-summary/')
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(data['total_monitoring_points'], 1)
        self.assertEqual(data['average_score'], 66.0)
        self.assertEqual(data['risk_distribution'], {'一般': 1})
        top = data['top_issues'][0]
        self.assertEqual(top['monitoring_point_code'], 'MP-AIR-001')
        self.assertEqual(top['risk_level'], 'NORMAL')

    def test_views_observer_risk_level_consistent_across_endpoints(self):
        # 依据：结尾段“接口以 risk_level 字段返回等级编码”
        self.spec_rule('risk_level 字段返回', position='ending')
        # 1. 列表
        list_resp = self.as_observer().get(
            f'/api/health-scores/?date={self.today.isoformat()}'
        )
        self.assertEqual(list_resp.status_code, 200)
        list_item = self.get_results(list_resp)[0]
        self.assertEqual(list_item['risk_level'], 'NORMAL')
        self.assertEqual(list_item['total_score'], 66.0)
        # 2. 详情（含扣分明细）
        detail_resp = self.as_observer().get(
            f'/api/health-scores/{self.record.id}/details/'
        )
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.data['risk_level'], 'NORMAL')
        self.assertEqual(len(detail_resp.data['details']), 4)
        # 3. 仪表盘汇总
        summary = self.as_admin().get('/api/health-scores/dashboard-summary/').data
        self.assertEqual(summary['top_issues'][0]['risk_level'], 'NORMAL')
        # 4. MonitoringPointSerializer.today_health_score
        today_score = MonitoringPointSerializer(
            self.monitoring_point_A
        ).data['today_health_score']
        # 依据：结尾段“监测点详情中的 today_health_score 字段汇总展示
        #       当日总分、风险等级与加扣分”
        self.spec_rule('today_health_score', position='ending')
        self.assertEqual(today_score['risk_level'], 'NORMAL')
        self.assertEqual(today_score['total_score'], 66.0)
        self.assertEqual(today_score['deduction'], 34.0)


class DailyReportContentTest(HealthScoreScenarioMixin):
    """ExportService 日报内容验收：Excel 结构断言 + PDF 字节断言"""

    def _excel_texts(self, response):
        wb = load_workbook(BytesIO(response.content))
        return [
            str(cell.value) for row in wb.active.iter_rows()
            for cell in row if cell.value is not None
        ]

    def test_export_service_daily_excel_contains_summary_and_score(self):
        # 依据：结尾段“日报内容必须包含监测点编号、采样完成率、质量评分与风险等级列”
        self.spec_rule('必须包含监测点编号', position='ending')
        texts = self._excel_texts(
            export_service.export_daily_report_excel(self.today)
        )
        self.assertTrue(any('MP-AIR-001' in t for t in texts))
        self.assertTrue(any('平均质量评分' in t for t in texts))
        self.assertTrue(any(t in ('66', '66.0') for t in texts))
        # 风险分布（中文等级:数量）
        self.assertTrue(any('一般:1' in t for t in texts))

    def test_export_service_daily_excel_contains_overall_status_and_incident(self):
        # 依据：结尾段“整体状态列按状态着色展示”
        self.spec_rule('整体状态列按状态着色展示', position='ending')
        texts = self._excel_texts(
            export_service.export_daily_report_excel(self.today)
        )
        # TEMP 异常 + 未处理事件 -> overall_status WARNING -> 状态名“异常”
        self.assertTrue(any('整体状态' in t for t in texts))
        self.assertTrue(any(t == '异常' for t in texts))
        # 质量异常详情区包含事件标题与上报人
        self.assertTrue(any('传感器漂移' in t for t in texts))
        self.assertTrue(any('数据采集员乙' in t for t in texts))

    def test_export_service_daily_excel_contains_risk_level_columns(self):
        # 依据：结尾段“质量评分与风险等级列”
        self.spec_rule('质量评分与风险等级列', position='ending')
        texts = self._excel_texts(
            export_service.export_daily_report_excel(self.today)
        )
        self.assertTrue(any('质量评分' in t for t in texts))
        self.assertTrue(any('风险等级' in t for t in texts))
        self.assertTrue(any(t == '一般' for t in texts))

    def test_export_service_daily_pdf_generates_with_incident_section(self):
        # 依据：结尾段“数据质量日报支持 excel 与 pdf 两种格式”
        self.spec_rule('excel 与 pdf 两种格式', position='ending')
        response = export_service.export_daily_report_pdf(self.today)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
        # 含事件详情表格的 PDF 体量应明显大于空模板
        self.assertGreater(len(response.content), 500)

    def test_export_service_daily_excel_without_incident_shows_empty_section(self):
        # 对照组：无异常满分日，质量异常详情区无事件行
        HealthScoreDetail.objects.all().delete()
        HealthScoreRecord.objects.all().delete()
        from api.models import Incident
        Incident.objects.all().delete()
        from api.models import InspectionItemValue
        InspectionItemValue.objects.all().delete()
        self.create_clean_day()
        health_score_service.calculate_and_save_daily_scores(self.today)
        texts = self._excel_texts(
            export_service.export_daily_report_excel(self.today)
        )
        self.assertFalse(any('传感器漂移' in t for t in texts))
        self.assertTrue(any(t == '正常' for t in texts))
