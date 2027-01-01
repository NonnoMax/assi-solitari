"use strict";
// Database Solitari: elenco e schede arrivano da web/solitari.py. Con il server è il database
// dell'applicazione; senza server è una copia del visitatore, conservata nel browser (python.js).

const SOLITARI = { righe: [], gioco: null, spuntati: new Set() };
let schedaS = null;           // la scheda mostrata
let giroS = 0;

async function apriSolitari() {
  document.title = tr("Database Solitari · Analizzatore Solitari");
  mostraVista("solitari");
  if (!SOLITARI.righe.length) $("s-conteggio").textContent = tr("Leggo il database…");
  await aggiornaSolitari();
}

async function aggiornaSolitari() {
  try {
    const { righe, filtri } = await chiedi("/api/solitari/elenco", {});
    SOLITARI.righe = righe;
    const nomi = new Set(righe.map(r => r.nome));
    for (const n of SOLITARI.spuntati) if (!nomi.has(n)) SOLITARI.spuntati.delete(n);
    if (!nomi.has(SOLITARI.gioco)) SOLITARI.gioco = null;
    const riempi = (id, voci) => { const prima = $(id).value; $(id).replaceChildren(...voci.map(([v, t]) => el("option", { value: v, textContent: t }))); $(id).value = prima; if ($(id).selectedIndex < 0) $(id).selectedIndex = 0; };
    riempi("s-filtro", filtri);
    riempi("s-fonte", [["", tr("tutte le fonti")], ...[...new Set(righe.map(r => r.fonte))].sort((a, b) => a.localeCompare(b, LINGUA)).map(f => [f, f])]);
    mostraSolitari();
    await mostraSchedaS();
  } catch (e) { $("s-conteggio").textContent = e.message; }
}

const visibiliS = () => SOLITARI.righe.filter(r => r.nome.toLowerCase().includes($("s-cerca").value.trim().toLowerCase())
  && r.filtri.includes($("s-filtro").value) && (!$("s-fonte").value || r.fonte === $("s-fonte").value));

function mostraSolitari() {
  const righe = visibiliS(), { spuntati } = SOLITARI, seleziona = nome => tr("Seleziona {nome}", { nome });
  $("s-conteggio").textContent = tr("{n} di {totale}", { n: righe.length, totale: SOLITARI.righe.length });
  $("s-righe").replaceChildren(el("table", {},
    el("thead", {}, el("tr", {}, el("th"), ...[tr("Gioco"), tr("Stato"), tr("Codificabile"), tr("Fonte"), tr("Vedi")].map(t => el("th", { textContent: t, scope: "col" })))),
    el("tbody", {}, ...righe.map(r => {
      const tr = el("tr", { onclick: e => { if (e.target.type !== "checkbox") scegliS(r.nome); } },
        el("td", {}, el("input", { type: "checkbox", checked: spuntati.has(r.nome), ariaLabel: seleziona(r.nome),
          onchange: e => { if (e.target.checked) spuntati.add(r.nome); else spuntati.delete(r.nome); azioniS(); } })),
        el("td", {}, el("button", { type: "button", className: "nome-a", textContent: r.nome })),
        ...[r.stato, r.codificabile, r.fonte, r.vedi].map(t => el("td", { textContent: t })));
      if (r.tinta) tr.classList.add("s-" + r.tinta);
      tr.classList.toggle("scelta-a", r.nome === SOLITARI.gioco);
      tr.dataset.nome = r.nome;
      return tr;
    }))));
  azioniS();
}

const nomiS = () => SOLITARI.spuntati.size ? [...SOLITARI.spuntati] : SOLITARI.gioco ? [SOLITARI.gioco] : [];
function azioniS() {
  const n = SOLITARI.spuntati.size;
  $("s-archivia").disabled = $("s-elimina").disabled = !nomiS().length;
  $("s-archivia").textContent = tr("Archivia") + (n ? ` (${n})` : ""); $("s-elimina").textContent = tr("Elimina") + (n ? ` (${n})…` : "…");
}

function scegliS(nome) {
  SOLITARI.gioco = nome;
  for (const tr of $("s-righe").querySelectorAll("tbody tr")) tr.classList.toggle("scelta-a", tr.dataset.nome === nome);
  azioniS(); mostraSchedaS();
}

async function mostraSchedaS() {
  const mio = ++giroS, corpo = $("s-scheda");
  if (!SOLITARI.gioco) {
    schedaS = null;
    corpo.replaceChildren(el("p", { className: "vuoto", textContent: tr("Scegli un solitario: qui compaiono le regole e che cosa se ne può fare.") }));
    return;
  }
  try {
    const g = await chiedi("/api/solitari/scheda", { nome: SOLITARI.gioco });
    if (mio !== giroS) return;
    schedaS = g;
    const tasto = (testo, aiuto, fa, primario) => el("button", { type: "button", textContent: testo, title: aiuto, className: primario ? "primario" : "",
      onclick: async e => { const b = e.currentTarget; b.disabled = true; try { await fa(); } catch (err) { attivita(err.message); alert(err.message); } b.disabled = false; } });
    const riga = (nome, ...che) => el("p", {}, el("strong", { textContent: nome + ": " }), ...che);
    const si = g.codificabile === "si";
    corpo.replaceChildren(el("h1", { textContent: g.nome }),
      riga(tr("Fonte"), ...(g.link ? [el("a", { href: g.link, target: "_blank", rel: "noopener noreferrer", textContent: tr("Pagina con le regole") }), ` (${g.fonte})`] : [g.fonte])),
      el("div", { className: "azioni" },
        ...(g.gioco ? [tasto(tr("Apri il gioco"), tr("Simulalo o giocalo a mano"), () => { location.hash = encodeURIComponent(g.gioco); }, true)] : []),
        ...(g.analisi && !g.gioco && si ? [tasto(tr("Aggiungi ai tuoi giochi"), tr("Lo costruisce e lo mette tra «I tuoi giochi», in questo browser"), aggiungiAiMiei, true)] : []),
        ...(g.analisi ? [tasto(tr("Apri nel Wizard"), si ? tr("Per vederne le regole o cambiarle") : tr("Il gioco è incompleto: il wizard dice che cosa manca"), nelWizard),
          tasto(tr("Scarica l'analisi"), tr("Un file che si riapre qui o nell'applicazione"), async () => {
            const { analisi, file } = await chiedi("/api/solitari/analisi", { nome: g.nome });
            scarica(file, JSON.stringify(analisi, null, 2));
          })] : []),
        tasto(tr("Modifica…"), tr("Cambia a mano la fonte e gli altri campi"), () => apriModificaS(g)),
        ...(g.esistente ? [] : [tasto(g.analisi ? tr("Rianalizza via chat IA") : tr("Analizza via chat IA"), tr("Una chat con un'IA legge le regole e scrive l'analisi"), () => apriChatS(false)),
          tasto(tr("Cerca regole via chat IA"), tr("L'IA cerca in rete le regole del gioco e ne scrive l'analisi"), () => apriChatS(true))])),
      ...[[tr("Coincide con"), g.esistente], [tr("Note"), g.motivo], [tr("Errore"), g.errore], [tr("Analizzato da"), g.analizzato_da]].filter(x => x[1]).map(([n, v]) => riga(n, v)));
    const testo = el("div");
    if (g.html) testo.innerHTML = g.html;                 // già ripulita da Python
    else testo.append(el("p", { className: "spento", textContent: tr("La descrizione arriva con l'analisi.") }));
    if (g.html) {
      const casella = el("input", { type: "checkbox", className: "chk-na", checked: !document.body.classList.contains("senza-na") });
      corpo.append(el("label", { className: "spunta-na" }, casella, " " + tr("Mostra voci inapplicabili")));
    }
    corpo.append(testo); corpo.scrollTop = 0;
  } catch (e) { if (mio === giroS) corpo.replaceChildren(el("p", { className: "errore", textContent: e.message })); }
}

// ── Il gioco dall'analisi ────────────────────────────────────────────

async function dallAnalisi() {
  const { analisi } = await chiedi("/api/solitari/analisi", { nome: schedaS.nome });
  return chiedi("/api/wizard/importa", { analisi });
}
async function nelWizard() {
  if (!sostituire()) return;
  if (window.senzaServer) fermaLavoro(tr("hai aperto un gioco nel wizard"));
  await preparaWizard();
  mettiWizard({ ...await dallAnalisi(), cambiate: [], toccato: false, salvato: null });
  location.hash = "wizard";
}
async function aggiungiAiMiei() {
  const { config, base, note } = await dallAnalisi(), nome = config.meta.nome, miei = mieiGiochi();
  if (nome in miei && !confirm(tr("Hai già un gioco che si chiama {nome}. Sostituirlo?", { nome }))) return;
  scriviMiei({ ...miei, [nome]: { config, base, note, quando: new Date().toISOString() } });
  if (scheda?.mio === nome) scheda.superato = true;
  mostraElenco();
  attivita(tr("{nome}: aggiunto ai tuoi giochi, in questo browser.", { nome }));
  location.hash = "mio/" + encodeURIComponent(nome);
}

// ── Archivia, elimina, riporta ───────────────────────────────────────

async function togliS(come, fatti) {
  const nomi = nomiS();
  try {
    const { quanti: n } = await chiedi("/api/solitari/" + come, { nomi });
    SOLITARI.spuntati.clear();
    attivita(tr("Database Solitari: {n}.", { n: fatti(n) }));
  } catch (e) { attivita(e.message); alert(e.message); }
  await aggiornaSolitari();
}
$("s-archivia").onclick = () => togliS("archivia", n => quanti(n, "gioco archiviato", "giochi archiviati"));
$("s-elimina").onclick = () => {
  const nomi = nomiS(), lista = nomi.slice(0, 10).map(n => "• " + n).join("\n") + (nomi.length > 10 ? "\n" + tr("… e altri {n}", { n: nomi.length - 10 }) : "");
  if (confirm(trn("Eliminare dall'elenco questo gioco?", "Eliminare dall'elenco questi {n} giochi?", nomi.length) + `\n\n${lista}\n\n`
    + tr("Si possono riportare da «Archivio…», tra gli eliminati."))) togliS("elimina", n => quanti(n, "gioco eliminato", "giochi eliminati"));
};
async function mostraFuori() {
  $("s-fuori-ok").disabled = true;
  try {
    const { righe } = await chiedi("/api/solitari/fuori", { da: $("s-fuori-da").value });
    const spunta = () => { $("s-fuori-ok").disabled = !$("s-fuori-righe").querySelector(":checked"); };
    $("s-fuori-righe").replaceChildren(...(righe.length ? righe.map(r => el("li", {}, el("label", {}, el("input", { type: "checkbox", value: r.nome, onchange: spunta }), `${r.nome}  (${r.quando})`)))
      : [el("li", { className: "spento", textContent: tr("Nessun gioco.") })]));
  } catch (e) { $("s-fuori-esito").textContent = e.message; }
}
$("s-archivio").onclick = () => { $("s-fuori-esito").textContent = ""; $("s-fuori").showModal(); mostraFuori(); };
$("s-fuori-da").onchange = () => { $("s-fuori-esito").textContent = ""; mostraFuori(); };
$("s-fuori-chiudi").onclick = () => $("s-fuori").close();
$("s-fuori-ok").onclick = async () => {
  const nomi = [...$("s-fuori-righe").querySelectorAll(":checked")].map(c => c.value);
  try {
    const { quanti: n, saltati } = await chiedi("/api/solitari/riporta", { nomi, da: $("s-fuori-da").value });
    $("s-fuori-esito").textContent = quanti(n, "gioco riportato", "giochi riportati") + "." + (saltati.length ? " " + tr("Già nell'elenco: {nomi}.", { nomi: saltati.join(", ") }) : "");
  } catch (e) { $("s-fuori-esito").textContent = e.message; }
  await mostraFuori(); await aggiornaSolitari();
};

// ── Modifica e gioco nuovo ───────────────────────────────────────────

const CAMPI_S = ["codificabile", "esistente", "vedi", "analizzato_da", "motivo", "errore", "descrizione"];
function apriModificaS(g) {                        // senza `g`: un gioco nuovo
  $("s-modifica-titolo").textContent = g ? tr("Modifica: {nome}", g) : tr("Nuovo gioco");
  $("s-riga-nome").hidden = !!g; $("s-f-nome").required = !g; $("s-altri").hidden = !g;
  $("s-f-nome").value = ""; $("s-f-manuale").value = g?.manuale ? "1" : "";
  $("s-f-link").value = g && !g.manuale ? g.pagina : ""; $("s-f-testo").value = g?.testo ?? "";
  $("s-f-link").placeholder = g ? tr("https://… oppure il titolo di un articolo di Wikipedia") : "https://…";
  if (g) for (const k of CAMPI_S) $("s-f-" + k).value = g[k];
  $("s-installati").replaceChildren(...giochi.map(x => el("option", { value: x.file })));
  $("s-modifica-errore").textContent = g?.manuale && !g.testo ? tr("Il testo delle regole non è compreso nel sito: lascialo vuoto per non cambiare la fonte.") : "";
  fonteS(); $("s-modifica").showModal();
}
function fonteS() { const m = !!$("s-f-manuale").value; $("s-f-link").hidden = m; $("s-f-testo").hidden = !m; }
$("s-f-manuale").onchange = fonteS;
$("s-nuovo").onclick = () => apriModificaS(null);
$("s-modifica-annulla").onclick = () => $("s-modifica").close();
$("s-modulo").onsubmit = async e => {
  e.preventDefault();
  const nuovo = !$("s-riga-nome").hidden, manuale = !!$("s-f-manuale").value;
  const link = $("s-f-link").value, testo = $("s-f-testo").value;
  $("s-modifica-ok").disabled = true;
  try {
    if (nuovo) {
      const { nome } = await chiedi("/api/solitari/nuovo", { nome: $("s-f-nome").value, link: manuale ? "" : link, testo: manuale ? testo : "" });
      SOLITARI.gioco = nome; $("s-cerca").value = ""; $("s-filtro").value = "tutti"; $("s-fonte").value = "";
    } else await chiedi("/api/solitari/modifica", { nome: schedaS.nome, manuale, link, testo, ...Object.fromEntries(CAMPI_S.map(k => [k, $("s-f-" + k).value])) });
    $("s-modifica").close();
    await aggiornaSolitari();
    if (nuovo) {
      $("s-righe").querySelector(".scelta-a")?.scrollIntoView({ block: "center" });
      attivita(tr("{gioco}: aggiunto. Per averne l'analisi usa «Analizza via chat IA».", { gioco: SOLITARI.gioco }));
    }
  } catch (err) { $("s-modifica-errore").textContent = err.message; }
  $("s-modifica-ok").disabled = false;
};

// ── Analisi con la chat ──────────────────────────────────────────────

let chatS = null;             // {nome, cerca, testo, file}
async function apriChatS(cerca) {
  if (cerca && schedaS.analisi && !confirm(tr("«{nome}» ha già un'analisi: se la chat trova le regole, importando la risposta viene sostituita. Continuare?", { nome: schedaS.nome }))) return;
  chatS = { nome: schedaS.nome, cerca };
  $("s-chat-titolo").textContent = `${cerca ? tr("Cerca regole via chat IA") : tr("Analizza via chat IA")}: ${chatS.nome}`;
  $("s-chat-nota").textContent = cerca ? tr("Nella chat deve essere attiva la ricerca in rete.") : tr("La chat riceve le regole del gioco e il formato in cui scriverne l'analisi.");
  $("s-chat-errore").textContent = $("s-chat-testo").value = $("s-chat-risposta").value = "";
  $("s-chat-ia").value = ricorda.leggi("ia_chat", "");
  $("s-chat-regole").hidden = $("s-chat-passi").hidden = true; $("s-chat-ok").disabled = true;
  $("s-chat").showModal();
  await preparaChatS();
}
async function preparaChatS(testo) {
  const mia = chatS;
  $("s-chat-errore").textContent = ""; $("s-chat-prepara").disabled = true;
  try {
    const r = await chiedi("/api/solitari/richiesta", { nome: mia.nome, cerca: mia.cerca, ...(testo ? { testo } : {}) });
    if (mia !== chatS) return;
    $("s-chat-regole").hidden = !r.serve_testo; $("s-chat-passi").hidden = !!r.serve_testo;
    if (r.serve_testo) $("s-chat-serve").replaceChildren(tr("Da qui non riesco a leggere la pagina con le regole.") + " ",
      ...(r.link ? [el("a", { href: r.link, target: "_blank", rel: "noopener noreferrer", textContent: tr("Aprila") }), tr(", copiane il testo e incollalo qui sotto.")] : [tr("Scrivile o incollale qui sotto.")]));
    else Object.assign(chatS, r);
    $("s-chat-ok").disabled = !!r.serve_testo;
  } catch (e) { $("s-chat-errore").textContent = e.message; }
  $("s-chat-prepara").disabled = false;
}
$("s-chat-prepara").onclick = () => { const t = $("s-chat-testo").value.trim(); if (t) preparaChatS(t); else $("s-chat-errore").textContent = tr("Mancano le regole."); };
$("s-chat-file").onclick = () => { scarica(chatS.file, chatS.testo); attivita(tr("{file}: nei download.", { file: chatS.file })); };
$("s-chat-copia").onclick = async () => {
  try { await navigator.clipboard.writeText(chatS.testo); attivita(tr("Richiesta copiata negli appunti.")); }
  catch { $("s-chat-errore").textContent = tr("Il browser non mi lascia copiare: scarica la richiesta come file."); }
};
$("s-chat-annulla").onclick = () => $("s-chat").close();
$("s-chat-ok").onclick = async () => {
  const risposta = $("s-chat-risposta").value.trim(), ia = $("s-chat-ia").value.trim();
  if (!risposta) { $("s-chat-errore").textContent = tr("Incolla prima la risposta della chat."); return; }
  $("s-chat-ok").disabled = true; $("s-chat-errore").textContent = "";
  ricorda.scrivi("ia_chat", ia);
  attivita(tr("{nome}: controllo la risposta e provo il gioco…", { nome: chatS.nome }));
  try {
    const { esito } = await chiedi("/api/solitari/importa", { nome: chatS.nome, cerca: chatS.cerca, risposta, ia });
    $("s-chat").close(); attivita(esito);
    await aggiornaSolitari();
  } catch (e) { $("s-chat-errore").textContent = e.message + "\n" + tr("Copia questo messaggio nella chat e chiedi di correggere la risposta."); attivita(tr("{nome}: risposta non importata.", { nome: chatS.nome })); }
  $("s-chat-ok").disabled = false;
};

// ── Il database intero ───────────────────────────────────────────────

$("s-aggiorna").onclick = async e => {
  const b = e.currentTarget;
  b.disabled = true; attivita(tr("Database Solitari: leggo l'elenco di Wikipedia…"));
  try { const d = await chiedi("/api/solitari/aggiorna", {}); attivita(tr("Elenco aggiornato: {nuovi} su {totale}.", { nuovi: quanti(d.nuovi, "gioco nuovo", "giochi nuovi"), totale: d.totale })); await aggiornaSolitari(); }
  catch (err) { attivita(err.message); alert(err.message); }
  b.disabled = false;
};
$("s-fornito").onclick = async () => {
  if (!confirm(tr("Togliere le tue modifiche al Database Solitari e riprendere quello del sito?") + "\n\n"
    + tr("L'operazione non si può annullare. «I tuoi giochi» non cambiano."))) return;
  try { await chiedi("/api/solitari/fornito", {}); attivita(tr("Database Solitari: ripreso quello del sito.")); } catch (e) { attivita(e.message); }
  await aggiornaSolitari();
};
$("s-cerca").oninput = $("s-filtro").onchange = $("s-fonte").onchange = mostraSolitari;
