# -*- coding: utf-8 -*-
"""迁移与并发物化回归。"""
from __future__ import annotations

import sqlite3
import threading


def test_legacy_db_migrates_before_indexes(wh):
    """老库（无新列）先补列再建索引，不因 idx 引用缺列而炸。"""
    import db

    # 清掉 wh fixture 已建的表，换成老版 final_cert 骨架。
    with db.connect() as conn:
        conn.execute("DROP TABLE IF EXISTS final_cert")
        conn.execute("DROP TABLE IF EXISTS issue_ledger")
        conn.execute("DROP TABLE IF EXISTS cert_archive")
        conn.commit()
    old = ("CREATE TABLE final_cert(id INTEGER PRIMARY KEY AUTOINCREMENT,"
           " cert_no TEXT NOT NULL, rate_no TEXT NOT NULL, seal_code TEXT NOT NULL,"
           " status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT);")
    with sqlite3.connect(db.db_path()) as c:
        c.executescript(old)
    db.ensure_db()
    db.ensure_db()
    with db.connect() as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(final_cert)")}
        idx = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'ux_%'")}
    assert {"trace_no", "valid_from", "valid_to", "seal_state", "intent_no"} <= cols
    assert {"ux_cert_formal_rate", "ux_ledger_issued_rate", "ux_ledger_intent"} <= idx


def test_beta_materialize_same_rate_one_pack(wh, rate_row):
    """乙案同走字两意图物化：只一份物化包落库，账册不撕裂。"""
    from services import certs_svc
    from conftest import complete_payload

    rate_row("RATE-M", status="已完成")
    ia = certs_svc.issue_intent(complete_payload(cert_no="CERT-MA", rate_no="RATE-M"), "dispatcher")
    ib = certs_svc.issue_intent(complete_payload(cert_no="CERT-MB", rate_no="RATE-M"), "dispatcher")

    out = []

    def mat(intent_no):
        try:
            out.append(certs_svc.materialize(intent_no, "dispatcher")["cert_no"])
        except ValueError as e:
            out.append("ERR:" + str(e))

    ts = [threading.Thread(target=mat, args=(ia["intent_no"],)),
          threading.Thread(target=mat, args=(ib["intent_no"],))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    packs = [c for c in certs_svc.list_items() if c.get("seal_state") == "已齐套"]
    assert len(packs) == 1, f"同走字物化包只应一份: {out} packs={[p['cert_no'] for p in packs]}"
