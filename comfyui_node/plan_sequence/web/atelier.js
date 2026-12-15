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
    if (!E || !E.gpu) { document.getElementById("engTxt") && (document.getElementById("engTxt").textContent = "…"); if (open) panel.innerHTML = '<section><div class="empty">Moteur injoignable.</div></section>'; return; }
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

  /* ---------- panorama: every generated video and image, drifting on a wall or in a slideshow ---------- */
  const pcss = document.createElement("style");
  pcss.textContent = `
  .pano-btn svg { width: 15px; height: 15px; }
  .pano { position: fixed; inset: 0; z-index: 97; background: #050403; display: none; flex-direction: column; animation: psfade .25s ease; user-select: none; }
  .pano.on { display: flex; }
  .pano-top { display: flex; align-items: center; gap: 10px; padding: 14px 20px; z-index: 3; background: linear-gradient(#050403, rgba(5,4,3,0)); position: absolute; left: 0; right: 0; top: 0; transition: opacity .4s; }
  .pano.idle .pano-top, .pano.idle .pano-strip, .pano.idle .pano-cap { opacity: 0; }
  .pano.idle { cursor: none; }
  .pano-t { font: italic 400 24px/1 var(--serif); margin-right: 14px; }
  .pano-n { font: 11px var(--mono); color: var(--dim); margin-right: auto; }
  .pano-seg { display: inline-flex; border: 1px solid var(--line-2); }
  .pano-seg button, .pano-ic { all: unset; cursor: pointer; font: 500 10.5px/1 var(--ui); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); padding: 9px 12px; }
  .pano-seg button + button { border-left: 1px solid var(--line-2); }
  .pano-seg button.on { color: #0b0a09; background: var(--amber); }
  .pano-seg button:hover:not(.on), .pano-ic:hover { color: var(--text); }
  .pano-ic { border: 1px solid var(--line-2); display: inline-grid; place-items: center; width: 34px; height: 32px; padding: 0; letter-spacing: 0; }
  .pano-ic.on { color: var(--amber); border-color: var(--amber); }
  .pano-ic svg { width: 16px; height: 16px; }
  .pano-empty { margin: auto; color: var(--dim); font: italic 22px var(--serif); text-align: center; }
  .pano-empty small { display: block; margin-top: 10px; font: 13px var(--ui); font-style: normal; }
  /* wall */
  .pano-wall { flex: 1; display: flex; flex-direction: column; justify-content: center; gap: 12px; padding: 70px 0 24px; overflow: hidden; }
  .pano-row { flex: 1; min-height: 0; overflow: hidden; -webkit-mask: linear-gradient(90deg, transparent, #000 6%, #000 94%, transparent); mask: linear-gradient(90deg, transparent, #000 6%, #000 94%, transparent); }
  .pano-track { display: flex; gap: 12px; height: 100%; width: max-content; animation: panoscroll var(--d, 60s) linear infinite; }
  .pano-row.rev .pano-track { animation-direction: reverse; }
  .pano-row:hover .pano-track, .pano.paused .pano-track { animation-play-state: paused; }
  @keyframes panoscroll { to { transform: translateX(-50%); } }
  .pano-tile { position: relative; height: 100%; flex: none; overflow: hidden; background: #14110e; cursor: pointer; border-radius: 3px; transition: transform .35s ease, filter .35s; filter: saturate(.92) brightness(.9); }
  .pano-tile:hover { filter: none; transform: scale(1.025); z-index: 2; }
  .pano-tile img, .pano-tile video { width: 100%; height: 100%; object-fit: cover; display: block; }
  .pano-tile .k { position: absolute; left: 8px; top: 8px; font: 500 9px/1 var(--ui); letter-spacing: .18em; text-transform: uppercase; color: #fff; background: rgba(0,0,0,.45); padding: 4px 6px; opacity: 0; transition: opacity .25s; }
  .pano-tile:hover .k { opacity: 1; }
  /* slideshow */
  .pano-show { flex: 1; position: relative; overflow: hidden; display: none; }
  .pano.show .pano-show { display: block; }
  .pano.show .pano-wall { display: none; }
  .pano-layer { position: absolute; inset: 0; display: grid; place-items: center; opacity: 0; transition: opacity 1.1s ease; }
  .pano-layer.in { opacity: 1; }
  .pano-layer .blur { position: absolute; inset: -40px; background-size: cover; background-position: center; filter: blur(40px) brightness(.35) saturate(1.2); }
  .pano-layer img, .pano-layer video { position: relative; max-width: 100%; max-height: 100%; object-fit: contain; box-shadow: 0 30px 90px rgba(0,0,0,.7); }
  .pano-layer.kb img { animation: kenburns var(--kb, 7s) ease-out forwards; }
  @keyframes kenburns { from { transform: scale(1) translate(0, 0); } to { transform: scale(1.09) translate(var(--kx, 1.5%), var(--ky, -1%)); } }
  .pano-cap { position: absolute; left: 0; right: 0; bottom: 104px; text-align: center; z-index: 2; padding: 0 12%; transition: opacity .4s; pointer-events: none; }
  .pano-cap span { display: inline-block; max-width: 100%; font: italic 17px/1.45 var(--serif); color: #f2ece4; text-shadow: 0 2px 14px #000; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
  .pano-strip { position: absolute; left: 0; right: 0; bottom: 0; height: 92px; z-index: 2; background: linear-gradient(rgba(5,4,3,0), rgba(5,4,3,.92) 40%); transition: opacity .4s; }
  .pano-prog { position: absolute; left: 0; right: 0; top: 18px; height: 2px; background: rgba(255,255,255,.08); }
  .pano-prog i { position: absolute; left: 0; top: 0; bottom: 0; width: 0; background: var(--amber); }
  .pano-thumbs { position: absolute; left: 0; right: 0; bottom: 12px; height: 52px; display: flex; gap: 6px; overflow-x: auto; padding: 0 20px; scrollbar-width: none; scroll-behavior: smooth; }
  .pano-thumbs::-webkit-scrollbar { display: none; }
  .pano-thumbs div { flex: none; height: 100%; aspect-ratio: 16 / 10; background: #14110e center / cover; cursor: pointer; opacity: .45; outline: 1px solid transparent; outline-offset: 2px; transition: opacity .2s; position: relative; }
  .pano-thumbs div.v::after { content: "▶"; position: absolute; right: 4px; bottom: 2px; font-size: 9px; color: #fff; text-shadow: 0 0 4px #000; }
  .pano-thumbs div:hover { opacity: .8; }
  .pano-thumbs div.cur { opacity: 1; outline-color: var(--amber); }
  .pano-arrow { position: absolute; top: 0; bottom: 110px; width: 14%; z-index: 1; cursor: pointer; display: grid; align-items: center; color: rgba(255,255,255,0); font-size: 34px; transition: color .2s; }
  .pano-arrow:hover { color: rgba(255,255,255,.7); }
  .pano-arrow.l { left: 0; padding-left: 26px; } .pano-arrow.r { right: 0; justify-items: end; padding-right: 26px; }`;
  document.head.appendChild(pcss);

  const ICO = {
    pano: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M2.5 6.5c6.3 1.6 12.7 1.6 19 0v11c-6.3-1.6-12.7-1.6-19 0z"/><path d="m6 15 3.5-3.5 2.5 2.5 2-2 4 3"/></svg>',
    play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 5v14l12-7z"/></svg>',
    pause: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="5" width="4" height="14"/><rect x="14" y="5" width="4" height="14"/></svg>',
    mute: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4 9h4l5-4v14l-5-4H4z"/><path d="m17 9 5 6m0-6-5 6"/></svg>',
    sound: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M17 8.5a5 5 0 0 1 0 7M19.5 6a8.5 8.5 0 0 1 0 12"/></svg>',
    shuffle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7h3.5c4 0 6 10 10.5 10H21m0 0-2.5-2.5M21 17l-2.5 2.5M3 17h3.5c1.6 0 2.8-1.5 3.8-3.4M21 7h-4c-1.6 0-2.8 1.5-3.8 3.4M21 7l-2.5-2.5M21 7l-2.5 2.5"/></svg>',
    full: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>'
  };
  const pbtn = document.createElement("button");
  pbtn.className = "eng-btn pano-btn"; pbtn.title = "Panorama : toutes tes vidéos et images en défilement";
  pbtn.innerHTML = ICO.pano + "<span>Panorama</span>";
  const PV = document.createElement("div"); PV.className = "pano";
  PV.innerHTML = `
    <div class="pano-top">
      <span class="pano-t">Panorama</span>
      <div class="pano-seg" data-g="filter"><button data-v="all" class="on">Tout</button><button data-v="video">Vidéos</button><button data-v="image">Images</button></div>
      <div class="pano-seg" data-g="mode"><button data-v="wall" class="on">Mur</button><button data-v="show">Diaporama</button></div>
      <span class="pano-n"></span>
      <button class="pano-ic" data-a="shuffle" title="Mélanger">${ICO.shuffle}</button>
      <button class="pano-ic" data-a="play" title="Pause (Espace)">${ICO.pause}</button>
      <button class="pano-ic" data-a="sound" title="Son des vidéos (M)">${ICO.mute}</button>
      <button class="pano-ic" data-a="full" title="Plein écran (F)">${ICO.full}</button>
      <button class="pano-ic" data-a="close" title="Fermer (Échap)">${ICO.close}</button>
    </div>
    <div class="pano-wall"></div>
    <div class="pano-show">
      <div class="pano-arrow l" data-a="prev">‹</div><div class="pano-arrow r" data-a="next">›</div>
      <div class="pano-cap"><span></span></div>
      <div class="pano-strip"><div class="pano-prog"><i></i></div><div class="pano-thumbs"></div></div>
    </div>`;
  const pq = s => PV.querySelector(s);
  const mediaUrl = i => `/view?filename=${encodeURIComponent(i.filename)}&subfolder=${encodeURIComponent(i.subfolder || "")}&type=${i.type || "output"}`;
  const PS = { custom: null, all: [], list: [], filter: "all", mode: "wall", shuffle: false, playing: true, sound: false, cur: -1, timer: 0, t0: 0, dur: 0, raf: 0, idleT: 0, io: null };

  // opts (optional, used by the private playlists): {title, items: [{kind, prompt, thumb, w, h}], load(item) -> Promise<url>, onClose}
  async function panoOpen(opts) {
    PS.custom = opts && Array.isArray(opts.items) ? opts : null;
    pq(".pano-t").textContent = PS.custom ? "Panorama · " + (PS.custom.title || "Privé") : "Panorama";
    PS.mode = "wall"; PS.cur = -1;
    PV.classList.add("on"); document.body.style.overflow = "hidden";
    if (PS.custom) PS.all = PS.custom.items.slice();
    else {
      const [v, i] = await Promise.all(["video", "image"].map(k => fetch("/story/media/" + k).then(r => r.json()).catch(() => ({ items: [] }))));
      PS.all = [...(v.items || []).map(x => ({ ...x, kind: "video" })), ...(i.items || []).map(x => ({ ...x, kind: "image" }))]
        .sort((a, b) => (b.t || 0) - (a.t || 0));
    }
    panoBuild();
    wake();
  }
  function panoClose() {
    PV.classList.remove("on", "show", "idle"); document.body.style.overflow = "";
    stopShow(); pq(".pano-wall").innerHTML = ""; if (PS.io) PS.io.disconnect();
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    PV.querySelectorAll(".pano-layer").forEach(l => l.remove());
    if (PS.custom) { const c = PS.custom; PS.custom = null; c.onClose && c.onClose(); }
  }
  const thumbOf = x => x.thumb || mediaUrl(x);
  // a private item is decrypted only when it is shown
  function feed(x, el, attr) {
    if (!PS.custom) { el[attr] = mediaUrl(x); return; }
    PS.custom.load(x).then(u => { if (el.isConnected && u) { el[attr] = u; if (el.tagName === "VIDEO" && PS.playing) el.play().catch(() => {}); } }).catch(() => {});
  }
  function panoBuild() {
    let L = PS.all.filter(x => PS.filter === "all" || x.kind === PS.filter);
    if (PS.shuffle) { L = L.slice(); for (let k = L.length - 1; k > 0; k--) { const j = Math.floor(Math.random() * (k + 1)); [L[k], L[j]] = [L[j], L[k]]; } }
    PS.list = L;
    const nv = L.filter(x => x.kind === "video").length, ni = L.length - nv;
    pq(".pano-n").textContent = L.length ? [nv && `${nv} vidéo${nv > 1 ? "s" : ""}`, ni && `${ni} image${ni > 1 ? "s" : ""}`].filter(Boolean).join(" · ") : "";
    PV.querySelectorAll(".pano-seg button").forEach(b => b.classList.toggle("on", b.dataset.v === PS[b.parentNode.dataset.g]));
    PV.classList.toggle("show", PS.mode === "show");
    pq('[data-a="shuffle"]').classList.toggle("on", PS.shuffle);
    if (PS.mode === "wall") { stopShow(); buildWall(); } else { pq(".pano-wall").innerHTML = ""; buildShow(); }
  }
  const ratio = x => x.w && x.h ? Math.min(2.4, Math.max(.45, x.w / x.h)) : 16 / 9;

  function tileEl(x, k) {
    const t = document.createElement("div"); t.className = "pano-tile"; t.style.aspectRatio = ratio(x);
    if (PS.custom) { const im = document.createElement("img"); im.decoding = "async"; im.src = x.thumb || ""; t.appendChild(im); }
    else if (x.kind === "video") {
      const v = document.createElement("video"); v.muted = true; v.loop = true; v.playsInline = true; v.preload = "none"; v.dataset.src = mediaUrl(x);
      t.appendChild(v);
    } else { const im = document.createElement("img"); im.loading = "lazy"; im.decoding = "async"; im.src = mediaUrl(x); t.appendChild(im); }
    t.insertAdjacentHTML("beforeend", `<span class="k">${x.kind === "video" ? "Vidéo" : "Image"}</span>`);
    t.onclick = () => { PS.mode = "show"; PS.cur = k; panoBuild(); };
    return t;
  }
  function buildWall() {
    const W = pq(".pano-wall"); W.innerHTML = ""; if (PS.io) PS.io.disconnect();
    const L = PS.list.slice(0, 90);
    if (!L.length) { W.innerHTML = `<div class="pano-empty">Rien à montrer pour l'instant.<small>Les vidéos et images que tu génères apparaîtront ici.</small></div>`; return; }
    const rows = L.length < 6 ? 1 : L.length < 14 ? 2 : 3;
    // videos play only while on screen, so a long wall stays light
    PS.io = new IntersectionObserver(es => es.forEach(e => {
      const v = e.target; if (e.isIntersecting) { if (!v.src) v.src = v.dataset.src; if (PS.playing) v.play().catch(() => {}); } else v.pause();
    }), { root: W, rootMargin: "0px 200px" });
    for (let r = 0; r < rows; r++) {
      const row = document.createElement("div"); row.className = "pano-row" + (r % 2 ? " rev" : "");
      const tr = document.createElement("div"); tr.className = "pano-track"; row.appendChild(tr); W.appendChild(row);
      const mine = L.map((x, k) => [x, PS.list.indexOf(x)]).filter((_, k) => k % rows === r);
      // repeat until the row is at least two screens wide, then twice for a seamless loop
      const h = (W.clientHeight - 94 - 12 * (rows - 1)) / rows, need = innerWidth * 1.6;
      let seq = mine.slice(), width = () => seq.reduce((a, [x]) => a + h * ratio(x) + 12, 0);
      while (width() < need) seq = seq.concat(mine);
      [...seq, ...seq].forEach(([x, k]) => tr.appendChild(tileEl(x, k)));
      tr.style.setProperty("--d", Math.round(width() / (22 + r * 7)) + "s");         // px per second, each row its own pace
      tr.querySelectorAll("video").forEach(v => PS.io.observe(v));
    }
    PV.classList.toggle("paused", !PS.playing);
  }

  /* slideshow */
  function buildShow() {
    const T = pq(".pano-thumbs"); T.innerHTML = "";
    PV.querySelectorAll(".pano-layer").forEach(l => l.remove());
    if (!PS.list.length) { pq(".pano-cap span").textContent = "Rien à montrer pour l'instant."; return; }
    PS.list.forEach((x, k) => {
      const d = document.createElement("div"); if (x.kind === "video") d.className = "v";
      if (PS.custom) d.style.backgroundImage = `url("${x.thumb || ""}")`;
      else if (x.kind === "image") d.style.backgroundImage = `url("${mediaUrl(x)}")`;
      else { const v = document.createElement("video"); v.muted = true; v.preload = "metadata"; v.src = mediaUrl(x) + "#t=0.5"; v.style.cssText = "width:100%;height:100%;object-fit:cover;pointer-events:none"; d.appendChild(v); }
      d.onclick = () => showAt(k); T.appendChild(d);
    });
    showAt(Math.max(0, Math.min(PS.cur, PS.list.length - 1)));
  }
  function stopShow() { clearTimeout(PS.timer); clearInterval(PS.tick); cancelAnimationFrame(PS.raf); PV.querySelectorAll(".pano-layer video").forEach(v => v.pause()); }
  function showAt(k) {
    if (!PS.list.length) return;
    stopShow();
    PS.cur = (k + PS.list.length) % PS.list.length;
    const x = PS.list[PS.cur], S = pq(".pano-show");
    const layer = document.createElement("div"); layer.className = "pano-layer";
    const blur = document.createElement("div"); blur.className = "blur"; layer.appendChild(blur);
    let media;
    if (x.kind === "image") {
      media = document.createElement("img"); if (PS.custom) media.src = x.thumb || ""; feed(x, media, "src"); blur.style.backgroundImage = `url("${thumbOf(x)}")`;
      layer.classList.add("kb"); layer.style.setProperty("--kx", (Math.random() * 3 - 1.5).toFixed(2) + "%"); layer.style.setProperty("--ky", (Math.random() * 2 - 1).toFixed(2) + "%");
      PS.dur = 7000; layer.style.setProperty("--kb", (PS.dur + 1200) / 1000 + "s");
    } else {
      media = document.createElement("video"); media.playsInline = true; media.muted = !PS.sound;
      if (PS.custom) { media.poster = x.thumb || ""; blur.style.backgroundImage = `url("${x.thumb || ""}")`; }
      feed(x, media, "src");
      PS.dur = 0;                                          // known once the metadata is in
      media.onloadedmetadata = () => { PS.dur = Math.min(30, media.duration || 8) * 1000; };
      media.onended = () => { if (PS.playing) showAt(PS.cur + 1); };
      if (PS.playing) media.autoplay = true;
    }
    layer.appendChild(media); S.prepend(layer);
    requestAnimationFrame(() => requestAnimationFrame(() => layer.classList.add("in")));
    const old = [...S.querySelectorAll(".pano-layer")].slice(1);
    old.forEach(l => { l.classList.remove("in"); l.querySelectorAll("video").forEach(v => { v.muted = true; }); setTimeout(() => l.remove(), 1200); });
    pq(".pano-cap span").textContent = x.prompt || "";
    pq(".pano-thumbs").querySelectorAll("div").forEach((d, i) => d.classList.toggle("cur", i === PS.cur));
    const cur = pq(".pano-thumbs").children[PS.cur]; if (cur) cur.scrollIntoView({ inline: "center", block: "nearest" });
    PS.t0 = performance.now(); PS.elapsed = 0;
    if (!PS.playing && x.kind === "image") layer.style.setProperty("animation-play-state", "paused");
    progress();
  }
  function progress() {
    cancelAnimationFrame(PS.raf);
    const bar = pq(".pano-prog i"), x = PS.list[PS.cur];
    let last = performance.now();
    const step = () => {
      const now = performance.now(), dt = Math.min(1500, now - last); last = now;
      let f = 0;
      if (x.kind === "video") { const v = PV.querySelector(".pano-layer video"); f = v && v.duration ? v.currentTime / Math.min(v.duration, 30) : 0; if (v && v.currentTime >= 30 && PS.playing) return showAt(PS.cur + 1); }
      else { if (PS.playing) PS.elapsed += dt; f = PS.elapsed / PS.dur; if (f >= 1) return showAt(PS.cur + 1); }
      bar.style.width = Math.min(100, f * 100) + "%";
      PS.raf = requestAnimationFrame(step);
    };
    PS.raf = requestAnimationFrame(step);
    clearInterval(PS.tick); PS.tick = setInterval(() => { if (performance.now() - last > 400) { cancelAnimationFrame(PS.raf); step(); } }, 500);   // keeps going when the frame rate is throttled
  }
  function setPlaying(on) {
    PS.playing = on;
    pq('[data-a="play"]').innerHTML = on ? ICO.pause : ICO.play;
    PV.classList.toggle("paused", !on);
    if (PS.mode === "wall") PV.querySelectorAll(".pano-wall video[src]").forEach(v => on ? v.play().catch(() => {}) : v.pause());
    else {
      const l = PV.querySelector(".pano-layer"); if (!l) return;
      const v = l.querySelector("video"); if (v) on ? v.play().catch(() => {}) : v.pause();
      const im = l.querySelector("img"); if (im) im.style.animationPlayState = on ? "running" : "paused";
    }
  }
  function setSound(on) {
    PS.sound = on; pq('[data-a="sound"]').innerHTML = on ? ICO.sound : ICO.mute; pq('[data-a="sound"]').classList.toggle("on", on);
    const v = PV.querySelector(".pano-layer video"); if (v) v.muted = !on;
  }
  function wake() { PV.classList.remove("idle"); clearTimeout(PS.idleT); PS.idleT = setTimeout(() => { if (PS.mode === "show") PV.classList.add("idle"); }, 2600); }

  PV.addEventListener("mousemove", wake);
  PV.addEventListener("click", e => {
    const s = e.target.closest(".pano-seg button");
    if (s) { PS[s.parentNode.dataset.g] = s.dataset.v; if (s.dataset.v === "show" && PS.cur < 0) PS.cur = 0; panoBuild(); return; }
    const a = e.target.closest("[data-a]"); if (!a) return;
    ({ close: panoClose, prev: () => showAt(PS.cur - 1), next: () => showAt(PS.cur + 1), play: () => setPlaying(!PS.playing), sound: () => setSound(!PS.sound),
       shuffle: () => { PS.shuffle = !PS.shuffle; PS.cur = 0; panoBuild(); },
       full: () => document.fullscreenElement ? document.exitFullscreen().catch(() => {}) : PV.requestFullscreen().catch(() => {}) })[a.dataset.a]();
  });
  document.addEventListener("keydown", e => {
    if (!PV.classList.contains("on")) return;
    wake();
    if (e.key === "Escape") { if (document.fullscreenElement) return; e.preventDefault(); e.stopImmediatePropagation(); if (PS.mode === "show") { PS.mode = "wall"; panoBuild(); } else panoClose(); }
    else if (e.key === " ") { e.preventDefault(); setPlaying(!PS.playing); }
    else if (e.key === "ArrowRight" && PS.mode === "show") showAt(PS.cur + 1);
    else if (e.key === "ArrowLeft" && PS.mode === "show") showAt(PS.cur - 1);
    else if (e.key === "m" || e.key === "M") setSound(!PS.sound);
    else if (e.key === "f" || e.key === "F") pq('[data-a="full"]').click();
  }, true);
  pbtn.onclick = panoOpen;
  window.psPanorama = panoOpen;
  const mountPano = () => { document.body.appendChild(PV); btn.parentNode && btn.parentNode.insertBefore(pbtn, btn); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => setTimeout(mountPano)); else setTimeout(mountPano);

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
