"""
传感数据质量系统业务规格说明书
本文件作为测试夹具的核心业务依据，所有测试必须从本文本的不同位置提取规则进行断言。
段落标记使用 [SECTION-xx] 便于定位。
"""

BUSINESS_SPEC = """
[SECTION-01] 角色权限体系
本系统采用三级角色权限模型，所有接口访问均需通过JWT身份认证。
平台配置员（ADMIN）：拥有系统最高配置权限，可进行用户管理、监测点CRUD、传感指标CRUD、质量评分维度配置、风险等级阈值配置、评分传感指标配置；可手动调整质量评分、触发评分重算、更新整改状态。
数据采集员（FIELD_WORKER）：可提交日常采样记录、校准记录、维护记录，可上报质量异常并更新事件处理状态；可查看与自己相关的原始记录，但不能访问系统配置接口。
质量分析员（OBSERVER）：仅具有只读权限，可查看历史快照、时间轴回滚、差异对比、趋势分析、质量评分和评分明细；可导出Excel和PDF格式的数据质量日报与周报；不能提交任何业务数据，不能修改系统配置。

[SECTION-02] 监测点配置接口
监测点（MonitoringPoint）是监测网络的基本单元，由平台配置员统一配置。
监测点编号（code）必须全局唯一，最大长度50字符；监测点名称（name）最大长度100字符；数据域类型（data_domain）用于分类，如"气体站"、"温湿度站"、"视觉站"等。
通道容量（capacity）表示该监测点最大可接入的传感通道数，接入通道数（current_count）表示当前已接入数量，current_count不应超过capacity。
监测点支持启用/禁用（is_active），禁用的监测点不参与快照计算和质量评分。
监测点列表接口支持按data_domain和is_active筛选，支持按code、name、location搜索。
所有登录用户均可查看监测点列表，但仅平台配置员可创建、修改、删除监测点。
活跃监测点接口（/api/monitoring-points/active/）返回所有is_active=True的监测点。

[SECTION-03] 传感指标配置接口
传感指标（InspectionItem）定义需要采样的具体指标项，由平台配置员统一管理。
指标编码（code）必须全局唯一，最大长度50字符；值类型（value_type）支持NUMERIC（数值型）、BOOLEAN（布尔型）、TEXT（文本型）、CHOICE（选择型）四种。
数值型指标可配置正常值下限（min_value）和正常值上限（max_value），系统根据此范围自动判断采样值是否异常。
选择型指标通过choice_options（JSON数组）配置可选项，如["ONLINE","OFFLINE"]。
单位（unit）支持摄氏度、百分比、千克、升、ppm等预设单位，也支持CUSTOM自定义单位。
传感指标支持排序（sort_order），平台配置员可通过batch_update_order接口批量调整排序。
所有登录用户可查看传感指标，仅平台配置员可写入。活跃指标接口返回所有is_active=True的指标。

[SECTION-04] 采样异常判定规则
数据采集员提交采样记录时，每条记录包含一个监测点在某个时间点的多个传感指标值。
系统自动判定数值型指标是否异常：当numeric_value低于min_value或高于max_value时，is_abnormal标记为True。
非数值型指标（BOOLEAN、TEXT、CHOICE）不进行自动异常判定，is_abnormal默认为False。
采样记录中item_values至少包含一个传感指标值，且同一采样记录中不能出现重复的inspection_item_id。
采样记录提交后，系统自动触发该监测点当日质量评分重算（recalculate_on_data_change）。
采样记录支持按monitoring_point_id、inspector_id筛选，支持按date_from/date_to日期范围筛选，支持has_abnormal参数过滤含异常的记录。
数据采集员可通过my_records接口查看自己提交的所有采样记录，通过today接口查看今日采样记录。
异常指标数（abnormal_count）是快照计算中的关键指标，影响监测点整体状态判定。

[SECTION-05] 快照缓存机制
系统使用DailySnapshot模型保存历史数据质量快照，确保历史回看不受当前配置变更影响。
快照按日期和监测点筛选键（monitoring_point_filter_key）唯一约束，'all'表示全部监测点。
当查询历史日期（target_date < today）的快照时，系统优先从DailySnapshot表读取已缓存的快照；若不存在则实时计算并缓存。
当查询今日快照时，系统实时计算并使用update_or_create更新缓存，确保今日数据实时反映最新状态。
未来日期的快照不进行缓存。
快照数据包含：日期、监测点总数、平均采样完成率、待处理质量异常数、今日异常总数、平均质量评分、风险等级分布、各监测点详细快照。
每个监测点快照包含：采样信息（完成率、异常指标列表）、校准信息、维护信息、质量异常信息、健康评分、整体状态（overall_status）。

[SECTION-06] 趋势对比规则
系统支持两个日期间的快照对比（compare_snapshots），返回汇总差异和各监测点差异。
汇总差异包括：采样完成率变化（completion_rate_change）、待处理事件数变化（open_incidents_change）、异常总数变化（abnormal_count_change）。
监测点级差异包括：采样完成率、校准次数、维护次数、待处理事件、新增事件的新旧值和变化量。
系统标记整体状态是否发生变化（status_changed），并返回old_status和new_status。
趋势数据接口（get_trend_data）支持按时间范围获取逐日趋势，可选指标包括：completion_rate（采样完成率）、open_incidents（待处理事件）、abnormal_count（异常总数）、calibration_count（校准次数）、maintenance_count（维护次数）。
时间轴回滚接口（rollback）返回历史日期快照、当前快照及两者对比，用于配置变更前后的状态比对。
趋势对比仅包含在两个日期都存在的监测点（交集）。

[SECTION-07] 质量评分计算规则
质量评分采用多维加权模型，基础分为100分，通过扣分和加分计算最终总分。
评分维度包括：采样异常数量（inspection_abnormal，默认权重30%）、未处理质量异常（open_incidents，默认权重25%）、校准完成情况（calibration_completion，默认权重15%）、维护完成情况（maintenance_completion，默认权重15%）、负载容量占比（capacity_ratio，默认权重15%）。
各维度权重总和为100%，平台配置员可调整权重和启用状态。
采样异常扣分：每个启用的传感指标异常按penalty_per_abnormal（默认5分）乘以维度权重比例扣分，单维度扣分不超过该维度加权基础分。
未处理事件扣分：按严重程度乘以系数（LOW=0.5, MEDIUM=1.0, HIGH=1.5, CRITICAL=2.0），基础扣分10分乘以维度权重比例。
校准完成率：每日期望校准2次，按实际次数/期望值计算得分；维护完成率：每日期望维护1次。
负载容量占比：60%-90%为最优区间得满分，偏离此区间按偏离程度扣分，最多扣该维度50%。
当日解决的质量异常给予恢复加分（recovery_score），每个已解决事件最多加3分。
总分限制在0-100分之间，四舍五入保留两位小数。

[SECTION-08] 日报导出规则
数据质量日报支持Excel（.xlsx）和PDF两种格式，由平台配置员和质量分析员可导出。
Excel日报包含：标题行（传感数据质量日报 - 日期）、汇总信息区（监测点总数、平均采样完成率、待处理质量异常、今日异常总数、平均质量评分、风险分布、导出时间）。
监测点详情表包含16列：监测点编号、名称、数据域类型、接入通道数、采样完成率、采样次数、异常指标数、校准次数、总校准用量、维护次数、总耗时、待处理事件、今日新事件、质量评分、风险等级、整体状态。
质量异常详情表包含：监测点编号、事件标题、严重程度、状态、发生时间、上报人等信息。
整体状态颜色映射：NORMAL=绿色(#00FF00)、PARTIAL=黄色(#FFFF00)、ATTENTION=橙色(#FFA500)、WARNING=红色(#FF0000)。
风险等级颜色：EXCELLENT=#00C853、GOOD=#64DD17、NORMAL=#FFD600、WARNING=#FF9100、DANGER=#FF1744。
PDF日报使用横向A4纸张，包含与Excel相同的汇总和详情数据，表格样式带颜色标记。
周报汇总过去7天数据，包含每日汇总表和监测点周汇总表。

[SECTION-09] 人工调整规则
平台配置员可对已计算的质量评分进行手动调整（manual_adjust）。
调整参数包括score_value（调整分值，正数加分，负数扣分）和description（调整原因，最大500字符）。
人工调整在HealthScoreDetail表中记录一条明细，source_type为'manual_adjust'，score_type根据正负值为ADDITION或DEDUCTION。
调整后总分重新计算：total_score = max(0, min(100, base_score - deduction + addition))，并重新判定风险等级。
人工调整记录包含操作人（operator）和整改状态（rectification_status='rectified'）。
平台配置员可通过recalculate接口触发指定日期所有监测点或单个监测点的评分重算，重算会覆盖已有评分记录并重建明细。
评分明细支持更新整改状态（update_rectification），整改完成时记录rectified_at时间和操作人。

[SECTION-10] 风险等级展示规则
风险等级分为五级：EXCELLENT（优秀，90-100分）、GOOD（良好，75-90分）、NORMAL（一般，60-75分）、WARNING（警告，40-60分）、DANGER（危险，0-40分）。
阈值区间规则：min_score <= score < max_score，例如90分属于EXCELLENT（90<=90<101），75分属于GOOD（75<=75<90）。
平台配置员可通过HealthScoreRiskThreshold配置各风险等级的min_score、max_score、显示颜色（color）和描述（description）。
监测点整体状态（overall_status）判定规则：有未处理事件或异常指标时为WARNING；采样完成率低于80%为ATTENTION；采样完成率100%为NORMAL；其余为PARTIAL。
快照接口返回risk_level（英文标识）和risk_level_display（中文显示），前端根据color字段渲染对应颜色。
仪表板汇总（dashboard_summary）返回平均评分、风险等级分布、评分最低的5个监测点（top_issues）。
今日健康评分（today_health_score）嵌入监测点序列化数据中，包含total_score、risk_level、risk_level_display、deduction、addition。
"""


def get_section(section_marker):
    """从业务<[PLHD70_never_used_51bce0c785ca2f68081bfa7d91973934]>取指定段落的文本"""
    lines = BUSINESS_SPEC.split('\n')
    capturing = False
    result = []
    for line in lines:
        if line.strip().startswith(section_marker):
            capturing = True
            result.append(line)
            continue
        if capturing and line.strip().startswith('[SECTION-'):
            break
        if capturing:
            result.append(line)
    return '\n'.join(result).strip()


def get_spec_text():
    """获取完整业务说明文本"""
    return BUSINESS_SPEC
