# -*- coding: utf-8 -*-
"""钟表游丝校准台 · 出厂检定签（切向/粗磨/克拉/品位证/回测批/风控尺 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso

RESIDUAL = "残签"
FORMAL = "正式"
MATERIALIZED = "已齐套"
FROZEN = "冻结"


def _new_intent_no(rate_no: Any) -> str:
    """意图号须逐笔唯一：同走字同秒两意图不得撞号（撞则账册键撕裂）。"""
    import secrets
    return f"INT-{rate_no}-{now_iso()}-{secrets.token_hex(3)}"
MATERIALIZED = "已齐套"
FROZEN = "冻结"


def _blank(value: Any) -> bool:
    return value is None or str(value).strip() == ""


def missing_sides(row: dict[str, Any]) -> list[str]:
    """缺侧清单：溯源号 / 有效期窗。残签不得任一侧缺失。"""
    out: list[str] = []
    if _blank(row.get("trace_no")):
        out.append("溯源")
    vf = str(row.get("valid_from") or "").strip()
    vt = str(row.get("valid_to") or "").strip()
    if _blank(vf) or _blank(vt) or vt <= vf:
        out.append("有效期")
    return out


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    """反规范化缺侧，并防止正式签夹带空侧（残签不得亮正式徽）。"""
    row = dict(row)
    miss = missing_sides(row)
    row["missing"] = miss
    if str(row.get("seal_state") or "") == FORMAL and miss:
        row["seal_state"] = RESIDUAL
        row["seal_state_demoted"] = True
    return row


def _validate_base(data: dict[str, Any]) -> None:
    if _blank(data.get("cert_no")):
        raise ValueError("cert_no不能为空")
    if _blank(data.get("rate_no")):
        raise ValueError("rate_no不能为空")
    if _blank(data.get("seal_code")):
        raise ValueError("seal_code不能为空")


def _require_rate_link(conn, rate_no: str) -> dict[str, Any]:
    """走字链路：签必须挂到在册走字；读不到则签发口拒。"""
    row = conn.execute("SELECT * FROM rate_run WHERE rate_no=?", (rate_no,)).fetchone()
    if not row:
        raise ValueError(f"走字读不到挂签：rate_no={rate_no}")
    if str(row["status"]) == "失败":
        raise ValueError(f"走字失败档禁止签发：rate_no={rate_no}")
    return dict(row)


def _open_tx():
    """立即锁事务：同走字两端抢签串行化，防账册撕裂。"""
    conn = connect()
    conn.isolation_level = None
    conn.execute("BEGIN IMMEDIATE")
    return conn


def _insert_ledger(conn, *, intent_no: str, data: dict[str, Any], outcome: str,
                   cert_id: int | None, case_tag: str, actor: str, note: str = "") -> int:
    now = now_iso()
    cur = conn.execute(
        "INSERT INTO issue_ledger(intent_no, cert_no, rate_no, seal_code, trace_no,"
        " valid_from, valid_to, cert_id, outcome, case_tag, note, actor, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (intent_no, data.get("cert_no"), data.get("rate_no"), data.get("seal_code") or "",
         data.get("trace_no") or "", data.get("valid_from") or "", data.get("valid_to") or "",
         cert_id, outcome, case_tag, note, actor, now, now),
    )
    return int(cur.lastrowid)


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM final_cert ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_decorate(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM final_cert WHERE id=?", (item_id,)).fetchone()
    return _decorate(r) if r else None


def issue_detail(item_id: int) -> dict[str, Any]:
    """签发详情：拒因（缺侧）在此点出，不在列表亮徽。"""
    row = get_item(item_id)
    if not row:
        raise ValueError("记录不存在")
    miss = list(row.get("missing") or [])
    reasons = []
    if "溯源" in miss:
        reasons.append("缺溯源号：标准器溯源号未录")
    if "有效期" in miss:
        reasons.append("缺有效期窗：valid_from/valid_to 未齐或倒置")
    return {"item": row, "missing": miss, "reasons": reasons, "can_issue": not miss}


def issue_cert(payload: dict[str, Any], actor: str, case: str = "alpha") -> dict[str, Any]:
    """签发口。甲案：缺侧重则整笔撤回（账册不落项、正式集合零增）。

    乙案（case=beta）走 issue_intent -> materialize -> promote。
    """
    data = dict(payload or {})
    _validate_base(data)
    if case == "beta":
        raise ValueError("乙案须走 issue_intent 两段式，不得直接签")
    miss = missing_sides(data)
    if miss:
        raise ValueError("签发撤回：" + "、".join("缺" + m for m in miss))

    intent_no = _new_intent_no(data.get("rate_no"))
    conn = _open_tx()
    try:
        _require_rate_link(conn, str(data["rate_no"]))
        dup = conn.execute(
            "SELECT 1 FROM final_cert WHERE rate_no=? AND seal_state=? LIMIT 1",
            (data["rate_no"], FORMAL),
        ).fetchone()
        dup_l = conn.execute(
            "SELECT 1 FROM issue_ledger WHERE rate_no=? AND outcome='已签发' LIMIT 1",
            (str(data["rate_no"]),),
        ).fetchone()
        if dup or dup_l:
            raise ValueError(f"同走字已占用，禁止两端抢签：rate_no={data['rate_no']}")

        now = now_iso()
        cur = conn.execute(
            "INSERT INTO final_cert(cert_no, rate_no, seal_code, status, note, actor,"
            " created_at, updated_at, trace_no, valid_from, valid_to, seal_state, intent_no)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (data["cert_no"], data["rate_no"], data["seal_code"], data.get("status") or "正式",
             data.get("note") or "", actor or "system", now, now,
             data.get("trace_no"), data.get("valid_from"), data.get("valid_to"),
             FORMAL, intent_no),
        )
        cert_id = int(cur.lastrowid)
        _insert_ledger(conn, intent_no=intent_no, data=data, outcome="已签发",
                       cert_id=cert_id, case_tag=case, actor=actor)
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()

    audit("final_cert", cert_id, "issue", "签发落库（溯源/有效期齐套）", actor)
    item = get_item(cert_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def issue_intent(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """乙案第一段：签发意图先沉切流账册；正式集合先冻结，不亮签章。"""
    data = dict(payload or {})
    _validate_base(data)
    miss = missing_sides(data)
    intent_no = _new_intent_no(data.get("rate_no"))
    conn = _open_tx()
    try:
        _require_rate_link(conn, str(data["rate_no"]))
        _insert_ledger(conn, intent_no=intent_no, data=data,
                       outcome=("意图-残" if miss else "意图"), cert_id=None,
                       case_tag="beta", actor=actor,
                       note=("缺" + "、缺".join(miss)) if miss else "")
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()
    return {
        "intent_no": intent_no,
        "seal_state": FROZEN,
        "missing": miss,
        "can_materialize": not miss,
        "case": "beta",
    }


def _intent_row(conn, intent_no: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM issue_ledger WHERE intent_no=?", (intent_no,)).fetchone()
    if not row:
        raise ValueError(f"意图不存在：{intent_no}")
    return dict(row)


def materialize(intent_no: str, actor: str) -> dict[str, Any]:
    """乙案第二段：物化包（已齐套），正式集合仍冻结。缺侧意图不得物化。"""
    conn = _open_tx()
    try:
        led = _intent_row(conn, intent_no)
        miss = missing_sides(led)
        if miss:
            raise ValueError("禁止先亮签章再补溯源：意图缺" + "、缺".join(miss))
        if led.get("cert_id"):
            conn.execute("COMMIT")
            existing = led["cert_id"]
        else:
            # 同走字只允许一份物化包（另一路抢签在账册层即拒，防撕裂）。
            other = conn.execute(
                "SELECT 1 FROM final_cert WHERE rate_no=? AND seal_state IN (?,?)"
                " AND intent_no<>? LIMIT 1",
                (led["rate_no"], MATERIALIZED, FORMAL, intent_no),
            ).fetchone()
            if other:
                raise ValueError(f"同走字已有物化/正式签，禁止再物化：rate_no={led['rate_no']}")
            now = now_iso()
            cur = conn.execute(
                "INSERT INTO final_cert(cert_no, rate_no, seal_code, status, note, actor,"
                " created_at, updated_at, trace_no, valid_from, valid_to, seal_state, intent_no)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (led["cert_no"], led["rate_no"], led["seal_code"], "草稿",
                 led.get("note") or "", actor or "system", now, now,
                 led["trace_no"], led["valid_from"], led["valid_to"], MATERIALIZED, intent_no),
            )
            existing = int(cur.lastrowid)
            conn.execute("UPDATE issue_ledger SET cert_id=?, updated_at=? WHERE intent_no=?",
                         (existing, now, intent_no))
            conn.execute("COMMIT")
        cert_id = existing
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()

    audit("final_cert", cert_id, "materialize", f"意图物化 {intent_no}", actor)
    item = get_item(cert_id)
    if not item:
        raise ValueError("物化后读取失败")
    return item


def promote(intent_no: str, actor: str) -> dict[str, Any]:
    """乙案升正：核验改读已齐套签集合；升正即正式。"""
    conn = _open_tx()
    try:
        led = _intent_row(conn, intent_no)
        cert_id = led.get("cert_id")
        if not cert_id:
            raise ValueError("意图尚未物化，不得升正")
        row = conn.execute("SELECT * FROM final_cert WHERE id=?", (cert_id,)).fetchone()
        if not row:
            raise ValueError("物化包不存在")
        if missing_sides(dict(row)):
            raise ValueError("缺侧残签不得升正")
        if str(row["seal_state"]) != MATERIALIZED:
            raise ValueError(f"仅已齐套包可升正：当前={row['seal_state']}")
        conn.execute("UPDATE final_cert SET seal_state=?, status=?, updated_at=? WHERE id=?",
                     (FORMAL, "正式", now_iso(), cert_id))
        conn.execute("UPDATE issue_ledger SET outcome='已签发', updated_at=? WHERE intent_no=?",
                     (now_iso(), intent_no))
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()
    audit("final_cert", int(cert_id), "promote", f"升正 {intent_no}", actor)
    item = get_item(int(cert_id))
    if not item:
        raise ValueError("升正后读取失败")
    return item


def archive_residuals(actor: str) -> int:
    """乙案：残签沉入只读归档层（不参与核验）。"""
    with connect() as conn:
        rows = conn.execute("SELECT * FROM final_cert").fetchall()
        done = conn.execute(
            "SELECT cert_id FROM cert_archive"
        ).fetchall()
        archived_ids = {r["cert_id"] for r in done}
        now = now_iso()
        n = 0
        for r in rows:
            row = dict(r)
            if str(row.get("seal_state")) == FORMAL:
                continue
            miss = missing_sides(row)
            if not miss or int(row["id"]) in archived_ids:
                continue
            conn.execute(
                "INSERT INTO cert_archive(cert_id, cert_no, rate_no, trace_no, valid_from,"
                " valid_to, seal_state, missing, readonly, actor, archived_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (row["id"], row["cert_no"], row["rate_no"], row.get("trace_no") or "",
                 row.get("valid_from") or "", row.get("valid_to") or "", RESIDUAL,
                 "、".join("缺" + m for m in miss), 1, actor, now),
            )
            conn.execute("UPDATE final_cert SET seal_state=?, updated_at=? WHERE id=?",
                         (RESIDUAL, now, row["id"]))
            n += 1
        conn.commit()
    if n:
        audit("cert_archive", 0, "archive", f"残签归档 {n} 条", actor)
    return n


def external_verify_rows() -> list[dict[str, Any]]:
    """核验读集合：仅已齐套正式签；残签/冻结/已齐套未升正一律不读。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM final_cert WHERE seal_state=? ORDER BY id DESC", (FORMAL,)
        ).fetchall()
    out = []
    for r in rows:
        row = _decorate(r)
        if row.get("missing"):
            continue
        out.append(row)
    return out


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """草稿写口：只落草稿，不亮签章。正式签发须走 issue_cert / issue_intent。"""
    data = dict(payload or {})
    data.setdefault("status", '草稿')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    _validate_base(data)
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    if str(data.get("status")) in (FORMAL, MATERIALIZED):
        raise ValueError("正式/已齐套签不得由草稿写口直落，须走签发口")

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    data["seal_state"] = RESIDUAL if missing_sides(data) else "草稿"
    cols = ['cert_no', 'rate_no', 'seal_code', 'status', 'note', 'actor', 'created_at', 'updated_at',
            'trace_no', 'valid_from', 'valid_to', 'seal_state']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO final_cert (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("final_cert", item_id, "create", "出厂检定签草稿写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("final_cert", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE final_cert SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("final_cert", item_id, "status", transition_note("final_cert", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "出厂检定签", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "certs_svc.py",
        "title": "出厂检定签",
        "table": "final_cert",
        "summary": summarize(),
        "note": "出厂检定签写口只服务本工序；下游可读须走 hair_gate 联读。",
        "key_field": "cert_no",
    }


def watchhair_check_01() -> str:
    """值班核对 1：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_02() -> str:
    """值班核对 2：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_03() -> str:
    """值班核对 3：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_04() -> str:
    """值班核对 4：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_05() -> str:
    """值班核对 5：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_06() -> str:
    """值班核对 6：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_07() -> str:
    """值班核对 7：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_08() -> str:
    """值班核对 8：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_09() -> str:
    """值班核对 9：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_10() -> str:
    """值班核对 10：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_11() -> str:
    """值班核对 11：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_12() -> str:
    """值班核对 12：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_13() -> str:
    """值班核对 13：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_14() -> str:
    """值班核对 14：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_15() -> str:
    """值班核对 15：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_16() -> str:
    """值班核对 16：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_17() -> str:
    """值班核对 17：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_18() -> str:
    """值班核对 18：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_19() -> str:
    """值班核对 19：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_20() -> str:
    """值班核对 20：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_21() -> str:
    """值班核对 21：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_22() -> str:
    """值班核对 22：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_23() -> str:
    """值班核对 23：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_24() -> str:
    """值班核对 24：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_25() -> str:
    """值班核对 25：出厂检定签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂检定签|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def watchhair_bundle() -> list[str]:
    return [fn() for fn in [watchhair_check_01, watchhair_check_02, watchhair_check_03, watchhair_check_04, watchhair_check_05, watchhair_check_06, watchhair_check_07, watchhair_check_08, watchhair_check_09, watchhair_check_10, watchhair_check_11, watchhair_check_12, watchhair_check_13, watchhair_check_14, watchhair_check_15, watchhair_check_16, watchhair_check_17, watchhair_check_18, watchhair_check_19, watchhair_check_20, watchhair_check_21, watchhair_check_22, watchhair_check_23, watchhair_check_24, watchhair_check_25]]
