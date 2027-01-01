"""
ui/finestra_note.py
===================

Finestra per scrivere la nota di un gioco (menu del gioco → «Scrivi nota…»).
Non è modale: resta aperta accanto alla partita a mano per prendere appunti.
La nota si salva da sola alla chiusura (vedi ``core/note_giochi.py``).
"""
from datetime import datetime

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPlainTextEdit,
                             QPushButton, QLabel)

from core import note_giochi
from core.lingua import data_ora, tr


class FinestraNota(QDialog):
    #: emesso a ogni salvataggio: la lista dei giochi ricolora i giochi con nota
    salvata = pyqtSignal()

    def __init__(self, gioco: str, nome: str, parent=None):
        super().__init__(parent)
        self._gioco = gioco
        self.setWindowTitle(tr("Nota — {nome}", nome=nome))
        self.setModal(False)
        self.resize(480, 360)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Appunti su «{nome}»: si salvano alla chiusura.", nome=nome)))
        self._testo = QPlainTextEdit(note_giochi.leggi(gioco))
        self._testo.setPlaceholderText(tr("Scrivi qui i tuoi appunti…"))
        lay.addWidget(self._testo, stretch=1)
        riga = QHBoxLayout()
        b_data = QPushButton(tr("Aggiungi data e ora"))
        b_data.setToolTip(tr("Inserisce la data e l'ora attuali dove sta il cursore"))
        b_data.clicked.connect(self._inserisci_data)
        b_salva = QPushButton(tr("Salva"))
        b_salva.clicked.connect(self.salva)
        b_chiudi = QPushButton(tr("Salva e chiudi"))
        b_chiudi.clicked.connect(self.accept)
        riga.addWidget(b_data)
        riga.addStretch()
        riga.addWidget(b_salva)
        riga.addWidget(b_chiudi)
        lay.addLayout(riga)

    def _inserisci_data(self):
        self._testo.insertPlainText(f"[{data_ora(datetime.now())}] ")
        self._testo.setFocus()

    def salva(self):
        note_giochi.salva(self._gioco, self._testo.toPlainText())
        self.salvata.emit()

    def done(self, risultato):
        self.salva()
        super().done(risultato)
