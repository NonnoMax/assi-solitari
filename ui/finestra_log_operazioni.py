"""
ui/finestra_log_operazioni.py
=============================
Finestra «Strumenti → Log operazioni…»: il log generale delle operazioni ordinate in
tutte le finestre (core/log_operazioni.py, lo scrive ui/log_comandi.py), con tre comandi:

* **Vedi tutto**: le operazioni del log, dalla più recente;
* **Svuota il log**: cancella le operazioni (per ricominciare un collaudo);
* **Comandi mai eseguiti**: i comandi del catalogo (scritti nel codice delle finestre
  o visti nelle finestre aperte) che nel log non ci sono, per collaudare ogni
  funzionalità dell'applicazione.

Un campo «Cerca» filtra le righe mostrate.
"""
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import log_operazioni as log, percorsi
from core.lingua import testi, tr, traduci

_COLONNE_TUTTO = testi(("Data", "Finestra", "Tipo", "Comando", "Dettaglio"))
_COLONNE_MAI = testi(("Finestra", "Comando", "Tipo", "Trovato nel"))

#: modo della tabella
TUTTO, MAI = "tutto", "mai"


def _nome_finestra(modulo: str, titolo: str = "") -> str:
    """«Gioca una partita — Klondike (ui.gioca_partita)», o il solo modulo."""
    return f"{titolo}  ({modulo})" if titolo else modulo or "-"


class FinestraLogOperazioni(QWidget):
    """Il log delle operazioni e i comandi mai eseguiti."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr("Log operazioni"))
        self.resize(1000, 680)
        self._modo = TUTTO
        lay = QVBoxLayout(self)

        comandi = QHBoxLayout()
        self._btn_tutto = QPushButton(tr("Vedi tutto"))
        self._btn_tutto.setToolTip(tr("Tutte le operazioni ordinate, in ogni finestra, dalla più recente"))
        self._btn_tutto.clicked.connect(lambda: self.mostra(TUTTO))
        self._btn_svuota = QPushButton(tr("Svuota il log…"))
        self._btn_svuota.setToolTip(tr("Cancella tutte le operazioni del log (per ricominciare un "
                                       "collaudo); i comandi visti nelle finestre restano nel catalogo"))
        self._btn_svuota.clicked.connect(self.svuota)
        self._btn_mai = QPushButton(tr("Comandi mai eseguiti"))
        self._btn_mai.setToolTip(
            tr("I comandi dell'applicazione (scritti nel codice delle finestre o visti nelle finestre "
               "aperte) che nel log non compaiono: da provare per collaudare ogni funzionalità"))
        self._btn_mai.clicked.connect(lambda: self.mostra(MAI))
        for b in (self._btn_tutto, self._btn_svuota, self._btn_mai):
            b.setCheckable(b is not self._btn_svuota)
            comandi.addWidget(b)
        comandi.addSpacing(16)
        comandi.addWidget(QLabel(tr("Cerca:")))
        self._cerca = QLineEdit()
        self._cerca.setPlaceholderText(tr("finestra, comando…"))
        self._cerca.setClearButtonEnabled(True)
        self._cerca.textChanged.connect(self._filtra)
        comandi.addWidget(self._cerca, 1)
        lay.addLayout(comandi)

        self._info = QLabel()
        self._info.setWordWrap(True)
        lay.addWidget(self._info)

        self._tabella = QTableWidget(0, 0)
        self._tabella.verticalHeader().setVisible(False)
        self._tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._tabella.setAlternatingRowColors(True)
        self._tabella.setSortingEnabled(True)
        lay.addWidget(self._tabella, 1)

        barra = QHBoxLayout()
        self._dove = QLabel()
        barra.addWidget(self._dove, 1)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(self.close)
        barra.addWidget(chiudi)
        lay.addLayout(barra)
        self.mostra(TUTTO)

    def changeEvent(self, evento):
        """Tornando alla finestra si vedono le operazioni fatte nel frattempo."""
        super().changeEvent(evento)
        if evento.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.mostra(self._modo)

    # ── comandi ───────────────────────────────────────────────────────
    def mostra(self, modo: str):
        """Riempie la tabella: tutte le operazioni (TUTTO) o i comandi mai eseguiti (MAI)."""
        self._modo = modo
        self._btn_tutto.setChecked(modo == TUTTO)
        self._btn_mai.setChecked(modo == MAI)
        voci = log.leggi()
        if modo == TUTTO:
            righe = [(v.get("data", ""),           # aaaa-mm-gg: si ordina bene
                      _nome_finestra(v.get("finestra", ""), v.get("titolo", "")),
                      v.get("tipo", ""), v.get("comando", ""), v.get("dettaglio", ""))
                     for v in reversed(voci)]
            self._riempi(_COLONNE_TUTTO, righe)
            self._info.setText(tr("Operazioni nel log: {n_voci}", n_voci=len(voci)) + (
                tr(", dal {data}", data=log.data_leggibile(voci[0]['data'])) if voci else "") + ".")
        else:
            mai = log.mai_eseguiti()
            totale = len(log.catalogo())
            self._riempi(_COLONNE_MAI, [
                (_nome_finestra(m["finestra"], m["titolo"]), m["comando"], m["tipo"],
                 m["origine"]) for m in mai])
            self._info.setText(
                tr("Comandi mai eseguiti: {n_mai} su {totale} del catalogo "
                   "({eseguiti} eseguiti almeno una volta da quando il log è stato svuotato). "
                   "Il catalogo unisce i comandi scritti nel codice delle finestre e quelli visti nelle "
                   "finestre aperte: aprire una finestra aggiunge i suoi pulsanti costruiti al volo.",
                   n_mai=len(mai), totale=totale, eseguiti=totale - len(mai)))
        self._dove.setText(tr("Log: {cartella}", cartella=percorsi.mostra(log.cartella())))
        self._filtra()

    def svuota(self):
        n = len(log.leggi())
        if not n:
            QMessageBox.information(self, tr("Svuota il log"), tr("Il log è già vuoto."))
            return
        if QMessageBox.question(
                self, tr("Svuota il log"),
                tr("Cancellare le {n} operazioni del log?\n\nI comandi tornano tutti «mai eseguiti». "
                   "L'operazione non si può annullare.", n=n),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            log.svuota()
        except OSError as e:
            QMessageBox.warning(self, tr("Svuota il log"), tr("Non riesco a svuotare il log: {errore}", errore=e))
        self.mostra(self._modo)

    # ── tabella ───────────────────────────────────────────────────────
    def _riempi(self, colonne, righe):
        t = self._tabella
        t.setSortingEnabled(False)
        t.clear()
        t.setColumnCount(len(colonne))
        t.setHorizontalHeaderLabels(traduci(colonne))
        t.setRowCount(len(righe))
        for r, riga in enumerate(righe):
            for c, testo in enumerate(riga):
                t.setItem(r, c, QTableWidgetItem(str(testo)))
        intestazione = t.horizontalHeader()
        intestazione.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        intestazione.setStretchLastSection(True)
        t.setSortingEnabled(True)
        t.horizontalHeader().setSortIndicatorShown(False)    # l'ordine è quello delle righe

    def _filtra(self):
        testo = self._cerca.text().strip().lower()
        t = self._tabella
        for r in range(t.rowCount()):
            riga = " ".join(t.item(r, c).text().lower() for c in range(t.columnCount()) if t.item(r, c))
            t.setRowHidden(r, bool(testo) and testo not in riga)
