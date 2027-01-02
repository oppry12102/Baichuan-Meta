"""fund_visible_diag 的可见行口径回归（元探 5c41，2027-01-02）。

cache/fund/*.json 是 12 路信号（权重 18.7%）的直读输入，但 signal_inputs_anchor 只记整文件 sha；
810f daemon 每天 08:20 重建这些文件 → 整文件 sha 天天变，分不清「例行追加」与「动了 asof 可见行」。
这里钉住：追加未来行不改可见 sha / 改写可见行改 / 只改 generated 不改 / 两种文件结构都能取。
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
from code import fund_visible_diag as D  # noqa: E402


def canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(vis):
    return hashlib.sha256(canon(vis).encode()).hexdigest()


class VisibleRowsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_src, D.SRC = D.SRC, self.tmp.name
        self.d = os.path.join(self.tmp.name, "cache", "fund")
        os.makedirs(self.d, exist_ok=True)
        # 嵌套结构（fflow 等 7 个）：generated + 一层 key + {sym: rows}
        self.ff = {"generated": "2027-01-02",
                   "ff": {"sh600000": [["2026-12-30", 0.1, 1.0], ["2026-12-31", 0.2, 2.0]]}}
        # 扁平结构（dividend_dps / deduct_ratio）：{sym: rows}
        self.dp = {"sh600000": [["2025-04-30", 0.7], ["2026-04-30", 0.8]]}
        json.dump(self.ff, open(os.path.join(self.d, "fflow.json"), "w"))
        json.dump(self.dp, open(os.path.join(self.d, "dividend_dps.json"), "w"))

    def tearDown(self):
        D.SRC = self.old_src
        self.tmp.cleanup()

    def test_filters_future_rows(self):
        self.assertEqual(len(D.visible(self.ff, "2026-12-31")["ff"]["sh600000"]), 2)
        self.assertEqual(len(D.visible(self.ff, "2026-12-30")["ff"]["sh600000"]), 1)

    def test_append_future_row_keeps_sha(self):
        m = json.loads(json.dumps(self.ff))
        m["ff"]["sh600000"].append(["2027-01-02", 0.3, 3.0])
        self.assertEqual(sha(D.visible(self.ff, "2026-12-31")), sha(D.visible(m, "2026-12-31")))

    def test_rewrite_visible_row_changes_sha(self):
        m = json.loads(json.dumps(self.ff))
        m["ff"]["sh600000"][0][1] = 999.0
        self.assertNotEqual(sha(D.visible(self.ff, "2026-12-31")), sha(D.visible(m, "2026-12-31")))

    def test_delete_visible_row_changes_sha(self):
        m = json.loads(json.dumps(self.ff))
        m["ff"]["sh600000"] = m["ff"]["sh600000"][1:]
        self.assertNotEqual(sha(D.visible(self.ff, "2026-12-31")), sha(D.visible(m, "2026-12-31")))

    def test_generated_only_change_keeps_sha(self):
        m = json.loads(json.dumps(self.ff))
        m["generated"] = "2027-01-05"
        self.assertEqual(sha(D.visible(self.ff, "2026-12-31")), sha(D.visible(m, "2026-12-31")))

    def test_flat_sym_rows_shape(self):
        self.assertEqual(D.visible(self.dp, "2026-12-31"),
                         {"sh600000": [["2025-04-30", 0.7], ["2026-04-30", 0.8]]})

    def test_mapping_table_has_no_dated_rows(self):
        ind = {"generated": "2027-01-02", "ind": {"sh600000": "金融"}, "full": {"sh600000": "银行"}}
        s = D.summarise(D.visible(ind, "2026-12-31"))
        self.assertEqual((s["n_visible_rows"], s["last_visible_date"]), (0, None))

    def test_summarise_counts_and_last_date(self):
        s = D.summarise(D.visible(self.ff, "2026-12-31"))
        self.assertEqual((s["n_visible_rows"], s["last_visible_date"]), (2, "2026-12-31"))

    def test_diagnose_reads_dir_and_whole_sha(self):
        out = D.diagnose("2026-12-31", src=self.tmp.name)
        self.assertEqual(out["asof"], "2026-12-31")
        self.assertEqual(out["files"]["fflow.json"]["n_visible_rows"], 2)
        self.assertEqual(out["files"]["dividend_dps.json"]["n_visible_rows"], 2)
        self.assertEqual(out["files"]["fflow.json"]["whole_sha256"],
                         hashlib.sha256(open(os.path.join(self.d, "fflow.json"), "rb").read()).hexdigest())

    def test_diagnose_missing_dir_is_not_error(self):
        out = D.diagnose("2026-12-31", src=os.path.join(self.tmp.name, "nope"))
        self.assertEqual(out["files"], {})


if __name__ == "__main__":
    unittest.main()
