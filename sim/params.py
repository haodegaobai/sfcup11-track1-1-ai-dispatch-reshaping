# -*- coding: utf-8 -*-
"""
赛题1.1 参数单一真源（Single Source of Truth）
================================================
来源：官方数据包 SF-AI-DP-2026-V1.xlsx 六张表 + 题面 §一~§六
纪律：
  1. 任何脚本/原型/论文引用参数，一律从本模块读取，禁止硬编码；
  2. 每条参数必须带 reason（取值理由）与 assumption（是否团队假设）；
  3. 取区间中值的一律标注 assumption=True，并在论文脚注说明（坑#7）；
  4. 参数值若改动，只需改本文件 + 重跑 tools/gen_param_table.py。

字段说明
--------
id          : 唯一标识，代码里用 P['id'] 取值
name        : 中文名
src         : 来源（表名 + 行描述），论文脚注直接引用
unit        : 单位
low / high  : 题面给的区间（无区间时为 None）
value       : 本队取值
rule        : 取值规则 —— 只允许以下五种
              measured  / midpoint / example_§6 / scenario_switch / team_set
reason      : 取值理由（必填）
assumption  : 是否「团队假设」（True 时论文必须标注）
sens        : 敏感性分析档位（list），None 表示不做敏感性
status      : confirmed（与数据包一致）/ pending（待校准）
"""

from __future__ import annotations

import math

# ---------------------------------------------------------------- 全局运行设定
SEED = 20261127          # 团队设定：以大赛启动日为种子，保证可复现
N_TASKS = 1000           # 样本量：§六示例口径，满足坑#4（小样本失真）
HIGH_VALUE_INJECT = 1    # 固定注入高价值件数量（坑#4：仅为闭环可验证，不用于估计自然发生率）


# ---------------------------------------------------------------- 参数表
# rule 取值域：measured / midpoint / example_§6 / scenario_switch / team_set
PARAMS: list[dict] = [

    # ===================== §一 末端调度场景 =====================
    dict(id="scene_daily_volume", name="单网点日均派件量（淡季）", unit="件/日",
         src="数据包·末端调度场景 第1行", low=3000, high=6000, value=4500,
         rule="midpoint", sens=None, status="confirmed",
         reason="无实测网点规模，取区间中值 4500。该参数只用于论文的场景声明，"
                "不参与 1000 单模拟（模拟样本量按 §六 固定为 1000）。",
         assumption=True),

    dict(id="scene_peak_multiplier", name="旺季峰值倍数", unit="倍",
         src="数据包·末端调度场景 第2行", low=2.5, high=3.5, value=3.0,
         rule="midpoint", sens=None, status="confirmed",
         reason="取中值 3.0 作为旺季压力情景描述；基准验证不做旺季放大。",
         assumption=True),

    dict(id="scene_density_city", name="派送点位密度（城市网点）", unit="个/km²",
         src="数据包·末端调度场景 第3行", low=80, high=150, value=115,
         rule="midpoint", sens=None, status="confirmed",
         reason="取中值 115，作为「一平方公里内约 115 个派送点」的场景描述，用于论证"
                "匹配决策的组合复杂度（点位密度越高，人工排序越依赖经验）。",
         assumption=True),

    dict(id="scene_density_county", name="派送点位密度（县域网点）", unit="个/km²",
         src="数据包·末端调度场景 第4行", low=20, high=50, value=35,
         rule="midpoint", sens=None, status="confirmed",
         reason="取中值 35。注：交接文档第8节漏记此参数，本次补录。"
                "说明本方案面向城市网点，县域仅作对照。",
         assumption=True),

    dict(id="scene_time_window", name="时效窗口类型", unit="—",
         src="数据包·末端调度场景 第5行", low=None, high=None, value="半日",
         rule="example_§6", sens=None, status="confirmed",
         reason="§六 最小可行验证示例明确使用「半日」。选它可与官方示例对齐，"
                "避免答辩时口径不一致。同城2小时留作敏感性情景（不进入主验证）。",
         assumption=False),

    dict(id="scene_delivery_min_manual", name="平均每单派送耗时（纯人工）", unit="分钟/件",
         src="数据包·末端调度场景 第6行", low=3, high=6, value=4.5,
         rule="midpoint", sens=None, status="confirmed",
         reason="取中值 4.5。该参数不进入 §五 决策周期指标（周期只算决策环节），"
                "仅用于论文中「决策周期占全链路时长比例」的量级说明。",
         assumption=True),

    dict(id="scene_delivery_min_robot", name="派送耗时（无人车接驳+人工上门）人工段", unit="分钟/件",
         src="数据包·末端调度场景 第7行", low=2, high=4, value=3.0,
         rule="midpoint", sens=None, status="confirmed",
         reason="取中值 3.0。交接文档第8节漏记此参数。本方案不改造运力，"
                "仅在论文「适用条件」中指出：若叠加无人车接驳，人工段可再降。",
         assumption=True),

    dict(id="scene_anomaly_total", name="异常件比例（合计）", unit="占比",
         src="数据包·末端调度场景 第8行 + §六示例", low=0.05, high=0.12, value=0.08,
         rule="example_§6", sens=[0.05, 0.08, 0.12], status="confirmed",
         reason="§六 示例明确取 8%，且三个分项（改址3%+无人接3%+拒收2%）恰好加总为 8%，"
                "落在 §四 各分项区间内。用示例值可保证与官方最小可行验证可比。"
                "敏感性档取区间下界 5%、本值 8%、上界 12%。",
         assumption=False),

    # ===================== §二 现状调度规则 =====================
    dict(id="cur_match_manual_sec", name="人工调度决策耗时（订单匹配）", unit="秒/单",
         src="数据包·现状调度规则 第1行", low=8, high=15, value=12,
         rule="example_§6", sens=[8, 12, 15], status="confirmed",
         reason="§六 示例用 12 秒/单。与区间中值 11.5 相差 0.5 秒，取示例值以保持"
                "与官方示例一致，并在敏感性分析中给出 8 秒（乐观）与 15 秒（悲观）。",
         assumption=False),

    dict(id="cur_anomaly_manual_sec", name="人工调度决策耗时（异常重调度）", unit="秒/件",
         src="数据包·现状调度规则 第2行", low=30, high=90, value=60,
         rule="example_§6", sens=[30, 60, 90], status="confirmed",
         reason="§六 示例用 60 秒/件（正好区间中值）。异常重调度含查信息、联系客户、改派，"
                "60 秒是可辩护的中位工作量。",
         assumption=False),

    dict(id="cur_engine_ratio", name="规则引擎自动匹配比例", unit="占比",
         src="数据包·现状调度规则 第3行", low=0.40, high=0.60, value=0.50,
         rule="example_§6", sens=[0.40, 0.50, 0.60], status="confirmed",
         reason="§六 示例：规则引擎处理 50% 简单匹配，其余人工。取示例值。"
                "敏感性分析回应「现状基线是否被高估」（引擎比例越低，现状越慢，改善越大）。",
         assumption=False),

    dict(id="cur_engine_sec", name="规则引擎匹配耗时", unit="秒/单",
         src="数据包·现状调度规则 第4行", low=1, high=3, value=2,
         rule="example_§6", sens=[1, 2, 3], status="confirmed",
         reason="§六 示例用 2 秒/单。敏感性档取区间下界 1、本值 2、上界 3（F 组）。",
         assumption=False),

    dict(id="cur_confirm_steps", name="人工确认环节数量（现状流程）", unit="个/单",
         src="数据包·现状调度规则 第5行", low=1, high=2, value=1,
         rule="team_set", sens=[1, 2], status="confirmed",
         reason="环节数是整数，区间 [1,2] 无整数中值，故按 team_set 登记并说明："
                "取区间下界 1 是保守选择——低估现状人工环节数会低估现状工作量，"
                "从而低估改善幅度，对结论不利。该参数仅用于文档记录，未接入模拟。",
         assumption=True),

    dict(id="cur_intervention_ref", name="人工介入率（现状·校验值）", unit="占比",
         src="数据包·现状调度规则 第6行 + §六「按55%计」", low=0.40, high=0.60, value=0.55,
         rule="example_§6", sens=None, status="confirmed",
         reason="此值不是「填入§五」的结论，而是模拟结果的校验锚点（§二注明确禁止直接填）。"
                "模拟得到的现状介入率应与 55% 同量级；若偏差过大，说明模拟规则写错了。",
         assumption=False),

    # ===================== §三 智能体能力 =====================
    dict(id="ai_match_sec", name="智能体调度决策耗时（匹配）", unit="秒/单",
         src="数据包·智能体能力 第1行", low=0.5, high=2.0, value=1.5,
         rule="example_§6", sens=[0.5, 1.5, 2.0], status="confirmed",
         reason="§六 示例用 1.5 秒/单。敏感性档取区间下界 0.5、本值、上界 2.0。",
         assumption=False),

    dict(id="ai_anomaly_sec", name="智能体调度决策耗时（异常重调度）", unit="秒/件",
         src="数据包·智能体能力 第2行", low=3, high=10, value=6.5,
         rule="midpoint", sens=[3, 6.5, 10], status="confirmed",
         reason="§六 未给该值，按坑#7 取区间中值 **6.5** 秒/件（不是 6——审计 M3 指出原值"
                "与'中值'表述不符，已改为真中值）。敏感性档取区间下界 3、本值 6.5、上界 10。",
         assumption=True),

    dict(id="ai_accept_rate", name="智能体建议采纳率", unit="占比",
         src="数据包·智能体能力 第3行", low=0.75, high=0.90, value=0.825,
         rule="midpoint", sens=[0.75, 0.825, 0.90], status="confirmed",
         reason="取中值 82.5%。此项对应待校准项 D-2：试点未建模（默认100%采纳），"
                "正式版必须抽签——采纳失败的任务转入人工接管，计入介入但不计回退。",
         assumption=True),

    dict(id="ai_accuracy", name="智能体自主执行准确率", unit="占比",
         src="数据包·智能体能力 第4行（要求团队设定并论证）", low=0.90, high=0.97, value=0.93,
         rule="team_set", sens=[0.90, 0.93, 0.97], status="confirmed",
         reason="官方原文要求「团队须设定并论证」，故按 team_set 登记（审计 M3：原 rule=midpoint "
                "但取值 93% 并非中值 93.5%，表述失准）。论证：①93% 位于官方区间 [90%,97%] 内、"
                "取整便于表述；②模拟回退率 69/918=7.52%，低于 10% 上限；③单种子（20261127）"
                "0.5 个百分点步长扫描的首个通过档为 90.0%（9.59%，仅低于上限 0.41 个百分点）；"
                "但固定同批任务更换 1000 个决策种子后，90% 档有 489/1000=48.9% 超限，"
                "93% 档 1/1000，97% 档 0——因此 90% 只是单种子首个通过档，不是上线门槛；"
                "④93% 是留余量的模拟参数，真实启用前须用独立数据实测准确率并先定可接受超限概率。",
         assumption=True),

    dict(id="ai_confirm_sec", name="人工确认耗时", unit="秒/单",
         src="数据包·智能体能力 第5行", low=5, high=15, value=10,
         rule="example_§6", sens=[5, 10, 15], status="confirmed",
         reason="§六 示例用 10 秒/单（含审阅候选方案并选择）。",
         assumption=False),

    dict(id="ai_takeover_sec", name="人工接管耗时", unit="秒/件",
         src="数据包·智能体能力 第6行", low=30, high=120, value=75,
         rule="midpoint", sens=[30, 75, 120], status="confirmed",
         reason="取中值 75 秒/件（人从头处理，含查信息、联系、改派），"
                "与现状异常重调度 60 秒相比更慢，符合「接管是兜底而非常态」的业务直觉。",
         assumption=True),

    # ===================== §四 异常场景 =====================
    dict(id="anom_addr", name="改址发生率", unit="占比",
         src="数据包·异常场景 第1行", low=0.02, high=0.05, value=0.03,
         rule="example_§6", sens=None, status="confirmed",
         reason="§六 示例取 3%。落在区间内。",
         assumption=False),

    dict(id="anom_reject", name="拒收/退货发生率", unit="占比",
         src="数据包·异常场景 第2行", low=0.01, high=0.03, value=0.02,
         rule="example_§6", sens=None, status="confirmed",
         reason="§六 示例取 2%。落在区间内。",
         assumption=False),

    dict(id="anom_no_answer", name="无人接/无法进入发生率", unit="占比",
         src="数据包·异常场景 第3行", low=0.02, high=0.04, value=0.03,
         rule="example_§6", sens=None, status="confirmed",
         reason="§六 示例取 3%。落在区间内。三项合计 8%，与异常件比例参数自洽。",
         assumption=False),

    dict(id="anom_weather", name="天气突变发生率", unit="占比",
         src="数据包·异常场景 第4行", low=0.0, high=0.08, value=0.0,
         rule="scenario_switch", sens=[0.0, 0.02, 0.08], status="confirmed",
         reason="基准场景关闭（0%）：§六 示例不含天气，且天气是「全局事件」而非逐单独立事件，"
                "把它塞进逐单抽签会破坏独立性假设。改为独立情景开关：开启时对整批任务"
                "施加区域性影响，专门用于论证三级边界中「全局事件不上自主执行」的那条规则。",
         assumption=True),

    dict(id="anom_high_value", name="高价值件（≥5000元）发生率", unit="占比",
         src="数据包·异常场景 第5行", low=0.001, high=0.005, value=0.003,
         rule="example_§6", sens=None, status="confirmed",
         reason="§六 示例取 0.3%。1000 单期望 3 单；另固定注入 1 单保证闭环可验证。"
                "注入单不得用于估计自然发生率（坑#4）。",
         assumption=True),

    # ===================== §五 指标 / 运行 =====================
    dict(id="metric_fallback_cap", name="回退率上限", unit="占比",
         src="数据包·指标计算模板 第5行（团队设定值及理由）", low=None, high=None, value=0.10,
         rule="team_set", sens=[0.05, 0.10, 0.15], status="confirmed",
         reason="团队设定 10%，沿用 §六 示例。独立论证（D-9，2026-12-17 按工程复审报告重算）："
                "回退意味着一次匹配决策被推翻，代价是人工接管 75 秒（现状人工匹配 12 秒的 6.25 倍）"
                "+ 一次派送延误风险。① 成本算术：若 1000 单均自主执行、回退率 10%，额外接管成本"
                " = 1000×10%×75 = 7500 秒（原稿误写 750 秒，少算 10 倍）；按实际自主分母 918 单，"
                "严格不超过 10% 最多回退 91 单，接管成本 = 91×75 = 6825 秒（按 10% 粗算"
                " 918×10%×75 = 6885 秒）；现状人工匹配 = 531×12 = 6372 秒（规则引擎 469×2 = 938 秒，"
                "合计 7310 秒；原稿误写的 10,800 秒不是日志复算值）。② 净收益并非自动成立："
                "固定其他成本，首次匹配时间节省 = (7.31−1.52)×1000 = 5790 秒，按每次回退 75 秒"
                "只够 77 次（第 78 次即反转），持平点 = 5790/(918×75) = 8.41%。10% 上限高于该持平点："
                "回退率超过 8.41% 后，计入接管的匹配周期反而慢于现状。③ 因此 10% 的真实含义是"
                "风险容忍上限，而不是匹配周期净收益的保证；团队接受它的前提是人工介入率下降"
                "（53.10%→15.10%）与异常周期缩短（60.00→27.75 秒）的综合收益。若只以匹配周期为目标，"
                "可接受的回退率应约为 8.4%（77 次）。",
         assumption=True),
]


# ---------------------------------------------------------------- 便捷访问
P: dict = {p["id"]: p["value"] for p in PARAMS}

# 敏感性覆盖映射：参数 id → 组号（与 tools/sensitivity.py 一致）。
# 放在真源里，避免生成器与敏感性脚本各存一份导致漂移（审计 M4）。
SENS_COVERAGE: dict[str, str] = {
    "ai_accuracy": "A 组",
    "ai_accept_rate": "A 组",
    "cur_match_manual_sec": "B 组",
    "cur_engine_ratio": "B 组",
    "anom_weather": "C 组",
    "metric_fallback_cap": "E 组（上限基准）",
    "ai_match_sec": "F 组",
    "ai_anomaly_sec": "F 组",
    "ai_confirm_sec": "F 组",
    "ai_takeover_sec": "F 组",
    "cur_engine_sec": "F 组",
    "cur_anomaly_manual_sec": "F 组",
}

SENS_UNCOVERED_REASON: dict[str, str] = {
    "scene_anomaly_total": "改变它会重抽任务集，破坏与现状『同一批任务』的对比；异常周期是子集内均值，"
                           "异常率只改变子集规模、不改变分环节决策时长，故不做重抽样敏感性",
    "cur_confirm_steps": "现状流程的文档记录项，未接入模拟（模拟只按引擎/人工二分支），不影响四项指标",
}


def get(pid: str):
    """按 id 取参数值；未登记直接报错，防止拼写错误静默取到 None。"""
    if pid not in P:
        raise KeyError(f"参数未登记: {pid}（请先写入 params.py）")
    return P[pid]


def simulation_params(keys, overrides=None):
    """解析模拟覆盖项。允许压力测试取值，禁止未知键、非有限数和无效概率。"""
    overrides = {} if overrides is None else overrides
    unknown = overrides.keys() - set(keys)
    if unknown:
        raise ValueError(f"当前流程无此参数: {sorted(unknown)}")
    result = {key: overrides.get(key, get(key)) for key in keys}
    for key, value in result.items():
        if type(value) not in (float, int) or not math.isfinite(value):
            raise ValueError(f"{key} 应为有限数")
        if key.endswith("_sec"):
            if value <= 0:
                raise ValueError(f"{key} 耗时应大于零")
        elif not 0 <= value <= 1:
            raise ValueError(f"{key} 概率应位于 [0, 1]")
    return result


def validate() -> list[str]:
    """自检：返回问题列表，空列表表示通过。阶段一验收标准用。"""
    problems: list[str] = []
    allowed_rules = {"measured", "midpoint", "example_§6", "scenario_switch", "team_set"}
    seen = set()
    for p in PARAMS:
        pid = p["id"]
        if pid in seen:
            problems.append(f"{pid}: id 重复")
        seen.add(pid)
        if p["rule"] not in allowed_rules:
            problems.append(f"{pid}: rule 非法 {p['rule']}")
        if not p.get("reason"):
            problems.append(f"{pid}: 缺少取值理由")
        if not p.get("src"):
            problems.append(f"{pid}: 缺少来源")
        if p["rule"] in {"midpoint", "team_set", "scenario_switch"} and not p.get("assumption"):
            problems.append(f"{pid}: rule={p['rule']} 必须标注 assumption=True")
        if p.get("low") is not None and not (p["low"] <= p["value"] <= p["high"]):
            problems.append(f"{pid}: 取值 {p['value']} 越界 [{p['low']}, {p['high']}]")
        # 审计 24/D5：rule=midpoint 的取值必须等于区间中值（不能只是标了 midpoint）
        if p["rule"] == "midpoint" and p.get("low") is not None and p.get("high") is not None:
            mid = (p["low"] + p["high"]) / 2
            if abs(p["value"] - mid) > 1e-9:
                problems.append(f"{pid}: rule=midpoint 但取值 {p['value']} ≠ 区间中值 {mid}")
    # 自洽性：三项异常发生率之和应等于异常件比例
    total = P["anom_addr"] + P["anom_reject"] + P["anom_no_answer"]
    if abs(total - P["scene_anomaly_total"]) > 1e-9:
        problems.append(f"异常分项之和 {total:.3f} ≠ scene_anomaly_total {P['scene_anomaly_total']}")
    return problems


if __name__ == "__main__":
    import sys
    issues = validate()
    print(f"参数条数: {len(PARAMS)}   假设数: {sum(1 for p in PARAMS if p['assumption'])}")
    print("自检:", "通过" if not issues else "发现问题")
    for i in issues:
        print("  -", i)
    sys.exit(1 if issues else 0)
