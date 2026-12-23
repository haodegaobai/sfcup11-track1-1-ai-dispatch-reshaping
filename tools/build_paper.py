"""核对两张指标表，使用 XeLaTeX 或 Tectonic 编译，并检查成品分页。"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
sys.path.insert(0, str(ROOT / "sim"))
import params


def check_tex_numbers():
    data = json.loads((ROOT / "output/metrics.json").read_text("utf-8"))
    cur, new, imp = (data[k] for k in ("current", "reshaped", "improvement"))
    def delta(key):
        return "$" + f"{-imp[key]:.1f}" + r"\%$"

    rows = {}
    for label, key, drop, scale in (
        ("首次匹配决策周期（秒/单）", "avg_cycle_match_sec", "cycle_match_drop_pct", 1),
        ("平均决策周期·异常（秒/件）", "avg_cycle_anomaly_sec", "cycle_anomaly_drop_pct", 1),
        (r"人工介入率（\%）", "intervention_rate", "intervention_drop_pct", 100),
    ):
        rows[label] = [f"{cur[key]*scale:.2f}", f"{new[key]*scale:.2f}", delta(drop)]
    rows[r"回退率（\%）"] = ["不适用", f"{100*new['fallback_rate']:.2f}",
                          f"上限 {100*params.get('metric_fallback_cap'):.0f}\\%"]
    extra = {
        "累计匹配（秒/单）": [f"{cur['match_recovery_sec']:.3f}", f"{new['match_recovery_sec']:.3f}", delta("match_recovery_drop_pct")],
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
                 f"{r['cumulative']:.3f}", str(v['exceed']), str(v['slower']), str(v['slower_passing'])]
                for r, v in zip(paired["grid"], ms, strict=True) if r["accuracy"] == v["accuracy"]]
    if table_rows("输入准确率 & 主种子回退") != expected:
        problems.append("四档回退与多种子表不符")
    comparisons = []
    for key, label in zip(("legacy_early","legacy_late","split_early","split_late"),
                          ("固定，提前","固定，延迟","更换，提前","更换，延迟")):
        r = paired[key]
        comparisons.append([label, f"{r['baseline']:.3f}", f"{r['mean']:.3f}", str(r["slower"]),
                            str(r["slower_passing"]), str(r["exceed"])])
    if table_rows("任务与标签 & 现状") != comparisons:
        problems.append("配对试验表与结果不符")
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
    # 对照论文摘录，包括实际 CSV 行号和时间戳。
    import logspec
    logs = {k:logspec.read_csv(ROOT / "logs" / (v+".csv")) for k,v in
            [("现状","current"),("重塑","reshaped")]}
    extracts = table_rows("文件 & 行 & 任务")
    if len(extracts) != 7:
        problems.append("日志样本数变化")
    for label, line, tid, stage, action, start, end in extracts:
        row = logs[label][int(line)-2]
        if (str(row["task_id"]), row["stage"], str(row["t_trigger"]), str(row["t_done"])) != (
                tid, {"匹配":"match","异常":"anomaly"}[stage], start, end):
            problems.append(f"{label} 第 {line} 行与日志不符")
        if label == "重塑" and not action.startswith(row["boundary"]):
            problems.append(f"任务 {tid} 边界错误")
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
    print(f"paper/main.pdf 共 {pages} 页，正文及附录 {body} 页，两处指标表已逐格核对。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
