# -*- coding: utf-8 -*-
"""编译论文（两遍）并自检页数与关键警告

用法: python tools/build_paper.py
纪律: 编译前从 paper/template/ 同步 .cls，防止类文件被误改后仍在用旧副本。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"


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

    try:
        import pymupdf
        n = pymupdf.open(PAPER / "main.pdf").page_count
    except Exception:
        n = -1

    print(f"编译完成: paper/main.pdf")
    if n >= 0:
        print(f"页数: {n}（首页 1 页 + 论文/附录 {n - 2} 页 + 参考文献另起；论文部分上限 20 页）")
        if n - 2 > 20:
            print("警告: 论文正文+附录超过 20 页，需要压缩")
            return 1
    if bad:
        print("发现需处理的编译问题:")
        for ln in bad[:10]:
            print("  -", ln)
        return 1
    print("未发现缺字 / 未定义命令 / 严重溢出")
    return 0


if __name__ == "__main__":
    sys.exit(main())
