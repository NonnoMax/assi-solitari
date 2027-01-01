"""
Opzioni che decidono quando una partita giocata dal solutore a backtracking si ferma.

I giochi strategici generati dal wizard (``S_*_wiz``) hanno nel ``__init__`` tre soglie:

- ``STALLO``: mosse di fila senza migliorare il risultato prima di arrendersi (la partita
  è «bloccata»). È la condizione che di fatto chiude le partite con ribaltamenti o
  ridistribuzioni illimitati (Amazons): più è alta, più giri si fanno prima di fermarsi;
- ``PESCA_DOPO``: mosse senza migliorare dopo le quali si preferisce pescare dal tallone;
- ``GIRO_A_VUOTO``: mosse senza battere il record dopo le quali si pesca anche se una mossa
  sembra migliorare la posizione.

Qui sono rese opzioni dell'analisi: la pagina del gioco le mostra solo ai giochi che le
hanno (:func:`opzioni_del_gioco`) e il motore le applica alla partita appena creata
(:func:`applica`). Una chiave assente dai parametri lascia il valore del gioco.
"""

import inspect

from core.lingua import testi

#: (chiave del parametro, attributo del gioco, etichetta, valore predefinito, massimo, spiegazione)
OPZIONI = (
    ("stallo", "STALLO", testi("Mosse senza miglioramenti prima di arrendersi"), 300, 100000,
     testi("La partita è considerata bloccata dopo queste mosse di fila senza migliorare il "
           "risultato. Nei giochi con ribaltamenti o ridistribuzioni illimitati è ciò che ne "
           "fissa in pratica il numero: più è alto, più giri si fanno prima di fermarsi.")),
    ("pesca_dopo", "PESCA_DOPO", testi("Mosse senza miglioramenti prima di pescare"), 3, 1000,
     testi("Dopo queste mosse senza un nuovo record, se non c'è di meglio, si pesca dal tallone "
           "invece di spostare carte a vuoto.")),
    ("giro_a_vuoto", "GIRO_A_VUOTO", testi("Mosse senza record prima di pescare comunque"), 30, 100000,
     testi("Dopo queste mosse senza battere il record si pesca anche se una mossa sembra "
           "migliorare la posizione (si gira tra posizioni che non portano avanti).")),
)

_CACHE: dict = {}


def le_ha(classe) -> bool:
    """La classe del gioco ha le soglie di arresto (le scrive nel suo ``__init__``)."""
    if classe not in _CACHE:
        try:
            _CACHE[classe] = "self.STALLO" in inspect.getsource(classe.__init__)
        except (OSError, TypeError):
            _CACHE[classe] = False
    return _CACHE[classe]


def opzioni_del_gioco(classe) -> list:
    """Le opzioni di arresto del gioco (vuota se non le ha)."""
    return list(OPZIONI) if classe is not None and le_ha(classe) else []


def applica(gioco, params) -> None:
    """Porta sul gioco appena creato le soglie scelte nei parametri."""
    if not params:
        return
    for chiave, attributo, _, _, _, _ in OPZIONI:
        if chiave in params and hasattr(gioco, attributo):
            setattr(gioco, attributo, int(params[chiave]))
