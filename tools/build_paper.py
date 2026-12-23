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
        commands = [["tectonic", "--keep-logs", "main.tex"]]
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
