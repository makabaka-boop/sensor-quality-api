"""
业务说明文本夹具（超长文本）
后续测试必须从该文本的不同位置取业务依据进行断言。
段落结构：
  开头：角色权限、监测点配置接口、传感指标配置接口
  中段：采样异常规则、快照缓存规则、趋势对比规则
  结尾：评分规则、日报导出规则、人工调整规则、风险等级展示规则
"""

BUSINESS_SPEC_TEXT = """
=== 传感数据质量系统业务说明（平台配置员验收版） ===

【第一部分：角色权限与配置接口】

系统采用三级角色权限体系：
1. 平台配置员（ADMIN）：拥有监测点配置、传感指标配置、用户管理、质量评分配置、
   风险等级阈值配置、评分传感指标配置、手动调整质量评分、重新计算评分等全部权限。
   监测点配置接口路径为 /api/monitoring-points/，支持 CRUD、active 子接口获取启用的监测点，
   支持按 data_domain、is_active 过滤，支持 code/name/location 搜索。
   传感指标配置接口路径为 /api/inspection-items/，支持 CRUD、active 子接口、
   batch_update_order 批量排序子接口，支持 value_type/unit/is_active 过滤。
   质量评分维度配置位于 /api/health-score-configs/，提供 batch_update_weights 和
   initialize_defaults 子接口；评分传感指标配置位于 /api/health-score-inspection-items/，
   提供 batch_update 子接口；风险等级阈值配置位于 /api/health-score-risk-thresholds/。
2. 数据采集员（FIELD_WORKER）：可提交采样记录、校准记录、维护记录，可上报和处理质量异常，
   不能进行监测点和传感指标的配置写入，不能手动调整评分。
3. 质量分析员（OBSERVER）：仅具有只读权限，可查看历史快照、趋势对比、质量评分报表，
   可导出数据质量日报和周报，不能写入任何业务数据。

所有写接口必须通过 JWT Bearer Token 认证，未认证请求一律返回 401，权限不足返回 403。
监测点的序列化字段必须包含 monitoring_point_id、code、name、data_domain、capacity、
current_count、is_active、today_health_score 等字段；
传感指标必须包含 id、code、name、value_type、min_value、max_value、choice_options、unit 等字段。

【第二部分：监测点与传感指标基准数据】

本次验收使用的监测点基准为 monitoring_point_A：
code="MP-AIR-001"，name="一号气体站"，data_domain="气体站"，capacity=10，current_count=7，
location="A 区气体监测站"，is_active=True。该监测点通道容量为 10，当前接入 7 个通道，
占比 70%，处于负载最优区间（60%-90%）。

传感指标基准：
- item_temperature：code="TEMP"，name="温度"，value_type="NUMERIC"，unit="°C"，
  min_value=18，max_value=30。数值低于 18 或高于 30 判定为采样异常，is_abnormal=True。
- item_status：code="STATUS"，name="设备状态"，value_type="CHOICE"，
  choice_options=["ONLINE", "OFFLINE"]，unit=""，无 min/max 限制。

数值型指标（NUMERIC）在序列化校验时要求 numeric_value 非空；布尔型要求 boolean_value 非空；
文本型与选择型要求 text_value 非空。提交采样记录时 item_values 至少包含一个传感指标，
且不能出现重复 inspection_item_id。采样记录接口字段必须沿用 monitoring_point_id、
item_values、is_abnormal、inspection_time 等命名。

【第三部分：采样异常规则】

采样异常在数据采集员提交采样记录时由系统自动判定：
- 对于 NUMERIC 类型指标，若数值低于 min_value 或高于 max_value，则 is_abnormal=True；
  等于边界值视为正常（例如温度 18.0 和 30.0 均为正常）。
- 对于非 NUMERIC 类型指标（BOOLEAN/TEXT/CHOICE），系统不自动判定异常，is_abnormal 默认为 False。
- 采样记录提交成功后，系统自动触发当日质量评分的重算，
  调用 health_score_service.recalculate_on_data_change。
- 采样异常数量将作为质量评分的扣分维度，每次异常根据指标配置的 penalty_per_abnormal 扣分，
  扣分受维度权重上限保护，不会因单次异常扣掉整个维度全部权重。
- 异常项在快照中通过 abnormal_items 返回，包含 inspection_item_code、value、record_time。

【第四部分：快照缓存规则】

历史数据质量快照使用 DailySnapshot 表缓存，以避免当前配置变更影响历史回看：
- 快照按 (snapshot_date, monitoring_point_filter_key) 唯一约束存储，
  monitoring_point_filter_key 为监测点 ID 或字符串 "all"。
- 查询历史日期（target_date < today）时，若已存在缓存快照则直接返回缓存数据；
  若不存在则实时计算并写入缓存（get_or_create）。
- 查询当日（today）时，每次都重新计算并通过 update_or_create 刷新缓存。
- 未来日期不写入缓存，仅实时计算。
- 快照数据结构中必须包含 overall_status（整体状态）、inspection.completion_rate、
  incidents.open_count、calibration、maintenance、health_score 等字段。
- overall_status 取值：NORMAL（完成率 100% 且无异常无未处理事件）、
  PARTIAL（80% <= 完成率 < 100%）、ATTENTION（完成率 < 80%）、
  WARNING（存在 open_incidents 或 abnormal_items）。

【第五部分：趋势对比规则】

趋势对比基于快照服务提供：
- compare_snapshots(date1, date2) 返回两日的 completion_rate_change、
  open_incidents_change、abnormal_count_change 以及每个监测点的差异明细。
- get_trend_data(start_date, end_date, metric) 按日返回趋势序列，
  metric 可选值包括 completion_rate、open_incidents、abnormal_count、
  calibration_count、maintenance_count。
- weekly_trend 子接口固定返回过去 7 天（含今日）的趋势。
- rollback 子接口返回历史日期快照、当前日期快照以及两者的 comparison。
- 趋势数据中每日都包含 snapshot_summary，用于前端绘制变化曲线。

【第六部分：质量评分规则】

质量评分基础分为 100 分，采用多维度加权模型，默认权重配置：
- inspection_abnormal（采样异常数量）权重 30%
- open_incidents（未处理质量异常）权重 25%
- calibration_completion（校准完成情况）权重 15%
- maintenance_completion（维护完成情况）权重 15%
- capacity_ratio（负载容量占比）权重 15%

校准完成率：当日校准记录数 / 预期 2 次，上限 100%。
维护完成率：当日维护记录数 / 预期 1 次，上限 100%。
负载容量占比：current_count / capacity * 100，最优区间 60%-90%，
低于 60 判为负载不足，高于 90 判为负载过载，偏离 50 个百分点扣半维度分。
未处理质量异常按严重程度乘系数：LOW=0.5、MEDIUM=1.0、HIGH=1.5、CRITICAL=2.0。
当日已解决的质量异常每条最多加 3 分恢复分（RECOVERY）。
总分 clamp 在 [0, 100]，保留两位小数。
评分字段必须包含 total_score、base_score、deduction、addition、risk_level、
inspection_abnormal_count、open_incidents_count、calibration_completion_rate、
maintenance_completion_rate、capacity_ratio、is_calculated。

【第七部分：日报与周报导出规则】

数据质量日报导出路径 /api/reports/daily/，支持 file_format=excel|pdf，
可选 monitoring_point_id、date 参数；默认导出今日 Excel 日报。
周报路径 /api/reports/weekly/，以 end_date 向前推 6 天共 7 天。
Excel 日报使用 openpyxl 生成，包含汇总信息、监测点详情、质量异常详情三个区块，
Content-Type 为 application/vnd.openxmlformats-officedocument.spreadsheetml.sheet，
Content-Disposition 附件文件名形如 "数据质量日报_YYYY-MM-DD.xlsx"。
PDF 日报使用 reportlab 生成 A4 横向版式，Content-Type 为 application/pdf。
导出权限：平台配置员和质量分析员可导出（CanExportReports），数据采集员不可导出。
周报包含每日汇总和监测点周汇总两个表格，整体状态按异常优先、其次完成率判定。

【第八部分：人工调整与风险等级展示规则】

仅平台配置员可通过 /api/health-scores/<pk>/manual-adjust/ 手动调整评分，
请求体必须包含 score_value（正数加分，负数扣分）和 description（调整原因）。
人工调整会写入 HealthScoreDetail，source_type='manual_adjust'，
rectification_status='rectified'，operator 为当前用户，并实时更新 record.total_score。
总分更新公式：total_score = clamp(base_score - deduction + addition, 0, 100)。
风险等级阈值（HealthScoreRiskThreshold）默认：
- EXCELLENT 优秀：90 <= score < 101，颜色 #00C853
- GOOD 良好：75 <= score < 90，颜色 #64DD17
- NORMAL 一般：60 <= score < 75，颜色 #FFD600
- WARNING 警告：40 <= score < 60，颜色 #FF9100
- DANGER 危险：0 <= score < 40，颜色 #FF1744
today_health_score 字段必须返回 total_score、risk_level、risk_level_display、
deduction、addition。风险等级在监测点详情、日报导出、仪表板中均需展示对应颜色和中文名。
质量分析员可查看评分趋势、仪表板汇总；仪表板返回 today_snapshot、yesterday_snapshot、
weekly_trend、open_incidents、high_priority_incidents、health_score_summary、
health_score_trend 等字段。

=== 业务说明结束 ===
"""


def get_business_spec_section(keyword):
    """
    从业务说明文本中按关键字定位段落，用于测试从文本不同位置取业务依据。
    返回包含该关键字的第一个段落（以空行分段）。
    """
    paragraphs = [p.strip() for p in BUSINESS_SPEC_TEXT.split("\n\n") if p.strip()]
    for p in paragraphs:
        if keyword in p:
            return p
    return ""
