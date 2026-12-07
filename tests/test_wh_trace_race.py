# -*- coding: utf-8 -*-
"""争用 · 同走字两端抢签只一路落库；账册不撕裂；并发双请求脚本。"""
from __future__ import annotations

import threading

from conftest import complete_payload


def test_race_same_rate_one_winner(wh, rate_row):
    rate_row("RATE-SHARED", status="已完成")
    """同走字两端抢签：只一路成功，另一路被 已占用 拒。"""
    from services import certs_svc

    base = complete_payload(cert_no="CERT-C1", rate_no="RATE-SHARED")
    results = []

    def worker(cert_no):
        try:
            payload = dict(base, cert_no=cert_no)
            item = certs_svc.issue_cert(payload, "dispatcher", case="alpha")
            results.append(item["cert_no"])
        except ValueError as e:
            results.append("ERR:" + str(e))

    t1 = threading.Thread(target=worker, args=("CERT-C1",))
    t2 = threading.Thread(target=worker, args=("CERT-C2",))
    t1.start(); t2.start()
    t1.join(); t2.join()

    ok = [r for r in results if not r.startswith("ERR:")]
    assert len(ok) == 1, f"同走字只允许一路落库: {results}"
    # 正式集合只 1 条，账册无撕裂
    from services import certs_svc as cs
    from db import connect
    formal = [c for c in cs.list_items() if c.get("seal_state") == "正式"]
    assert len(formal) == 1
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM issue_ledger WHERE rate_no='RATE-SHARED' AND outcome='已签发'"
        ).fetchone()["c"]
    assert n == 1, "账册同走字仅一条已签发"


def test_race_same_rate_payload_balanced(wh, rate_row):
    rate_row("RATE-DUP", status="已完成")
    """双请求并发写后账实核对：物化联查账册与列表一致。"""
    from services import certs_svc
    from db import connect

    base = complete_payload(cert_no="CERT-D1", rate_no="RATE-DUP")
    wins = []
    def worker(no):
        try:
            wins.append(certs_svc.issue_cert(dict(base, cert_no=no), "dispatcher", case="alpha")["cert_no"])
        except ValueError:
            pass

    threads = [threading.Thread(target=worker, args=(f"CERT-D{i}",)) for i in range(2, 5)]
    for t in threads: t.start()
    for t in threads: t.join()

    assert len(wins) == 1
    with connect() as conn:
        led = conn.execute(
            "SELECT COUNT(*) AS c FROM issue_ledger WHERE rate_no='RATE-DUP' AND outcome='已签发'"
        ).fetchone()["c"]
        mat = conn.execute(
            "SELECT COUNT(*) AS c FROM final_cert WHERE rate_no='RATE-DUP' AND seal_state='正式'"
        ).fetchone()["c"]
    assert led == 1 and mat == 1, f"账实不符 ledger={led} materialized={mat}"
