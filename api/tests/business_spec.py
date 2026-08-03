"""
业务说明文本夹具（超长）与业务依据检索工具。

本模块提供一份贯穿整个传感数据质量系统的《业务说明》长文本，被所有测试模块共享：

- 开头（head）：角色权限体系，以及监测点、传感指标的配置接口约定；
- 中段（middle）：采样异常判定、快照缓存复用、趋势对比等运行期规则；
- 结尾（tail）：质量评分、日报导出、人工调整以及风险等级展示的口径。

后续测试必须通过 ``spec_rule`` 从文本的不同位置取出业务依据，再据此断言，
以确保测试用例的期望值与业务说明保持单一事实来源（single source of truth）。
"""

# =============================================================================
# 一份超长业务说明文本。为了让不同测试可以从不同位置取业务依据，
# 文本被显式切成 head / middle / tail 三段，每段都带有可检索的关键词行。
# =============================================================================

BUSINESS_SPEC_HEAD = """\
【第一部分 · 角色权限与配置接口】
本传感数据质量系统面向三类账号角色，权限自上而下收敛，互不越权。
[角色-平台配置员] 平台配置员（ADMIN）负责监测点、传感指标、评分权重与风险阈值的配置；
    平台配置员对监测点接口 /api/monitoring-points/ 与传感指标接口 /api/inspection-items/ 拥有写入权限，
    可执行创建、更新与删除；同时平台配置员可以提交采样、校准、维护等原始记录。
[角色-数据采集员] 数据采集员（FIELD_WORKER）负责日常采样、校准、维护记录的提交与质量异常的上报处置；
    数据采集员对 /api/inspection-records/ 拥有写入权限，但对监测点与传感指标配置接口只有只读权限。
[角色-质量分析员] 质量分析员（OBSERVER）只负责查看历史快照、趋势、质量评分并导出数据质量日报，
    质量分析员没有任何写入权限：既不能配置监测点或传感指标，也不能提交采样记录，
    对配置接口发起写操作时必须返回 403。
[配置接口-监测点] 监测点使用编号 code 唯一标识，具备数据域类型 data_domain、通道容量 capacity 与接入通道数 current_count；
    监测点列表接口对所有登录用户只读开放，写操作仅限平台配置员。
[配置接口-传感指标] 传感指标使用编码 code 唯一标识，并以值类型 value_type 区分：
    数值型 NUMERIC 通过正常值下限 min_value 与上限 max_value 界定合格区间；
    选择型 CHOICE 通过选择项列表 choice_options 约束可选值；
    传感指标写操作仅限平台配置员，其他角色只读。
[配置接口-读写边界] 任何未认证请求一律拒绝；已认证但角色不匹配的写操作返回 403，只读请求正常返回 200。
"""

BUSINESS_SPEC_MIDDLE = """\
【第二部分 · 采样异常、快照缓存与趋势对比】
[采样异常-数值型] 对数值型传感指标，采样值落在 [min_value, max_value] 闭区间内判为正常，
    严格小于下限或严格大于上限判为异常；边界值（等于下限或上限）视为正常。
    以温度指标为例，正常区间为 18 到 30：温度 25 正常，温度 17.9 异常，温度 30.1 异常，
    而边界温度 18 与 30 均为正常；采样缺失数值（None）视为异常。
[采样异常-选择型] 对选择型传感指标，只要取值属于 choice_options 即视为正常，
    例如状态指标取 ONLINE 或 OFFLINE 都不产生异常，选择型指标不参与数值越界判定。
[采样异常-写入校验] 提交采样记录时，数值型指标缺 numeric_value、选择型指标缺 text_value 均返回 400；
    同一条采样记录中若出现重复的 inspection_item_id 返回 400；item_values 为空同样返回 400。
[采样异常-标记落库] 采样值是否异常在写入时即计算并落库到 is_abnormal 字段，异常项会进入当日快照的 abnormal_items 列表。
[快照缓存-历史冻结] 历史日期（早于今日）的快照一旦首次计算即写入 DailySnapshot 缓存，
    再次查询直接复用缓存结果，此后即便修改传感指标上下限也不会污染历史回看数据。
[快照缓存-当日刷新] 今日快照每次查询都会重新计算并覆盖写入缓存，保证当日数据实时反映最新提交。
[快照指标] 单个监测点快照包含采样完成率 completion_rate、异常数量 abnormal_count、
    待处理事件数、整体状态 overall_status 等字段；整体状态在存在待处理事件或异常项时为 WARNING，
    完成率低于 80 为 ATTENTION，完成率达到 100 为 NORMAL，其余为 PARTIAL。
[趋势对比-口径] 趋势接口按天逐日计算指定 metric 的取值序列；对比接口输出两日之间
    completion_rate、open_incidents、abnormal_count 等指标的差值（change = 新值 - 旧值）。
[趋势对比-事件时间线] 质量异常时间线按时间正序还原从上报（CREATED）到状态变更（STATUS_CHANGED）
    直至解决（RESOLVED）的全过程。
"""

BUSINESS_SPEC_TAIL = """\
【第三部分 · 质量评分、日报导出、人工调整与风险等级展示】
[评分-五维聚合] 质量评分以基础分 100 起算，按五个维度加权扣分：
    采样异常 inspection_abnormal、未处理质量异常 open_incidents、校准完成 calibration_completion、
    维护完成 maintenance_completion、负载容量占比 capacity_ratio；
    总分 total_score = 基础分 - 总扣分 + 总加分，并钳制在 0 到 100 之间。
[评分-明细溯源] 每一笔扣分或加分都会生成一条评分明细，记录 score_type、source_type、score_value、
    关联对象（inspection_item 或 incident）以及整改状态 rectification_status。
[评分-恢复加分] 当日被解决或关闭的质量异常会产生恢复加分（source_type=incident_resolved）。
[日报导出-格式] 数据质量日报支持 excel 与 pdf 两种格式：excel 的 content-type 为
    application/vnd.openxmlformats-officedocument.spreadsheetml.sheet，
    pdf 的 content-type 为 application/pdf 且字节流以 %PDF 开头；
    file_format 传入非法值返回 400，日期格式非法返回 400。
[日报导出-权限] 日报导出仅限平台配置员与质量分析员，数据采集员无导出权限。
[人工调整-权限与钳制] 人工调整评分仅限平台配置员，质量分析员调用返回 403；
    正数为加分、负数为扣分，调整后的总分同样钳制在 0 到 100 之间，
    并写入一条 source_type=manual_adjust 的评分明细。
[风险等级-阈值] 风险等级按总分映射：90 及以上为 EXCELLENT，75 到 90 为 GOOD，
    60 到 75 为 NORMAL，40 到 60 为 WARNING，40 以下为 DANGER。
[风险等级-一致展示] 风险等级 risk_level 必须在评分列表、评分详情、仪表盘汇总
    以及监测点序列化器的 today_health_score 中保持一致展示。
[重算-权限] 评分重算 recalculate 仅限平台配置员，其他角色返回 403。
"""


# 三段拼接成完整业务说明；以段落标题分隔，便于人工阅读与关键词定位。
BUSINESS_SPEC_TEXT = "\n".join([
    BUSINESS_SPEC_HEAD,
    BUSINESS_SPEC_MIDDLE,
    BUSINESS_SPEC_TAIL,
])


_POSITION_MAP = {
    'head': BUSINESS_SPEC_HEAD,
    'middle': BUSINESS_SPEC_MIDDLE,
    'tail': BUSINESS_SPEC_TAIL,
    # 常用别名
    'begin': BUSINESS_SPEC_HEAD,
    'start': BUSINESS_SPEC_HEAD,
    'end': BUSINESS_SPEC_TAIL,
}


def spec_section(position):
    """返回业务说明指定位置的整段文本。position ∈ {head, middle, tail}。"""
    key = position.lower()
    if key not in _POSITION_MAP:
        raise ValueError(f'未知的业务说明位置: {position}，可选 head/middle/tail')
    return _POSITION_MAP[key]


def spec_rule(keyword, position=None):
    """
    从业务说明文本中取出包含 ``keyword`` 的业务依据行。

    这是所有测试断言的业务依据来源：测试先用 ``spec_rule`` 定位规则文本，
    确认业务口径确实存在，再据此对被测代码的实际行为做断言。

    参数:
        keyword: 需要检索的关键词（子串匹配）。
        position: 限定检索范围，取 head/middle/tail；为 None 时在全文检索。

    返回:
        命中该关键词的所有文本行拼接成的字符串（去除首尾空白）。

    异常:
        AssertionError: 当业务说明中找不到该关键词时抛出，
            用于在业务口径缺失时让测试快速失败。
    """
    haystack = spec_section(position) if position else BUSINESS_SPEC_TEXT
    matched = [line.strip() for line in haystack.splitlines() if keyword in line]
    assert matched, f'业务说明{("(" + position + ")") if position else ""}中缺少关键词: {keyword}'
    return '\n'.join(matched)
