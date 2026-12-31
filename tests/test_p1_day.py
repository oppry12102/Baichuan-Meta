import sys
from pathlib import Path
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.p1_day import decide_stage, valid_forward_asofs, status_guard
import datetime
import os
import tempfile
import json


class P1DayTests(unittest.TestCase):
    def test_stage_progression(self):
        self.assertEqual(decide_stage(0, "/x", False), "warmup")
        self.assertEqual(decide_stage(19, "/x", False), "warmup")
        self.assertEqual(decide_stage(20, "/x", True), "formal_forward")
        self.assertEqual(decide_stage(59, "/x", True), "formal_forward")
        self.assertEqual(decide_stage(60, "/x", True), "complete")
        with self.assertRaises(SystemExit):
            decide_stage(20, "/x", False)

    def test_formal_complete_does_not_require_another_decision(self):
        # 60 个有效日后仍需每日建快照/回补标签，但不得把第 61 日写成正式段。
        self.assertEqual(decide_stage(61, "/x", True), "complete")

    def test_valid_forward_counts_only_complete_rows(self):
        with tempfile.TemporaryDirectory() as d:
            rows = {
                "2027-01-04.json": {"asof": "2027-01-04", "kind": "forward",
                                    "decision": {"stage": "warmup"},
                                    "features": {"cluster_cross_mean": 0.1}},
                "2027-01-05.json": {"asof": "2027-01-05", "kind": "forward",
                                    "decision": {"stage": "warmup"},
                                    "features": {"cluster_cross_mean": None}},
                "2027-01-06.json": {"asof": "2027-01-06", "kind": "dry_run",
                                    "decision": {}, "features": {"cluster_cross_mean": 0.2}},
                "eval_h1.json": {"h": "1", "rows": []},
            }
            for fn, row in rows.items():
                with open(Path(d) / fn, "w") as f:
                    json.dump(row, f)
            self.assertEqual(valid_forward_asofs(d), ["2027-01-04"])

    def test_status_guard_time_and_settle(self):
        now = datetime.datetime(2027, 1, 4, 21, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
        with self.assertRaises(SystemExit):  # 21:00 太早
            status_guard("2027-01-04", allow_early=False, now=now)
        late = datetime.datetime(2027, 1, 4, 22, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
        # 平台 status.json 是真实文件；若其后端尚未 settle 到 2099 年必然拒绝
        with self.assertRaises(SystemExit):
            status_guard("2099-01-01", allow_early=False, now=late)


if __name__ == "__main__":
    unittest.main()


class SnapshotRootPlumbingTests(unittest.TestCase):
    """p1_day --snapshots / --shadow / --calibration / --mother-labels 必须真的贯通到
    shadow_v0 与 a_features：离线彩排时不能偷偷读仓库默认 data/snapshots。"""

    def _make_snap(self, root, asof, n_stocks=40):
        import hashlib, os
        from pathlib import Path
        snap = Path(root) / "snaps" / asof
        (snap / "runs").mkdir(parents=True)
        stocks = [f"sh{600000 + i}" for i in range(n_stocks)]
        # 两个正相关团（aa 团与 bb 团互为负相关 → 两个分量），保证 c_t 有有效分量对
        for k, sid in enumerate(["aa__one", "aa__two", "bb__one", "bb__two"]):
            if sid.startswith("aa"):
                scores = {s: (i / n_stocks) + 0.001 * k for i, s in enumerate(stocks)}
            else:
                scores = {s: (-i / n_stocks) + 0.001 * k for i, s in enumerate(stocks)}
            (snap / "runs" / f"{sid}.json").write_text(json.dumps({"sid": sid, "ok": True, "scores": scores}))
        (snap / "weights.json").write_text(json.dumps(
            {"asof": asof, "weights": {"aa__one": .4, "aa__two": .3, "bb__one": .2, "bb__two": .1}, "history": []}))
        lines = []
        for p in sorted(snap.rglob("*")):
            if p.is_file():
                rel = p.relative_to(snap).as_posix()
                lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
        lines.sort(key=lambda l: l.split("  ", 1)[1])
        (snap / "manifest.sha256").write_text("\n".join(lines) + "\n")
        return snap

    def test_shadow_v0_uses_given_snapshot_root_not_repo_default(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            self._make_snap(tmp, "2027-01-05")
            out = os.path.join(tmp, "shadow")
            cmd = [sys.executable, str(LAB / "code" / "shadow_v0.py"), "2027-01-05",
                   "--stage", "warmup", "--snapshots", os.path.join(tmp, "snaps"), "--out", out]
            proc = subprocess.run(cmd, cwd=LAB, text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with open(os.path.join(out, "2027-01-05.json")) as f:
                rec = json.load(f)
            self.assertEqual(rec["kind"], "forward")
            self.assertEqual(rec["decision"]["stage"], "warmup")
            self.assertIsNotNone(rec["features"]["cluster_cross_mean"])
            self.assertNotIn("data/snapshots/2027-01-05", rec["source"]["snapshot"])

    def test_a_features_custom_root_does_not_fall_back_to_live_state(self):
        from code.a_features import load
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "snaps"))
            with self.assertRaises(FileNotFoundError):
                load("2026-12-31", snap_root=os.path.join(tmp, "snaps"))

    def test_p1_day_forwards_snapshots_to_shadow_v0(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            self._make_snap(tmp, "2027-01-05")
            proc = subprocess.run(
                [sys.executable, str(LAB / "code" / "p1_day.py"), "2027-01-05", "--skip-guard",
                 "--snapshots", os.path.join(tmp, "snaps"), "--shadow", os.path.join(tmp, "shadow"),
                 "--calibration", os.path.join(tmp, "calib", "p1.json"),
                 "--mother-labels", os.path.join(tmp, "labels")],
                cwd=LAB, text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("--snapshots " + os.path.join(tmp, "snaps"), proc.stdout)
            self.assertTrue(os.path.isfile(os.path.join(tmp, "shadow", "2027-01-05.json")))
