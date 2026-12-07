# -*- coding: utf-8 -*-
"""Shared fixtures for watchhair-08 溯源/有效期/签章 tests."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture
def wh(tmp_path, monkeypatch):
    """Isolated DB + frontend; db.py resolves WATCHHAIR_DATA dynamically."""
    monkeypatch.setenv("WATCHHAIR_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", str(ROOT / "frontend"))
    import db
    db.ensure_db()
    from auth import ensure_users
    ensure_users()
    return tmp_path


@pytest.fixture
def seeded(wh):
    from seed import seed_data
    seed_data()
    return wh


@pytest.fixture
def dispatcher_token(wh):
    from auth import login
    return login("dispatcher", "watchhair")


@pytest.fixture
def residual_cert(wh):
    """夹具：残签（默认缺溯源号与有效期窗）。先挂红，复现残溯源。"""
    import db
    from db import connect, now_iso

    def _make(cert_no="CERT-R", rate_no="RATE-R", seal_code="SEAL-R",
              trace_no="", valid_from="", valid_to="", status="草稿"):
        now = now_iso()
        with connect() as conn:
            cur = conn.execute(
                "INSERT INTO final_cert(cert_no, rate_no, seal_code, status, note, actor,"
                " created_at, updated_at, trace_no, valid_from, valid_to, seal_state)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (cert_no, rate_no, seal_code, status, "fixture-residual", "fixture",
                 now, now, trace_no, valid_from, valid_to, "残签"),
            )
            conn.commit()
            rid = int(cur.lastrowid)
        from services import certs_svc
        return certs_svc.get_item(rid)

    return _make


@pytest.fixture
def rate_row(wh):
    from services import rates_svc

    def _make(rate_no="RATE-R", status="已完成", bal_no="BAL-R", spd_s=0.0):
        return rates_svc.create_item(
            {"rate_no": rate_no, "bal_no": bal_no, "spd_s": spd_s, "status": status},
            "dispatcher",
        )

    return _make


def complete_payload(**kw):
    base = dict(
        cert_no="CERT-X",
        rate_no="RATE-X",
        seal_code="SEAL-X",
        trace_no="TRACE-X",
        valid_from="2026-01-01",
        valid_to="2027-01-01",
    )
    base.update(kw)
    return base
