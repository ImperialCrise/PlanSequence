// Shared by the Plan-Séquence pages: keeps the server informed that a page is open, gives the pages
// a styled confirmation dialog (no browser pop-ups), and wires the "Quitter" button.
// languages the characters can speak: code, label, name given to the models (same list as settings.VOICES)
window.PS_VOICES = [["fr", "Français", "French"], ["en", "Anglais", "English"], ["es", "Espagnol", "Spanish"], ["de", "Allemand", "German"],
  ["it", "Italien", "Italian"], ["pt", "Portugais", "Portuguese"], ["ja", "Japonais", "Japanese"], ["ko", "Coréen", "Korean"],
  ["zh", "Chinois", "Mandarin Chinese"], ["ar", "Arabe", "Arabic"], ["ru", "Russe", "Russian"], ["none", "Sans dialogue", null]];
window.psVoiceOptions = (sel, value) => { sel.innerHTML = PS_VOICES.map(([c, l]) => `<option value="${c}">${l}</option>`).join(""); sel.value = value || "fr"; };

(function () {
  const ping = () => fetch("/story/ping", { method: "POST" }).catch(() => {});
  ping(); setInterval(ping, 10000);

  const css = document.createElement("style");
  css.textContent = `
  .ps-modal { position: fixed; inset: 0; z-index: 100; display: grid; place-items: center; background: rgba(5,4,3,.66); animation: psfade .15s ease; }
  .ps-modal .box { width: min(440px, 92vw); background: var(--s1); border: 1px solid var(--line-2); border-top: 2px solid var(--amber); padding: 24px 24px 20px; box-shadow: 0 30px 80px rgba(0,0,0,.6); }
  .ps-modal h4 { margin: 0 0 10px; font: italic 400 24px/1.2 var(--serif); }
  .ps-modal p { margin: 0 0 22px; color: var(--muted); font-size: 13.5px; }
  .ps-modal .acts { display: flex; justify-content: flex-end; gap: 8px; }
  @keyframes psfade { from { opacity: 0; } }
  .eng-btn { all: unset; cursor: pointer; display: inline-flex; align-items: center; gap: 10px; height: 32px; padding: 0 12px; border: 1px solid var(--line-2); font: 500 10.5px/1 var(--ui); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); margin-right: 8px; }
  .eng-btn:hover, .eng-btn.on { color: var(--text); border-color: var(--muted); }
  .eng-btn .vb { width: 74px; height: 4px; background: var(--line-2); position: relative; overflow: hidden; }
  .eng-btn .vb i { position: absolute; left: 0; top: 0; bottom: 0; background: var(--amber); transition: width .4s; }
  .eng-btn .vt { font: 11px/1 var(--mono); letter-spacing: 0; text-transform: none; color: var(--text); }
  .eng { position: fixed; z-index: 90; top: 60px; right: 18px; width: 420px; max-height: calc(100vh - 80px); overflow: auto; background: var(--s1); border: 1px solid var(--line-2); border-top: 2px solid var(--amber); box-shadow: 0 30px 80px rgba(0,0,0,.6); display: none; animation: psfade .15s ease; }
  .eng.on { display: block; }
  .eng section { padding: 16px 18px; border-bottom: 1px solid var(--line); }
  .eng section:last-child { border-bottom: 0; }
  .eng h5 { margin: 0 0 12px; font: 500 10.5px/1 var(--ui); letter-spacing: .24em; text-transform: uppercase; color: var(--amber); display: flex; justify-content: space-between; align-items: center; }
  .eng h5 span { color: var(--dim); letter-spacing: .1em; }
  .eng .big { display: flex; justify-content: space-between; align-items: baseline; font: 13px var(--mono); }
  .eng .big b { font: 400 22px/1 var(--mono); color: var(--text); }
  .eng .bar { height: 8px; background: var(--line-2); margin: 10px 0 8px; position: relative; overflow: hidden; display: flex; }
  .eng .bar i { height: 100%; }
  .eng .kv { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-top: 12px; }
  .eng .kv div { font: 11px/1.3 var(--mono); color: var(--dim); }
  .eng .kv b { display: block; color: var(--text); font-weight: 400; font-size: 13px; margin-top: 3px; }
  .eng .legend { display: flex; flex-wrap: wrap; gap: 6px 14px; font: 11px var(--mono); color: var(--muted); }
  .eng .legend span::before { content: ""; display: inline-block; width: 8px; height: 8px; margin-right: 6px; background: var(--c); vertical-align: 0; }
  .eng .m { display: grid; grid-template-columns: 10px 1fr auto; gap: 4px 12px; align-items: center; padding: 10px 0; border-top: 1px solid var(--line); }
  .eng .m:first-of-type { border-top: 0; padding-top: 0; }
  .eng .m .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--c, var(--dim)); }
  .eng .m .n { font-size: 13px; color: var(--text); }
  .eng .m .d { grid-column: 2 / 4; font: 11px/1.4 var(--mono); color: var(--dim); }
  .eng .m button { all: unset; cursor: pointer; font: 500 10px/1 var(--ui); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); border: 1px solid var(--line-2); padding: 6px 9px; }
  .eng .m button:hover { color: var(--text); border-color: var(--muted); }
  .eng .m button:disabled { opacity: .35; cursor: default; }
  .eng .m.off .n { color: var(--muted); }
  .eng .empty { color: var(--dim); font-size: 12.5px; }
  .eng .foot { display: flex; gap: 8px; }
  .eng .foot button { flex: 1; }
  .eng .note { color: var(--dim); font-size: 11.5px; margin-top: 10px; }`;
  document.head.appendChild(css);

  window.psConfirm = function (title, text, ok, danger) {
    return new Promise(resolve => {
      const m = document.createElement("div");
      m.className = "ps-modal";
      m.innerHTML = `<div class="box"><h4></h4><p></p><div class="acts"><button class="btn ghost" data-v="0">Annuler</button><button class="btn ${danger ? "danger" : "primary"}" data-v="1"></button></div></div>`;
      m.querySelector("h4").textContent = title;
      m.querySelector("p").textContent = text;
      m.querySelector('[data-v="1"]').textContent = ok || "Confirmer";
      const done = v => { m.remove(); document.removeEventListener("keydown", key); resolve(v); };
      const key = e => { if (e.key === "Escape") done(false); if (e.key === "Enter") done(true); };
      m.addEventListener("click", e => { const b = e.target.closest("[data-v]"); if (b) done(b.dataset.v === "1"); else if (e.target === m) done(false); });
      document.addEventListener("keydown", key);
      document.body.appendChild(m);
      m.querySelector('[data-v="1"]').focus();
    });
  };

  /* ---------- engine panel: GPU memory, models in memory, load / unload ---------- */
  const COLORS = ["#e2a447", "#8fb573", "#7ea6c9", "#c98fb2", "#d6c27a", "#a08ad0"];
  const gb = mb => (mb / 1024).toLocaleString("fr-FR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const esc = t => String(t ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  let E = null, open = false, timer = null, acting = false;
  try { E = JSON.parse(sessionStorage.getItem("ps_engine") || "null"); } catch { E = null; }
  const btn = document.createElement("button");
  btn.className = "eng-btn"; btn.title = "Moteur : modèles chargés et mémoire de la carte graphique";
  btn.innerHTML = '<span class="led" id="engLed"></span><span>Moteur</span><span class="vb"><i id="engBar" style="width:0;transition:none"></i></span><span class="vt" id="engTxt">…</span>';
  const panel = document.createElement("div"); panel.className = "eng";
  function mount() {
    const q = document.querySelector("[data-quit]");
    if (q && q.parentNode) {
      q.parentNode.insertBefore(btn, q);
      const set = document.createElement("a");
      set.href = "settings.html"; set.className = "btn ghost set-btn"; set.title = "Prompts système, modèle de texte, électricité, chemins";
      set.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="12" cy="12" r="3.2"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/></svg>Réglages';
      if (location.pathname.endsWith("/settings.html")) set.classList.add("on");
      q.parentNode.insertBefore(set, q);
    }
    document.body.appendChild(panel);
    render();                                             // cached state: no flash of "…" when changing page
    requestAnimationFrame(() => requestAnimationFrame(() => { const b = document.getElementById("engBar"); if (b) b.style.transition = ""; }));
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount); else mount();
  btn.onclick = e => { e.stopPropagation(); open = !open; panel.classList.toggle("on", open); btn.classList.toggle("on", open); render(); refresh(); };
  document.addEventListener("click", e => { if (open && !panel.contains(e.target) && !btn.contains(e.target)) { open = false; panel.classList.remove("on"); btn.classList.remove("on"); } });

  async function post(url, body) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.error) throw new Error(j.error || "erreur " + r.status);
    return j;
  }
  async function act(label, fn) {
    if (acting) return; acting = true; panel.dataset.busy = label; render();
    try { await fn(); } catch (e) { alertBox(e.message); }
    finally { acting = false; delete panel.dataset.busy; await refresh(); }
  }
  function alertBox(t) { const n = panel.querySelector(".note"); if (n) { n.textContent = t; n.style.color = "var(--err)"; } }

  async function refresh() {
    clearTimeout(timer);
    try { E = await (await fetch("/story/engine")).json(); sessionStorage.setItem("ps_engine", JSON.stringify(E)); } catch { E = null; }
    render();
    timer = setTimeout(refresh, open ? 2000 : 5000);
  }
  function render() {
    if (!E || !E.gpu) { document.getElementById("engTxt") && (document.getElementById("engTxt").textContent = "—"); if (open) panel.innerHTML = '<section><div class="empty">Moteur injoignable.</div></section>'; return; }
    const g = E.gpu, pct = g.used_mb / g.total_mb * 100;
    document.getElementById("engBar").style.width = pct.toFixed(1) + "%";
    document.getElementById("engBar").style.background = pct > 92 ? "var(--rec)" : "var(--amber)";
    document.getElementById("engTxt").textContent = `${gb(g.used_mb)} / ${gb(g.total_mb)} Go`;
    document.getElementById("engLed").className = "led" + (E.busy ? " busy" : (E.models.length || E.llm.up) ? " on" : "");
    if (!open) return;
    const parts = E.models.map((m, i) => ({ name: m.name, mb: m.vram_mb, c: COLORS[i % COLORS.length] }));
    if (E.llm.up) parts.push({ name: "Qwen (texte)", mb: Math.max(0, g.used_mb - E.models.reduce((a, m) => a + m.vram_mb, 0) - 900), c: "#c98fb2" });
    const known = parts.reduce((a, p) => a + p.mb, 0), other = Math.max(0, g.used_mb - known);
    const busy = panel.dataset.busy;
    panel.innerHTML = `
      <section>
        <h5>Carte graphique <span>${esc(g.name)}</span></h5>
        <div class="big"><span><b>${gb(g.used_mb)}</b> / ${gb(g.total_mb)} Go de VRAM</span><span>${Math.round(pct)} %</span></div>
        <div class="bar">${parts.map(p => `<i style="width:${p.mb / g.total_mb * 100}%;background:${p.c}" title="${esc(p.name)}"></i>`).join("")}<i style="width:${other / g.total_mb * 100}%;background:#4a443d" title="Système et autres"></i></div>
        <div class="legend">${parts.map(p => `<span style="--c:${p.c}">${esc(p.name)} · ${gb(p.mb)} Go</span>`).join("")}<span style="--c:#4a443d">Système · ${gb(other)} Go</span></div>
        <div class="kv"><div>Calcul<b>${Math.round(g.util)} %</b></div><div>Puissance<b>${Math.round(g.watts)} W</b></div><div>Temp.<b>${Math.round(g.temp)} °C</b></div><div>RAM<b>${E.ram ? gb(E.ram.used_mb) + " Go" : "—"}</b></div></div>
      </section>
      <section>
        <h5>Modèles chargés <span>${E.task ? E.task + " en cours" + (E.waiting ? " · " + E.waiting + " en file" : "") : E.busy ? "génération en cours" : "au repos"}</span></h5>
        ${E.models.length ? E.models.map((m, i) => `
          <div class="m" style="--c:${COLORS[i % COLORS.length]}"><span class="dot"></span><span class="n">${esc(m.name)}</span>
            <button data-unload="${m.id}" ${E.busy || acting ? "disabled" : ""}>${busy === m.id ? "…" : "Décharger"}</button>
            <span class="d">${esc(m.kind)} · ${esc(m.tech)}${m.dtype ? " · " + esc(m.dtype) : ""} · ${gb(m.vram_mb)} Go en VRAM sur ${gb(m.size_mb)} Go</span></div>`).join("")
          : '<div class="empty">Aucun modèle ComfyUI en mémoire.</div>'}
      </section>
      <section>
        <h5>Modèle de texte <span>llama.cpp</span></h5>
        <div class="m ${E.llm.up ? "" : "off"}" style="--c:${E.llm.up ? "#c98fb2" : "var(--dim)"}"><span class="dot"></span><span class="n">${esc((E.llm.name || E.llm.file || "Non configuré").replace(/-00001-of-\d+/, "").replace(/\.gguf$/, ""))}</span>
          ${E.llm.up
            ? `<button data-llm="stop" ${acting || (!E.llm.ours) ? "disabled" : ""} title="${E.llm.ours ? "" : "Lancé en dehors du studio"}">${busy === "llm" ? "…" : "Décharger"}</button>`
            : `<button data-llm="start" ${acting || E.busy || !E.llm.configured ? "disabled" : ""}>${busy === "llm" ? "Chargement…" : "Charger"}</button>`}
          <span class="d">${E.llm.up ? `Chargé · contexte ${E.llm.ctx ? E.llm.ctx.toLocaleString("fr-FR") : "?"} tokens${E.llm.ours ? "" : " · lancé en dehors du studio"}` : E.llm.configured ? "Déchargé · se charge tout seul pour écrire un récit" : "Renseigne llama_model dans config.json"}</span></div>
      </section>
      <section>
        <div class="foot"><button class="btn danger" data-unload="all" ${E.busy || acting || (!E.models.length && !E.llm.up) ? "disabled" : ""}>${busy === "all" ? "Libération…" : "Tout décharger"}</button></div>
        <div class="note">La carte ne peut pas garder le modèle vidéo et le modèle de texte en même temps : le studio les échange tout seul. Décharger libère la VRAM pour un autre logiciel.</div>
      </section>`;
  }
  panel.addEventListener("click", e => {
    const u = e.target.closest("[data-unload]"), l = e.target.closest("[data-llm]");
    if (u && !u.disabled) {
      const id = u.dataset.unload;
      act(id, async () => { if (id === "all" && E.llm.up && E.llm.ours) await post("/story/llm/stop"); await post("/story/engine/unload", { id }); });
    }
    if (l && !l.disabled) act("llm", () => post(l.dataset.llm === "stop" ? "/story/llm/stop" : "/story/llm/start"));
  });
  refresh();

  document.addEventListener("click", async e => {
    const b = e.target.closest("[data-quit]"); if (!b) return;
    if (!await psConfirm("Quitter Plan-Séquence ?", "Les tâches en cours seront arrêtées et la carte graphique libérée. Pour garder un tournage en route, ferme seulement la fenêtre.", "Tout éteindre", true)) return;
    // inside the app: let it show its closing window and shut everything down in order
    if (window.pywebview && window.pywebview.api && window.pywebview.api.quit) { try { await window.pywebview.api.quit(); return; } catch {} }
    try { await fetch("/story/quit", { method: "POST" }); } catch {}
    document.body.innerHTML = '<div style="height:100vh;display:grid;place-items:center;font:italic 28px var(--serif);color:var(--muted)">Plan-Séquence est éteint.</div>';
    setTimeout(() => window.close(), 600);
  });
})();
