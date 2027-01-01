"use strict";
// Il Designer del wizard: il tavolo della partita a mano con il riquadro di ogni zona, da
// trascinare. Dove cade ogni zona lo calcola web/wizard.py (tavolo); qui gli spostamenti in
// pixel si riportano nelle coordinate del Designer, come fa la finestra (ui/tableau_designer.py).

let tavoloW = null;           // l'ultima risposta: riquadri, scala, elementi, tavolo da disegnare
let scelti = [];              // nomi degli elementi scelti; l'ultimo è quello delle misure
let presaW = null;            // il trascinamento in corso
let richiestaT = 0, attesaT = null, rimandato = null;

const PASSO_GRIGLIA = 8;
const zonaDi = e => lavoroW.config.zone.find(z => z.nome === e.nome);
const minimoDi = e => e.tipo === "contatore" ? 24 : 40;
const aggancia = v => Math.round(v / PASSO_GRIGLIA) * PASSO_GRIGLIA;
const elementiScelti = () => (tavoloW?.designer ?? []).filter(e => scelti.includes(e.nome));
const inVista = () => !$("w-tavolo").hidden && !$("wizard").hidden;

// il tavolo ha la misura che avrà in partita
function areaDesigner() {
  const p = $("principale"), f = $("m-feltro");
  return { area: f.clientWidth ? [f.clientWidth, f.clientHeight] : areaChiesta ?? [p.clientWidth - 330, p.clientHeight - 140],
    forma: mazzoScelto()?.proporzione ?? 1.45 };
}

function chiediTavolo(subito = false) {
  clearTimeout(attesaT);
  if (inVista() && lavoroW) attesaT = setTimeout(aggiornaTavolo, subito ? 0 : 120);
}

async function aggiornaTavolo() {
  const mia = ++richiestaT, { config, base, cambiate } = lavoroW;
  let d;
  try { d = await chiedi("/api/wizard/tavolo", { config, base, cambiate, ...areaDesigner() }); }
  catch (e) { if (mia === richiestaT) $("d-avviso").textContent = e.message; return; }
  if (mia !== richiestaT) return;
  if (d.errori?.length) { $("d-avviso").textContent = tr("Il tavolo compare quando correggi: {errore}", { errore: d.errori[0] }); return; }
  if (presaW) { rimandato = d; return; }          // non si cambia sotto le dita
  mostraTavoloW(d);
}

// ── Disegno ──────────────────────────────────────────────────────────

function mostraTavoloW(d) {
  const attivo = document.activeElement?.closest?.("#d-feltro .zona-d")?.dataset.nome;
  tavoloW = d; rimandato = null;
  scelti = scelti.filter(n => d.riquadri[n]);
  $("d-avviso").textContent = d.avviso;
  const tela = d.tavolo ? componiTavolo(d.tavolo)
    : svg("svg", { viewBox: `0 0 ${d.larghezza} ${d.altezza}` });
  tela.removeAttribute("width"); tela.removeAttribute("height");
  tela.setAttribute("aria-label", tr("Tavolo da comporre"));
  if (d.tavolo) {                                  // le carte seguono la loro zona
    d.pezzi = {};
    d.tavolo.elementi.forEach((g, n) => (d.pezzi[d.zone[d.tavolo.carte[n][0]]] ??= []).push(g));
    for (const [k, g] of d.tavolo.vuoti) (d.pezzi[d.zone[k]] ??= []).push(g);
  }
  // sotto le cornici, poi i più grandi: un riquadro dentro un altro si può prendere
  const area = e => d.riquadri[e.nome][2] * d.riquadri[e.nome][3];
  const ordine = [...d.designer].sort((a, b) => (a.tipo !== "cornice") - (b.tipo !== "cornice") || area(b) - area(a));
  d.gruppi = {};
  for (const e of ordine) {
    const g = svg("g", { class: "zona-d", tabindex: 0, role: "button", "data-nome": e.nome, "aria-label": `${e.label}, ${nomeTipo(e)}` });
    g.append(svg("title", {}, `${e.label} (${e.nome})`), svg("rect", { class: "bordo-d", rx: 6 }),
      svg("text", { class: "nome-d" }, d.tavolo ? "" : e.label), svg("rect", { class: "angolo-d", width: 14, height: 14, rx: 3 }));
    d.gruppi[e.nome] = g;
    mettiRiquadro(e.nome, d.riquadri[e.nome]);
    tela.append(g);
  }
  d.tela = tela;
  $("d-feltro").replaceChildren(tela);
  $("d-feltro").classList.toggle("schema", !d.tavolo);
  segnaScelti();
  if (attivo) d.gruppi[attivo]?.focus({ preventScroll: true });
}

const nomeTipo = e => e.tipo === "pulsante" ? "pulsante" : e.props?.tipo_zona ?? e.tipo;

function mettiRiquadro(nome, [x, y, w, h]) {
  const [, bordo, testo, angolo] = tavoloW.gruppi[nome].children;
  for (const [k, v] of Object.entries({ x: x - 3, y: y - 3, width: w + 6, height: h + 6 })) bordo.setAttribute(k, v);
  testo.setAttribute("x", x + 4); testo.setAttribute("y", y + 10);
  angolo.setAttribute("x", x + w - 10); angolo.setAttribute("y", y + h - 10);
}

function segnaScelti() {
  for (const [nome, g] of Object.entries(tavoloW.gruppi)) {
    g.classList.toggle("scelta-d", scelti.includes(nome));
    g.setAttribute("aria-pressed", String(scelti.includes(nome)));
  }
  misureW();
}
function scegliW(nomi) { scelti = nomi; segnaScelti(); }

// ── Misure dell'elemento scelto e allineamenti ───────────────────────

function misureW() {
  const e = tavoloW.designer.find(x => x.nome === scelti.at(-1)), quanti = scelti.length;
  for (const o of $("d-allinea").options) o.disabled = quanti < +(o.dataset.servono ?? 0);
  $("d-allinea").disabled = quanti < 2;
  const suo = document.activeElement?.closest("#d-misure") && document.activeElement.id;
  const elimina = el("button", { type: "button", textContent: tr("Elimina"), title: tr("Toglie dal tavolo e dal passo 2 (tasto Canc); un pulsante porta via la sua regola"), onclick: () => togliElementi(scelti) });
  if (!e || quanti > 1) {
    $("d-misure").replaceChildren(...(e ? [elimina] : []), el("p", { className: "spento", textContent: quanti > 1
      ? tr("{quanti} zone scelte: trascinandone una si spostano insieme. Con «Allinea…» le metti in fila.", { quanti })
      : tr("Trascina un widget dalla palette per aggiungere una zona o un pulsante. Trascina una zona per spostarla, l'angolo in basso a destra per cambiarne la misura. Con Maiusc o Ctrl ne scegli più d'una; con le frecce la sposti di poco.") }));
    return;
  }
  const campo = (nome, valore, cambia, min = 0, max = 4000) => {
    const id = "d-" + nome.replace(/\W/g, "");
    return el("div", { className: "campo-w" }, el("label", { htmlFor: id, textContent: nome }),
      el("input", { id, type: "number", min, max, step: 1, value: valore, onchange: ev => {
        const v = ev.target.valueAsNumber;
        if (Number.isFinite(v)) cambiaDisegno(() => cambia(Math.max(min, Math.min(max, Math.round(v)))));
        else ev.target.value = valore;
      } }));
  };
  const riquadro = (nome, c) => {
    c.id = "d-" + nome;
    return el("div", { className: "campo-w" }, el("label", { htmlFor: c.id, textContent: nome }), c);
  };
  const testo = (nome, valore, cambia) => riquadro(nome, el("input", { type: "text", value: valore, spellcheck: false, autocomplete: "off", onchange: ev => cambia(ev.target.value.trim(), ev.target) }));
  const scelta = (nome, valore, voci, cambia) => {
    const c = el("select", { onchange: ev => cambiaDisegno(() => cambia(ev.target.value)) }, ...voci.map(([t, v]) => el("option", { value: v, textContent: t })));
    if (!voci.some(([, v]) => v === valore)) c.prepend(el("option", { value: valore, textContent: valore || tr("(nessuna)") }));
    c.value = valore;
    return riquadro(nome, c);
  };
  const z = zonaDi(e), p = e.props ??= {}, campi = [];
  if (z) campi.push(testo(tr("Nome"), e.nome, (v, c) => {
    if (!/^[A-Za-z_]\w*$/.test(v) || tavoloW.designer.some(x => x !== e && x.nome === v) || lavoroW.config.zone.some(x => x !== z && x.nome === v)) {
      c.value = e.nome; attivita(tr("Il nome di una zona ha solo lettere, cifre e _, e non si ripete.")); return;
    }
    cambiaDisegno(() => { e.nome = z.nome = v; scelti = [v]; });
    aggiornaZoneNote();
  }));
  campi.push(testo(z ? tr("Etichetta") : tr("Scritta"), e.label, v => cambiaDisegno(() => { e.label = v || e.nome; if (z) z.etichetta = v; })));
  if (e.tipo === "pulsante") {
    const mosse = lavoroW.config.mosse, sua = mosse.find(x => chiaveRegola(x.nome) === azioneDi(e));
    campi.push(scelta(tr("Regola"), sua?.nome ?? p.azione ?? "", mosse.map(x => [x.nome, x.nome]), v => { p.azione = v; }),
      el("button", { type: "button", textContent: tr("Configura…"), title: tr("Scegli che cosa fa il pulsante e su quali zone: la regola e le zone che mancano vengono create"), onclick: () => configuraPulsante(e.nome) }),
      ...(sua ? [el("button", { type: "button", textContent: tr("Vedi la regola"), onclick: () => vaiAlPasso("mosse") })] : []));
  }
  if (e.tipo === "contatore") campi.push(scelta(tr("Conta"), p.conta ?? "a_mano", rispostaW?.conteggi ?? [], v => { p.conta = v; if (z) z.conta = v; }));
  if ("n" in p && !("n_cols" in p) && z && vocab.tipi.pile.includes(z.tipo)) campi.push(campo(tr("Pile"), p.n, v => { p.n = z.n = v; }, 1, 104));
  if ("n_picchi" in p) campi.push(campo(tr("Picchi"), p.n_picchi, v => { p.n_picchi = v; }, 1, 52));
  if ("n_righe" in p) campi.push(campo(tr("File¦righe"), p.n_righe, v => { p.n_righe = v; }, 1, 52));
  const m = minimoDi(e);
  campi.push(
    campo("X", e.x, v => { e.x = v; libera(e); }), campo("Y", e.y, v => { e.y = v; libera(e); }),
    campo(tr("Larghezza"), e.w, v => { e.w = v; }, m), campo(tr("Altezza"), e.h, v => { e.h = v; }, m));
  if ("n_cols" in p) {
    const pile = () => {                           // la griglia piena: valgono anche per la riga della zona
      if ("n" in p) { p.n = p.n_cols * p.n_rows; if (z && vocab.tipi.pile.includes(z.tipo)) z.n = p.n; }
    };
    campi.push(campo(tr("Colonne"), p.n_cols, v => { p.n_cols = v; pile(); }, 1, 52), campo(tr("Righe"), p.n_rows, v => { p.n_rows = v; pile(); }, 1, 52));
  }
  for (const [k, nome] of [["flip_h", tr("Specchio destra/sinistra")], ["flip_v", tr("Specchio alto/basso")]]) if (k in p) {
    campi.push(el("label", {}, el("input", { type: "checkbox", checked: !!p[k], onchange: ev => cambiaDisegno(() => { p[k] = +ev.target.checked; }) }), nome));
  }
  $("d-misure").replaceChildren(el("strong", { textContent: e.label }), el("span", { className: "spento", textContent: nomeTipo(e) }), ...campi, elimina);
  if (suo) $(suo)?.focus();
}

const libera = e => { if (e.tipo === "pulsante") (e.props ??= {}).libero = true; };

// ogni modifica del tavolo: gli elementi mostrati diventano quelli del gioco
function cambiaDisegno(cambia) {
  modifica(() => {
    cambia();
    // le posizioni contano solo tra loro: si sposta tutto, così nessuna è negativa
    for (const k of ["x", "y"]) {
      const fuori = Math.min(0, ...tavoloW.designer.map(e => e[k]));
      if (fuori) for (const e of tavoloW.designer) e[k] -= fuori;
      tavoloW.origine[k === "x" ? 0 : 1] -= fuori;
    }
    lavoroW.config.designer = copia(tavoloW.designer);
    lavoroW.base = null;                           // il disegno del gioco aperto non vale più
  }, passoW === "tavolo" && !document.activeElement?.closest("#w-campi"));
}

$("d-allinea").onchange = e => {
  const come = e.target.value, z = elementiScelti();
  e.target.value = "";
  if (z.length < 2) return;
  const min = k => Math.min(...z.map(x => x[k])), max = (k, l) => Math.max(...z.map(x => x[k] + x[l]));
  const sin = min("x"), alto = min("y"), des = max("x", "w"), basso = max("y", "h");
  const larga = Math.max(...z.map(x => x.w)), alta = Math.max(...z.map(x => x.h));
  const distribuisci = (k, l) => {
    const fila = [...z].sort((a, b) => a[k] - b[k]), spazio = (max(k, l) - fila[0][k] - fila.reduce((t, x) => t + x[l], 0)) / (fila.length - 1);
    let qui = fila[0][k];
    for (const x of fila) { x[k] = Math.round(qui); qui += x[l] + spazio; }
  };
  const fa = { alto: x => { x.y = alto; }, basso: x => { x.y = basso - x.h; }, sinistra: x => { x.x = sin; }, destra: x => { x.x = des - x.w; },
    centro_o: x => { x.x = Math.round((sin + des - x.w) / 2); }, centro_v: x => { x.y = Math.round((alto + basso - x.h) / 2); },
    larghezza: x => { x.w = larga; }, altezza: x => { x.h = alta; } }[come];
  cambiaDisegno(() => {
    if (come === "distr_o") distribuisci("x", "w"); else if (come === "distr_v") distribuisci("y", "h"); else z.forEach(fa);
    z.forEach(libera);
  });
};
$("d-automatico").onclick = () => {
  scelti = [];
  modifica(() => { lavoroW.config.designer = []; lavoroW.base = null; }, passoW === "tavolo");
};

// ── Mouse, dita, tastiera ────────────────────────────────────────────

const puntoW = e => new DOMPoint(e.clientX, e.clientY).matrixTransform(tavoloW.tela.getScreenCTM().inverse());

$("d-feltro").addEventListener("pointerdown", e => {
  if (!tavoloW || presaW || e.button !== 0) return;
  const g = e.target.closest(".zona-d");
  if (!g) return scegliW([]);
  const nome = g.dataset.nome, tante = e.shiftKey || e.ctrlKey || e.metaKey;
  e.preventDefault(); g.focus({ preventScroll: true });
  if (tante) return scegliW(scelti.includes(nome) ? scelti.filter(n => n !== nome) : [...scelti, nome]);
  const misura = e.target.classList.contains("angolo-d"), solo = !scelti.includes(nome);
  if (solo || misura) scegliW([nome]);
  else scegliW([...scelti.filter(n => n !== nome), nome]);
  presaW = { nome, misura, solo, p: puntoW(e), dito: e.pointerId, mosso: false,
    prima: Object.fromEntries(scelti.map(n => [n, tavoloW.riquadri[n]])) };
  $("d-feltro").setPointerCapture(e.pointerId);
});

function spostati(e) {
  const p = puntoW(e), dx = p.x - presaW.p.x, dy = p.y - presaW.p.y;
  return Object.entries(presaW.prima).map(([n, [x, y, w, h]]) => [n, presaW.misura
    ? [x, y, Math.max(12, w + dx), Math.max(12, h + dy)] : [x + dx, y + dy, w, h], dx, dy]);
}

$("d-feltro").addEventListener("pointermove", e => {
  if (!presaW || e.pointerId !== presaW.dito) return;
  const nuovi = spostati(e);
  if (!presaW.mosso && Math.abs(nuovi[0][2]) + Math.abs(nuovi[0][3]) <= 4) return;
  presaW.mosso = true;
  for (const [n, r, dx, dy] of nuovi) {
    mettiRiquadro(n, r);
    if (!presaW.misura) for (const g of tavoloW.pezzi?.[n] ?? []) g.style.translate = `${dx}px ${dy}px`;
  }
});

function lasciaW() {
  presaW = null;
  if (rimandato) mostraTavoloW(rimandato);
}
$("d-feltro").addEventListener("pointerup", e => {
  if (!presaW || e.pointerId !== presaW.dito) return;
  const { mosso, misura, nome, prima } = presaW;
  if (!mosso) { scegliW([nome]); return lasciaW(); }
  const { sx, sy, origine, cima, designer } = tavoloW, nuovi = spostati(e);
  presaW = null; rimandato = null;
  cambiaDisegno(() => {
    for (const [n, r] of nuovi) {
      const x = designer.find(z => z.nome === n), [x0, y0, w0, h0] = prima[n];
      if (misura) {
        x.w = Math.max(minimoDi(x), aggancia(x.w + (r[2] - w0) * sx));
        x.h = Math.max(minimoDi(x), aggancia(x.h + (r[3] - h0) * (x.tipo === "contatore" ? tavoloW.sh : sy)));
      } else if (x.tipo === "pulsante") {          // posto assoluto: la partita poteva averlo messo altrove
        x.x = Math.round(origine[0] + (r[0] - cima[0]) * sx); x.y = Math.round(origine[1] + (r[1] - cima[1]) * sy);
        libera(x);
      } else { x.x += Math.round((r[0] - x0) * sx); x.y += Math.round((r[1] - y0) * sy); }
    }
    const capo = designer.find(z => z.nome === nome);
    if (!misura && capo.tipo !== "pulsante") {     // il gruppo si aggancia insieme: le distanze restano
      const dx = aggancia(capo.x) - capo.x, dy = aggancia(capo.y) - capo.y;
      for (const [n] of nuovi) { const x = designer.find(z => z.nome === n); x.x += dx; x.y += dy; }
    }
  });
});
$("d-feltro").addEventListener("pointercancel", () => {
  if (!presaW) return;
  const d = rimandato ?? tavoloW;
  presaW = null; mostraTavoloW(d);
});

$("d-feltro").addEventListener("keydown", e => {
  const nome = e.target.closest(".zona-d")?.dataset.nome;
  if (!nome || presaW) return;
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); return scegliW(e.shiftKey ? [...scelti.filter(n => n !== nome), nome] : [nome]); }
  if (e.key === "Escape") return scegliW([]);
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); return togliElementi(scelti.includes(nome) ? scelti : [nome]); }
  const passo = e.shiftKey ? 1 : PASSO_GRIGLIA, v = { ArrowLeft: [-passo, 0], ArrowRight: [passo, 0], ArrowUp: [0, -passo], ArrowDown: [0, passo] }[e.key];
  if (!v) return;
  e.preventDefault();
  if (!scelti.includes(nome)) scegliW([nome]);
  cambiaDisegno(() => { for (const x of elementiScelti()) { x.x += v[0]; x.y += v[1]; libera(x); } });
  misureW();
});
