#!/usr/bin/env python3
"""fund_visible_diag.py —— cache/fund/*.json 的「asof 可见行」指纹（只读诊断，元探 5c41，2027-01-02）。

为什么要有它
    cache/fund/*.json 是 12 路在役信号的直读输入（权重合计 0.18731 / 46 路）：
    810f__accrual_quality / holder_conc / ind_instflow / ind_top10conc / inst_flow / mainflow /
    margin_cool / quality_income / top10_conc（读 ctx["fund_dir"]，平台注入）、bb4b__payout_ratio（同）、
    cc80__dy / cc80__earnings_quality（写死 cache/fund/*.json）。
    但 signal_inputs_anchor.json 对该目录**只记整文件 sha + size + mtime_ns**，没有点时前缀、没有尾窗
    （PREFIX_SPEC 只列 val/forecast/fundamentals；cache/fund 是异构 dict）。
    810f 的 refresh_fund_caches.py daemon 每天 08:20 增量抓取 + 原子重建这 9 个文件
    （fflow/rzrq 是日频追加），于是整文件 sha **天天变**，无法区分「例行追加」与「动了 asof 可见行」。

本脚本只回答一件事
    对每个 cache/fund/*.json：date<=asof 的可见行 sha256 / 行数 / 最后可见日。
    * 追加 date>asof 的行 → 可见 sha 不变（例行追加，无害）；
    * 改写/删除 date<=asof 的行 → 可见 sha 变（会让已 settle 日改分）；
    * 只改 generated 等元字段 → 不变。
    只读、只报事实；不改判据、不写任何文件、不读标签。

用法
    python3 code/fund_visible_diag.py [asof]     # 默认 2026-12-31
"""
import datetime
import hashlib
import json
import os
import sys

SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
DEFAULT_ASOF = "2026-12-31"


def canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _row_date(r):
    """行日期：兼容 [date, ...] 与 {"date": ...}；取不到返回 None。"""
    if isinstance(r, (list, tuple)) and r and isinstance(r[0], str):
        return r[0][:10]
    if isinstance(r, dict):
        d = r.get("date") or r.get("NOTICE_DATE") or r.get("REPORTDATE")
        return str(d)[:10] if d else None
    return None


def visible(obj, asof):
    """按文件结构取 asof 可见行。

    两种结构：
      * 扁平：{sym: [[date, ...], ...]}（dividend_dps / deduct_ratio）；
      * 嵌套：{generated: ..., key: {sym: [[date, ...], ...]}}（其余 7 个）；
      * 映射表（industry.json 的 ind/full）没有日期行 → 原样返回。
    """
    if not isinstance(obj, dict):
        return obj
    if obj and all(isinstance(v, list) for v in obj.values()):
        return {s: [r for r in rows if (_row_date(r) or "") <= asof] for s, rows in obj.items()}
    body = {}
    for k, v in obj.items():
        if k == "generated":
            continue
        if isinstance(v, dict):
            body[k] = {s: ([r for r in rows if (_row_date(r) or "") <= asof]
                           if isinstance(rows, list) else rows) for s, rows in v.items()}
        else:
            body[k] = v
    return body


def summarise(vis):
    """可见行的 sha / 行数 / 最后可见日。"""
    n, last = 0, None
    for v in vis.values():
        groups = v.items() if isinstance(v, dict) else [(None, v)]
        for _s, rows in groups:
            if not isinstance(rows, list):
                continue
            for r in rows:
                d = _row_date(r)
                if d:
                    n += 1
                    last = d if last is None or d > last else last
    return {"sha256_visible_rows": hashlib.sha256(canon(vis).encode()).hexdigest(),
            "n_visible_rows": n, "last_visible_date": last}


def diagnose(asof=DEFAULT_ASOF, src=SRC):
    """返回 {asof, sampled_at_utc, files: {name: {sha256_visible_rows, n_visible_rows, last_visible_date, whole_sha256}}}。"""
    d = os.path.join(src, "cache", "fund")
    out = {"asof": asof,
           "sampled_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "files": {}}
    if not os.path.isdir(d):
        return out
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        if not f.endswith(".json") or not os.path.isfile(p):
            continue
        try:
            with open(p) as fh:
                obj = json.load(fh)
        except Exception as e:  # 坏文件只记事实
            out["files"][f] = {"error": repr(e)}
            continue
        row = summarise(visible(obj, asof))
        with open(p, "rb") as fh:
            row["whole_sha256"] = hashlib.sha256(fh.read()).hexdigest()
        out["files"][f] = row
    return out


def main():
    asof = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_ASOF
    print(json.dumps(diagnose(asof), ensure_ascii=False, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
