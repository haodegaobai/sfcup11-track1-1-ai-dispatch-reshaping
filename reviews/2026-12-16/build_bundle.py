"""Rebuild the 2026-12-16 review bundle from its audited Git revision."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
REV = "c2388a89351b6d92cbd8934579fb4ddd762b54a8"
SOURCES = ["dispatch_demo.py", "probes.py", "independent.py", "requirements.txt",
           "paper/paper.typ", "paper/cost_figure.py", "paper/recovery.svg",
           "顺丰末端收派调度论文.pdf"]


def build(dest):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "evidence").mkdir()
        (work / "paper").mkdir()
        (work / "upstream/docs").mkdir(parents=True)
        for name in SOURCES:
            shutil.copyfile(HERE / name, work / name)
        shutil.copyfile(HERE / "复现说明.md", work / "README.md")

        paths = subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", REV, "--", "sim", "prototype", "tools"],
            cwd=REPO, text=True).splitlines()
        for name in paths:
            if name.endswith(".py"):
                path = work / "upstream" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(subprocess.check_output(["git", "show", f"{REV}:{name}"], cwd=REPO))

        env = dict(os.environ, PYTHONUTF8="1")
        for script in ["upstream/tools/run_all.py", "upstream/tools/sensitivity.py",
                       "probes.py", "independent.py"]:
            subprocess.run([sys.executable, script], cwd=work, env=env, check=True)
        demos = {"accept": [], "reject": ["--decision", "reject", "--takeover", "R3"],
                 "high_value": ["--value", "5200"]}
        for name, args in demos.items():
            subprocess.run([sys.executable, "dispatch_demo.py", *args,
                            "--out", f"evidence/demo_{name}.json"], cwd=work, env=env, check=True)

        members = [work / name for name in [*SOURCES, "README.md", "upstream/tools/run_all.py",
                                            "upstream/tools/sensitivity.py"]]
        for pattern in ["evidence/*.json", "upstream/sim/*.py", "upstream/prototype/*.py",
                        "upstream/logs/*.csv", "upstream/output/*.json", "upstream/docs/*.md"]:
            members.extend(work.glob(pattern))
        with tempfile.TemporaryDirectory(dir=dest.parent) as staging:
            candidate = Path(staging) / "bundle.zip"
            with zipfile.ZipFile(candidate, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for member in sorted(members):
                    archive.write(member, member.relative_to(work))
            candidate.replace(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("论文及复现材料.zip"))
    output = parser.parse_args().output.resolve()
    build(output)
    print(output)
