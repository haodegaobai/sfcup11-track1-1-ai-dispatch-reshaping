"""运行 python tools/test_audit.py，覆盖数据、指标、情景边界和论文核对。"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run_all as run
import sensitivity as sens
from run_all import M, T, agent_flow, baseline, logspec
import build_paper
import audit_controls
sys.path.insert(0, str(run.ROOT / "reviews" / "2026-12-16"))
import dispatch_demo


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tasks = T.generate()
        self.rows = agent_flow.simulate(self.tasks)

    def test_default_measurements(self):
        cur = M.compute(baseline.simulate(self.tasks), 1000, expected_tasks=self.tasks)
        new = M.compute(self.rows, 1000, expected_tasks=self.tasks)
        self.assertEqual((cur["avg_cycle_match_sec"], new["avg_cycle_match_sec"],
                          new["match_recovery_sec"], new["p95_match_recovery_sec"],
                          new["counts"]["agent_only_tasks"]), (7.31, 1.52, 6.695, 76.5, 849))
        self.assertEqual(new["counts"]["fallback_tasks"], 69)

    def test_bad_logs(self):
        match = next(r for r in self.rows if r["owner"] == "fallback_takeover")
        high = next(r for r in self.rows if r["high_value"])
        anom = next(r for r in self.rows if r["stage"] == "anomaly")
        pair = next(r for r in self.rows if r["task_id"] == anom["task_id"] and r["stage"] == "match")
        for case in ([], [anom], [pair], [match, match], [pair, anom, anom],
                     [dict(match, is_fallback=False)], [dict(match, high_value=True)],
                     [dict(match, fallback_handling_sec=-75)], [dict(high, boundary="B0")],
                     [dict(high, confirm_accepted=1)], [dict(match, is_fallback="True")],
                     [dict(match, t_done=float("nan"))], [dict(match, confirm_accepted=False)],
                     [pair, dict(anom, t_trigger=0, t_done=anom["dur_sec"])],
                     [dict(high, task_id=True)], [dict(high, flow="current")]):
            with self.subTest(case=str(case)[:65]), self.assertRaises(ValueError):
                logspec.validate(case)
        with self.assertRaises(ValueError):
            M.compute(self.rows, 1)
        with self.assertRaises(ValueError):
            M.compute([r for r in self.rows if r["task_id"] != 2], 999, expected_tasks=self.tasks)

    def test_weather(self):
        ts = T.generate(2, inject=0)
        starts = {r["task_id"] for seed in range(24)
                  for r in agent_flow.simulate(ts, seed=seed, weather_window=0.5) if r["boundary"] == "B3"}
        self.assertEqual(starts, {1, 2})
        self.assertEqual(agent_flow.simulate([], weather_window=1), [])
        for fraction in (-0.1, 1.1, float("nan")):
            with self.assertRaises(ValueError):
                agent_flow.simulate(ts, weather_window=fraction)
        self.assertTrue(all(r["boundary"] == "B3" for r in agent_flow.simulate(ts, weather_window=1)))
        self.assertFalse(any(r["boundary"] == "B3" for r in agent_flow.simulate(ts)))

    def test_circuit_clock(self):
        for threshold, frozen, moved in ((3, 54, 3), (2, 147, 10)):
            with self.subTest(threshold=threshold):
                rows = agent_flow.simulate(self.tasks, circuit=threshold)
                original = {r["task_id"] for r in self.rows if r["is_fallback"]}
                ids = {r["task_id"] for r in rows if r["note"] == "circuit_open"}
                self.assertEqual((len(ids), len(ids & original)), (frozen, moved))
                if threshold == 3:
                    self.assertEqual(ids & {855, 875, 895}, {855, 895})

    def test_empty_and_sparse_reports(self):
        self.assertIsNone(M.compute([], 0)["fallback_rate"])
        cases = [[], [T.Task(1, "normal", True, False)], [T.Task(1, "normal", False, False)],
                 [T.Task(15, "reject", False, False)]]
        for ts in cases:
            with (self.subTest(ts=ts), tempfile.TemporaryDirectory() as d, patch.object(run, "ROOT", Path(d)),
                  patch.object(T, "generate", return_value=ts), contextlib.redirect_stdout(io.StringIO())):
                run.main()
                table = (Path(d) / "docs" / "五指标表.md").read_text("utf-8")
                self.assertIn("不适用", table)
                self.assertNotIn("None", table)
        with patch.object(sens, "TASKS", cases[1]), patch.object(sens, "N", 1):
            self.assertIsNone(sens.critical_accuracy(lo=0.9, hi=0.9))
            self.assertIsNone(sens.multiseed_exceed(0.9, seeds=3)["exceed"])

    def test_all_rejected(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(run, "ROOT", Path(tmp)),
              patch.dict(run.PP.P, {"ai_accept_rate": 0.0}), contextlib.redirect_stdout(io.StringIO())):
            run.main()
            table = (Path(tmp) / "docs" / "五指标表.md").read_text("utf-8")
            self.assertIn("分母改为 0", table)
            self.assertNotIn("None", table)

    def test_small_sensitivity(self):
        ts = T.generate(20)
        real_scan = sens.multiseed_exceed
        with (tempfile.TemporaryDirectory() as tmp, patch.object(sens, "ROOT", Path(tmp)),
              patch.object(sens, "TASKS", ts), patch.object(sens, "N", len(ts)),
              patch.object(sens, "multiseed_exceed", side_effect=lambda acc: real_scan(acc, 3)),
              contextlib.redirect_stdout(io.StringIO())):
            sens.main()
            table = (Path(tmp) / "docs" / "敏感性分析.md").read_text("utf-8")
            self.assertIn("99.0%", table)
            self.assertIn("首次匹配仍快于现状", table)
            with patch.object(sens, "critical_accuracy", return_value=None):
                sens.main()
            table = (Path(tmp) / "docs" / "敏感性分析.md").read_text("utf-8")
            self.assertIn("无通过档", table)
            self.assertNotIn("90% 是单种子首个通过档", table)

    def test_counterfactual_and_recovery(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(audit_controls, "ROOT", Path(tmp)),
              contextlib.redirect_stdout(io.StringIO())):
            audit_controls.main()
            audit = json.loads((Path(tmp) / "output/audit_controls.json").read_text("utf-8"))
            self.assertEqual(audit["current"]["cumulative_sec"], 6.93)
            self.assertEqual(audit["reshaped"]["cumulative_sec"], 7.22)
            self.assertEqual(audit["manual_added"], {"fallback_takeover": 39})
            self.assertEqual(audit["joint_anomaly_sec"], {"current": 30, "reshaped": 50.5})
            ends = run.pd.read_csv(Path(tmp) / "logs/dispositions.csv").set_index(["task_id", "stage"])
            self.assertEqual(ends.loc[(15, "anomaly"), "end_if_no_wait"], 100)
            self.assertEqual(ends.loc[(24, "match"), "end_if_no_wait"], 88)

    def test_demo_and_configuration(self):
        for decision, rider in (("accept", "R2"), ("reject", "R3")):
            trace = dispatch_demo.simulate(decision=decision)
            self.assertEqual((trace[-1]["action"], trace[-1]["order"]["rider"]), ("closed", rider))
            self.assertEqual(trace[-1]["loads"]["R1"], 0)
        self.assertEqual(dispatch_demo.simulate(decision="reject", takeover="R1")[-1]["action"], "held")
        for overrides in ({"ai_acuracy": 0.93}, {"ai_accuracy": -1}, {"ai_takeover_sec": 0}):
            with self.assertRaises(ValueError):
                agent_flow.simulate(self.tasks, overrides=overrides)

    def test_paper_guard(self):
        original = (build_paper.PAPER / "main.tex").read_text("utf-8")
        with tempfile.TemporaryDirectory() as tmp, patch.object(build_paper, "PAPER", Path(tmp)):
            doc = Path(tmp) / "main.tex"
            doc.write_text(original, encoding="utf-8")
            self.assertFalse(build_paper.check_tex_numbers())
            pos = original.index("指标 & 现状 & 重塑")
            doc.write_text(original[:pos] + original[pos:].replace("& 7.31 & 1.52", "& 99.99 & 1.52", 1),
                           encoding="utf-8")
            self.assertTrue(build_paper.check_tex_numbers())


if __name__ == "__main__":
    unittest.main(verbosity=2)
