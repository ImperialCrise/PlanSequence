// Private playlists. Everything is encrypted here, in the page (Web Crypto: AES-256-GCM, key from PBKDF2-SHA256
// of the password, 600 000 rounds). The server only stores ciphertext: it never sees the password, the key, the
// pictures or their prompts. Putting something in a playlist wipes the clear original from the disk.
(function () {
  if (window.psVault) return;
  const CHUNK = 8 * 1024 * 1024, ITER = 600000, AUTOLOCK = 5 * 60 * 1000;
  const te = new TextEncoder(), td = new TextDecoder();
  const hex = b => Array.from(new Uint8Array(b), x => x.toString(16).padStart(2, "0")).join("");
  const unhex = h => new Uint8Array((h.match(/../g) || []).map(x => parseInt(x, 16)));
  const b64 = u8 => { let s = ""; for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000)); return btoa(s); };
  const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const rnd = n => crypto.getRandomValues(new Uint8Array(n));
  const esc = t => String(t ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const size = n => n > 1e9 ? (n / 1e9).toLocaleString("fr-FR", { maximumFractionDigits: 1 }) + " Go" : n > 1e6 ? Math.round(n / 1e6) + " Mo" : Math.max(1, Math.round(n / 1e3)) + " Ko";
  const viewUrl = f => `/view?filename=${encodeURIComponent(f.filename)}&subfolder=${encodeURIComponent(f.subfolder || "")}&type=${f.type || "output"}`;

  /* ---------------- crypto ---------------- */
  async function derive(pw, saltHex, iter) {
    const base = await crypto.subtle.importKey("raw", te.encode(pw), "PBKDF2", false, ["deriveBits"]);
    const bits = new Uint8Array(await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: unhex(saltHex), iterations: iter }, base, 512));
    const key = await crypto.subtle.importKey("raw", bits.slice(0, 32), "AES-GCM", false, ["encrypt", "decrypt"]);
    return { key, raw: hex(bits.slice(0, 32)), auth: hex(bits.slice(32)) };
  }
  const ivAt = (base, i) => { const iv = new Uint8Array(12); iv.set(base); new DataView(iv.buffer).setUint32(8, i); return iv; };
  const aad = (i, n) => te.encode(i + "/" + n);
  async function seal(key, obj) {
    const iv = rnd(12);
    return hex(iv) + ":" + b64(new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, te.encode(JSON.stringify(obj)))));
  }
  async function unseal(key, s) {
    const [iv, ct] = s.split(":");
    return JSON.parse(td.decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unhex(iv) }, key, unb64(ct))));
  }

  /* ---------------- server ---------------- */
  const SESS = new Map();          // playlist id -> {key, auth, name, last}
  setInterval(() => { const now = Date.now(); for (const [k, s] of SESS) if (now - s.last > AUTOLOCK) SESS.delete(k); }, 15000);
  async function call(path, { s, json, body, method } = {}) {
    const h = {};
    if (s) { h["X-Vault-Auth"] = s.auth; s.last = Date.now(); }
    if (json !== undefined) { h["Content-Type"] = "application/json"; body = JSON.stringify(json); }
    else if (body !== undefined) h["Content-Type"] = "application/octet-stream";
    const r = await fetch(path, { method: method || (body !== undefined ? "POST" : "GET"), headers: h, body, cache: "no-store" });
    if (!r.ok) throw new Error(r.status === 403 ? "Mot de passe incorrect." : (await r.text()).replace(/^\d+:\s*/, "") || "Erreur " + r.status);
    return r;
  }
  const lists = async () => (await call("/story/vault")).json();
  async function unlock(id, pw) {
    const m = await (await call(`/story/vault/${id}/salt`)).json();
    const k = await derive(pw, m.salt, m.iter);
    const s = { ...k, id, name: m.name, last: Date.now() };
    await call(`/story/vault/${id}/open`, { s, json: {} });         // checks the password
    SESS.set(id, s);
    return s;
  }
  async function create(name, pw) {
    const salt = hex(rnd(16));
    const k = await derive(pw, salt, ITER);
    const v = await (await call("/story/vault/create", { json: { name, salt, iter: ITER, auth: k.auth } })).json();
    const s = { ...k, id: v.id, name: v.name, last: Date.now() };
    SESS.set(v.id, s);
    return s;
  }
  async function upload(s, n, part, onp) {
    const up = hex(rnd(8));
    for (let i = 0; i < n; i++) {
      await call(`/story/vault/${s.id}/up/${up}?i=${i}`, { s, body: await part(i) });
      onp && onp((i + 1) / n);
    }
    return up;
  }

  /* ---------------- thumbnails (kept encrypted with the metadata) ---------------- */
  function drawThumb(src, w, h) {
    const W = 360, c = document.createElement("canvas");
    c.width = W; c.height = Math.max(1, Math.round(W * h / w));
    c.getContext("2d").drawImage(src, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.72);
  }
  async function thumbOf(blob, isVideo) {
    try {
      if (!isVideo) { const b = await createImageBitmap(blob); const t = drawThumb(b, b.width, b.height); b.close(); return t; }
      const u = URL.createObjectURL(blob), v = document.createElement("video");
      v.muted = true; v.preload = "auto"; v.src = u;
      try {
        return await new Promise((ok, ko) => {
          const to = setTimeout(() => ko(new Error("timeout")), 10000);
          v.onloadeddata = () => { v.currentTime = Math.min(1, (v.duration || 2) / 3); };
          v.onseeked = () => { clearTimeout(to); ok(drawThumb(v, v.videoWidth, v.videoHeight)); };
          v.onerror = () => { clearTimeout(to); ko(new Error("video")); };
        });
      } finally { v.removeAttribute("src"); v.load(); URL.revokeObjectURL(u); }
    } catch { return null; }
  }

  /* ---------------- put in / take out ---------------- */
  async function encryptInto(s, src, say) {
    let url, kind, info, from;
    if (src.type === "film") {
      const p = src.project && typeof src.project.film === "object" && src.project.film ? src.project : await (await call(`/story/project/${src.project.id}`)).json();
      if (!p.film) {             // not assembled yet: it goes private now, and is encrypted once assembled
        await call(`/story/vault/${s.id}/adopt`, { s, json: { pid: p.id } });
        say("Film rangé en privé.", 1);
        return;
      }
      url = viewUrl(p.film); kind = "film";
      info = { title: p.title || "Sans titre", prompt: p.synopsis || "", filename: p.film.filename, genre: p.genre || "", t: Date.now() / 1000 };
      from = { type: "film", pid: p.id };
    } else {
      const it = src.item; kind = src.kind; url = viewUrl(it);
      info = {}; ["prompt", "w", "h", "t", "seconds", "wh", "gpu_wh", "eur", "edit", "engine", "duration", "filename"].forEach(k => { if (it[k] !== undefined) info[k] = it[k]; });
      from = src.type === "pending" ? { type: "pending", id: src.id } : { type: "media", kind, filename: it.filename, subfolder: it.subfolder || "" };
    }
    say("Lecture du fichier…", 0);
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) throw new Error("Fichier introuvable.");
    const blob = await r.blob();
    const mime = blob.type || (kind === "image" ? "image/png" : "video/mp4");
    say("Miniature…", 0.02);
    const thumb = await thumbOf(blob, kind !== "image");
    const buf = new Uint8Array(await blob.arrayBuffer());
    const base = rnd(8), n = Math.max(1, Math.ceil(buf.length / CHUNK));
    const up = await upload(s, n, async i => new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: ivAt(base, i), additionalData: aad(i, n) }, s.key,
      buf.subarray(i * CHUNK, Math.min(buf.length, (i + 1) * CHUNK)))), f => say("Chiffrement…", 0.05 + f * 0.9));
    say("Effacement de l'original…", 0.97);
    const meta = await seal(s.key, { ...info, kind, mime, thumb });
    await call(`/story/vault/${s.id}/commit`, { s, json: { up, kind, size: buf.length, chunk: CHUNK, iv: hex(base), meta, src: from } });
    say("Protégé.", 1);
  }
  async function decrypt(s, item, onp) {
    const r = await call(`/story/vault/${s.id}/item/${item.id}`, { s });
    const total = Number(r.headers.get("Content-Length")) || 0;
    let ct;
    if (r.body && total && onp) {
      ct = new Uint8Array(total); let o = 0; const rd = r.body.getReader();
      for (;;) { const { done, value } = await rd.read(); if (done) break; ct.set(value, o); o += value.length; onp(o / total * 0.8); }
    } else ct = new Uint8Array(await r.arrayBuffer());
    const ch = item.chunk || CHUNK, n = Math.max(1, Math.ceil(item.size / ch)), base = unhex(item.iv), parts = [];
    for (let i = 0, o = 0; i < n; i++) {
      const len = Math.min(ch, item.size - i * ch) + 16;
      try { parts.push(await crypto.subtle.decrypt({ name: "AES-GCM", iv: ivAt(base, i), additionalData: aad(i, n) }, s.key, ct.subarray(o, o + len))); }
      catch { throw new Error("Fichier abîmé ou modifié : impossible de le déchiffrer."); }
      o += len; onp && onp(0.8 + (i + 1) / n * 0.2);
    }
    return parts;
  }

  /* ---------------- styles ---------------- */
  const css = document.createElement("style");
  css.textContent = `
  .vl { position: absolute; top: var(--vl-top, 10px); right: var(--vl-right, 46px); z-index: 2; width: var(--vl-s, 28px); height: var(--vl-s, 28px); display: grid; place-items: center; background: rgba(8,7,6,.82); border: 1px solid var(--line-2); color: var(--muted); opacity: 0; transition: opacity .15s; cursor: pointer; }
  .vl svg { width: 13px; height: 13px; }
  *:hover > .vl { opacity: 1; } .vl:hover { color: var(--amber); border-color: var(--amber); }
  .vq .box { width: min(480px, 94vw); }
  .vq label { display: block; font: 500 10px/1 var(--ui); letter-spacing: .16em; text-transform: uppercase; color: var(--dim); margin: 14px 0 7px; }
  .vq input, .vq select { width: 100%; box-sizing: border-box; height: 38px; padding: 0 12px; background: var(--s2, #15120f); border: 1px solid var(--line-2); color: var(--text); font: 14px var(--ui); outline: none; }
  .vq input:focus, .vq select:focus { border-color: var(--amber); }
  .vq .warn { margin: 16px 0 0; padding: 10px 12px; border-left: 2px solid var(--amber); background: rgba(226,164,71,.06); color: var(--muted); font-size: 12.5px; line-height: 1.5; }
  .vq .err { color: var(--err); font-size: 12.5px; min-height: 18px; margin: 10px 0 0; }
  .vq .bar { height: 3px; background: var(--line-2); margin: 14px 0 0; position: relative; overflow: hidden; visibility: hidden; }
  .vq .bar i { position: absolute; left: 0; top: 0; bottom: 0; width: 0; background: var(--amber); transition: width .2s; }
  .vq .acts { margin-top: 18px; }
  .vlt { position: fixed; inset: 0; z-index: 95; background: #070605; color: var(--text); display: none; flex-direction: column; }
  .vlt.on { display: flex; animation: psfade .2s ease; }
  .vlt-top { display: flex; align-items: center; gap: 14px; height: 58px; padding: 0 22px; border-bottom: 1px solid var(--line-2); flex: none; }
  .vlt-top .t { font: italic 400 24px/1 var(--serif); }
  .vlt-top .sub { color: var(--dim); font: 11px var(--mono); }
  .vlt-top .sp { flex: 1; }
  .vlt-body { flex: 1; overflow: auto; padding: 26px 22px 40px; }
  .vlt-lists { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 14px; }
  .vlt-card { cursor: pointer; border: 1px solid var(--line-2); background: var(--s1); padding: 20px 18px; min-height: 120px; display: flex; flex-direction: column; gap: 8px; transition: border-color .15s, transform .15s; }
  .vlt-card:hover { border-color: var(--amber); transform: translateY(-2px); }
  .vlt-card .ic { color: var(--amber); } .vlt-card .ic svg { width: 22px; height: 22px; }
  .vlt-card b { font: italic 400 22px/1.15 var(--serif); }
  .vlt-card span { color: var(--dim); font: 11px var(--mono); }
  .vlt-card.new { border-style: dashed; color: var(--muted); align-items: center; justify-content: center; }
  .vlt-lock { max-width: 380px; margin: 9vh auto 0; text-align: center; }
  .vlt-lock .ic { color: var(--amber); } .vlt-lock .ic svg { width: 40px; height: 40px; }
  .vlt-lock h3 { font: italic 400 30px/1.2 var(--serif); margin: 14px 0 22px; }
  .vlt-lock input { width: 100%; box-sizing: border-box; height: 42px; padding: 0 14px; background: var(--s1); border: 1px solid var(--line-2); color: var(--text); font: 15px var(--ui); outline: none; text-align: center; }
  .vlt-lock input:focus { border-color: var(--amber); }
  .vlt-lock .err { color: var(--err); font-size: 13px; min-height: 20px; margin: 12px 0; }
  .vlt-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 10px; }
  .vlt-it { position: relative; cursor: pointer; aspect-ratio: 1; background: var(--s1); border: 1px solid var(--line-2); overflow: hidden; }
  .vlt-it img { width: 100%; height: 100%; object-fit: cover; display: block; transition: transform .3s; }
  .vlt-it:hover img { transform: scale(1.04); }
  .vlt-it .k { position: absolute; left: 8px; top: 8px; padding: 3px 7px; background: rgba(8,7,6,.8); font: 500 9.5px/1.2 var(--ui); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); }
  .vlt-it .c { position: absolute; left: 0; right: 0; bottom: 0; padding: 22px 10px 8px; background: linear-gradient(transparent, rgba(0,0,0,.85)); font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .vlt-it .no { display: grid; place-items: center; height: 100%; color: var(--dim); }
  .vlt-empty { color: var(--dim); text-align: center; margin-top: 12vh; line-height: 1.7; }
  .vlt-view { position: absolute; inset: 0; background: #000; display: none; z-index: 2; }
  .vlt-view.on { display: block; }
  .vlt-view .st { position: absolute; inset: 0 0 92px; display: grid; place-items: center; overflow: hidden; }
  .vlt-view .st img, .vlt-view .st video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  .vlt-view .st .ld { position: relative; }
  body.ps-private .topbar { background: linear-gradient(90deg, rgba(76,29,149,.94), rgba(46,16,101,.94) 60%, rgba(30,12,60,.94)); border-bottom: 1px solid #8b5cf6; box-shadow: 0 0 30px rgba(139,92,246,.25); }
  body.ps-private .topbar .eng-btn { border-color: rgba(196,181,253,.35); color: #ddd6fe; }
  body.ps-private .topbar .eng-btn.pv-on { background: #7c3aed; border-color: #a78bfa; color: #fff; }
  body.ps-private .vlt-top { background: linear-gradient(90deg, rgba(76,29,149,.5), transparent); border-bottom-color: #7c3aed; }
  .pv-x { all: unset; cursor: pointer; margin-left: 4px; padding: 0 2px; opacity: .8; font-size: 13px; } .pv-x:hover { opacity: 1; }
  body.ps-private .vlt { top: var(--vlt-top, 0px); }
  body.ps-private .vl, body.ps-private #selBtn, body.ps-private #lbVault, body.ps-private #pVault, body.ps-private .vsel-bar { display: none !important; }
  .vlt-view .ld { color: var(--muted); font: 12px var(--mono); text-align: center; }
  .vlt-view .ld i { display: block; width: 220px; height: 2px; background: var(--line-2); margin: 12px auto 0; position: relative; }
  .vlt-view .ld i b { position: absolute; left: 0; top: 0; bottom: 0; background: var(--amber); }
  .vlt-view .bt { position: absolute; left: 0; right: 0; bottom: 0; height: 92px; display: flex; align-items: center; gap: 16px; padding: 0 22px; background: #070605; border-top: 1px solid var(--line-2); }
  .vlt-view .bt .p { flex: 1; color: var(--muted); font-size: 13px; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; }
  .vlt-view .bt .p b { color: var(--text); font: italic 400 18px var(--serif); display: block; }
  .vlt-arrow { position: absolute; top: 50%; transform: translateY(-50%); z-index: 3; width: 46px; height: 46px; display: grid; place-items: center; background: rgba(8,7,6,.6); border: 1px solid var(--line-2); color: var(--text); cursor: pointer; font-size: 22px; margin-top: -46px; }
  .vlt-arrow:hover { border-color: var(--amber); }
  .vlt-arrow.l { left: 16px; } .vlt-arrow.r { right: 16px; }
  .vsel > * { cursor: pointer; }
  .vsel .del, .vsel .vl { display: none !important; }
  .vsel > *::after { content: ""; position: absolute; top: 10px; left: 10px; z-index: 3; width: 20px; height: 20px; border: 1.5px solid rgba(255,255,255,.7); border-radius: 50%; background: rgba(8,7,6,.45); }
  .vsel > .vpick { outline: 2px solid var(--amber); outline-offset: -2px; }
  .vsel > .vpick::after { content: "✓"; display: grid; place-items: center; background: var(--amber); border-color: var(--amber); color: #120e08; font: 700 12px/1 var(--ui); }
  .vsel-bar { position: fixed; left: 50%; bottom: 22px; transform: translate(-50%, 140%); z-index: 90; display: flex; align-items: center; gap: 8px; padding: 10px 12px 10px 18px; background: var(--s1); border: 1px solid var(--line-2); border-top: 2px solid var(--amber); box-shadow: 0 24px 60px rgba(0,0,0,.6); transition: transform .25s ease; }
  .vsel-bar.on { transform: translate(-50%, 0); }
  .vsel-bar .n { font: 12px var(--mono); color: var(--text); margin-right: 10px; min-width: 120px; }
  .vsel-bar .btn svg { width: 12px; height: 12px; vertical-align: -1px; margin-right: 6px; }`;
  document.head.appendChild(css);
  const LOCK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="4.5" y="10.5" width="15" height="10" rx="1.5"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/></svg>';

  /* ---------------- "put in a private playlist" dialog ---------------- */
  // src: {type: "media", kind: "image"|"video", item} or {type: "film", project}. Resolves true once done.
  async function add(src) {
    const srcs = (Array.isArray(src) ? src : [src]).filter(Boolean);
    if (!srcs.length) return false;
    let all = [], ndone = 0;
    try { all = await lists(); } catch {}
    return new Promise(resolve => {
      const m = document.createElement("div"); m.className = "ps-modal vq";
      const one = srcs[0], nv = srcs.filter(x => x.kind === "video").length, nf = srcs.filter(x => x.type === "film").length;
      const what = srcs.length > 1 ? (nf === srcs.length ? `ces ${srcs.length} films sont chiffrés` : nv === srcs.length ? `ces ${srcs.length} vidéos sont chiffrées` : nv || nf ? `ces ${srcs.length} éléments sont chiffrés` : `ces ${srcs.length} images sont chiffrées`)
        : (one.type === "film" ? "ce film est chiffré" : one.kind === "video" ? "cette vidéo est chiffrée" : "cette image est chiffrée");
      m.innerHTML = `<div class="box"><h4>Mettre en privé</h4>
        <p style="margin:0">Choisis une playlist privée : ${what} dedans et ne s'ouvrent plus qu'avec son mot de passe.</p>
        <label>Playlist</label><select data-k="list"></select>
        <div data-k="newf"><label>Nom de la playlist</label><input data-k="name" maxlength="80" placeholder="Playlist privée">
          <label>Mot de passe</label><input data-k="pw1" type="password" autocomplete="new-password">
          <label>Confirme le mot de passe</label><input data-k="pw2" type="password" autocomplete="new-password"></div>
        <div data-k="oldf"><label>Mot de passe de la playlist</label><input data-k="pw" type="password" autocomplete="current-password"></div>
        ${nf ? '<div class="warn" style="border-left-color:#8b5cf6">Un film pas encore monté est caché du mode normal tout de suite : tu le continues en mode privé, et il est chiffré automatiquement dès qu’il est monté.</div>' : ""}<div class="warn">${srcs.length > 1 ? "Les originaux sont effacés" : "L'original est effacé"} du disque (pas de Corbeille). Sans le mot de passe, personne ne peut le récupérer, pas même toi : il n'y a pas de récupération possible.</div>
        <div class="bar"><i></i></div><div class="err"></div>
        <div class="acts"><button class="btn ghost" data-v="0">Annuler</button><button class="btn primary" data-v="1">Chiffrer</button></div></div>`;
      const q = k => m.querySelector(`[data-k="${k}"]`);
      const sel = q("list");
      sel.innerHTML = all.map(v => `<option value="${esc(v.id)}">${esc(v.name)}</option>`).join("") + '<option value="__new">+ Nouvelle playlist privée…</option>';
      if (window.psVaultLast && all.some(v => v.id === window.psVaultLast)) sel.value = window.psVaultLast;
      const sync = () => {
        const nw = sel.value === "__new", s = SESS.get(sel.value);
        q("newf").hidden = !nw; q("oldf").hidden = nw || !!s;
        (nw ? q("name") : s ? null : q("pw"))?.focus();
      };
      sel.onchange = sync;
      let busy = false;
      const err = t => { m.querySelector(".err").textContent = t || ""; };
      const say = (t, f) => { m.querySelector(".err").style.color = "var(--muted)"; err(t); const b = m.querySelector(".bar"); b.style.visibility = "visible"; b.firstChild.style.width = Math.round(f * 100) + "%"; };
      const done = v => { if (busy) return; m.remove(); document.removeEventListener("keydown", key, true); resolve(v || ndone > 0); };
      const go = async () => {
        if (busy) return;
        m.querySelector(".err").style.color = ""; err("");
        let s;
        busy = true; m.querySelectorAll("button, input, select").forEach(x => x.disabled = true);
        try {
          if (sel.value === "__new") {
            const a = q("pw1").value, b = q("pw2").value;
            if (a.length < 4) throw new Error("Mot de passe trop court (4 caractères minimum).");
            if (a !== b) throw new Error("Les deux mots de passe ne sont pas identiques.");
            say("Création de la playlist…", 0);
            s = await create(q("name").value.trim() || "Playlist privée", a);
          } else {
            s = SESS.get(sel.value);
            if (!s) { if (!q("pw").value) throw new Error("Entre le mot de passe."); say("Vérification du mot de passe…", 0); s = await unlock(sel.value, q("pw").value); }
          }
          window.psVaultLast = s.id;
          if (![...sel.options].some(o => o.value === s.id)) sel.insertAdjacentHTML("afterbegin", `<option value="${esc(s.id)}">${esc(s.name)}</option>`);
          sel.value = s.id; sync();                       // if one fails, a new try goes on in this playlist
          while (ndone < srcs.length) {
            const pre = srcs.length > 1 ? `${ndone + 1} / ${srcs.length} · ` : "";
            await encryptInto(s, srcs[ndone], (t, f) => say(pre + t, (ndone + f) / srcs.length));
            ndone++;
          }
          busy = false; done(true);
          psToastV(srcs.length > 1 ? `${srcs.length} éléments ajoutés à « ${s.name} ». Les originaux sont effacés.` : `Ajouté à « ${s.name} ». L'original est effacé.`);
        } catch (e) {
          busy = false; m.querySelectorAll("button, input, select").forEach(x => x.disabled = false);
          m.querySelector(".bar").style.visibility = "hidden"; m.querySelector(".err").style.color = ""; err(e.message || String(e));
        }
      };
      const key = e => { if (e.key === "Escape") { e.stopPropagation(); done(false); } if (e.key === "Enter") { e.preventDefault(); go(); } };
      m.addEventListener("click", e => { const b = e.target.closest("[data-v]"); if (b) b.dataset.v === "1" ? go() : done(false); else if (e.target === m) done(false); });
      document.addEventListener("keydown", key, true);
      document.body.appendChild(m);
      sync();
    });
  }
  function psToastV(t) {
    const d = document.createElement("div");
    d.style.cssText = "position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:120;background:var(--s1);border:1px solid var(--line-2);border-left:2px solid var(--amber);padding:12px 18px;font-size:13px;color:var(--text);box-shadow:0 20px 50px rgba(0,0,0,.5)";
    d.textContent = t; document.body.appendChild(d); setTimeout(() => d.remove(), 3800);
  }

  /* ---------------- the "Privé" window ---------------- */
  const V = document.createElement("div"); V.className = "vlt";
  V.innerHTML = `<div class="vlt-top"><span class="t">Privé</span><span class="sub"></span><span class="sp"></span><span data-k="acts" style="display:flex;gap:8px"></span>
    <button class="btn ghost" data-a="close">Fermer</button></div><div class="vlt-body"></div>
    <div class="vlt-view"><div class="st"></div><button class="vlt-arrow l" data-a="prev">‹</button><button class="vlt-arrow r" data-a="next">›</button>
    <div class="bt"><div class="p"></div><button class="btn ghost" data-a="back">Retour</button><span data-k="reuse" style="display:flex;gap:8px"></span><button class="btn ghost" data-a="restore">Remettre dans la galerie</button><button class="btn ghost danger" data-a="del">Supprimer</button></div></div>`;
  const body = V.querySelector(".vlt-body"), sub = V.querySelector(".sub"), acts = V.querySelector('[data-k="acts"]'), view = V.querySelector(".vlt-view");
  let CUR = null, ITEMS = [], IDX = -1, URLS = [], viewTok = 0;
  const btnEl = (t, cls, fn) => { const b = document.createElement("button"); b.className = "btn " + (cls || "ghost"); b.textContent = t; b.onclick = fn; return b; };
  const freeUrls = () => { URLS.forEach(u => URL.revokeObjectURL(u)); URLS = []; };

  async function home() {
    CUR = null; ITEMS = []; closeView(); acts.innerHTML = ""; sub.textContent = "";
    body.innerHTML = '<div class="vlt-empty">…</div>';
    let all = [];
    try { all = await lists(); } catch (e) { body.innerHTML = `<div class="vlt-empty">${esc(e.message)}</div>`; return; }
    sub.textContent = all.length ? `${all.length} playlist${all.length > 1 ? "s" : ""} chiffrée${all.length > 1 ? "s" : ""}` : "";
    const g = document.createElement("div"); g.className = "vlt-lists";
    all.forEach(v => {
      const c = document.createElement("div"); c.className = "vlt-card";
      c.innerHTML = `<span class="ic">${LOCK}</span><b></b><span></span>`;
      c.querySelector("b").textContent = v.name;
      c.querySelector("span:last-child").textContent = "Protégée par mot de passe";
      c.onclick = () => askPw(v);
      g.appendChild(c);
    });
    const n = document.createElement("div"); n.className = "vlt-card new"; n.innerHTML = "<b>+ Nouvelle playlist</b><span>Protégée par un mot de passe</span>";
    n.onclick = newList; g.appendChild(n);
    body.innerHTML = "";
    if (!all.length) body.insertAdjacentHTML("beforeend", '<div class="vlt-empty" style="margin:0 0 26px;text-align:left">Aucune playlist privée. Crée-en une, puis utilise le cadenas sur une image, une vidéo ou un film pour l\'y mettre.</div>');
    body.appendChild(g);
  }
  function lockScreen(title, fields, okText, run) {
    acts.innerHTML = ""; acts.append(btnEl("← Playlists", "ghost", home));
    body.innerHTML = `<div class="vlt-lock"><span class="ic">${LOCK}</span><h3></h3>${fields}<div class="err"></div><button class="btn primary" style="width:100%"></button></div>`;
    body.querySelector("h3").textContent = title; body.querySelector(".btn.primary").textContent = okText;
    const er = body.querySelector(".err"), ok = body.querySelector(".btn.primary"), ins = [...body.querySelectorAll("input")];
    const go = async () => { er.textContent = ""; ok.disabled = true; ins.forEach(i => i.disabled = true); er.style.color = "var(--muted)"; er.textContent = "…";
      try { await run(ins.map(i => i.value)); } catch (e) { er.style.color = ""; er.textContent = e.message || String(e); ok.disabled = false; ins.forEach(i => i.disabled = false); ins[ins.length - 1].focus(); ins[ins.length - 1].select(); } };
    ok.onclick = go; ins.forEach(i => i.addEventListener("keydown", e => { if (e.key === "Enter") go(); }));
    ins[0].focus();
  }
  function askPw(v) {
    sub.textContent = "";
    lockScreen(v.name, '<input type="password" placeholder="Mot de passe" autocomplete="current-password">', "Ouvrir", async ([pw]) => open(await unlock(v.id, pw)));
  }
  function newList() {
    lockScreen("Nouvelle playlist privée", '<input placeholder="Nom de la playlist" maxlength="80" style="margin-bottom:10px"><input type="password" placeholder="Mot de passe" autocomplete="new-password" style="margin-bottom:10px"><input type="password" placeholder="Confirme le mot de passe" autocomplete="new-password"><p style="color:var(--dim);font-size:12px;line-height:1.5;margin:14px 0 0">Ce mot de passe ne peut pas être récupéré. Si tu l\'oublies, le contenu de la playlist est perdu.</p>', "Créer",
      async ([name, a, b]) => {
        if (a.length < 4) throw new Error("Mot de passe trop court (4 caractères minimum).");
        if (a !== b) throw new Error("Les deux mots de passe ne sont pas identiques.");
        open(await create(name.trim() || "Playlist privée", a));
      });
  }
  async function open(s) {
    CUR = s; enterPrivate(s);
    const j = await (await call(`/story/vault/${s.id}/open`, { s, json: {} })).json();
    s.name = j.name;
    ITEMS = [];
    for (const it of j.items) { try { ITEMS.push({ ...it, m: await unseal(s.key, it.meta) }); } catch { ITEMS.push({ ...it, m: { kind: it.kind, prompt: "(illisible)" } }); } }
    grid();
  }
  function grid() {
    const s = CUR; if (!s) return home();
    acts.innerHTML = "";
    if (ITEMS.length && window.psPanorama) acts.append(btnEl("Panorama", "ghost", panorama));
    acts.append(btnEl("Renommer", "ghost", rename), btnEl("Supprimer la playlist", "ghost danger", dropList), btnEl("Verrouiller", "primary", () => { leavePrivate(); home(); }));
    sub.textContent = `${s.name} · ${ITEMS.length} élément${ITEMS.length > 1 ? "s" : ""} · ${size(ITEMS.reduce((a, i) => a + (i.size || 0), 0))}`;
    body.innerHTML = "";
    if (!ITEMS.length) { body.innerHTML = '<div class="vlt-empty">Cette playlist est vide.<br>Utilise le cadenas sur une image, une vidéo ou un film pour l\'y ajouter.</div>'; return; }
    const g = document.createElement("div"); g.className = "vlt-grid";
    ITEMS.forEach((it, k) => {
      const c = document.createElement("div"); c.className = "vlt-it";
      c.innerHTML = (it.m.thumb ? '<img alt="">' : `<div class="no">${LOCK}</div>`) + '<span class="k"></span><div class="c"></div>';
      if (it.m.thumb) c.querySelector("img").src = it.m.thumb;
      c.querySelector(".k").textContent = { image: "Image", video: "Vidéo", film: "Film" }[it.kind] || it.kind;
      c.querySelector(".c").textContent = it.m.title || it.m.prompt || "";
      c.onclick = () => show(k);
      g.appendChild(c);
    });
    body.appendChild(g);
  }
  async function show(k) {
    if (!ITEMS.length) return closeView();
    IDX = (k + ITEMS.length) % ITEMS.length;
    const it = ITEMS[IDX], s = CUR, tok = ++viewTok;
    view.classList.add("on");
    const st = view.querySelector(".st");
    st.querySelectorAll("video").forEach(v => v.pause());
    st.innerHTML = `<div class="ld">Déchiffrement… ${size(it.size)}<i><b style="width:0"></b></i></div>`;
    const p = view.querySelector(".p"); p.innerHTML = "<b></b><span></span>";
    p.querySelector("b").textContent = it.m.title || ({ image: "Image", video: "Vidéo", film: "Film" }[it.kind]);
    p.querySelector("span").textContent = it.m.prompt || "";
    const ru = view.querySelector('[data-k="reuse"]'); ru.innerHTML = "";
    if (it.kind === "image") ru.append(btnEl("Retoucher", "primary", () => reuse(it, "edit", "index.html")), btnEl("Animer en vidéo", "ghost", () => reuse(it, "start", "video.html")), btnEl("Réutiliser le prompt", "ghost", () => reuse(it, "prompt", "index.html")));
    else if (it.kind === "video" && it.m.prompt) ru.append(btnEl("Réutiliser le prompt", "primary", () => reuse(it, "prompt", "video.html")));
    try {
      const parts = await decrypt(s, it, f => { if (tok === viewTok) { const b = st.querySelector(".ld b"); if (b) b.style.width = Math.round(f * 100) + "%"; } });
      if (tok !== viewTok) return;
      freeUrls();
      const u = URL.createObjectURL(new Blob(parts, { type: it.m.mime || (it.kind === "image" ? "image/png" : "video/mp4") })); URLS.push(u);
      st.innerHTML = "";
      if (it.kind === "image") { const i = document.createElement("img"); i.src = u; st.appendChild(i); }
      else { const v = document.createElement("video"); v.src = u; v.controls = true; v.autoplay = true; v.playsInline = true; st.appendChild(v); }
    } catch (e) { if (tok === viewTok) st.innerHTML = `<div class="ld" style="color:var(--err)">${esc(e.message)}</div>`; }
  }
  function closeView() { viewTok++; view.classList.remove("on"); view.querySelector(".st").innerHTML = ""; freeUrls(); IDX = -1; }
  /* panorama of the playlist: thumbnails on the wall, each piece decrypted only when it is shown */
  const PCACHE = new Map();             // item id -> blob url (the last few only)
  async function privatePanorama() {
    const s = SESS.get(PM.id); if (!s) return;
    const j = await (await call(`/story/vault/${s.id}/open`, { s, json: {} })).json();
    const list = [];
    for (const it of j.items) { try { list.push({ ...it, m: await unseal(s.key, it.meta) }); } catch {} }
    return panorama(s, list);
  }
  async function panorama(s0, l0) {
    const s = s0 && s0.key ? s0 : CUR, list = (l0 || ITEMS).slice();
    const items = list.map(it => ({ kind: it.kind === "image" ? "image" : "video", prompt: it.m.title || it.m.prompt || "", thumb: it.m.thumb || "", w: it.m.w, h: it.m.h, t: it.t, _it: it }));
    await Promise.all(items.filter(x => x.thumb).map(x => new Promise(ok => { const i = new Image(); i.onload = () => { x.w = i.naturalWidth; x.h = i.naturalHeight; ok(); }; i.onerror = ok; i.src = x.thumb; })));
    const pend = new Map();
    window.psPanorama({
      title: s.name, items,
      load: x => {
        const id = x._it.id;
        if (PCACHE.has(id)) { const u = PCACHE.get(id); PCACHE.delete(id); PCACHE.set(id, u); return Promise.resolve(u); }
        if (pend.has(id)) return pend.get(id);
        const p = decrypt(s, x._it).then(parts => {
          pend.delete(id);
          const u = URL.createObjectURL(new Blob(parts, { type: x._it.m.mime || (x.kind === "image" ? "image/png" : "video/mp4") }));
          PCACHE.set(id, u);
          while (PCACHE.size > 4) { const [k, old] = PCACHE.entries().next().value; PCACHE.delete(k); setTimeout(() => URL.revokeObjectURL(old), 3000); }
          return u;
        }, e => { pend.delete(id); throw e; });
        pend.set(id, p); return p;
      },
      onClose: () => { PCACHE.forEach(u => URL.revokeObjectURL(u)); PCACHE.clear(); }
    });
  }
  async function restore() {
    const it = ITEMS[IDX], s = CUR; if (!it) return;
    if (!await psConfirm("Remettre dans la galerie ?", "Le fichier est déchiffré et remis dans ta bibliothèque normale, sans mot de passe. Il quitte cette playlist." + (it.kind === "film" ? " Le film revient en tant que vidéo." : ""), "Remettre")) return;
    const st = view.querySelector(".st");
    try {
      const parts = await decrypt(s, it);
      st.innerHTML = '<div class="ld">Remise dans la galerie…</div>';
      const blob = new Blob(parts), n = Math.max(1, Math.ceil(blob.size / CHUNK));
      const up = await upload(s, n, async i => new Uint8Array(await blob.slice(i * CHUNK, (i + 1) * CHUNK).arrayBuffer()));
      await call(`/story/vault/${s.id}/item/${it.id}/restore`, { s, json: { up, kind: it.kind === "image" ? "image" : "video", filename: it.m.filename || "", info: it.m } });
      ITEMS.splice(IDX, 1); psToastV("Remis dans la galerie.");
      closeView(); grid();
    } catch (e) { st.innerHTML = `<div class="ld" style="color:var(--err)">${esc(e.message)}</div>`; }
  }
  async function delItem() {
    const it = ITEMS[IDX], s = CUR; if (!it) return;
    if (!await psConfirm("Supprimer définitivement ?", "Le fichier chiffré est effacé du disque. Il n'y a pas de Corbeille : c'est irréversible.", "Supprimer", true)) return;
    try { await call(`/story/vault/${s.id}/item/${it.id}/delete`, { s, json: {} }); ITEMS.splice(IDX, 1); changed(); if (PM) NEED_RELOAD = true; closeView(); grid(); }
    catch (e) { psToastV(e.message); }
  }
  async function rename() {
    const s = CUR;
    lockScreen("Renommer la playlist", `<input maxlength="80" value="${esc(s.name)}">`, "Renommer", async ([name]) => {
      await call(`/story/vault/${s.id}/rename`, { s, json: { name } }); s.name = name.trim() || s.name; grid();
    });
    acts.innerHTML = ""; acts.append(btnEl("← Retour", "ghost", grid));
  }
  async function dropList() {
    const s = CUR;
    if (!await psConfirm(`Supprimer « ${s.name} » ?`, `La playlist et ses ${ITEMS.length} élément${ITEMS.length > 1 ? "s" : ""} chiffré${ITEMS.length > 1 ? "s" : ""} sont effacés du disque. C'est irréversible.`, "Tout supprimer", true)) return;
    try { await call(`/story/vault/${s.id}/delete`, { s, json: {} }); SESS.delete(s.id); home(); } catch (e) { psToastV(e.message); }
  }
  function openWin() {
    const tb = document.querySelector(".topbar"); V.style.setProperty("--vlt-top", (PM && tb ? tb.getBoundingClientRect().bottom : 0) + "px");
    V.classList.add("on"); document.body.style.overflow = "hidden";
    const s = PM && SESS.get(PM.id);
    if (s) open(s).catch(() => home()); else { SESS.clear(); home(); }
  }
  function closeWin() {
    if (NEED_RELOAD) { NEED_RELOAD = false; location.reload(); return; }
    PCACHE.forEach(u => URL.revokeObjectURL(u)); PCACHE.clear(); closeView(); if (!PM) SESS.clear(); CUR = null; ITEMS = []; body.innerHTML = ""; V.classList.remove("on"); document.body.style.overflow = ""; }
  V.addEventListener("click", e => {
    const a = e.target.closest("[data-a]"); if (!a) return;
    ({ close: closeWin, back: closeView, prev: () => show(IDX - 1), next: () => show(IDX + 1), restore, del: delItem })[a.dataset.a]?.();
  });
  document.addEventListener("keydown", e => {
    if (!V.classList.contains("on") || document.querySelector(".ps-modal") || document.querySelector(".pano.on")) return;
    if (view.classList.contains("on")) {
      if (e.key === "Escape") { e.stopPropagation(); closeView(); }
      else if (e.key === "ArrowLeft" && e.target.tagName !== "VIDEO") show(IDX - 1);
      else if (e.key === "ArrowRight" && e.target.tagName !== "VIDEO") show(IDX + 1);
    } else if (e.key === "Escape") { e.stopPropagation(); closeWin(); }
  }, true);
  // leaving the page or hiding the window forgets the keys
  addEventListener("pagehide", () => { SESS.clear(); freeUrls(); });

  /* ---------------- private mode: one unlocked playlist for this window, across its pages ----------------
     Kept in sessionStorage (gone when the window closes), forgotten after IDLE without activity or on "Verrouiller".
     While it is on, pictures, videos and films made in any page go straight into the playlist. */
  const IDLE = 20 * 60 * 1000;
  let PM = null;
  try { PM = JSON.parse(sessionStorage.getItem("ps_private") || "null"); } catch { PM = null; }
  if (PM && Date.now() - (Number(sessionStorage.getItem("ps_private_last")) || 0) > IDLE) { PM = null; sessionStorage.removeItem("ps_private"); }
  const PM_READY = PM ? crypto.subtle.importKey("raw", unhex(PM.raw), "AES-GCM", false, ["encrypt", "decrypt"])
    .then(key => { SESS.set(PM.id, { id: PM.id, name: PM.name, key, raw: PM.raw, auth: PM.auth, last: Date.now() }); }) : Promise.resolve();
  let NEED_RELOAD = false;           // the page shows the open library: reload it once the private mode is on / off
  function enterPrivate(s) {
    const was = PM && PM.id;
    PM = { id: s.id, name: s.name, raw: s.raw, auth: s.auth };
    sessionStorage.setItem("ps_private", JSON.stringify(PM)); touch(true);
    if (was !== s.id) NEED_RELOAD = true;
    paintPrivate();
  }
  function leavePrivate() {
    if (PM) SESS.delete(PM.id);
    const was = !!PM;
    PM = null; sessionStorage.removeItem("ps_private"); sessionStorage.removeItem("ps_reuse");
    nativeFetch("/story/vault-inputs/wipe", { method: "POST" }).catch(() => {});
    LISTC = null; dropBlobs();
    paintPrivate();
    if (was && !V.classList.contains("on")) location.reload(); else if (was) NEED_RELOAD = true;
  }
  /* the pages ask for /view?subfolder=__vault__&filename=vault_<id>.<ext> (or vthumb_<id>.jpg) like for any file;
     here, each such address is swapped for a copy decrypted in memory, when the element comes near the screen */
  const BLOBS = new Map();          // item id -> {url, size}; most recent last
  let blobBytes = 0;
  const BLOB_MAX = 700 * 1024 * 1024, PENDING = new Map();
  function dropBlobs() { BLOBS.forEach(b => URL.revokeObjectURL(b.url)); BLOBS.clear(); blobBytes = 0; }
  const isVault = u => typeof u === "string" && u.includes("subfolder=__vault__");
  function vaultName(u) { try { return new URL(u, location.href).searchParams.get("filename") || ""; } catch { return ""; } }
  async function blobFor(name) {
    const m = name.match(/^(vault|vthumb)_([0-9a-f]{6,64})/); if (!m || !PM) throw new Error("vault");
    const list = await privList(), x = list.find(e => e.it.id === m[2]);
    if (!x) throw new Error("absent");
    if (m[1] === "vthumb") return x.m.thumb || "";
    const id = x.it.id;
    if (BLOBS.has(id)) { const b = BLOBS.get(id); BLOBS.delete(id); BLOBS.set(id, b); return b.url; }
    if (PENDING.has(id)) return PENDING.get(id);
    const p = decrypt(SESS.get(PM.id), x.it).then(parts => {
      PENDING.delete(id);
      const blob = new Blob(parts, { type: x.m.mime || "application/octet-stream" });
      const b = { url: URL.createObjectURL(blob), size: blob.size, blob };
      BLOBS.set(id, b); blobBytes += b.size;
      while (blobBytes > BLOB_MAX && BLOBS.size > 1) { const [k, old] = BLOBS.entries().next().value; BLOBS.delete(k); blobBytes -= old.size; setTimeout(() => URL.revokeObjectURL(old.url), 5000); }
      return b.url;
    }, e => { PENDING.delete(id); throw e; });
    PENDING.set(id, p); return p;
  }
  async function swap(el) {
    if (!PM) return;
    for (const attr of ["src", "poster", "href"]) {
      const v = el.getAttribute(attr);
      if (isVault(v)) { const frag = v.includes("#") ? v.slice(v.indexOf("#")) : ""; el.removeAttribute(attr); try { el.setAttribute(attr, (await blobFor(vaultName(v))) + (attr === "src" && el.tagName === "VIDEO" ? frag : "")); } catch { el.setAttribute(attr, v.replace("__vault__", "__vault_err__")); } }
    }
    const bg = el.style && el.style.backgroundImage;
    if (isVault(bg)) { const u = bg.match(/url\("?([^")]+)"?\)/); if (u) { el.style.backgroundImage = "none"; try { el.style.backgroundImage = `url("${await blobFor(vaultName(u[1]))}")`; } catch {} } }
  }
  const near = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { near.unobserve(e.target); swap(e.target); } }), { rootMargin: "800px" });
  function scan(root) {
    if (!PM || !root.querySelectorAll) return;
    const els = [root, ...root.querySelectorAll("img, video, source, a, [style*='__vault__']")];
    els.forEach(el => {
      if (!el.getAttribute) return;
      const hit = ["src", "poster", "href"].some(a => isVault(el.getAttribute(a))) || isVault(el.style && el.style.backgroundImage);
      if (!hit) return;
      if (el.tagName === "A" || el.closest(".pano, .lb, .vlt, #screen, .screen")) swap(el); else near.observe(el);
    });
  }
  new MutationObserver(ms => { if (!PM) return; ms.forEach(m => { if (m.type === "attributes") scan(m.target); else m.addedNodes.forEach(n => n.nodeType === 1 && scan(n)); }); })
    .observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ["src", "poster", "href", "style"] });
  // the playlist, decrypted, shaped like the open library
  let LISTC = null, LISTT = 0;
  const EXT = { "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov" };
  async function privList() {
    await PM_READY;
    if (LISTC && Date.now() - LISTT < 3000) return LISTC;
    const s = SESS.get(PM.id);
    const j = await (await call(`/story/vault/${s.id}/open`, { s, json: {} })).json();
    const out = [];
    for (const it of j.items) { try { out.push({ it, m: await unseal(s.key, it.meta) }); } catch {} }
    LISTC = out; LISTT = Date.now();
    return out;
  }
  function changed() { LISTC = null; }
  const asMedia = ({ it, m }) => {
    const x = {};
    ["prompt", "w", "h", "seconds", "wh", "gpu_wh", "eur", "edit", "engine", "duration"].forEach(k => { if (m[k] !== undefined) x[k] = m[k]; });
    return { ...x, filename: `vault_${it.id}.${EXT[m.mime] || (it.kind === "image" ? "png" : "mp4")}`, subfolder: "__vault__", type: "output", t: m.t || it.t };
  };
  const jsonResp = (o, status) => new Response(JSON.stringify(o), { status: status || 200, headers: { "Content-Type": "application/json" } });
  const vaultIdOf = name => ((name || "").match(/^vault_([0-9a-f]{6,64})/) || [])[1];
  async function dropItem(id) {
    const s = SESS.get(PM.id);
    await call(`/story/vault/${s.id}/item/${id}/delete`, { s, json: {} }); changed();
  }
  let lastTouch = 0;
  function touch(force) { const n = Date.now(); if (force || n - lastTouch > 5000) { lastTouch = n; sessionStorage.setItem("ps_private_last", n); } }
  ["pointerdown", "keydown", "wheel"].forEach(ev => addEventListener(ev, () => PM && touch(), { passive: true, capture: true }));
  setInterval(() => {
    if (PM && Date.now() - (Number(sessionStorage.getItem("ps_private_last")) || 0) > IDLE) { leavePrivate(); if (V.classList.contains("on")) closeWin(); psToastV("Mode privé verrouillé après 20 minutes sans activité."); }
  }, 15000);
  function paintPrivate() {
    placeBtn();
    document.body.classList.toggle("ps-private", !!PM);
    const tb = document.querySelector(".topbar"); V.style.setProperty("--vlt-top", (PM && tb ? tb.getBoundingClientRect().bottom : 0) + "px");
    vbtn.classList.toggle("pv-on", !!PM);
    vbtn.title = PM ? "Mode privé : ce que tu génères va directement dans cette playlist" : "Privé : tes playlists chiffrées, protégées par mot de passe";
    vbtn.querySelector("span").textContent = PM ? "Privé · " + PM.name : "Privé";
    const x = vbtn.querySelector(".pv-x"); if (x) x.remove();
    if (PM) { const b = document.createElement("span"); b.className = "pv-x"; b.title = "Quitter le mode privé (verrouiller)"; b.textContent = "✕";
      b.onclick = e => { e.stopPropagation(); leavePrivate(); if (V.classList.contains("on")) home(); psToastV("Mode privé verrouillé."); }; vbtn.appendChild(b); }
  }
  // what the pages send while the private mode is on
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async function (input, init) {
    if (!PM || typeof input !== "string") return nativeFetch(input, init);
    let url = input;
    const method = ((init && init.method) || "GET").toUpperCase();
    if (url.startsWith("/view?") && isVault(url)) {
      try { const u = await blobFor(vaultName(url)); return nativeFetch(u); } catch { return new Response("", { status: 404 }); }
    }
    // the libraries of the pages show the playlist only
    let mm = url.match(/^\/story\/media\/(image|video)(\?.*)?$/);
    if (mm && method === "GET") {
      const items = (await privList()).filter(x => x.it.kind === mm[1]).map(asMedia).sort((a, b) => (b.t || 0) - (a.t || 0));
      const sum = k => items.reduce((a, i) => a + (i[k] || 0), 0);
      return jsonResp({ items, total: { count: items.length, seconds: sum("seconds"), wh: sum("wh"), eur: sum("eur") } });
    }
    mm = url.match(/^\/story\/media\/(image|video)\/delete$/);
    if (mm && init && typeof init.body === "string") {
      const id = vaultIdOf(JSON.parse(init.body).filename);
      if (id) { await dropItem(id); return jsonResp({ ok: true, recycled: 0 }); }
    }
    mm = url.match(/^\/story\/film\/vault_([0-9a-f]+)\/delete$/);
    if (mm) { await dropItem(mm[1]); return jsonResp({ ok: true }); }
    if (/^\/story\/project\/vault_/.test(url)) return jsonResp({ error: "Film privé terminé : ouvre-le depuis Privé." }, 404);
    if (url === "/story/vision/suggest" && init && typeof init.body === "string") {
      const j = JSON.parse(init.body);
      if (j.subfolder === "__vault__") {          // the model needs the picture on disk: a copy in the input folder, wiped on lock
        const blob = await (await window.fetch(`/view?filename=${encodeURIComponent(j.filename)}&subfolder=__vault__&type=output`)).blob();
        const fd = new FormData(); fd.append("image", blob, "ps_private_" + Date.now() + ".png"); fd.append("overwrite", "true");
        const u = await (await window.fetch("/upload/image", { method: "POST", body: fd })).json();
        init = { ...init, body: JSON.stringify({ ...j, filename: "", subfolder: "", input: u.subfolder ? u.subfolder + "/" + u.name : u.name }) };
      }
    }
    if (/^\/story\/projects(\?|$)/.test(url) && method === "GET") {
      const r = await nativeFetch(url + (url.includes("?") ? "&" : "?") + "private=" + encodeURIComponent(PM.id), init);
      const live = r.ok ? await r.json() : [];
      const done = (await privList()).filter(x => x.it.kind === "film").map(({ it, m }) => ({
        id: "vault_" + it.id, title: m.title || "Sans titre", genre: m.genre || "", synopsis: m.prompt || "", updated: m.t || it.t,
        poster: m.thumb ? { name: `__vault__/vthumb_${it.id}.jpg [output]`, type: "output" } : null, stats: null, quality: null,
        scenes: 0, done: 0, film: true, private: true }));
      return jsonResp([...live, ...done].sort((a, b) => (b.updated || 0) - (a.updated || 0)));
    }
    if (url === "/story/job" && init && typeof init.body === "string") {
      try {
        const j = JSON.parse(init.body);
        if (j.type === "image" || j.type === "video") { j.meta = { ...(j.meta || {}), private: PM.id }; init = { ...init, body: JSON.stringify(j) }; }
      } catch {}
    }
    if (/^\/story\/project\/[A-Za-z0-9_-]+$/.test(url) && init && init.method !== "GET" && typeof init.body === "string") {
      try {      // a film created in private mode stays in it
        const j = JSON.parse(init.body);
        if (j && j.id && !j.written && !(j.scenes || []).length && !j.private) { j.private = PM.id; init = { ...init, body: JSON.stringify(j) }; }
      } catch {}
    }
    const r = await nativeFetch(url, init);
    if (url === "/upload/image" && r.ok) r.clone().json().then(j => { if (j && j.name) nativeFetch("/story/vault-inputs/add", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: j.subfolder ? j.subfolder + "/" + j.name : j.name }) }); }).catch(() => {});
    return r;
  };
  // results of the private mode: encrypted into the playlist as soon as they are done
  let sweeping = false;
  async function sweep() {
    if (!PM || sweeping) return;
    const s = SESS.get(PM.id); if (!s) return;
    sweeping = true;
    try {
      const pend = await (await call(`/story/vault/${s.id}/pending`, { s })).json();
      for (const x of pend) {
        await encryptInto(s, { type: "pending", id: x.id, kind: x.kind, item: x.item }, () => {});
        psToastV(`${x.kind === "video" ? "Vidéo" : "Image"} rangée dans « ${s.name} ».`); refreshGrid();
      }
      const films = await (await nativeFetch("/story/projects?private=" + encodeURIComponent(s.id), { cache: "no-store" })).json();
      for (const f of films.filter(f => f.private && f.film)) {
        await encryptInto(s, { type: "film", project: { id: f.id } }, () => {});
        psToastV(`Film « ${f.title || "Sans titre"} » rangé dans « ${s.name} ».`); refreshGrid();
        if (location.hash === "#/p/" + f.id) location.hash = "#/films";
      }
    } catch {} finally { sweeping = false; }
  }
  addEventListener("hashchange", e => {
    const m = location.hash.match(/^#\/p\/vault_([0-9a-f]+)/);
    if (!m) return;
    e.stopImmediatePropagation();
    history.replaceState(null, "", e.oldURL && !/#\/p\/vault_/.test(e.oldURL) ? e.oldURL : location.pathname + "#/films");
    openItem(m[1]);
  });
  function reloadLists() {
    // the page's own loaders, when they exist
    try { if (typeof window.loadLibrary === "function") window.loadLibrary(); } catch {}
    try { if (typeof window.renderHome === "function" && /^#\/?$/.test(location.hash || "#/")) window.renderHome(); } catch {}
    try { if (typeof window.route === "function" && /^#\/films/.test(location.hash)) window.route(); } catch {}
  }
  async function openItem(id) {
    if (!PM) return;
    await PM_READY;
    openWin();
    const s = SESS.get(PM.id);
    await open(s);
    const k = ITEMS.findIndex(x => x.id === id);
    if (k >= 0) show(k);
  }
  function refreshGrid() { changed(); if (NEED_RELOAD === false && !V.classList.contains("on") && /index|video|story/.test(location.pathname)) reloadLists(); if (V.classList.contains("on") && CUR && PM && CUR.id === PM.id && !view.classList.contains("on")) open(CUR).catch(() => {}); }
  setInterval(sweep, 4000);
  // "Retoucher", "Réutiliser le prompt", "Animer en vidéo": the target page decrypts the piece itself
  function reuse(it, mode, page) {
    sessionStorage.setItem("ps_reuse", JSON.stringify({ mode, id: it.id, size: it.size, chunk: it.chunk, iv: it.iv, kind: it.kind, mime: it.m.mime, prompt: it.m.prompt || "", filename: it.m.filename || "image.png" }));
    location.href = page;
  }
  async function takeReuse() {
    await PM_READY;
    const r = JSON.parse(sessionStorage.getItem("ps_reuse") || "null");
    sessionStorage.removeItem("ps_reuse");
    if (!r || !PM) return null;
    const out = { mode: r.mode, prompt: r.prompt };
    if (r.mode === "edit" || r.mode === "start") {
      const parts = await decrypt(SESS.get(PM.id), r);
      out.file = new File(parts, (r.filename || "image.png").replace(/[^\w.-]/g, "_"), { type: r.mime || "image/png" });
    }
    return out;
  }

  /* ---------------- top bar button + lock buttons for the pages ---------------- */
  const vbtn = document.createElement("button");
  vbtn.className = "eng-btn"; vbtn.title = "Privé : tes playlists chiffrées, protégées par mot de passe";
  vbtn.innerHTML = LOCK.replace("<svg ", '<svg style="width:14px;height:14px" ') + "<span>Privé</span>";
  vbtn.onclick = openWin;
  // the button is in the top bar only while the private mode is on (badge + lock); otherwise the playlists open from Réglages
  function placeBtn() {
    if (!PM) { vbtn.remove(); return; }
    if (vbtn.isConnected) return;
    const ref = document.querySelector(".pano-btn") || document.querySelector(".eng-btn");
    if (ref && ref.parentNode) ref.parentNode.insertBefore(vbtn, ref);
  }
  const mount = () => {
    document.body.appendChild(V);
    PM_READY.then(() => { paintPrivate(); sweep(); });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => setTimeout(mount, 20)); else setTimeout(mount, 20);

  /* "Sélectionner": pick several tiles of a grid (each tile carries ._psItem), then put them all in a playlist */
  function multi({ button, grid, kind, reload }) {
    let on = false;
    const picked = new Map(), keyOf = it => it.filename + "|" + (it.subfolder || "");
    const bar = document.createElement("div"); bar.className = "vsel-bar";
    bar.innerHTML = `<span class="n"></span><button class="btn ghost" data-s="all">Tout</button><button class="btn ghost" data-s="none">Aucune</button><button class="btn primary" data-s="go">${LOCK}Mettre en privé</button><button class="btn ghost" data-s="quit">Terminer</button>`;
    document.body.appendChild(bar);
    const tiles = () => [...grid.children].filter(t => t._psItem);
    const word = kind === "video" ? "vidéo" : "image";
    const paint = () => {
      tiles().forEach(t => t.classList.toggle("vpick", picked.has(keyOf(t._psItem))));
      const n = picked.size;
      bar.querySelector(".n").textContent = n ? `${n} ${word}${n > 1 ? "s" : ""} sélectionnée${n > 1 ? "s" : ""}` : `Clique sur les ${word}s`;
      bar.querySelector('[data-s="go"]').disabled = !n;
    };
    const label = button.textContent;
    const set = v => { on = v; picked.clear(); grid.classList.toggle("vsel", on); bar.classList.toggle("on", on); button.classList.toggle("on", on); button.textContent = on ? "Terminer" : label; paint(); };
    button.addEventListener("click", () => set(!on));
    grid.addEventListener("click", e => {
      if (!on) return;
      let t = e.target; while (t && t.parentNode !== grid) t = t.parentNode;
      e.stopPropagation(); e.preventDefault();
      if (!t || !t._psItem) return;
      const k = keyOf(t._psItem); picked.has(k) ? picked.delete(k) : picked.set(k, t._psItem); paint();
    }, true);
    new MutationObserver(() => { if (on) paint(); }).observe(grid, { childList: true });
    bar.addEventListener("click", async e => {
      const b = e.target.closest("[data-s]"); if (!b) return;
      if (b.dataset.s === "all") { tiles().forEach(t => picked.set(keyOf(t._psItem), t._psItem)); paint(); }
      else if (b.dataset.s === "none") { picked.clear(); paint(); }
      else if (b.dataset.s === "quit") set(false);
      else if (b.dataset.s === "go" && picked.size) {
        const ok = await add([...picked.values()].map(item => ({ type: "media", kind, item })));
        if (ok) { set(false); reload && reload(); }
      }
    });
    document.addEventListener("keydown", e => { if (on && e.key === "Escape" && !document.querySelector(".ps-modal, .vlt.on, .pano.on")) set(false); });
    return { set };
  }

  window.psVault = {
    add, open: openWin, multi, takeReuse, privateId: () => PM && PM.id,
    // a small lock button for a tile: calls add(src), then after() once the item is in a playlist
    lockBtn(src, after) {
      const b = document.createElement("span"); b.className = "vl"; b.title = "Mettre en privé"; b.innerHTML = LOCK;
      b.onclick = async e => { e.stopPropagation(); e.preventDefault(); if (await add(typeof src === "function" ? src() : src)) after && after(); };
      return b;
    }
  };
})();
