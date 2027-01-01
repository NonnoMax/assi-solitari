"""
Scelta di un'analisi da importare nel wizard: la casella del nome fa da ricerca tra
tutte le analisi di una cartella (quelle del database dei giochi, o gli esempi).
"""
import json
import os
import unicodedata

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout)

from core.lingua import tr


def _piano(testo: str) -> str:
    """Senza maiuscole, accenti, spazi e segni: «tri peaks» trova «TriPeaks»."""
    testo = unicodedata.normalize("NFKD", testo.lower())
    return "".join(c for c in testo if c.isalnum())


def elenco(cartella: str) -> list[tuple[str, str]]:
    """(titolo, percorso) delle analisi della cartella, in ordine di titolo."""
    voci = []
    for nome in os.listdir(cartella) if os.path.isdir(cartella) else []:
        if not nome.endswith(".json"):
            continue
        percorso = os.path.join(cartella, nome)
        try:
            with open(percorso, encoding="utf-8") as f:
                titolo = json.load(f)["gioco"].get("titolo") or nome[:-5]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            titolo = nome[:-5]
        voci.append((str(titolo), percorso))
    return sorted(voci, key=lambda v: (_piano(v[0]), v[1]))


class DialogoImporta(QDialog):
    """Elenco delle analisi con ricerca; `percorso` è il file scelto."""

    def __init__(self, cartella: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Importa analisi gioco"))
        self.resize(520, 560)
        self.percorso = None
        self._cartella = cartella

        lay = QVBoxLayout(self)
        self._cerca = QLineEdit()
        self._cerca.setPlaceholderText(tr("Nome del gioco: scrivi per cercarlo"))
        self._cerca.setClearButtonEnabled(True)
        self._cerca.textChanged.connect(self._filtra)
        self._cerca.installEventFilter(self)
        lay.addWidget(self._cerca)
        self._lista = QListWidget()
        for titolo, percorso in elenco(cartella):
            nome = os.path.basename(percorso)[:-5]
            voce = QListWidgetItem(titolo)
            voce.setData(Qt.ItemDataRole.UserRole, percorso)
            voce.setData(Qt.ItemDataRole.UserRole + 1, _piano(titolo) + " " + _piano(nome))
            voce.setToolTip(percorso)
            self._lista.addItem(voce)
        self._lista.itemActivated.connect(lambda _: self.accept())
        lay.addWidget(self._lista, 1)
        self._quante = QLabel()
        lay.addWidget(self._quante)

        tasti = QDialogButtonBox(QDialogButtonBox.StandardButton.Open
                                 | QDialogButtonBox.StandardButton.Cancel)
        tasti.button(QDialogButtonBox.StandardButton.Open).setText(tr("Importa"))
        tasti.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Annulla"))
        altro = QPushButton(tr("Altro file…"))
        altro.setAutoDefault(False)
        altro.clicked.connect(self._altro_file)
        tasti.addButton(altro, QDialogButtonBox.ButtonRole.ActionRole)
        tasti.accepted.connect(self.accept)
        tasti.rejected.connect(self.reject)
        lay.addWidget(tasti)
        self._filtra("")
        self._cerca.setFocus()

    def eventFilter(self, oggetto, evento):
        # dalla casella di ricerca le frecce scorrono l'elenco
        if (oggetto is self._cerca and evento.type() == QEvent.Type.KeyPress
                and evento.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down,
                                     Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)):
            QApplication.sendEvent(self._lista, evento)
            return True
        return super().eventFilter(oggetto, evento)

    def _filtra(self, testo: str):
        parole = [_piano(p) for p in testo.split()]
        visibili = []
        for i in range(self._lista.count()):
            voce = self._lista.item(i)
            chiave = voce.data(Qt.ItemDataRole.UserRole + 1)
            voce.setHidden(not all(p in chiave for p in parole))
            if not voce.isHidden():
                visibili.append(voce)
        # scelto il primo che inizia così, o il primo che resta
        intero = _piano(testo)
        primo = next((v for v in visibili if v.data(Qt.ItemDataRole.UserRole + 1).startswith(intero)),
                     visibili[0] if visibili else None)
        self._lista.setCurrentItem(primo)
        if primo:
            self._lista.scrollToItem(primo)
        self._quante.setText(tr("{n} giochi", n=len(visibili)))

    def _altro_file(self):
        percorso, _ = QFileDialog.getOpenFileName(
            self, tr("Importa analisi gioco"), self._cartella, tr("Analisi gioco (*.json)"))
        if percorso:
            self.percorso = percorso
            super().accept()

    def accept(self):
        voce = self._lista.currentItem()
        if voce is None or voce.isHidden():
            return
        self.percorso = voce.data(Qt.ItemDataRole.UserRole)
        super().accept()
