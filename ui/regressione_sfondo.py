"""
ui/regressione_sfondo.py
========================
Esegue in sfondo ``tools.regressione_wizard`` (processo separato, l'interfaccia non si blocca).

Il riferimento (``salva``) si scrive quando si esporta un'analisi da correggere; il
confronto (``confronta``) parte quando la correzione è importata: dice se, nel frattempo,
il codice generato per le altre analisi è cambiato o dà risultati diversi.
"""
import os
import sys

from PyQt6.QtCore import QObject, QProcess, pyqtSignal
from PyQt6.QtWidgets import QApplication

from core import percorsi
from core.lingua import tr


class RegressioneSfondo(QObject):
    """Un processo alla volta: una richiesta fatta mentre un altro gira aspetta il suo turno."""

    #: (esito riuscito, testo del rapporto) alla fine di un confronto
    confronto_finito = pyqtSignal(bool, str)

    _istanza = None

    @classmethod
    def unica(cls) -> "RegressioneSfondo":
        """L'oggetto è dell'applicazione, non di una finestra: continua anche se questa si chiude."""
        if cls._istanza is None:
            cls._istanza = cls(QApplication.instance())
        return cls._istanza

    def __init__(self, parent=None):
        super().__init__(parent)
        self._processo = None
        self._coda = []          # [(azione, partite)]
        self.stato = "ferma"     # ferma | salvataggio | confronto

    def cartella(self) -> str:
        return percorsi.cartella("riferimento_wizard")

    def ha_riferimento(self) -> bool:
        return os.path.isdir(self.cartella()) and any(
            f.endswith(".py") for f in os.listdir(self.cartella()))

    def salva(self):
        """Scrive il riferimento: il codice che il wizard genera adesso."""
        self._metti("salva", 0)

    def confronta(self, partite: int = 20):
        """Confronta il codice generato adesso con il riferimento."""
        self._metti("confronta", partite)

    def _metti(self, azione: str, partite: int):
        self._coda.append((azione, partite))
        if self._processo is None:
            self._avanti()

    def _avanti(self):
        if not self._coda:
            self.stato = "ferma"
            return
        azione, partite = self._coda.pop(0)
        self.stato = "salvataggio" if azione == "salva" else "confronto"
        args = ["-m", "tools.regressione_wizard", azione, self.cartella()]
        if azione == "confronta":
            args += ["--partite", str(partite)]
        p = self._processo = QProcess(self)
        p.setWorkingDirectory(percorsi.PROGRAMMA)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        p.finished.connect(lambda codice, _s, a=azione: self._fine(a, codice))
        p.errorOccurred.connect(
            lambda e, a=azione: self._fine(a, -1, errore=True)
            if e == QProcess.ProcessError.FailedToStart else None)
        p.start(sys.executable, args)

    def _fine(self, azione: str, codice: int, errore: bool = False):
        p, self._processo = self._processo, None
        if p is None:
            return
        testo = bytes(p.readAllStandardOutput()).decode("utf-8", "replace").strip()
        if errore and not testo:
            testo = tr("il controllo non è partito")
        p.deleteLater()
        if azione == "confronta":
            self.confronto_finito.emit(codice == 0, testo)
        self._avanti()
