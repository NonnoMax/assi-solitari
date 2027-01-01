"""
ui/barra_stato.py
=================
La riga di stato in fondo alla finestra principale per le attività in background
(piano di confronto, confronto dei motori, analisi del database dei solitari).

Ogni attività ha una chiave e la sua riga: testo, avanzamento e «Ferma» mentre
gira; a lavoro finito il testo resta, con l'eventuale pulsante del risultato e
«✕» per toglierlo. Senza attività si legge «Nessuna attività in background».
Il suggerimento della riga elenca le ultime notifiche con l'ora.

Si chiama solo dal thread dell'interfaccia (i thread di lavoro passano dai segnali).
"""
from __future__ import annotations

from datetime import datetime

from PyQt6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from ui.palette import MUTED
from core.lingua import tr

#: notifiche ricordate nel suggerimento di ogni riga
STORIA = 15


class _Riga(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        self.testo = QLabel()
        self.barra = QProgressBar()
        self.barra.setFixedWidth(220)
        self.azione = QPushButton()
        self.ferma = QPushButton(tr("Ferma"))
        self.chiudi = QPushButton("✕")
        self.chiudi.setToolTip(tr("Togli la notifica"))
        lay.addWidget(self.testo, 1)
        for w in (self.barra, self.azione, self.ferma, self.chiudi):
            if isinstance(w, QPushButton):
                w.setAutoDefault(False)
            lay.addWidget(w)
            w.hide()
        self.storia: list[str] = []
        self.su_ferma = None
        self.su_azione = None
        self.ferma.clicked.connect(lambda: self.su_ferma and self.su_ferma())
        self.azione.clicked.connect(lambda: self.su_azione and self.su_azione())

    def scrivi(self, testo: str):
        if testo != self.testo.text():
            self.testo.setText(testo)
            self.storia = (self.storia + [f"{datetime.now():%H:%M:%S}  {testo}"])[-STORIA:]
            self.testo.setToolTip("\n".join(self.storia))


class BarraStato(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 2, 0, 2)
        self._lay.setSpacing(2)
        self._vuota = QLabel(tr("Nessuna attività in background."))
        self._vuota.setStyleSheet(f"color: {MUTED}; padding-left: 4px;")
        self._lay.addWidget(self._vuota)
        self._righe: dict[str, _Riga] = {}

    def _riga(self, chiave: str) -> _Riga:
        if chiave not in self._righe:
            riga = _Riga(self)
            riga.chiudi.clicked.connect(lambda: self.togli(chiave))
            self._righe[chiave] = riga
            self._lay.addWidget(riga)
            self._vuota.hide()
        return self._righe[chiave]

    def attivita(self, chiave: str, testo: str, fatte: int | None = None,
                 totali: int | None = None, ferma=None):
        """L'attività `chiave` è in corso. Senza `totali` la barra scorre senza percentuale."""
        riga = self._riga(chiave)
        riga.scrivi(testo)
        riga.barra.setMaximum(totali or 0)
        if totali:
            riga.barra.setValue(fatte or 0)
        riga.barra.show()
        riga.su_ferma = ferma
        riga.ferma.setVisible(ferma is not None)
        riga.azione.hide()
        riga.chiudi.hide()

    def fine(self, chiave: str, testo: str, azione: tuple | None = None):
        """L'attività è finita. `azione`: (testo del pulsante, funzione)."""
        riga = self._riga(chiave)
        riga.scrivi(testo)
        riga.barra.hide()
        riga.ferma.hide()
        riga.chiudi.show()
        if azione:
            riga.azione.setText(azione[0])
            riga.su_azione = azione[1]
        riga.azione.setVisible(bool(azione))

    def togli(self, chiave: str):
        riga = self._righe.pop(chiave, None)
        if riga is not None:
            self._lay.removeWidget(riga)
            riga.hide()
            riga.deleteLater()
        self._vuota.setVisible(not self._righe)

    def testo(self, chiave: str) -> str:
        riga = self._righe.get(chiave)
        return riga.testo.text() if riga else ""
