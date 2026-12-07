/* 钟表游丝校准台 · 出厂检定签 */
(function () {
  const api = "/api/certs";
  const title = "出厂检定签";

  function badge(state) {
    const s = String(state || "");
    const cls = s === "正式" ? "ok" : (s === "残签" ? "warn" : "chip");
    return `<span class="chip ${s === "正式" ? "ok" : "warn"}">${s || "草稿"}</span>`;
  }

  function renderList(rows) {
    const el = document.getElementById("data-table");
    if (!el) return;
    if (!rows.length) { el.innerHTML = '<p class="muted">暂无数据</p>'; return; }
    const head = ["id", "cert_no", "rate_no", "seal_state", "trace_no", "valid_from", "valid_to", "missing", ""];
    el.innerHTML = "<table><thead><tr>" + head.map(k => `<th>${k}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map(r => "<tr>" +
        `<td>${r.id}</td><td>${r.cert_no ?? ""}</td><td>${r.rate_no ?? ""}</td>` +
        `<td>${badge(r.seal_state)}</td>` +
        `<td>${r.trace_no || '<span class="chip warn">缺溯源</span>'}</td>` +
        `<td>${r.valid_from || '<span class="chip warn">缺有效期</span>'}</td>` +
        `<td>${r.valid_to || '<span class="chip warn">缺有效期</span>'}</td>` +
        `<td>${(r.missing || []).join("、")}</td>` +
        `<td><button type="button" class="linkish" data-detail="${r.id}">详情</button></td>` +
        "</tr>").join("") + "</tbody></table>";
    el.querySelectorAll("[data-detail]").forEach(btn => {
      btn.onclick = () => showDetail(Number(btn.dataset.detail)).catch(e => WH.flash(e, true));
    });
  }

  async function showDetail(id) {
    const detail = await WH.get(api + "/" + id + "/detail");
    const box = document.getElementById("detail-box");
    const miss = (detail.missing || []).map(m => `<span class="chip warn">缺${m}</span>`).join(" ");
    const reasons = (detail.reasons || []).map(r => `<li>${r}</li>`).join("");
    box.innerHTML =
      `<p>记录 #${id} · 可签发：${detail.can_issue ? '<span class="chip ok">是</span>' : '<span class="chip warn">否</span>'}</p>` +
      (miss ? `<p>缺侧：${miss}</p><ul>${reasons}</ul>` : `<p class="muted">溯源号与有效期窗齐套。</p>`);
  }

  async function refresh() {
    const rows = await WH.get(api);
    renderList(rows.items || []);
    const sum = await WH.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    // 走字席外发核验读集合：只应出现正式签
    const verify = await WH.get("/api/rates/verify-candidates");
    document.getElementById("verify-box").textContent =
      "外发核验集合（仅正式签）：" + JSON.stringify(verify.items || [], null, 2);
  }

  function bind() {
    WH.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => WH.flash(e, true));

    document.getElementById("issue-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        const caseTag = body.case || "alpha";
        delete body.case;
        if (caseTag === "beta") {
          const intent = await WH.post(api + "/intent", body);
          WH.flash("乙案意图已沉账册：" + intent.intent.intent_no + "（正式集合冻结，未亮签章）", false);
          document.getElementById("materialize-intent").value = intent.intent.intent_no;
        } else {
          await WH.post(api + "/issue", body);
          WH.flash("甲案签发完成（溯源/有效期齐套）", false);
        }
        e.target.reset();
        await refresh();
      } catch (ex) { WH.flash(ex, true); }
    };

    document.getElementById("btn-materialize").onclick = async () => {
      try {
        const intent_no = document.getElementById("materialize-intent").value.trim();
        await WH.post(api + "/materialize", { intent_no });
        WH.flash("物化包已生成（已齐套，正式集合仍冻结）", false);
        await refresh();
      } catch (ex) { WH.flash(ex, true); }
    };
    document.getElementById("btn-promote").onclick = async () => {
      try {
        const intent_no = document.getElementById("materialize-intent").value.trim();
        await WH.post(api + "/promote", { intent_no });
        WH.flash("升正完成，核验改读已齐套签集合", false);
        await refresh();
      } catch (ex) { WH.flash(ex, true); }
    };
    document.getElementById("btn-archive").onclick = async () => {
      try {
        const out = await WH.post(api + "/archive", {});
        WH.flash("残签沉入只读归档层：" + out.archived + " 条", false);
        await refresh();
      } catch (ex) { WH.flash(ex, true); }
    };

    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await WH.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        WH.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { WH.flash(ex, true); }
    };
  }

  function start() {
    bind();
    setTimeout(async () => {
      try { await WH.boot(title); await refresh(); }
      catch (e) { WH.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
