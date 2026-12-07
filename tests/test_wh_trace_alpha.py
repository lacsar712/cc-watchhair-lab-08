# -*- coding: utf-8 -*-
"""甲案 · 缺溯源或缺有效期整笔撤回；失败测：签章已亮而溯源/有效期空；假绿：半修。"""
from __future__ import annotations

import pytest

from conftest import complete_payload


def _ledger(conn):
    return conn.execute(
        "SELECT COUNT(*) AS c FROM issue_ledger WHERE cert_id IS NOT NULL AND outcome != '已撤回'"
    ).fetchone()["c"]


def test_alpha_missing_trace_rejects_and_no_ledger_commit(wh, rate_row):
    """甲案：缺溯源号整笔撤回——签发口拒，正式集合零增，账册无落项。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc
    from db import connect

    with connect() as conn:
        before = _ledger(conn)

    with pytest.raises(ValueError) as exc:
        certs_svc.issue_cert(complete_payload(trace_no=""), "dispatcher", case="alpha")
    msg = str(exc.value)
    assert msg
    assert "溯源" in msg or "trace" in msg.lower()

    with connect() as conn:
        after = _ledger(conn)
    assert after == before, "甲案撤回后账册不得落项"
    assert [c for c in certs_svc.list_items() if c.get("seal_state") == "正式"] == []


def test_alpha_missing_validity_rejects(wh, rate_row):
    """甲案：缺有效期窗（任一侧）整笔撤回。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc

    with pytest.raises(ValueError) as exc:
        certs_svc.issue_cert(complete_payload(valid_from=""), "dispatcher", case="alpha")
    assert "有效期" in str(exc.value) or "valid" in str(exc.value).lower()


def test_alpha_residual_cert_visible_as_residual_zero_formal(wh, rate_row, residual_cert):
    """夹具残签：列表能看出残签，且不算正式签（正式零增）。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc

    row = certs_svc.get_item(residual_cert()["id"])
    assert row["seal_state"] == "残签"
    assert row.get("missing"), "列表行必须点出缺侧"
    assert [c for c in certs_svc.list_items() if c.get("seal_state") == "正式"] == []


def test_alpha_detail_points_missing_side(wh, rate_row, residual_cert):
    """签发详情点出缺侧（缺溯源 / 缺有效期）。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc

    cert = residual_cert(trace_no="", valid_from="2026-01-01", valid_to="2027-01-01")
    detail = certs_svc.issue_detail(cert["id"])
    assert detail["can_issue"] is False
    assert detail["missing"], "详情缺侧清单不得为空"
    assert "溯源" in detail["missing"]


def test_alpha_valid_payload_issues_formal(wh, rate_row):
    """甲案齐套：签发落库且状态 正式，列表正式 +1。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc

    item = certs_svc.issue_cert(complete_payload(cert_no="CERT-A"), "dispatcher", case="alpha")
    assert item["seal_state"] == "正式"
    assert item["trace_no"] == "TRACE-X"
    assert len([c for c in certs_svc.list_items() if c.get("seal_state") == "正式"]) >= 1


def test_alpha_rate_link_missing_rejects(wh):
    """走字链路：走字读不到挂签（rate_run 无此走字），签发口须拒。"""
    from services import certs_svc

    with pytest.raises(ValueError) as exc:
        certs_svc.issue_cert(complete_payload(rate_no="RATE-NOPE"), "dispatcher", case="alpha")
    assert "走字" in str(exc.value) or "挂签" in str(exc.value)


def test_alpha_rates_never_lists_residual_as_eligible(wh, rate_row):
    """失败测甲：rates 不得把残签标成可外发核验（半修只亮签章的假绿）。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc, rates_svc

    certs_svc.issue_cert(complete_payload(cert_no="CERT-B"), "dispatcher", case="alpha")
    out = rates_svc.external_verify_candidates()
    assert [c for c in out if c.get("seal_state") != "正式"] == [], "rates 只能外发正式签"
    assert any(c.get("cert_no") == "CERT-B" for c in out)


def test_alpha_half_fix_does_not_green_rate_link(wh, rate_row, residual_cert):
    """假绿分属签章链路与走字链路：只写签章不写溯源号，走字链路仍红。"""
    rate_row("RATE-X", status="已完成")
    from services import certs_svc, rates_svc

    cert = residual_cert(cert_no="CERT-H", rate_no="RATE-X", trace_no="")
    # 签章侧（列表）看得到残签
    listed = {c["cert_no"]: c for c in certs_svc.list_items()}
    assert listed["CERT-H"]["seal_state"] == "残签"
    # 走字侧（核验集合）不得因签章在列表里就放行
    assert "CERT-H" not in [c.get("cert_no") for c in rates_svc.external_verify_candidates()]
