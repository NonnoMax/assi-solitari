"use strict";
// Il wizard: la configurazione del gioco sta qui, web/wizard.py la completa e ne scrive il codice.
// Ogni modifica la rimanda intera; «Prova il gioco» apre il risultato nella scheda dei giochi.

let vocab = null;             // voci delle tendine e spiegazioni dei campi
let lavoroW = null;           // { config, base, note, cambiate, toccato }
let passoW = "gioco";
let rispostaW = null;         // l'ultima risposta di Python
let richiestaW = 0;           // conta solo la risposta all'ultima modifica
let provaAperta = null;       // la scheda del gioco in prova
let sezioneAperta = 0;        // della descrizione
const primaW = [];            // per «Annulla modifica»

const copia = x => JSON.parse(JSON.stringify(x));
const modelloW = () => vocab.modelli[lavoroW.config.meta.bt] ?? vocab.modelli[0];

// ── Bozza: resta nel browser finché non se ne comincia un'altra ──────

function salvaBozza() { ricorda.scrivi("wizard", JSON.stringify(lavoroW)); }
function leggiBozza() {
  try {
    const b = JSON.parse(ricorda.leggi("wizard", "null"));
    return b?.config?.meta && Array.isArray(b.config.zone) ? b : null;
  } catch { return null; }
}
const daNuovo = () => ({ config: copia(vocab.nuovo), base: null, note: [], cambiate: [], toccato: false, salvato: null });

function modifica(cambia, ridisegna = false) {
  primaW.push(JSON.stringify(lavoroW));
  if (primaW.length > 60) primaW.shift();
  cambia(); lavoroW.toccato = true;
  salvaBozza();
  if (ridisegna) mostraPasso();
  $("w-annulla").disabled = false;
  genera();
}

async function genera() {
  richiestaT++;                                    // un tavolo chiesto prima di questa modifica non vale
  const mia = ++richiestaW, { config, base, cambiate } = lavoroW;
  let r;
  try { r = await chiedi("/api/wizard/genera", { config, base, cambiate }); }
  catch (e) { r = { errori: [e.message] }; }
  if (mia !== richiestaW) return;
  rispostaW = r;
  if (r.designer) { lavoroW.config.designer = r.designer; lavoroW.cambiate = []; }
  if (r.nome) {
    lavoroW.config.meta.nome = r.nome;
    const c = $("w-campi").querySelector('[data-campo="meta.nome"]');
    if (c && c !== document.activeElement) c.value = r.nome;
  }
  salvaBozza();
  mostraRisposta();
  chiediTavolo();
}

function mostraRisposta() {
  const r = rispostaW;
  $("w-nome").textContent = lavoroW.config.meta.nome || tr("Gioco nuovo");
  const parti = [];
  const gruppo = (titolo, voci, aPosto) => parti.push(el("h2", { textContent: titolo }),
    voci.length ? el("ul", {}, ...voci) : el("p", { className: "t-win", textContent: "✓ " + aPosto }));
  const vai = (testo, azione) => el("li", {}, el("button", { type: "button", className: "come-testo", textContent: testo, onclick: azione }));
  let n = r.errori.length;
  if (n) gruppo(tr("Da correggere"), r.errori.map(t => el("li", { className: "errore", textContent: t })));
  else {
    const { descrizione, configurazione, codice } = r.manca;
    n = descrizione.length + configurazione.length + codice.length;
    gruppo(tr("Configurazione"), configurazione.map(t => el("li", { textContent: t })), tr("Nessun problema nella configurazione."));
    gruppo(tr("Regole che il wizard non sa scrivere"), codice.map(([riga, t]) => vai(tr("riga {riga}: {testo}", { riga, testo: t }), () => mostraCodice(riga))),
      tr("Il wizard ha scritto tutto il codice."));
    gruppo(tr("Descrizione (passo 1)"), descrizione.map(t => vai(t, () => { sezioneAperta = sezioneDi(t); vaiAlPasso("gioco"); })),
      tr("Tutte le voci sono compilate."));
  }
  if (lavoroW.note.length) gruppo(tr("Note sul gioco aperto"), lavoroW.note.map(t => el("li", { textContent: t })));
  $("w-resta").replaceChildren(...parti);
  $("w-tab-resta").textContent = n ? tr("Cosa resta da fare ({n})", { n }) : tr("Cosa resta da fare ✓");
  if ($("w-predefinito") && !r.errori.length) $("w-predefinito").checked = r.predefinito;
  $("w-codice").textContent = r.codice || tr("Il codice compare quando la configurazione è corretta.");
  // quello che Python calcola dentro le righe
  document.querySelectorAll("#w-campi [data-frase]").forEach(p => { p.textContent = r.frasi?.[p.dataset.frase] ?? ""; });
  for (const [i, quante] of Object.entries(r.resti ?? {})) {
    const c = $("w-campi").querySelector(`[data-resto="${i}"]`);
    if (c) { c.value = quante ?? ""; c.placeholder = tr("dipende"); }
  }
}

const sezioneDi = testo => Math.max(0, vocab.descrizione.findIndex(s => s.voci.some(v => testo.includes(tr("«{nome}»", { nome: v.etichetta })))));

function mostraCodice(riga) {
  schedaW("codice");
  const c = $("w-codice"), testo = c.firstChild, righe = testo.data.split("\n");
  const da = righe.slice(0, riga - 1).reduce((t, x) => t + x.length + 1, 0), r = document.createRange();
  r.setStart(testo, da); r.setEnd(testo, da + righe[riga - 1].length);
  getSelection().removeAllRanges(); getSelection().addRange(r);
  c.scrollTop += r.getBoundingClientRect().top - c.getBoundingClientRect().top - c.clientHeight / 3;
}

function schedaW(quale) {
  for (const s of ["resta", "tavolo", "codice"]) {
    $("w-" + s).hidden = s !== quale;
    $("w-tab-" + s).setAttribute("aria-selected", String(s === quale));
  }
  document.querySelector(".w-corpo").classList.toggle("col-tavolo", quale === "tavolo");
  if (quale === "tavolo") chiediTavolo(true);
}
$("w-tab-tavolo").onclick = () => schedaW("tavolo");
$("w-tab-resta").onclick = () => schedaW("resta");
$("w-tab-codice").onclick = () => schedaW("codice");

// ── Campi ────────────────────────────────────────────────────────────

let contatoreCampi = 0;
// un campo con il suo nome sopra; `d`: { campo, nome, tipo, voci, min, max, larga, suCambio, ridisegna }
function campoW(oggetto, chiave, d) {
  const voci = d.voci ?? vocab.voci[d.campo], id = "w-c" + ++contatoreCampi;
  const valore = oggetto[chiave];
  let c;
  if (d.tipo === "casella") c = el("input", { type: "checkbox", checked: !!valore });
  else if (d.tipo === "numero") c = el("input", { type: "number", min: d.min, max: d.max, step: 1, value: valore ?? "" });
  else if (d.tipo === "scelta") {
    c = el("select", {}, ...voci.map(x => el("option", { value: x.v, title: x.d, textContent: (x.nome ?? x.v) + (x.a_mano ? "  (" + tr("a mano") + ")" : "") })));
    c.value = valore ?? voci[0].v;
  } else {
    c = el("input", { type: "text", value: valore ?? "", autocomplete: "off", spellcheck: false });
    if (voci) c.setAttribute("list", elencoVoci(d.campo, voci));
    if (d.elenco) c.setAttribute("list", d.elenco);
  }
  c.id = id; c.dataset.campo = d.campo; c.disabled = !!d.spento;
  if (d.larga) c.style.width = d.larga + "ch";
  c.onchange = () => {
    let v = c.type === "checkbox" ? c.checked : d.tipo === "numero" ? c.valueAsNumber : c.value;
    if (d.tipo === "numero" && !Number.isFinite(v)) v = d.min ?? 0;
    const prima = oggetto[chiave];
    modifica(() => { oggetto[chiave] = v; d.suCambio?.(v, prima); }, d.ridisegna);
    spiega(c, d);
  };
  c.addEventListener("focus", () => spiega(c, d));
  return el("div", { className: "campo-w" + (d.tipo === "casella" ? " casella" : "") }, el("label", { htmlFor: id, textContent: d.nome }), c);
}

// le voci di un campo dove si può anche scrivere
function elencoVoci(campo, voci) {
  const id = "w-voci-" + campo.replace(".", "-");
  if (!$(id)) document.body.append(el("datalist", { id }, ...voci.map(x => el("option", { value: x.v, label: x.d }))));
  return id;
}
function aggiornaZoneNote() {
  $("w-zone-note")?.remove();
  document.body.append(el("datalist", { id: "w-zone-note" }, ...lavoroW.config.zone.map(z => el("option", { value: z.nome, label: z.etichetta }))));
}

function spiega(c, d) {
  const voci = d.voci ?? vocab.voci[d.campo], aiuto = vocab.aiuti[d.campo];
  const parti = [el("h2", { textContent: d.nome })];
  if (aiuto) parti.push(el("p", { textContent: aiuto }));
  const riga = x => {
    const li = el("li", {}, el("code", { textContent: x.nome ?? (x.v || "(vuoto)") }), x.d ? ": " + x.d : "");
    if (x.par) li.append(el("br"), el("em", { textContent: tr("Parametro: {par}", x) }));
    if (x.a_mano) li.append(el("br"), el("em", { className: "t-amber", textContent: tr("Il wizard non scrive il codice per questa voce.") }));
    return li;
  };
  if (voci) {
    const scelta = voci.find(x => x.v === c.value);
    if (scelta?.d) parti.push(el("ul", { className: "scelta" }, riga(scelta)));
    if (voci.length > 1 && voci.some(x => x.d)) parti.push(el("details", {}, el("summary", { textContent: tr("Tutte le voci ({n})", { n: voci.length }) }), el("ul", {}, ...voci.map(riga))));
  }
  if (d.campo === "mosse.param") parti.push(...parametriDi(d.riga));
  $("w-spiega").replaceChildren(...parti);
  $("w-spiega").scrollTop = 0;
}
// che cosa vuol dire «parametro» con le voci scelte nella riga
function parametriDi(m) {
  const usate = [["mosse.da", m.da], ["mosse.condizione", m.condizione], ...(m.op ? [["mosse.condizione", m.condizione2]] : []), ["mosse.effetto", m.effetto]]
    .map(([campo, v]) => vocab.voci[campo].find(x => x.v === v)).filter(x => x?.par);
  return usate.length ? [el("ul", { className: "scelta" }, ...usate.map(x => el("li", {}, el("code", { textContent: x.v }), ": " + x.par)))]
    : [el("p", { className: "spento", textContent: tr("Le voci scelte in questa riga non richiedono un parametro.") })];
}

// ── Righe: zone, distribuzione, mosse, fine partita, parametri ───────

const zoneW = { elenco: "w-zone-note", larga: 16 };
const RIGHE_W = {
  zone: { chiave: "nome", aggiungi: tr("Aggiungi una zona"), campi: (z, i) => {
    const tocca = () => { if (!lavoroW.cambiate.includes(z.nome)) lavoroW.cambiate.push(z.nome); };
    const cambiaTavolo = () => { tocca(); lavoroW.base = null; };       // il disegno del gioco aperto non vale più
    return [
      campoW(z, "nome", { campo: "zone.nome", nome: tr("Nome"), larga: 14, suCambio: (dopo, prima) => {
        for (const e of lavoroW.config.designer) if (e.nome === prima && e.tipo !== "pulsante") e.nome = dopo;
        cambiaTavolo(); aggiornaZoneNote();
      } }),
      campoW(z, "tipo", { campo: "zone.tipo", nome: tr("Tipo"), tipo: "scelta", ridisegna: true, suCambio: cambiaTavolo }),
      campoW(z, "etichetta", { campo: "zone.etichetta", nome: tr("Etichetta"), larga: 16, suCambio: tocca }),
      ...(vocab.tipi.pile.includes(z.tipo) ? [campoW(z, "n", { campo: "zone.n", nome: tr("Pile"), tipo: "numero", min: 1, max: 104, suCambio: cambiaTavolo })] : []),
      ...(z.tipo === "contatore" ? [campoW(z, "conta", { campo: "zone.conta", nome: tr("Conta"), larga: 22, suCambio: tocca })] : []),
      ...(z.tipo === "cornice" ? [campoW(z, "lati", { campo: "zone.lati", nome: tr("Lati"), larga: 30, suCambio: cambiaTavolo })] : []),
      ...(vocab.tipi.disposizione.includes(z.tipo) ? [campoW(z, "disposizione", { campo: "zone.disposizione", nome: tr("Disposizione"), larga: 14, suCambio: cambiaTavolo })] : []),
      ...(vocab.tipi.sistemate.includes(z.tipo) ? [campoW(z, "sistemate", { campo: "zone.sistemate", nome: tr("Sistemate"), tipo: "casella" })] : []),
    ];
  } },
  distrib: { aggiungi: tr("Aggiungi un passo"), campi: (d, i) => {
    const carte = campoW(d, "carte", { campo: "distrib.carte", nome: tr("Carte"), tipo: "numero", min: 1, max: 104, spento: d.schema === "resto" });
    if (d.schema === "resto") {
      Object.assign(carte.lastChild, { value: rispostaW?.resti?.[i] ?? "", placeholder: tr("dipende"), title: tr("Calcolate: le carte non ancora distribuite") });
      carte.lastChild.dataset.resto = i;
    }
    return [campoW(d, "zona", { campo: "distrib.zona", nome: tr("Zona"), ...zoneW }),
      campoW(d, "schema", { campo: "distribuzione.schema", nome: tr("Schema"), tipo: "scelta", ridisegna: true }), carte,
      campoW(d, "coperte", { campo: "distribuzione.coperte", nome: tr("Coperte"), tipo: "scelta" }),
      campoW(d, "scelte", { campo: "distrib.scelte", nome: tr("Scelte"), larga: 18 })];
  } },
  mosse: { chiave: "nome", aggiungi: tr("Aggiungi una mossa"), campi: (m, i) => [
    campoW(m, "nome", { campo: "mosse.nome", nome: tr("Nome"), larga: 18, suCambio: regolaRinominata }),
    campoW(m, "da", { campo: "mosse.da", nome: tr("Da"), tipo: "scelta" }),
    campoW(m, "da_zona", { campo: "mosse.da_zona", nome: tr("Zona di partenza"), ...zoneW }),
    campoW(m, "a", { campo: "mosse.a", nome: "A", tipo: "scelta" }),
    campoW(m, "a_zona", { campo: "mosse.a_zona", nome: tr("Zona di arrivo"), ...zoneW }),
    el("div", { className: "a-capo" }),
    campoW(m, "condizione", { campo: "mosse.condizione", nome: tr("Se"), tipo: "scelta" }),
    campoW(m, "op", { campo: "mosse.op", nome: "o / e", tipo: "scelta", ridisegna: true }),
    ...(m.op ? [campoW(m, "condizione2", { campo: "mosse.condizione", nome: tr("Seconda condizione"), tipo: "scelta" })] : []),
    campoW(m, "param", { campo: "mosse.param", nome: tr("Parametro"), larga: 14, riga: m }),
    campoW(m, "effetto", { campo: "mosse.effetto", nome: tr("Effetto"), tipo: "scelta" }),
    el("p", { className: "frase spento", "data-frase": i, textContent: rispostaW?.frasi?.[i] ?? "" }),
  ] },
  fine: { aggiungi: tr("Aggiungi una condizione"), campi: f => [
    campoW(f, "esito", { campo: "fine.esito", nome: tr("Esito"), tipo: "scelta" }),
    campoW(f, "tipo", { campo: "fine.tipo", nome: tr("Quando"), tipo: "scelta" }),
    campoW(f, "zona", { campo: "fine.zona", nome: tr("Zona o valore"), ...zoneW })] },
  params: { chiave: "chiave", aggiungi: tr("Aggiungi un parametro"),
    nascosta: p => p.chiave === "lookahead_max" && !modelloW().lk,
    campi: p => [
      campoW(p, "chiave", { campo: "params.chiave", nome: tr("Chiave"), larga: 16 }),
      campoW(p, "etichetta", { campo: "params.etichetta", nome: tr("Etichetta"), larga: 18 }),
      campoW(p, "tipo", { campo: "params.tipo", nome: tr("Tipo"), tipo: "scelta", ridisegna: true, suCambio: t => { p.default = { intero: 1, booleano: false }[t] ?? "opzione1"; } }),
      p.tipo === "booleano" ? campoW(p, "default", { campo: "params.default", nome: tr("Predefinito"), tipo: "casella" })
        : campoW(p, "default", { campo: "params.default", nome: tr("Predefinito"), larga: 12, ...(p.tipo === "intero" ? { tipo: "numero" } : {}) }),
      ...(p.tipo === "intero" ? [
        campoW(p, "min", { campo: "params.min", nome: tr("Minimo"), tipo: "numero", min: 0 }),
        campoW(p, "max", { campo: "params.max", nome: tr("Massimo"), tipo: "numero", min: 0 })] : [])] },
};

function nomeLibero(nome, usati) {
  if (!usati.includes(nome)) return nome;
  const base = nome.replace(/_\d+$/, "");
  for (let n = 2; ; n++) if (!usati.includes(`${base}_${n}`)) return `${base}_${n}`;
}

function elencoRighe(quali) {
  const d = RIGHE_W[quali], righe = lavoroW.config[quali];
  const inserisci = (nuova, dove) => modifica(() => {
    if (d.chiave) nuova[d.chiave] = nomeLibero(nuova[d.chiave], righe.map(r => r[d.chiave]));
    righe.splice(dove, 0, nuova);
    if (quali === "zone") { lavoroW.base = null; aggiornaZoneNote(); }
  }, true);
  const blocchi = righe.map((r, i) => {
    if (d.nascosta?.(r)) return null;
    const tasto = (testo, titolo, onclick, spento = false) =>
      el("button", { type: "button", textContent: testo, title: titolo, disabled: spento, onclick, "aria-label": `${titolo}: ${r[d.chiave] ?? tr("riga {n}", { n: i + 1 })}` });
    const sposta = passo => modifica(() => { righe.splice(i + passo, 0, ...righe.splice(i, 1)); }, true);
    return el("li", { className: "riga-w" }, el("div", { className: "tasti" },
      tasto("▲", tr("Sposta su"), () => sposta(-1), !i), tasto("▼", tr("Sposta giù"), () => sposta(1), i === righe.length - 1),
      tasto("⧉", tr("Duplica"), () => inserisci(copia(r), i + 1)),
      tasto("✕", tr("Togli"), () => modifica(() => {
        righe.splice(i, 1);
        if (quali === "mosse") regolaTolta(r.nome);
        if (quali === "zone") { lavoroW.base = null; aggiornaZoneNote(); }
      }, true))), el("div", { className: "campi-w" }, ...d.campi(r, i)));
  }).filter(Boolean);
  return [blocchi.length ? el("ol", { className: "righe-w" }, ...blocchi) : el("p", { className: "spento", textContent: tr("Nessuna riga.") }),
    el("button", { type: "button", textContent: "+ " + d.aggiungi, onclick: () => inserisci(copia(vocab.righe[quali]), righe.length) })];
}

// ── Passi ────────────────────────────────────────────────────────────

const PASSI_W = {
  gioco() {
    const m = lavoroW.config.meta, entrambi = m.m40 && m.m52;
    const semi = { c: "♥", q: "♦", f: "♣", p: "♠" };
    return [
      el("div", { className: "campi-w" }, campoW(m, "nome", { campo: "meta.nome", nome: tr("Nome"), larga: 28 })),
      el("div", { className: "campi-w" },
        campoW(m, "m52", { campo: "meta.m52", nome: tr("52 carte"), tipo: "casella", ridisegna: true }),
        campoW(m, "m40", { campo: "meta.m40", nome: tr("40 carte"), tipo: "casella", ridisegna: true }),
        ...(entrambi ? [campoW(m, "mazzo_def", { campo: "meta.mazzo_def", nome: tr("Predefinito"), tipo: "scelta", voci: ["52 carte", "40 carte"].map(v => ({ v, nome: tr(v), d: "" })) })] : []),
        campoW(m, "n_mazzi", { campo: "meta.n_mazzi", nome: tr("Mazzi"), tipo: "numero", min: 1, max: 8 }),
        ...Object.entries(semi).map(([s, nome]) => campoW({ [s]: m.semi.includes(s) }, s, { campo: "meta.semi", nome, tipo: "casella",
          suCambio: si => { m.semi = Object.keys(semi).filter(x => x === s ? si : m.semi.includes(x)).join(""); } })),
        campoW(m, "senza", { campo: "meta.senza", nome: tr("Senza i valori"), larga: 12 }),
        campoW(m, "jolly", { campo: "meta.jolly", nome: tr("Jolly"), tipo: "numero", min: 0, max: 8 }),
        campoW(m, "forza", { campo: "meta.forza", nome: tr("Valori in punti"), larga: 8 }),
        campoW(m, "doppio", { campo: "meta.doppio", nome: tr("Due mazzi senza Assi"), tipo: "casella" }),
        campoW(m, "gioc", { campo: "meta.gioc", nome: tr("Giocatori"), tipo: "numero", min: 1, max: 4 }),
        campoW(m, "genere", { campo: "meta.genere", nome: tr("Genere"), tipo: "scelta", voci: vocab.generi })),
      el("h2", { textContent: tr("Descrizione") }), ...descrizioneW()];
  },
  tavolo() {
    return [casellaPredefinito(), ...elencoRighe("zone"), el("p", { className: "spento", textContent: !lavoroW.config.zone.length ? tr("Trascina un widget dalla palette al tavolo, o aggiungi qui una riga.") : lavoroW.base
      ? tr("Nella ripetizione delle partite il tavolo si disegna come in {base}, finché non cambi le zone o il tavolo.", { base: lavoroW.base })
      : lavoroW.config.designer.length ? tr("Le zone nuove finiscono sotto le altre: trascinale nel tavolo dove le vuoi.")
        : tr("La posizione delle zone la sceglie il programma: per cambiarla trascinale nel tavolo.") })];
  },
  distribuzione: () => elencoRighe("distrib"),
  mosse: () => elencoRighe("mosse"),
  fine: () => elencoRighe("fine"),
  strategia() {
    const m = lavoroW.config.meta, voci = lista => lista.map(x => ({ v: x.id, nome: x.nome, d: x.testo }));
    const scelto = { id: modelloW().id };
    return [
      el("div", { className: "campi-w" },
        campoW(scelto, "id", { campo: "meta.bt", nome: tr("Modello di ricerca"), tipo: "scelta", voci: voci(vocab.modelli), ridisegna: true,
          suCambio: id => { m.bt = vocab.modelli.findIndex(x => x.id === id); } }),
        ...(scelto.id === "lookahead_regole" ? [campoW(m, "motore", { campo: "meta.motore", nome: tr("Motore"), tipo: "scelta", voci: voci(vocab.motori) })] : [])),
      el("h2", { textContent: tr("Parametri") }), ...elencoRighe("params"),
      el("h2", { textContent: tr("Risultati") }),
      el("div", { className: "campi-w" },
        campoW(m, "risultato", { campo: "output.risultato", nome: tr("Risultato della partita"), larga: 26 }),
        campoW(m, "vit_val", { campo: "meta.vit_val", nome: tr("Valore che vince"), larga: 6 }),
        campoW(m, "vit_lbl", { campo: "meta.vit_lbl", nome: tr("Etichetta"), larga: 12 }),
        campoW(m, "asse_x", { campo: "meta.asse_x", nome: tr("Asse orizzontale"), larga: 16 }),
        campoW(m, "asse_y", { campo: "meta.asse_y", nome: tr("Asse verticale"), larga: 14 })),
      el("div", { className: "campi-w" }, ...Object.entries(vocab.metriche).map(([k, d]) =>
        campoW(m.metriche, k, { campo: "metriche." + k, nome: k, tipo: "casella", voci: [{ v: "on", nome: k, d }] })))];
  },
};

function descrizioneW() {
  const c = lavoroW.config;
  if (!c.descrizione) {
    return [el("textarea", { rows: 10, value: c.meta.desc, "aria-label": tr("Descrizione"), onchange: e => modifica(() => { c.meta.desc = e.target.value; }) }),
      el("button", { type: "button", textContent: tr("Compila il formato a voci"), onclick: () => modifica(() => {
        c.descrizione = Object.fromEntries(vocab.descrizione.flatMap(s => s.voci.map(v => [v.nome, ""])));
      }, true) })];
  }
  return vocab.descrizione.map((s, i) => {
    const mancano = () => s.voci.filter(v => !c.descrizione[v.nome]).length;
    const conto = el("span", { className: "spento" });
    const conta = () => { conto.textContent = mancano() ? " · " + tr("{n} da compilare", { n: mancano() }) : " ✓"; };
    conta();
    const sezione = el("details", { className: "sezione-w", open: i === sezioneAperta }, el("summary", {}, s.titolo, conto), ...s.voci.map(v => {
      const id = "w-d" + i + v.nome.replace(/\W/g, ""), no = c.descrizione[v.nome] === vocab.non_applicabile;
      const testo = el("textarea", { id, rows: 2, value: no ? "" : c.descrizione[v.nome] ?? "", disabled: no, placeholder: v.esempio && tr("es. {esempio}", v) });
      testo.onchange = () => { modifica(() => { c.descrizione[v.nome] = testo.value.trim(); }); conta(); };
      testo.onfocus = () => $("w-spiega").replaceChildren(el("h2", { textContent: v.etichetta }), el("p", { textContent: v.che + "." }), el("p", { textContent: tr("Esempio: {esempio}.", v) }));
      const chiusa = el("input", { type: "checkbox", checked: no, onchange: e => {
        modifica(() => { c.descrizione[v.nome] = e.target.checked ? vocab.non_applicabile : testo.value.trim(); });
        testo.disabled = e.target.checked; conta();
      } });
      return el("div", { className: "voce-w" }, el("label", { htmlFor: id, textContent: v.etichetta }), testo,
        ...(v.obbligatoria ? [] : [el("label", { className: "spento" }, chiusa, tr("non applicabile"))]));
    }));
    sezione.addEventListener("toggle", () => { if (sezione.open) sezioneAperta = i; });
    return sezione;
  });
}

function mostraPasso() {
  const i = vocab.passi.findIndex(p => p.id === passoW), { testo } = vocab.passi[i];
  const suo = document.activeElement?.dataset?.campo;        // il campo in uso resta in uso
  const uguali = suo ? [...$("w-campi").querySelectorAll(`[data-campo="${suo}"]`)] : [];
  const quale = uguali.indexOf(document.activeElement);
  aggiornaZoneNote();
  $("w-testo").textContent = testo;
  $("w-campi").replaceChildren(...PASSI_W[passoW]());
  if (quale >= 0) $("w-campi").querySelectorAll(`[data-campo="${suo}"]`)[quale]?.focus();
  for (const b of $("w-passi").children) b.setAttribute("aria-selected", String(b.dataset.passo === passoW));
  $("w-indietro").disabled = i === 0;
  const dopo = vocab.passi[i + 1];
  $("w-avanti").textContent = dopo ? dopo.titolo.replace(/^\d /, "") + " ▶" : tr("Prova il gioco ▶");
}
function vaiAlPasso(id) {
  // il passo Tavolo apre il Designer, che resta aperto mentre si scrivono distribuzione e mosse
  if (id === "tavolo") schedaW("tavolo");
  passoW = id; mostraPasso();
  $("w-colonna").scrollTop = 0;
  $("w-spiega").replaceChildren(el("p", { className: "spento", textContent: tr("Scegli un campo: qui compare che cosa significa.") }));
}
const passoAccanto = d => vocab.passi[vocab.passi.findIndex(p => p.id === passoW) + d]?.id;
$("w-indietro").onclick = () => vaiAlPasso(passoAccanto(-1));
$("w-avanti").onclick = () => passoAccanto(1) ? vaiAlPasso(passoAccanto(1)) : $("w-prova").click();

// ── Apertura, prova ──────────────────────────────────────────────────

async function preparaWizard() {
  if (vocab) return;
  vocab = await chiedi("/api/wizard");
  $("w-passi").replaceChildren(...vocab.passi.map(p => {
    const b = el("button", { type: "button", role: "tab", textContent: p.titolo, onclick: () => vaiAlPasso(p.id) });
    b.dataset.passo = p.id;
    return b;
  }));
  preparaPalette();
}

function mettiWizard(nuovo) {
  lavoroW = nuovo; rispostaW = null; primaW.length = 0; sezioneAperta = 0; scelti = [];
  $("w-annulla").disabled = true;
  salvaBozza(); schedaW("resta"); vaiAlPasso("gioco"); genera();
}

async function apriWizard() {
  // con un solo Python nel browser l'analisi in corso terrebbe fermo il wizard
  if (window.senzaServer) fermaLavoro(tr("hai aperto il wizard"));
  try {
    await preparaWizard();
    if (!lavoroW) mettiWizard(leggiBozza() ?? daNuovo());
  } catch (e) { attivita(e.message); return; }
  document.title = tr("Wizard · Analizzatore Solitari");
  mostraVista("wizard");
  chiediTavolo(true);
}

const sostituire = () => {
  const adesso = lavoroW ?? leggiBozza();
  return !adesso?.toccato || confirm(tr("Nel wizard c'è già {nome}, con le tue modifiche. Sostituirlo?", { nome: adesso.config.meta.nome || tr("un gioco") }));
};

// lo stesso pulsante apre il wizard e, da dentro, lo abbandona
function apriOAbbandona() {
  if ($("wizard").hidden) { document.body.classList.remove("elenco-aperto"); location.hash = "wizard"; return; }
  const nome = lavoroW.config.meta.nome || tr("il gioco");
  $("abbandona-testo").textContent = lavoroW.toccato
    ? tr("{nome} ha modifiche non salvate tra i tuoi giochi. Restano come bozza in questo browser: le ritrovi riaprendo il wizard, finché non inizi o apri un altro gioco.", { nome })
    : tr("{nome} non ha modifiche da salvare.", { nome });
  $("abbandona").showModal();
}
$("nuovo-gioco").onclick = apriOAbbandona;
$("a-resta").onclick = () => $("abbandona").close();
$("abbandona").onclick = chiudiDaFuori;
$("a-esci").onclick = () => {
  $("abbandona").close();
  attivita(lavoroW.toccato ? tr("Wizard abbandonato: la bozza resta in questo browser.") : tr("Wizard abbandonato."));
  if (scheda) {                                    // si torna al gioco che era aperto
    location.hash = scheda.mio ? "mio/" + encodeURIComponent(scheda.mio) : scheda.prova ? "prova" : encodeURIComponent(scheda.file);
    return;
  }
  history.replaceState(null, "", location.pathname);
  document.title = tr("Analizzatore Solitari");
  mostraVista("benvenuto");
};
$("torna-wizard").onclick = () => { location.hash = "wizard"; };
$("modifica").onclick = async e => {
  if (!sostituire()) return;
  const b = e.currentTarget, { file, nome } = scheda;
  b.disabled = true; attivita(tr("{nome}: lo apro nel wizard…", { nome }));
  try {
    if (window.senzaServer) fermaLavoro(tr("hai aperto il wizard"));
    await preparaWizard();
    const d = await chiedi("/api/wizard/apri", { gioco: file });
    mettiWizard({ ...d, cambiate: [], toccato: false, salvato: null });
    attivita(tr("{nome}: aperto nel wizard. Il gioco originale resta com'è.", { nome }));
    location.hash = "wizard";
  } catch (err) { attivita(err.message); stato(err.message, true); }
  b.disabled = false;
};
$("w-ricomincia").onclick = () => { if (sostituire()) mettiWizard(daNuovo()); };
$("w-annulla").onclick = () => {
  if (!primaW.length) return;
  lavoroW = JSON.parse(primaW.pop());
  $("w-annulla").disabled = !primaW.length;
  salvaBozza(); mostraPasso(); genera();
};
$("w-prova").onclick = async () => {
  const { config, base, cambiate } = lavoroW;
  $("w-prova").disabled = true; attivita(tr("Preparo il gioco da provare…"));
  try {
    provaAperta = await chiedi("/api/wizard/prova", { config, base, cambiate });
    attivita(tr("{nome}: in prova, non installato", { nome: provaAperta.nome }));
    location.hash = "prova";
  } catch (e) {
    attivita(e.message);
    schedaW("resta");
    $("w-resta").prepend(el("p", { className: "errore", role: "alert", textContent: e.message }));
  }
  $("w-prova").disabled = false;
};
