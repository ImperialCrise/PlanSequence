/* Download of the text model's vision file (mmproj), so that it can read pictures.
   psVisionFetch(box, onReady): fills box with the state and a button; onReady() once the file is there. */
(() => {
  const mo = n => Math.round(n / 1e6).toLocaleString("fr-FR") + " Mo";
  const state = async () => (await fetch("/story/vision/fetch")).json();

  function mount(box, onReady) {
    box.innerHTML = `<div style="margin-top:10px;display:flex;flex-direction:column;gap:8px">
      <div class="vf-t" style="font-size:13px;line-height:1.45;opacity:.85"></div>
      <div class="vf-bar" hidden style="height:6px;border-radius:3px;background:rgba(255,255,255,.12);overflow:hidden"><i style="display:block;height:100%;width:0;background:#e8b04b;transition:width .4s"></i></div>
      <button class="btn primary vf-go" type="button" hidden style="align-self:flex-start"></button></div>`;
    const t = box.querySelector(".vf-t"), bar = box.querySelector(".vf-bar"), fill = bar.querySelector("i"), go = box.querySelector(".vf-go");
    let timer = null;
    const stop = () => { clearTimeout(timer); timer = null; };

    function paint(s) {
      if (s.have && s.state !== "running") {
        stop(); bar.hidden = go.hidden = true;
        t.textContent = s.state === "done" ? "Fichier de vision installé : le modèle sait maintenant lire les images." : "Fichier de vision présent : le modèle sait lire les images.";
        if (onReady) { const f = onReady; onReady = null; f(); }
        return;
      }
      if (s.state === "running") {
        bar.hidden = false; go.hidden = true;
        const p = s.total ? Math.min(100, s.done / s.total * 100) : 0;
        fill.style.width = p.toFixed(1) + "%";
        t.textContent = `Téléchargement du fichier de vision… ${mo(s.done)} / ${mo(s.total)} (${Math.floor(p)} %)`;
        stop(); timer = setTimeout(poll, 700);
        return;
      }
      bar.hidden = true;
      if (!s.known) { go.hidden = true; t.textContent = "Je ne connais pas le fichier de vision de ce modèle : télécharge le mmproj qui va avec et indique son chemin dans Réglages."; return; }
      go.hidden = false;
      go.textContent = s.state === "error" ? "Réessayer le téléchargement" : `Télécharger le fichier de vision (${mo(s.known.size)})`;
      t.textContent = (s.state === "error" ? s.error + " " : "") +
        `Il vient de Hugging Face (${s.known.repo}, fichier ${s.known.file}), se télécharge une seule fois et se range à côté du modèle.`;
    }
    async function poll() { if (!box.isConnected) return stop(); try { paint(await state()); } catch { timer = setTimeout(poll, 2000); } }
    go.onclick = async () => {
      go.disabled = true;
      try {
        const r = await fetch("/story/vision/fetch", { method: "POST" });
        const j = await r.json().catch(() => ({}));
        if (!r.ok || j.error) { t.textContent = j.error || "Erreur " + r.status; return; }
        poll();
      } finally { go.disabled = false; }
    };
    poll();
  }
  window.psVisionFetch = mount;
})();
