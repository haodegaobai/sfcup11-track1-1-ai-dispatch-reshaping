"""在仓库根目录运行 python tools/reproduce.py。任意一步失败立即停止。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--skip-paper", action="store_true", help="跳过绘图与排版，仍核对论文源文件数字")
    opts = cli.parse_args()
    jobs = ["sim/params.py", "tools/run_all.py", "tools/sensitivity.py",
            "tools/audit_controls.py", "tools/paired_trials.py", "prototype/dispatch_replay.py",
            "tools/gen_param_table.py", "tools/gen_log_examples.py"]
    if not opts.skip_paper:
        jobs += ["tools/make_figures.py", "tools/build_paper.py"]
    jobs += ["tools/test_audit.py", "tools/test_revision.py"]
    for job in jobs:
        print("\n>>>", job, flush=True)
        subprocess.run([sys.executable, job], cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"), check=True)
    demo = "reviews/2026-12-16/dispatch_demo.py"
    cases = {"accepted": [], "takeover": ["--decision","reject","--takeover","R3"],
             "held": ["--decision","reject","--takeover","R1"], "high": ["--value","5200"]}
    examples = {}
    for label, args in cases.items():
        examples[label] = json.loads(subprocess.check_output(
            [sys.executable, demo, *args], cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1")))
    (ROOT / "output/dispatch_demo.json").write_text(json.dumps(examples, indent=2), encoding="utf-8", newline="\n")
    print("复现完成。数据见 logs/ 与 output/，运行范围见上述命令。")


if __name__ == "__main__":
    main()
