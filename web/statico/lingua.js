"use strict";
// La lingua della pagina, scelta nel menu Opzioni e tenuta in questo browser. I testi nel codice
// sono in italiano, dentro tr(); le traduzioni arrivano da lingue/<codice>.json, le stesse
// dell'applicazione (core/lingua.py). Si carica per primo: chi viene dopo trova già tutto.

const LINGUE = { it: "Italiano", en: "English" };
const LINGUA = (() => {
  // dalla home page si arriva con ?lingua=en: vale come una scelta fatta qui
  const chiesta = new URLSearchParams(location.search).get("lingua");
  if (Object.hasOwn(LINGUE, chiesta ?? "")) {
    try { localStorage.setItem("lingua", chiesta); history.replaceState(null, "", location.pathname + location.hash); } catch { /* memoria spenta */ }
    return chiesta;
  }
  try { const l = localStorage.getItem("lingua"); if (Object.hasOwn(LINGUE, l ?? "")) return l; } catch { /* memoria spenta */ }
  return /^it\b/i.test(navigator.language || "it") ? "it" : "en";     // finché non si sceglie: quella del browser
})();
document.documentElement.lang = LINGUA;
// scritto qui dentro, il browser lo legge prima di andare avanti
if (LINGUA !== "it") document.write(`<script src="testi.${LINGUA}.js"><\/script>`);

// tr("Partite vinte: {n}", { n: 3 }): un testo senza traduzione resta in italiano. Dopo «¦» sta il
// contesto, per la stessa parola con due traduzioni: tr("File¦righe")
function tr(testo, valori) {
  const t = window.TRADUZIONI?.[testo] ?? testo.split("¦")[0];
  return valori ? t.replace(/\{(\w+)\}/g, (tutto, k) => k in valori ? valori[k] : tutto) : t;
}
const trn = (uno, molti, n, valori) => tr(n === 1 ? uno : molti, { n, ...valori });

// I testi scritti in index.html: ogni pezzo di testo da solo; con data-testo tutto il contenuto
// dell'elemento è una frase unica, grassetti compresi.
function traduciPagina() {
  if (!window.TRADUZIONI) return;
  const pulito = s => s.replace(/\s+/g, " ").trim();
  for (const e of document.querySelectorAll("[data-testo]")) {
    const t = window.TRADUZIONI[pulito(e.innerHTML)];
    if (t) e.innerHTML = t;
  }
  const nodi = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT,
    n => n.parentNode.closest("script, style, [data-testo]") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT);
  while (nodi.nextNode()) {
    const n = nodi.currentNode, prima = pulito(n.data), t = prima && window.TRADUZIONI[prima];
    if (t) n.data = n.data.match(/^\s*/)[0] + t + n.data.match(/\s*$/)[0];
  }
  for (const nome of ["title", "aria-label", "placeholder", "alt"]) {
    for (const e of document.querySelectorAll(`[${nome}]`)) e.setAttribute(nome, tr(pulito(e.getAttribute(nome))));
  }
}
