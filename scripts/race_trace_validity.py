#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""溯源有效期 · 并发双请求脚本（签发口抢签 + 账实核对）。

用法（在 backend 已安装 PYTHONPATH 下）:
    PYTHONPATH=backend WATCHHAIR_DATA=/tmp/wh python3 scripts/race_trace_validity.py [--threads 6]
打印每次请求结果与最终账实。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--rate-no", default="RATE-RACE-SCRIPT")
    args = ap.parse_args()

    import db
    from auth import ensure_users
    from db import connect
    from services import certs_svc, rates_svc

    db.ensure_db()
    ensure_users()

    # 先落一条已完成走字，作为抢签锚点（同走字两端抢签）
    rate_no = args.rate_no
    with connect() as conn:
        have = conn.execute("SELECT 1 FROM rate_run WHERE rate_no=? LIMIT 1", (rate_no,)).fetchone()
    if not have:
        rates_svc.create_item(
            {"rate_no": rate_no, "bal_no": "BAL-RACE-SCRIPT", "spd_s": 0.0, "status": "已完成"},
            "dispatcher",
        )

    results: list[str] = []
    lock = threading.Lock()

    base = dict(
        rate_no=args.rate_no,
        seal_code="SEAL-SCRIPT",
        trace_no="TRACE-SCRIPT",
        valid_from="2026-01-01",
        valid_to="2027-01-01",
    )

    def worker(i: int) -> None:
        try:
            item = certs_svc.issue_cert(dict(base, cert_no=f"CERT-S-{i}"), "dispatcher", case="alpha")
            with lock:
                results.append("OK:" + item["cert_no"])
        except ValueError as e:
            with lock:
                results.append("REJ:" + str(e))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(args.threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    tally = Counter(r.split(":", 1)[0] for r in results)
    formal = [c for c in certs_svc.list_items() if c.get("seal_state") == "正式"]
    with connect() as conn:
        led = conn.execute(
            "SELECT COUNT(*) AS c FROM issue_ledger WHERE rate_no=? AND outcome='已签发'", (args.rate_no,)
        ).fetchone()["c"]
        mat = conn.execute(
            "SELECT COUNT(*) AS c FROM final_cert WHERE rate_no=? AND seal_state='正式'", (args.rate_no,)
        ).fetchone()["c"]

    print(json.dumps({
        "requests": len(results),
        "tally": dict(tally),
        "results": results,
        "formal_total": len(formal),
        "ledger_issued": led,
        "materialized_formal": mat,
        "balanced": led == mat == 1,
    }, ensure_ascii=False, indent=2))
    return 0 if led == mat == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
