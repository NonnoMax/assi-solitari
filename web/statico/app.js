"use strict";
// Pagina della versione web: chiede i dati al server (web/server.py) e li mostra.

traduciPagina();             // lingua.js: i testi di index.html
// la finestra della partita a mano (mano.js): della pagina si vede solo il tavolo
const FINESTRA_MANO = new URLSearchParams(location.search).get("finestra") === "mano";
document.body.classList.toggle("finestra-mano", FINESTRA_MANO);

const $ = id => document.getElementById(id);
const el = (nome, attributi = {}, ...figli) => {
  const e = document.createElement(nome);
  for (const [k, v] of Object.entries(attributi)) {
    if (k in e && k !== "list") e[k] = v; else e.setAttribute(k, v);
  }
  e.append(...figli);
  return e;
};
const svg = (nome, attributi = {}, testo) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", nome);
  for (const [k, v] of Object.entries(attributi)) e.setAttribute(k, v);
  if (testo !== undefined) e.textContent = testo;
  return e;
};
const PAESE = { it: "it-IT", en: "en-US" }[LINGUA];           // come si scrivono numeri, date e ore
const numero = n => n.toLocaleString(PAESE);
// come lingua.data_ora: nelle altre lingue 2026-12-25, perché giorno e mese non si scambino
function dataOra(d) {
  const p2 = n => String(n).padStart(2, "0"), giorno = [d.getFullYear(), p2(d.getMonth() + 1), p2(d.getDate())];
  return `${LINGUA === "it" ? giorno.reverse().join("/") : giorno.join("-")} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
}
// un testo con **grassetti**, come pezzi di pagina
const grassetti = t => t.split(/\*\*(.+?)\*\*/).map((x, n) => n % 2 ? el("strong", { textContent: x }) : x);
// quanti(3, "gioco", "giochi"): le due parole le raccoglie tools/traduzioni.py
const quanti = (n, uno, molti) => `${numero(n)} ${tr(n === 1 ? uno : molti)}`;
const ricorda = {
  leggi(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  scrivi(k, v) { try { localStorage.setItem(k, v); } catch { /* memoria del browser spenta */ } },
  togli(k) { try { localStorage.removeItem(k); } catch { /* idem */ } },
};

// le voci «non applicabile» delle descrizioni: la scelta vale in questo browser, per tutte le pagine
function mostraNonApplicabili(si) {
  document.body.classList.toggle("senza-na", !si);
  for (const c of document.querySelectorAll(".chk-na")) c.checked = si;
}
document.addEventListener("change", e => {
  if (!e.target.classList.contains("chk-na")) return;
  ricorda.scrivi("mostra-na", e.target.checked ? "si" : "no");
  mostraNonApplicabili(e.target.checked);
});
mostraNonApplicabili(ricorda.leggi("mostra-na", "no") === "si");

function scarica(nome, testo) {
  const a = el("a", { href: URL.createObjectURL(new Blob([testo], { type: "text/plain" })), download: nome });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

// le opzioni del menu cambiate in questa pagina; quelle che non ci sono le decide l'applicazione
let opzioniPagina = null;
function opzioniScelte() {
  if (!opzioniPagina) try { opzioniPagina = { ...JSON.parse(ricorda.leggi("opzioni", "{}")) }; } catch { opzioniPagina = {}; }
  return opzioniPagina;
}
function scegliOpzione(chiave, valore) {           // undefined: torna quella dell'applicazione
  opzioniScelte()[chiave] = valore;
  ricorda.scrivi("opzioni", JSON.stringify(opzioniPagina));
}

async function chiedi(via, dati) {
  if (dati) dati = { ...dati, opzioni: { ...opzioniScelte(), lingua: LINGUA } };
  if (window.senzaServer) return window.senzaServer(via, dati);       // browser/ponte.js
  let r;
  try {
    r = await fetch(dati === undefined ? via + (via.includes("?") ? "&" : "?") + "lingua=" + LINGUA : via, dati === undefined ? {} :
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(dati) });
  } catch {
    throw new Error(tr("Il programma non risponde: è stato spento? Riavvialo e ricarica la pagina."));
  }
  const corpo = await r.json();
  if (!r.ok) throw new Error(corpo.errore || tr("Richiesta non riuscita."));
  return corpo;
}

let giochi = [], filtri = [], mazzi = [];
let scheda = null;            // il gioco aperto
let analisi = null;           // id dell'ultima analisi del gioco aperto
let inCorso = null;           // id del lavoro in corso (analisi o replay)
let giro = 0;                 // cambia quando si apre un altro gioco: chi aspettava smette

// ── Elenco dei giochi ────────────────────────────────────────────────

function filtriScelti() {
  const scelti = {};
  for (const c of document.querySelectorAll("#filtri input:checked")) {
    (scelti[c.name] ??= []).push(JSON.parse(c.value));
  }
  return scelti;
}

const passaFiltri = (g, scelti) => Object.entries(scelti).every(([k, valori]) => {
  const v = g.caratteristiche[k];
  return valori.some(x => Array.isArray(v) ? v.includes(x) : v === x);
});

function mostraElenco() {
  const parole = $("cerca").value.toLowerCase().split(/\s+/).filter(Boolean);
  const scelti = filtriScelti();
  // come nell'applicazione: mentre si cerca i filtri non contano
  const visibili = giochi.filter(g => parole.length
    ? parole.every(p => (g.nome + " " + g.file).toLowerCase().includes(p))
    : passaFiltri(g, scelti));
  $("giochi").replaceChildren(...visibili.map(g => {
    const b = el("button", { type: "button", textContent: (g.modificato ? "✎ " : "") + g.nome });
    if (g.modificato) b.title = tr("Modificato da te");
    b.setAttribute("aria-current", String(scheda?.file === g.file));
    b.dataset.file = g.file;
    b.onclick = () => { location.hash = encodeURIComponent(g.file); document.body.classList.remove("elenco-aperto"); };
    return el("li", {}, b);
  }));
  mostraMiei(parole);                              // miei_giochi.js
  const n = Object.keys(scelti).length;
  $("apri-filtri").textContent = n ? tr("Filtri ({n})", { n }) : tr("Filtri");
  $("apri-filtri").classList.toggle("attivo", n > 0);
  $("filtri-togli").disabled = !n;
  $("conteggio").textContent = visibili.length === giochi.length ? quanti(giochi.length, "gioco", "giochi")
    : visibili.length ? tr("{quanti} su {totale}", { quanti: quanti(visibili.length, "gioco", "giochi"), totale: giochi.length }) : tr("Nessun gioco trovato: cambia ricerca o filtri.");
  $("filtri-conteggio").textContent = parole.length ? tr("Mentre cerchi un nome i filtri non contano.")
    : tr("Giochi mostrati: {n} di {totale}", { n: visibili.length, totale: giochi.length });
}

function costruisciFiltri() {
  $("filtri-voci").replaceChildren(...filtri.map(f => el("fieldset", {}, el("legend", { textContent: f.sezione ? `${f.sezione}: ${f.titolo}` : f.titolo }),
    ...f.voci.map(([testo, valore]) => el("label", {},
      el("input", { type: "checkbox", name: f.chiave, value: JSON.stringify(valore), onchange: mostraElenco }), testo)))));
}

$("apri-filtri").onclick = () => $("filtri").showModal();
$("filtri-chiudi").onclick = () => $("filtri").close();
$("filtri-togli").onclick = () => {
  for (const c of document.querySelectorAll("#filtri input:checked")) c.checked = false;
  mostraElenco(); $("filtri-chiudi").focus();
};
function chiudiDaFuori(e) {                        // clic fuori dalla finestra
  if (e.target !== e.currentTarget) return;
  const r = e.currentTarget.getBoundingClientRect();
  if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) e.currentTarget.close();
}
$("filtri").onclick = chiudiDaFuori;

let infoApp = {};            // versione e modalità del programma
async function caricaElenco() {
  const d = await chiedi("/api/giochi");
  giochi = d.giochi;
  if (!filtri.length) { filtri = d.filtri; costruisciFiltri(); }
  $("titolo-app").textContent = d.applicazione;
  infoApp = d;
  $("versione").textContent = tr("versione {versione} · {modalita}", d);
  mostraElenco();
  return d;
}

// ── Scheda del gioco e parametri ─────────────────────────────────────

function campo(etichetta, controllo, ...altro) {
  controllo.id ||= "p-" + controllo.name;
  return el("div", { className: "campo" }, el("label", { htmlFor: controllo.id, textContent: etichetta }), controllo, ...altro);
}
const intero = (name, value, min, max) =>
  el("input", { type: "number", name, min, max, value, step: 1, required: true });

// casella che accende altri campi: spenta, i loro valori non si mandano
function casellaCon(testo, aiuto, ...controlli) {
  const c = el("input", { type: "checkbox" });
  const aggiorna = () => controlli.forEach(x => { x.disabled = !c.checked; });
  c.onchange = aggiorna; aggiorna();
  return el("label", { title: aiuto }, c, testo);
}

function costruisciCampi(s) {
  const campi = [];
  for (const p of s.parametri) {
    let c;
    if (p.tipo === "intero") c = intero(p.chiave, p.default ?? 1, p.min ?? 0, p.max ?? 999999);
    else if (p.tipo === "scelta") {
      c = el("select", { name: p.chiave }, ...(p.opzioni || []).map(o => el("option", { value: o, textContent: tr(String(o)) })));
      if (p.default) c.value = p.default;
    } else c = el("input", { type: "checkbox", name: p.chiave, checked: !!p.default, disabled: !!p.forzato });
    campi.push(campo(p.etichetta, c));
    if (p.chiave === "n_round" && p.tipo === "intero") {
      const fino = intero("n_round_max", Math.min((p.default ?? 1) + 3, p.max ?? 999999), 0, p.max ?? 999999);
      fino.setAttribute("aria-label", tr("Cicla fino a"));
      const riga = el("div", { className: "campo annidato" }, casellaCon(tr("fino a"),
        tr("Ripete l'analisi per ogni numero di ribaltamenti fino a questo, sugli stessi mazzi"), fino), fino);
      campi.push(riga);
    }
  }
  if (s.soglia) {
    const da = intero("soglia_da", Math.max(1, Math.round(s.soglia / 10)), 1, 9999);
    const a = intero("soglia_a", s.soglia, 1, 9999);
    const passo = intero("soglia_passo", Math.max(1, Math.round(s.soglia / 20)), 1, 9999);
    da.setAttribute("aria-label", tr("Soglia da")); a.setAttribute("aria-label", tr("Soglia a")); passo.setAttribute("aria-label", tr("Passo"));
    campi.push(el("div", { className: "campo" }, casellaCon(tr("Cicla le soglie da"),
      tr("Per vincere servono {soglia} punti: valuta le stesse partite anche con altre soglie", { soglia: s.soglia }), da, a, passo),
      da, "a", a, "passo", passo));
  }
  if (s.motore) {
    const m = el("select", { name: "_motore" }, ...s.motori.map(x => el("option", { value: x.id, title: x.breve,
      textContent: `${x.sigla} · ${x.nome}` + (x.id === s.motore && x.id !== "gioco" ? tr("  (installato nel gioco)") : "") })));
    m.value = s.motore;
    campi.push(campo(tr("Motore"), m));
  }
  const seme = el("input", { type: "number", name: "_seme", min: 1, max: 999999999, placeholder: tr("a caso") });
  seme.title = tr("Con lo stesso seme l'analisi gioca gli stessi mazzi");
  campi.push(campo(tr("Seme dei mazzi"), seme));
  if (s.arresto.length) {
    campi.push(el("details", {}, el("summary", { textContent: tr("Quando arrendersi") }),
      ...s.arresto.map(o => { const c = intero(o.chiave, o.default, 1, o.max); c.title = o.aiuto; return campo(o.etichetta, c); })));
  }
  $("campi").replaceChildren(...campi);
}

function leggiParametri() {
  const p = {};
  for (const c of $("parametri").elements) {
    if (!c.name || (c.disabled && c.type !== "checkbox")) continue;
    if (c.type === "checkbox") p[c.name] = c.checked;
    else if (c.type === "number") { if (c.value !== "") p[c.name] = c.valueAsNumber; }
    else p[c.name] = c.value;
  }
  return p;
}

function stato(testo, errore = false) {
  $("stato").textContent = testo;
  $("stato").className = errore ? "errore" : "";
}

// la riga in fondo: che cosa sta succedendo; il suggerimento elenca le ultime notizie con l'ora
const storia = [];
function attivita(testo, daRicordare = true) {
  $("attivita").textContent = testo;
  if (!daRicordare) return;
  storia.push(`${new Date().toLocaleTimeString(PAESE)}  ${testo}`);
  if (storia.length > 15) storia.shift();
  $("attivita").title = storia.join("\n");
}
const durata = ms => ms < 60000 ? `${(ms / 1000).toLocaleString(PAESE, { maximumFractionDigits: 1 })} s`
  : `${Math.floor(ms / 60000)} min ${Math.round(ms % 60000 / 1000)} s`;

function occupato(id) {
  inCorso = id;
  $("avvia").disabled = !!id;
  $("ferma").hidden = !id;
  $("ferma").disabled = false;
  $("avanzamento").hidden = !id;
  if (id) $("avanzamento").removeAttribute("value");
  for (const b of document.querySelectorAll("#notevoli button")) b.disabled = !!id;
}

function pulisci() {
  $("log").replaceChildren();
  $("statistiche").replaceChildren(el("p", { className: "vuoto", textContent: tr("Le statistiche compaiono qui quando avvii un'analisi.") }));
  $("frequenze").replaceChildren(el("p", { className: "vuoto", textContent: tr("I grafici compaiono qui alla fine dell'analisi.") }));
  serie = [];
  $("notevoli").hidden = true;
  for (const b of document.querySelectorAll("#notevoli button")) b.hidden = true;
  chiudiReplay();
}

function mostraVista(quale) {
  for (const v of ["benvenuto", "gioco", "wizard", "archivio", "solitari"]) $(v).hidden = v !== quale;
  const b = $("nuovo-gioco"), dentro = quale === "wizard";
  b.textContent = dentro ? tr("Abbandona wizard") : tr("Wizard");
  b.title = dentro ? tr("Esce dal wizard, dopo conferma") : tr("Costruisci un solitario nuovo, o modificane uno");
}

function fermaLavoro(perche) {
  if (!inCorso) return;
  giro++;                                          // chi seguiva quel lavoro smette
  chiedi("/api/ferma", { id: inCorso }).catch(() => {});
  occupato(null); stato(tr("Fermato"));
  attivita(tr("{nome}: fermato, {perche}.", { nome: scheda.nome, perche }));
}

async function apriGioco(file) {
  if (scheda?.file === file) return mostraGioco(scheda);
  fermaLavoro(tr("hai aperto un altro gioco"));
  const mio = ++giro;
  let s;
  try { s = await chiedi("/api/giochi/" + encodeURIComponent(file)); }
  catch (e) { if (mio === giro) $("conteggio").textContent = e.message; return; }
  if (mio === giro) mostraGioco(s);
}

// installato, in prova dal wizard, o conservato nel browser (`mio`, il suo nome)
function mostraOrigine() {
  const { prova, mio } = scheda;
  $("in-prova").hidden = !prova || !!mio; $("e-mio").hidden = !mio;
  $("modifica").hidden = $("r-salva").hidden = !!prova;
}

function mostraGioco(s) {
  mostraVista("gioco");
  document.title = tr("{nome} · Analizzatore Solitari", { nome: s.nome });
  if (scheda?.file === s.file) {                   // era già aperto: i risultati restano
    Object.assign(scheda, { mio: s.mio, superato: false }); mostraOrigine(); mostraElenco();
    return;
  }
  fermaLavoro(tr("hai aperto un altro gioco"));
  giro++;
  scheda = s; analisi = null;
  mostraOrigine();
  $("nome-gioco").textContent = s.nome;
  $("descrizione").innerHTML = s.descrizione;      // già ripulita dal server
  $("descrizione").scrollTop = 0;
  $("nota").hidden = !s.nota; $("nota").textContent = s.nota ? tr("La tua nota: {nota}", s) : "";
  costruisciCampi(s);
  occupato(null); stato(""); pulisci(); mostraScheda("log");
  $("r-mano").hidden = !!s.mano;
  mostraElenco();
}

// ── Analisi ──────────────────────────────────────────────────────────

const GESTORI = {
  riga: ([testo, tag]) => scriviLog(testo, tag),
  progresso: ([fatte, totale]) => {
    $("avanzamento").max = totale; $("avanzamento").value = fatte;
    if ($("ferma").disabled) return;
    const testo = tr("{quanti} su {totale}", { quanti: quanti(fatte, "partita", "partite"), totale: numero(totale) });
    stato(testo);
    attivita(`${scheda.nome}: ${testo}`, false);
  },
  stat: aggiungiStatistica,
  serie: d => { serie.push(d); disegnaFrequenze(); },
  notevole: d => {
    $("notevoli").hidden = false;
    document.querySelector(`#notevoli [data-tipo="${d.tipo}"]`).hidden = false;
    notevoli[d.tipo] = d;
  },
  tavolo: apriReplay,
  errore: testo => { scriviLog(tr("ERRORE:") + "\n" + testo + "\n", "warn"); mostraScheda("log"); },
};
let notevoli = {};

// segue un lavoro fino alla fine; restituisce "fine", "fermata" o "errore"
async function segui(id, mio) {
  let da = 0, esito = "errore";
  for (;;) {
    const d = await chiedi(`/api/lavori/${id}?da=${da}`);
    if (mio !== giro) return null;
    for (const [nome, dati] of d.notizie) {
      if (nome === "fine") esito = dati.interrotta ? "fermata" : "fine";
      else GESTORI[nome]?.(dati);
    }
    da = d.prossima;
    if (d.finito && !d.notizie.length) return esito;
  }
}

async function lancia(via, dati, testoStato) {
  const mio = giro, inizio = performance.now(), analisiVera = via === "/api/analisi", { nome } = scheda;
  attivita(analisiVera ? tr("{nome}: analisi in corso…", { nome }) : tr("{nome}: replay in corso…", { nome }));
  occupato(tr("in partenza")); $("ferma").disabled = true;
  stato(testoStato);
  try {
    const { id } = await chiedi(via, dati);
    if (mio !== giro) { chiedi("/api/ferma", { id }).catch(() => {}); return null; }
    occupato(id);
    if (via === "/api/analisi") analisi = id;
    const esito = await segui(id, mio);
    if (mio !== giro) return null;
    occupato(null);
    stato({ fine: tr("Completato"), fermata: tr("Analisi fermata"), errore: tr("Errore: leggi il Log") }[esito], esito === "errore");
    const come = { nome, durata: durata(performance.now() - inizio) };
    attivita(analisiVera ? { fine: tr("{nome}: analisi completata in {durata}", come), fermata: tr("{nome}: analisi fermata in {durata}", come),
      errore: tr("{nome}: analisi non riuscita in {durata}", come) }[esito]
      : { fine: tr("{nome}: replay completato in {durata}", come), fermata: tr("{nome}: replay fermato in {durata}", come),
        errore: tr("{nome}: replay non riuscito in {durata}", come) }[esito]);
    return esito;
  } catch (e) {
    if (mio === giro) { occupato(null); stato(e.message, true); attivita(`${scheda.nome}: ${e.message}`); }
    return null;
  }
}

$("parametri").onsubmit = async e => {
  e.preventDefault();
  if (inCorso) return;
  const params = leggiParametri();
  pulisci(); notevoli = {}; mostraScheda("log");
  const esito = await lancia("/api/analisi", { gioco: scheda.file, params }, tr("Preparo i mazzi…"));
  if (esito && esito !== "errore") {
    if ($("statistiche").querySelector("table")) mostraScheda("statistiche");
    caricaElenco().catch(() => {});            // il filtro «Analisi» ora comprende questo gioco
  }
};
$("ferma").onclick = () => {
  $("ferma").disabled = true; stato(tr("Fermo dopo la partita in corso…"));
  chiedi("/api/ferma", { id: inCorso }).catch(e => stato(e.message, true));
};
$("notevoli").onclick = async e => {
  const tipo = e.target.dataset?.tipo;
  if (!tipo || inCorso) return;
  mostraScheda("partita");
  chiudiReplay();
  $("partita-vuota").textContent = tr("Rigioco la partita…");
  mazzoReplay = notevoli[tipo].mazzo; origineReplay = { analisi, tipo };
  const area = $("partita").getBoundingClientRect();
  const esito = await lancia("/api/replay",
    { analisi, tipo, area: [Math.round(area.width), Math.round(area.height - 84)] }, tr("Rigioco la partita…"));
  if (esito && !replay) $("partita-vuota").textContent = tr("Per questa partita non c'è un tavolo da mostrare.");
};

function scriviLog(testo, tag) {
  const l = $("log"), inFondo = l.scrollHeight - l.scrollTop - l.clientHeight < 40;
  l.append(el("span", { className: tag ? "t-" + tag : "", textContent: testo }));
  if (inFondo) l.scrollTop = l.scrollHeight;
}

function aggiungiStatistica({ celle, dati }) {
  let corpo = $("statistiche").querySelector("tbody");
  if (!corpo) {
    corpo = el("tbody");
    $("statistiche").replaceChildren(el("table", {}, el("thead", {}, el("tr", {},
      ...scheda.colonne.map(c => el("th", { textContent: c.titolo, title: c.aiuto, scope: "col" })))), corpo));
  }
  const riga = el("tr", {}, ...celle.map((t, i) =>
    el("td", { textContent: t, className: ["vinte", "pct_vinte"].includes(scheda.colonne[i].chiave) ? "vinte" : "" })));
  if (dati.p_mcnemar != null && dati.p_mcnemar < 0.05) {
    riga.className = dati.solo_qui > dati.solo_prec ? "migliora" : "peggiora";
    riga.title = tr("Rispetto al livello precedente: {esito}", { esito: tr(dati.esito_confronto) });
  }
  corpo.append(riga);
}

// ── Frequenze: un istogramma per livello, con gli stessi assi ─────────

let serie = [];

function intervalli(serie, scheda) {
  const valori = [...new Set(serie.flatMap(s => s.dati.map(d => d[0])))].filter(Number.isFinite);
  const altri = valori.filter(v => v !== scheda.vittoria);
  const elenco = [];
  if (valori.includes(scheda.vittoria)) elenco.push({ da: scheda.vittoria, a: scheda.vittoria, vittoria: true });
  if (altri.length) {
    // le barre partono subito dopo la vittoria, così le distanze sull'asse sono vere
    const max = Math.max(...altri), primo = Math.min(...altri);
    const min = elenco.length && scheda.vittoria < primo ? scheda.vittoria + 1 : primo;
    const passo = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find(p => (max - min + 1) / p <= 60) ?? Math.ceil((max - min + 1) / 60);
    for (let v = min; v <= max; v += passo) elenco.push({ da: v, a: v + passo - 1 });
  }
  return elenco;
}

function passoTondo(massimo) {
  const grezzo = Math.max(1, massimo / 4), base = 10 ** Math.floor(Math.log10(grezzo));
  return [1, 2, 5, 10].map(k => k * base).find(p => p >= grezzo);
}

function disegnaFrequenze() {
  const grafici = graficiFrequenze(serie, scheda);
  if (grafici.length) $("frequenze").replaceChildren(...grafici);
}

// `scheda`: vittoria, asse_x, asse_y e nome (di un gioco, o di un'analisi del Database Partite)
function graficiFrequenze(serie, scheda) {
  const fasce = intervalli(serie, scheda);
  if (!fasce.length) return [];
  const conti = serie.map(s => fasce.map(f => s.dati.reduce((t, [v, n]) =>
    t + (v >= f.da && v <= f.a && (f.vittoria || v !== scheda.vittoria) ? n : 0), 0)));
  const passoY = passoTondo(Math.max(...conti.flat())), massimo = Math.ceil(Math.max(...conti.flat()) / passoY) * passoY;
  const L = 520, A = 250, sx = 46, dx = 8, su = 10, giu = 38;
  const largo = (L - sx - dx) / fasce.length, y = n => A - giu - n / massimo * (A - su - giu);
  const ogni = Math.max(1, Math.ceil(28 / largo));
  const haVittoria = fasce.some(f => f.vittoria);

  const grafici = serie.map((s, i) => {
    const totale = s.dati.reduce((t, d) => t + d[1], 0);
    const g = svg("svg", { viewBox: `0 0 ${L} ${A}`, role: "img", "aria-label":
      `${scheda.asse_x}, ${s.label}: ` + fasce.map((f, j) => conti[i][j] && `${f.da}: ${conti[i][j]}`).filter(Boolean).join("; ") });
    for (let t = 0; t <= massimo; t += passoY) {
      g.append(svg("line", { x1: sx, x2: L - dx, y1: y(t), y2: y(t), class: "griglia" }),
               svg("text", { x: sx - 6, y: y(t) + 4, "text-anchor": "end" }, numero(t)));
    }
    fasce.forEach((f, j) => {
      const n = conti[i][j], x = sx + j * largo, w = Math.max(1, Math.min(largo - 2, 34)), h = A - giu - y(n);
      const xb = x + (largo - w) / 2, r = Math.min(4, w / 2, h);
      const gruppo = svg("g");
      if (n) gruppo.append(svg("path", { class: "barra-g" + (f.vittoria ? " vittoria" : ""),
        d: `M${xb},${A - giu}V${y(n) + r}Q${xb},${y(n)} ${xb + r},${y(n)}H${xb + w - r}Q${xb + w},${y(n)} ${xb + w},${y(n) + r}V${A - giu}Z` }));
      gruppo.append(svg("rect", { class: "presa", x, y: su, width: largo, height: A - su - giu }));
      const nome = f.da === f.a ? numero(f.da) : `${numero(f.da)}–${numero(f.a)}`;
      gruppo.onmousemove = e => suggerisci(e, `${f.vittoria ? tr("Vinte") : `${scheda.asse_x}: ${nome}`} · ${quanti(n, "partita", "partite")} (${(100 * n / totale).toLocaleString(PAESE, { maximumFractionDigits: 1 })}%)`);
      gruppo.onmouseleave = () => { $("suggerimento").hidden = true; };
      g.append(gruppo);
      if (j % ogni === 0) g.append(svg("text", { x: x + largo / 2, y: A - giu + 15, "text-anchor": "middle" }, numero(f.da)));
    });
    g.append(svg("text", { x: (sx + L - dx) / 2, y: A - 4, "text-anchor": "middle" }, scheda.asse_x));
    return el("section", { className: "grafico" }, el("h2", { textContent: serie.length > 1 ? s.label : scheda.nome }),
      el("p", { className: "spento", textContent: tr("{asse} su {n} partite", { asse: scheda.asse_y, n: numero(totale) }) }), g);
  });
  const legenda = haVittoria ? [el("p", {},
    el("span", { className: "legenda", style: "background:var(--accent2)" }), tr("Partite vinte"),
    el("span", { className: "legenda", style: "background:var(--accent)" }), tr("Partite perse"))] : [];
  return [...legenda, el("div", { className: "grafici" }, ...grafici)];
}

function suggerisci(e, testo) {
  const s = $("suggerimento");
  s.textContent = testo; s.hidden = false;
  const { width, height } = s.getBoundingClientRect();
  s.style.left = Math.max(4, Math.min(e.clientX + 12, innerWidth - width - 4)) + "px";
  s.style.top = Math.max(4, e.clientY - height - 10) + "px";
}

// ── Replay ───────────────────────────────────────────────────────────

let replay = null, posizione = 0, orologio = null, mazzoReplay = null, origineReplay = null;
const SEMI = { "♥": "c", "♦": "q", "♣": "f", "♠": "p" };

function chiudiReplay() {
  fermaReplay(); replay = null;
  $("replay").hidden = true; $("partita-vuota").hidden = false;
  $("partita-vuota").textContent = tr("Dopo un'analisi, scegli qui sopra quale partita rivedere.");
}

function apriReplay(d) {
  if (!d.mosse.length) return;
  replay = d; $("partita-vuota").hidden = true; $("replay").hidden = false;
  $("r-posizione").max = d.mosse.length;
  $("r-esito").hidden = true; $("r-salva").disabled = false;
  caricaMazzo();
  vai(0); riproduci();
}

// tutte le immagini subito, così nessuna carta compare in ritardo
let immagini = [];
function caricaMazzo() {
  const m = mazzi.find(x => x.id === $("r-mazzo").value);
  if (!m) return;
  const nomi = Object.values(SEMI).flatMap(s => ["1", 2, 3, 4, 5, 6, 7, 8, 9, 10, "J", "Q", "K"].map(v => `${v}${s}.png`));
  immagini = [...nomi, ...(m.dorso ? [m.dorso] : [])].map(n => { const i = new Image(); i.src = `carte/${m.id}/${n}`; return i; });
}

function disegnaCarta([, x, y, testo, rossa, statoCarta, angolo, coricata, conta], mazzo, misura = replay.carta) {
  const [w, h] = misura, g = svg("g");
  // la carta coricata occupa h × w: la si disegna diritta e la si gira attorno al centro
  const cx = x + (coricata ? h : w) / 2, cy = y + (coricata ? w : h) / 2;
  const gradi = angolo || (coricata ? 90 : 0);
  if (gradi) g.setAttribute("transform", `rotate(${gradi} ${cx} ${cy})`);
  const X = cx - w / 2, Y = cy - h / 2, r = w / 12;
  const rettangolo = (fill, stroke, altri = {}) => svg("rect", { x: X + .5, y: Y + .5, width: w - 1, height: h - 1, rx: r, fill, stroke, ...altri });
  const parti = /^(10|JO|[1-9AJQK])([♥♦♣♠★])$/.exec(testo), dorso = testo === "##";
  if (statoCarta === 0) {
    g.append(rettangolo("var(--feltro-vuoto)", "var(--feltro-chiaro)", { "stroke-dasharray": "4 3", "fill-opacity": .55 }));
    if (testo) g.append(svg("text", { x: cx, y: cy, "text-anchor": "middle", "dominant-baseline": "central",
      "font-size": w * .3, fill: "var(--feltro-chiaro)" }, testo));
  } else if (mazzo && ((parti && SEMI[parti[2]]) || (dorso && mazzo.dorso))) {
    // le proporzioni del mazzo dentro il posto della carta
    const lw = Math.min(w, h / mazzo.proporzione), lh = lw * mazzo.proporzione;
    const file = dorso ? mazzo.dorso : (parti[1] === "A" ? "1" : parti[1]) + SEMI[parti[2]] + ".png";
    g.append(svg("image", { x: cx - lw / 2, y: Y, width: lw, height: lh, href: `carte/${mazzo.id}/${file}` }),
      // il filo che stacca le carte sovrapposte
      svg("rect", { class: "bordo-carta", x: cx - lw / 2 + .5, y: Y + .5, width: lw - 1, height: lh - 1, rx: lw / 20 }));
  } else if (dorso) {
    g.append(rettangolo("#2a5c8a", "#1a3d5c"),
      svg("rect", { x: X + w * .12, y: Y + w * .12, width: w * .76, height: h - w * .24, rx: r / 2, fill: "none", stroke: "#7fa8cc" }));
  } else {
    const colore = rossa ? "#cc2222" : "#111111";
    g.append(rettangolo("var(--carta)", "#999"),
      svg("text", { x: X + w * .08, y: Y + w * .34, "font-size": w * .32, "font-weight": 700, fill: colore }, testo));
    if (parti) g.append(svg("text", { x: cx, y: cy + h * .14, "text-anchor": "middle", "dominant-baseline": "central", "font-size": w * .55, fill: colore }, parti[2]));
  }
  if (conta) {
    const f = Math.max(10, w * .2), lw = f * (.8 + String(conta).length * .6);
    g.append(svg("rect", { x: X + w - lw + 3, y: Y + h - f * 1.3 + 3, width: lw, height: f * 1.3, rx: f * .5, fill: "var(--feltro-vuoto)" }),
      svg("text", { x: X + w - lw / 2 + 3, y: Y + h - f * .65 + 3, "text-anchor": "middle", "dominant-baseline": "central", "font-size": f, fill: "var(--feltro-testo)" }, conta));
  }
  return g;
}

function disegnaContatore([, x, y, etichetta, valore]) {
  const [w, h] = replay.contatore, g = svg("g");
  g.append(svg("rect", { x, y, width: w, height: h, rx: 4, fill: "var(--feltro-vuoto)", stroke: "var(--feltro-chiaro)" }),
    svg("text", { x: x + w / 2, y: y + h * .28, "text-anchor": "middle", "font-size": Math.min(h * .2, w * 1.5 / Math.max(1, etichetta.length)), fill: "var(--feltro-chiaro)" }, etichetta),
    svg("text", { x: x + w / 2, y: y + h * .82, "text-anchor": "middle", "font-weight": 700, "font-size": h * .42, fill: "var(--feltro-mossa)" }, valore));
  return g;
}

function vai(n) {
  if (!replay) return;
  posizione = Math.max(0, Math.min(n, replay.mosse.length - 1));
  const { mossa, nodi } = replay.mosse[posizione];
  const mazzo = mazzi.find(m => m.id === $("r-mazzo").value);
  const tela = svg("svg", { viewBox: `0 0 ${replay.larghezza} ${replay.altezza}`, role: "img", "aria-label": tr("Tavolo: {mossa}", { mossa }) });
  tela.append(...nodi.map(x => x[0] === "n" ? disegnaContatore(x) : disegnaCarta([...x.slice(0, 8), x[contaTutte() ? 9 : 8]], mazzo)));
  $("tavolo").replaceChildren(tela);
  $("mossa").textContent = mossa;
  const ultima = replay.mosse.length - 1;
  $("r-posizione").value = posizione + 1;
  $("r-numero").textContent = `${posizione + 1} / ${ultima + 1}`;
  $("r-inizio").disabled = $("r-prima").disabled = posizione === 0;
  $("r-fine").disabled = $("r-dopo").disabled = posizione === ultima;
}

function fermaReplay() {
  clearTimeout(orologio); orologio = null;
  $("r-gioca").textContent = tr("Riproduci");
}
function riproduci() {
  if (posizione >= replay.mosse.length - 1) vai(0);
  $("r-gioca").textContent = tr("Pausa");
  const passo = () => {
    vai(posizione + 1);
    if (posizione >= replay.mosse.length - 1) fermaReplay();
    else orologio = setTimeout(passo, +$("r-velocita").value);
  };
  orologio = setTimeout(passo, +$("r-velocita").value);
}
const passoA = n => { fermaReplay(); vai(n); };
$("r-gioca").onclick = () => orologio ? fermaReplay() : riproduci();
$("r-inizio").onclick = () => passoA(0);
$("r-prima").onclick = () => passoA(posizione - 1);
$("r-dopo").onclick = () => passoA(posizione + 1);
$("r-fine").onclick = () => passoA(Infinity);
$("r-posizione").oninput = e => passoA(e.target.value - 1);
$("r-mazzo").onchange = e => { ricorda.scrivi("mazzo", e.target.value); caricaMazzo(); vai(posizione); mazzoCambiato(); };
$("r-copia").onclick = async e => {
  const icone = Object.fromEntries(Object.entries(SEMI).map(([k, v]) => [v, k]));
  const testo = mazzoReplay.map(([v, s]) => v + icone[s]).join(" "), b = e.currentTarget;
  try { await navigator.clipboard.writeText(testo); b.textContent = tr("Copiato"); }
  catch { b.textContent = tr("Copia non riuscita"); }
  setTimeout(() => { b.textContent = tr("Copia mazzo"); }, 1800);
};
$("r-salva").onclick = async () => {
  const esito = $("r-esito"), origine = origineReplay;
  $("r-salva").disabled = true;
  let testo, riuscito = true;
  try { testo = tr("Mazzo salvato: {file}", await chiedi("/api/mazzo", origine)); }
  catch (e) { testo = e.message; riuscito = false; }
  if (origine !== origineReplay) return;      // intanto si guarda un'altra partita
  esito.textContent = testo; esito.hidden = false;
  esito.classList.toggle("errore", !riuscito);
  $("r-salva").disabled = riuscito;
};
document.addEventListener("keydown", e => {
  if (!replay || $("partita").hidden || document.querySelector("dialog[open]") || e.target.matches("input, select, [role=tab]") || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key === "ArrowLeft") passoA(posizione - 1);
  else if (e.key === "ArrowRight") passoA(posizione + 1);
});

// ── Schede, avvio ────────────────────────────────────────────────────

const SCHEDE = ["log", "statistiche", "frequenze", "partita"];
function mostraScheda(nome) {
  for (const s of SCHEDE) {
    $(s).hidden = s !== nome;
    $("tab-" + s).setAttribute("aria-selected", String(s === nome));
    $("tab-" + s).tabIndex = s === nome ? 0 : -1;
  }
}
for (const s of SCHEDE) {
  $("tab-" + s).onclick = () => mostraScheda(s);
  $("tab-" + s).onkeydown = e => {
    const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!d) return;
    const altra = SCHEDE[(SCHEDE.indexOf(s) + d + SCHEDE.length) % SCHEDE.length];
    mostraScheda(altra); $("tab-" + altra).focus();
  };
}

$("cerca").oninput = mostraElenco;
$("apri-elenco").onclick = e =>
  e.currentTarget.setAttribute("aria-expanded", String(document.body.classList.toggle("elenco-aperto")));
$("spegni").onclick = async () => {
  if (inCorso && !confirm(tr("C'è un'analisi in corso: spegnendo si perde. Spegnere lo stesso?"))) return;
  giro++;
  await chiedi("/api/spegni", {}).catch(() => {});
  document.body.replaceChildren(el("div", { className: "vuoto" }, el("h1", { textContent: tr("Versione web spenta") }),
    el("p", { textContent: tr("Puoi chiudere questa scheda. Per riaprirla avvia di nuovo il programma.") })));
};
function daIndirizzo() {
  const f = decodeURIComponent(location.hash.slice(1));
  if (f === "wizard") apriWizard();
  else if (f === "partite") apriArchivio();                // archivio.js
  else if (f === "solitari") apriSolitari();               // solitari.js
  else if (f.startsWith("mio/")) apriMio(f.slice(4));      // miei_giochi.js
  else if (f !== "prova") { if (f) apriGioco(f); }
  else if (provaAperta) mostraGioco(provaAperta);          // wizard.js
  else location.replace("#wizard");                        // pagina ricaricata: la prova non c'è più
}
addEventListener("hashchange", daIndirizzo);

// quello che si cambia in un'altra finestra (carte, tema, opzioni) vale anche in questa
addEventListener("storage", e => {
  if (e.key === "tema") mettiColori(leggiTema()?.tutti);
  else if (e.key === "opzioni") opzioniPagina = null;
  else if (e.key === "mazzo") $("r-mazzo").value = e.newValue;
  else return;
  if (e.key !== "tema") mazzoCambiato();            // mano.js: ridisegna la partita aperta
});

addEventListener("DOMContentLoaded", async () => {
  try {
    const [d, m] = await Promise.all([FINESTRA_MANO ? null : caricaElenco(), chiedi("/api/mazzi")]);
    mazzi = m.mazzi;
    $("r-mazzo").replaceChildren(...mazzi.map(x => el("option", { value: x.id, textContent: x.nome })),
      el("option", { value: "", textContent: tr("Disegnate") }));
    $("r-mazzo").value = ricorda.leggi("mazzo", m.scelto);
    if ($("r-mazzo").selectedIndex < 0) $("r-mazzo").value = m.scelto;
    caricaMazzo();
    if (FINESTRA_MANO) return avviaFinestraMano();
    if (matchMedia("(max-width: 720px)").matches && !location.hash) document.body.classList.add("elenco-aperto");
    daIndirizzo();
    if (d.errori.length) console.warn(tr("Giochi non caricati:"), d.errori);
  } catch (e) { $(FINESTRA_MANO ? "m-motivo" : "conteggio").textContent = e.message; }
});
