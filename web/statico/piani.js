"use strict";
// Piano analisi partite: si scelgono i giochi e le opzioni comuni; il piano gira uno dopo l'altro
// nel server (web/piani.py) o nella pagina (browser/ponte.js), e la riga in fondo lo segue.

const sceltiPiano = new Set();

const cartaPiano = file => giochi.find(g => g.file === file)?.piano;
function visibiliPiano() {                         // passano i filtri dell'elenco, più i già spuntati
  const filtri = filtriScelti(), parole = $("n-cerca").value.toLowerCase().split(/\s+/).filter(Boolean);
  return giochi.filter(g => (passaFiltri(g, filtri) || sceltiPiano.has(g.file))
    && parole.every(p => (g.nome + " " + g.file).toLowerCase().includes(p)));
}

function apriPiano(ripeti = null) {
  conMenu(async () => {
    if (rigaAnalisi.vivo?.in_corso) { attivita(tr("C'è già un piano di analisi in corso: aspetta che finisca o fermalo.")); return; }
    $("n-motore").replaceChildren(...datiMenu.motori.map(m => el("option", { value: m.id, title: m.breve, textContent: `${m.sigla} · ${m.nome}` })));
    sceltiPiano.clear();
    let s = { etichetta: tr("Piano {data}", { data: dataOra(new Date()) }) };
    if (ripeti) try {
      s = await chiedi("/api/piano/ripeti", { piano: ripeti });
      const mancano = s.giochi.filter(g => !cartaPiano(g));
      for (const g of s.giochi) if (cartaPiano(g)) sceltiPiano.add(g);
      if (!sceltiPiano.size) throw new Error(tr("Nessun gioco del piano «{ripeti}» è più installato.", { ripeti }));
      if (mancano.length) alert(tr("Non più installati, restano fuori dal piano: {nomi}", { nomi: mancano.join(", ") }));
    } catch (e) { attivita(e.message); alert(e.message); return; }
    $("n-etichetta").value = s.etichetta;
    $("n-partite").value = s.partite ?? 100;
    $("n-motore").value = s.motore ?? "gioco";
    if ($("n-motore").selectedIndex < 0) $("n-motore").value = "gioco";
    $("n-lookahead").value = s.lookahead ?? 2;
    $("n-ciclo").checked = !!s.ribaltamenti;
    [$("n-da").value, $("n-a").value] = s.ribaltamenti ?? [0, 3];
    $("n-cerca").value = "";
    passoPiano(false); mostraGiochiPiano();
    $("piano").showModal();
  });
}

function mostraGiochiPiano() {
  $("n-giochi").replaceChildren(...visibiliPiano().map(g => el("li", {}, el("label", {},
    el("input", { type: "checkbox", value: g.file, checked: sceltiPiano.has(g.file),
      onchange: e => { if (e.target.checked) sceltiPiano.add(g.file); else sceltiPiano.delete(g.file); contiPiano(); } }), g.file))));
  contiPiano();
}

function contiPiano() {
  const filtri = filtriScelti(), fuori = giochi.filter(g => !passaFiltri(g, filtri) && !sceltiPiano.has(g.file)).length;
  const conRib = [...sceltiPiano].filter(g => cartaPiano(g).ribaltamenti).length;
  $("n-totale").textContent = quanti(sceltiPiano.size, "gioco scelto", "giochi scelti") + "."
    + (fuori ? " " + tr("{quanti} dai filtri dell'elenco dei giochi.", { quanti: quanti(fuori, "escluso", "esclusi") }) : "");
  $("n-ribaltamenti").hidden = !conRib;
  $("n-ciclo-testo").textContent = tr("Cicla i ribaltamenti ({giochi}) da", { giochi: quanti(conRib, "gioco", "giochi") });
  $("n-da").disabled = $("n-a").disabled = !$("n-ciclo").checked;
  $("n-avanti").disabled = !sceltiPiano.size;
}

function sceltePiano() {
  const n = id => $(id).valueAsNumber, conRib = [...sceltiPiano].some(g => cartaPiano(g).ribaltamenti);
  return { etichetta: $("n-etichetta").value, giochi: giochi.map(g => g.file).filter(f => sceltiPiano.has(f)),
    partite: n("n-partite"), motore: $("n-motore").value, lookahead: n("n-lookahead"),
    ribaltamenti: conRib && $("n-ciclo").checked ? [n("n-da"), n("n-a")] : null };
}

function passoPiano(conferma) {
  $("n-scelte").hidden = conferma; $("n-conferma").hidden = !conferma;
  $("n-errore").textContent = "";
}

$("n-scelte").onsubmit = async e => {
  e.preventDefault();
  $("n-avanti").disabled = true;
  try {
    const scelte = sceltePiano();
    const { sommario, dettaglio } = await chiedi("/api/piano/avvisi",
      { ...scelte, schede: Object.fromEntries(scelte.giochi.map(g => [g, cartaPiano(g)])) });
    $("n-sommario").textContent = sommario;
    $("n-dettagli").hidden = !dettaglio; $("n-dettagli").open = false; $("n-dettaglio").textContent = dettaglio;
    $("n-tempi").replaceChildren(avvisoTempi(tr("{giochi}, {partite} l'uno per ogni livello di look-ahead.", { giochi: quanti(scelte.giochi.length, "gioco", "giochi"), partite: quanti(scelte.partite, "partita", "partite") })));
    passoPiano(true); $("n-avvia").focus();
  } catch (err) { $("n-errore").textContent = err.message; }
  $("n-avanti").disabled = !sceltiPiano.size;
};
$("n-avvia").onclick = async () => {
  $("n-avvia").disabled = true;
  try {
    const p = await chiedi("/api/piano/avvia", sceltePiano());
    $("piano").close();
    rigaAnalisi.segui(p);
  } catch (e) { passoPiano(false); $("n-errore").textContent = e.message; }
  $("n-avvia").disabled = false;
};
$("n-indietro").onclick = () => passoPiano(false);
$("n-annulla").onclick = () => $("piano").close();
$("n-cerca").oninput = mostraGiochiPiano;
$("n-ciclo").onchange = contiPiano;
$("n-da").onchange = () => { $("n-a").min = $("n-da").value; if ($("n-a").valueAsNumber < $("n-da").valueAsNumber) $("n-a").value = $("n-da").value; };
$("n-tutti").onclick = $("n-nessuno").onclick = e => {
  for (const g of visibiliPiano()) if (e.target.id === "n-tutti") sceltiPiano.add(g.file); else sceltiPiano.delete(g.file);
  mostraGiochiPiano();
};
$("n-filtri").onclick = () => {
  $("filtri").showModal();
  $("filtri").addEventListener("close", mostraGiochiPiano, { once: true });
};

// ── La riga in fondo, una per piano (anche confronto.js) ─────────────

// quanto manca, contando da quando la pagina ha cominciato a guardare; i giochi non durano tutti uguale
const tempo = s => s < 90 ? quanti(Math.max(1, Math.round(s)), "secondo", "secondi") : s < 5400 ? tr("{n} minuti", { n: Math.round(s / 60) }) : tr("{n} ore", { n: numero(+(s / 3600).toFixed(1)) });

// `id`: il pezzo degli id nella pagina; `via`: la richiesta; `nuovo(p, prima)` a ogni novità, `finito(p)` una volta sola
function creaRiga(id, via, { nuovo = () => {}, finito, pronto }) {
  const riga = { vivo: null };
  let orologio = null, visto = null;
  const vedi = $(id + "-vedi");
  riga.segui = p => {
    clearTimeout(orologio);
    const prima = riga.vivo;
    riga.vivo = p.etichetta ? p : null;
    $("riga-" + id).hidden = !riga.vivo;
    if (!riga.vivo) { visto = null; return; }
    if (!prima?.in_corso) visto = p.in_corso ? { ora: performance.now(), a: p.avanzamento } : null;
    const passati = visto ? (performance.now() - visto.ora) / 1000 : 0, fatto = visto ? p.avanzamento - visto.a : 0;
    $(id + "-testo").textContent = p.messaggio + (p.in_corso && passati > 5 && fatto > 0.01 ? " · " + tr("circa {tempo} alla fine", { tempo: tempo(passati * (1 - p.avanzamento) / fatto) }) : "");
    $(id + "-testo").title = p.errori.join("\n");
    $(id + "-avanzamento").value = p.avanzamento; $(id + "-avanzamento").hidden = !p.in_corso;
    $(id + "-ferma").hidden = !p.in_corso;
    vedi.hidden = p.in_corso || !pronto(p); $(id + "-chiudi").hidden = p.in_corso;
    nuovo(p, prima);
    if (p.in_corso) orologio = setTimeout(riga.chiedi, 700);
    else if (prima?.in_corso) {
      attivita(p.messaggio);
      if (p.errori.length) alert(p.messaggio + "\n\n" + p.errori.join("\n"));
      finito(p);
    }
  };
  riga.chiedi = async () => {
    try { riga.segui(await chiedi(via)); }
    catch (e) { attivita(e.message); if (riga.vivo?.in_corso) orologio = setTimeout(riga.chiedi, 3000); }
  };
  const ferma = async () => { try { riga.segui(await chiedi(via + "/ferma", {})); } catch (e) { attivita(e.message); } };
  $(id + "-ferma").onclick = async e => { e.target.disabled = true; await ferma(); e.target.disabled = false; };
  $(id + "-chiudi").onclick = ferma;
  addEventListener("DOMContentLoaded", riga.chiedi);         // ricaricando la pagina il piano del server c'è ancora
  addEventListener("beforeunload", e => { if (window.senzaServer && riga.vivo?.in_corso) e.preventDefault(); });
  return riga;
}

const rigaAnalisi = creaRiga("piano", "/api/piano", {
  pronto: p => p.registrate,
  nuovo: (p, prima) => { if (prima && p.registrate > prima.registrate) rinfresca(); },
  finito: () => caricaElenco().catch(() => {}),
});
$("piano-vedi").onclick = () => {
  Object.assign(ARCHIVIO, { piano: rigaAnalisi.vivo.etichetta, scheda: "analisi" }); ARCHIVIO.scelti.clear();
  if (location.hash === "#partite") aggiornaArchivio(); else location.hash = "partite";
};

// ── Prima di partire: quanto può durare ──────────────────────────────

// Quante volte il browser è più lento dell'applicazione, misurato sugli stessi mazzi (docs/sviluppo/web.md)
const LENTEZZA = /Firefox\//.test(navigator.userAgent) ? 4 : 3;
function avvisoTempi(quante) {
  const forte = t => el("strong", { textContent: t }), p = (...x) => el("p", {}, ...x);
  const lungo = tr("Un piano impegnativo può durare ore: contano il numero di partite, i giochi, il look-ahead e soprattutto il motore, che può essere decine di volte più lento di quello standard.");
  if (!window.senzaServer) return el("div", { className: "avviso", role: "note" }, p(forte(tr("Può volerci molto tempo.") + " "), quante + " " + lungo),
    p(tr("Qui i giochi girano su questo computer, alla stessa velocità dell'applicazione. Il piano continua anche se chiudi la pagina, finché il programma resta acceso.")));
  const dove = datiMenu.scarica ? el("a", { href: datiMenu.scarica, target: "_blank", rel: "noopener", textContent: tr("scarica l'applicazione") }) : tr("usa l'applicazione da scaricare");
  return el("div", { className: "avviso", role: "note" }, p(forte(tr("Può volerci molto tempo.") + " "), quante + " " + lungo),
    p(...grassetti(tr("In questo browser i giochi vanno **circa {n} volte più piano dell'applicazione**: quello che lì dura 10 minuti, qui ne dura circa {minuti}. La scheda deve restare aperta fino alla fine.",
      { n: LENTEZZA, minuti: LENTEZZA * 10 }))),
    p(...tr("Per un piano lungo {dove}, nella versione per Linux o per Windows. Qui conviene provare con pochi giochi e poche partite.").split(/(\{dove\})/)
      .map(x => x === "{dove}" ? dove : x)));
}
