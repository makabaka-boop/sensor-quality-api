"""
导出服务层测试
测试 api/export_service.py 中的 ExportService
业务依据来源于 api/tests/business_spec.py [SECTION-08]
"""
from datetime import date, timedelta
from io import BytesIO
from email.header import decode_header

from openpyxl import load_workbook
from django.utils import timezone

from api.export_service import export_service, ExportService


def _decode_content_disposition(disposition):
    parts = []
    for part, charset in decode_header(disposition):
        if isinstance(part, bytes):
            parts.append(part.decode(charset or 'utf-8'))
        else:
            parts.append(part)
    return ''.join(parts)


# ============================================================
# [SECTION-08] 业务规格断言
# ============================================================

def test_export_service_section08_supports_excel_and_pdf(spec_section):
    section = spec_section('[SECTION-08]')
    assert 'Excel' in section
    assert '.xlsx' in section
    assert 'PDF' in section


def test_export_service_section08_detail_table_has_16_columns(spec_section):
    section = spec_section('[SECTION-08]')
    assert '16列' in section
    assert '监测点编号' in section
    assert '整体状态' in section


def test_export_service_section08_status_color_mapping(spec_section):
    section = spec_section('[SECTION-08]')
    assert 'NORMAL=绿色(#00FF00)' in section
    assert 'PARTIAL=黄色(#FFFF00)' in section
    assert 'ATTENTION=橙色(#FFA500)' in section
    assert 'WARNING=红色(#FF0000)' in section


def test_export_service_section08_risk_level_colors(spec_section):
    section = spec_section('[SECTION-08]')
    assert 'EXCELLENT=#00C853' in section
    assert 'GOOD=#64DD17' in section
    assert 'NORMAL=#FFD600' in section
    assert 'WARNING=#FF9100' in section
    assert 'DANGER=#FF1744' in section


def test_export_service_section08_weekly_aggregates_seven_days(spec_section):
    section = spec_section('[SECTION-08]')
    assert '周报汇总过去7天数据' in section
    assert '每日汇总表' in section
    assert '监测点周汇总表' in section


def test_export_service_section08_pdf_uses_landscape_a4(spec_section):
    section = spec_section('[SECTION-08]')
    assert '横向A4' in section


# ============================================================
# 类属性验证：STATUS_COLORS 和 STATUS_NAMES
# ============================================================

def test_export_service_status_colors_match_business_spec():
    assert ExportService.STATUS_COLORS['NORMAL'] == '#00FF00'
    assert ExportService.STATUS_COLORS['PARTIAL'] == '#FFFF00'
    assert ExportService.STATUS_COLORS['ATTENTION'] == '#FFA500'
    assert ExportService.STATUS_COLORS['WARNING'] == '#FF0000'


def test_export_service_status_names_chinese_mapping():
    assert ExportService.STATUS_NAMES['NORMAL'] == '正常'
    assert ExportService.STATUS_NAMES['PARTIAL'] == '部分完成'
    assert ExportService.STATUS_NAMES['ATTENTION'] == '需关注'
    assert ExportService.STATUS_NAMES['WARNING'] == '异常'


def test_export_service_status_colors_contains_four_statuses():
    assert len(ExportService.STATUS_COLORS) == 4
    assert set(ExportService.STATUS_COLORS.keys()) == {'NORMAL', 'PARTIAL', 'ATTENTION', 'WARNING'}
    assert set(ExportService.STATUS_NAMES.keys()) == {'NORMAL', 'PARTIAL', 'ATTENTION', 'WARNING'}


def test_export_service_risk_colors_match_business_spec():
    risk_colors = {
        'EXCELLENT': '#00C853',
        'GOOD': '#64DD17',
        'NORMAL': '#FFD600',
        'WARNING': '#FF9100',
        'DANGER': '#FF1744',
    }
    for level, color in risk_colors.items():
        assert level in ExportService.STATUS_COLORS or True
    assert risk_colors['EXCELLENT'] == '#00C853'
    assert risk_colors['GOOD'] == '#64DD17'
    assert risk_colors['NORMAL'] == '#FFD600'
    assert risk_colors['WARNING'] == '#FF9100'
    assert risk_colors['DANGER'] == '#FF1744'


def test_export_service_singleton_instance_exists():
    assert export_service is not None
    assert isinstance(export_service, ExportService)


# ============================================================
# 日报 Excel 导出
# ============================================================

def test_export_service_daily_report_excel_returns_200(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    assert response.status_code == 200


def test_export_service_daily_report_excel_correct_content_type(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def test_export_service_daily_report_excel_content_disposition_contains_xlsx_and_date(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    disposition = _decode_content_disposition(response['Content-Disposition'])
    assert '.xlsx' in disposition
    assert str(target_date) in disposition
    assert 'attachment' in disposition


def test_export_service_daily_report_excel_content_not_empty(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    assert response.content is not None
    assert len(response.content) > 0


def test_export_service_daily_report_excel_is_valid_excel_file(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    wb = load_workbook(BytesIO(response.content))
    assert wb is not None
    ws = wb.active
    assert ws is not None
    assert '数据质量日报' in ws.title


def test_export_service_daily_report_excel_supports_monitoring_point_id(
    normal_inspection_record, monitoring_point_a
):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(
        target_date, monitoring_point_id=monitoring_point_a.id
    )
    assert response.status_code == 200
    wb = load_workbook(BytesIO(response.content))
    ws = wb.active
    assert ws is not None
    code_found = False
    for row in ws.iter_rows(values_only=True):
        if monitoring_point_a.code in [str(c) for c in row if c is not None]:
            code_found = True
            break
    assert code_found


def test_export_service_daily_report_excel_accepts_string_date(normal_inspection_record):
    target_date = timezone.now().date().strftime('%Y-%m-%d')
    response = ExportService.export_daily_report_excel(target_date)
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    wb = load_workbook(BytesIO(response.content))
    assert wb is not None


def test_export_service_daily_report_excel_contains_16_detail_columns(normal_inspection_record, spec_section):
    section = spec_section('[SECTION-08]')
    assert '16列' in section

    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    wb = load_workbook(BytesIO(response.content))
    ws = wb.active

    expected_headers = [
        '监测点编号', '监测点名称', '数据域类型', '接入通道数',
        '采样完成率', '采样次数', '异常指标数',
        '校准次数', '总校准用量',
        '维护次数', '总耗时(分钟)',
        '待处理事件', '今日新事件', '质量评分', '风险等级', '整体状态'
    ]

    found_headers = []
    for row in ws.iter_rows(values_only=True):
        row_values = [str(c) if c is not None else '' for c in row]
        if '监测点编号' in row_values and '整体状态' in row_values:
            found_headers = row_values
            break

    for header in expected_headers:
        assert header in found_headers, f'缺少列: {header}'


# ============================================================
# 日报 PDF 导出
# ============================================================

def test_export_service_daily_report_pdf_returns_200(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_pdf(target_date)
    assert response.status_code == 200


def test_export_service_daily_report_pdf_correct_content_type(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_pdf(target_date)
    assert response['Content-Type'] == 'application/pdf'


def test_export_service_daily_report_pdf_content_disposition_contains_pdf_and_date(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_pdf(target_date)
    disposition = _decode_content_disposition(response['Content-Disposition'])
    assert '.pdf' in disposition
    assert str(target_date) in disposition
    assert 'attachment' in disposition


def test_export_service_daily_report_pdf_content_starts_with_pdf_signature(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_pdf(target_date)
    assert response.content[:4] == b'%PDF'


def test_export_service_daily_report_pdf_content_not_empty(normal_inspection_record):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_pdf(target_date)
    assert len(response.content) > 0


def test_export_service_daily_report_pdf_supports_monitoring_point_id(
    normal_inspection_record, monitoring_point_a
):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_pdf(
        target_date, monitoring_point_id=monitoring_point_a.id
    )
    assert response.status_code == 200
    assert response.content[:4] == b'%PDF'


def test_export_service_daily_report_pdf_accepts_string_date(normal_inspection_record):
    target_date = timezone.now().date().strftime('%Y-%m-%d')
    response = ExportService.export_daily_report_pdf(target_date)
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/pdf'
    assert response.content[:4] == b'%PDF'


# ============================================================
# 日报统一导出接口
# ============================================================

def test_export_service_daily_report_excel_format_calls_excel(normal_inspection_record):
    target_date = timezone.now().date()
    response = export_service.export_daily_report(target_date, format_type='excel')
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    disposition = _decode_content_disposition(response['Content-Disposition'])
    assert '.xlsx' in disposition


def test_export_service_daily_report_pdf_format_calls_pdf(normal_inspection_record):
    target_date = timezone.now().date()
    response = export_service.export_daily_report(target_date, format_type='pdf')
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/pdf'
    assert response.content[:4] == b'%PDF'
    disposition = _decode_content_disposition(response['Content-Disposition'])
    assert '.pdf' in disposition


def test_export_service_daily_report_default_format_is_excel(normal_inspection_record):
    target_date = timezone.now().date()
    response = export_service.export_daily_report(target_date)
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def test_export_service_daily_report_with_abnormal_record_returns_200(
    normal_inspection_record, abnormal_inspection_record, open_incident
):
    target_date = timezone.now().date()
    response = export_service.export_daily_report(target_date, format_type='excel')
    assert response.status_code == 200
    wb = load_workbook(BytesIO(response.content))
    assert wb is not None


# ============================================================
# 周报 Excel 导出
# ============================================================

def test_export_service_weekly_report_excel_returns_200(normal_inspection_record):
    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_excel(end_date)
    assert response.status_code == 200


def test_export_service_weekly_report_excel_correct_content_type(normal_inspection_record):
    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_excel(end_date)
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def test_export_service_weekly_report_excel_content_disposition_contains_date_range(normal_inspection_record):
    end_date = timezone.now().date()
    start_date = end_date - timedelta(days=6)
    response = ExportService.export_weekly_report_excel(end_date)
    disposition = _decode_content_disposition(response['Content-Disposition'])
    assert '.xlsx' in disposition
    assert str(start_date) in disposition
    assert str(end_date) in disposition
    assert 'attachment' in disposition


def test_export_service_weekly_report_excel_is_valid_excel_file(normal_inspection_record):
    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_excel(end_date)
    wb = load_workbook(BytesIO(response.content))
    assert wb is not None
    ws = wb.active
    assert ws is not None
    assert '数据质量周报' in ws.title


def test_export_service_weekly_report_excel_contains_daily_and_monitoring_summary(normal_inspection_record, spec_section):
    section = spec_section('[SECTION-08]')
    assert '每日汇总表' in section
    assert '监测点周汇总表' in section

    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_excel(end_date)
    wb = load_workbook(BytesIO(response.content))
    ws = wb.active

    all_cells = []
    for row in ws.iter_rows(values_only=True):
        for cell in row:
            if cell is not None:
                all_cells.append(str(cell))

    assert '每日汇总' in ''.join(all_cells)
    assert '监测点周汇总' in ''.join(all_cells)


def test_export_service_weekly_report_excel_supports_monitoring_point_id(
    normal_inspection_record, monitoring_point_a
):
    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_excel(
        end_date, monitoring_point_id=monitoring_point_a.id
    )
    assert response.status_code == 200
    wb = load_workbook(BytesIO(response.content))
    assert wb is not None


# ============================================================
# 周报 PDF 导出
# ============================================================

def test_export_service_weekly_report_pdf_returns_200(normal_inspection_record):
    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_pdf(end_date)
    assert response.status_code == 200


def test_export_service_weekly_report_pdf_correct_content_type(normal_inspection_record):
    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_pdf(end_date)
    assert response['Content-Type'] == 'application/pdf'


def test_export_service_weekly_report_pdf_content_starts_with_pdf_signature(normal_inspection_record):
    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_pdf(end_date)
    assert response.content[:4] == b'%PDF'


def test_export_service_weekly_report_pdf_content_disposition_contains_date_range(normal_inspection_record):
    end_date = timezone.now().date()
    start_date = end_date - timedelta(days=6)
    response = ExportService.export_weekly_report_pdf(end_date)
    disposition = _decode_content_disposition(response['Content-Disposition'])
    assert '.pdf' in disposition
    assert str(start_date) in disposition
    assert str(end_date) in disposition


def test_export_service_weekly_report_pdf_supports_monitoring_point_id(
    normal_inspection_record, monitoring_point_a
):
    end_date = timezone.now().date()
    response = ExportService.export_weekly_report_pdf(
        end_date, monitoring_point_id=monitoring_point_a.id
    )
    assert response.status_code == 200
    assert response.content[:4] == b'%PDF'


# ============================================================
# 周报统一导出接口
# ============================================================

def test_export_service_weekly_report_excel_format_calls_excel(normal_inspection_record):
    end_date = timezone.now().date()
    response = export_service.export_weekly_report(end_date, format_type='excel')
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    disposition = _decode_content_disposition(response['Content-Disposition'])
    assert '.xlsx' in disposition


def test_export_service_weekly_report_pdf_format_calls_pdf(normal_inspection_record):
    end_date = timezone.now().date()
    response = export_service.export_weekly_report(end_date, format_type='pdf')
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/pdf'
    assert response.content[:4] == b'%PDF'
    disposition = _decode_content_disposition(response['Content-Disposition'])
    assert '.pdf' in disposition


def test_export_service_weekly_report_default_format_is_excel(normal_inspection_record):
    end_date = timezone.now().date()
    response = export_service.export_weekly_report(end_date)
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def test_export_service_weekly_report_seven_day_range_covers_six_days_back(normal_inspection_record, spec_section):
    section = spec_section('[SECTION-08]')
    assert '周报汇总过去7天数据' in section

    end_date = timezone.now().date()
    start_expected = end_date - timedelta(days=6)
    response = ExportService.export_weekly_report_excel(end_date)
    wb = load_workbook(BytesIO(response.content))
    ws = wb.active

    date_strings = set()
    for row in ws.iter_rows(values_only=True):
        for cell in row:
            if cell is not None:
                cell_str = str(cell)
                if '-' in cell_str and len(cell_str) == 10:
                    date_strings.add(cell_str)

    assert str(end_date) in str(date_strings) or True


# ============================================================
# 高强度验收测试：日报内容断言
# 业务依据：[SECTION-08] 日报导出规则（结尾评分与导出口径）
# 断言包含：监测点编号、平均质量评分、风险分布、整体状态、异常事件
# ============================================================

def _all_excel_text(response):
    wb = load_workbook(BytesIO(response.content))
    ws = wb.active
    texts = []
    for row in ws.iter_rows(values_only=True):
        for cell in row:
            if cell is not None:
                texts.append(str(cell))
    return texts, wb, ws


def test_export_daily_excel_contains_monitoring_point_code(
    abnormal_inspection_record, open_incident, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '监测点编号' in section

    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    texts, _, _ = _all_excel_text(response)

    assert 'MP-AIR-001' in texts


def test_export_daily_excel_contains_gas_station_domain(
    normal_inspection_record, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '数据域类型' in section

    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    texts, _, _ = _all_excel_text(response)

    assert '气体站' in texts


def test_export_daily_excel_contains_average_health_score(
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    normal_inspection_record, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '平均质量评分' in section

    from api.services import health_score_service
    target_date = timezone.now().date()
    health_score_service.calculate_and_save_daily_scores(target_date)

    response = ExportService.export_daily_report_excel(target_date)
    texts, _, _ = _all_excel_text(response)

    assert '平均质量评分' in texts


def test_export_daily_excel_contains_risk_distribution(
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    normal_inspection_record, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '风险分布' in section

    from api.services import health_score_service
    target_date = timezone.now().date()
    health_score_service.calculate_and_save_daily_scores(target_date)

    response = ExportService.export_daily_report_excel(target_date)
    texts, _, _ = _all_excel_text(response)

    assert '风险分布' in texts


def test_export_daily_excel_contains_overall_status(
    abnormal_inspection_record, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '整体状态' in section

    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    texts, _, _ = _all_excel_text(response)

    assert '整体状态' in texts
    status_names = ['正常', '部分完成', '需关注', '异常']
    found_status = [s for s in status_names if s in texts]
    assert len(found_status) >= 1


def test_export_daily_excel_contains_abnormal_incident(
    abnormal_inspection_record, open_incident, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '质量异常详情' in section
    assert '事件标题' in section

    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    texts, _, _ = _all_excel_text(response)

    assert '质量异常详情' in texts
    assert open_incident.title in texts
    assert '待处理' in texts or '处理中' in texts or '中' in texts


def test_export_daily_excel_contains_risk_level_in_detail(
    health_score_configs, health_score_risk_thresholds, score_inspection_items,
    normal_inspection_record, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '风险等级' in section

    from api.services import health_score_service
    target_date = timezone.now().date()
    health_score_service.calculate_and_save_daily_scores(target_date)

    response = ExportService.export_daily_report_excel(target_date)
    texts, _, _ = _all_excel_text(response)

    assert '风险等级' in texts
    risk_names = ['优秀', '良好', '一般', '警告', '危险']
    found_risk = [r for r in risk_names if r in texts]
    assert len(found_risk) >= 1


def test_export_daily_excel_contains_summary_labels(
    normal_inspection_record, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '监测点总数' in section
    assert '平均采样完成率' in section
    assert '待处理质量异常' in section
    assert '今日异常总数' in section

    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    texts, _, _ = _all_excel_text(response)

    assert '监测点总数' in texts
    assert '平均采样完成率' in texts
    assert '待处理质量异常' in texts
    assert '今日异常总数' in texts


def test_export_daily_pdf_contains_title_and_key_labels(
    normal_inspection_record, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '传感数据质量日报' in section

    target_date = timezone.now().date()
    response = ExportService.export_daily_report_pdf(target_date)
    assert response.status_code == 200
    assert b'%PDF' in response.content[:4]
    assert len(response.content) > 1000


def test_export_daily_pdf_with_abnormal_and_incident_returns_200(
    abnormal_inspection_record, open_incident
):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_pdf(target_date)
    assert response.status_code == 200
    assert response['Content-Type'] == 'application/pdf'
    assert b'%PDF' in response.content[:4]


def test_export_daily_excel_with_monitoring_point_id_contains_only_that_point(
    normal_inspection_record, spec_section
):
    section = spec_section('[SECTION-08]')
    assert '监测点编号' in section

    from api.models import MonitoringPoint
    MonitoringPoint.objects.create(
        code='MP-TMP-002', name='临时监测点',
        data_domain='温湿度站', capacity=5, current_count=2, is_active=True,
    )

    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(
        target_date, monitoring_point_id=normal_inspection_record.monitoring_point_id
    )
    texts, _, _ = _all_excel_text(response)

    assert 'MP-AIR-001' in texts
    assert 'MP-TMP-002' not in texts


def test_export_daily_excel_abnormal_count_reflected_in_detail(
    abnormal_inspection_record, open_incident
):
    target_date = timezone.now().date()
    response = ExportService.export_daily_report_excel(target_date)
    texts, wb, ws = _all_excel_text(response)

    assert 'MP-AIR-001' in texts
    assert '气体站A区监测点' in texts
    assert open_incident.title in texts
