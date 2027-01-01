"""
ui/casella_non_applicabili.py
=============================

Casella «Mostra voci inapplicabili» delle finestre che mostrano la descrizione di un gioco.
La scelta è una sola (``mostra_non_applicabili`` in ``impostazioni.json``): cambiandola in una
finestra cambiano anche le altre aperte.
"""
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QCheckBox

from core import impostazioni
from core.lingua import tr


class _Avvisi(QObject):
    cambiata = pyqtSignal(bool)


_avvisi = _Avvisi()


class CasellaNonApplicabili(QCheckBox):
    """Spuntata: le voci «non applicabile» si vedono."""

    def __init__(self, ridisegna, parent=None):
        """ridisegna: funzione senza argomenti che riscrive la descrizione mostrata."""
        super().__init__(tr("Mostra voci inapplicabili"), parent)
        self._ridisegna = ridisegna
        # quadratino più piccolo di quello delle altre caselle; colori e spunta restano del tema
        self.setStyleSheet("QCheckBox::indicator { width: 11px; height: 11px; border-radius: 3px; }")
        self.setChecked(mostra())
        self.clicked.connect(self._scelta)
        _avvisi.cambiata.connect(self._aggiorna)

    def _scelta(self, accesa: bool):
        impostazioni.imposta("mostra_non_applicabili", accesa)
        _avvisi.cambiata.emit(accesa)

    def _aggiorna(self, accesa: bool):
        self.setChecked(accesa)
        self._ridisegna()


def mostra() -> bool:
    """La scelta in vigore."""
    return bool(impostazioni.valore("mostra_non_applicabili"))
