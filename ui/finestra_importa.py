"""
ui/finestra_importa.py
======================
Finestra «File → Importa dati da un'altra cartella…»: mostra che cosa c'è nella cartella
scelta, diviso per voci, e copia quelle spuntate (tools/importa_dati.py). Gli originali non
cambiano. È proposta anche al primo avvio di una versione installata o portatile (main.py).
"""
import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout,
)

from core import percorsi
from core.lingua import tr
from tools import importa_dati

_VOCE = Qt.ItemDataRole.UserRole


class FinestraImporta(QDialog):
    """Dopo exec(), `importato` dice se è stato copiato qualcosa."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.importato = False
        self.setWindowTitle(tr("Importa dati da un'altra cartella"))
        self.resize(820, 520)
        lay = QVBoxLayout(self)

        intro = QLabel(tr("Scegli la cartella di un'altra copia dell'Analizzatore Solitari (quella con "
                          "main.py) o la sua cartella dei dati. I file vengono <b>copiati</b> qui: gli "
                          "originali non cambiano."))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        riga = QHBoxLayout()
        self._campo = QLineEdit()
        self._campo.setPlaceholderText(tr("Cartella da cui importare"))
        self._campo.editingFinished.connect(self._esamina)
        sfoglia = QPushButton(tr("Sfoglia…"))
        sfoglia.setAutoDefault(False)
        sfoglia.clicked.connect(self._sfoglia)
        riga.addWidget(self._campo, 1)
        riga.addWidget(sfoglia)
        lay.addLayout(riga)

        self._elenco = QTreeWidget()
        self._elenco.setRootIsDecorated(False)
        self._elenco.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._elenco.setHeaderLabels([tr("Che cosa"), tr("Trovato"), tr("Da copiare"), tr("Diversi da quelli qui")])
        testata = self._elenco.header()
        testata.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3):
            testata.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self._elenco.itemChanged.connect(self._spunta_cambiata)
        lay.addWidget(self._elenco, 1)

        self._chiave = QCheckBox(tr("Importa anche la chiave di Gemini (è un segreto: resta su questo computer)"))
        self._chiave.setVisible(False)
        lay.addWidget(self._chiave)
        self._stato = QLabel()
        self._stato.setWordWrap(True)
        lay.addWidget(self._stato)

        bottoni = QHBoxLayout()
        bottoni.addStretch(1)
        self._btn_importa = QPushButton(tr("Importa"))
        self._btn_importa.setEnabled(False)
        self._btn_importa.setAutoDefault(False)
        self._btn_importa.clicked.connect(self._importa)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.setAutoDefault(False)
        chiudi.clicked.connect(self.reject)
        bottoni.addWidget(self._btn_importa)
        bottoni.addWidget(chiudi)
        lay.addLayout(bottoni)
        self._esaminata = ""

    # ------------------------------------------------------------------
    # Scelta
    # ------------------------------------------------------------------

    def _sfoglia(self):
        scelta = QFileDialog.getExistingDirectory(self, tr("Cartella da cui importare"),
                                                  self._campo.text() or os.path.expanduser("~"))
        if scelta:
            self._campo.setText(scelta)
            self._esamina()

    def _esamina(self, tieni_percorsi: bool = True, forza: bool = False):
        cartella = self._campo.text().strip()
        if not cartella or (cartella == self._esaminata and not forza):
            return
        spente = {self._voce(i).chiave for i in self._righe()
                  if i.checkState(0) != Qt.CheckState.Checked} if forza else (
            {"giochi"} if percorsi.in_sviluppo() else set())   # lì si scriverebbe in giochi/
        self._esaminata = cartella
        self._elenco.blockSignals(True)
        self._elenco.clear()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            voci = importa_dati.esamina(cartella, tieni_percorsi)
            self._chiave.setVisible(importa_dati.ha_chiave_gemini(cartella))
            self._stato.setText("" if any(v.da_copiare for v in voci) else
                                tr("Non c'è nulla da copiare: qui ci sono già gli stessi dati."))
        except (importa_dati.CartellaNonValida, OSError) as e:
            voci = []
            self._chiave.setVisible(False)
            self._stato.setText(str(e))
        finally:
            QApplication.restoreOverrideCursor()
        for v in voci:
            n = len(v.da_copiare)
            item = QTreeWidgetItem([v.titolo, v.dettaglio or tr("{n_elementi} file", n_elementi=len(v.elementi)),
                                    tr("{n} file, {dimensione}", n=n, dimensione=importa_dati.dimensione(v.byte)) if n
                                    else tr("niente: già qui"), str(v.conflitti or "")])
            item.setData(0, _VOCE, v)
            for c in range(4):
                item.setToolTip(c, v.spiegazione)
            item.setCheckState(0, Qt.CheckState.Checked if n and v.chiave not in spente
                               else Qt.CheckState.Unchecked)
            if not n and v.chiave != "percorsi":
                item.setDisabled(True)
            self._elenco.addTopLevelItem(item)
        self._elenco.blockSignals(False)
        self._aggiorna_pulsante()

    def _righe(self) -> list[QTreeWidgetItem]:
        return [self._elenco.topLevelItem(i) for i in range(self._elenco.topLevelItemCount())]

    @staticmethod
    def _voce(item) -> importa_dati.Voce:
        return item.data(0, _VOCE)

    def _spunta_cambiata(self, item, _colonna):
        if self._voce(item).chiave == "percorsi":
            # senza le cartelle esterne, i loro file sono da copiare come gli altri
            self._esamina(item.checkState(0) == Qt.CheckState.Checked, forza=True)
        self._aggiorna_pulsante()

    def _scelte(self) -> list[importa_dati.Voce]:
        return [self._voce(i) for i in self._righe() if i.checkState(0) == Qt.CheckState.Checked]

    def _aggiorna_pulsante(self):
        self._btn_importa.setEnabled(bool(self._scelte()))

    # ------------------------------------------------------------------
    # Copia
    # ------------------------------------------------------------------

    def _importa(self):
        voci = self._scelte()
        sostituisci = False
        diversi = [v for v in voci if v.conflitti]
        if diversi:
            b = QMessageBox.StandardButton
            risposta = QMessageBox.question(
                self, tr("Importa dati"),
                tr("Questi dati ci sono già qui e sono diversi:\n\n")
                + "\n".join(f"• {v.titolo}: {v.conflitti}" for v in diversi)
                + tr("\n\nLi sostituisco con quelli importati? Quelli di adesso vanno in "
                   "{mostra}/.\n\n"
                   "Sì: li sostituisco.\nNo: li lascio come sono e copio solo il resto.",
                     mostra=percorsi.mostra(percorsi.cartella('backup_importazione'))),
                b.Yes | b.No | b.Cancel, b.No)
            if risposta == b.Cancel:
                return
            sostituisci = risposta == b.Yes
        barra = QProgressDialog(tr("Copio…"), tr("Ferma"), 0, 0, self)
        barra.setWindowTitle(tr("Importa dati"))
        barra.setWindowModality(Qt.WindowModality.WindowModal)
        barra.setMinimumWidth(460)

        def avanza(fatti, totale, testo):
            if fatti % 20 == 0 or totale < 200:
                barra.setMaximum(totale)
                barra.setValue(fatti)
                barra.setLabelText(testo)
                QApplication.processEvents()
            return not barra.wasCanceled()

        esito = importa_dati.importa(self._esaminata, voci, sostituisci,
                                     self._chiave.isVisible() and self._chiave.isChecked(), avanza)
        barra.close()
        self.importato = self.importato or bool(esito["copiati"])
        mostra = QMessageBox.warning if esito["errori"] else QMessageBox.information
        mostra(self, tr("Importa dati"), importa_dati.riepilogo(esito))
        if esito["errori"] or esito["fermato"]:
            self._esamina(forza=True)
        else:
            self.accept()
