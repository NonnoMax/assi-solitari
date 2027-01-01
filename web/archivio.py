"""
web/archivio.py
===============
Database Partite e piani di analisi nella pagina web: le stesse tabelle dell'applicazione
(``core/archivio_partite.py``), già scritte come si leggono. Con il server il database è quello
dell'applicazione; nella versione senza server è un file nel browser del visitatore
(``web/statico/browser/deposito.js``) e il Python del browser lo riceve a ogni richiesta.
"""
import contextlib
import os
import sqlite3

from core import archivio_partite as ap
from core import db_partite, piano_analisi
from core.motori_bt import MOTORI
from core.lingua import tr, traduci
from web.rifiuto import Rifiuto

_TIPI = (db_partite.MANO, db_partite.ANALISI, db_partite.SALVATA)
LOOKAHEAD_MASSIMO = 12
PARTITE_MASSIME = 999_999
RIBALTAMENTI_MASSIMI = 99


@contextlib.contextmanager
def _leggibile():
    try:
        yield
    except (sqlite3.Error, OSError, ValueError) as e:
        raise Rifiuto(tr("Il database delle partite non si legge: {errore}", errore=e), 500) from None


def _testo(dati: dict, chiave: str) -> str | None:
    valore = dati.get(chiave)
    if valore is not None and not isinstance(valore, str):
        raise Rifiuto(tr("Richiesta non valida."))
    return valore


def _di_un_piano(piano: str | None) -> bool:
    return bool(piano) and piano != db_partite.SENZA_PIANO


# =============================================================================
# Consultazione
# =============================================================================

def elenco(dati: dict) -> dict:
    """La tabella in alto: i giochi con almeno un record, o il riepilogo di un piano."""
    piano = _testo(dati, "piano")
    with _leggibile():
        piani = db_partite.piani()
        if _di_un_piano(piano) and piano not in {p["piano"] for p in piani}:
            piano = None                # cancellato nel frattempo
        voci = db_partite.riepilogo(piano)
        if _di_un_piano(piano):
            del_piano = db_partite.analisi_del_piano(piano)
            colonne, righe = ap.COLONNE_PIANO, ap.righe_piano(del_piano)
            giochi = [v["gioco"] for v in del_piano]
        else:
            colonne, righe, giochi = ap.COLONNE_GIOCHI, ap.righe_giochi(voci), [v["gioco"] for v in voci]
    return {"piano": piano, "totali": ap.totali(voci, piano, dove=False), "colonne": traduci(colonne),
            "righe": [{"id": g, "celle": r} for g, r in zip(giochi, righe)],
            "piani": [{"piano": None, "testo": tr("Tutte le analisi")},
                      {"piano": db_partite.SENZA_PIANO, "testo": tr("Fuori da ogni piano")}]
            + [{"piano": p["piano"], "ripetibile": True,
                "testo": tr("{piano}  ({giochi} giochi, {data})",
                            piano=p['piano'], giochi=p['giochi'], data=db_partite.data_leggibile(p['ultima']))}
               for p in piani]}


def gioco(dati: dict) -> dict:
    """I record di un gioco: partite a mano, analisi (una riga per livello) e partite salvate."""
    nome, piano = _testo(dati, "gioco"), _testo(dati, "piano")
    with _leggibile():
        mano = [] if _di_un_piano(piano) else db_partite.partite_mano(nome)
        salvate = [] if _di_un_piano(piano) else db_partite.partite_salvate(nome)
        analisi = db_partite.analisi(nome, piano)
        righe = [{"id": v["id"], "celle": r} for v in analisi for r in ap.righe_analisi(v)]
    return {"mano": {"colonne": traduci(ap.COLONNE_MANO), "quanti": len(mano),
                     "righe": [{"id": p["id"], "celle": r} for p, r in zip(mano, ap.righe_mano(mano))]},
            "analisi": {"colonne": traduci(ap.COLONNE_ANALISI), "quanti": len(analisi), "righe": righe},
            "salvata": {"colonne": traduci(ap.COLONNE_SALVATE), "quanti": len(salvate),
                        "righe": [{"id": v["id"], "celle": r} for v, r in zip(salvate, ap.righe_salvate(salvate))]},
            "frequenze": [{"id": v["id"], "testo": ap.titolo_analisi(v), "grafico": v["frequenze"] is not None}
                          for v in analisi]}


def _id(valore) -> int:
    if not isinstance(valore, int) or isinstance(valore, bool):
        raise Rifiuto(tr("Richiesta non valida."))
    return valore


def frequenze(dati: dict) -> dict:
    with _leggibile():
        grafico = db_partite.frequenze(_id(dati.get("id")))
    if grafico:         # i nomi degli assi sono salvati in italiano
        grafico = {**grafico, **{asse: tr(grafico.get(asse) or "") for asse in ("asse_x", "asse_y")}}
    return {"grafico": grafico}


def salvata(dati: dict) -> dict:
    """Una partita salvata, da rigiocare."""
    with _leggibile():
        v = db_partite.partita_salvata(_id(dati.get("id")))
    if v is None:
        raise Rifiuto(tr("Questa partita salvata non c'è più."), 404)
    return {k: v[k] for k in ("gioco", "nome", "titolo", "carte", "parametri")}


def giocati(_dati: dict | None = None) -> dict:
    """I giochi con partite a mano e quelli con analisi, per i filtri dell'elenco."""
    with _leggibile():
        voci = db_partite.riepilogo()
    return {"mano": [v["gioco"] for v in voci if v["giocate"]],
            "analisi": [v["gioco"] for v in voci if v["analisi"]]}


# =============================================================================
# Modifiche
# =============================================================================

def cancella(dati: dict) -> dict:
    """``{"tipo", "ids"}`` i record scelti, ``{"gioco"}`` quelli di un gioco, ``{"tutto": true}``."""
    with _leggibile():
        if dati.get("tutto") is True:
            db_partite.cancella_tutto()
        elif dati.get("gioco"):
            db_partite.cancella_gioco(_testo(dati, "gioco"))
        elif dati.get("tipo") in _TIPI and isinstance(dati.get("ids"), list):
            db_partite.cancella(dati["tipo"], [_id(i) for i in dati["ids"]])
        else:
            raise Rifiuto(tr("Richiesta non valida."))
    return {}


def registra(nome_file: str, modulo, params: dict, righe: list[dict], serie: list[dict],
             interrotta: bool, carte: int | None = None, piano: str | None = None) -> bool:
    """L'analisi finita (o fermata) entra nel Database Partite, come nell'applicazione. `carte`:
    quante sono nel mazzo, per i giochi che non hanno la scelta. False se non c'è nulla da registrare."""
    if not righe:
        return False
    params = dict(params)
    params["_seme"] = params.get("_seme") or righe[0].get("seme")
    if carte and not params.get("mazzo"):
        params["mazzo"] = db_partite.nome_mazzo(carte)
    info = modulo.GIOCO_INFO
    uscita = info["output"]
    db_partite.registra_analisi(
        nome_file, info.get("nome", nome_file), righe, params, interrotta=interrotta, piano=piano,
        frequenze={"vittoria": uscita.vittoria, "asse_x": uscita.asse_x, "asse_y": uscita.asse_y,
                   "serie": serie} if serie else None)
    return True


def unisci(percorso: str) -> dict:
    """Aggiunge i record di un ``partite.db`` scelto dal visitatore (solo senza server)."""
    try:
        return {"aggiunti": db_partite.unisci(percorso)}
    except (sqlite3.Error, OSError, ValueError) as e:
        raise Rifiuto(str(e)) from None
    finally:
        os.remove(percorso)


# =============================================================================
# Piani
# =============================================================================

def _numero(valore, minimo: int, massimo: int, nome: str) -> int:
    if not isinstance(valore, int) or isinstance(valore, bool) or not minimo <= valore <= massimo:
        raise Rifiuto(tr("«{nome}» deve stare tra {minimo} e {massimo}.", nome=nome, minimo=minimo, massimo=massimo))
    return valore


def piano_richiesto(dati: dict) -> dict:
    """Le scelte di un piano arrivate dalla pagina, controllate; con il seme comune a tutti i giochi."""
    from core.game_engine import GameEngine
    etichetta = (_testo(dati, "etichetta") or "").strip()
    if not etichetta or len(etichetta) > 120 or not etichetta.isprintable():
        raise Rifiuto(tr("Serve un'etichetta per il piano, di al massimo 120 caratteri."))
    giochi = dati.get("giochi")
    if not isinstance(giochi, list) or not giochi or not all(isinstance(g, str) for g in giochi):
        raise Rifiuto(tr("Scegli almeno un gioco."))
    if dati.get("motore") not in MOTORI:
        raise Rifiuto(tr("Motore di ricerca sconosciuto."))
    rib = dati.get("ribaltamenti")
    if rib is not None:
        if not isinstance(rib, list) or len(rib) != 2:
            raise Rifiuto(tr("Ribaltamenti non validi."))
        da = _numero(rib[0], 0, RIBALTAMENTI_MASSIMI, tr("Ribaltamenti da"))
        rib = [da, _numero(rib[1], da, RIBALTAMENTI_MASSIMI, tr("Ribaltamenti a"))]
    return {"etichetta": etichetta, "giochi": list(dict.fromkeys(giochi)),
            "partite": _numero(dati.get("partite"), 1, PARTITE_MASSIME, tr("Partite per gioco")),
            "motore": dati["motore"],
            "lookahead": _numero(dati.get("lookahead"), 1, LOOKAHEAD_MASSIMO, tr("Look-ahead massimo")),
            "ribaltamenti": rib, "seme": GameEngine.seme_casuale()}


def parametri_del_piano(modulo, piano: dict) -> dict:
    """I parametri con cui il piano analizza un gioco."""
    params = piano_analisi.parametri_gioco(modulo, piano["partite"], piano["motore"], piano["lookahead"],
                                           piano["ribaltamenti"])
    return {**params, "_seme": piano["seme"]}


def piano_avvisi(dati: dict) -> dict:
    """Il testo da confermare prima dell'avvio. ``schede``: ``{nome: caratteristiche}`` dei giochi scelti."""
    piano, schede = piano_richiesto(dati), dati.get("schede")
    try:
        avvisi = piano_analisi.avvisi_prima_dell_avvio(schede, piano["ribaltamenti"])
        return {"sommario": piano_analisi.avvisi_sommario(piano, schede, avvisi),
                "dettaglio": piano_analisi.avvisi_dettaglio(avvisi)}
    except (AttributeError, KeyError, TypeError, ValueError):
        raise Rifiuto(tr("Richiesta non valida.")) from None


def piano_ripeti(dati: dict) -> dict:
    """Le scelte di un piano già fatto, con un'etichetta nuova."""
    piano = _testo(dati, "piano") or ""
    with _leggibile():
        return {**db_partite.scelte_del_piano(piano), "etichetta": piano_analisi.etichetta_libera(piano)}


def messaggio_fine(etichetta: str, fermato: bool, registrate: int, totale: int, errori: list) -> str:
    testo = (tr("Piano «{piano}» fermato: {registrate} analisi registrate su {totale} giochi", piano=etichetta,
                registrate=registrate, totale=totale) if fermato else
             tr("Piano «{piano}» finito: {registrate} analisi registrate su {totale} giochi", piano=etichetta,
                registrate=registrate, totale=totale))
    return (testo + (tr(", {n} con errori", n=len(errori)) if errori else "") + ".")
