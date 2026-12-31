"""影子记录的原子、幂等写盘；同 asof 内容变化拒绝覆盖。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


def canonical_bytes(record: dict) -> bytes:
    return (json.dumps(record, ensure_ascii=False, sort_keys=True, indent=1,
                       allow_nan=False) + "\n").encode("utf-8")


def write_immutable_json(path: str | Path, record: dict, *, sums_name: str = "SHA256SUMS") -> tuple[str, bool]:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = canonical_bytes(record)
    sha = hashlib.sha256(body).hexdigest()
    if path.exists():
        old_body = path.read_bytes()
        old = json.loads(old_body)
        new = json.loads(body)
        # created_at 是写入时钟，不是决策内容；同内容重跑不得改变文件或清单。
        old.pop("created_at_utc", None)
        new.pop("created_at_utc", None)
        if old != new:
            raise FileExistsError(f"{path}: 同 asof 内容变化，拒绝覆盖；须走 P0/ADDENDUM")
        if hashlib.sha256(old_body).hexdigest() != sha:
            # 旧格式可能没有末尾换行：允许内容幂等，但不静默改写旧字节。
            sha = hashlib.sha256(old_body).hexdigest()
        return sha, False
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        with tmp.open("xb") as f:
            f.write(body)
        os.link(tmp, path)  # 原子发布；若并发已创建则失败，不覆盖对方记录。
    finally:
        if tmp.exists():
            tmp.unlink()
    sums = path.parent / sums_name
    with sums.open("a", encoding="utf-8") as f:
        f.write(f"{sha}  {path.name}\n")
    return sha, True
