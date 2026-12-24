"""Exact release inputs and products. No globs, Git metadata, or user drafts."""
from hashlib import sha256
from importlib.metadata import version
import platform
import shutil
import json
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = "delivery/build.json"
INPUTS = (
    "README.md", "requirements.txt", "reviews/2026-12-16/dispatch_demo.py",
    "prototype/agent_flow.py", "prototype/dispatch_replay.py",
    "sim/baseline.py", "sim/tasks.py", "sim/logspec.py", "sim/metrics.py", "sim/params.py",
    "tools/authorization.py", "tools/queue_study.py", "tools/spatial_study.py",
    "tools/test_studies.py", "tools/study_tables.py", "docs/授权与队列实验.md",
    "tools/audit_controls.py", "tools/build_paper.py", "tools/gen_log_examples.py",
    "tools/gen_param_table.py", "tools/make_figures.py", "tools/package_submission.py",
    "tools/paired_trials.py", "tools/reproduce.py", "tools/release_files.py",
    "tools/run_all.py", "tools/sensitivity.py", "tools/test_audit.py",
    "tools/test_revision.py", "tools/test_delivery.py",
    "docs/修复与复现.md", "docs/决策链现状.md", "docs/提交清单.md",
    "docs/日志字段规范_v2.md", "docs/边界规则表.md", "docs/重塑判定表.md", "docs/项目导读.md",
    "paper/main.tex", "paper/template/sfcompetition.cls", "paper/template/SOURCE_NOTICE.txt",
    "paper/SOURCE_NOTICE.txt",
)
PRODUCTS = (
    "docs/五指标表.md", "docs/参数取值决策表.md", "docs/敏感性分析.md",
    "logs/current.csv", "logs/reshaped.csv", "logs/control_matches.csv", "logs/dispositions.csv",
    "logs/weather.csv", "logs/circuit_2.csv", "logs/circuit_3.csv", "logs/confirmation_policy.csv",
    "logs/dispatch.csv", "logs/dispatch_inputs.csv", "logs/paired_trials.csv",
    "logs/routing_main.csv", "logs/routing_trials.csv", "logs/queue_events.csv",
    "logs/queue_grid.csv", "logs/queue_trials.csv", "logs/spatial_decisions.csv",
    "logs/spatial_scores.csv", "logs/spatial_trials.csv",
    "output/routing.json", "output/queue.json", "output/spatial.json",
    "output/audit_controls.json", "output/dispatch.json", "output/dispatch_demo.json",
    "output/metrics.json", "output/paired_trials.json", "output/sensitivity.json",
)
PAPER = (
    "paper/sfcompetition.cls", "paper/main.pdf", "paper/figures/fig1_decision_chain.pdf",
    "paper/figures/risk.pdf", "paper/figures/queue.pdf",
    "paper/figures/fig2_metrics.pdf", "paper/figures/timeline.pdf",
)
FILES = tuple(sorted(INPUTS + PRODUCTS + PAPER))
if len(FILES) != len(set(FILES)):
    raise RuntimeError("重复的发布路径")


def payload(root, name):
    path = root / name
    if not path.is_file() or path.is_symlink() or path.resolve() != root.resolve() / name:
        raise ValueError(f"文件缺失或为链接: {name}")
    return path.read_bytes()


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def make_receipt(root):
    """Only called on a clean, successfully tested build, never by the packager."""
    from build_paper import inspect_pdf
    pages, body = inspect_pdf(root / "paper/main.pdf")
    hashes = {n: sha256(payload(root, n)).hexdigest() for n in FILES}
    env = {name:version(name) for name in ("pandas","matplotlib","PyMuPDF")}
    env.update(python=platform.python_version(), system=platform.system(),
               compiler="xelatex" if shutil.which("xelatex") else "tectonic")
    result = {"pages": pages, "body_pages": body, "environment": env, "sha256": hashes}
    return json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8")
