"use strict";
// I giochi costruiti dal visitatore: restano nella memoria di questo browser, con la stessa
// configurazione che usa il wizard. Per aprirli si passa da «Prova il gioco»: il codice lo scrive
// ogni volta Python. Il file che si scarica è l'analisi JSON dell'applicazione.

const CHIAVE_MIEI = "giochi_miei";

function mieiGiochi() {
  try {
    const m = JSON.parse(ricorda.leggi(CHIAVE_MIEI, "{}"));
    return Object.fromEntries(Object.entries(m).filter(([, g]) => g?.config?.meta && Array.isArray(g.config.zone)));
  } catch { return {}; }
}
// a differenza della bozza, qui un salvataggio non riuscito si deve sapere
function scriviMiei(m) {
  try { localStorage.setItem(CHIAVE_MIEI, JSON.stringify(m)); }
  catch { throw new Error(tr("Il browser non ha potuto conservare il gioco (memoria piena o spenta): scaricalo come file.")); }
}

function mostraMiei(parole) {
  const nomi = Object.keys(mieiGiochi()).sort((a, b) => a.localeCompare(b, LINGUA))
    .filter(n => parole.every(p => n.toLowerCase().includes(p)));
  $("miei-giochi").hidden = $("miei-titolo").hidden = !nomi.length;
  $("miei-giochi").replaceChildren(...nomi.map(n => {
    const b = el("button", { type: "button", textContent: n });
    b.setAttribute("aria-current", String(scheda?.mio === n));
    b.onclick = () => { location.hash = "mio/" + encodeURIComponent(n); document.body.classList.remove("elenco-aperto"); };
    return el("li", {}, b);
  }));
}

async function apriMio(nome) {
  const g = mieiGiochi()[nome];
  if (!g) { attivita(tr("{nome} non è tra i giochi conservati in questo browser.", { nome })); return mostraVista("benvenuto"); }
  if (scheda?.mio === nome && !scheda.superato) return mostraGioco(scheda);
  fermaLavoro(tr("hai aperto un altro gioco"));
  const mio = ++giro;
  attivita(tr("{nome}: lo preparo…", { nome }));
  try {
    const s = await chiedi("/api/wizard/prova", { config: g.config, base: g.base, cambiate: [] });
    if (mio !== giro) return;
    mostraGioco({ ...s, mio: nome });
    attivita(tr("{nome}: aperto.", { nome }));
  } catch (e) { if (mio === giro) attivita(`${nome}: ${e.message}`); }
}

// ── Dal wizard ───────────────────────────────────────────────────────

$("w-salva").onclick = async () => {
  await genera();                                  // il nome e gli errori dell'ultima modifica
  const { config, base, note, salvato } = lavoroW, nome = config.meta.nome, miei = mieiGiochi();
  if (rispostaW.errori.length) { schedaW("resta"); attivita(tr("Non salvato: {errore}", { errore: rispostaW.errori[0] })); return; }
  if (nome in miei && nome !== salvato && !confirm(tr("Hai già un gioco che si chiama {nome}. Sostituirlo?", { nome }))) return;
  try { scriviMiei({ ...miei, [nome]: { config, base, note, quando: new Date().toISOString() } }); }
  catch (e) { attivita(e.message); alert(e.message); return; }
  lavoroW.salvato = nome; lavoroW.toccato = false; salvaBozza();
  if (scheda?.mio === nome) scheda.superato = true;          // la scheda aperta è la versione di prima
  mostraElenco();
  attivita(tr("{nome}: salvato tra i tuoi giochi, in questo browser.", { nome }));
};

async function scaricaGioco(g) {
  try {
    const { file, testo } = await chiedi("/api/wizard/esporta", { config: g.config, cambiate: g.cambiate ?? [] });
    scarica(file, testo);
    attivita(tr("{file}: nei download.", { file }));
  } catch (e) { attivita(e.message); }
}
$("w-scarica").onclick = () => scaricaGioco(lavoroW);
$("w-carica").onclick = () => $("w-file").click();
$("w-file").onchange = async e => {
  const f = e.target.files[0];
  e.target.value = "";
  if (!f || !sostituire()) return;
  try {
    if (window.senzaServer) fermaLavoro(tr("hai aperto un gioco nel wizard"));
    await preparaWizard();                         // dal menu il wizard può non essere ancora aperto
    if (f.size > 300_000) throw new Error(tr("è troppo grande per essere un gioco."));
    let analisi;
    try { analisi = JSON.parse(await f.text()); } catch { throw new Error(tr("non è un file JSON.")); }
    const d = await chiedi("/api/wizard/importa", { analisi });
    mettiWizard({ ...d, cambiate: [], toccato: true, salvato: null });
    attivita(tr("{name}: aperto nel wizard. «Salva» lo mette tra i tuoi giochi.", { name: f.name }));
    location.hash = "wizard";
  } catch (err) { attivita(`${f.name}: ${err.message}`); alert(`${f.name}: ${err.message}`); }
};

// ── Dalla scheda di un gioco conservato ──────────────────────────────

$("mio-modifica").onclick = async () => {
  const nome = scheda.mio, g = mieiGiochi()[nome];
  if (!g) return;
  if (lavoroW?.salvato !== nome || lavoroW.toccato) {        // se è già aperto nel wizard resta lì
    if (!sostituire()) return;
    try { await preparaWizard(); } catch (e) { attivita(e.message); return; }
    if (window.senzaServer) fermaLavoro(tr("hai aperto il wizard"));
    mettiWizard({ config: g.config, base: g.base, note: g.note ?? [], cambiate: [], toccato: false, salvato: nome });
  }
  location.hash = "wizard";
};
$("mio-scarica").onclick = () => { const g = mieiGiochi()[scheda.mio]; if (g) scaricaGioco(g); };
$("mio-elimina").onclick = () => {
  const nome = scheda.mio, m = mieiGiochi();
  if (!confirm(tr("Eliminare {nome} da questo browser? Non si può recuperare, a meno di averlo scaricato.", { nome }))) return;
  delete m[nome];
  try { scriviMiei(m); } catch (e) { attivita(e.message); return; }
  if (lavoroW?.salvato === nome) { lavoroW.salvato = null; lavoroW.toccato = true; salvaBozza(); }
  fermaLavoro(tr("hai eliminato il gioco"));
  scheda = null; mostraElenco(); mostraVista("benvenuto");
  history.replaceState(null, "", location.pathname);
  attivita(tr("{nome}: eliminato.", { nome }));
};
