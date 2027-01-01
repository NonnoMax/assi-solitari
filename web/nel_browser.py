"""
web/nel_browser.py
==================
La versione web senza server: queste funzioni girano nel Python del browser (Pyodide), chiamate
da ``web/statico/browser/python.js``. Dati e risposte sono testi JSON.

Elenco dei giochi, regole e parametri sono già pronti in file (``tools/crea_sito.py``): il Python
serve per analisi, replay e gioco a mano. Il file di un gioco arriva dalla rete la prima volta
che lo si usa.
"""
import json
import os
import shutil
import zipfile

from core import db_partite, file_salvati, giochi_installati, impostazioni, percorsi
from core.lingua import tr
from tools import database_giochi
from web import archivio, confronto, lavoro, mano, menu, servizio, solitari, wizard
from web.rifiuto import Rifiuto


with open(os.path.join(percorsi.PROGRAMMA, "giochi_del_sito.json"), encoding="utf-8") as _f:
    giochi_installati.DA_SCARICARE.update(json.load(_f))


def _modulo(nome: str):
    if wizard.e_prova(nome):
        return wizard.modulo_in_prova(nome)
    try:
        return giochi_installati.modulo(nome)
    except ImportError:
        raise Rifiuto(tr("Questo gioco non c'è."), 404) from None


def _prepara(dati: dict) -> dict:
    """I parametri controllati di un'analisi."""
    return servizio.controlla_parametri(_modulo(dati["gioco"]), dati.get("params"))


def _replay(dati: dict) -> dict:
    """La richiesta di replay di una partita notevole."""
    params = servizio.parametri_notevole(dati["params"], dati["voce"])
    params.update(_mazzo_fisso=dati["voce"]["mazzo"], n_partite=1)
    return params


def _mazzo(dati: dict) -> dict:
    """Nome e testo del file di un mazzo notevole."""
    mazzo = [tuple(c) for c in dati["voce"]["mazzo"]]
    params = servizio.parametri_notevole(dati["params"], dati["voce"])
    return {"file": file_salvati.nome_file_mazzo(dati["gioco"]),
            "testo": file_salvati.testo_mazzo(mazzo) + "\n"
            + file_salvati.riga_mazzo(dati["gioco"], mazzo, params)}


def _mano(dati: dict) -> dict:
    return servizio.apri_mano(_modulo(dati["gioco"]), dati, registra=True)


def _base(dati: dict):
    return _modulo(dati["base"]) if dati.get("base") else None


def _wizard_prova(dati: dict) -> dict:
    """Il gioco in prova: la scheda, e il codice per l'altro Python (:func:`prepara_prova`)."""
    prova = wizard.prova(dati, _base(dati))
    return {**prova, "scheda": servizio.scheda_del_modulo(prova["id"], _modulo(prova["id"]))}


def _registra(dati: dict) -> dict:
    """Un'analisi finita o fermata: la pagina ne ha raccolto le notizie."""
    if wizard.e_prova(dati["gioco"]):
        return {"registrata": False}
    return {"registrata": archivio.registra(
        dati["gioco"], _modulo(dati["gioco"]), dati["params"], dati["righe"], dati["serie"],
        dati["interrotta"], dati.get("carte"), dati.get("piano"))}


def _unisci(_dati: dict) -> dict:
    return archivio.unisci(file_arrivato())


def file_partite() -> str:
    """Dove python.js mette il database del visitatore prima di un'azione, e da dove lo riprende."""
    return db_partite.file_db()


def file_arrivato() -> str:
    """Dove python.js mette un database da aggiungere."""
    return db_partite.file_db() + ".arrivato"


# ── Database Solitari: la copia del visitatore ────────────────────
# Il browser conserva un solo pacco: il database e i file che non sono quelli forniti.

def file_solitari() -> str:
    return database_giochi.file_database()


def pacco_solitari() -> str:
    """Dove python.js mette il pacco conservato, e da dove riprende quello nuovo."""
    return os.path.join(percorsi.DATI, "solitari.pacco")


def solitari_conserva():
    qui = database_giochi.cartella()
    with zipfile.ZipFile(pacco_solitari(), "w", zipfile.ZIP_DEFLATED) as z:
        z.write(database_giochi.file_database(), "solitari.db")
        for sotto in ("analisi", "pagine"):
            for radice, _, file in os.walk(os.path.join(qui, sotto)):
                for f in file:
                    intero = os.path.join(radice, f)
                    fornito = os.path.join(percorsi.PROGRAMMA, "database_giochi", sotto, f)
                    if not os.path.exists(fornito) or _byte(fornito) != _byte(intero):
                        z.write(intero, f"{sotto}/{f}")


def _byte(file: str) -> bytes:
    with open(file, "rb") as f:
        return f.read()


def solitari_azzera():
    """Si torna al database fornito con il sito."""
    shutil.rmtree(percorsi.cartella("database_giochi"), ignore_errors=True)


def solitari_riprendi():
    """Il database fornito, con sopra il pacco conservato dal browser."""
    solitari_azzera()
    with zipfile.ZipFile(pacco_solitari()) as z:
        z.extractall(database_giochi.cartella())


_AZIONI = {"prepara": _prepara, "replay": _replay, "mazzo": _mazzo, "mano": _mano,
           "azione": mano.azione,
           "wizard_apri": lambda d: wizard.apri(_modulo(d["gioco"])),
           "wizard_genera": lambda d: wizard.genera(d, _base(d)),
           "wizard_prova": _wizard_prova,
           "wizard_tavolo": lambda d: wizard.tavolo(d, _base(d)),
           "wizard_pulsante": wizard.pulsante, "wizard_predefinito": wizard.predefinito,
           "wizard_esporta": wizard.esporta, "wizard_importa": wizard.importa,
           "mano_salva": mano.salva, "registra": _registra, "giocati": archivio.giocati,
           "archivio": archivio.elenco, "archivio_gioco": archivio.gioco,
           "archivio_frequenze": archivio.frequenze, "archivio_salvata": archivio.salvata,
           "archivio_cancella": archivio.cancella, "archivio_unisci": _unisci,
           "piano_avvisi": archivio.piano_avvisi, "piano_ripeti": archivio.piano_ripeti,
           **{"solitari_" + nome: azione for nome, azione in solitari.AZIONI.items()},
           "confronto_prepara": confronto.richiesto, "confronto_report": confronto.report,
           "piano_prepara": archivio.piano_richiesto,
           "piano_gioco": lambda d: archivio.parametri_del_piano(_modulo(d["gioco"]), d["piano"])}


def prepara_prova(prova: str, nome: str, codice: str):
    """Un gioco in prova generato dall'altro Python della pagina, o prima di «Ferma»."""
    wizard.prepara_prova(prova, nome, codice)


def chiama(nome: str, dati: str) -> str:
    """Esegue un'azione: ``{"risposta": …}`` oppure ``{"errore": testo}``."""
    try:
        dati = json.loads(dati)
        with impostazioni.solo_qui(menu.opzioni(dati.get("opzioni"))):
            esito = {"risposta": _AZIONI[nome](dati)}
    except Rifiuto as e:
        esito = {"errore": str(e)}
    return json.dumps(esito, ensure_ascii=False, default=str)


def lavora(richiesta: str, manda):
    """Un'analisi o un replay; ogni notizia va a ``manda`` come testo JSON ``[nome, dati]``."""
    richiesta = json.loads(richiesta)
    richiesta["opzioni"] = menu.opzioni(richiesta.get("opzioni"))
    if wizard.e_prova(richiesta["gioco"]):
        richiesta["file"] = wizard.file_della_prova(richiesta["gioco"])
    lavoro.svolgi(richiesta, lambda nome, dati=None: manda(
        json.dumps([nome, dati], ensure_ascii=False, default=str)))
