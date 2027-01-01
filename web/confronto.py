"""
web/confronto.py
================
Il piano di confronto dei motori nella pagina: scelte, partite di un gioco e report finale. Il
confronto e il report sono quelli dell'applicazione (``tools/confronta_bt.py``). I giochi girano
uno dopo l'altro, con il server in ``web/piani.py`` e senza server in
``web/statico/browser/ponte.js``.
"""
import time

from core.motori_bt import MOTORI
from core.lingua import tr
from tools import confronta_bt as cb
from web.archivio import _numero
from web.rifiuto import Rifiuto

_OPZIONI = ("sbircia", "sbircia_scarti", "misura_memoria")
#: secondi tra due notizie sull'avanzamento
PASSO = 0.15


def richiesto(dati: dict) -> dict:
    """Le scelte arrivate dalla pagina, controllate."""
    giochi, motori = dati.get("giochi"), dati.get("motori")
    if (not isinstance(giochi, list) or not giochi or not all(isinstance(g, str) for g in giochi)
            or len(set(giochi)) != len(giochi)):
        raise Rifiuto(tr("Scegli almeno un gioco."))
    if not isinstance(motori, list) or not motori or not all(isinstance(m, str) and m in MOTORI for m in motori):
        raise Rifiuto(tr("Scegli almeno un motore."))
    if not all(isinstance(dati.get(k), bool) for k in _OPZIONI):
        raise Rifiuto(tr("Richiesta non valida."))
    da, a = sorted((_numero(dati.get("da"), 1, 12, tr("Profondità da")), _numero(dati.get("a"), 1, 12, tr("Profondità a"))))
    scelte = {"giochi": giochi, "motori": [m for m in MOTORI if m in motori], "profondita": list(range(da, a + 1)),
              "partite": _numero(dati.get("partite"), 1, 100_000, tr("Mazzi per gioco")),
              "seme": _numero(dati.get("seme"), 0, 10_000_000, tr("Primo seme")),
              "opzioni": {k: dati[k] for k in _OPZIONI}}
    return {**scelte, "per_gioco": scelte["partite"] * len(cb.combinazioni(scelte["motori"], scelte["profondita"]))}


def gioca(modulo, scelte: dict, manda, fermo):
    """Le partite di un gioco: una notizia «partita» per ognuna."""
    if not cb.confrontabile(modulo):
        raise ValueError(tr("i motori si confrontano solo sui giochi S_ del wizard"))
    ultimo = 0.0

    def avanza(fatte, totali, riga):
        nonlocal ultimo
        manda("partita", riga)
        ora = time.monotonic()
        if fatte == totali or ora - ultimo >= PASSO:
            ultimo = ora
            manda("progresso", (fatte, totali))

    cb.confronta(modulo, scelte["motori"], scelte["profondita"], scelte["partite"], scelte["seme"],
                 avanzamento=avanza, stop=fermo, **scelte["opzioni"])


def esiti(scelte: dict, grezzi: list[dict]) -> list[dict]:
    """``{nome, righe, errore}`` per ogni gioco, con i soli mazzi giocati da tutti i motori."""
    combinazioni = len(cb.combinazioni(scelte["motori"], scelte["profondita"]))
    return [{**e, "righe": cb.mazzi_completi(e["righe"], combinazioni)} for e in grezzi]


def messaggio_fine(fermato: bool, giochi: int, totale: int, errori: list) -> str:
    return ((tr("Piano confronto motori BT fermato: {giochi} di {totale} giochi", giochi=giochi, totale=totale)
             if fermato else
             tr("Piano confronto motori BT finito: {giochi} di {totale} giochi", giochi=giochi, totale=totale))
            + (tr(", {n} con errori", n=len(errori)) if errori else "") + ".")


def report(dati: dict) -> dict:
    """Senza server: il report delle partite raccolte dalla pagina."""
    scelte = dati["scelte"]
    fatti = esiti(scelte, dati["esiti"])
    return {"testo": cb.report_del_piano(scelte, fatti, dati["fermato"]), "csv": cb.csv_del_piano(fatti),
            "file": cb.nome_del_piano()}
