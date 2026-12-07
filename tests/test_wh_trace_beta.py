# -*- coding: utf-8 -*-
"""乙案 · 意图沉切流账册，物化包冻结正式集合；升正后核验改读已齐套集合，残签沉入只读归档。"""
from __future__ import annotations

import pytest

from conftest import complete_payload


def test_beta_intent_written_to_ledger_before_materialize(wh, rate_row):
    """乙案：签发意图先沉切流账册（物化前），正式集合冻结。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc
    from db import connect

    intent = certs_svc.issue_intent(complete_payload(cert_no="CERT-B2"), "dispatcher")
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM issue_ledger WHERE cert_id IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row and row["intent_no"] == intent["intent_no"]
    assert intent["seal_state"] == "冻结"
    assert [c for c in certs_svc.list_items() if c.get("seal_state") == "正式"] == []


def test_beta_materialize_then_promote_switches_verify_set(wh, rate_row):
    """乙案升正后核验改读已齐套签集合（正式），残签不入核验。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc, rates_svc

    intent = certs_svc.issue_intent(complete_payload(cert_no="CERT-B3"), "dispatcher")
    pack = certs_svc.materialize(intent["intent_no"], "dispatcher")
    assert pack["seal_state"] == "已齐套"
    # 物化但未升正：核验集合仍空（正式冻结，不得先亮）
    assert rates_svc.external_verify_candidates() == []
    promoted = certs_svc.promote(intent["intent_no"], "dispatcher")
    assert promoted["seal_state"] == "正式"
    assert [c["cert_no"] for c in rates_svc.external_verify_candidates()] == ["CERT-B3"]


def test_beta_residual_goes_to_readonly_archive(wh, rate_row, residual_cert):
    """乙案：残签沉入只读归档层，archive/verify 读的是正式。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc
    from db import connect

    residual_cert()
    n = certs_svc.archive_residuals("dispatcher")
    assert n == 1
    with connect() as conn:
        arch = conn.execute("SELECT * FROM cert_archive ORDER BY id DESC LIMIT 1").fetchone()
    assert arch["readonly"] == 1
    assert arch["seal_state"] == "残签"
    assert [c for c in certs_svc.list_items() if c.get("seal_state") == "正式"] == []


def test_beta_counts_never_residual_as_verify(wh, rate_row):
    """失败测乙：残签绝不外发核验。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc, rates_svc

    certs_svc.issue_cert(complete_payload(cert_no="CERT-B4"), "dispatcher", case="alpha")
    verify = rates_svc.external_verify_candidates()
    assert all(c["seal_state"] == "正式" for c in verify)
    assert all(c.get("trace_no") and c.get("valid_to") for c in verify)


def test_beta_forbid_prelight_then_backfill(wh, rate_row):
    """禁止先亮签章再补溯源：意图阶段残侧已判，不可强行升正。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc

    intent = certs_svc.issue_intent(complete_payload(cert_no="CERT-B5", trace_no=""), "dispatcher")
    assert intent["seal_state"] == "冻结"
    with pytest.raises(ValueError):
        certs_svc.materialize(intent["intent_no"], "dispatcher")
