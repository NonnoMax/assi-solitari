// Il Python del browser (Pyodide) in un thread a parte: la pagina resta pronta mentre calcola.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";
import * as deposito from "./deposito.js";

// Qui le traduzioni non ci sono: gli errori partono in italiano, con i valori a parte, e li traduce
// ponte.js. Si chiama tr perché tools/traduzioni.py li trovi.
class Guasto extends Error { constructor(testo, valori) { super(testo); this.valori = valori; } }
const tr = (testo, valori) => new Guasto(testo, valori);
const spedito = e => e instanceof Guasto ? { errore: e.message, valori: e.valori } : null;
const motivo = e => e?.message || "memoria piena";

const scaricati = new Set();
let py = null, pyodide = null;

async function scarica(indirizzo) {
  const r = await fetch(indirizzo);
  if (!r.ok) throw tr("Non riesco a scaricare {indirizzo} ({stato}).", { indirizzo, stato: r.status });
  return r;
}

const pronto = (async () => {
  const [p, programma] = await Promise.all([
    loadPyodide({ env: { SOLITARI_DATI: "/dati", HOME: "/home/pyodide", PYTHONHASHSEED: "0" } }),
    scarica("../programma.zip").then(r => r.arrayBuffer())]);
  p.unpackArchive(programma, "zip", { extractDir: "/programma" });
  p.runPython(`import sys, os; sys.path.insert(0, "/programma"); os.chdir("/programma")
from web import nel_browser`);
  py = p.pyimport("web.nel_browser");
  py.fs = p.FS;
  pyodide = p;
  postMessage({ pronto: true });
})();
pronto.catch(e => postMessage({ guasto: String(e.message || e), valori: e.valori }));

async function conGioco(nome) {
  if (!nome || scaricati.has(nome)) return;
  if (!/^\w+$/.test(nome)) throw tr("Questo gioco non c'è.");
  py.fs.writeFile(`/programma/giochi/${nome}.py`, await (await scarica(`../giochi/${nome}.py`)).text());
  scaricati.add(nome);
}

function conProva(prova) {              // un gioco del wizard, che non sta tra i file del sito
  if (!prova || scaricati.has(prova.id)) return;
  py.prepara_prova(prova.id, prova.nome, prova.codice);
  scaricati.add(prova.id);
}

// ── Database Partite ──
// Prima di un'azione il file arriva dal deposito del browser; dopo ci torna, se è cambiato.
const CON_DB = /^(mano|azione|mano_salva|registra|archivio.*|piano_ripeti)$/;
const versione = b => b && b.length > 28 ? new DataView(b.buffer, b.byteOffset).getUint32(24) : null;      // contatore delle modifiche di SQLite
let senzaDeposito = false;                    // memoria del browser spenta: il database dura quanto la pagina

async function conDb(fai, byte) {
  const file = py.file_partite(), cartella = file.slice(0, file.lastIndexOf("/"));
  py.fs.mkdirTree(cartella);
  if (byte) py.fs.writeFile(py.file_arrivato(), byte);
  if (!senzaDeposito) {
    let iniziato = false;
    try {
      return await deposito.riservato(async () => {
        const prima = await deposito.leggi();
        if (prima) py.fs.writeFile(file, prima); else if (py.fs.analyzePath(file).exists) py.fs.unlink(file);
        iniziato = true;
        const esito = fai();
        if (!py.fs.analyzePath(file).exists) return esito;
        const dopo = py.fs.readFile(file);
        if (versione(dopo) === versione(prima) && dopo.length === prima?.length) return esito;
        try { await deposito.scrivi(dopo); }
        catch (e) { return spedito(tr("Il browser non ha potuto conservare il Database Partite: {errore}", { errore: motivo(e) })); }
        return { ...esito, giocati: JSON.parse(py.chiama("giocati", "{}")).risposta };
      });
    } catch (e) { if (iniziato) throw e; senzaDeposito = true; }
  }
  return fai();
}

// ── Database Solitari ──
// Quello fornito (solitari.zip) si scarica la prima volta che serve. Se il visitatore lo cambia, il
// browser conserva la sua copia con un segno, da cui l'altro Python capisce che deve rileggerla.
let segnoQui;                                 // undefined: ancora da scaricare; null: quello fornito
async function conSolitari(nome, fai) {
  if (segnoQui === undefined) {
    pyodide.unpackArchive(await (await scarica("../solitari.zip")).arrayBuffer(), "zip", { extractDir: "/programma" });
    segnoQui = null;
  }
  const adesso = () => versione(py.fs.readFile(py.file_solitari()));
  let iniziato = false;
  const svolgi = async conserva => {
    if (conserva) {
      const c = await deposito.leggi("solitari"), segno = c?.segno ?? null;
      if (segno !== segnoQui) {
        if (c) { py.fs.writeFile(py.pacco_solitari(), c.pacco); py.solitari_riprendi(); } else py.solitari_azzera();
        segnoQui = segno;
      }
    }
    iniziato = true;
    if (nome === "solitari_fornito") {
      if (conserva) await deposito.togli("solitari");
      py.solitari_azzera(); segnoQui = null;
      return { risposta: {} };
    }
    const prima = adesso(), esito = fai();
    if (conserva && adesso() !== prima) {
      py.solitari_conserva();
      const segno = `${Date.now()}-${Math.random()}`;
      try { await deposito.scrivi({ segno, pacco: py.fs.readFile(py.pacco_solitari()) }, "solitari"); segnoQui = segno; }
      catch (e) { return spedito(tr("Il browser non ha potuto conservare la modifica: {errore}", { errore: motivo(e) })); }
    }
    return esito;
  };
  if (!senzaDeposito) try { return await deposito.riservato(() => svolgi(true), "solitari"); }
  catch (e) { if (iniziato) throw e; senzaDeposito = true; }
  return svolgi(false);
}

let coda = Promise.resolve();                 // un comando alla volta, nell'ordine
onmessage = ({ data }) => { coda = coda.then(() => servi(data)); };

async function servi({ n, nome, dati, gioco, prova, byte }) {
  try {
    await pronto;
    if (prova) conProva(prova); else await conGioco(gioco);
    if (nome === "lavora") {
      py.lavora(JSON.stringify(dati), testo => postMessage({ n, notizia: JSON.parse(testo) }));
      postMessage({ n, risposta: null });
      return;
    }
    const fai = () => JSON.parse(py.chiama(nome, JSON.stringify(dati)));
    postMessage({ n, ...(CON_DB.test(nome) ? await conDb(fai, byte) : nome.startsWith("solitari_") ? await conSolitari(nome, fai) : fai()) });
  } catch (e) {
    postMessage({ n, ...(spedito(e) ?? spedito(tr("Errore del programma: {errore}", { errore: String(e.message || e).trim().split("\n").at(-1) }))) });
  }
}
