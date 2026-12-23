"""按白名单生成独立复现包，包内不收录历史审计、原始数据、缓存或 Git 元数据。"""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from build_paper import ROOT, PAPER, check_tex_numbers, inspect_pdf


def main():
    issues = check_tex_numbers()
    if issues:
        raise ValueError(issues)
    pages, body = inspect_pdf(PAPER / "main.pdf")
    entries = ["README.md","requirements.txt","reviews/2026-12-16/dispatch_demo.py",
               "paper/main.pdf","paper/main.tex","paper/sfcompetition.cls",
               "paper/template/sfcompetition.cls","paper/template/SOURCE_NOTICE.txt","paper/SOURCE_NOTICE.txt"]
    for folder in ("tools","sim","prototype"):
        entries.extend(p.relative_to(ROOT).as_posix() for p in (ROOT/folder).glob("*.py"))
    for stem in ("五指标表","敏感性分析","参数取值决策表","日志字段规范_v2","边界规则表",
                 "重塑判定表","决策链现状","项目导读","提交清单","修复与复现"):
        entries.append(f"docs/{stem}.md")
    entries.extend(f"paper/figures/{stem}.pdf" for stem in ("fig1_decision_chain","fig2_metrics","timeline"))
    entries.extend(f"logs/{stem}.csv" for stem in ("current","reshaped","weather","circuit_2","circuit_3",
                   "control_matches","dispositions","dispatch","paired_trials","confirmation_policy"))
    entries.extend(f"output/{stem}.json" for stem in ("metrics","sensitivity","audit_controls","paired_trials",
                                                    "dispatch","dispatch_demo"))
    for name in entries:
        if not (ROOT/name).is_file() or (ROOT/name).is_symlink():
            raise ValueError(f"缺少文件或为链接: {name}")
    out = ROOT / "delivery"
    out.mkdir(exist_ok=True)
    hashes = {}
    def add(z, path, data):
        info = ZipInfo("sfcup11-all/" + path)
        info.compress_type = ZIP_DEFLATED
        z.writestr(info, data)
    with ZipFile(out / "sfcup11-all.zip", "w") as z:
        for name in sorted(entries):
            data = (ROOT/name).read_bytes()
            hashes[name] = hashlib.sha256(data).hexdigest()
            add(z,name,data)
        manifest = json.dumps({"pages":pages,"body_pages":body,"sha256":hashes},ensure_ascii=False,indent=2)
        add(z,"manifest.json",manifest.encode())
    with ZipFile(out / "sfcup11-all.zip") as z:
        if z.testzip() is not None:
            raise ValueError("复现包解压校验失败")
    (out / "manifest.json").write_bytes(manifest.encode())
    print(f"{len(entries)} files + manifest.json, {pages} pages. PDF SHA256 {hashes['paper/main.pdf']}")


if __name__ == "__main__":
    main()
