# -*- coding: utf-8 -*-
"""编译论文（两遍）并自检页数与关键警告

用法: python tools/build_paper.py
纪律: 编译前从 paper/template/ 同步 .cls，防止类文件被误改后仍在用旧副本。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"


def check_tex_numbers() -> list[str]:
    """40.11：把论文正文中的关键数字与 output/metrics.json 自动比对。"""
    mp = ROOT / "output" / "metrics.json"
    if not mp.exists():
        return ["output/metrics.json 不存在，无法比对论文数字（先运行 tools/run_all.py）"]
    m = json.loads(mp.read_text(encoding="utf-8"))
    cur, new = m["current"], m["reshaped"]
    tex = (PAPER / "main.tex").read_text(encoding="utf-8")
    expect = {
        f"{cur['avg_cycle_match_sec']:.2f}": "现状首次匹配周期",
        f"{new['avg_cycle_match_sec']:.2f}": "重塑首次匹配周期",
        f"{cur['avg_cycle_anomaly_sec']:.2f}": "现状异常周期",
        f"{new['avg_cycle_anomaly_sec']:.2f}": "重塑异常周期",
        f"{cur['intervention_rate'] * 100:.2f}": "现状介入率",
        f"{new['intervention_rate'] * 100:.2f}": "重塑介入率",
        f"{new['fallback_rate'] * 100:.2f}": "回退率",
        f"{new['match_recovery_sec']}": "累计匹配周期",
        f"{new['p95_match_recovery_sec']}": "匹配含回退 P95",
        f"{new['p95_cycle_anomaly_sec']}": "异常周期 P95",
        f"{m['improvement']['cycle_match_drop_pct']:.1f}": "首次匹配降幅",
        f"{m['improvement']['match_recovery_drop_pct']:.1f}": "累计匹配降幅",
    }
    return [f"论文缺少 {desc} 数值 {tok}" for tok, desc in expect.items() if tok not in tex]


def main() -> int:
    shutil.copy2(PAPER / "template" / "sfcompetition.cls", PAPER / "sfcompetition.cls")

    for i in (1, 2):
        r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                           cwd=PAPER, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            print(f"第 {i} 遍 xelatex 失败，见 paper/main.log")
            print((r.stdout or "")[-1500:])
            return 1

    log = (PAPER / "main.log").read_text(encoding="utf-8", errors="replace")
    bad = [ln for ln in log.splitlines()
           if re.search(r"Missing character|Undefined control sequence|Overfull \\hbox \(\d{2,}", ln)]

    miss = check_tex_numbers()
    if miss:
        print("论文数字与 metrics.json 不一致:")
        for x in miss:
            print("  -", x)
        return 1

    try:
        import pymupdf
        n = pymupdf.open(PAPER / "main.pdf").page_count
    except Exception:
        # 备用解析器：数 PDF 页对象；仍失败则报错退出，不静默跳过（审计 29）
        data = (PAPER / "main.pdf").read_bytes()
        n = len(re.findall(rb"/Type\s*/Page\b", data))
    if n <= 0:
        print("无法读取 PDF 页数，构建失败")
        return 1

    print(f"编译完成: paper/main.pdf")
    print(f"页数: {n}（首页 1 页 + 论文/附录 {n - 2} 页 + 参考文献另起；论文部分上限 20 页）")
    if n - 2 > 20:
        print("警告: 论文正文+附录超过 20 页，需要压缩")
        return 1
    if bad:
        print("发现需处理的编译问题:")
        for ln in bad[:10]:
            print("  -", ln)
        return 1
    print("论文关键数字与 metrics.json 一致；未发现缺字 / 未定义命令 / 严重溢出")
    return 0


if __name__ == "__main__":
    sys.exit(main())
