"""
core/runner.py
==============

Thread (QThread) per l'analisi in background: porta nei segnali Qt le notizie di
``core/esecuzione.py``, che fa il lavoro.

Segnali:
    riga          → testo per il tab Log
    progresso     → avanzamento barra
    riga_stat     → riga per tab Statistiche
    distribuzione → serie per tab Frequenze
    mazzo_vinto   → mazzo notevole (vinta/migliore/peggiore
    partita       → snapshot di stato per tab PARTITA
    fine          → analisi completata
    errore        → eccezione

"""

import sys

from PyQt6.QtCore import QThread, pyqtSignal

from core.esecuzione import Esecuzione


class RunnerThread(QThread):

    riga          = pyqtSignal(str, str)
    progresso     = pyqtSignal(int, int)
    riga_stat     = pyqtSignal(object)
    distribuzione = pyqtSignal(str, object, str)
    mazzo_vinto   = pyqtSignal(object, str)
    punto_grafico = pyqtSignal(float)    # compat
    partita       = pyqtSignal(object)   # snapshot dict per tab PARTITA
    fine          = pyqtSignal()
    errore        = pyqtSignal(str)

    #: secondi dopo cui il thread dell'analisi cede l'interprete all'interfaccia.
    #: Col valore di Python (0.005) la finestra, mentre l'analisi gira, quasi non
    #: risponde e non si può giocare a mano.
    CAMBIO_THREAD_S = 0.001

    def __init__(self, modulo, params: dict, parent=None):
        super().__init__(parent)
        self._modulo   = modulo
        self._params   = params
        self._stop     = False

    @property
    def interrotto(self) -> bool:
        """È stato chiesto di fermare l'analisi."""
        return self._stop

    def stop(self):
        self._stop = True

    def run(self):
        intervallo = sys.getswitchinterval()
        sys.setswitchinterval(self.CAMBIO_THREAD_S)
        try:
            Esecuzione(self._modulo, self._params, self._emetti, lambda: self._stop).esegui()
        finally:
            sys.setswitchinterval(intervallo)

    def _emetti(self, nome: str, *argomenti):
        getattr(self, nome).emit(*argomenti)
