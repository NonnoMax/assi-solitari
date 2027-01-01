"use strict";
// La riga dei menu: le voci dell'applicazione che valgono anche qui. Voci, spiegazioni, temi e
// testi arrivano da web/menu.py; le scelte restano in questo browser e partono con ogni richiesta
// (vedi `chiedi` in app.js), senza toccare quelle dell'applicazione.

let datiMenu = null;

const conMenu = async azione => {
  try { datiMenu ??= await chiedi("/api/menu"); } catch (e) { attivita(e.message); return; }
  azione();
};
const giocoAperto = () => scheda && !$("gioco").hidden;

const MENU = [
  { titolo: tr("File"), voci: [
    { testo: tr("Apri un gioco da file…"), aiuto: tr("Un gioco scaricato da qui, o un'analisi esportata dall'applicazione: si apre nel wizard"),
      fa: () => $("w-carica").click() },
    { testo: tr("Scarica il gioco…"), aiuto: tr("Il gioco aperto nel wizard, o uno dei tuoi: un file da conservare"),
      spenta: () => !(!$("wizard").hidden || giocoAperto() && scheda.mio),
      fa: () => $(!$("wizard").hidden ? "w-scarica" : "mio-scarica").click() },
    null,
    { testo: tr("Spegni"), aiuto: tr("Chiude il programma che serve questa pagina"), nascosta: () => !!window.senzaServer, fa: () => $("spegni").click() },
  ] },
  { titolo: tr("Strumenti"), voci: () => [
    $("wizard").hidden ? { testo: tr("Wizard…"), aiuto: tr("Costruisci un solitario nuovo, o riprendi quello che stavi facendo"), fa: apriOAbbandona }
      : { testo: tr("Abbandona wizard…"), aiuto: tr("Esce dal wizard, dopo conferma"), fa: apriOAbbandona },
    { testo: tr("Apri il gioco scelto nel wizard"), aiuto: tr("Parte dalle regole del gioco aperto; l'originale resta com'è"),
      spenta: () => !giocoAperto() || scheda.prova && !scheda.mio,
      fa: () => $(scheda.mio ? "mio-modifica" : "modifica").click() },
    null,
    { testo: tr("Piano analisi partite…"), aiuto: tr("Analizza più giochi con le stesse scelte, uno dopo l'altro, per confrontarli"), fa: () => apriPiano() },
    { testo: tr("Piano confronto motori BT"), aiuto: tr("Fa giocare a più motori gli stessi mazzi, su uno o più giochi, e ne dà il report"), fa: () => apriConfronto() },
    null,
    { testo: tr("Database Partite"), aiuto: tr("Le partite giocate a mano, quelle salvate e le analisi fatte"), fa: () => { location.hash = "partite"; } },
    { testo: tr("Database Solitari"), aiuto: tr("Centinaia di solitari raccolti da libri e siti: regole, analisi e quali si possono giocare"), fa: () => { location.hash = "solitari"; } },
  ] },
  { titolo: tr("Opzioni"), voci: () => [
    { testo: tr("Tema e colori…"), aiuto: tr("Sceglie il tema (scuro, chiaro, …) e cambia i singoli colori"), fa: apriTema },
    { testo: tr("Filtri giochi…"), aiuto: tr("Sceglie quali solitari mostrare nell'elenco"), fa: () => $("apri-filtri").click() },
    { testo: tr("Mazzo di carte e semi…"), aiuto: tr("Le carte con cui si disegnano i tavoli, e i semi dei giochi che non li usano tutti"), fa: apriCarte },
    null,
    ...Object.entries(LINGUE).map(([codice, nome]) => ({ testo: `${tr("Lingua")}: ${nome}`, aiuto: tr("La lingua di questa pagina: vale in questo browser"),
      spunta: () => codice === LINGUA, fa: () => cambiaLingua(codice) })),
    null,
    ...datiMenu.opzioni.map(o => ({ testo: o.voce, aiuto: o.aiuto, spunta: () => valoreOpzione(o), fa: () => cambiaOpzione(o) })),
  ] },
  { titolo: tr("Aiuto"), voci: [
    { testo: tr("Scopo…"), tasto: "F1", aiuto: tr("A cosa serve il programma"), fa: () => apriScopo() },
    { testo: tr("Documentazione…"), aiuto: tr("La guida completa, in un'altra scheda"), fa: () => window.open(`guida/${LINGUA === "it" ? "" : LINGUA + "/"}index.html`, "_blank", "noopener") },
    { testo: tr("Scrivi all'autore…"), aiuto: tr("Un errore, una regola sbagliata, un'idea: prepara il messaggio da inviare"), fa: () => apriScrivi() },
    { testo: tr("Autore e versione…"), aiuto: tr("Autore, versione e dove restano i tuoi dati"), fa: apriInfo },
  ] },
];

// ── Le tendine ───────────────────────────────────────────────────────

let tendina = null;           // il pulsante del menu aperto
let perPassaggio = false;     // aperto passandoci sopra: il clic che segue non lo chiude

function chiudiTendina(fuoco = false) {
  if (!tendina) return;
  const b = tendina;
  tendina = null;
  b.setAttribute("aria-expanded", "false");
  b.nextElementSibling.hidden = true;
  if (fuoco) b.focus();
}

function vociVive() { return [...tendina.nextElementSibling.querySelectorAll("button:not(:disabled)")]; }

function apriTendina(b, m, dove = 0) {
  conMenu(() => {
    chiudiTendina();
    const voci = (typeof m.voci === "function" ? m.voci() : m.voci).filter(v => !v?.nascosta?.());
    while (voci.at(-1) === null) voci.pop();
    const elenco = b.nextElementSibling;
    elenco.replaceChildren(...voci.map(v => {
      if (!v) return el("div", { role: "separator" });
      const voce = el("button", { type: "button", tabIndex: -1, title: v.aiuto, disabled: !!v.spenta?.(),
        onclick: () => { chiudiTendina(true); v.fa(); } },
        el("span", { className: "spunta", ariaHidden: "true", textContent: v.spunta?.() ? "✓" : "" }), el("span", { textContent: v.testo }),
        ...(v.tasto ? [el("kbd", { textContent: v.tasto })] : []));
      voce.setAttribute("role", v.spunta ? "menuitemcheckbox" : "menuitem");
      if (v.spunta) voce.setAttribute("aria-checked", String(v.spunta()));
      return voce;
    }));
    tendina = b;
    b.setAttribute("aria-expanded", "true");
    elenco.hidden = false;
    elenco.style.left = "0";                        // dentro la finestra anche sul telefono
    const r = elenco.getBoundingClientRect(), larga = document.documentElement.clientWidth;
    if (r.right > larga - 6) elenco.style.left = Math.max(6 - b.getBoundingClientRect().left, larga - 6 - r.right) + "px";
    if (dove !== null) vociVive().at(dove)?.focus();
  });
}

function preparaMenu() {
  const barra = $("menu");
  MENU.forEach((m, n) => {
    const b = el("button", { type: "button", textContent: m.titolo, tabIndex: n ? -1 : 0 });
    b.setAttribute("role", "menuitem"); b.setAttribute("aria-haspopup", "menu"); b.setAttribute("aria-expanded", "false");
    const elenco = el("div", { className: "tendina", hidden: true });
    elenco.setAttribute("role", "menu"); elenco.setAttribute("aria-label", m.titolo);
    b.onclick = e => {
      if (tendina !== b) apriTendina(b, m, e.detail ? null : 0);
      else if (!perPassaggio) chiudiTendina(true);
      perPassaggio = false;
    };
    // con un menu aperto basta passare sugli altri
    b.onpointerenter = e => { if (tendina && tendina !== b && e.pointerType === "mouse") { perPassaggio = true; apriTendina(b, m, null); } };
    barra.append(el("div", { className: "menu-voce" }, b, elenco));
  });
  const dado = el("button", { type: "button", tabIndex: -1, title: tr("Sceglie a caso un solitario dell'elenco"), onclick: solitarioDelGiorno,
    ariaLabel: tr("Solitario del giorno") }, "🎲", el("span", { className: "solo-largo", textContent: " " + tr("Solitario del giorno") }));
  dado.setAttribute("role", "menuitem");
  barra.append(el("div", { className: "menu-voce" }, dado));

  barra.addEventListener("keydown", e => {
    e.stopPropagation();                            // i tasti del tavolo qui non valgono
    const titoli = [...barra.querySelectorAll(".menu-voce > button")];
    const qui = titoli.indexOf(e.target.closest(".menu-voce").firstElementChild);
    const vai = d => {
      const altro = (qui + d + titoli.length) % titoli.length, aperto = !!tendina;
      chiudiTendina();
      titoli.forEach((t, n) => { t.tabIndex = n === altro ? 0 : -1; });
      titoli[altro].focus();
      if (aperto && MENU[altro]) apriTendina(titoli[altro], MENU[altro]);
    };
    const voci = tendina ? vociVive() : [], v = voci.indexOf(document.activeElement);
    const azioni = {
      ArrowRight: () => vai(1), ArrowLeft: () => vai(-1),
      ArrowDown: () => tendina ? voci[(v + 1) % voci.length]?.focus() : MENU[qui] && apriTendina(titoli[qui], MENU[qui]),
      ArrowUp: () => tendina ? voci.at(v < 0 ? -1 : v - 1)?.focus() : MENU[qui] && apriTendina(titoli[qui], MENU[qui], -1),
      Home: () => voci[0]?.focus(), End: () => voci.at(-1)?.focus(),
      Escape: () => chiudiTendina(true),
    };
    if (e.key === "Tab") { chiudiTendina(); return; }
    if (e.key === "F1") { e.preventDefault(); chiudiTendina(true); apriScopo(); return; }
    if (!azioni[e.key]) return;
    e.preventDefault(); azioni[e.key]();
  });
}
addEventListener("pointerdown", e => { if (tendina && !e.target.closest(".menu-voce")) chiudiTendina(); });
addEventListener("blur", () => chiudiTendina());
document.addEventListener("keydown", e => {
  if (e.key !== "F1" || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  if (!document.querySelector("dialog[open]")) apriScopo();
});

// ── Opzioni di gioco ─────────────────────────────────────────────────

const valoreOpzione = o => opzioniScelte()[o.chiave] ?? o.valore;

function cambiaOpzione(o) {
  const acceso = !valoreOpzione(o);
  scegliOpzione(o.chiave, acceso === o.valore ? undefined : acceso);
  attivita(acceso ? o.acceso : o.spento);
  if (o.chiave === "conta_carte") {
    if (replay) vai(posizione);
    mazzoCambiato();                                // mano.js: ridisegna la partita aperta
  }
}

// il numero delle carte sulle pile nel replay: il valore dell'applicazione arriva con i menu
function contaTutte() {
  const o = datiMenu?.opzioni.find(x => x.chiave === "conta_carte");
  return o ? valoreOpzione(o) : opzioniScelte().conta_carte ?? true;
}

function apriCarte() {
  const mazzo = $("r-mazzo").cloneNode(true);
  mazzo.id = "o-mazzo"; mazzo.value = $("r-mazzo").value;
  mazzo.onchange = () => { $("r-mazzo").value = mazzo.value; $("r-mazzo").dispatchEvent(new Event("change")); };
  $("carte-voci").replaceChildren(
    el("div", { className: "campo" }, el("label", { htmlFor: "o-mazzo", textContent: tr("Mazzo di carte") }), mazzo),
    el("p", { className: "spento", textContent: datiMenu.aiuto_semi }),
    ...datiMenu.semi.map(s => {
      const c = el("select", { id: "o-" + s.chiave }, ...s.voci.map(([v, t]) => el("option", { value: v, textContent: t })));
      c.value = opzioniScelte()[s.chiave] ?? s.valore;
      c.onchange = () => {
        scegliOpzione(s.chiave, c.value === s.valore ? undefined : c.value);
        attivita(`${s.titolo}: ${c.selectedOptions[0].textContent}.`);
      };
      return el("div", { className: "campo" }, el("label", { htmlFor: c.id, textContent: s.titolo }), c);
    }));
  $("carte").showModal();
}

function cambiaLingua(codice) {
  if (codice === LINGUA) return;
  if (inCorso) { attivita(tr("Analisi in corso: ferma l'analisi prima di cambiare lingua.")); return; }
  if (!$("m-partita").hidden && !confirm(tr("La pagina si ricarica e la partita a mano in corso si perde. Cambio lingua?"))) return;
  ricorda.scrivi("lingua", codice);
  location.reload();
}

// ── Tema e colori ────────────────────────────────────────────────────

let temaScelto = null;        // {tema, colori} nella finestra; tema "" = quello di tema.css
let temaPrima = null;

const coloriTema = t => t.tema ? { ...datiMenu.temi[t.tema], ...t.colori }
  : { ...datiMenu.temi[datiMenu.tema.tema], ...datiMenu.tema.colori };

function apriTema() {
  temaPrima = leggiTema();
  temaScelto = temaPrima && datiMenu.temi[temaPrima.tema] ? { tema: temaPrima.tema, colori: { ...temaPrima.colori } } : { tema: "", colori: {} };
  $("t-tema").replaceChildren(el("option", { value: "", textContent: window.senzaServer ? tr("Predefinito") : tr("Quello dell'applicazione") }),
    ...Object.keys(datiMenu.temi).map(n => el("option", { value: n, textContent: tr(n) })));
  $("t-colori").replaceChildren(...Object.entries(datiMenu.colori).filter(([k]) => k !== "CODE_STR").map(([k, [nome, descr]]) => {
    const c = el("input", { type: "color", id: "t-" + k, title: descr }), r = el("button", { type: "button", textContent: "↺", title: tr("Rimette il colore del tema") });
    r.setAttribute("aria-label", tr("{nome}: rimetti il colore del tema", { nome }));
    c.oninput = () => {
      if (!temaScelto.tema) {                       // si parte dai colori dell'applicazione
        temaScelto = { tema: datiMenu.tema.tema, colori: { ...datiMenu.tema.colori } };
      }
      temaScelto.colori[k] = c.value; mostraTema();
    };
    r.onclick = () => { delete temaScelto.colori[k]; mostraTema(); };
    r.dataset.colore = k;
    return el("div", { className: "colore-t" }, el("label", { htmlFor: c.id, textContent: nome, title: descr }), c, r);
  }));
  mostraTema();
  $("tema").showModal();
}

function mostraTema() {
  const tutti = coloriTema(temaScelto), cambiati = temaScelto.colori;
  $("t-tema").value = temaScelto.tema;
  for (const r of $("t-colori").querySelectorAll("[data-colore]")) {
    const k = r.dataset.colore;
    $("t-" + k).value = tutti[k];
    r.disabled = !(k in cambiati);
    r.parentNode.classList.toggle("cambiato", k in cambiati);
  }
  $("t-azzera").disabled = !Object.keys(cambiati).length;
  const contrasto = (a, b) => {
    const [x, y] = [luminanza(tutti[a]), luminanza(tutti[b])].sort((p, q) => q - p);
    return (x + .05) / (y + .05);
  };
  const avvisi = datiMenu.controlli.filter(([a, b, minimo]) => contrasto(a, b) < minimo)
    .map(([a, b, minimo, descr]) => tr("{controllo}: contrasto {rapporto} (meglio almeno {minimo})",
      { controllo: descr, rapporto: numero(+contrasto(a, b).toFixed(1)), minimo: numero(minimo) }));
  $("t-avvisi").textContent = avvisi.length ? tr("⚠ Si leggono poco: {avvisi}.", { avvisi: avvisi.join("; ") })
    : tr("✓ Testo, bordi e selezioni si distinguono bene dallo sfondo.");
  $("t-avvisi").className = avvisi.length ? "t-amber" : "t-win";
  mettiColori(temaScelto.tema ? tutti : null);
}

$("t-tema").onchange = e => { temaScelto = { tema: e.target.value, colori: {} }; mostraTema(); };
$("t-azzera").onclick = () => { temaScelto.colori = {}; mostraTema(); $("t-tema").focus(); };
$("t-annulla").onclick = () => $("tema").close();
$("t-ok").onclick = () => {
  temaPrima = temaScelto.tema ? { ...temaScelto, tutti: coloriTema(temaScelto) } : null;
  if (temaPrima) ricorda.scrivi("tema", JSON.stringify(temaPrima)); else ricorda.togli("tema");
  $("tema").close();
  attivita(tr("Tema: {nome}.", { nome: $("t-tema").selectedOptions[0].textContent }));
};
$("tema").onclose = () => mettiColori(temaPrima?.tutti);      // anche con Esc

// ── Aiuto, solitario del giorno ──────────────────────────────────────

function apriTesto(titolo, contenuto) {
  $("testo-titolo").textContent = titolo;
  if (typeof contenuto === "string") $("testo-corpo").innerHTML = contenuto;      // dal programma
  else $("testo-corpo").replaceChildren(...contenuto);
  $("testo").showModal();
  $("testo-corpo").scrollTop = 0;
}
const apriScopo = () => conMenu(() => apriTesto(tr("Scopo"), datiMenu.scopo));
function apriInfo() {
  const p = testo => el("p", { textContent: testo });
  apriTesto(tr("Autore e versione"), [p(tr("Versione {versione} · {modalita}", infoApp)), p(tr("Autore: {autore}, {anno}", datiMenu)),
    p(tr("Analisi statistica dei solitari e wizard per codificarne di nuovi.")),
    p(tr("Software libero, con licenza GNU GPL versione 3, senza alcuna garanzia. Il testo è nel file LICENSE che accompagna il programma; i componenti di altri, con le loro licenze, in THIRD_PARTY.md.")),
    p(window.senzaServer
      ? tr("Tutto gira in questo browser: giochi, partite e scelte non vengono mandati a nessuno. I tuoi giochi e le preferenze restano nella memoria del browser: se la svuoti si perdono, e con loro il Database Partite: quindi conviene scaricarli.")
      : tr("Il programma gira su questo computer. Analisi, partite e mazzi salvati stanno nella cartella dell'applicazione ({dati}); i giochi costruiti qui e le scelte dei menu restano nella memoria di questo browser.", { dati: datiMenu.dati })),
    el("p", {}, el("button", { type: "button", textContent: tr("Scrivi all'autore…"), onclick: () => { $("testo").close(); apriScrivi(); } }))]);
}

function solitarioDelGiorno() {
  if (inCorso) { attivita(tr("Analisi in corso: ferma l'analisi prima di cambiare gioco.")); return; }
  if (!giochi.length) return;
  const g = giochi[Math.floor(Math.random() * giochi.length)];
  document.body.classList.remove("elenco-aperto");
  location.hash = encodeURIComponent(g.file);
  attivita(tr("🎲 Il solitario del giorno è: {nome}", { nome: g.nome }));
}

for (const d of ["testo", "carte"]) $(d + "-chiudi").onclick = () => $(d).close();
for (const d of ["testo", "carte", "tema"]) $(d).addEventListener("click", chiudiDaFuori);
preparaMenu();
addEventListener("DOMContentLoaded", () => conMenu(() => {}));
