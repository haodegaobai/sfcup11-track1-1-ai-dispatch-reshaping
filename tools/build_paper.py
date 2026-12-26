"""核对两张指标表，使用 XeLaTeX 或 Tectonic 编译，并检查成品分页。"""
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pymupdf
import study_tables

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
sys.path.insert(0, str(ROOT / "sim"))
import params


def expected_extracts():
    """从原始责任人、确认结果和派生处置生成论文的七个完整行。"""
    import logspec
    by_flow = {f: logspec.read_csv(ROOT / "logs" / (f + ".csv"))
               for f in ("current", "reshaped")}
    with (ROOT / "logs/dispositions.csv").open(encoding="utf-8-sig", newline="") as f:
        dispositions = list(csv.DictReader(f))
    if len(dispositions) != len(by_flow["reshaped"]):
        raise ValueError("处置表行数不符")
    for r, d in zip(by_flow["reshaped"], dispositions):
        denied = r["confirm_accepted"] is False
        terminal = "human_takeover" if denied else r["owner"]
        if ((str(r["task_id"]), r["stage"], r["owner"], terminal, str(denied)) !=
            (d["task_id"], d["stage"], d["owner_logged"], d["terminal_owner_derived"], d["rejected"])
            or float(d["included_takeover_sec"]) != (params.get("ai_takeover_sec") if denied else 0)
            or float(d["extra_recovery_sec"]) != r["fallback_handling_sec"]
            or abs(float(d["end_if_no_wait"]) - r["t_done"] - r["fallback_handling_sec"]) > 1e-6):
            raise ValueError(f"任务 {r['task_id']} 的人工处置与原始日志不符")

    def label(r):
        owner, rule = r["owner"], r["boundary"]
        if r["flow"] == "current":
            return {"human": "人工", "engine": "规则引擎"}[owner]
        if owner == "agent+human_confirm":
            decision = {True:"人工采纳", False:"否决并接管"}[r["confirm_accepted"]]
        elif owner == "fallback_takeover" and r["is_fallback"]:
            decision = f"回退，另加 {r['fallback_handling_sec']:g} 秒"
        elif owner == "agent":
            decision = "首次匹配" if rule == "B6" else "自主"
        else:
            raise ValueError(f"摘录中未预期的处置: {owner}")
        return f"{rule} {decision}"

    rows = []
    for flow, line in (("current",6), ("reshaped",6), ("reshaped",4), ("reshaped",18),
                       ("reshaped",19), ("current",28), ("reshaped",28)):
        r = by_flow[flow][line-2]
        rows.append(["现状" if flow == "current" else "重塑", str(line), str(r["task_id"]),
                     {"match":"匹配", "anomaly":"异常"}[r["stage"]], label(r),
                     str(r["t_trigger"]), str(r["t_done"])])
    return rows


def check_tex_numbers():
    data = json.loads((ROOT / "output/metrics.json").read_text("utf-8"))
    cur, new, imp = (data[k] for k in ("current", "reshaped", "improvement"))
    def delta(key):
        return "$" + study_tables.number(-imp[key],1) + r"\%$"

    rows = {}
    for label, key, drop, scale in (
        ("首次匹配决策周期（秒/单）", "avg_cycle_match_sec", "cycle_match_drop_pct", 1),
        ("平均决策周期·异常（秒/件）", "avg_cycle_anomaly_sec", "cycle_anomaly_drop_pct", 1),
        (r"人工介入率（\%）", "intervention_rate", "intervention_drop_pct", 100),
    ):
        rows[label] = [study_tables.number(cur[key]*scale,2), study_tables.number(new[key]*scale,2), delta(drop)]
    rows[r"回退率（\%）"] = ["不适用", study_tables.number(100*new['fallback_rate'],2),
                          f"上限 {100*params.get('metric_fallback_cap'):.0f}\\%"]
    extra = {
        "累计匹配（秒/单）": [study_tables.number(cur['match_recovery_sec'],3), study_tables.number(new['match_recovery_sec'],3), delta("match_recovery_drop_pct")],
        "累计匹配 P95（秒）": [str(cur["p95_match_recovery_sec"]), str(new["p95_match_recovery_sec"]), "---"],
        "异常周期 P95（秒）": [str(cur["p95_cycle_anomaly_sec"]), str(new["p95_cycle_anomaly_sec"]), "---"],
    }
    problems = []
    tex = (PAPER / "main.tex").read_text("utf-8")
    for header, expected in (("指标（单位）", rows), ("指标 &", rows | extra)):
        table = tex.split(header, 1)[-1].split(r"\end{tabular}", 1)[0]
        for label, values in expected.items():
            actual = [[c.strip() for c in line.removesuffix("\\\\").split("&")]
                      for line in table.splitlines() if line.startswith(label + " &")]
            if len(actual) != 1 or actual[0][1:4] != values:
                problems.append(f"{header} {label} 应为 {values}")
    # 单独检查样本与分母，避免全文搜索被相同数字掩盖。
    cc, nc = cur["counts"], new["counts"]
    sample = [f"各 {nc['match_tasks']} 行", f"各 {nc['anomaly_tasks']} 行",
              f"{cc['manual_tasks']} / {nc['manual_tasks']} 任务",
              f"{nc['fallback_tasks']} / {nc['autonomous_tasks']} 任务",
              "含回退接管", "按单取分位", "按异常任务取分位"]
    def table_rows(header):
        if tex.count(header) != 1:
            problems.append("表头缺失或重复 " + header)
            return []
        part = tex.split(header, 1)[1].split(r"\end{tabular}", 1)[0]
        return [[c.strip() for c in l.strip().removesuffix("\\\\").split("&")]
                for l in part.splitlines()[1:] if "&" in l]
    main_table = table_rows("指标 & 现状 & 重塑")
    if [r[-1] for r in main_table] != sample:
        problems.append("样本/分母或统计口径与日志不符")
    def load(name):
        return json.loads((ROOT / "output" / (name + ".json")).read_text("utf-8"))
    paired, control, scene = load("paired_trials"), load("audit_controls"), load("dispatch")
    ms = load("sensitivity")["E_multiseed"]
    expected = [[f"{r['accuracy']:.0%}".replace("%",r"\%"), f"{r['fallback']}/{r['den']}",
                 study_tables.number(r['cumulative'],3), str(v['exceed']), str(v['slower']), str(v['slower_passing'])]
                for r, v in zip(paired["grid"], ms, strict=True) if r["accuracy"] == v["accuracy"]]
    if table_rows("输入准确率 & 主种子回退") != expected:
        problems.append("四档回退与多种子表不符")
    comparisons = []
    for key, label in zip(("legacy_early","legacy_late","split_early","split_late"),
                          ("固定，提前","固定，延迟","更换，提前","更换，延迟")):
        r = paired[key]
        comparisons.append([label, study_tables.number(r['baseline'],3), study_tables.number(r['mean'],3), str(r["slower"]),
                            str(r["slower_passing"]), str(r["exceed"])])
    if table_rows("任务与标签 & 现状") != comparisons:
        problems.append("配对试验表与结果不符")
    with (ROOT / "logs/paired_trials.csv").open(encoding="utf-8-sig", newline="") as f:
        trials = list(csv.DictReader(f))
    seed_table = []
    for stream, label in (("legacy", "固定"), ("split", "更换")):
        section = [r for r in trials if r["stream"] == stream]
        early_rows = [r for r in section if r["rule"] == "early"]
        late_rows = [r for r in section if r["rule"] == "late"]
        keys = ("task_seed", "engine_seed", "decision_seed")
        def seed_keys(rows):
            return sorted(tuple(int(r[k]) for k in keys) for r in rows)
        if (len(section) != 2000 or len(early_rows) != 1000 or
                seed_keys(early_rows) != seed_keys(late_rows)):
            problems.append("附录样本量或标签配对错误 " + label)
            continue
        spans = []
        for key in keys:
            values = sorted({int(r[key]) for r in early_rows})
            if len(values) == 1:
                spans.append(str(values[0]))
            else:
                if len(values) != 1000 or values[-1] - values[0] != 999:
                    problems.append("附录种子不连续 " + key)
                spans.append(f"{values[0]}--{values[-1]}")
        means = [sum(float(r["baseline"]) for r in group) / len(group)
                 for group in (early_rows, late_rows)]
        seed_table.append([label, *spans, f"{means[0]:.3f} / {means[1]:.3f}"])
    if table_rows("样本组 & 任务种子") != seed_table:
        problems.append("附录种子范围或基线与配对明细不符")
    late, early = paired["legacy_late"], paired["legacy_early"]
    alt, policy = control["reshaped"], paired["confirm_all"]
    c0, c1 = control["current"]["cumulative_sec"], alt["cumulative_sec"]
    stress = control["joint_anomaly_sec"]
    weather = control["same_weather_cumulative_sec"]
    checks = [
        f"回退率 $={nc['fallback_tasks']}/{nc['autonomous_tasks']}$",
        f"主种子累计匹配为现状 {c0:.3f} 秒、重塑 {c1:.3f} 秒，千次重塑均值为 {late['mean']:.3f} 秒",
        f"累计匹配为 {c0:.3f} 秒；重塑增加 {alt['new_fallback']} 次回退，累计匹配为 {c1:.3f} 秒",
        f"较慢次数升至 {late['slower']} 次",
        f"由 {early['slower']} 次升至 {late['slower']} 次",
        f"其中 {early['slower_passing']} 次仍满足",
        f"累计匹配升至 {control['takeover_120_cumulative_sec']:.3f} 秒",
        f"首次匹配为 {control['joint_fast_baseline_sec']:.3f} 秒",
        f"{stress['current']:.2f} 对 {stress['reshaped']:.2f} 秒",
        f"累计匹配分别为 {weather['current']:.3f} 和 {weather['reshaped']:.3f} 秒",
        f"{policy['rejected']} 单被否决", f"累计匹配 {policy['cumulative']:.3f} 秒",
        f"最终 {scene['assigned']} 单获派、{scene['held']} 单挂起",
        f"B2 触发 {scene['boundaries']['B2']} 次，B4 触发 {scene['boundaries']['B4']} 次",
    ]
    for text in checks:
        if tex.count(text) != 1:
            problems.append("正文或摘要核对失败 " + text)
    try:
        if table_rows("文件 & 行 & 任务") != expected_extracts():
            problems.append("论文摘录与日志的责任主体、确认结果、接管动作或时间不符")
    except (ValueError, KeyError, IndexError) as exc:
        problems.append(str(exc))
    for stream, group in (("legacy","固定组"), ("split","更换组")):
        shift = paired["transitions"][stream]
        phrase = (f"{group}有 {shift['became_slower']} 组由未变慢转为变慢，"
                  f"反向 {shift['ceased_slower']} 组")
        if phrase not in tex:
            problems.append("种子配对转移与论文不符: " + group)
    with (ROOT/"logs/dispatch.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) < 17:
        problems.append("空间日志缺少第 18 行")
    else:
        example = rows[16]
        riders = example["candidates"].split()
        detail = (f"第 18 行，任务 {example['task_id']} 触发 {example['boundary']}，"
                  f"展示的三名候选中首推 {example['rider']}，调度员确认后该骑手负载为 {example['load']}。")
        if (len(riders) != 3 or riders[0] != example["rider"] or example["decision"] != "confirmed"
                or example["confirmation"] != "accepted" or detail not in tex):
            problems.append("附录的空间决策、首推或骑手负载与日志不符")
    denied = [r for r in rows if r["held_reason"] == "rejected_no_alternative"]
    if len(denied) != 1 or len(rows) != scene["events"]:
        problems.append("空间决策数或否决后无备选事件数不符")
    else:
        r = denied[0]
        facts = [f"{scene['held_reasons']['deadline']} 单在时限筛选后没有候选",
                 f"任务 {r['task_id']} 仅剩 {r['candidates']}",
                 f"容量为 1 时获派 {scene['capacity_one']['assigned']} 单"]
        if (r["confirmation"] != "rejected" or r["decision"] != "held" or
                r["feasible_count"] != "1" or any(t not in tex for t in facts)):
            problems.append("空间挂起原因或容量对照与论文不符")
    problems.extend(study_tables.verify(tex))
    return problems


def inspect_pdf(path):
    with pymupdf.open(path) as pdf:
        pages = ["".join(page.get_text().split()) for page in pdf]
        if any(abs(p.rect.width - 595.28) > 1 or abs(p.rect.height - 841.89) > 1 for p in pdf):
            raise ValueError("论文存在非 A4 页面")
    if len(pages) < 3 or "主要结果概括" not in pages[0] or "摘要" not in pages[1]:
        raise ValueError("首页或次页摘要位置错误")
    refs = next((i for i, t in enumerate(pages) if t.startswith("参考文献")), None)
    if refs is None or refs < 2 or refs - 1 > 20:
        raise ValueError("参考文献未另页或正文与附录超过 20 页")
    for phrase in ("337组由未变慢转为变慢", "任务957仅剩R098", "配对种子与跨样本复核",
                   "共享调度员时的授权选择", "先验证可行性", "引擎优先", "并集风险分别为", "未完成的审批"):
        if phrase not in "".join(pages):
            raise ValueError("不是当前修订稿，缺少正文证据: " + phrase)
    return len(pages), refs - 1


def main():
    errors = check_tex_numbers()
    if errors:
        raise ValueError("\n".join(errors))
    shutil.copy2(PAPER / "template/sfcompetition.cls", PAPER / "sfcompetition.cls")
    if shutil.which("xelatex"):
        commands = [["xelatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"]] * 2
    elif shutil.which("tectonic"):
        commands = [["tectonic", "--untrusted", "--keep-logs", "main.tex"]]
    else:
        raise RuntimeError("请安装 XeLaTeX 或 Tectonic")
    for command in commands:
        subprocess.run(command, cwd=PAPER, check=True)
    log = (PAPER / "main.log").read_text("utf-8", errors="replace")
    if re.search(r"Missing character|Undefined control sequence|(?:Citation|Reference) .* undefined|Overfull \\[hv]box \((?:[1-9]\d+)\.", log):
        raise ValueError("编译日志含缺字、未定义引用或明显溢出，请检查 paper/main.log")
    pages, body = inspect_pdf(PAPER / "main.pdf")
    print(f"paper/main.pdf 共 {pages} 页，正文及附录 {body} 页，指标、配对结果和处置摘录核对通过。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
