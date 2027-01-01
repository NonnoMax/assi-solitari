"""
core/piano_analisi.py
=====================
«Piano analisi partite»: l'analisi automatica di più giochi, uno dopo l'altro, con
le stesse scelte (numero di partite, motore di backtracking, look-ahead) e
l'etichetta del piano, che entra in ogni analisi registrata nel database partite
(``core/db_partite.py``) per poter confrontare i giochi tra loro.

Qui non c'è nulla di Qt: il thread e le finestre stanno in ``ui/finestra_piano_analisi.py``.
Ogni gioco si analizza come dal pulsante «Avvia»: ``gioca_n_partite_gui`` del suo file
con i parametri di default del gioco, tranne quelli del piano.
"""
from __future__ import annotations

import inspect
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from core import semi
from core import db_partite
from core.lingua import data_ora, tr

#: parametri che il piano imposta lui; ogni altro parametro resta al suo valore di default
CHIAVI_DEL_PIANO = ("n_partite", "lookahead_max")

MOTORE_PREDEFINITO = "gioco"      # «GIO»: il motore standard
LOOKAHEAD_PREDEFINITO = 2


def _parametri_input(modulo) -> list[dict]:
    info = getattr(modulo, "GIOCO_INFO", {})
    return [p for p in info.get("input", info.get("parametri", [])) if isinstance(p, dict)]


def e_strategico(modulo) -> bool:
    """Il gioco ha il look-ahead (giochi ``S_``): le sue analisi hanno un livello per ogni profondità."""
    return any(p.get("chiave") == "lookahead_max" for p in _parametri_input(modulo))


def accetta_motore(modulo) -> bool:
    """Il gioco può giocare con i motori BT (campo «Motore» del pannello dei parametri)."""
    if not e_strategico(modulo):
        return False
    from core.motori_bt import giocabile_dai_motori
    from core.catalogo_giochi import classe_del_gioco
    return giocabile_dai_motori(classe_del_gioco(modulo))


def valore_di_default(p: dict):
    """Il valore che il pannello dei parametri mostra all'apertura del gioco."""
    tipo = p.get("tipo")
    if tipo == "intero":
        return p.get("default", 1)
    if tipo == "scelta":
        opzioni = p.get("opzioni", [])
        default = p.get("default", "")
        return default if default in opzioni else (opzioni[0] if opzioni else "")
    if tipo == "booleano":
        return bool(p.get("default", False))
    return p.get("default")


def ha_ribaltamenti(modulo) -> bool:
    """Il gioco ha il parametro ``n_round`` (ribaltamenti del pozzo): il piano può ciclarci sopra."""
    return any(p.get("chiave") == "n_round" and p.get("tipo") == "intero" for p in _parametri_input(modulo))


def _valore(v) -> str:
    return tr("sì") if v is True else tr("no") if v is False else tr(str(v))


def caratteristiche(modulo) -> dict:
    """Quello che serve sapere di un gioco per metterlo in un piano: ha i livelli di look-ahead,
    accetta i motori, ha i ribaltamenti, e gli ``altri`` parametri che il piano non chiede,
    ``[[chiave, etichetta, valore di default come testo]]``."""
    return {"livelli": e_strategico(modulo), "motore": accetta_motore(modulo),
            "ribaltamenti": ha_ribaltamenti(modulo),
            "altri": [[p["chiave"], tr(p.get("etichetta", p["chiave"])), _valore(valore_di_default(p))]
                      for p in _parametri_input(modulo)
                      if p.get("chiave") not in CHIAVI_DEL_PIANO
                      and p.get("tipo") in ("intero", "scelta", "booleano")]}


def etichetta_predefinita() -> str:
    return tr("Piano {data}", data=data_ora(datetime.now()))


def etichetta_libera(etichetta: str) -> str:
    """«Piano X» → «Piano X (2)», «Piano X (3)»… la prima non ancora nel database."""
    base = re.sub(r"\s*\(\d+\)$", "", etichetta)
    usate = {p["piano"] for p in db_partite.piani()}
    n = 2
    while f"{base} ({n})" in usate:
        n += 1
    return f"{base} ({n})"


def avvisi_prima_dell_avvio(schede: dict[str, dict], ribaltamenti=None) -> dict[str, list[str]]:
    """Per i giochi scelti (`schede`: ``{nome: caratteristiche(modulo)}``):
    ``{"parametri": [...], "senza_motore": [...], "senza_lookahead": [...]}``.

    «parametri»: righe «Gioco — Etichetta = valore, …» dei giochi con parametri oltre a
    partite e look-ahead; «senza_motore»: giochi ``S_`` che non usano i motori BT (restano col
    loro modo di giocare); «senza_lookahead»: giochi deterministici (un solo livello).
    Con `ribaltamenti` (il piano cicla) i ribaltamenti non sono tra gli altri parametri."""
    avvisi = {"parametri": [], "senza_motore": [], "senza_lookahead": []}
    for nome, s in schede.items():
        extra = [f"{etichetta} = {valore}" for chiave, etichetta, valore in s["altri"]
                 if not (ribaltamenti and chiave == "n_round")]
        if extra:
            avvisi["parametri"].append(f"{nome} — " + ", ".join(extra))
        if not s["livelli"]:
            avvisi["senza_lookahead"].append(nome)
        elif not s["motore"]:
            avvisi["senza_motore"].append(nome)
    return {k: v for k, v in avvisi.items() if v}


def avvisi_sommario(piano: dict, schede: dict[str, dict], avvisi: dict[str, list[str]]) -> str:
    """Il riquadro di conferma: quanti giochi per ogni avviso (i nomi stanno nei «Dettagli»)."""
    righe = []
    if avvisi.get("parametri"):
        righe.append(tr("• {n} giochi hanno altri parametri oltre a partite, motore e look-ahead: si analizzano "
                        "con il loro valore di default.", n=len(avvisi["parametri"])))
    if avvisi.get("senza_motore"):
        righe.append(tr("• {n} giochi S_ non usano i motori BT: giocano col loro modo.",
                        n=len(avvisi["senza_motore"])))
    if avvisi.get("senza_lookahead"):
        righe.append(tr("• {n} giochi D_ sono deterministici: niente motore né look-ahead, un solo livello.",
                        n=len(avvisi["senza_lookahead"])))
    rib = piano.get("ribaltamenti")
    if rib:
        n_rib = sum(s["ribaltamenti"] for s in schede.values())
        righe.append(tr("• {n} giochi hanno i ribaltamenti: si analizzano per ogni valore da {da} a {a} ({volte} "
                        "volte il lavoro).", n=n_rib, da=rib[0], a=rib[1], volte=rib[1] - rib[0] + 1))
    # il piano della pagina web chiede conferma anche quando non c'è niente da avvisare
    testa = "\n".join(righe) + "\n\n" + tr("(Il dettaglio è in «Mostra dettagli».)") + "\n\n" if righe else ""
    return (testa +
            tr("Avvio il piano «{piano}» ({giochi} giochi, {partite} partite)?", piano=piano["etichetta"],
               giochi=len(schede), partite=piano["partite"]))


def avvisi_dettaglio(avvisi: dict[str, list[str]]) -> str:
    titoli = {"parametri": tr("Altri parametri (valore di default):"),
              "senza_motore": tr("Giochi S_ senza motori BT:"),
              "senza_lookahead": tr("Giochi D_ senza motore né look-ahead:")}
    return "\n\n".join(titoli[k] + "\n  " + "\n  ".join(v) for k, v in avvisi.items())


def parametri_gioco(modulo, partite: int, motore: str, lookahead: int,
                    ribaltamenti: tuple[int, int] | None = None) -> dict:
    """I parametri con cui il piano analizza `modulo`: quelli di default del gioco, con
    `partite`, `lookahead` (nei giochi ``S_``, nei limiti del parametro), `motore`
    (nei giochi che lo accettano) e, nei giochi con ``n_round``, `ribaltamenti`
    ``(da, a)``: l'analisi cicla su ogni valore da `da` ad `a` (``n_round_max``)."""
    params = {}
    for p in _parametri_input(modulo):
        if p.get("tipo") in ("intero", "scelta", "booleano"):
            params[p["chiave"]] = valore_di_default(p)
    for p in _parametri_input(modulo):
        if p.get("chiave") == "n_partite":
            params["n_partite"] = max(p.get("min", 1), min(partite, p.get("max", partite)))
        elif p.get("chiave") == "lookahead_max":
            params["lookahead_max"] = max(p.get("min", 1), min(lookahead, p.get("max", lookahead)))
        elif p.get("chiave") == "n_round" and ribaltamenti:
            da, a = (max(p.get("min", 0), min(v, p.get("max", v))) for v in ribaltamenti)
            params["n_round"] = da
            if a > da:
                params["n_round_max"] = a
                params["_ferma_al_100"] = True     # si smette al primo n_round con tutte le partite vinte
    params.setdefault("n_partite", partite)
    if accetta_motore(modulo):
        params["_motore"] = motore
    return params


@dataclass
class EsitoGioco:
    gioco: str                       # nome del file, come nel database
    nome: str
    registrata: bool = False
    interrotta: bool = False
    errore: str = ""
    note: list[str] = field(default_factory=list)


def analizza_gioco(modulo, params: dict, piano: str, stop=None, progresso=None,
                   seme: int | None = None) -> EsitoGioco:
    """Analizza un gioco e registra l'analisi, con l'etichetta `piano`, nel database partite.

    `progresso(valore, massimo)` segue le partite del gioco. Un gioco fermato a metà
    registra comunque le righe già calcolate, segnate «interrotta». `seme` è il seme dei mazzi:
    il piano lo dà uguale a tutti i giochi, così le partite sono sugli stessi mazzi."""
    from core.game_engine import GameEngine

    gioco = os.path.splitext(os.path.basename(modulo.__file__))[0]
    info = getattr(modulo, "GIOCO_INFO", {})
    esito = EsitoGioco(gioco, info.get("nome", gioco))
    righe: list[dict] = []
    distribuzioni: list[tuple[str, dict, str]] = []
    mazzi: list = []
    params = dict(params)
    params["_seme"] = seme if seme is not None else GameEngine.seme_casuale()

    def stat(dati):
        if isinstance(dati, dict):
            dati = dict(dati)
            dati.setdefault("seme", params["_seme"])
            righe.append(dati)

    def distribuzione(label, dist, colore=""):
        distribuzioni.append((label, dict(dist), colore))

    def mazzo_vinto(dati, label=""):
        if isinstance(dati, (list, tuple)) and len(dati) >= 2 and dati[1]:
            mazzi.append(dati[1])

    callback = dict(
        params=params,
        callback_partita=lambda *_: None,
        callback_stat=stat,
        callback_progresso=lambda v, m: progresso and progresso(v, m),
        callback_distribuzione=distribuzione,
        callback_mazzo_vinto=mazzo_vinto,
        callback_fine=lambda: None,
        stop_flag=stop,
    )
    semi.applica(modulo)
    funzione = modulo.gioca_n_partite_gui
    parametri = inspect.signature(funzione).parameters
    if "callback_riga" in parametri:
        callback["callback_riga"] = lambda *_: None
    if "callback_punto" in parametri:
        callback["callback_punto"] = lambda *_: None
    try:
        funzione(**{k: v for k, v in callback.items() if k in parametri})
    except Exception as e:                     # noqa: BLE001 — finisce nel report del piano
        esito.errore = f"{type(e).__name__}: {e}"
    esito.interrotta = bool(stop and stop())
    if not righe:
        esito.errore = esito.errore or tr("nessuna statistica prodotta")
        return esito

    registrati = {k: v for k, v in params.items() if k != "_motore" or accetta_motore(modulo)}
    if mazzi and not registrati.get("mazzo"):
        registrati["mazzo"] = db_partite.nome_mazzo(len(mazzi[0]))
    out = info.get("output")
    frequenze = None
    if distribuzioni:
        frequenze = {
            "vittoria": getattr(out, "vittoria", None),
            "asse_x": getattr(out, "asse_x", None) or "",
            "asse_y": getattr(out, "asse_y", None) or "",
            "serie": [{"label": etichetta,
                       "colore": colore or None,
                       "dati": [[k, v] for k, v in dist.items() if k != "_vittoria"]}
                      for etichetta, dist, colore in distribuzioni]}
    try:
        db_partite.registra_analisi(gioco, esito.nome, righe, registrati, interrotta=esito.interrotta,
                                    frequenze=frequenze, piano=piano)
        esito.registrata = True
    except (sqlite3.Error, OSError) as e:
        esito.errore = esito.errore or tr("analisi non salvata nel database partite: {errore}", errore=e)
    return esito


def esegui_piano(giochi: dict, piano: str, partite: int, motore: str, lookahead: int,
                 inizio_gioco=None, progresso=None, stop=None,
                 ribaltamenti: tuple[int, int] | None = None) -> list[EsitoGioco]:
    """Analizza uno dopo l'altro i giochi di `giochi` ({nome: modulo}).

    `inizio_gioco(i, n, nome)` è chiamata all'inizio di ogni gioco (i da 1);
    `progresso(i, n, valore, massimo)` segue le partite del gioco i-esimo. Un gioco che dà
    errore non ferma gli altri; una richiesta di `stop()` interrompe il gioco in corso e
    salta i seguenti. `ribaltamenti` ``(da, a)``: i giochi con ``n_round`` si analizzano per
    ogni numero di ribaltamenti nell'intervallo (gli altri non cambiano)."""
    from core.game_engine import GameEngine

    esiti = []
    n = len(giochi)
    seme = GameEngine.seme_casuale()     # uno solo per tutto il piano: stessi mazzi per ogni gioco
    for i, (nome, modulo) in enumerate(giochi.items(), start=1):
        if stop and stop():
            break
        if inizio_gioco:
            inizio_gioco(i, n, nome)
        try:
            params = parametri_gioco(modulo, partite, motore, lookahead, ribaltamenti)
            esito = analizza_gioco(
                modulo, params, piano, stop,
                (lambda v, m, i=i: progresso(i, n, v, m)) if progresso else None, seme)
        except Exception as e:                 # noqa: BLE001
            esito = EsitoGioco(nome, nome, errore=f"{type(e).__name__}: {e}")
        esiti.append(esito)
    return esiti
