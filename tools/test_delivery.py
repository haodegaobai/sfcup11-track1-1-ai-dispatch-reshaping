"""Regression cases from the review of f48c1932. All corruptions stay in temporary copies."""
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import pymupdf

from run_all import T
import build_paper
import dispatch_replay as dispatch
import paired_trials
import package_submission as package
from release_files import ROOT, FILES, RECEIPT, make_receipt


class AuditCases(unittest.TestCase):
    def test_capacity_invariance(self):
        batch = T.generate()
        scenario = dispatch.make_scenario(batch)
        self.assertEqual(len(scenario.orders), 1000)
        self.assertEqual(sum(o.destination is not None for o in scenario.orders), 38)
        origins = {o.task.task_id:tuple(round(v,4) for v in o.origin) for o in scenario.orders}
        self.assertEqual(origins[152], (2.0906,6.015))
        for capacity, assigned in [(1,100),(12,991)]:
            log, report = dispatch.simulate(batch, capacity=capacity)
            self.assertEqual(report["assigned"], assigned)
            self.assertEqual({r["task_id"]:(r["x"],r["y"]) for r in log if r["stage"]=="match"}, origins)
            self.assertEqual(log, dispatch.simulate(scenario, capacity)[0])
            for r in log:
                if r["stage"] == "replan":
                    dest = scenario.orders[r["task_id"]-1].destination
                    self.assertEqual((r["x"],r["y"]), tuple(round(v,4) for v in dest))

    def test_filters_and_rejections(self):
        log, report = dispatch.simulate(T.generate())
        self.assertEqual(report["held_reasons"], {"deadline":8, "rejected_no_alternative":1})
        for r in log:
            self.assertGreaterEqual(r["radius_count"], r["capacity_count"])
            self.assertGreaterEqual(r["capacity_count"], r["feasible_count"])
            self.assertEqual(bool(r["held_reason"]), r["decision"]=="held")
        row = next(r for r in log if r["task_id"]==957)
        self.assertEqual([row[k] for k in ("radius_count","capacity_count","feasible_count","candidates",
                                          "confirmation","decision","held_reason")],
                         [7,6,1,"R098","rejected","held","rejected_no_alternative"])

    def test_empty_and_duplicate(self):
        x = T.generate()[0]
        for batch in ([], [x,x]):
            with self.assertRaises(ValueError):
                list(paired_trials.compare(batch, 0))
            with self.assertRaises(ValueError):
                dispatch.simulate(batch, capacity=0)

    def test_seed_pairs(self):
        with (ROOT/"logs/paired_trials.csv").open(encoding="utf-8-sig",newline="") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            r["slower"] = {"True": True, "False": False}[r["slower"]]
            for k in ("cumulative","baseline"):
                r[k] = float(r[k])
        grouped = paired_trials.transitions(rows)
        for stream, counts in [("legacy",(616,337,0,47)),("split",(626,329,0,45))]:
            self.assertEqual(tuple(grouped[stream][k] for k in
                                   ("neither","became_slower","ceased_slower","both")), counts)
        self.assertEqual(grouped, json.loads((ROOT/"output/paired_trials.json").read_text("utf-8"))["transitions"])
        with self.assertRaises(ValueError):
            paired_trials.transitions(rows[1:])
        with self.assertRaises(ValueError):
            paired_trials.transitions(rows + rows[:1])

    def test_action_cells(self):
        src = (ROOT/"paper/main.tex").read_text("utf-8")
        with tempfile.TemporaryDirectory() as folder, patch.object(build_paper, "PAPER", Path(folder)):
            for correct, wrong in (("B6 否决并接管","B6 人工采纳"), ("B1 人工采纳","B1 否决并接管"),
                                   ("& 规则引擎 & 11.5","& 人工 & 11.5"), ("& 人工 & 1.5","& 规则引擎 & 1.5"),
                                   ("B5 回退，另加 75 秒","B5 回退，另加 1 秒"),
                                   ("100000--100999","100000--100998"),
                                   ("7.411 / 7.017","7.411 / 7.011"),
                                   ("首推 R060","首推 R999")):
                self.assertIn(correct, src)
                Path(folder,"main.tex").write_text(src.replace(correct,wrong,1),encoding="utf-8")
                self.assertTrue(build_paper.check_tex_numbers())


def sample_pdf(count):
    with pymupdf.open() as doc:
        for _ in range(count):
            doc.new_page()
        for index, label in [(0,"主要结果概括"),(1,"摘要"),(count-1,"参考文献")]:
            doc[index].insert_text((65,80), label, fontname="china-s")
        if count == 11:
            for i, text in enumerate(("337组由未变慢转为变慢", "任务957仅剩R098", "配对种子与跨样本复核",
                                      "共享调度员时的授权选择", "先验证可行性", "引擎优先", "并集风险分别为", "未完成的审批"), 2):
                doc[i].insert_text((65,80), text, fontname="china-s")
        return doc.tobytes()


class DeliveryCases(unittest.TestCase):
    """Small independent fixture so even --skip-paper can test packaging."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        for name in FILES:
            p = self.base / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(name.encode())
        self.pdf = self.base/"paper/main.pdf"
        self.pdf.write_bytes(sample_pdf(11))
        (self.base/"logs/dispatch.csv").write_text("17,R060\n", encoding="utf-8")
        (self.base/"logs/paired_trials.csv").write_text("0,early,7.31,6.695\n", encoding="utf-8")
        (self.base/"delivery").mkdir()
        (self.base/RECEIPT).write_bytes(make_receipt(self.base))
        self.archive = self.base/"delivery/sfcup11-all.zip"
        self.manifest = self.base/"delivery/manifest.json"
        self.archive.write_bytes(b"previous zip")
        self.manifest.write_bytes(b"previous manifest")

    def unchanged(self):
        self.assertEqual(self.archive.read_bytes(),b"previous zip")
        self.assertEqual(self.manifest.read_bytes(),b"previous manifest")

    def reject(self, name):
        with self.assertRaisesRegex(ValueError,name):
            package.publish(self.base)
        self.unchanged()

    def test_old_pdf(self):
        self.pdf.write_bytes(sample_pdf(9))
        with self.assertRaises(ValueError):
            build_paper.inspect_pdf(self.pdf)
        self.reject("paper/main.pdf")

    def test_same_page_count_wrong_pdf(self):
        self.pdf.write_bytes(self.pdf.read_bytes()+b"\n% stale\n")
        self.assertEqual(build_paper.inspect_pdf(self.pdf)[0],11)
        self.reject("paper/main.pdf")

    def test_changed_rider(self):
        (self.base/"logs/dispatch.csv").write_text("17,R999\n", encoding="utf-8")
        self.reject("logs/dispatch.csv")

    def test_changed_trial(self):
        (self.base/"logs/paired_trials.csv").write_text("0,early,7.31,2.000\n",encoding="utf-8")
        self.reject("logs/paired_trials.csv")

    def test_drafts_excluded(self):
        for folder in ("tools", "sim", "prototype"):
            (self.base/folder/"local_draft.py").write_text("draft", encoding="utf-8")
        with patch("builtins.print"):
            package.publish(self.base)
        self.assertEqual(self.manifest.read_bytes(), (self.base/RECEIPT).read_bytes())
        # 原始解压清单不得遮住新包。即使原始清单完全过期也应核对新包。
        (self.base/"manifest.json").write_bytes(b"obsolete")
        with patch("builtins.print"):
            package.verify_release(self.base)
        with ZipFile(self.archive) as z:
            self.assertFalse(any("local_draft" in n for n in z.namelist()))
            self.assertEqual(z.read(package.PREFIX+"manifest.json"), self.manifest.read_bytes())
            for name, digest in json.loads(self.manifest.read_bytes())["sha256"].items():
                self.assertEqual(digest,sha256(z.read(package.PREFIX+name)).hexdigest())

    def test_mid_write_failure(self):
        write = ZipFile.writestr
        def failing(z, info, *args, **kwargs):
            if len(z.namelist()) == 3:
                raise OSError("injected write failure")
            return write(z, info, *args, **kwargs)
        with patch.object(ZipFile,"writestr",failing), self.assertRaises(OSError):
            package.publish(self.base)
        self.unchanged()

    def test_atomic_replace_failure(self):
        replace = os.replace
        def failing(src, dest):
            if Path(dest) == self.archive:
                raise OSError("injected publication failure")
            return replace(src,dest)
        with patch.object(os,"replace",failing), self.assertRaises(OSError):
            package.publish(self.base)
        self.unchanged()


if __name__ == "__main__":
    unittest.main(verbosity=2)
