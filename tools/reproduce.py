"""在仓库根目录运行 python tools/reproduce.py。任意一步失败立即停止。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from release_files import INPUTS, PRODUCTS, PAPER, RECEIPT, ROOT, make_receipt, atomic_write, payload


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--skip-paper", action="store_true", help="跳过绘图与排版，仍核对论文源文件数字")
    opts = cli.parse_args()
    # No previously generated figures, logs, summary JSON or PDF can enter this build.
    with tempfile.TemporaryDirectory(prefix="dispatch-") as tmp:
        work = Path(tmp).resolve()
        originals = {n: payload(ROOT, n) for n in INPUTS}
        for n, content in originals.items():
            atomic_write(work / n, content)
        run(work, opts.skip_paper)
        receipt = None if opts.skip_paper else make_receipt(work)
        for n in originals:
            if payload(ROOT, n) != originals[n]:
                raise ValueError(f"构建过程中源文件发生变化: {n}")
        for n in (*PRODUCTS, "docs/日志字段规范_v2.md", *(() if opts.skip_paper else PAPER)):
            atomic_write(ROOT / n, payload(work, n))
        if receipt:
            atomic_write(ROOT / RECEIPT, receipt)
        else:
            print("仅复算数值，未生成发布凭据。打包始终与上一次完整构建核对。")
    print("复现完成，见 logs/ 与 output/。")


def run(work, skip_paper):
    jobs = ["sim/params.py", "tools/run_all.py", "tools/sensitivity.py",
            "tools/audit_controls.py", "tools/paired_trials.py", "prototype/dispatch_replay.py",
            "tools/authorization.py", "tools/queue_study.py", "tools/spatial_study.py",
            "tools/gen_param_table.py", "tools/gen_log_examples.py"]
    if not skip_paper:
        jobs += ["tools/make_figures.py", "tools/build_paper.py"]
    jobs += ["tools/test_audit.py", "tools/test_revision.py", "tools/test_delivery.py", "tools/test_studies.py"]
    for job in jobs:
        print("\n>>>", job, flush=True)
        subprocess.run([sys.executable, job], cwd=work, env=dict(os.environ, PYTHONUTF8="1"), check=True)
    demo = "reviews/2026-12-16/dispatch_demo.py"
    cases = {"accepted": [], "takeover": ["--decision","reject","--takeover","R3"],
             "held": ["--decision","reject","--takeover","R1"], "high": ["--value","5200"]}
    examples = {}
    for label, args in cases.items():
        examples[label] = json.loads(subprocess.check_output(
            [sys.executable, demo, *args], cwd=work, env=dict(os.environ, PYTHONUTF8="1")))
    (work / "output/dispatch_demo.json").write_text(json.dumps(examples, indent=2), encoding="utf-8", newline="\n")



if __name__ == "__main__":
    main()
