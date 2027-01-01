# lib/giochi.py
"""
Libreria condivisa per i solitari dell'Analizzatore.

Ogni funzione qui raccoglie un pattern ripetuto in più moduli giochi/*.py,
eliminando duplicazione e standardizzando il comportamento.

Importo tipico in un gioco:
    from lib.giochi import (
        crea_mazzo, aggiorna_notevoli, emetti_notevoli,
        stat_dict, build_snapshot, crea_snap_fn
    )
"""

import itertools
import random
import time
from statistics import mean, stdev
from typing import Callable, Optional, Any


# =========================================================
# 1. GENERAZIONE MAZZO
# =========================================================

def crea_mazzo(
    semi: list,
    valori: list,
    mazzo_fisso=None,
    n_mazzi: int = 1,
    filtro_valori: Callable = None,
    moltiplicatore: int = 1,
) -> list:
    """
    Crea un mazzo mescolato o restituisce mazzo_fisso.

    Sostituisce il blocco ripetuto in tutti i __init__():
        if mazzo_fisso:
            self.mazzo = [tuple(c) for c in mazzo_fisso]
        else:
            self.mazzo = list(itertools.product(valori, semi))
            random.shuffle(self.mazzo)
        self._mazzo_orig = list(self.mazzo)

    Parametri
    ----------
    semi : list
        Lista dei semi (es. ['c','q','f','p']).
    valori : list
        Lista dei valori (es. VALORI52).
    mazzo_fisso : list | None
        Se fornito, viene restituito come mazzo (utile per il replay).
    n_mazzi : int
        Numero di mazzi da concatenare (default 1; S_Stella usa 2).
    filtro_valori : callable | None
        Funzione applicata alla lista valori prima del prodotto cartesiano.
        Es: lambda v: [x for x in v if x != 'A']  (S_Stella esclude gli assi).
    moltiplicatore : int
        Ripete il prodotto cartesiano N volte (default 1).

    Restituisce
    --------
    (mazzo, mazzo_orig) : tuple
        mazzo      — lista di tuple (valore, seme), mescolata se non fisso.
        mazzo_orig — copia identica prima di qualsiasi operazione successiva.

    Esempi
    ------
    # __init__ standard:
    self.mazzo, self._mazzo_orig = crea_mazzo(semi, valori, mazzo_fisso)

    # S_Stella (doppio mazzo senza assi):
    self.mazzo, self._mazzo_orig = crea_mazzo(
        semi, valori, mazzo_fisso,
        filtro_valori=lambda v: [x for x in v if x != 'A'],
        moltiplicatore=2,
    )

    # S_Piramide (mazzo_fisso obbligatorio, nessun shuffle):
    self.mazzo, self._mazzo_orig = crea_mazzo(semi, valori, mazzo_fisso)
    """
    if mazzo_fisso is not None:
        mazzo = [tuple(c) for c in mazzo_fisso]
    else:
        vv = filtro_valori(valori) if filtro_valori else valori
        base = list(itertools.product(vv, semi)) * moltiplicatore
        mazzo = base * n_mazzi
        random.shuffle(mazzo)
    return mazzo, list(mazzo)


# =========================================================
# 2. NOTEVOLI
# =========================================================

def crea_notevoli(valore_vittoria: Any = 0) -> dict:
    """
    Inizializza il dizionario dei mazzi notevoli.

    Sostituisce il blocco identico in tutti i gioca_n_partite_gui():
        notevoli = {
            "vinta":    [None, None],
            "migliore": [float("inf"), None],
            "peggiore": [-1, None],
        }

    Parametri
    ----------
    valore_vittoria : Any
        Valore che res deve avere per considerare la partita vinta.
        Usato solo come riferimento; il confronto avviene in aggiorna_notevoli().

    Restituisce
    ----------
    dict con chiavi 'vinta', 'migliore', 'peggiore'.
    """
    return {
        "vinta":    [None, None],
        "migliore": [float("inf"), None],
        "peggiore": [-1, None],
    }


def aggiorna_notevoli(
    notevoli: dict,
    res: Any,
    mazzo_orig: list,
    valore_vittoria: Any = 0,
    maggiore_e_meglio: bool = False,
) -> None:
    """
    Aggiorna il dizionario dei notevoli dopo ogni partita.

    Sostituisce il blocco ripetuto in tutti i gioca_n_partite_gui():
        _mo = list(gioco._mazzo_orig)
        if res == vittoria and notevoli["vinta"][1] is None:
            notevoli["vinta"] = [res, _mo]
        elif res != vittoria:
            if res < notevoli["migliore"][0]:
                notevoli["migliore"] = [res, _mo]
            if res > notevoli["peggiore"][0]:
                notevoli["peggiore"] = [res, _mo]

    Parametri
    ----------
    notevoli : dict
        Dizionario creato da crea_notevoli().
    res : Any
        Risultato della partita corrente.
    mazzo_orig : list
        Copia del mazzo originale (gioco._mazzo_orig).
    valore_vittoria : Any
        Valore che res deve avere per essere considerato vittoria.
    maggiore_e_meglio : bool
        Se True, "migliore" è il risultato massimo (es. D_Edvige: più mazzetti risolti).
        Se False (default), "migliore" è il risultato minimo (carte rimaste).
    """
    if res == valore_vittoria and notevoli["vinta"][1] is None:
        notevoli["vinta"] = [res, list(mazzo_orig)]
        return

    if res != valore_vittoria:
        if maggiore_e_meglio:
            if res > notevoli["migliore"][0]:
                notevoli["migliore"] = [res, list(mazzo_orig)]
            if res < notevoli["peggiore"][0] or notevoli["peggiore"][0] == -1:
                notevoli["peggiore"] = [res, list(mazzo_orig)]
        else:
            if res < notevoli["migliore"][0]:
                notevoli["migliore"] = [res, list(mazzo_orig)]
            if res > notevoli["peggiore"][0]:
                notevoli["peggiore"] = [res, list(mazzo_orig)]


def emetti_notevoli(
    notevoli: dict,
    callback_mazzo_vinto: Optional[Callable],
    mazzo_fisso=None,
) -> None:
    """
    Emette i mazzi notevoli tramite callback_mazzo_vinto.

    Sostituisce il blocco ripetuto in tutti i gioca_n_partite_gui():
        if not _mazzo_fisso and callback_mazzo_vinto:
            if notevoli["vinta"][1] is not None:
                callback_mazzo_vinto(("vinta", notevoli["vinta"][1]))
            if notevoli["migliore"][1] is not None:
                callback_mazzo_vinto(("migliore", notevoli["migliore"][1]))
            if notevoli["peggiore"][1] is not None:
                callback_mazzo_vinto(("peggiore", notevoli["peggiore"][1]))

    Parametri
    ----------
    notevoli : dict
        Dizionario aggiornato da aggiorna_notevoli().
    callback_mazzo_vinto : callable | None
        Callback della GUI.
    mazzo_fisso : list | None
        Se non None (modalità replay), non emette nulla.
    """
    if mazzo_fisso or not callback_mazzo_vinto:
        return
    for chiave in ("vinta", "migliore", "peggiore"):
        if notevoli[chiave][1] is not None:
            callback_mazzo_vinto((chiave, notevoli[chiave][1]))


# =========================================================
# 3. STATISTICHE
# =========================================================

def stat_dict(
    esiti: list,
    durata: float,
    lk_key: Any,
    valore_vittoria: Any = 0,
) -> dict:
    """
    Costruisce il dizionario standard da passare a callback_stat.

    Sostituisce il blocco identico in tutti i gioca_n_partite_gui():
        callback_stat({
            "lookahead": lk, "n": len(esiti), "tempo": durata,
            "vinte": vinte, "pct_vinte": 100 * vinte / len(esiti),
            "media": mean(esiti), "std": stdev(esiti) if ... else 0,
            "vmin": min(esiti), "vmax": max(esiti),
        })

    Parametri
    ----------
    esiti : list
        Lista dei risultati numerici delle partite.
    durata : float
        Durata in secondi del lotto (da time.perf_counter()).
    lk_key : Any
        Valore della chiave 'lookahead' (intero o '-' per deterministici).
    valore_vittoria : Any
        Valore considerato vittoria per contare le partite vinte.

    Restituisce
    ----------
    dict con le chiavi standard attese da OutputPanel.
    """
    if not esiti:
        return {}
    vinte = esiti.count(valore_vittoria)
    return {
        "lookahead":  lk_key,
        "n":          len(esiti),
        "tempo":      durata,
        "vinte":      vinte,
        "pct_vinte":  100.0 * vinte / len(esiti),
        "media":      mean(esiti),
        "std":        stdev(esiti) if len(esiti) > 1 else 0.0,
        "vmin":       min(esiti),
        "vmax":       max(esiti),
    }


# =========================================================
# 4. SNAPSHOT
# =========================================================

def build_snapshot(tipo: str, data: dict, label: str = "") -> dict:
    """
    Costruisce un dict snapshot nel formato zones/tableau/type.

    Sostituisce il pattern ripetuto in _build_snapshot() di ogni classe:
        return {
            "zones": {
                "tableau": {"type": tipo, "data": data},
                "stock":   {"data": []},
                "waste":   {"data": []},
            },
            "mossa": label,
        }

    Parametri
    ----------
    tipo : str
        Chiave nel LAYOUT_REGISTRY (es. 'stella', 'd_carcerato').
    data : dict
        Struttura dati del tableau (specifica del gioco).
    label : str
        Stringa descrittiva della mossa (mostrata nella tab Partita).

    Esempio
    -------
    def _build_snapshot(self, label=""):
        return build_snapshot("stella", {
            "assi":     self.assi,
            "mazzetti": self.mazzetti,
            "cornice":  self.cornice,
        }, label)
    """
    return {
        "zones": {
            "tableau": {"type": tipo, "data": data},
            "stock":   {"data": []},
            "waste":   {"data": []},
        },
        "mossa": label,
    }


def crea_snap_fn(
    callback_snapshot: Optional[Callable],
    build_fn: Callable,
) -> Callable:
    """
    Crea la funzione _snap() interna usata nel loop di gioca().

    Sostituisce i vari pattern inline nei giochi D_*:
        def _snap(m=""):
            if callback_partita:
                callback_partita(self._snapshot(m))
        # oppure lambda:
        _snap = lambda m="": callback_partita(self._snapshot(m)) if callback_partita else None

    Parametri
    ----------
    callback_snapshot : callable | None
        La callback ricevuta da gioca() (None fuori dal replay).
    build_fn : callable
        Funzione che costruisce lo snapshot, solitamente self._build_snapshot.

    Restituisce
    ----------
    callable: _snap(label="") → emette snapshot se callback presente, altrimenti no-op.

    Esempio
    -------
    def gioca(self, stop_check=None, callback_snapshot=None):
        _snap = crea_snap_fn(callback_snapshot, self._build_snapshot)
        _snap("Inizio")
        while ...:
            ...
            _snap(f"Mossa {i}")
    """
    if callback_snapshot is None:
        return lambda label="": None
    return lambda label="": callback_snapshot(build_fn(label))


# =========================================================
# 5. BACKTRACKING — UTILITÀ
# =========================================================

def bt_cache_check(cache: dict, key, depth: int, valuta_fn: Callable, *args):
    """
    Controlla la cache del backtracking e restituisce il valore se presente.

    Sostituisce il pattern ripetuto in _backtrack() di S_Piramide_BT e simili:
        key = self._hash_stato(pir, pozzo)
        if key in self._cache:
            return self._cache[key]

    Parametri
    ----------
    cache : dict
        Dizionario cache dell'istanza (self._cache).
    key : hashable
        Chiave dello stato corrente.
    depth : int
        Profondità residua (usata solo se depth==0 per il caso base).
    valuta_fn : callable
        Funzione di valutazione dello stato (*args).
    *args
        Argomenti passati a valuta_fn.

    Restituisce
    ----------
    (trovato: bool, valore: Any)
        trovato=True se il valore era in cache o depth==0.
    """
    if key in cache:
        return True, cache[key]
    if depth <= 0:
        val = valuta_fn(*args)
        return True, val
    return False, None


def bt_cache_store(cache: dict, key, valore, max_size: int = 50_000):
    """
    Salva un valore nella cache del backtracking con auto-pulizia.

    Sostituisce:
        self._cache[key] = best
        if len(self._cache) > 50000:
            self._cache.clear()
    """
    cache[key] = valore
    if len(cache) > max_size:
        cache.clear()


