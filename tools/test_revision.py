"""复审反例。测试只改内存、临时目录和临时论文。"""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import contextlib
import io
import json
import random
import tempfile
import unittest

from run_all import ROOT, T, agent_flow as A, M, logspec
import audit_controls as controls
import build_paper
import sensitivity as S
import paired_trials
import dispatch_replay


class RevisionTest(unittest.TestCase):
    def setUp(self):
        self.ts = T.generate()
        self.rows = A.simulate(self.ts)

    def test_tamper(self):
        for kind in ("cost","deny","freeze","start","label","missing"):
            rows = deepcopy(self.rows)
            for r in rows:
                if kind == "cost" and r["is_fallback"]:
                    r["fallback_handling_sec"] = 1
                if kind == "deny" and r["confirm_accepted"] is False:
                    r["confirm_accepted"] = True
                if kind == "freeze" and r["boundary"] == "B0":
                    r.update(owner="human_takeover",boundary="B5")
                    break
            if kind == "start":
                rows[-1]["t_trigger"] += 1
                rows[-1]["t_done"] += 1
            if kind == "label":
                rows[0]["type"] = "addr_change"
            if kind == "missing":
                rows.pop()
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                M.compute(rows,len(self.ts),expected_tasks=self.ts,expected_flow="reshaped")

    def test_seed4_and_no_grid_solution(self):
        original = A.simulate
        def seeded(batch, **kw):
            kw.setdefault("seed", 4)
            return original(batch, **kw)
        ms = S.multiseed_exceed
        with (tempfile.TemporaryDirectory() as tmp, patch.object(S,"ROOT",Path(tmp)),
              patch.object(A,"simulate",side_effect=seeded),
              patch.object(S,"multiseed_exceed",lambda acc: ms(acc,3)),
              patch.object(S,"CAP",.001), contextlib.redirect_stdout(io.StringIO())):
            S.main()
            text = Path(tmp,"docs/敏感性分析.md").read_text("utf-8")
            self.assertIn("7.63% 下降到 7.48%",text)
            self.assertIn("无通过档",text)

    def test_valid_scenarios(self):
        for kw in ({"circuit":3},{"weather_window":.08},{"overrides":{"ai_takeover_sec":120}},
                   {"seed":14,"stream":"split"}):
            rows = A.simulate(self.ts,**kw)
            result = M.compute(rows,len(self.ts),expected_tasks=self.ts,scenario=kw)
            if "overrides" in kw:
                self.assertEqual(result["match_recovery_sec"],9.8)
            with self.assertRaises(ValueError):
                M.compute(rows,len(self.ts),expected_tasks=self.ts)

    def test_precision(self):
        self.assertEqual(S.critical_accuracy(.896,.897,.0001), .8961)
        for v, n in ((.8960,92),(.8961,91)):
            self.assertEqual(S.run_reshaped(overrides={"ai_accuracy":v})["counts"]["fallback_tasks"], n)

    def test_weather_and_stale_files(self):
        ts = [T.Task(i,"normal",False,False) for i in (1,2)]
        j = next(r["task_id"] for r in A.simulate(ts,weather_window=.08) if r["boundary"]=="B3")
        ts[2-j] = T.Task(3-j,"reject",False,False)
        ms = S.multiseed_exceed
        with (tempfile.TemporaryDirectory() as tmp, patch.object(S,"ROOT",Path(tmp)),
              patch.object(S,"multiseed_exceed",lambda acc: ms(acc,3)),
              patch.dict(S.BANDS,{"anom_weather":[.08,.02,0]}), contextlib.redirect_stdout(io.StringIO())):
            with patch.multiple(S,TASKS=ts,N=2):
                S.main()
            path = Path(tmp,"output/sensitivity.json")
            results = json.loads(path.read_text("utf-8"))
            self.assertIsNone(results["C_weather"][-1]["fallback"])
            self.assertEqual(results["C_weather"][-1]["window"],.08)
            self.assertIn("不适用",Path(tmp,"docs/敏感性分析.md").read_text("utf-8"))
            self.assertEqual(len(list(Path(tmp,"logs").glob("*.csv"))),3)
            with patch.multiple(S,TASKS=[self.ts[1]],N=1):
                S.main()
            self.assertIn("status",json.loads(path.read_text("utf-8")))
            self.assertFalse(list(Path(tmp,"logs").glob("*.csv")))

    def test_no_anomaly_or_empty(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(controls,"ROOT",Path(tmp)),
              contextlib.redirect_stdout(io.StringIO())):
            for tasks in ([self.ts[1]], [self.ts[3]], []):
                with patch.object(T,"generate",return_value=tasks):
                    controls.main()
                result=json.loads(Path(tmp,"output/audit_controls.json").read_text("utf-8"))
                self.assertEqual(result["type_means_sec"],{})
            self.assertFalse(list(Path(tmp,"logs").glob("*.csv")))

    def test_paper_cells_and_prose(self):
        src=Path(ROOT,"paper/main.tex").read_text("utf-8")
        with tempfile.TemporaryDirectory() as tmp, patch.object(build_paper,"PAPER",Path(tmp)):
            for before,after in [("69 / 918","69 / 998"), ("7.220","99.999"),
                                 ("489 & 941","486 & 941"), ("384 & 383","384 & 382"),
                                 ("47 次升至 384","47 次升至 385"), ("8.5 & 100.0","8.5 & 101.0")]:
                with self.subTest(before=before):
                    self.assertIn(before,src)
                    Path(tmp,"main.tex").write_text(src.replace(before,after,1),encoding="utf-8")
                    self.assertTrue(build_paper.check_tex_numbers())

    def test_control_and_random_streams(self):
        direct, delayed = paired_trials.compare(self.ts,20261127)
        self.assertEqual((direct["den"],direct["fallback"],direct["cumulative"]),(918,69,6.695))
        self.assertEqual((delayed["den"],delayed["fallback"],delayed["cumulative"]),(998,76,7.22))
        trials = json.loads((ROOT/"output/paired_trials.json").read_text("utf-8"))
        self.assertEqual([trials[k]["slower"] for k in ("legacy_early","legacy_late","split_early","split_late")],
                         [47,384,45,374])
        self.assertEqual(trials["confirm_all"]["cumulative"],22.925)
        rng = random.Random
        with patch.object(A.random, "Random", wraps=rng) as seen:
            for seed in [0,1]:
                A.simulate(self.ts[:3],seed=seed,stream="split")
        self.assertEqual(len({c.args[0] for c in seen.call_args_list}),6)

    def test_feasibility(self):
        trace, totals = dispatch_replay.simulate(self.ts)
        self.assertEqual((totals["assigned"],totals["held"],totals["replans"]),(991,9,38))
        self.assertTrue(all(totals["boundaries"][b]>0 for b in ("B2","B4")))
        for row in trace:
            if row["rider"]:
                self.assertIn(row["rider"],row["candidates"].split())
                self.assertLessEqual(row["load"],totals["capacity"])
                self.assertLessEqual(row["eta_min"],row["due_min"])
                if row["special"]:
                    self.assertNotEqual(row["decision"],"auto")
            else:
                self.assertEqual(row["decision"],"held")
        self.assertEqual(dispatch_replay.simulate(self.ts[:2],capacity=0)[1]["assigned"],0)

    def test_saved_scenarios(self):
        for filename, kw in [("weather",{"weather_window":.08}),("circuit_3",{"circuit":3}),
                             ("circuit_2",{"circuit":2})]:
            logspec.validate(logspec.read_csv(ROOT/f"logs/{filename}.csv"),expected_tasks=self.ts,
                             expected_flow="reshaped", scenario=kw)


if __name__=="__main__":
    unittest.main(verbosity=2)
