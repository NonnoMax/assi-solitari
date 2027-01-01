"""
ui/finestra_db_partite.py
=========================
Finestra «Strumenti → Database Partite»: per ogni gioco quante partite sono
state giocate a mano (e quante vinte), le partite salvate (da rigiocare con un
doppio clic) e le analisi automatiche, con la data e le statistiche. I record si cancellano a uno a uno, per gioco o tutti insieme.
Il filtro «Piano» limita l'elenco alle analisi di un «Piano analisi partite» (o a
quelle fuori da ogni piano): così si confrontano i giochi analizzati insieme.
I dati stanno in core/db_partite.py.
"""
import sqlite3

from PyQt6.QtCore import Qt, QEvent, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QHBoxLayout, QHeaderView, QLabel, QMenu,
    QMessageBox, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from core import db_partite
from core import archivio_partite as ap
from core.lingua import testi, tr, traduci
from ui.output_panel import PannelloFrequenze

class _Cella(QTableWidgetItem):
    """Cella che si ordina come numero se il testo è un numero («10.0» dopo «9.5»), «-» prima di
    tutto e il testo senza badare alle maiuscole."""

    @staticmethod
    def _chiave(testo: str) -> tuple:
        if testo == "-":
            return (0, 0.0)
        try:
            return (1, float(testo.replace(",", ".")))
        except ValueError:
            return (2, testo.casefold())

    def __lt__(self, altra) -> bool:
        return self._chiave(self.text()) < self._chiave(altra.text())


#: colonne della tabella in alto su cui si ordina (cliccando l'intestazione)
_ORDINABILI = testi(("Gioco", "% vinte"))


def _tabella(colonne) -> QTableWidget:
    t = QTableWidget(0, len(colonne))
    t.setHorizontalHeaderLabels(traduci(colonne))
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _riempi(tabella: QTableWidget, righe: list[tuple], ids: list, centrate_da: int = 1):
    """Scrive le righe; l'id di ognuna resta nella prima cella.

    Durante la scrittura le colonne non si adattano al contenuto a ogni cella (con
    centinaia di righe la finestra sembrerebbe bloccata): si adattano una volta alla fine."""
    intestazione = tabella.horizontalHeader()
    tabella.setUpdatesEnabled(False)
    intestazione.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    try:
        tabella.setRowCount(len(righe))
        for r, (riga, ident) in enumerate(zip(righe, ids)):
            for c, testo in enumerate(riga):
                cella = _Cella(str(testo))
                if c >= centrate_da:
                    cella.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c == 0:
                    cella.setData(Qt.ItemDataRole.UserRole, ident)
                tabella.setItem(r, c, cella)
    finally:
        intestazione.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tabella.setUpdatesEnabled(True)


def _scelti(tabella: QTableWidget) -> list:
    """Gli id delle righe selezionate, senza ripetizioni."""
    righe = sorted(i.row() for i in tabella.selectionModel().selectedRows())
    return list(dict.fromkeys(tabella.item(r, 0).data(Qt.ItemDataRole.UserRole) for r in righe))


def _copiabile(tabella: QTableWidget):
    """Ctrl+C e il menu del tasto destro copiano la sola cella (es. il seme di un'analisi)."""
    def copia(cella):
        if cella is not None:
            QApplication.clipboard().setText(cella.text())

    def menu(pos):
        cella = tabella.itemAt(pos)
        if cella is None:
            return
        m = QMenu(tabella)
        azione = m.addAction(tr("Copia cella  (Ctrl+C)"))
        if m.exec(tabella.viewport().mapToGlobal(pos)) == azione:
            copia(cella)

    tabella.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    tabella.customContextMenuRequested.connect(menu)
    QShortcut(QKeySequence.StandardKey.Copy, tabella, activated=lambda: copia(tabella.currentItem()),
              context=Qt.ShortcutContext.WidgetShortcut)


class FinestraDbPartite(QWidget):
    """Giochi in alto, i loro record (a mano / analisi) sotto."""

    #: «Ripeti il piano…»: l'etichetta del piano da rifare con altri parametri
    ripeti_piano = pyqtSignal(str)
    #: «Rigioca la partita»: {"gioco", "mazzo", "parametri", "titolo"} da giocare a mano
    gioca_salvata = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr("Database Partite"))
        self.resize(1100, 820)
        self._voci_analisi: dict[int, dict] = {}
        self._frequenze_mostrate = None      # id dell'analisi disegnata
        lay = QVBoxLayout(self)

        filtro = QHBoxLayout()
        filtro.addWidget(QLabel(tr("Piano:")))
        self._cb_piano = QComboBox()
        self._cb_piano.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._cb_piano.setMinimumWidth(320)
        self._cb_piano.setToolTip(tr("Limita l'elenco alle analisi di un piano (Strumenti → Piano analisi "
                                     "partite…), per confrontare i giochi analizzati insieme"))
        self._cb_piano.currentIndexChanged.connect(self._piano_cambiato)
        filtro.addWidget(self._cb_piano)
        self._btn_ripeti = QPushButton(tr("Ripeti con altri parametri"))
        self._btn_ripeti.setToolTip(tr("Rifà lo stesso piano (gli stessi giochi) con un'altra etichetta e "
                                       "altre scelte di partite, motore e look-ahead"))
        self._btn_ripeti.clicked.connect(self._ripeti)
        filtro.addWidget(self._btn_ripeti)
        filtro.addStretch(1)
        lay.addLayout(filtro)

        self._totali = QLabel()
        lay.addWidget(self._totali)

        divisore = QSplitter(Qt.Orientation.Vertical)
        divisore.setObjectName("divisore_db")    # stile del bordo fra i due pannelli in ui/palette.py
        self._giochi = _tabella(ap.COLONNE_GIOCHI)
        self._giochi.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._giochi.itemSelectionChanged.connect(self._mostra_gioco)
        self._ordine: tuple[str, Qt.SortOrder] | None = None     # (intestazione, verso)
        self._giochi.horizontalHeader().sectionClicked.connect(self._ordina_colonna)
        self._giochi.horizontalHeader().setToolTip(
            tr("Clic su «Gioco» o «% vinte»: ordine crescente o decrescente"))
        divisore.addWidget(self._giochi)
        self._schede = QTabWidget()
        self._mano = _tabella(ap.COLONNE_MANO)
        self._analisi = _tabella(ap.COLONNE_ANALISI)
        self._salvate = _tabella(ap.COLONNE_SALVATE)
        self._salvate.setToolTip(tr("Doppio clic: rigioca a mano la partita salvata (stesso mazzo, "
                                    "stessi parametri)"))
        self._salvate.cellDoubleClicked.connect(lambda *_: self.rigioca_salvata())
        self._schede.addTab(self._mano, tr("Giocate a mano"))
        self._schede.addTab(self._analisi, tr("Analisi automatiche"))
        pagina = QWidget()
        lay_freq = QVBoxLayout(pagina)
        self._cb_analisi = QComboBox()
        self._cb_analisi.currentIndexChanged.connect(self._mostra_frequenze)
        lay_freq.addWidget(self._cb_analisi)
        self._senza_frequenze = QLabel()
        lay_freq.addWidget(self._senza_frequenze)
        self._frequenze = PannelloFrequenze()
        lay_freq.addWidget(self._frequenze, 1)
        self._schede.addTab(pagina, tr("Frequenze"))
        self._schede.addTab(self._salvate, tr("Salvate"))
        self._analisi.cellDoubleClicked.connect(self._apri_frequenze)
        self._analisi.setToolTip(tr("Doppio clic: il grafico delle frequenze di quell'analisi"))
        self._schede.currentChanged.connect(self._aggiorna_pulsanti)
        for t in (self._mano, self._analisi, self._salvate):
            _copiabile(t)
            t.itemSelectionChanged.connect(self._aggiorna_pulsanti)
            QShortcut(QKeySequence.StandardKey.Delete, t, activated=self.elimina_selezionati,
                      context=Qt.ShortcutContext.WidgetShortcut)
        divisore.addWidget(self._schede)
        divisore.setSizes([180, 580])
        # nessun pannello si chiude del tutto: il bordo resta sempre afferrabile
        divisore.setChildrenCollapsible(False)
        self._giochi.setMinimumHeight(90)
        self._schede.setMinimumHeight(140)
        lay.addWidget(divisore, 1)

        barra = QHBoxLayout()
        self._btn_rigioca = QPushButton(tr("Rigioca la partita salvata"))
        self._btn_rigioca.setToolTip(tr("Apre la partita a mano con il mazzo e i parametri salvati"))
        self._btn_rigioca.clicked.connect(self.rigioca_salvata)
        barra.addWidget(self._btn_rigioca)
        self._btn_record = QPushButton(tr("Elimina i record selezionati  (Canc)"))
        self._btn_record.clicked.connect(self.elimina_selezionati)
        self._btn_gioco = QPushButton(tr("Elimina i record del gioco…"))
        self._btn_gioco.clicked.connect(self.elimina_gioco)
        self._btn_tutto = QPushButton(tr("Elimina tutto…"))
        self._btn_tutto.clicked.connect(self.elimina_tutto)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(self.close)
        for b in (self._btn_record, self._btn_gioco, self._btn_tutto):
            barra.addWidget(b)
        barra.addStretch(1)
        barra.addWidget(chiudi)
        lay.addLayout(barra)

    # ── lettura ───────────────────────────────────────────────────────
    def changeEvent(self, evento):
        """Tornando alla finestra si vedono le partite giocate nel frattempo."""
        super().changeEvent(evento)
        if evento.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.aggiorna()

    def _piano_scelto(self) -> str | None:
        """Il filtro: None = tutto, ``db_partite.SENZA_PIANO`` o l'etichetta di un piano."""
        return self._cb_piano.currentData()

    def _elenca_piani(self, scelto: str | None):
        """Riempie il filtro con i piani del database; resta scelto `scelto` se esiste ancora."""
        try:
            piani = db_partite.piani()
        except (sqlite3.Error, OSError):
            piani = []
        self._cb_piano.blockSignals(True)
        self._cb_piano.clear()
        self._cb_piano.addItem(tr("Tutte le analisi"), None)
        self._cb_piano.addItem(tr("Fuori da ogni piano"), db_partite.SENZA_PIANO)
        for p in piani:
            self._cb_piano.addItem(
                tr("{piano}  ({giochi} giochi, {data})",
                   piano=p['piano'], giochi=p['giochi'], data=db_partite.data_leggibile(p['ultima'])),
                p["piano"])
        i = self._cb_piano.findData(scelto)
        self._cb_piano.setCurrentIndex(i if i >= 0 else 0)
        self._cb_piano.blockSignals(False)

    def _piano_cambiato(self):
        self.aggiorna()

    def _ripeti(self):
        piano = self._piano_scelto()
        if piano and piano != db_partite.SENZA_PIANO:
            self.ripeti_piano.emit(piano)

    def scegli_piano(self, piano: str):
        """Filtra sul piano `piano` (dopo aver riletto l'elenco dei piani)."""
        self._elenca_piani(piano)
        self.aggiorna()

    def _gioco_scelto(self) -> str | None:
        scelti = _scelti(self._giochi)
        return scelti[0] if scelti else None

    def _ordina_colonna(self, colonna: int):
        """Clic sull'intestazione «Gioco» o «% vinte»: ordina; un secondo clic inverte il verso."""
        nome = self._giochi.horizontalHeaderItem(colonna).text()
        if nome not in traduci(_ORDINABILI):
            return
        if self._ordine and self._ordine[0] == nome:
            verso = (Qt.SortOrder.DescendingOrder if self._ordine[1] == Qt.SortOrder.AscendingOrder
                     else Qt.SortOrder.AscendingOrder)
        else:       # prima volta: i nomi dalla A, le percentuali dalla più alta
            verso = Qt.SortOrder.AscendingOrder if nome == traduci(_ORDINABILI)[0] else Qt.SortOrder.DescendingOrder
        self._ordine = (nome, verso)
        self._applica_ordine()

    def _applica_ordine(self):
        """Riapplica l'ordine scelto (dopo una rilettura); senza scelta resta quello del database."""
        intestazione = self._giochi.horizontalHeader()
        if not self._ordine:
            intestazione.setSortIndicatorShown(False)
            return
        nome, verso = self._ordine
        etichette = [self._giochi.horizontalHeaderItem(c).text() for c in range(self._giochi.columnCount())]
        if nome not in etichette:
            return
        colonna = etichette.index(nome)
        self._giochi.sortItems(colonna, verso)
        intestazione.setSortIndicator(colonna, verso)
        intestazione.setSortIndicatorShown(True)

    def _colonne_giochi(self, colonne: tuple):
        """Le colonne della tabella in alto: i giochi, o il riepilogo di un piano."""
        colonne = traduci(colonne)
        if tuple(self._giochi.horizontalHeaderItem(c).text()
                 for c in range(self._giochi.columnCount())) != colonne:
            self._giochi.setColumnCount(len(colonne))
            self._giochi.setHorizontalHeaderLabels(colonne)

    def aggiorna(self):
        """Rilegge il database tenendo il gioco e i record selezionati."""
        gioco = self._gioco_scelto()
        record = {t: _scelti(t) for t in (self._mano, self._analisi, self._salvate)}
        self._elenca_piani(self._piano_scelto())
        piano = self._piano_scelto()
        try:
            voci = db_partite.riepilogo(piano)
        except (sqlite3.Error, OSError) as e:
            voci = []
            self._totali.setText(tr("Il database non si legge: {errore}", errore=e))
        else:
            self._totali.setText(ap.totali(voci, piano))
        self._giochi.blockSignals(True)
        if piano and piano != db_partite.SENZA_PIANO:
            # un piano: per ogni gioco il riepilogo del livello con più vittorie
            try:
                del_piano = db_partite.analisi_del_piano(piano)
            except (sqlite3.Error, OSError, ValueError) as e:
                del_piano = []
                self._totali.setText(tr("Il database non si legge: {errore}", errore=e))
            self._colonne_giochi(ap.COLONNE_PIANO)
            _riempi(self._giochi, ap.righe_piano(del_piano), [v["gioco"] for v in del_piano])
        else:
            self._colonne_giochi(ap.COLONNE_GIOCHI)
            _riempi(self._giochi, ap.righe_giochi(voci), [v["gioco"] for v in voci])
        self._applica_ordine()
        if self._giochi.rowCount():
            ids = [self._giochi.item(r, 0).data(Qt.ItemDataRole.UserRole)
                   for r in range(self._giochi.rowCount())]
            self._giochi.selectRow(ids.index(gioco) if gioco in ids else 0)
        self._giochi.blockSignals(False)
        self._mostra_gioco()
        for t, scelti in record.items():
            for r in range(t.rowCount()):
                if t.item(r, 0).data(Qt.ItemDataRole.UserRole) in scelti:
                    for c in range(t.columnCount()):
                        t.item(r, c).setSelected(True)

    def _mostra_gioco(self):
        gioco = self._gioco_scelto()
        partite, analisi, salvate = [], [], []
        if gioco is not None:
            try:
                piano = self._piano_scelto()
                partite = db_partite.partite_mano(gioco) if piano in (None, db_partite.SENZA_PIANO) else []
                salvate = db_partite.partite_salvate(gioco) if piano in (None, db_partite.SENZA_PIANO) \
                    else []
                analisi = db_partite.analisi(gioco, piano)
            except (sqlite3.Error, OSError, ValueError) as e:
                self._totali.setText(tr("Il database non si legge: {errore}", errore=e))
        for t in (self._mano, self._analisi, self._salvate):
            t.clearSelection()
        _riempi(self._mano, ap.righe_mano(partite), [p["id"] for p in partite])
        righe, ids = [], []
        for voce in analisi:
            nuove = ap.righe_analisi(voce)
            righe += nuove
            ids += [voce["id"]] * len(nuove)
        _riempi(self._analisi, righe, ids)
        self._voci_salvate = {v["id"]: dict(v, gioco=gioco) for v in salvate}
        _riempi(self._salvate, ap.righe_salvate(salvate), [v["id"] for v in salvate])
        self._schede.setTabText(3, tr("Salvate ({n_salvate})", n_salvate=len(salvate)))
        self._schede.setTabText(0, tr("Giocate a mano ({n_partite})", n_partite=len(partite)))
        self._schede.setTabText(1, tr("Analisi automatiche ({n_analisi})", n_analisi=len(analisi)))
        self._elenca_analisi(analisi)
        self._aggiorna_pulsanti()

    def _aggiorna_pulsanti(self):
        tabella = self._schede.currentWidget()
        self._btn_record.setEnabled(tabella in (self._mano, self._analisi, self._salvate)
                                    and bool(_scelti(tabella)))
        self._btn_rigioca.setVisible(tabella is self._salvate)
        self._btn_rigioca.setEnabled(tabella is self._salvate and bool(_scelti(tabella)))
        piano = self._piano_scelto()
        self._btn_ripeti.setEnabled(bool(piano) and piano != db_partite.SENZA_PIANO)
        self._btn_gioco.setEnabled(self._gioco_scelto() is not None)
        self._btn_tutto.setEnabled(self._giochi.rowCount() > 0)

    # ── partite salvate ───────────────────────────────────────────────
    def rigioca_salvata(self):
        """La partita salvata selezionata si rigioca a mano (lo fa la finestra principale)."""
        scelti = _scelti(self._salvate)
        v = getattr(self, "_voci_salvate", {}).get(scelti[0]) if scelti else None
        if v is not None:
            self.gioca_salvata.emit({"gioco": v["gioco"], "mazzo": v["carte"],
                                     "parametri": v["parametri"], "titolo": v["titolo"]})

    # ── frequenze ─────────────────────────────────────────────────────
    def _elenca_analisi(self, analisi: list[dict]):
        """La scelta delle analisi nella scheda Frequenze; resta quella scelta."""
        scelta = self._cb_analisi.currentData()
        self._voci_analisi = {v["id"]: v for v in analisi}
        self._cb_analisi.blockSignals(True)
        self._cb_analisi.clear()
        for v in analisi:
            self._cb_analisi.addItem(ap.titolo_analisi(v), v["id"])
        if scelta in self._voci_analisi:
            self._cb_analisi.setCurrentIndex(self._cb_analisi.findData(scelta))
        self._cb_analisi.blockSignals(False)
        self._mostra_frequenze()

    def _mostra_frequenze(self):
        ident = self._cb_analisi.currentData()
        stato = self._voci_analisi.get(ident, {}).get("frequenze")
        self._senza_frequenze.setText(
            "" if stato else tr("Nessuna analisi per questo gioco.") if ident is None
            else tr("Questa analisi è stata salvata senza le frequenze."))
        self._senza_frequenze.setVisible(not stato)
        self._frequenze.setVisible(bool(stato))
        # la stessa analisi non si ridisegna: restano le serie e le curve scelte
        if stato and ident != self._frequenze_mostrate:
            self._frequenze.carica(stato)
            voce = self._voci_analisi[ident]
            self._frequenze.imposta_titolo(voce["gioco"], self._cb_analisi.currentText())
            for s in voce["statistiche"]:
                self._frequenze.aggiungi_seme(s.get("seme"))
        self._frequenze_mostrate = ident if stato else None

    def _apri_frequenze(self, riga: int, _colonna: int):
        ident = self._analisi.item(riga, 0).data(Qt.ItemDataRole.UserRole)
        self._cb_analisi.setCurrentIndex(self._cb_analisi.findData(ident))
        self._schede.setCurrentIndex(2)

    # ── cancellazione ─────────────────────────────────────────────────
    def _conferma(self, testo: str) -> bool:
        return QMessageBox.question(
            self, tr("Database Partite"), testo + tr("\n\nL'operazione non si può annullare."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def _cancella(self, azione, *argomenti):
        try:
            azione(*argomenti)
        except (sqlite3.Error, OSError) as e:
            QMessageBox.warning(self, tr("Database Partite"), tr("Non riesco a cancellare: {errore}", errore=e))
        self.aggiorna()

    def elimina_selezionati(self):
        tabella = self._schede.currentWidget()
        if tabella not in (self._mano, self._analisi, self._salvate):
            return
        ids = _scelti(tabella)
        if not ids:
            return
        tipo = (db_partite.MANO if tabella is self._mano else db_partite.SALVATA
                if tabella is self._salvate else db_partite.ANALISI)
        domanda = {db_partite.MANO: tr("Eliminare {n} partite a mano?", n=len(ids)),
                   db_partite.SALVATA: tr("Eliminare {n} partite salvate?", n=len(ids)),
                   db_partite.ANALISI: tr("Eliminare {n} analisi (con tutti i loro livelli)?", n=len(ids))}[tipo]
        if self._conferma(domanda):
            self._cancella(db_partite.cancella, tipo, ids)

    def elimina_gioco(self):
        gioco = self._gioco_scelto()
        if gioco is None:
            return
        nome = self._giochi.item(self._giochi.currentRow(), 0).text()
        if self._conferma(tr("Eliminare tutti i record di «{nome}» (partite a mano, salvate e analisi)?", nome=nome)):
            self._cancella(db_partite.cancella_gioco, gioco)

    def elimina_tutto(self):
        if self._conferma(tr("Eliminare TUTTI i record di tutti i giochi?")):
            self._cancella(db_partite.cancella_tutto)
