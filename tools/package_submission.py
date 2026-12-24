"""Publish a verified clean build without touching the previous deliverable on failure."""
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from release_files import FILES, ROOT, RECEIPT, atomic_write, payload

PREFIX = "sfcup11-all/"


def verify_archive(path, receipt):
    expected = json.loads(receipt)["sha256"]
    with ZipFile(path) as z:
        names = [PREFIX + n for n in (*FILES, "manifest.json")]
        if z.namelist() != names or z.testzip() is not None:
            raise ValueError("交付目录或 CRC 异常")
        if z.read(PREFIX+"manifest.json") != receipt:
            raise ValueError("内部清单与构建不符")
        for name, digest in expected.items():
            if sha256(z.read(PREFIX+name)).hexdigest() != digest:
                raise ValueError("归档摘要不符: " + name)


def publish(root=ROOT):
    out = root / "delivery"
    receipt = payload(root, RECEIPT)
    manifest = json.loads(receipt)
    if set(manifest["sha256"]) != set(FILES):
        raise ValueError("构建清单和发布路径不一致，请先完整复跑")
    dest = out / "sfcup11-all.zip"
    public = out / "manifest.json"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        pending = Path(tmp) / "pending.zip"
        with ZipFile(pending, "w") as z:
            for name in FILES:
                # Hash and archive the very same buffer, even if a file changes on disk.
                data = payload(root, name)
                if sha256(data).hexdigest() != manifest["sha256"][name]:
                    raise ValueError(f"与本次完整构建不符: {name}。请重新运行 tools/reproduce.py")
                z.writestr(ZipInfo(PREFIX + name), data, compress_type=ZIP_DEFLATED)
            z.writestr(ZipInfo(PREFIX+"manifest.json"), receipt, compress_type=ZIP_DEFLATED)
        verify_archive(pending, receipt)
        if payload(root, RECEIPT) != receipt:
            raise ValueError("打包期间构建清单发生变化")
        previous = public.read_bytes() if public.exists() else None
        atomic_write(public, receipt)
        try:
            os.replace(pending, dest)
        except BaseException:
            if previous is None:
                public.unlink(missing_ok=True)
            else:
                atomic_write(public, previous)
            raise
    print(f"{len(FILES)} files + manifest.json, {manifest['pages']} pages. "
          f"PDF SHA256 {manifest['sha256']['paper/main.pdf']}")


def verify_release(root=ROOT):
    """Check the original delivery or an extracted copy before regenerating outputs."""
    # 解压后再次打包会同时留下原始和新生成的清单。优先核验最新的本地交付物。
    archive = root / "delivery/sfcup11-all.zip"
    if archive.exists() or (root / "delivery/manifest.json").exists():
        receipt = payload(root, "delivery/manifest.json")
        verify_archive(archive, receipt)
    else:
        receipt = payload(root, "manifest.json")
    hashes = json.loads(receipt)["sha256"]
    if set(hashes) != set(FILES):
        raise ValueError("清单文件集合异常")
    different = [n for n in FILES if sha256(payload(root, n)).hexdigest() != hashes[n]]
    if different:
        raise ValueError("与原发布包不同: " + ", ".join(different))
    print(f"全部 {len(hashes)} 项与发布清单一致")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--verify", action="store_true", help="只核对发布包或解压副本")
    try:
        if cli.parse_args().verify:
            verify_release()
        else:
            publish()
    except (ValueError, OSError, KeyError) as exc:
        raise SystemExit(f"未发布: {exc}") from exc
