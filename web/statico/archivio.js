"use strict";
// Database Partite: le tabelle arrivano già scritte da web/archivio.py. Con il server il database
// è quello dell'applicazione; senza server è un file conservato nel browser (browser/deposito.js).

const ARCHIVIO = { piano: null, gioco: null, scheda: "analisi", ordine: null, scelti: new Set(), grafico: null };
let tabelle = null;           // l'ultima tabella dei giochi
let recordGioco = null;       // i record del gioco scelto
let giroA = 0;                // una risposta vecchia non copre quella nuova
const SCHEDE_A = ["mano", "analisi", "grafici", "salvata"];
const NOMI_A = { mano: tr("Giocate a mano"), analisi: tr("Analisi automatiche"), grafici: tr("Frequenze"), salvata: tr("Salvate") };
const ORDINABILI = [tr("Gioco"), tr("% vinte")];

async function apriArchivio() {
  document.title = tr("Database Partite · Analizzatore Solitari");
  mostraVista("archivio");
  if (window.senzaServer && !tabelle) $("a-totali").textContent = tr("Leggo il database…");
  await aggiornaArchivio();
}
const archivioAperto = () => !$("archivio").hidden;

async function aggiornaArchivio() {
  const mio = ++giroA;
  try {
    const d = await chiedi("/api/archivio", { piano: ARCHIVIO.piano });
    if (mio !== giroA) return;
    tabelle = d; ARCHIVIO.piano = d.piano;
    $("a-totali").textContent = d.totali;
    $("a-piano").replaceChildren(...d.piani.map((p, n) => el("option", { value: n, textContent: p.testo, selected: p.piano === d.piano })));
    $("a-ripeti").disabled = !d.piani.find(p => p.piano === d.piano)?.ripetibile;
    const vuoto = !d.righe.length;
    $("a-vuoto").hidden = !vuoto; $("a-dati").hidden = vuoto;
    $("a-tutto").disabled = $("a-gioco").disabled = $("a-apri").disabled = vuoto;
    if (window.senzaServer) $("a-scarica").disabled = vuoto && d.piani.length < 3;
    if (vuoto) { recordGioco = null; mostraAzioni(); return; }
    if (!d.righe.some(r => r.id === ARCHIVIO.gioco)) ARCHIVIO.gioco = ordinate()[0].id;
    mostraGiochiA();
    await caricaRecord();
  } catch (e) { if (mio === giroA) $("a-totali").textContent = e.message; }
}

function ordinate() {
  const righe = [...tabelle.righe], c = tabelle.colonne.indexOf(ARCHIVIO.ordine?.colonna);
  if (c < 0) return righe;
  const numero = v => v === "-" ? -Infinity : Number(v);
  return righe.sort((a, b) => ARCHIVIO.ordine.verso * (c ? numero(a.celle[c]) - numero(b.celle[c]) || 0
    : String(a.celle[c]).localeCompare(String(b.celle[c]), LINGUA)));
}

function mostraGiochiA() {
  const testa = tabelle.colonne.map(t => {
    if (!ORDINABILI.includes(t)) return el("th", { textContent: t, scope: "col" });
    const o = ARCHIVIO.ordine?.colonna === t ? ARCHIVIO.ordine.verso : 0;
    const th = el("th", { scope: "col" }, el("button", { type: "button", textContent: t + (o ? o > 0 ? " ▲" : " ▼" : ""), title: tr("Ordina; un secondo clic inverte"),
      onclick: () => { ARCHIVIO.ordine = { colonna: t, verso: o ? -o : t === ORDINABILI[0] ? 1 : -1 }; mostraGiochiA();
        [...$("a-giochi").querySelectorAll("th button")].find(b => b.textContent.startsWith(t))?.focus(); } }));
    th.setAttribute("aria-sort", o ? o > 0 ? "ascending" : "descending" : "none");
    return th;
  });
  $("a-giochi").replaceChildren(el("table", {}, el("thead", {}, el("tr", {}, ...testa)), el("tbody", {}, ...ordinate().map(r => {
    const b = el("button", { type: "button", className: "nome-a", textContent: r.celle[0] });
    b.setAttribute("aria-pressed", String(r.id === ARCHIVIO.gioco));
    const tr = el("tr", { onclick: () => scegliGiocoA(r.id) }, el("td", {}, b), ...r.celle.slice(1).map(c => el("td", { textContent: c })));
    tr.dataset.gioco = r.id;
    tr.classList.toggle("scelta-a", r.id === ARCHIVIO.gioco);
    return tr;
  }))));
}

function scegliGiocoA(gioco) {
  if (gioco === ARCHIVIO.gioco) return;
  ARCHIVIO.gioco = gioco; ARCHIVIO.scelti.clear(); ARCHIVIO.grafico = null;
  for (const tr of $("a-giochi").querySelectorAll("tbody tr")) {
    const si = tr.dataset.gioco === gioco;
    tr.classList.toggle("scelta-a", si); tr.querySelector("button").setAttribute("aria-pressed", String(si));
  }
  caricaRecord().catch(e => { $("a-totali").textContent = e.message; });
}

async function caricaRecord() {
  const { gioco, piano } = ARCHIVIO;
  const d = await chiedi("/api/archivio/gioco", { gioco, piano });
  if (gioco !== ARCHIVIO.gioco || piano !== ARCHIVIO.piano) return;
  recordGioco = d;
  const esistono = new Set((d[ARCHIVIO.scheda]?.righe ?? []).map(r => r.id));
  for (const i of ARCHIVIO.scelti) if (!esistono.has(i)) ARCHIVIO.scelti.delete(i);
  for (const s of SCHEDE_A) $("a-tab-" + s).textContent = NOMI_A[s] + (d[s] ? ` (${d[s].quanti})` : "");
  if (!d.frequenze.some(f => f.id === ARCHIVIO.grafico)) ARCHIVIO.grafico = d.frequenze[0]?.id ?? null;
  // la scheda aperta resta, se ha qualcosa da mostrare
  const piena = s => s === "grafici" ? d.frequenze.length : d[s].quanti;
  mostraSchedaA(piena(ARCHIVIO.scheda) ? ARCHIVIO.scheda : ["analisi", "mano", "salvata"].find(piena) ?? ARCHIVIO.scheda);
}

function mostraSchedaA(nome) {
  if (nome !== ARCHIVIO.scheda) ARCHIVIO.scelti.clear();
  ARCHIVIO.scheda = nome;
  for (const s of SCHEDE_A) {
    $("a-tab-" + s).setAttribute("aria-selected", String(s === nome));
    $("a-tab-" + s).tabIndex = s === nome ? 0 : -1;
  }
  $("a-record").setAttribute("aria-labelledby", "a-tab-" + nome);
  if (nome === "grafici") mostraGrafico(); else mostraRecord(recordGioco[nome]);
  mostraAzioni();
}

const VUOTI_A = { mano: tr("Nessuna partita a mano per questo gioco."), analisi: tr("Nessuna analisi per questo gioco."),
  salvata: tr("Nessuna partita salvata: mentre giochi a mano usa «Salva partita».") };

function mostraRecord({ colonne, righe }) {
  if (!righe.length) { $("a-record").replaceChildren(el("p", { className: "vuoto", textContent: VUOTI_A[ARCHIVIO.scheda] })); return; }
  const scelti = ARCHIVIO.scelti, ids = [...new Set(righe.map(r => r.id))];
  const spunte = () => {
    for (const c of $("a-record").querySelectorAll("tbody input")) c.checked = scelti.has(+c.value);
    for (const tr of $("a-record").querySelectorAll("tbody tr")) tr.classList.toggle("scelta-a", scelti.has(+tr.dataset.id));
    const tutte = $("a-record").querySelector("thead input");
    tutte.checked = scelti.size === ids.length; tutte.indeterminate = scelti.size > 0 && scelti.size < ids.length;
    mostraAzioni();
  };
  const cambia = id => { if (!scelti.delete(id)) scelti.add(id); spunte(); };
  const tutte = el("input", { type: "checkbox", ariaLabel: tr("Seleziona tutti"),
    onchange: e => { scelti.clear(); if (e.target.checked) ids.forEach(i => scelti.add(i)); spunte(); } });
  $("a-record").replaceChildren(el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, tutte), ...colonne.map(t => el("th", { textContent: t, scope: "col" })))),
    el("tbody", {}, ...righe.map((r, n) => {
      const prima = n === 0 || righe[n - 1].id !== r.id;        // un'analisi ha una riga per livello
      const rigaT = el("tr", { onclick: e => { if (e.target.type !== "checkbox" && !getSelection().toString()) cambia(r.id); } },
        el("td", {}, ...(prima ? [el("input", { type: "checkbox", value: r.id, ariaLabel: tr("Seleziona {nome}", { nome: r.celle[0] }), onchange: () => cambia(r.id) })] : [])),
        ...r.celle.map(c => el("td", { textContent: c })));
      rigaT.dataset.id = r.id;
      rigaT.ondblclick = () => {
        getSelection().removeAllRanges();
        if (ARCHIVIO.scheda === "salvata") rigiocaSalvata(r.id);
        else if (ARCHIVIO.scheda === "analisi") { ARCHIVIO.grafico = r.id; mostraSchedaA("grafici"); }
      };
      return rigaT;
    }))));
  spunte();
}

async function mostraGrafico() {
  const voci = recordGioco.frequenze, id = ARCHIVIO.grafico, corpo = el("div");
  if (!voci.length) { $("a-record").replaceChildren(el("p", { className: "vuoto", textContent: VUOTI_A.analisi })); return; }
  const scelta = el("select", { ariaLabel: tr("Analisi"), onchange: e => { ARCHIVIO.grafico = +e.target.value; mostraGrafico(); } },
    ...voci.map(v => el("option", { value: v.id, textContent: v.testo, selected: v.id === id })));
  $("a-record").replaceChildren(el("div", { className: "campo" }, scelta), corpo);
  if (!voci.find(v => v.id === id).grafico) { corpo.append(el("p", { className: "vuoto", textContent: tr("Questa analisi è stata salvata senza le frequenze.") })); return; }
  try {
    const { grafico: g } = await chiedi("/api/archivio/frequenze", { id });
    if (corpo.isConnected && g) corpo.append(...graficiFrequenze(g.serie, { ...g, nome: tabelle.righe.find(r => r.id === ARCHIVIO.gioco)?.celle[0] ?? "" }));
  } catch (e) { corpo.append(el("p", { className: "errore", textContent: e.message })); }
}

// ── Azioni ───────────────────────────────────────────────────────────

function mostraAzioni() {
  const n = ARCHIVIO.scelti.size, { scheda: s } = ARCHIVIO;
  $("a-record-elimina").disabled = !n;
  $("a-record-elimina").textContent = n ? tr("Elimina selezionati ({n})", { n }) : tr("Elimina selezionati");
  $("a-record-elimina").hidden = s === "grafici";
  $("a-rigioca").hidden = s !== "salvata"; $("a-rigioca").disabled = n !== 1;
}

async function eliminaA(domanda, dati) {
  if (!confirm(domanda + "\n\n" + tr("L'operazione non si può annullare."))) return;
  try {
    await chiedi("/api/archivio/cancella", dati);
    ARCHIVIO.scelti.clear();
    attivita(tr("Database Partite: record eliminati."));
  } catch (e) { attivita(e.message); alert(e.message); }
  await aggiornaArchivio();
  caricaElenco().catch(() => {});                  // i filtri «Eseguite»
}

$("a-record-elimina").onclick = () => {
  const ids = [...ARCHIVIO.scelti], tipo = ARCHIVIO.scheda;
  const cosa = { mano: tr("partite a mano"), salvata: tr("partite salvate"), analisi: tr("analisi (con tutti i loro livelli)") }[tipo];
  eliminaA(tr("Eliminare {n} record di {cosa}?", { n: ids.length, cosa }), { tipo, ids });
};
$("a-gioco").onclick = () => {
  const nome = tabelle.righe.find(r => r.id === ARCHIVIO.gioco).celle[0];
  eliminaA(tr("Eliminare tutti i record di «{nome}» (partite a mano, salvate e analisi, di ogni piano)?", { nome }), { gioco: ARCHIVIO.gioco });
};
$("a-tutto").onclick = () => eliminaA(tr("Eliminare TUTTI i record di tutti i giochi?"), { tutto: true });
$("a-apri").onclick = () => { location.hash = encodeURIComponent(ARCHIVIO.gioco); };
$("a-rigioca").onclick = () => rigiocaSalvata([...ARCHIVIO.scelti][0]);

async function rigiocaSalvata(id) {
  try {
    const v = await chiedi("/api/archivio/salvata", { id });
    if (inCorso && scheda?.file !== v.gioco && !confirm(tr("C'è un'analisi in corso: aprendo la partita si ferma. Aprirla?"))) return;
    history.pushState(null, "", "#" + encodeURIComponent(v.gioco));
    await apriGioco(v.gioco);
    if (scheda?.file !== v.gioco) throw new Error(tr("Il gioco {gioco} non è installato.", { gioco: v.gioco }));
    await nuovaMano({ mazzo: v.carte, parametri: v.parametri });
    attivita(tr("Partita salvata «{titolo}»: si gioca dall'inizio.", { titolo: v.titolo }));
  } catch (e) { attivita(e.message); alert(e.message); }
}

$("a-piano").onchange = e => {
  ARCHIVIO.piano = tabelle.piani[e.target.value].piano; ARCHIVIO.scelti.clear();
  aggiornaArchivio();
};
$("a-ripeti").onclick = () => apriPiano(ARCHIVIO.piano);         // piani.js
$("a-nuovo-piano").onclick = () => apriPiano();
for (const s of SCHEDE_A) {
  $("a-tab-" + s).onclick = () => recordGioco && mostraSchedaA(s);
  $("a-tab-" + s).onkeydown = e => {
    const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!d) return;
    const altra = SCHEDE_A[(SCHEDE_A.indexOf(s) + d + SCHEDE_A.length) % SCHEDE_A.length];
    mostraSchedaA(altra); $("a-tab-" + altra).focus();
  };
}
$("a-record").addEventListener("keydown", e => { if (e.key === "Delete" && ARCHIVIO.scelti.size) $("a-record-elimina").click(); });

// tornando alla pagina si vedono i record arrivati nel frattempo (anche dall'applicazione)
const rinfresca = () => { if (archivioAperto() && !document.hidden) aggiornaArchivio(); };
addEventListener("visibilitychange", rinfresca);
addEventListener("archivio-cambiato", () => { rinfresca(); caricaElenco().catch(() => {}); });      // browser/ponte.js

// senza server: il database è del visitatore, che può portarselo via o aggiungere quello dell'applicazione
$("a-scarica").onclick = async () => {
  try { await chiedi("/api/archivio/scarica"); attivita(tr("{file}: nei download.", { file: "partite.db" })); } catch (e) { attivita(e.message); }
};
$("a-aggiungi").onclick = () => $("a-file").click();
$("a-file").onchange = async e => {
  const f = e.target.files[0];
  e.target.value = "";
  if (!f) return;
  try {
    if (f.size > 100e6) throw new Error(tr("Il file è troppo grande."));
    const { aggiunti } = await chiedi("/api/archivio/unisci", { byte: new Uint8Array(await f.arrayBuffer()) });
    attivita(`${f.name}: ${aggiunti ? quanti(aggiunti, "record aggiunto", "record aggiunti") : tr("nessun record nuovo")}.`);
    await aggiornaArchivio();
  } catch (err) { attivita(`${f.name}: ${err.message}`); alert(`${f.name}: ${err.message}`); }
};
