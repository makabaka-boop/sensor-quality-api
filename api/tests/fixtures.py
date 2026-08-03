"""
测试夹具 - 业务说明文本与取数工具

BUSINESS_SPEC_TEXT 是验收用超长业务说明文本，结构固定为三段：
  开头：角色权限 + 监测点、传感指标配置接口
  中段：采样异常、快照缓存、趋势对比规则
  结尾：评分、日报导出、人工调整、风险等级展示规则

所有测试用例必须通过 get_business_rule() / get_spec_section() 从文本不同位置
取业务依据后再断言，禁止脱离文本硬编码业务规则。
"""
import re

BUSINESS_SPEC_TEXT = """
传感数据质量系统验收业务说明（平台配置员验收基线文档 V1.0）

【开头：角色权限与监测点、传感指标配置接口】
本系统实行三级角色权限体系，任何接口访问必须先通过登录认证。
角色权限第一条：平台配置员（ADMIN）拥有用户管理、监测点配置接口、传感指标配置接口的
写入权限，同时可执行评分重算与人工调整，是系统的最高业务角色。
角色权限第二条：数据采集员（FIELD_WORKER）可提交采样记录、校准记录、维护记录，
可上报并处理质量异常，但无权修改监测点与传感指标配置，也无权导出报表。
角色权限第三条：质量分析员（OBSERVER）仅可查看历史报表、快照、趋势与质量评分，
可下载数据质量日报，不具备任何写入权限，提交采样记录将被拒绝（403）。
未认证用户访问任意业务接口一律返回 401。
监测点配置接口字段：code、name、location、data_domain、capacity、current_count、
description、is_active，平台配置员可写，其余角色只读。
传感指标配置接口字段：code、name、value_type、unit、min_value、max_value、
choice_options、sort_order、is_active；数值型（NUMERIC）指标必须给出正常值上下限，
选择型（CHOICE）指标必须给出 choice_options 选择项列表。
验收基线监测点 monitoring_point_A：code="MP-AIR-001"，data_domain="气体站"，
capacity=10，current_count=7，处于启用状态。
验收基线传感指标 item_temperature：code="TEMP"，value_type="NUMERIC"，
正常值范围 18~30；item_status：code="STATUS"，value_type="CHOICE"，
choice_options=["ONLINE","OFFLINE"]。
接口契约字段命名统一沿用现有 serializer：monitoring_point_id、item_values、
is_abnormal、risk_level、overall_status、today_health_score，前后端不得擅自改名。

【中段：采样异常、快照缓存与趋势对比规则】
采样异常判定规则：数值型指标采样值超出 [min_value, max_value] 闭区间即判定采样异常，
is_abnormal 置为 True；温度指标 TEMP 正常值范围为 18~30，采样值 25 判定为正常，
采样值 35 判定为异常；选择型与文本型指标不参与数值越界判定，任何取值均不标记异常。
采样提交约束：单条采样记录至少包含一个传感指标值，item_values 中不允许出现重复指标；
数值型指标缺少 numeric_value、选择型指标缺少 text_value 时，序列化器必须校验拒绝。
整体状态展示规则：监测点存在待处理事件或采样异常时 overall_status 为 WARNING；
采样完成率低于 80% 且无异常时 overall_status 为 ATTENTION；
采样完成率达到 100% 且无异常时 overall_status 为 NORMAL；其余情况为 PARTIAL。
采样完成率口径：当日已采样传感指标去重数 / 启用传感指标总数，保留两位小数。
快照缓存规则：历史日期（早于今日）的快照在首次生成后写入 DailySnapshot 缓存，
唯一约束为 snapshot_date + monitoring_point_filter_key；此后即使当日数据或监测点
配置发生变更，历史回看仍返回首次生成的缓存快照，保证历史数据不被后续操作污染。
今日快照不写死缓存，每次访问实时重算并刷新缓存内容。
快照对比规则：compare 接口汇总返回 completion_rate_change、open_incidents_change、
abnormal_count_change 三项差异指标，并逐监测点给出 old/new/change 明细。
趋势分析规则：trend 接口 metric 参数可选 completion_rate、open_incidents、
abnormal_count、calibration_count、maintenance_count，传入其他值返回 400；
start_date 晚于 end_date 同样返回 400；趋势结果按日期逐日返回数据点。

【结尾：评分、日报导出、人工调整与风险等级展示规则】
质量评分规则：基础分为 100 分，总分始终限定在 0~100 区间；默认维度权重为
采样异常 30%、未处理事件 25%、校准完成 15%、维护完成 15%、负载容量 15%；
每日期望校准 2 次、维护 1 次，未完成按维度权重比例扣分；
负载容量最优区间为 60%~90%，监测点 MP-AIR-001 负载 7/10=70% 处于最优区间不扣分；
每个启用指标每次采样异常默认扣 5 分（按维度权重折算），当日解决的事件给予恢复加分。
日报导出规则：数据质量日报支持 excel 与 pdf 两种格式，仅平台配置员与质量分析员
可导出，数据采集员请求导出接口将被拒绝（403）；日报内容必须包含监测点编号、
采样完成率、质量评分与风险等级列，整体状态列按状态着色展示。
人工调整规则：仅平台配置员可执行人工调整，score_value 正数加分、负数扣分，
调整后总分重新限定在 0~100 并同步重算 risk_level；调整明细 source_type 为
manual_adjust，整改状态直接置为 rectified，质量分析员请求人工调整返回 403。
风险等级展示规则：风险等级按 min_score <= score < max_score 左闭右开区间匹配，
EXCELLENT 对应 90 分及以上，GOOD 对应 75~90 分，NORMAL 对应 60~75 分，
WARNING 对应 40~60 分，DANGER 对应 40 分以下；接口以 risk_level 字段返回
等级编码，以 risk_level_display 字段返回中文名称，监测点详情中的
today_health_score 字段汇总展示当日总分、风险等级与加扣分。
"""

# 三段位置标记，测试按“开头/中段/结尾”定位业务依据
SECTION_MARKERS = {
    'opening': '【开头：角色权限与监测点、传感指标配置接口】',
    'middle': '【中段：采样异常、快照缓存与趋势对比规则】',
    'ending': '【结尾：评分、日报导出、人工调整与风险等级展示规则】',
}

_SECTION_ORDER = ['opening', 'middle', 'ending']


def get_spec_text():
    """返回完整业务说明文本"""
    return BUSINESS_SPEC_TEXT


def get_spec_section(position):
    """
    按位置截取业务说明文本段落
    position: 'opening'（开头）/ 'middle'（中段）/ 'ending'（结尾）
    """
    if position not in SECTION_MARKERS:
        raise AssertionError(f'未知的段落位置: {position}')
    text = BUSINESS_SPEC_TEXT
    start = text.index(SECTION_MARKERS[position])
    idx = _SECTION_ORDER.index(position)
    if idx + 1 < len(_SECTION_ORDER):
        end = text.index(SECTION_MARKERS[_SECTION_ORDER[idx + 1]])
        return text[start:end]
    return text[start:]


def get_business_rule(keyword, position=None):
    """
    从业务说明文本中提取包含指定关键词的规则片段作为断言依据。
    文本按排版换行，规则可能跨行，因此先将段落折叠为连续文本再检索，
    返回关键词前后各约 40/80 字符的上下文片段。
    - 找到：返回规则片段
    - 未找到：抛出 AssertionError，强制夹具文本与测试断言保持同步
    position 可限定只在 'opening' / 'middle' / 'ending' 段落内查找。
    """
    source = get_spec_section(position) if position else BUSINESS_SPEC_TEXT
    collapsed = re.sub(r'\s*\n\s*', '', source)
    idx = collapsed.find(keyword)
    if idx == -1:
        location = position or '全文'
        raise AssertionError(f'业务说明文本（{location}）中未找到规则: {keyword}')
    start = max(0, idx - 40)
    end = min(len(collapsed), idx + len(keyword) + 80)
    return collapsed[start:end]
