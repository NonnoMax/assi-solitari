"use strict";
// «Gioca a mano»: disegna il tavolo che arriva da web/mano.py e gli rimanda clic e trascinamenti.
// Le regole non stanno qui: una mossa vietata torna indietro con la spiegazione.

let mano = null;             // il tavolo di adesso
let inMano = null;           // la carta premuta o trascinata
let ultimoClic = null;       // per il doppio clic
let attendi = false;         // un'azione è in viaggio
let attesaMano = null;       // il prossimo passo automatico
let areaChiesta = null;      // la misura dell'ultimo tavolo chiesto

const mazzoScelto = () => mazzi.find(m => m.id === $("r-mazzo").value);
function areaMano() {
  const f = $("m-feltro"), larga = f.clientWidth || $("risultati").clientWidth;
  areaChiesta = [larga, f.clientHeight || $("risultati").clientHeight - 150];
  return { area: areaChiesta, forma: mazzoScelto()?.proporzione ?? 1.45 };
}

function chiudiMano() {
  clearTimeout(attesaMano); mano = inMano = null; attendi = false;
  $("m-partita").hidden = true; $("m-vuota").hidden = false;
  const no = scheda.mano;
  $("m-motivo").textContent = no || tr("Gioca tu una partita: le regole le controlla il programma.");
  $("m-inizia").hidden = $("gioca").hidden = !!no;
  $("r-mano").hidden = !!no;
}

async function nuovaMano(notevole) {
  const mio = giro, params = leggiParametri();
  if (!$("parametri").reportValidity()) return;
  if (notevole) {
    Object.assign(params, notevole.parametri);       // una partita salvata
    if (notevole.lk != null && "lookahead_max" in params) params.lookahead_max = notevole.lk;
    if (notevole.n_round != null && "n_round" in params) params.n_round = notevole.n_round;
  }
  clearTimeout(attesaMano);
  mostraScheda("mano");
  $("m-vuota").hidden = true; $("m-partita").hidden = false;
  try {
    const d = await chiedi("/api/mano", { gioco: scheda.file, params, mazzo: notevole?.mazzo ?? null, ...areaMano() });
    if (mio !== giro) return;
    mano = null; attendi = false;
    mostraMano(d);
    attivita(tr("{nome}: partita a mano", { nome: scheda.nome }));
  } catch (e) {
    if (mio !== giro) return;
    if (!mano) { $("m-partita").hidden = true; $("m-vuota").hidden = false; $("m-motivo").textContent = e.message; }
    else diMano(e.message, "warn");
  }
}

function diMano(testo, tono) {
  $("m-messaggio").textContent = testo;
  $("m-messaggio").className = tono ? "t-" + tono : "";
}

async function agisci(azione, dati = {}) {
  if (!mano || attendi) return;
  const id = mano.id;
  attendi = true; clearTimeout(attesaMano);
  try {
    const d = await chiedi("/api/mano/azione", { id, turno: mano.turno, azione, ...dati });
    if (mano?.id !== id) return;
    attendi = false;
    mostraMano(d);
  } catch (e) {
    if (mano?.id !== id) return;
    attendi = false;
    disegnaMano(); diMano(e.message, "warn");
  }
}

function mostraMano(d) {
  const prima = mano;
  mano = d; inMano = null; $("m-elenco").hidden = true;
  disegnaMano(prima);
  diMano(d.messaggio, d.tono);
  if (d.esito === "sconfitta") $("m-messaggio").classList.add("persa");   // in grande, come la vittoria
  const [nome, rimaste] = d.rimaste;
  $("m-conti").textContent = tr("Mosse fatte: {fatte} · possibili: {possibili}", d) + (rimaste == null ? "" : ` · ${nome.toLowerCase()}: ${rimaste}`);
  $("m-annulla").disabled = !d.annulla;
  $("m-salva").hidden = !d.salvabile;
  $("m-suggerisci").disabled = $("m-mosse").disabled = !d.suggerisci;
  $("m-finisci").disabled = !d.finisci || d.finendo;
  $("m-tavolo").hidden = !d.tavolo; $("m-tavolo").textContent = d.tavolo;
  for (const nomeScelta of ["riempi", "obbligate"]) {
    $("m-" + nomeScelta).hidden = !(nomeScelta in d.scelte);
    $("m-" + nomeScelta).firstElementChild.checked = !!d.scelte[nomeScelta];
  }
  if (d.attesa) attesaMano = setTimeout(() => agisci("prosegui"), d.attesa);
  else if (d.finendo) attesaMano = setTimeout(() => agisci("finale"), 160);
}

// ── Disegno ──────────────────────────────────────────────────────────

const rossaMano = testo => /[♥♦]$/.test(testo) ? 1 : 0;
function cartaMano(x, y, w, h, testo, angolo, conta, vuota, misura = mano.carta) {
  return disegnaCarta(["c", x, y, testo, rossaMano(testo), vuota ? 0 : 1, angolo, w > h, conta], mazzoScelto(), misura);
}

// valore e seme dritti in alto a destra, per le carte di un ventaglio verso sinistra, grandi
// quanto l'indice stampato sulle carte; `bordo` è la larghezza della striscia che resta in vista
function indiceDestra(g, x, y, w, testo, bordo) {
  const scala = Math.min(1, Math.max(1, bordo - 2) / (w * .11)), valore = testo.slice(0, -1);
  const centro = x + w - w * .035 - w * .05 * scala, colore = rossaMano(testo) ? "#c8102e" : "#1b1b1b";
  const riga = (cosa, base, corpo, largo) => svg("text", { x: centro, y: y + w * (.04 + base * scala), "text-anchor": "middle",
    "font-size": w * corpo * scala, textLength: w * largo * scala, lengthAdjust: "spacingAndGlyphs", fill: colore }, cosa);
  g.append(svg("rect", { x: centro - w * .055 * scala, y: y + w * .04, width: w * .11 * scala, height: w * .27 * scala, fill: "#fff" }),
    riga(valore, .15, .19, valore.length > 1 ? .10 : .085), riga(testo.slice(-1), .27, .15, .09));
}

// il disegno di un tavolo; con `premi` i suoi pulsanti funzionano (il Designer lo usa senza).
// In `d` restano gli elementi: una carta ciascuno in `elementi`, i posti vuoti in `vuoti`
function componiTavolo(d, premi = null, larghezza = d.larghezza) {
  const scala = Math.min(1, larghezza / d.larghezza);
  const tela = svg("svg", { viewBox: `0 0 ${d.larghezza} ${d.altezza}`, width: d.larghezza * scala, height: d.altezza * scala,
    role: "group", "aria-label": tr("Tavolo di gioco") });
  for (const [x, y, testo] of d.nomi) tela.append(svg("text", { x, y, class: "nome-zona" }, testo));
  for (const [x, y, w, h, testo] of d.semi)
    tela.append(svg("text", { x: x + w / 2, y: y + h / 2, "text-anchor": "middle", "dominant-baseline": "central",
      ...(/[♥♦♣♠]/.test(testo) ? { "font-size": Math.max(14, d.carta[0] * .6), fill: rossaMano(testo) ? "#c8102e" : "#111" }
        : { "font-size": 16, fill: "var(--feltro-testo)" }) }, testo));     // il valore di una colonna (Sofia)
  d.vuoti = [];
  d.posti.forEach((p, k) => {
    if (!p?.vuoto) return;
    const g = cartaMano(...p.r, p.testo, p.angolo, 0, true, d.carta);
    d.vuoti.push([k, g]); tela.append(g);
  });
  d.elementi = d.carte.map(([k, i, x, y, w, h, testo, angolo, conta, , bordo]) => {
    const g = cartaMano(x, y, w, h, testo, angolo, conta, false, d.carta);
    if (bordo) indiceDestra(g, x, y, w, testo, bordo);
    if (testo !== "##") g.classList.add("carta-viva");
    tela.append(g);
    return g;
  });
  // bollo in alto a destra: «+» aspetta la sua carta (Volpe Astuta), «✓» è a posto (Sofia)
  for (const p of d.posti) if (p?.segno) {
    const [x, y, w] = p.r, lato = Math.max(15, d.carta[0] * .26), cx = x + w + 3 - lato / 2, cy = y - 3 + lato / 2;
    tela.append(svg("circle", { cx, cy, r: lato / 2, class: "segno" + (p.segno === "✓" ? " fatto" : "") }),
      svg("text", { x: cx, y: cy, class: "segno-testo", "font-size": lato * .72 }, p.segno));
  }
  d.pulsanti.forEach((p, n) => {
    const [x, y, w, h] = p.r, due = p.rimasti !== null;
    const g = svg("g", { class: "pulsante" + (p.attivo ? " attivo" : ""), ...(premi ? { role: "button", tabindex: 0, "aria-label": p.testo } : {}) });
    g.append(svg("rect", { x, y, width: w, height: h, rx: 8 }), svg("text", { x: x + w / 2, y: y + h * (due ? .32 : .5) }, p.testo));
    if (due) g.append(svg("text", { x: x + w / 2, y: y + h * .72, style: "font-size:11px;font-weight:400" },
      p.rimasti ? tr("ancora {n}", { n: p.rimasti }) : tr("non ne restano")));
    if (premi) {
      g.onclick = () => premi(n);
      g.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); premi(n); } };
    }
    tela.append(g);
  });
  for (const [x, y, w, h, testo] of d.contatori) {
    const f = Math.max(8, Math.min(h * .6, (w - 8) * 1.6 / Math.max(1, testo.length)));
    tela.append(svg("rect", { x, y, width: w, height: h, rx: 6, fill: "var(--feltro-vuoto)", stroke: "var(--feltro-chiaro)" }),
      svg("text", { x: x + w / 2, y: y + h / 2, "text-anchor": "middle", "dominant-baseline": "central", "font-size": f, "font-weight": 700, fill: "#fff" }, testo));
  }
  return tela;
}

function disegnaMano(prima) {
  const d = mano, feltro = $("m-feltro");
  const tela = componiTavolo(d, n => agisci("pulsante", { n }), feltro.clientWidth || d.larghezza);
  const cornice = (x, y, w, h) => svg("rect", { class: "evidenza", x: x - 1, y: y - 1, width: w + 2, height: h + 2, rx: w / 12 });
  for (const c of d.carte) if (c[9]) tela.append(cornice(...c.slice(2, 6)));
  d.posti.forEach((p, k) => {
    if (!p?.evidenzia) return;
    const cima = d.carte.filter(c => c[0] === k).at(-1);
    tela.append(cornice(...(cima ? cima.slice(2, 6) : p.r)));
  });
  feltro.replaceChildren(tela);
  d.tela = tela;
  if (prima?.id === d.id && prima.larghezza === d.larghezza && prima.altezza === d.altezza) anima(prima, d);
}

// le carte che hanno cambiato posto ci scivolano; quelle uguali tra loro (due mazzi) no
function anima(prima, d) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const una = carte => {
    const m = new Map();
    for (const [n, c] of carte.entries()) if (c[6] !== "##") m.set(c[6], m.has(c[6]) ? null : n);
    return m;
  };
  const erano = una(prima.carte);
  for (const [testo, n] of una(d.carte)) {
    const v = erano.get(testo);
    if (n === null || v == null) continue;
    const da = prima.lasciate?.get(v) ?? prima.carte[v].slice(2, 4), a = d.carte[n].slice(2, 4);
    const dx = da[0] - a[0], dy = da[1] - a[1];
    if (Math.abs(dx) + Math.abs(dy) < 2) continue;
    // si sposta un gruppo attorno alla carta: la carta può avere già la sua rotazione
    const g = d.elementi[n], involucro = svg("g");
    g.replaceWith(involucro); involucro.append(g);
    involucro.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], { duration: 170, easing: "ease-out" });
  }
}

// ── Mouse e dita ─────────────────────────────────────────────────────

function puntoMano(e) {
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(mano.tela.getScreenCTM().inverse());
  return [p.x, p.y];
}
const dentro = ([x, y], [a, b, w, h]) => x >= a && x <= a + w && y >= b && y <= b + h;
const cartaIn = p => mano.carte.findLastIndex(c => dentro(p, c.slice(2, 6)));
function pilaIn(p) {
  const n = cartaIn(p);
  if (n >= 0) return mano.carte[n][0];
  const posto = mano.posti.findIndex(q => q && dentro(p, q.r));
  if (posto >= 0) return posto;
  let migliore = null, distanza = mano.carta[0] * 1.2;          // la più vicina, entro una carta
  for (const [k, , x, y, w, h] of mano.carte) {
    const d = Math.hypot(x + w / 2 - p[0], y + h / 2 - p[1]);
    if (d < distanza) { migliore = k; distanza = d; }
  }
  return migliore;
}

$("m-feltro").addEventListener("pointerdown", e => {
  if (!mano || attendi || e.button !== 0 || e.target.closest(".pulsante") || !e.target.closest("svg")) return;
  const p = puntoMano(e), n = cartaIn(p);
  const carta = n >= 0 ? mano.carte[n] : null;
  inMano = { p, n, k: carta ? carta[0] : pilaIn(p), i: carta?.[1] ?? null, coperta: carta?.[6] === "##" && !mano.posti[carta[0]].prendibile, gruppo: null, dito: e.pointerId };
  $("m-feltro").setPointerCapture(e.pointerId);
});

$("m-feltro").addEventListener("pointermove", e => {
  if (!inMano || e.pointerId !== inMano.dito || inMano.n < 0 || inMano.coperta || mano.attesa) return;
  const [x, y] = puntoMano(e), dx = x - inMano.p[0], dy = y - inMano.p[1];
  if (!inMano.gruppo) {
    if (Math.abs(dx) + Math.abs(dy) <= 6) return;
    const { k, i } = inMano, posto = mano.posti[k];
    inMano.carte = mano.carte.map((c, n) => [c, n]).filter(([c]) => c[0] === k && (posto.singola ? c[1] === i : c[1] >= i)).map(([, n]) => n);
    // sotto la carta che si alza si vede quella che resta, o il posto vuoto
    const resta = mano.carte.some(c => c[0] === k && c[1] < i);
    if (!resta) mano.tela.insertBefore(posto.sotto ? cartaMano(...posto.r, posto.sotto, posto.angolo, "") : cartaMano(...posto.r, posto.testo, posto.angolo, 0, true),
      mano.elementi[inMano.carte[0]].parentNode === mano.tela ? mano.elementi[inMano.carte[0]] : null);
    inMano.gruppo = svg("g", { class: "in-mano" });
    if (mano.carte[inMano.n][6] === "##") {           // dal tallone coperto: in mano si vede la carta
      mano.elementi[inMano.n].remove();
      inMano.gruppo.append(cartaMano(...posto.r, posto.prendibile, posto.angolo, ""));
    } else inMano.gruppo.append(...inMano.carte.map(n => mano.elementi[n]));
    mano.tela.append(inMano.gruppo);
    $("m-feltro").style.cursor = "grabbing";
  }
  inMano.gruppo.setAttribute("transform", `translate(${dx} ${dy})`);
});

$("m-feltro").addEventListener("pointerup", e => {
  if (!inMano || e.pointerId !== inMano.dito) return;
  const { p, k, i, coperta, gruppo, carte } = inMano, qui = puntoMano(e);
  inMano = null; $("m-feltro").style.cursor = "";
  if (gruppo) {
    mano.lasciate = new Map(carte.map(n => [n, [mano.carte[n][2] + qui[0] - p[0], mano.carte[n][3] + qui[1] - p[1]]]));
    ultimoClic = null;
    agisci("lascia", { k, i, dest: pilaIn(qui) });
    return;
  }
  if (k === null) return;
  const ora = performance.now(), doppio = ultimoClic && ultimoClic.k === k && ultimoClic.i === i && ultimoClic.id === mano.id && ora - ultimoClic.ora < 450;
  if (mano.posti[k]?.tallone) agisci("clic", { k, i });
  else if (doppio && i !== null && !coperta) { ultimoClic = null; agisci("doppio", { k, i }); }
  else ultimoClic = { k, i, ora, id: mano.id };
});
$("m-feltro").addEventListener("pointercancel", () => { if (inMano) { inMano = null; $("m-feltro").style.cursor = ""; disegnaMano(); } });

// ── Mosse possibili ──────────────────────────────────────────────────

// l'elenco delle mosse permesse vicino al punto (x, y): sceglierne una la mostra sul tavolo
async function elencaMosse(x, y) {
  if (!mano || attendi || mano.attesa || !mano.suggerisci) return;
  const { id, turno } = mano, elenco = $("m-elenco");
  let mosse;
  try { ({ mosse } = await chiedi("/api/mano/azione", { id, azione: "mosse" })); }
  catch (e) { diMano(e.message, "warn"); return; }
  if (mano?.id !== id || mano.turno !== turno || !mosse.length) return;
  elenco.replaceChildren(...mosse.map((testo, n) => {
    const b = el("button", { type: "button", textContent: testo, onclick: () => { elenco.hidden = true; agisci("spiega", { n }); } });
    b.setAttribute("role", "menuitem");
    return b;
  }));
  elenco.hidden = false;
  const r = elenco.getBoundingClientRect();
  elenco.style.left = Math.max(6, Math.min(x, innerWidth - r.width - 6)) + "px";
  elenco.style.top = Math.max(6, Math.min(y, innerHeight - r.height - 6)) + "px";
  elenco.firstElementChild.focus();
}
$("m-feltro").addEventListener("contextmenu", e => { e.preventDefault(); elencaMosse(e.clientX, e.clientY); });
$("m-mosse").onclick = () => { const r = $("m-mosse").getBoundingClientRect(); elencaMosse(r.left, r.bottom + 2); };
$("m-elenco").addEventListener("keydown", e => {
  const voci = [...$("m-elenco").children], n = voci.indexOf(document.activeElement);
  if (e.key === "Escape") { $("m-elenco").hidden = true; $("m-mosse").focus(); }
  else if (e.key === "ArrowDown" || e.key === "ArrowUp") voci.at((n + (e.key === "ArrowDown" ? 1 : -1)) % voci.length).focus();
  else return;
  e.preventDefault(); e.stopPropagation();
});
document.addEventListener("pointerdown", e => { if (!e.target.closest("#m-elenco")) $("m-elenco").hidden = true; });

// ── Comandi ──────────────────────────────────────────────────────────

$("gioca").onclick = $("m-inizia").onclick = $("m-nuova").onclick = () => nuovaMano();
$("r-mano").onclick = () => { fermaReplay(); nuovaMano(notevoli[origineReplay.tipo]); };
$("m-rigioca").onclick = () => agisci("rigioca");
$("m-annulla").onclick = () => agisci("annulla");
$("m-suggerisci").onclick = () => agisci("suggerisci");
$("m-finisci").onclick = () => agisci("finale");
$("m-salva").onclick = async () => {
  const id = mano.id;
  const titolo = prompt(tr("Nome della partita (la ritrovi in Strumenti → Database Partite, da rigiocare):"),
    `${mano.nome} — ${dataOra(new Date())}`);
  if (titolo === null) return;
  try { diMano(tr("Partita salvata come «{titolo}».", await chiedi("/api/mano/salva", { id, titolo })), "info"); }
  catch (e) { diMano(e.message, "warn"); }
};
$("m-tavolo").onclick = () => agisci("tavolo");
for (const nome of ["riempi", "obbligate"])
  $("m-" + nome).firstElementChild.onchange = e => {
    scegliOpzione({ riempi: "riempi_vuoti", obbligate: "mosse_obbligate" }[nome], e.target.checked);      // anche per le prossime partite
    agisci("scelta", { nome, acceso: e.target.checked });
  };

document.addEventListener("keydown", e => {
  if (!mano || $("mano").hidden || document.querySelector("dialog[open]") || e.target.matches("input:not([type=checkbox]), select") || e.altKey) return;
  const tasto = e.key.toLowerCase();
  if ((e.ctrlKey || e.metaKey) && tasto === "z") { e.preventDefault(); $("m-annulla").click(); }
  else if (e.ctrlKey || e.metaKey) return;
  else if (tasto === "h") $("m-suggerisci").click();
  else if (tasto === "f") $("m-finisci").click();
  else if (tasto === "m") agisci("tavolo");
});

let misuraMano = null;
function mazzoCambiato() { if (mano) agisci("misura", areaMano()); }
new ResizeObserver(() => {
  clearTimeout(misuraMano);
  misuraMano = setTimeout(() => {
    if (!mano || $("mano").hidden || inMano) return;
    const f = $("m-feltro"), [larga, alta] = areaChiesta;
    if (Math.abs(f.clientWidth - larga) < 2 && Math.abs(f.clientHeight - alta) < 2) return;
    mazzoCambiato();
  }, 150);
}).observe($("m-feltro"));
