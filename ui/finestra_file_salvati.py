"""
ui/finestra_file_salvati.py
===========================
Finestra «File → File salvati…»: tutti i file scritti dall'applicazione e dai
suoi strumenti, divisi per tipo, con l'anteprima adatta e le azioni per
riusarli. L'elenco viene da core/file_salvati.py; le azioni che toccano i
giochi passano dalla finestra principale.
"""
import csv
import io
import os
import shutil
import sqlite3

from PyQt6.QtCore import QEvent, Qt, QFile, QUrl
from PyQt6.QtGui import QDesktopServices, QFontDatabase, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QListWidget, QSplitter, QTableWidget, QTableWidgetItem, QTextBrowser,
    QPlainTextEdit, QStackedWidget, QHeaderView, QAbstractItemView, QFileDialog,
    QMessageBox, QWidget,
)

from core import db_partite, file_salvati, impostazioni, percorsi
from core.lingua import tr
from ui import analisi_gioco as ag

#: righe mostrate al massimo in un'anteprima a tabella, e byte letti da un file
_MAX_RIGHE = 2000
_MAX_BYTE = 1_000_000


def _leggi_testo(percorso: str) -> str:
    with open(percorso, encoding="utf-8", errors="replace") as f:
        testo = f.read(_MAX_BYTE + 1)
    if len(testo) > _MAX_BYTE:
        testo = testo[:_MAX_BYTE] + tr("\n\n… (file troppo grande: si vede solo l'inizio)")
    return testo


def _tabella_da_testo(percorso: str) -> list[list[str]] | None:
    """Le righe di un CSV o di un TXT a colonne; None se il file non è una tabella."""
    testo = _leggi_testo(percorso)
    prima = testo.split("\n", 1)[0]
    separatore = max(("\t", ";", ","), key=prima.count)
    if not percorso.endswith(".csv") and (separatore != "\t" or "\t" not in prima):
        return None
    return list(csv.reader(io.StringIO(testo), delimiter=separatore))


def _dimensione(byte: int) -> str:
    if byte < 1024:
        return f"{byte} B"
    if byte < 1024 * 1024:
        return f"{byte / 1024:.0f} kB"
    return f"{byte / 1024 / 1024:.1f} MB"


def _riassunto_database(percorso: str) -> str:
    if os.path.basename(percorso) == db_partite.NOME_FILE:
        return (tr("Database delle partite giocate a mano e delle analisi automatiche.\n\n"
                   "Si consulta e si cancella da Strumenti → «Database Partite»."))
    try:
        con = sqlite3.connect(f"file:{percorso}?mode=ro", uri=True)
        try:
            totale, analizzati = con.execute(
                "SELECT COUNT(*), COUNT(NULLIF(file_analisi, '')) FROM giochi").fetchone()
        finally:
            con.close()
    except sqlite3.Error as e:
        return tr("Il database non si legge: {errore}", errore=e)
    return (tr("Database Solitari: {totale} giochi, {analizzati} con un'analisi.\n\n"
               "Si consulta e si modifica da Strumenti → «Database Solitari».", totale=totale, analizzati=analizzati))


class FinestraFileSalvati(QDialog):
    """Tipi a sinistra, file a destra in alto, anteprima e azioni sotto."""

    def __init__(self, principale):
        super().__init__(principale)
        self._principale = principale
        self._voci: list[file_salvati.Voce] = []
        self.setWindowTitle(tr("File salvati"))
        self.resize(1150, 760)

        lay = QVBoxLayout(self)
        corpo = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(corpo, 1)

        self._tipi = QListWidget()
        self._chiavi = list(percorsi.PERCORSI)
        for chiave in self._chiavi:
            self._tipi.addItem(percorsi.etichetta(chiave))
            self._tipi.item(self._tipi.count() - 1).setToolTip(percorsi.descrizione(chiave))
        corpo.addWidget(self._tipi)

        destra = QWidget()
        col = QVBoxLayout(destra)
        col.setContentsMargins(0, 0, 0, 0)
        self._descrizione = QLabel()
        self._descrizione.setWordWrap(True)
        col.addWidget(self._descrizione)
        riga = QHBoxLayout()
        self._cartella = QLabel()
        self._cartella.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        riga.addWidget(self._cartella, 1)
        self._cerca = QLineEdit()
        self._cerca.setPlaceholderText(tr("Cerca per nome…"))
        self._cerca.setClearButtonEnabled(True)
        self._cerca.setMaximumWidth(240)
        self._cerca.textChanged.connect(self._riempi)
        riga.addWidget(self._cerca)
        col.addLayout(riga)

        verticale = QSplitter(Qt.Orientation.Vertical)
        col.addWidget(verticale, 1)
        self._tabella = QTableWidget(0, 4)
        self._tabella.setHorizontalHeaderLabels([tr("Nome"), tr("Data"), tr("Dimensione"), tr("Dettaglio")])
        self._tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._tabella.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tabella.verticalHeader().setVisible(False)
        intestazione = self._tabella.horizontalHeader()
        intestazione.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3):
            intestazione.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self._tabella.itemSelectionChanged.connect(self._mostra)
        verticale.addWidget(self._tabella)

        self._anteprima = QStackedWidget()
        self._testo = QPlainTextEdit()
        self._testo.setReadOnly(True)
        self._testo.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._testo.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._formattato = QTextBrowser()
        self._formattato.setOpenExternalLinks(True)
        self._griglia = QTableWidget()
        self._griglia.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._immagine = QLabel()
        self._immagine.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._immagine.setMinimumSize(1, 1)     # l'immagine si adatta allo spazio, non viceversa
        self._immagine.installEventFilter(self)
        self._originale = None                  # l'immagine a grandezza piena
        for w in (self._testo, self._formattato, self._griglia, self._immagine):
            self._anteprima.addWidget(w)
        verticale.addWidget(self._anteprima)
        verticale.setSizes([260, 400])

        self._azioni = QHBoxLayout()
        col.addLayout(self._azioni)
        corpo.addWidget(destra)
        corpo.setStretchFactor(1, 1)
        corpo.setSizes([230, 900])

        basso = QHBoxLayout()
        self._esito = QLabel()
        self._esito.setWordWrap(True)
        basso.addWidget(self._esito, 1)
        for etichetta, azione in ((tr("Aggiorna"), self.aggiorna), (tr("Percorsi…"), self._percorsi),
                                  (tr("Chiudi"), self.close)):
            b = QPushButton(etichetta)
            b.setAutoDefault(False)
            b.clicked.connect(azione)
            basso.addWidget(b)
        lay.addLayout(basso)

        self._tipi.currentRowChanged.connect(self._cambia_tipo)
        self.aggiorna()
        # si parte dal primo tipo che ha qualcosa
        primo = next((i for i, k in enumerate(self._chiavi) if file_salvati.elenco(k)), 0)
        self._tipi.setCurrentRow(primo)

    # ── elenco ────────────────────────────────────────────────────────

    @property
    def chiave(self) -> str:
        return self._chiavi[max(self._tipi.currentRow(), 0)]

    def aggiorna(self):
        """Rilegge le cartelle: conteggi dei tipi e file del tipo scelto."""
        for i, chiave in enumerate(self._chiavi):
            n = len(file_salvati.elenco(chiave))
            self._tipi.item(i).setText(f"{percorsi.etichetta(chiave)}  ({n})")
        if self._tipi.currentRow() >= 0:
            self._cambia_tipo()

    def _cambia_tipo(self, *_):
        descrizione = percorsi.descrizione(self.chiave)
        self._descrizione.setText(descrizione)
        self._cartella.setText(tr("Cartella: {mostra}", mostra=percorsi.mostra(percorsi.cartella(self.chiave))))
        self._riempi()

    def _riempi(self, *_):
        cercato = self._cerca.text().strip().lower()
        self._voci = [v for v in file_salvati.elenco(self.chiave)
                      if cercato in f"{v.nome} {v.dettaglio}".lower()]
        self._tabella.blockSignals(True)
        self._tabella.setRowCount(len(self._voci))
        for r, v in enumerate(self._voci):
            for c, testo in enumerate((v.nome, v.data, _dimensione(v.dimensione), v.dettaglio)):
                cella = QTableWidgetItem(testo)
                cella.setToolTip(percorsi.mostra(v.percorso))
                self._tabella.setItem(r, c, cella)
        self._tabella.blockSignals(False)
        if self._voci:
            self._tabella.selectRow(0)
        self._mostra()

    @property
    def voce(self):
        righe = self._tabella.selectionModel().selectedRows()
        if not righe or righe[0].row() >= len(self._voci):
            return None
        return self._voci[righe[0].row()]

    # ── anteprima ─────────────────────────────────────────────────────

    def _mostra(self):
        v = self.voce
        try:
            if v is None:
                self._scrivi(tr("Nessun file di questo tipo.") if not self._cerca.text()
                             else tr("Nessun file con questo nome."))
            elif v.tipo in file_salvati.TIPI_BACKUP:
                self._scrivi(file_salvati.descrizione_backup(v))
            elif v.percorso.endswith(".db"):
                self._scrivi(_riassunto_database(v.percorso))
            elif v.percorso.endswith((".png", ".svg")):
                self._mostra_immagine(v.percorso)
            elif v.percorso.endswith(".pdf"):
                self._scrivi(tr("Documento PDF: si apre con il programma predefinito."))
            elif v.percorso.endswith(".md"):
                self._formattato.setMarkdown(_leggi_testo(v.percorso))
                self._anteprima.setCurrentWidget(self._formattato)
            else:
                righe = (_tabella_da_testo(v.percorso)
                         if v.percorso.endswith((".csv", ".txt")) else None)
                if righe:
                    self._mostra_tabella(righe)
                else:
                    self._scrivi(_leggi_testo(v.percorso))
        except (OSError, ValueError, csv.Error) as e:
            self._scrivi(tr("Il file non si legge: {errore}", errore=e))
        self._rifai_azioni()

    def _scrivi(self, testo: str):
        self._testo.setPlainText(testo)
        self._anteprima.setCurrentWidget(self._testo)

    def _mostra_immagine(self, percorso: str):
        self._originale = QPixmap(percorso)
        if self._originale.isNull():
            self._scrivi(tr("L'immagine non si legge."))
            return
        self._anteprima.setCurrentWidget(self._immagine)
        self._adatta_immagine()

    def _adatta_immagine(self):
        """L'immagine intera, rimpicciolita quanto serve per stare nell'anteprima."""
        if self._originale is None or self._originale.isNull():
            return
        dpr = self.devicePixelRatioF()
        spazio = self._immagine.size() * dpr
        foto = self._originale
        if foto.width() > spazio.width() or foto.height() > spazio.height():
            foto = foto.scaled(spazio, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        foto = QPixmap(foto)
        foto.setDevicePixelRatio(dpr)
        self._immagine.setPixmap(foto)

    def eventFilter(self, oggetto, evento):
        if oggetto is self._immagine and evento.type() == QEvent.Type.Resize:
            self._adatta_immagine()
        return super().eventFilter(oggetto, evento)

    def _mostra_tabella(self, righe: list[list[str]]):
        intestazioni, dati = righe[0], righe[1:_MAX_RIGHE + 1]
        self._griglia.clear()
        self._griglia.setColumnCount(len(intestazioni))
        self._griglia.setHorizontalHeaderLabels(intestazioni)
        self._griglia.setRowCount(len(dati))
        for r, riga in enumerate(dati):
            for c, testo in enumerate(riga[:len(intestazioni)]):
                self._griglia.setItem(r, c, QTableWidgetItem(testo))
        self._griglia.resizeColumnsToContents()
        self._anteprima.setCurrentWidget(self._griglia)

    # ── azioni ────────────────────────────────────────────────────────

    def _azioni_del_tipo(self, v) -> list[tuple[str, object, str]]:
        """[(etichetta, funzione o None se spenta, suggerimento)] per riusare la voce."""
        if v.tipo in file_salvati.TIPI_BACKUP:
            azione, spiegazione = file_salvati.azione_backup(v)
            etichette = {"ripristina_gioco": tr("Ripristina il gioco…"),
                         "annulla_installazione": tr("Annulla l'installazione…"),
                         "ripristina_motore": tr("Ripristina il motore di prima…"),
                         "annulla_correzioni": tr("Annulla le correzioni…")}
            return [(etichette.get(azione, "Ripristina…"),
                     (lambda: self._usa_backup(v)) if azione else None, spiegazione)]
        if v.tipo == "backup_docstring":
            destinazione = percorsi.mostra(file_salvati.destinazione_docstring(v.percorso))
            return [(tr("Ripristina il file…"), lambda: self._ripristina_docstring(v),
                     tr("Rimette questa copia in {destinazione}", destinazione=destinazione))]
        if v.tipo == "mazzi":
            dati = file_salvati.leggi_mazzo(v.percorso)
            perche = ("" if dati else tr("Il file non dice di che gioco è il mazzo (è stato "
                         "salvato con una versione precedente)"))
            return [(tr("Gioca a mano"), (lambda: self._principale.gioca_mazzo_salvato(dati, True))
                     if dati else None, perche or tr("Gioca tu questo mazzo")),
                    (tr("Rivedi nella scheda Partita"),
                     (lambda: self._principale.gioca_mazzo_salvato(dati, False)) if dati else None,
                     perche or tr("Il programma rigioca il mazzo, mossa per mossa"))]
        if v.percorso.endswith(".json"):
            return [(tr("Apri nel Wizard"), lambda: self._principale.apri_analisi_nel_wizard(v.percorso),
                     tr("Carica l'analisi nel wizard, per modificarla o installare il gioco")),
                    (tr("Aggiungi agli Esempi"), lambda: self._aggiungi_esempio(v),
                     tr("Copia l'analisi fra gli esempi del wizard"))]
        if v.tipo == "partite":
            return [(tr("Apri il database…"), self._principale._apri_db_partite,
                     tr("Partite a mano e analisi di ogni gioco"))]
        if v.percorso.endswith(".db"):
            return [(tr("Apri il database…"), self._principale._apri_database,
                     tr("Strumenti → Database Solitari"))]
        if v.tipo == "richieste_ia" or (v.tipo == "database_giochi" and v.percorso.endswith(".md")):
            return [(tr("Copia e apri la chat"), lambda: self._apri_chat(v),
                     tr("Copia il testo e apre {ia_chat}, dove incollarlo", ia_chat=impostazioni.ia_chat()))]
        return []

    def _rifai_azioni(self):
        while self._azioni.count():
            elemento = self._azioni.takeAt(0)
            if elemento.widget() is not None:
                elemento.widget().hide()
                elemento.widget().deleteLater()
        v = self.voce

        def pulsante(etichetta, funzione, suggerimento=""):
            b = QPushButton(etichetta)
            b.setAutoDefault(False)
            b.setToolTip(suggerimento)
            b.setEnabled(funzione is not None)
            if funzione is not None:
                b.clicked.connect(lambda _=False: funzione())
            self._azioni.addWidget(b)

        if v is not None:
            for azione in self._azioni_del_tipo(v):
                pulsante(*azione)
        self._azioni.addStretch()
        if v is not None:
            cartella = v.tipo in file_salvati.TIPI_BACKUP
            database = v.percorso.endswith(".db")
            if not database:
                pulsante(tr("Copia"), self._copia, tr("Copia negli appunti quello che si vede "
                            "(le tabelle si incollano in un foglio di calcolo)"))
            if not cartella:
                pulsante(tr("Apri con…"), lambda: self._apri_esterno(v.percorso),
                         tr("Apre il file con il programma del sistema"))
                pulsante(tr("Salva una copia…"), self._salva_copia)
        pulsante(tr("Apri cartella"), self._apri_cartella, tr("Apre la cartella nel gestore dei file"))
        if v is not None and not v.percorso.endswith(".db"):
            pulsante(tr("Cestina…"), self._cestina, tr("Sposta nel cestino del sistema"))

    def _usa_backup(self, v):
        if self._principale.usa_backup(v):
            self._esito.setText(tr("Fatto: {nome}.", nome=v.nome))
        self.aggiorna()

    def _ripristina_docstring(self, v):
        destinazione = percorsi.mostra(file_salvati.destinazione_docstring(v.percorso))
        if QMessageBox.question(
                self, tr("Ripristina il file"),
                tr("Sostituisco {destinazione} con la copia {nome}?\n\nIl file di oggi viene "
                   "prima salvato fra i backup delle docstring.", destinazione=destinazione, nome=v.nome),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            file_salvati.ripristina_docstring(v.percorso)
        except OSError as e:
            QMessageBox.warning(self, tr("Ripristina il file"), str(e))
            return
        self.aggiorna()
        self._esito.setText(tr("Ripristinato {destinazione}. Riavvia l'applicazione per ricaricarlo.",
                               destinazione=destinazione))

    def _aggiungi_esempio(self, v):
        try:
            analisi = ag.leggi(v.percorso)
            errori = ag.verifica(analisi)
        except (OSError, ValueError) as e:
            errori = [str(e)]
        if errori:
            QMessageBox.warning(self, tr("Aggiungi agli Esempi"),
                                tr("Il file non è un'analisi valida:\n\n")
                                + "\n".join(f"• {e}" for e in errori))
            return
        destinazione = os.path.join(ag.CARTELLA_ANALISI, v.nome)
        if os.path.exists(destinazione) and QMessageBox.question(
                self, tr("Aggiungi agli Esempi"),
                tr("C'è già un esempio {nome}: lo sostituisco?", nome=v.nome)
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            os.makedirs(ag.CARTELLA_ANALISI, exist_ok=True)
            shutil.copyfile(v.percorso, destinazione)
        except OSError as e:
            QMessageBox.warning(self, tr("Aggiungi agli Esempi"), str(e))
            return
        self._esito.setText(tr("{nome} è fra gli Esempi del wizard.", nome=v.nome))

    def _apri_chat(self, v):
        QApplication.clipboard().setText(_leggi_testo(v.percorso))
        nome = impostazioni.ia_chat()
        if nome == impostazioni.OLLAMA:
            self._esito.setText(tr("Testo copiato. Ollama non ha una pagina di chat: incollalo "
                                   "dove lo usi."))
            return
        QDesktopServices.openUrl(QUrl(impostazioni.chat_ia()[nome]))
        self._esito.setText(tr("Testo copiato: incollalo in {nome}.", nome=nome))

    def _copia(self):
        if self._anteprima.currentWidget() is self._immagine:
            QApplication.clipboard().setImage(self._originale.toImage())
            self._esito.setText(tr("Immagine copiata negli appunti."))
            return
        if self._anteprima.currentWidget() is self._griglia:
            g = self._griglia
            righe = ["\t".join(g.horizontalHeaderItem(c).text() for c in range(g.columnCount()))]
            righe += ["\t".join(g.item(r, c).text() if g.item(r, c) else ""
                                for c in range(g.columnCount())) for r in range(g.rowCount())]
            testo = "\n".join(righe)
        elif self._anteprima.currentWidget() is self._formattato:
            testo = _leggi_testo(self.voce.percorso)
        else:
            testo = self._testo.toPlainText()
        QApplication.clipboard().setText(testo)
        self._esito.setText(tr("Copiato negli appunti."))

    def _apri_esterno(self, percorso: str):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(percorso)):
            self._esito.setText(tr("Nessun programma per aprire {mostra}.", mostra=percorsi.mostra(percorso)))

    def _apri_cartella(self):
        v = self.voce
        if v is None:
            cartella = percorsi.cartella(self.chiave)
        elif v.tipo in file_salvati.TIPI_BACKUP:
            cartella = v.percorso
        else:
            cartella = os.path.dirname(v.percorso)
        if not os.path.isdir(cartella):
            self._esito.setText(tr("La cartella non c'è ancora: viene creata al primo salvataggio."))
            return
        self._apri_esterno(cartella)

    def _salva_copia(self):
        v = self.voce
        destinazione, _ = QFileDialog.getSaveFileName(
            self, tr("Salva una copia"), os.path.join(os.path.expanduser("~"), v.nome))
        if not destinazione or os.path.abspath(destinazione) == os.path.abspath(v.percorso):
            return
        try:
            shutil.copyfile(v.percorso, destinazione)
        except OSError as e:
            QMessageBox.warning(self, tr("Salva una copia"), str(e))
            return
        self._esito.setText(tr("Copia salvata in {destinazione}", destinazione=destinazione))

    def _cestina(self):
        v = self.voce
        avviso = (tr("\n\nÈ un backup: senza, non si potrà più annullare o ripristinare.")
                  if v.tipo.startswith("backup") else "")
        if QMessageBox.question(
                self, tr("Cestina"),
                tr("Sposto nel cestino {mostra}?{avviso}", mostra=percorsi.mostra(v.percorso), avviso=avviso),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        esito = QFile.moveToTrash(v.percorso)
        if not (esito[0] if isinstance(esito, tuple) else esito):
            QMessageBox.warning(self, tr("Cestina"), tr("Non riesco a spostarlo nel cestino: "
                                   "il file è rimasto dov'era."))
            return
        self.aggiorna()
        self._esito.setText(tr("{nome} spostato nel cestino.", nome=v.nome))

    def _percorsi(self):
        self._principale._apri_percorsi()
        self.aggiorna()
