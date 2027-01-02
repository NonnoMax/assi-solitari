"use strict";
// La pagina senza server: risponde alle stesse richieste di web/server.py, con i file già pronti
// (dati/) e con il Python del browser (python.js). Un Python per le analisi e uno per il gioco a
// mano, così si gioca anche mentre un'analisi gira.

(() => {
  // la finestra della partita a mano usa il Python della pagina che l'ha aperta: le prove del wizard
  // stanno là, e non se ne avvia un altro
  if (new URLSearchParams(location.search).get("finestra") === "mano" && window.opener?.senzaServer) {
    const madre = window.opener;
    window.senzaServer = async (via, dati) => {
      if (madre.closed || !madre.senzaServer) throw new Error(tr("La pagina dell'analizzatore è chiusa: riaprila e ricomincia la partita da lì."));
      return madre.senzaServer(via, dati);
    };
    return;
  }

  const prove = new Map();              // i giochi in prova dal wizard: nome e codice

  // gli errori di python.js, che non ha le traduzioni: testo italiano e valori
  const tradotti = valori => valori && Object.fromEntries(Object.entries(valori).map(([k, v]) => [k, tr(String(v))]));

  class Python {
    constructor() { this.attese = new Map(); this.n = 0; this.avvia(); }
    avvia() {
      this.w = new Worker("browser/python.js", { type: "module" });
      this.stato = new Promise((si, no) => { this.si = si; this.no = no; });
      this.stato.catch(() => {});
      this.w.onmessage = ({ data }) => {
        if (data.pronto) return this.si();
        if (data.guasto) return this.rompi(tr(data.guasto, tradotti(data.valori)));
        if (data.giocati) segnaGiocati(data.giocati);
        const a = this.attese.get(data.n);
        if (!a) return;
        if (data.notizia) return a.notizia(data.notizia);
        this.attese.delete(data.n);
        if (data.errore) a.no(new Error(tr(data.errore, tradotti(data.valori)))); else a.si(data.risposta);
      };
      this.w.onerror = e => this.rompi(e.message || tr("il programma non parte in questo browser"));
    }
    rompi(testo) {
      const e = new Error(tr("Python non è partito: {errore}", { errore: testo }));
      this.no(e);
      for (const a of this.attese.values()) a.no(e);
      this.attese.clear();
    }
    chiedi(nome, dati, notizia, gioco = dati.gioco, byte) {
      return new Promise((si, no) => {
        const n = ++this.n;
        this.attese.set(n, { si, no, notizia });
        this.w.postMessage({ n, nome, dati, gioco, byte, prova: prove.get(gioco) });
      });
    }
    // un calcolo non si interrompe da fuori: si butta quel Python e se ne prepara un altro
    ferma() { this.w.terminate(); this.attese.clear(); this.avvia(); }
  }

  const analisi = new Python();
  let mano = null;                      // parte alla prima partita a mano
  const altro = () => mano ??= new Python();
  // il Python che risponde subito: quello delle analisi, se non ne sta facendo una
  const libero = () => piano?.in_corso || confronto?.in_corso || [...lavori.values()].some(l => !l.finito) ? altro() : analisi;
  const lavori = new Map();
  let ultimo = 0;

  class Lavoro {
    // `daRegistrare`: un'analisi, che finita entra nel Database Partite (`diPiano`: la sua etichetta)
    constructor(gioco, params, richiesta, daRegistrare = false, diPiano = null) {
      Object.assign(this, { id: String(++ultimo), gioco, params, daRegistrare, diPiano, notevoli: {}, notizie: [], finito: false, sveglia: [] });
      lavori.set(this.id, this);
      this.fine = new Promise(f => { this.dichiaraFine = f; });
      analisi.chiedi("lavora", richiesta, n => this.aggiungi(n))
        .then(() => this.registra(analisi)).then(() => this.chiudi(), e => { if (!this.finito) this.aggiungi(["errore", e.message]); this.chiudi(); });
    }
    // come il server: si registra quello che è finito o fermato, non quello che è andato in errore
    async registra(python) {
      const di = nome => this.notizie.filter(n => n[0] === nome).map(n => n[1]), fine = di("fine")[0];
      if (!this.daRegistrare || !fine) return;
      this.daRegistrare = false;
      try {
        const { registrata } = await python.chiedi("registra", { gioco: this.gioco, params: this.params, righe: di("stat").map(s => s.dati), serie: di("serie"),
          interrotta: fine.interrotta, carte: Object.values(this.notevoli)[0]?.mazzo.length ?? null, piano: this.diPiano });
        this.registrata = registrata;
        if (registrata) dispatchEvent(new Event("archivio-cambiato"));
      } catch (e) {
        this.guasto = e.message;
        if (!this.finito) this.notizie.push(["riga", [tr("Analisi non salvata nel Database Partite: {errore}", { errore: e.message }) + "\n", "warn"]]);
        else attivita(tr("Analisi non salvata nel Database Partite: {errore}", { errore: e.message }));
      }
    }
    aggiungi(n) {
      if (this.finito) return;
      if (n[0] === "notevole") this.notevoli[n[1].tipo] = n[1];
      if (n[0] === "progresso") this.avanzamento = n[1][1] ? n[1][0] / n[1][1] : 0;
      this.notizie.push(n); this.avvisa();
    }
    chiudi() { this.finito = true; this.avvisa(); this.dichiaraFine(); }
    avvisa() { this.sveglia.splice(0).forEach(f => f()); }
    ferma() {
      if (this.finito) return;
      this.aggiungi(["fine", { interrotta: true }]); this.finito = true; this.avvisa(); analisi.ferma();
      this.registra(mano ?? analisi).then(() => this.dichiaraFine());
    }
    async novita(da) {
      if (!this.finito && this.notizie.length <= da) await new Promise(f => this.sveglia.push(f));
      return { notizie: this.notizie.slice(da), prossima: this.notizie.length, finito: this.finito };
    }
  }

  // ── Piano di analisi: un gioco dopo l'altro, come web/piani.py ──
  let piano = null;
  async function eseguiPiano(p) {
    for (const gioco of p.giochi) {
      if (p.fermato) break;
      p.n++; p.gioco = gioco; p.lavoro = null;
      try {
        const params = await analisi.chiedi("piano_gioco", { gioco, piano: p.scelte, opzioni: p.opzioni });
        if (p.fermato) break;
        const l = p.lavoro = new Lavoro(gioco, params, { gioco, params, opzioni: p.opzioni }, true, p.etichetta);
        await l.fine;
        lavori.delete(l.id);
        const errore = l.notizie.find(n => n[0] === "errore")?.[1].trim().split("\n").at(-1);
        if (l.registrata) p.registrate++;
        if (errore || !l.registrata && !p.fermato) p.errori.push(`${gioco}: ${errore ?? l.guasto ?? tr("nessuna statistica prodotta")}`);
      } catch (e) { p.errori.push(`${gioco}: ${e.message}`); }
    }
    p.in_corso = false;
  }
  // la riga che si legge mentre un piano gira e quando è finito
  function messaggio(piano, { in_corso, fermato, n, gioco, errori }, totale, fatti) {
    if (in_corso) return fermato ? tr("{piano}: mi fermo dopo la partita in corso…", { piano }) : tr("{piano}: {nome} (gioco {n} di {totale})", { piano, nome: gioco ?? "", n: Math.max(1, n), totale });
    return (fermato ? tr("{piano} fermato: {fatti}", { piano, fatti }) : tr("{piano} finito: {fatti}", { piano, fatti }))
      + (errori.length ? tr(", {n} con errori", { n: errori.length }) : "") + ".";
  }
  function statoPiano() {
    if (!piano) return {};
    const { etichetta, in_corso, n, registrate, errori, lavoro } = piano, totale = piano.giochi.length;
    return { etichetta, in_corso, n, totale, registrate, errori: [...errori],
      avanzamento: in_corso ? Math.min(1, (Math.max(0, n - 1) + (lavoro?.avanzamento ?? 0)) / totale) : 1,
      messaggio: messaggio(tr("Piano «{etichetta}»", { etichetta }), piano, totale, tr("{n} analisi registrate su {totale} giochi", { n: registrate, totale })) };
  }
  const occupatoDalPiano = () => {
    if (piano?.in_corso) throw new Error(tr("C'è già un piano di analisi in corso: aspetta che finisca o fermalo."));
    if (confronto?.in_corso) throw new Error(tr("C'è già un piano di confronto in corso: aspetta che finisca o fermalo."));
  };
  const occupato = () => { occupatoDalPiano(); if ([...lavori.values()].some(l => !l.finito)) throw new Error(tr("C'è un'analisi in corso: aspetta che finisca o fermala.")); };

  // ── Piano confronto motori BT: come web/piani.py, con il report alla fine ──
  let confronto = null;
  async function eseguiConfronto(c) {
    const { giochi } = c.scelte;
    for (const gioco of giochi) {
      if (c.fermato) break;
      c.n++; c.gioco = gioco;
      const l = c.lavoro = new Lavoro(gioco, c.scelte, { gioco, params: c.scelte, confronto: true, opzioni: c.opzioni });
      await l.fine;
      lavori.delete(l.id);
      const errore = l.notizie.find(n => n[0] === "errore")?.[1].trim().split("\n").at(-1) ?? "";
      if (errore) c.errori.push(`${gioco}: ${errore}`);
      c.esiti.push({ nome: gioco, righe: l.notizie.filter(n => n[0] === "partita").map(n => n[1]), errore });
    }
    try { c.report = await altro().chiedi("confronto_report", { scelte: c.scelte, esiti: c.esiti, fermato: c.fermato }, null, null); }
    catch (e) { c.errori.push(tr("Report: {errore}", { errore: e.message })); }
    c.in_corso = false;
  }
  function statoConfronto() {
    if (!confronto) return {};
    const { in_corso, n, errori, lavoro, report, esiti } = confronto, totale = confronto.scelte.giochi.length;
    return { etichetta: tr("Piano confronto motori BT"), in_corso, n, totale, errori: [...errori], report: !!report,
      avanzamento: in_corso ? Math.min(1, (Math.max(0, n - 1) + (lavoro?.avanzamento ?? 0)) / totale) : 1,
      messaggio: messaggio(tr("Piano confronto motori BT"), confronto, totale, tr("{n} di {totale} giochi", { n: esiti.length, totale })) };
  }

  // l'articolo di Wikipedia con le regole di un gioco, da dare alla chat
  async function daWikipedia(titolo) {
    const r = await fetch("https://en.wikipedia.org/w/api.php?" + new URLSearchParams({ action: "query", prop: "revisions", rvprop: "content",
      rvslots: "main", redirects: 1, format: "json", formatversion: 2, origin: "*", titles: titolo }));
    return (await r.json()).query?.pages?.[0]?.revisions?.[0]?.slots?.main?.content ?? null;
  }

  // quali giochi hanno già partite o analisi: servono ai filtri prima che Python sia pronto
  function segnaGiocati(g) { ricorda.scrivi("giocati", JSON.stringify(g)); }
  async function elenco() {
    const d = await file("giochi.json");
    try {
      const g = JSON.parse(ricorda.leggi("giocati", "{}"));
      for (const x of d.giochi) for (const k of ["mano", "analisi"]) x.caratteristiche[k] = !!g[k]?.includes(x.file);
    } catch { /* si riparte dal prossimo salvataggio */ }
    return d;
  }

  const trova = id => {
    const l = lavori.get(id);
    if (!l) throw new Error(tr("Questa analisi non è più in memoria: rilanciala."));
    return l;
  };
  async function file(nome) {
    const r = await fetch(`dati/${LINGUA}/${nome}`);
    if (!r.ok) throw new Error(tr("Non trovato: {nome}", { nome }));
    return r.json();
  }
  window.senzaServer = async (via, dati) => {
    if (via === "/api/giochi") return elenco();
    if (via === "/api/mazzi") return file("mazzi.json");
    if (via === "/api/menu") return file("menu.json");
    if (via === "/api/wizard") return file("wizard.json");
    if (via === "/api/archivio/scarica") {
      const { leggi } = await import("./deposito.js"), byte = await leggi();
      if (!byte) throw new Error(tr("Il Database Partite è ancora vuoto."));
      scarica("partite.db", byte);
      return {};
    }
    if (via === "/api/archivio/unisci") return libero().chiedi("archivio_unisci", {}, null, null, dati.byte);
    if (via === "/api/archivio" || /^\/api\/archivio\/(gioco|frequenze|salvata|cancella)$/.test(via))
      return libero().chiedi(via.slice(5).replace("/", "_"), dati, null, null);
    if (/^\/api\/piano\/(avvisi|ripeti)$/.test(via)) return libero().chiedi("piano_" + via.slice(11), dati, null, null);
    if (via === "/api/piano") return statoPiano();
    if (via === "/api/piano/avvia") {
      occupato();
      const scelte = await analisi.chiedi("piano_prepara", dati, null, null);
      occupato();
      piano = { scelte, etichetta: scelte.etichetta, giochi: scelte.giochi, opzioni: dati.opzioni, n: 0, registrate: 0, errori: [], in_corso: true, fermato: false };
      eseguiPiano(piano);
      return statoPiano();
    }
    if (via === "/api/piano/ferma") {
      if (piano?.in_corso) { piano.fermato = true; piano.lavoro?.ferma(); } else piano = null;
      return statoPiano();
    }
    if (via === "/api/confronto") return statoConfronto();
    if (via === "/api/confronto/avvia") {
      occupato();
      const scelte = await analisi.chiedi("confronto_prepara", dati, null, null);
      occupato();
      confronto = { scelte, opzioni: dati.opzioni, n: 0, esiti: [], errori: [], report: null, in_corso: true, fermato: false };
      eseguiConfronto(confronto);
      return statoConfronto();
    }
    if (via === "/api/confronto/ferma") {
      if (confronto?.in_corso) { confronto.fermato = true; confronto.lavoro?.ferma(); } else confronto = null;
      return statoConfronto();
    }
    if (via === "/api/confronto/report") {
      if (!confronto?.report) throw new Error(tr("Il report non è più in memoria."));
      return confronto.report;
    }
    if (via.startsWith("/api/solitari/")) {
      const azione = "solitari_" + via.slice(14);
      // un gioco che coincide con uno del sito: ne serve il file
      const uguale = azione === "solitari_importa" && /"coincide_con"\s*:\s*"(\w+)"/.exec(dati.risposta)?.[1];
      const r = await libero().chiedi(azione, dati, null, uguale && giochi.some(g => g.file === uguale) ? uguale : null);
      if (azione !== "solitari_richiesta" || !r.wikipedia) return r;
      const testo = await daWikipedia(r.wikipedia).catch(() => null);
      return testo ? libero().chiedi(azione, { ...dati, testo: testo.slice(0, 60000) }, null, null) : r;
    }
    if (via === "/api/wizard/apri") return libero().chiedi("wizard_apri", dati);
    if (/^\/api\/wizard\/(importa|esporta|pulsante|predefinito)$/.test(via)) return libero().chiedi("wizard_" + via.slice(12), dati);
    if (via === "/api/wizard/genera" || via === "/api/wizard/tavolo") return libero().chiedi("wizard_" + via.slice(12), dati, null, dati.base);
    if (via === "/api/wizard/prova") {
      const { scheda, ...prova } = await libero().chiedi("wizard_prova", dati, null, dati.base);
      prove.set(prova.id, prova);
      return scheda;
    }
    if (via.startsWith("/api/giochi/")) return file(`schede/${via.slice(12)}.json`);
    const novita = /^\/api\/lavori\/(\d+)\?da=(\d+)$/.exec(via);
    if (novita) return trova(novita[1]).novita(+novita[2]);
    if (via === "/api/analisi") {
      occupatoDalPiano();
      const { gioco, opzioni } = dati, params = await analisi.chiedi("prepara", dati);
      return { id: new Lavoro(gioco, params, { gioco, params, opzioni }, true).id };
    }
    if (via === "/api/replay" || via === "/api/mazzo") {
      const l = trova(dati.analisi), voce = l.notevoli[dati.tipo];
      if (!voce) throw new Error(tr("Questa analisi non ha una partita di questo tipo."));
      occupatoDalPiano();
      const chi = { gioco: l.gioco, params: l.params, voce };
      if (via === "/api/mazzo") {
        const m = await analisi.chiedi("mazzo", chi);
        scarica(m.file, m.testo);
        return { file: tr("{file}, nei download", m) };
      }
      return { id: new Lavoro(l.gioco, l.params, { gioco: l.gioco, params: await analisi.chiedi("replay", chi), area: dati.area, opzioni: dati.opzioni }).id };
    }
    if (via === "/api/ferma") { trova(dati.id).ferma(); return {}; }
    if (via === "/api/mano") return altro().chiedi("mano", dati);
    if (via === "/api/mano/azione") return altro().chiedi("azione", dati);
    if (via === "/api/mano/salva") return altro().chiedi("mano_salva", dati);
    throw new Error(tr("Qui non si può fare."));
  };

  document.documentElement.classList.add("senza-server");
  addEventListener("DOMContentLoaded", async () => {
    attivita(tr("Preparo Python nel browser: la prima volta scarica circa 10 MB…"));
    const inizio = performance.now();
    try { await analisi.stato; attivita(tr("Python è pronto ({inizio}).", { inizio: durata(performance.now() - inizio) })); }
    catch (e) { attivita(e.message); }
  });
})();
