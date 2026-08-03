"""管理端质量评分与日报验收测试。

覆盖：
- HealthScoreRecord / HealthScoreDetail：五维扣分明细溯源
- HealthScoreViewSet.recalculate / manual_adjust / dashboard_summary
- ExportService.export_daily_report_excel / export_daily_report_pdf

场景：MP-AIR-001 当日同时出现 TEMP 采样异常、未处理事件、校准缺失、维护缺失、
容量占比异常（把 current_count 调低触发负载不足），五个维度都产生扣分明细。

风险等级需在评分列表、详情、仪表盘汇总以及 MonitoringPointSerializer.today_health_score
中保持一致展示；人工调整只允许 admin_user 写入，observer_user 只能查看。

评分与导出口径统一引用《业务说明》结尾（tail）段。
"""
from io import BytesIO

from django.utils import timezone
from openpyxl import load_workbook
from rest_framework import status

from api.export_service import export_service
from api.models import (
    HealthScoreRecord, HealthScoreDetail, Incident,
    InspectionRecord, InspectionItemValue, MonitoringPoint,
)
from api.serializers import MonitoringPointSerializer
from api.services import health_score_service
from api.tests.base import ApiTestCase, ServiceTestCase
from api.tests.business_spec import spec_rule


class HealthScoreScenarioMixin:
    """构造 MP-AIR-001 当日五维全扣分的评分场景。"""

    @classmethod
    def build_score_scenario(cls):
        cls.today = timezone.now().date()

        # 容量占比异常：把接入通道数调低到 2/10=20%（低于最优区间 60~90，触发负载不足扣分）
        cls.monitoring_point_A.current_count = 2
        cls.monitoring_point_A.save()

        # 采样异常：TEMP=35 越界
        record = InspectionRecord.objects.create(
            monitoring_point=cls.monitoring_point_A, inspector=cls.field_user,
        )
        InspectionItemValue.objects.create(
            record=record, inspection_item=cls.item_temperature,
            numeric_value=35, is_abnormal=True,
        )

        # 未处理事件：一条 OPEN 的高危事件
        cls.incident = Incident.objects.create(
            monitoring_point=cls.monitoring_point_A, reporter=cls.field_user,
            title='TEMP 采样越界', description='温度采样值 35 超出上限', severity='HIGH',
            status=Incident.Status.OPEN,
        )

        # 校准缺失、维护缺失：当日不创建任何校准/维护记录即为缺失

        # 计算并落库评分
        records = health_score_service.calculate_and_save_daily_scores(
            cls.today, cls.monitoring_point_A.id,
        )
        cls.score_record = records[0]


class HealthScoreRecordDetailTest(HealthScoreScenarioMixin, ServiceTestCase):
    """HealthScoreRecord / HealthScoreDetail 五维扣分明细。

    业务依据：tail 段【评分-五维聚合】【评分-明细溯源】。
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_score_scenario()

    def test_models_score_record_base_100_and_deduction_applied(self):
        # 业务依据：基础分 100 起算，总分 = 基础分 - 扣分 + 加分，钳制 0~100
        spec_rule('评分-五维聚合', position='tail')
        self.assertEqual(self.score_record.base_score, 100.0)
        self.assertGreater(self.score_record.deduction, 0)
        self.assertGreaterEqual(self.score_record.total_score, 0)
        self.assertLessEqual(self.score_record.total_score, 100)
        expected = round(max(0, min(100, 100 - self.score_record.deduction + self.score_record.addition)), 2)
        self.assertEqual(self.score_record.total_score, expected)

    def test_models_score_details_cover_five_dimensions(self):
        # 业务依据：五个维度加权扣分，各自生成明细
        spec_rule('评分-明细溯源', position='tail')
        source_types = set(
            HealthScoreDetail.objects.filter(score_record=self.score_record)
            .values_list('source_type', flat=True)
        )
        self.assertIn('inspection_abnormal', source_types)
        self.assertIn('open_incident', source_types)
        self.assertIn('calibration_incomplete', source_types)
        self.assertIn('maintenance_incomplete', source_types)
        self.assertIn('capacity_abnormal', source_types)

    def test_models_inspection_abnormal_detail_links_inspection_item(self):
        # 业务依据：明细记录关联对象（inspection_item）
        spec_rule('评分-明细溯源', position='tail')
        detail = HealthScoreDetail.objects.get(
            score_record=self.score_record, source_type='inspection_abnormal',
        )
        self.assertEqual(detail.inspection_item_id, self.item_temperature.id)
        self.assertEqual(detail.score_type, 'DEDUCTION')
        self.assertGreater(detail.score_value, 0)

    def test_models_open_incident_detail_links_incident(self):
        # 业务依据：明细记录关联对象（incident）
        spec_rule('评分-明细溯源', position='tail')
        detail = HealthScoreDetail.objects.get(
            score_record=self.score_record, source_type='open_incident',
        )
        self.assertEqual(detail.incident_id, self.incident.id)
        self.assertEqual(detail.rectification_status, 'pending')

    def test_models_capacity_detail_reflects_underload(self):
        # 业务依据：负载容量占比维度扣分
        spec_rule('负载容量占比 capacity_ratio', position='tail')
        detail = HealthScoreDetail.objects.get(
            score_record=self.score_record, source_type='capacity_abnormal',
        )
        self.assertGreater(detail.score_value, 0)
        self.assertIn('负载', detail.description)

    def test_models_total_deduction_equals_sum_of_deduction_details(self):
        # 扣分总额与各扣分明细之和一致（恢复加分单列）
        spec_rule('评分-五维聚合', position='tail')
        deduction_sum = sum(
            d.score_value for d in HealthScoreDetail.objects.filter(
                score_record=self.score_record, score_type='DEDUCTION',
            )
        )
        self.assertAlmostEqual(round(deduction_sum, 2), self.score_record.deduction, places=1)


class HealthScoreRiskLevelConsistencyTest(HealthScoreScenarioMixin, ApiTestCase):
    """风险等级一致展示。业务依据：tail 段【风险等级-一致展示】。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_score_scenario()

    def test_views_admin_risk_level_consistent_across_all_surfaces(self):
        # 业务依据：风险等级在列表、详情、仪表盘、today_health_score 中一致
        spec_rule('风险等级-一致展示', position='tail')
        expected_risk = self.score_record.risk_level
        self.as_observer()

        # 列表
        list_resp = self.client.get(f'/api/health-scores/?date={self.today.isoformat()}')
        results = list_resp.data['results'] if 'results' in list_resp.data else list_resp.data
        list_record = next(r for r in results if r['monitoring_point_id'] == self.monitoring_point_A.id)
        self.assertEqual(list_record['risk_level'], expected_risk)

        # 详情
        detail_resp = self.client.get(f'/api/health-scores/{self.score_record.id}/details/')
        self.assertEqual(detail_resp.data['risk_level'], expected_risk)

        # 仪表盘汇总（按风险等级中文展示分布）
        dash_resp = self.client.get(f'/api/health-scores/dashboard-summary/?date={self.today.isoformat()}')
        expected_display = self.score_record.get_risk_level_display()
        self.assertIn(expected_display, dash_resp.data['risk_distribution'])

        # MonitoringPointSerializer.today_health_score
        mp_data = MonitoringPointSerializer(self.monitoring_point_A).data
        self.assertEqual(mp_data['today_health_score']['risk_level'], expected_risk)


class HealthScoreRecalculateTest(HealthScoreScenarioMixin, ApiTestCase):
    """recalculate 权限与结果。业务依据：tail 段【重算-权限】。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_score_scenario()

    def test_views_admin_recalculate_admin_returns_200(self):
        # 业务依据：评分重算仅限平台配置员
        spec_rule('重算-权限', position='tail')
        self.as_admin()
        resp = self.client.post('/api/health-scores/recalculate/', {
            'date': self.today.isoformat(), 'monitoring_point_id': self.monitoring_point_A.id,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['records_count'], 1)

    def test_views_admin_recalculate_observer_returns_403(self):
        spec_rule('重算-权限', position='tail')
        self.as_observer()
        resp = self.client.post('/api/health-scores/recalculate/', {
            'date': self.today.isoformat(),
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


class HealthScoreManualAdjustTest(HealthScoreScenarioMixin, ApiTestCase):
    """manual_adjust 权限与钳制。业务依据：tail 段【人工调整-权限与钳制】。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_score_scenario()

    def test_views_admin_manual_adjust_admin_adds_score_and_detail(self):
        # 业务依据：人工调整仅限平台配置员，正数加分，写入 manual_adjust 明细
        spec_rule('人工调整-权限与钳制', position='tail')
        before = self.score_record.total_score
        self.as_admin()
        resp = self.client.post(f'/api/health-scores/{self.score_record.id}/manual-adjust/', {
            'score_value': 5, 'description': '现场复核，酌情加分',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.score_record.refresh_from_db()
        self.assertGreater(self.score_record.total_score, before)
        self.assertTrue(HealthScoreDetail.objects.filter(
            score_record=self.score_record, source_type='manual_adjust',
        ).exists())

    def test_views_admin_manual_adjust_negative_deducts(self):
        spec_rule('人工调整-权限与钳制', position='tail')
        before = self.score_record.total_score
        self.as_admin()
        resp = self.client.post(f'/api/health-scores/{self.score_record.id}/manual-adjust/', {
            'score_value': -5, 'description': '复核发现额外问题',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.score_record.refresh_from_db()
        self.assertLess(self.score_record.total_score, before)

    def test_views_admin_manual_adjust_clamps_to_100(self):
        # 业务依据：调整后总分钳制在 0 到 100 之间
        spec_rule('钳制在 0 到 100 之间', position='tail')
        self.as_admin()
        resp = self.client.post(f'/api/health-scores/{self.score_record.id}/manual-adjust/', {
            'score_value': 999, 'description': '大幅加分',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertLessEqual(resp.data['new_score'], 100)

    def test_views_admin_manual_adjust_observer_returns_403(self):
        # 业务依据：质量分析员调用人工调整返回 403，只能查看
        spec_rule('质量分析员调用返回 403', position='tail')
        self.as_observer()
        resp = self.client.post(f'/api/health-scores/{self.score_record.id}/manual-adjust/', {
            'score_value': 5, 'description': 'x',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_views_admin_observer_can_read_score_details(self):
        # 业务依据：observer 只能查看评分与明细
        spec_rule('风险等级-一致展示', position='tail')
        self.as_observer()
        resp = self.client.get(f'/api/health-scores/{self.score_record.id}/details/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreater(len(resp.data['details']), 0)


class HealthScoreDashboardSummaryTest(HealthScoreScenarioMixin, ApiTestCase):
    """dashboard_summary 汇总。业务依据：tail 段【风险等级-一致展示】仪表盘。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_score_scenario()

    def test_views_admin_dashboard_summary_returns_average_and_distribution(self):
        spec_rule('仪表盘汇总', position='tail')
        self.as_observer()
        resp = self.client.get(f'/api/health-scores/dashboard-summary/?date={self.today.isoformat()}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('average_score', resp.data)
        self.assertIn('risk_distribution', resp.data)
        self.assertIn('top_issues', resp.data)
        self.assertEqual(resp.data['total_monitoring_points'], 1)

    def test_views_admin_dashboard_summary_top_issues_lists_mp(self):
        spec_rule('风险等级-一致展示', position='tail')
        self.as_observer()
        resp = self.client.get(f'/api/health-scores/dashboard-summary/?date={self.today.isoformat()}')
        codes = [issue['monitoring_point_code'] for issue in resp.data['top_issues']]
        self.assertIn('MP-AIR-001', codes)


class ExportDailyReportExcelTest(HealthScoreScenarioMixin, ServiceTestCase):
    """export_daily_report_excel 内容验收。业务依据：tail 段【日报导出-格式】。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_score_scenario()

    def _excel_texts(self, monitoring_point_id=None):
        response = export_service.export_daily_report_excel(self.today, monitoring_point_id)
        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        wb = load_workbook(BytesIO(response.content))
        ws = wb.active
        return [str(c.value) for r in ws.iter_rows() for c in r if c.value is not None]

    def test_export_daily_report_excel_contains_required_sections(self):
        # 业务依据：日报导出格式（excel）
        spec_rule('日报导出-格式', position='tail')
        texts = self._excel_texts()
        blob = '\n'.join(texts)
        for required in ['MP-AIR-001', '平均质量评分', '风险分布', '整体状态', '监测点编号', '质量异常详情']:
            self.assertIn(required, blob)

    def test_export_daily_report_excel_lists_incident_title(self):
        # 异常事件内容进入日报
        spec_rule('日报导出-格式', position='tail')
        blob = '\n'.join(self._excel_texts())
        self.assertIn('TEMP 采样越界', blob)

    def test_export_daily_report_excel_scoped_to_monitoring_point(self):
        spec_rule('日报导出-格式', position='tail')
        blob = '\n'.join(self._excel_texts(self.monitoring_point_A.id))
        self.assertIn('MP-AIR-001', blob)


class ExportDailyReportPdfTest(HealthScoreScenarioMixin, ServiceTestCase):
    """export_daily_report_pdf 字节验收。业务依据：tail 段 pdf 以 %PDF 开头。"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.build_score_scenario()

    def test_export_daily_report_pdf_content_type_and_magic(self):
        # 业务依据：pdf content-type application/pdf 且字节以 %PDF 开头
        rule = spec_rule('以 %PDF 开头', position='tail')
        self.assertIn('application/pdf', rule)
        response = export_service.export_daily_report_pdf(self.today, self.monitoring_point_A.id)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_export_daily_report_pdf_grows_with_incident_data(self):
        # 有异常事件的日报体量应大于空监测点日报（说明明细内容确实写入）
        spec_rule('日报导出-格式', position='tail')
        with_data = export_service.export_daily_report_pdf(self.today, self.monitoring_point_A.id)
        empty_mp = MonitoringPoint.objects.create(
            code='MP-EMPTY-001', name='空站', data_domain='气体站',
            capacity=10, current_count=7,
        )
        without_data = export_service.export_daily_report_pdf(self.today, empty_mp.id)
        self.assertGreater(len(with_data.content), len(without_data.content))
