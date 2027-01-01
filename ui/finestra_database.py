"""
ui/finestra_database.py
=======================
Strumenti → «Database Solitari»: l'elenco di Wikipedia con descrizione,
analisi e installazione a comando (la logica è in tools/database_giochi.py).

Estrazione e analisi girano in un processo separato: la finestra resta usabile
e «Ferma» non perde le analisi già finite. I comandi stanno in un pannello
raggruppati per argomento, a sinistra o a destra a scelta, e le operazioni in corso nella riga di stato
in basso. I messaggi compaiono nel pannello a destra, lo stesso della scheda del
gioco; la riga del gioco in analisi è
evidenziata e la tabella la segue.
"""
import json
import os
import re
import sqlite3
import time
import sys
from html import escape

from PyQt6.QtCore import QEvent, QMimeData, QProcess, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QDesktopServices, QDrag, QTextCursor
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkRequest
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                             QDialogButtonBox, QFileDialog, QFormLayout,
                             QFrame, QGroupBox, QScrollArea,
                             QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu,
                             QMenuBar, QMessageBox, QSizePolicy,
                             QProgressBar, QProgressDialog,
                             QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox, QSplitter, QTableWidget,
                             QTableWidgetItem, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from core import giochi_installati, impostazioni, percorsi
from core.lingua import data_ora, testi, tr
from tools import database_giochi as dbg
from ui.casella_non_applicabili import CasellaNonApplicabili, mostra as mostra_na
from ui import analisi_gioco as ag
from ui import finestra_info
from ui.barra_stato import BarraStato
from ui.icone import icona
from ui.palette import ACCENT, ACCENT2, ACCENT_TEXT, AMBER, BORDER, WARN, trasparente

#: riga con cui tools.database_giochi annuncia il gioco che sta per analizzare
INIZIO_ANALISI = re.compile(r"^(?:\[(\d+)/(\d+)\] )?(.+?): (?:analisi (?:di modificabilità )?in corso|(?:modifiability )?analysis running)")


TUTTE_LE_FONTI = testi("tutte le fonti")


def scegli_fonte(parent=None):
    """Chiede la pagina web da cui prendere l'elenco dei solitari."""
    predefinita = impostazioni.PREDEFINITE["fonte_giochi"]
    indirizzo, ok = QInputDialog.getText(
        parent, tr("Fonte dei giochi"),
        tr("Pagina web con l'elenco dei solitari, usata da «Aggiorna elenco».\n"
           "Lascia vuoto per tornare a Wikipedia.\n"
           "Con un sito diverso l'elenco lo legge Claude (consuma un po' del piano)."),
        QLineEdit.EchoMode.Normal, impostazioni.fonte_giochi())
    if not ok:
        return
    indirizzo = indirizzo.strip() or predefinita
    if not dbg.e_web(indirizzo):
        QMessageBox.warning(parent, tr("Fonte dei giochi"),
                            tr("L'indirizzo deve iniziare con http:// o https://."))
        return
    impostazioni.imposta("fonte_giochi", indirizzo)


def chiedi_chiave_gemini(parent=None):
    """Chiede la chiave dell'API di Gemini e il modello da usare."""
    dialogo = QDialog(parent)
    dialogo.setWindowTitle(tr("Chiave Gemini"))
    dialogo.resize(560, 200)
    lay = QVBoxLayout(dialogo)
    spiega = QLabel(
        tr("Crea una chiave gratuita su <a href='https://aistudio.google.com/apikey'>"
           "aistudio.google.com/apikey</a> e incollala qui. Resta solo su questo computer "
           "(file impostazioni.json).<br>Nel piano gratuito Google può usare ciò che invii per "
           "migliorare i suoi modelli."))
    spiega.setWordWrap(True)
    spiega.setOpenExternalLinks(True)
    lay.addWidget(spiega)
    modulo = QFormLayout()
    chiave = QLineEdit(str(impostazioni.valore("chiave_gemini")))
    chiave.setEchoMode(QLineEdit.EchoMode.Password)
    modello = QLineEdit(str(impostazioni.valore("modello_gemini")))
    modello.setToolTip(tr("gemini-flash-latest è il più capace del piano gratuito; "
                          "un modello «flash-lite» permette più richieste al giorno"))
    modulo.addRow(tr("Chiave:"), chiave)
    modulo.addRow(tr("Modello:"), modello)
    lay.addLayout(modulo)
    pulsanti = QDialogButtonBox()
    pulsanti.addButton(tr("Salva"), QDialogButtonBox.ButtonRole.AcceptRole)
    pulsanti.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
    pulsanti.accepted.connect(dialogo.accept)
    pulsanti.rejected.connect(dialogo.reject)
    lay.addWidget(pulsanti)
    if dialogo.exec() == QDialog.DialogCode.Accepted:
        impostazioni.imposta("chiave_gemini", chiave.text().strip())
        impostazioni.imposta("modello_gemini", modello.text().strip()
                             or impostazioni.PREDEFINITE["modello_gemini"])


def riempi_menu_auto(menu, finestra, dopo=None):
    """
    Voci di «Analisi automatica con» (menu Opzioni e finestra del database), rifatte
    a ogni apertura così la spunta segue sempre l'impostazione; `dopo()` a scelta fatta.
    """
    def scegli(valore):
        impostazioni.imposta("ia_automatica", valore)
        if valore == "gemini" and not impostazioni.chiave_gemini():
            chiedi_chiave_gemini(finestra)
        if dopo:
            dopo()

    def chiave():
        chiedi_chiave_gemini(finestra)
        if dopo:
            dopo()

    menu.clear()
    menu.setToolTipsVisible(True)
    for valore, testo, aiuto in (
            ("claude", tr("Claude Code (abbonamento)"), tr("Serve un abbonamento Claude")),
            ("gemini", tr("Gemini (API gratuita)"), tr("Serve una chiave gratuita di Google"))):
        azione = menu.addAction(testo)
        azione.setCheckable(True)
        azione.setChecked((valore == "gemini") == impostazioni.usa_gemini())
        azione.setToolTip(aiuto)
        azione.triggered.connect(lambda _, v=valore: scegli(v))
    menu.addSeparator()
    menu.addAction(tr("Chiave Gemini…")).triggered.connect(lambda _: chiave())


def chiedi_nuova_ia(finestra) -> bool:
    """Chiede nome e indirizzo di un'altra IA per la chat; True se è stata aggiunta."""
    dialogo = QDialog(finestra)
    dialogo.setWindowTitle(tr("Aggiungi un'IA per la chat"))
    modulo = QFormLayout(dialogo)
    nome, indirizzo = QLineEdit(), QLineEdit()
    nome.setPlaceholderText(tr("per esempio Z.ai"))
    indirizzo.setPlaceholderText(tr("per esempio https://chat.z.ai"))
    indirizzo.setMinimumWidth(320)
    modulo.addRow(tr("Nome"), nome)
    modulo.addRow(tr("Indirizzo della chat"), indirizzo)
    pulsanti = QDialogButtonBox()
    pulsanti.addButton(tr("Aggiungi"), QDialogButtonBox.ButtonRole.AcceptRole)
    pulsanti.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
    pulsanti.rejected.connect(dialogo.reject)
    modulo.addRow(pulsanti)

    def conferma():
        try:
            impostazioni.aggiungi_ia(nome.text(), indirizzo.text())
        except (ValueError, OSError) as e:
            QMessageBox.warning(dialogo, tr("Aggiungi un'IA"), str(e))
            return
        dialogo.accept()

    pulsanti.accepted.connect(conferma)
    return dialogo.exec() == QDialog.DialogCode.Accepted


def riempi_menu_chat(menu, finestra, dopo=None):
    """Voci di «IA per la chat», rifatte a ogni apertura come quelle qui sopra."""
    def scegli(nome):
        impostazioni.imposta("ia_chat", nome)
        if dopo:
            dopo()

    def aggiungi():
        if chiedi_nuova_ia(finestra) and dopo:
            dopo()

    def togli(nome):
        impostazioni.togli_ia(nome)
        if dopo:
            dopo()

    menu.clear()
    menu.setToolTipsVisible(True)
    for nome in impostazioni.chat_ia():
        azione = menu.addAction(nome.replace("&", "&&"))
        azione.setCheckable(True)
        azione.setChecked(nome == impostazioni.ia_chat())
        azione.setToolTip(tr("L'IA aperta da «Analizza via chat IA» nel database dei solitari"))
        azione.triggered.connect(lambda _, n=nome: scegli(n))
    menu.addSeparator()
    menu.addAction(tr("Aggiungi un'IA…")).triggered.connect(lambda _: aggiungi())
    sotto = menu.addMenu(tr("Togli un'IA aggiunta"))
    sotto.setEnabled(bool(impostazioni.ia_aggiunte()))
    for nome in impostazioni.ia_aggiunte():
        sotto.addAction(nome.replace("&", "&&")).triggered.connect(lambda _, n=nome: togli(n))


class DialogoModifica(QDialog):
    """Modifica a mano di un gioco del database; il nome non si cambia."""

    #: voci di «Fonte»
    COLLEGAMENTO, TESTO = testi(("Collegamento", "Testo scritto a mano"))

    def __init__(self, g: dict, parent=None):
        super().__init__(parent)
        self._g = g
        self.setWindowTitle(tr("Modifica — {nome}", nome=g['nome']))
        self.resize(720, 760)
        modulo = QFormLayout(self)

        self._tipo = QComboBox()
        for voce in (self.COLLEGAMENTO, self.TESTO):
            self._tipo.addItem(tr(voce), voce)
        manuale = g["pagina"].startswith("file:")
        self._link = QLineEdit("" if manuale else g["pagina"])
        self._link.setPlaceholderText(tr("https://… oppure il titolo di un articolo di Wikipedia"))
        self._testo = QPlainTextEdit(dbg.testo_manuale(g))
        self._testo.setPlaceholderText(tr("Scrivi o incolla qui le regole del gioco"))
        self._testo.setStyleSheet(f"QPlainTextEdit {{ border: 1px solid {BORDER}; }}")
        modulo.addRow(tr("Fonte"), self._tipo)
        modulo.addRow("", self._link)
        modulo.addRow("", self._testo)

        self._codificabile = QComboBox()
        for testo, valore in ((tr("non noto"), ""), (tr("sì"), "si"), (tr("no"), "no")):
            self._codificabile.addItem(testo, valore)
        self._codificabile.setCurrentIndex(max(self._codificabile.findData(g["codificabile"]), 0))
        self._esistente = QComboBox()
        self._esistente.setEditable(True)
        self._esistente.addItems([""] + [
            n for n in giochi_installati.elenco() if n.startswith(("D_", "S_"))])
        self._esistente.setCurrentText(g["esistente"])
        self._nota = QLineEdit(g["vedi"])
        self._nota.setPlaceholderText(tr("es. No regole; la coincidenza ha la precedenza"))
        self._da = QLineEdit(g["analizzato_da"])
        self._consumo = QLineEdit("" if g["%C"] is None else str(g["%C"]))
        self._consumo.setPlaceholderText(tr("vuoto = non misurato"))
        modulo.addRow(tr("Codificabile"), self._codificabile)
        modulo.addRow(tr("Coincide con"), self._esistente)
        modulo.addRow(tr("Nota in «Vedi»"), self._nota)
        modulo.addRow(tr("Analizzato da"), self._da)
        modulo.addRow("%C", self._consumo)

        def area(valore, altezza):
            w = QPlainTextEdit(valore)
            w.setMinimumHeight(altezza)
            w.setStyleSheet(f"QPlainTextEdit {{ border: 1px solid {BORDER}; }}")
            return w

        self._motivo = area(g["motivo"], 60)
        self._errore = area(g["errore"], 40)
        self._descrizione = area(g["descrizione"], 140)
        self._descrizione.setToolTip(tr("Cambia solo la scheda del database, non il file di analisi"))
        modulo.addRow(tr("Note"), self._motivo)
        modulo.addRow(tr("Errore"), self._errore)
        modulo.addRow(tr("Descrizione"), self._descrizione)

        pulsanti = QDialogButtonBox()
        pulsanti.addButton(tr("Salva"), QDialogButtonBox.ButtonRole.AcceptRole)
        pulsanti.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        pulsanti.accepted.connect(self._salva)
        pulsanti.rejected.connect(self.reject)
        modulo.addRow(pulsanti)

        self._tipo.currentIndexChanged.connect(lambda _: self._mostra_fonte())
        self._tipo.setCurrentIndex(int(manuale))
        self._mostra_fonte()

    def _mostra_fonte(self):
        tipo = self._tipo.currentData()
        self._link.setVisible(tipo == self.COLLEGAMENTO)
        self._testo.setVisible(tipo == self.TESTO)

    def _salva(self):
        consumo = self._consumo.text().strip()
        if consumo and not (consumo.isdecimal() and int(consumo) <= 100):
            QMessageBox.warning(self, tr("Modifica"), tr("%C è un numero intero da 0 a 100, o vuoto."))
            return
        manuale = self._tipo.currentData() == self.TESTO
        link, testo = self._link.text().strip(), self._testo.toPlainText().strip()
        campi = {"codificabile": self._codificabile.currentData(),
                 "esistente": self._esistente.currentText().strip(),
                 "vedi": self._nota.text().strip(),
                 "analizzato_da": self._da.text().strip(),
                 "%C": int(consumo) if consumo else None,
                 "motivo": self._motivo.toPlainText().strip(),
                 "errore": self._errore.toPlainText().strip(),
                 "descrizione": self._descrizione.toPlainText().strip()}
        try:
            dbg.modifica(self._g, campi, manuale, link, testo)
        except (RuntimeError, OSError, sqlite3.Error) as e:
            QMessageBox.warning(self, tr("Modifica"), str(e))
            return
        self.accept()


class DialogoRecupero(QDialog):
    """
    Lista di giochi da riportare nel database, a selezione multipla: quelli archiviati,
    oppure quelli di un backup (o già eliminati). Alla chiusura `riportati` dice quanti
    ne sono stati riportati.
    """
    ELIMINATI = testi("Giochi eliminati (senza backup)")

    def __init__(self, titolo: str, con_backup: bool, parent=None):
        super().__init__(parent)
        self.riportati = 0
        self._con_backup = con_backup
        self._elenco_giochi: list[dict] = []
        self.setWindowTitle(titolo)
        self.resize(560, 520)
        lay = QVBoxLayout(self)
        self._sorgente = QComboBox()
        self._presenti = QCheckBox(tr("Mostra anche i giochi già nel database "
                                      "(recuperarli sostituisce la loro scheda)"))
        if con_backup:
            lay.addWidget(QLabel(tr("Da dove recuperare:")))
            lay.addWidget(self._sorgente)
            self._sorgente.addItem(tr(self.ELIMINATI), "eliminati")
            for b in dbg.elenco_backup():
                self._sorgente.addItem(
                    tr("{quando} — {motivo} — "
                       "{giochi} giochi", quando=data_ora(b['quando'], secondi=True), motivo=tr(b['motivo'] or 'backup'), giochi=b['giochi']), b["percorso"])
            self._sorgente.currentIndexChanged.connect(self._carica)
            self._presenti.toggled.connect(self._carica)
            lay.addWidget(self._presenti)
        self._lista = QListWidget()
        self._lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._lista.itemSelectionChanged.connect(self._aggiorna)
        lay.addWidget(self._lista)
        self._conta = QLabel()
        lay.addWidget(self._conta)
        pulsanti = QDialogButtonBox()
        self._tutti = pulsanti.addButton(tr("Seleziona tutti"), QDialogButtonBox.ButtonRole.ActionRole)
        self._tutti.clicked.connect(self._lista.selectAll)
        self._azione = pulsanti.addButton(tr("Recupera i selezionati") if con_backup
                                          else tr("Riporta nel database"),
                                          QDialogButtonBox.ButtonRole.AcceptRole)
        pulsanti.addButton(tr("Chiudi"), QDialogButtonBox.ButtonRole.RejectRole)
        for b in pulsanti.buttons():
            b.setAutoDefault(False)
        pulsanti.accepted.connect(self._esegui)
        pulsanti.rejected.connect(self.reject)
        lay.addWidget(pulsanti)
        self._carica()

    @classmethod
    def archivio(cls, parent) -> int:
        d = cls(tr("Archivio"), False, parent)
        d.exec()
        return d.riportati

    @classmethod
    def recupero(cls, parent) -> int:
        d = cls(tr("Recupera giochi"), True, parent)
        d.exec()
        return d.riportati

    def _carica(self, *_):
        """Riempie la lista con i giochi della sorgente scelta."""
        self._lista.clear()
        presenti = {g["nome"] for g in dbg.tutti()}
        try:
            if not self._con_backup:
                self._elenco_giochi = dbg.archiviati()
            elif self._sorgente.currentData() == "eliminati":
                self._elenco_giochi = dbg.archiviati("eliminati")
            else:
                self._elenco_giochi = dbg.giochi_di_backup(self._sorgente.currentData())
        except (dbg.ErroreAnalisi, OSError, sqlite3.Error) as e:
            self._elenco_giochi = []
            self._conta.setText(str(e))
            return
        if self._con_backup and not self._presenti.isChecked():
            self._elenco_giochi = [g for g in self._elenco_giochi if g["nome"] not in presenti]
        for g in self._elenco_giochi:
            if "archiviato_il" in g:
                dettaglio = g["archiviato_il"].replace("T", " ")
            else:
                dettaglio = {"si": tr("codificabile"), "no": tr("non codificabile")}.get(
                    g["codificabile"], "")
            if g["nome"] in presenti:
                dettaglio = (dettaglio + tr(" — già nel database")).strip(" —")
            voce = QListWidgetItem(f"{g['nome']}    {dettaglio}".rstrip())
            voce.setData(Qt.ItemDataRole.UserRole, g["nome"])
            self._lista.addItem(voce)
        self._aggiorna()

    def _aggiorna(self):
        scelti = len(self._lista.selectedItems())
        self._azione.setEnabled(scelti > 0)
        self._tutti.setEnabled(self._lista.count() > 0)
        self._conta.setText(tr("{scelti} selezionati su {count}", scelti=scelti, count=self._lista.count())
                            if self._lista.count() else tr("Nessun gioco da mostrare."))

    def _esegui(self):
        nomi = [i.data(Qt.ItemDataRole.UserRole) for i in self._lista.selectedItems()]
        if not nomi:
            return
        presenti = {g["nome"] for g in dbg.tutti()}
        da_backup = self._con_backup and self._sorgente.currentData() != "eliminati"
        sostituiti = [n for n in nomi if n in presenti] if da_backup else []
        sovrascrivi = bool(sostituiti)
        if sostituiti and QMessageBox.question(
                self, tr("Recupera"), tr("{n_sostituiti} giochi sono già nel database: la loro "
                   "scheda sarà sostituita da quella del backup (prima se ne salva un altro). "
                   "Continuare?", n_sostituiti=len(sostituiti)), QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            if not self._con_backup:
                fatti, saltati = dbg.riporta(nomi)
            elif self._sorgente.currentData() == "eliminati":
                fatti, saltati = dbg.riporta(nomi, "eliminati")
            else:
                fatti, saltati = dbg.recupera(self._sorgente.currentData(), nomi, sovrascrivi)
        except (dbg.ErroreAnalisi, OSError, sqlite3.Error) as e:
            QMessageBox.warning(self, tr("Recupera"), str(e))
            return
        self.riportati += fatti
        if saltati:
            QMessageBox.information(self, tr("Recupera"), tr("Non riportati perché già nel database: ")
                                    + ", ".join(saltati))
        self._carica()


class FinestraDatabase(QDialog):
    #: nome del gioco installato, come il wizard
    gioco_installato = pyqtSignal(str)
    #: nome del file del gioco (senza .py) da giocare a mano: la finestra principale lo apre
    gioca_richiesto = pyqtSignal(str)

    def __init__(self, parent=None, barra=None):
        """`barra`: la riga di stato della finestra principale (ui/barra_stato.py)."""
        super().__init__(parent)
        # finestra normale (non di dialogo): voce propria nella barra delle applicazioni
        self.setWindowFlags(Qt.WindowType.Window)
        self._barra_stato = barra
        self.setWindowTitle(tr("Database Solitari"))
        self.resize(1100, 680)
        self._giochi = []
        self._processo = None
        #: messaggi dell'ultima operazione: (gioco a cui si riferiscono o '', riga)
        self._registro = []
        self._in_analisi = ""  # gioco che si sta analizzando ora
        self._ultimo = ""      # ultimo gioco analizzato
        self._resto = ""       # uscita del processo non ancora arrivata a fine riga

        radice = QVBoxLayout(self)
        self._riga_menu = self._crea_riga_menu()
        radice.addWidget(self._riga_menu)

        self._cerca = QLineEdit()
        self._cerca.setPlaceholderText(tr("Cerca per nome…"))
        self._cerca.textChanged.connect(self._riempi)
        self._filtro = QComboBox()
        for filtro in dbg.FILTRI:
            self._filtro.addItem(tr(filtro), filtro)
        self._filtro.currentTextChanged.connect(self._riempi)
        self._filtro_fonte = QComboBox()
        self._filtro_fonte.setToolTip(tr("Mostra solo i giochi con le regole di questa fonte"))
        self._filtro_fonte.addItem(tr(TUTTE_LE_FONTI))
        self._filtro_fonte.currentTextChanged.connect(self._riempi)
        self._conteggio = QLabel()

        orizzontale = self._orizzontale = QSplitter()
        self._tabella = QTableWidget(0, 6)
        self._tabella.setHorizontalHeaderLabels(
            [tr("Gioco"), tr("Stato"), "Cod.", tr("Analisi di"), tr("Fonte"), tr("Vedi")])
        self._tabella.horizontalHeaderItem(2).setToolTip(tr("Codificabile col wizard"))
        self._tabella.horizontalHeaderItem(3).setToolTip(tr("Chi ha analizzato il gioco"))
        # ogni colonna si adatta al testo più lungo; l'ultima prende lo spazio che avanza
        testata = self._tabella.horizontalHeader()
        testata.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        testata.setStretchLastSection(True)
        testata.setMinimumSectionSize(30)
        self._tabella.verticalHeader().setVisible(False)
        self._tabella.verticalHeader().setDefaultSectionSize(
            self._tabella.fontMetrics().height() + 8)  # righe basse
        # margini ridotti rispetto al foglio di stile comune
        self._tabella.setStyleSheet(
            "QTableWidget::item { padding: 1px 4px; } "
            "QHeaderView::section { padding: 4px; letter-spacing: 0px; }")
        self._tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tabella.itemSelectionChanged.connect(self._mostra)
        self._tabella.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tabella.customContextMenuRequested.connect(self._menu_contestuale)
        self._tabella.cellDoubleClicked.connect(lambda riga, _: self._modifica(
            self._tabella.item(riga, 0).text()))
        self._scheda = QTextBrowser()
        self._scheda.setOpenExternalLinks(True)
        self._comandi = self._pannello_comandi()
        # la scheda, con sotto la casella delle voci «non applicabile»
        self._lato_scheda = QWidget()
        lato = QVBoxLayout(self._lato_scheda)
        lato.setContentsMargins(0, 0, 0, 0)
        lato.addWidget(self._scheda)
        lato.addWidget(CasellaNonApplicabili(self._mostra))
        for w in (self._comandi, self._tabella, self._lato_scheda):
            orizzontale.addWidget(w)
        orizzontale.setStretchFactor(0, 0)  # allargando la finestra il pannello resta com'è
        orizzontale.setStretchFactor(1, 1)
        orizzontale.setStretchFactor(2, 1)
        self._posiziona_comandi()
        radice.addWidget(orizzontale, 1)  # la griglia prende tutta l'altezza che resta

        #: riga di stato delle operazioni in corso in questa finestra
        self._stato = BarraStato()
        radice.addWidget(self._stato)

        self._ricarica()

    def _pannello_comandi(self) -> QScrollArea:
        """Il pannello di sinistra: tutti i comandi della finestra, in riquadri per argomento."""
        contenuto = QWidget()
        contenuto.setStyleSheet("QPushButton { padding: 3px 6px; }")
        colonna = QVBoxLayout(contenuto)
        colonna.setContentsMargins(0, 0, 0, 0)
        colonna.setSpacing(4)

        def riquadro(titolo, *righe):
            """Riquadro con una riga per elemento; una tupla mette più elementi affiancati."""
            gruppo = QGroupBox(titolo)
            lay = QVBoxLayout(gruppo)
            lay.setContentsMargins(6, 4, 6, 6)
            lay.setSpacing(4)
            for elemento in righe:
                if isinstance(elemento, tuple):
                    riga = QHBoxLayout()
                    riga.addWidget(elemento[0], 1)
                    for w in elemento[1:]:
                        riga.addWidget(w)
                    lay.addLayout(riga)
                else:
                    lay.addWidget(elemento)
            colonna.addWidget(gruppo)

        def pulsante(etichetta, azione=None, aiuto=""):
            b = QPushButton(etichetta)
            b.setAutoDefault(False)  # Invio nella casella di ricerca non deve premerlo
            b.setToolTip(aiuto)
            if azione:
                b.clicked.connect(lambda _: azione())
            return b

        riquadro(tr("Elenco"), self._cerca, self._filtro, self._filtro_fonte, self._conteggio)

        self._btn_modifica = pulsante(
            tr("Modifica…"), self._modifica,
            tr("Cambia a mano la fonte e gli altri campi del gioco scelto (o doppio clic sulla riga)"))
        self._btn_elimina = pulsante(
            tr("Elimina…"), self._elimina, tr("Toglie dal database i giochi selezionati, dopo conferma"))
        self._btn_installa = pulsante(
            tr("Installa…"), self._installa,
            tr("Installa il gioco scelto; con più giochi selezionati installa quelli installabili e "
               "toglie quelli che non superano i controlli"))
        self._btn_archivia = pulsante(
            tr("Archivia…"), self._archivia,
            tr("Accantona i giochi selezionati: escono dall'elenco ma si riportano da «Archivio…»"))
        self._btn_modifica.setIcon(icona("matita"))
        self._btn_elimina.setIcon(icona("cestino"))
        riquadro(tr("Gioco selezionato"), self._btn_modifica, self._btn_installa,
                 self._btn_archivia, self._btn_elimina)

        self._btn_nuovo = pulsante(
            tr("Nuovo gioco con IA"), self._nuovo_gioco,
            tr("Dai il link delle regole di un solitario: Claude lo analizza, il risultato è "
               "controllato e salvato nel database"))
        self._btn_analizza = pulsante(tr("Analizza selezionati"), self._analizza_selezionati)
        self._btn_chat = pulsante(
            tr("Analizza via chat IA"), self._analizza_con_chat,
            tr("Analizza il gioco selezionato con la chat di claude.ai, anche con un account gratuito"))
        self._btn_cerca_regole = pulsante(
            tr("Cerca regole via chat IA"), self._cerca_regole,
            tr("L'IA scelta per la chat cerca in rete le regole del gioco selezionato e ne "
               "scrive l'analisi"))
        self._quanti = QSpinBox()
        self._quanti.setRange(1, 999)
        self._quanti.setValue(5)
        self._quanti.setMaximumWidth(64)
        self._quanti.setToolTip(tr("Quanti giochi analizzare con «Analizza i prossimi»"))
        self._btn_prossimi = pulsante(
            tr("Analizza i prossimi"),
            lambda: self._avvia(["analizza", "--prossimi", str(self._quanti.value())]))
        self._btn_ferma = pulsante(tr("Ferma"), self._ferma)
        riquadro(tr("Analisi"), self._btn_nuovo, self._btn_analizza, self._btn_chat,
                 self._btn_cerca_regole,
                 (self._btn_prossimi, self._quanti), self._btn_ferma)

        self._btn_wizard = pulsante(
            tr("Modifica Wizard"), self._modifica_wizard,
            tr("Per un gioco non codificabile: la prima volta analizza se il wizard si può "
               "modificare, poi esegue la modifica")
            + ("" if percorsi.in_sviluppo() else
               tr(".\nNon disponibile: questa copia del programma non si modifica")))
        self._btn_leggi = pulsante(
            tr("Analisi Wizard"), self._leggi_analisi,
            tr("Rilegge e copia il prompt e l'analisi salvati nel database"))
        riquadro(tr("Wizard"), self._btn_wizard, self._btn_leggi)

        colonna.addStretch()
        self._btn_lato = pulsante("", self._cambia_lato,
                                  tr("Sposta sull'altro lato della finestra"))
        colonna.addWidget(self._btn_lato)

        self._contenuto = contenuto
        area = QScrollArea()  # con la finestra bassa i comandi scorrono
        area.setWidget(contenuto)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setMinimumWidth(contenuto.sizeHint().width()
                             + area.verticalScrollBar().sizeHint().width())
        return area

    def _crea_riga_menu(self) -> QWidget:
        """
        La riga in alto: i menu File e Aiuto a sinistra, a destra le IA scelte per
        l'analisi e per la chat con il pulsante per cambiarle.
        """
        riga = QWidget()
        lay = QHBoxLayout(riga)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        barra = QMenuBar()
        barra.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        menu = barra.addMenu(tr("File"))
        self._az_estrai = menu.addAction(tr("Aggiorna elenco"), self._aggiorna_elenco)
        self._az_estrai.setToolTip(tr("Scarica i nomi dalla pagina scelta in Opzioni → Fonte dei "
                                      "giochi… (di norma Wikipedia)"))
        menu.addSeparator()
        self._az_archivio = menu.addAction(tr("Archivio…"), self._apri_archivio)
        self._az_archivio.setToolTip(tr("I giochi archiviati: si riportano nel database"))
        self._az_backup = menu.addAction(tr("Backup ora"), self._fai_backup)
        self._az_backup.setToolTip(tr("Salva una copia del database (se ne fa una anche prima "
                                      "di ogni eliminazione)"))
        self._az_recupera = menu.addAction(tr("Recupera…"), self._recupera)
        self._az_recupera.setToolTip(tr("Riporta nel database uno o più giochi di un backup o "
                                        "già eliminati"))
        menu.setToolTipsVisible(True)
        barra.addAction(tr("Aiuto"), lambda: finestra_info.mostra_database(self))
        lay.addWidget(barra)
        lay.addStretch()

        self._ia_scelta = QLabel()
        lay.addWidget(self._ia_scelta)
        btn_ia = QPushButton(tr("Cambia IA…"))
        btn_ia.setAutoDefault(False)
        btn_ia.setToolTip(tr("Le stesse scelte del menu Opzioni: chi fa le analisi automatiche "
                             "e quale chat si apre"))
        menu_ia = QMenu(self)
        sotto_auto = menu_ia.addMenu(tr("Analisi automatica con"))
        sotto_chat = menu_ia.addMenu(tr("IA per la chat"))
        sotto_auto.aboutToShow.connect(
            lambda: riempi_menu_auto(sotto_auto, self, self._mostra_ia))
        sotto_chat.aboutToShow.connect(lambda: riempi_menu_chat(sotto_chat, self, self._mostra_ia))
        btn_ia.setMenu(menu_ia)
        lay.addWidget(btn_ia)
        self._mostra_ia()
        return riga

    def _posiziona_comandi(self):
        """Mette il pannello dei comandi sul lato scelto e conserva le larghezze."""
        a_destra = bool(impostazioni.valore("comandi_db_a_destra"))
        divisore = self._orizzontale
        larghezze = {divisore.widget(i): w for i, w in enumerate(divisore.sizes())}
        divisore.insertWidget(2 if a_destra else 0, self._comandi)
        divisore.setCollapsible(divisore.indexOf(self._comandi), False)
        divisore.setSizes([larghezze[divisore.widget(i)] for i in range(divisore.count())])
        self._btn_lato.setText(tr("← Sposta a sinistra") if a_destra else tr("Sposta a destra →"))

    def _cambia_lato(self):
        try:
            impostazioni.imposta("comandi_db_a_destra",
                                 not impostazioni.valore("comandi_db_a_destra"))
        except OSError as e:
            QMessageBox.warning(self, tr("Sposta il pannello"), str(e))
            return
        self._posiziona_comandi()

    def showEvent(self, evento):
        super().showEvent(evento)
        self._mostra_ia()
        self.aggiorna_vista()  # la finestra chiusa resta in memoria: l'elenco può essere vecchio
        self._adatta_larghezza()

    def aggiorna_vista(self):
        """
        Rilegge il database e ridisegna l'elenco: un gioco può essere stato installato o
        disinstallato dal programma principale. Con un'analisi in corso non fa nulla.
        """
        if self._processo is None:
            self._ricarica()

    def changeEvent(self, evento):
        super().changeEvent(evento)
        # la scelta può essere cambiata dal menu Opzioni mentre la finestra era aperta
        if (evento.type() == QEvent.Type.ActivationChange and hasattr(self, "_ia_scelta")
                and self.isActiveWindow()):
            self._mostra_ia()
            self.aggiorna_vista()

    def _mostra_ia(self):
        """Etichetta con le IA scelte per l'analisi automatica e per la chat."""
        automatica = tr("Gemini") if impostazioni.usa_gemini() else tr("Claude Code")
        self._ia_scelta.setText(tr("Analisi: <b>{automatica}</b> · Chat: "
                                   "<b>{ia_chat}</b>", automatica=automatica, ia_chat=escape(impostazioni.ia_chat())))
        self._ia_scelta.setToolTip(tr("Analisi automatiche: {nome_ia_automatica}\n"
                                      "«Analizza via chat IA»: {ia_chat}",
                                      nome_ia_automatica=dbg.nome_ia_automatica(), ia_chat=impostazioni.ia_chat()))

    def _adatta_larghezza(self):
        """Finestra larga quanto serve: tutte le colonne intere, più pannello e scheda."""
        t = self._tabella
        testata = t.horizontalHeader()
        colonne = sum(max(t.sizeHintForColumn(i), testata.sectionSizeHint(i))
                      for i in range(t.columnCount()))
        serve = colonne + t.verticalScrollBar().sizeHint().width() + 2 * t.frameWidth() + 2
        scheda = 340  # larghezza minima comoda per la descrizione
        comandi = self._comandi.minimumWidth()
        divisore = self._orizzontale
        margini = self.layout().contentsMargins()
        extra = margini.left() + margini.right() + 2 * divisore.handleWidth()
        larghezza = comandi + serve + scheda + extra
        if self.screen() is not None:
            larghezza = min(larghezza, self.screen().availableGeometry().width())
        # altezza: tutto il pannello dei comandi, senza barra di scorrimento
        lay = self.layout()
        verticale = lay.contentsMargins().top() + lay.contentsMargins().bottom() + 3 * lay.spacing()
        altezza = (self._contenuto.sizeHint().height() + 2 * self._comandi.frameWidth()
                   + self._riga_menu.sizeHint().height() + self._stato.sizeHint().height()
                   + verticale + 4 + 3)  # 3 = riga di separazione
        if self.screen() is not None:
            altezza = min(altezza, self.screen().availableGeometry().height())
        self.resize(larghezza, max(self.height(), altezza))
        per = {self._comandi: comandi, t: serve,
               self._lato_scheda: max(scheda, larghezza - comandi - serve - extra)}
        divisore.setSizes([per[divisore.widget(i)] for i in range(divisore.count())])

    # ------------------------------------------------------------------
    # Elenco
    # ------------------------------------------------------------------

    def _ricarica(self):
        self._giochi = dbg.tutti()
        self._aggiorna_fonti()
        if not self._giochi and not self._registro:
            self._registro = [("", tr("Il database è vuoto: premi «Aggiorna elenco»."))]
        self._riempi()

    @staticmethod
    def _colore_riga(g: dict, stato: str) -> str:
        """Sfondo della riga: rosso = non codificabile, verde = installabile col wizard,
        giallo = da codificare (analisi ancora da fare); '' per gli altri."""
        if g["codificabile"] == "no":
            base = WARN
        elif stato == "analizzato" and g["codificabile"] == "si":
            base = ACCENT2
        elif stato in ("da analizzare", "errore"):
            base = AMBER
        else:
            return ""
        c = QColor(base)
        c.setAlphaF(0.28)
        return c.name(QColor.NameFormat.HexArgb)

    def _passa_fonte(self, g: dict) -> bool:
        scelta = self._filtro_fonte.currentText()
        return scelta == tr(TUTTE_LE_FONTI) or dbg.fonte(g) == scelta

    def _aggiorna_fonti(self):
        """Rifà l'elenco delle fonti presenti nel database, tenendo la scelta se esiste ancora."""
        scelta = self._filtro_fonte.currentText()
        fonti = sorted({dbg.fonte(g) for g in self._giochi}, key=str.lower)
        self._filtro_fonte.blockSignals(True)
        self._filtro_fonte.clear()
        self._filtro_fonte.addItems([tr(TUTTE_LE_FONTI)] + fonti)
        self._filtro_fonte.setCurrentText(scelta if scelta in fonti else tr(TUTTE_LE_FONTI))
        self._filtro_fonte.blockSignals(False)

    def _riempi(self):
        scelti = set(self._selezionati())
        testo = self._cerca.text().strip().lower()
        # il gioco in analisi resta in elenco anche se il filtro lo escluderebbe
        righe = [g for g in self._giochi
                 if g["nome"] == self._in_analisi
                 or (testo in g["nome"].lower()
                     and dbg.passa_filtro(g, self._filtro.currentData())
                     and self._passa_fonte(g))]
        t = self._tabella
        # con le colonne «adatta al contenuto» ogni setItem rimisura tutte le righe
        # (decine di secondi a finestra visibile): si adatta una volta sola a fine riempimento
        testata = t.horizontalHeader()
        testata.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        t.setUpdatesEnabled(False)
        t.blockSignals(True)
        t.clearSelection()
        t.setRowCount(len(righe))
        t.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for i, g in enumerate(righe):
            stato = dbg.stato(g)
            valori = [g["nome"], tr(stato),
                      {"si": tr("sì"), "no": tr("no")}.get(g["codificabile"], ""),
                      g["analizzato_da"],
                      dbg.fonte(g),
                      g["esistente"] or g["vedi"] or (g["alias_di"] if stato == "stessa pagina" else "")]
            sfondo = self._colore_riga(g, stato)
            for j, v in enumerate(valori):
                cella = QTableWidgetItem(v)
                if sfondo and g["nome"] != self._in_analisi:
                    cella.setBackground(QBrush(QColor(sfondo)))
                if g["nome"] == self._in_analisi:
                    cella.setBackground(QBrush(QColor(ACCENT)))
                    cella.setForeground(QBrush(QColor(ACCENT_TEXT)))
                    carattere = cella.font()
                    carattere.setBold(True)
                    cella.setFont(carattere)
                t.setItem(i, j, cella)
            if g["nome"] in scelti:
                t.selectRow(i)
        t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        t.blockSignals(False)
        t.setUpdatesEnabled(True)
        testata.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._conteggio.setText(tr("{n_righe} di {n_giochi}", n_righe=len(righe), n_giochi=len(self._giochi)))
        self._mostra()

    def _modulo_giocabile(self, g: dict) -> str:
        """Nome del file del gioco da giocare a mano: l'installato o quello coincidente ('' se non c'è)."""
        if g["esistente"]:
            return g["esistente"]
        return dbg.nome_modulo(g) if dbg.installato(g) else ""

    def _menu_contestuale(self, pos):
        """Clic destro su un gioco: i comandi che hanno senso per il suo stato."""
        riga = self._tabella.rowAt(pos.y())
        if riga < 0:
            return
        if not self._tabella.item(riga, 0).isSelected():
            self._tabella.clearSelection()
            self._tabella.selectRow(riga)
        self._abilita()
        nomi = self._selezionati()
        g = self._gioco_selezionato()
        menu = QMenu(self)
        menu.setToolTipsVisible(True)

        def voce(testo, pulsante, aiuto=""):
            az = menu.addAction(testo, pulsante.click)
            az.setEnabled(pulsante.isEnabled())
            az.setToolTip(aiuto or pulsante.toolTip())
            return az

        if g is not None:
            modulo = self._modulo_giocabile(g)
            if modulo:
                az = menu.addAction(tr("Gioca una partita…"), lambda: self.gioca_richiesto.emit(modulo))
                az.setToolTip(tr("Gioca a mano una partita con le regole di questo gioco"))
                az.setEnabled(self._processo is None)
                menu.setDefaultAction(az)
            stato = dbg.stato(g)
            if stato == "analizzato":
                voce(tr("Installa…"), self._btn_installa)
            elif stato in ("da analizzare", "errore"):
                voce(tr("Analizza"), self._btn_analizza)
                voce(tr("Analizza via chat IA"), self._btn_chat)
                voce(tr("Cerca regole via chat IA"), self._btn_cerca_regole)
            if stato in ("analizzato", "installato") and self._btn_wizard.isEnabled():
                voce(tr("Modifica Wizard"), self._btn_wizard)
            if self._btn_leggi.isEnabled():
                voce(tr("Analisi Wizard"), self._btn_leggi)
            if stato in ("analizzato", "installato"):
                voce(tr("Rianalizza via chat IA"), self._btn_chat)
            menu.addSeparator()
            voce(tr("Modifica…"), self._btn_modifica)
        elif len(nomi) > 1:
            if self._installabili_scelti():
                voce(tr("Installa i {n_installabili_scelti} installabili…",
                        n_installabili_scelti=len(self._installabili_scelti())), self._btn_installa)
            voce(tr("Analizza selezionati"), self._btn_analizza)
            menu.addSeparator()
        voce(tr("Archivia…"), self._btn_archivia)
        voce(tr("Elimina…"), self._btn_elimina)
        menu.exec(self._tabella.viewport().mapToGlobal(pos))

    def _selezionati(self) -> list[str]:
        righe = sorted({i.row() for i in self._tabella.selectedItems()})
        return [self._tabella.item(r, 0).text() for r in righe]

    def _gioco_selezionato(self) -> dict | None:
        nomi = self._selezionati()
        if len(nomi) != 1:
            return None
        return next((g for g in self._giochi if g["nome"] == nomi[0]), None)

    def _mostra(self):
        g = self._gioco_selezionato()
        self._abilita()
        if g is None:
            # nessun gioco scelto: tutti i messaggi, con l'ultimo in vista
            self._scheda.setHtml(self._html_registro([r for _, r in self._registro]))
            self._scheda.moveCursor(QTextCursor.MoveOperation.End)
            self._scheda.ensureCursorVisible()
            return
        url = dbg.link(g)
        parti = [f"<h2>{escape(g['nome'])}</h2>",
                 self._html_registro([r for n, r in self._registro if n in ("", g["nome"])]),
                 tr("<p><b>Fonte:</b> <a href='{url}'>Pagina con le regole"
                    "</a> ({fonte})</p>", url=escape(url, quote=True), fonte=escape(dbg.fonte(g))) if url
                 else tr("<p><b>Fonte:</b> testo scritto a mano (si legge e si cambia con "
                         "«Modifica…»).</p>")]
        for etichetta, chiave in ((tr("Coincide con"), "esistente"), (tr("File di analisi"), "file_analisi"),
                                  (tr("Note"), "motivo"), (tr("Errore"), "errore")):
            if g[chiave]:
                parti.append(f"<p><b>{etichetta}:</b> {escape(g[chiave])}</p>")
        if g["analizzato_da"]:
            parti.append(tr("<p><b>Analizzato da:</b> {analizzato_da}</p>", analizzato_da=escape(g['analizzato_da'])))
        if g["%C"] is not None:
            parti.append(tr("<p><b>%C:</b> l'analisi ha usato {c} punti di percentuale "
                            "del limite di 5 ore.</p>", c=g['%C']))
        if g["analisi_wizard"]:
            parti.append(tr("<p><b>Modifica del wizard:</b> analisi salvata il "
                            "{analisi_wizard_il} («Analisi Wizard»).</p>",
                            analisi_wizard_il=escape(g['analisi_wizard_il'][:10])))
        if g["descrizione"]:
            parti.append(ag.descrizione_html(g["descrizione"], mostra_na()))
        elif not g["esistente"]:
            parti.append(tr("<p><i>La descrizione arriva con l'analisi.</i></p>"))
        self._scheda.setHtml("".join(parti))

    @staticmethod
    def _html_registro(righe: list[str]) -> str:
        if not righe:
            return ""
        return f"<pre style='white-space: pre-wrap'>{escape(chr(10).join(righe))}</pre>"

    def _scrivi(self, testo: str, gioco: str = ""):
        """Sostituisce i messaggi del pannello con `testo`."""
        self._registro = [(gioco, riga) for riga in testo.splitlines()]
        self._mostra()

    def _riga_di(self, nome: str) -> int:
        for i in range(self._tabella.rowCount()):
            if self._tabella.item(i, 0).text() == nome:
                return i
        return -1

    def _porta_in_vista(self, nome: str):
        riga = self._riga_di(nome)
        if riga >= 0:
            self._tabella.scrollToItem(self._tabella.item(riga, 0),
                                       QAbstractItemView.ScrollHint.PositionAtCenter)

    def _abilita(self):
        libero = self._processo is None
        g = self._gioco_selezionato()
        self._btn_modifica.setEnabled(libero and g is not None)
        self._btn_elimina.setEnabled(libero and bool(self._selezionati()))
        self._btn_archivia.setEnabled(libero and bool(self._selezionati()))
        for az in (self._az_estrai, self._az_archivio, self._az_backup, self._az_recupera):
            az.setEnabled(libero)  # un'analisi in corso scrive nel database
        self._btn_nuovo.setEnabled(libero)
        self._btn_chat.setEnabled(libero and g is not None and not g["esistente"])
        self._btn_cerca_regole.setEnabled(self._btn_chat.isEnabled())
        self._btn_prossimi.setEnabled(libero and bool(self._giochi))
        self._btn_analizza.setEnabled(libero and bool(self._selezionati()))
        self._btn_ferma.setEnabled(not libero)
        self._btn_installa.setEnabled(libero and (
            (g is not None and dbg.stato(g) == "analizzato")
            or (g is None and bool(self._installabili_scelti()))))
        # modifica il codice del programma: solo dalla cartella di sviluppo
        self._btn_wizard.setEnabled(libero and g is not None and percorsi.in_sviluppo()
                                    and dbg.serve_modifica_wizard(g))
        self._btn_leggi.setEnabled(g is not None and bool(
            g["prompt_wizard"] or g["analisi_wizard"] or dbg.serve_modifica_wizard(g)))

    # ------------------------------------------------------------------
    # Comandi
    # ------------------------------------------------------------------

    def _elimina(self):
        """Toglie dal database i giochi selezionati, dopo conferma."""
        nomi = self._selezionati()
        if not nomi or self._processo is not None:
            return
        elenco = "\n".join(f"• {n}" for n in nomi[:10])
        if len(nomi) > 10:
            elenco += tr("\n… e altri {n_nomi}", n_nomi=len(nomi) - 10)
        quanti = tr("questo gioco") if len(nomi) == 1 else tr("questi {n_nomi} giochi", n_nomi=len(nomi))
        si, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        if QMessageBox.question(
                self, tr("Elimina dal database"),
                tr("Eliminare dal database {quanti}?\n\n{elenco}\n\nI file di analisi e i giochi "
                   "installati restano; «Aggiorna elenco» non li rimetterà. Prima si salva un "
                   "backup: i giochi si recuperano da «Recupera…». Per accantonarli senza "
                   "eliminarli usa «Archivia…».", quanti=quanti, elenco=elenco), si | no, no) != si:
            return
        try:
            tolti = dbg.elimina(nomi)
        except (OSError, sqlite3.Error) as e:
            QMessageBox.warning(self, tr("Elimina"), str(e))
            return
        self._tabella.clearSelection()
        self._ricarica()
        self._scrivi(tr("Eliminato 1 gioco dal database.") if tolti == 1
                     else tr("Eliminati {tolti} giochi dal database.", tolti=tolti))

    def _archivia(self):
        """Accantona i giochi selezionati: escono dall'elenco, si riportano dall'archivio."""
        nomi = self._selezionati()
        if not nomi or self._processo is not None:
            return
        try:
            fatti = dbg.archivia(nomi)
        except (OSError, sqlite3.Error) as e:
            QMessageBox.warning(self, tr("Archivia"), str(e))
            return
        self._tabella.clearSelection()
        self._ricarica()
        self._scrivi(tr("Archiviato 1 gioco.") if fatti == 1 else tr("Archiviati {fatti} giochi.", fatti=fatti))

    def _apri_archivio(self):
        riportati = DialogoRecupero.archivio(self)
        if riportati:
            self._ricarica()
            self._scrivi(tr("Riportato dall'archivio 1 gioco.") if riportati == 1
                         else tr("Riportati dall'archivio {riportati} giochi.", riportati=riportati))

    def _fai_backup(self):
        try:
            percorso = dbg.backup("manuale")
        except (dbg.ErroreAnalisi, OSError, sqlite3.Error) as e:
            QMessageBox.warning(self, tr("Backup"), str(e))
            return
        self._scrivi(tr("Backup salvato: {percorso}", percorso=percorso))

    def _recupera(self):
        recuperati = DialogoRecupero.recupero(self)
        if recuperati:
            self._ricarica()
            self._scrivi(tr("Recuperato 1 gioco.") if recuperati == 1
                         else tr("Recuperati {recuperati} giochi.", recuperati=recuperati))

    def _modifica(self, nome: str = ""):
        """Modifica a mano del gioco indicato, o di quello selezionato."""
        if self._processo is not None:
            return  # un'analisi in corso scriverebbe sopra le modifiche
        g = (next((x for x in self._giochi if x["nome"] == nome), None) if nome
             else self._gioco_selezionato())
        if g is None or DialogoModifica(g, self).exec() != QDialog.DialogCode.Accepted:
            return
        self._ricarica()
        riga = self._riga_di(g["nome"])
        if riga >= 0:
            self._tabella.clearSelection()
            self._tabella.selectRow(riga)
            self._porta_in_vista(g["nome"])

    def _aggiorna_elenco(self):
        fonte = impostazioni.fonte_giochi()
        if fonte == impostazioni.PREDEFINITE["fonte_giochi"]:
            si, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
            if QMessageBox.question(
                    self, tr("Aggiorna elenco"),
                    tr("Scarico da Wikipedia l'elenco dei solitari e aggiorno il database?"),
                    si | no, no) == si:
                self._avvia(["estrai"])
            return
        domanda = QMessageBox(
            QMessageBox.Icon.Question, tr("Aggiorna elenco"),
            tr("La fonte scelta è:\n{fonte}\n\nL'elenco lo legge Claude. Come?", fonte=fonte), parent=self)
        automatico = domanda.addButton(
            tr("Gemini (automatico)") if impostazioni.usa_gemini()
            else tr("Claude Code"), QMessageBox.ButtonRole.AcceptRole)
        chat = domanda.addButton(tr("Chat (anche gratuita)"), QMessageBox.ButtonRole.AcceptRole)
        domanda.addButton(tr("Annulla"), QMessageBox.ButtonRole.RejectRole)
        domanda.exec()
        if domanda.clickedButton() is automatico:
            self._avvia(["estrai"])
        elif domanda.clickedButton() is chat:
            self._elenco_con_chat(fonte)

    def _elenco_con_chat(self, fonte: str):
        preparata = self._con_attesa(tr("Aggiorna elenco"), lambda: dbg.richiesta_elenco(fonte))
        if preparata is None:
            return
        richiesta, voci = preparata

        def importa(risposta, ia):
            c = dbg.importa_elenco(voci, risposta)
            return tr("{nuovi} giochi nuovi; {totale} nel database.", nuovi=c['nuovi'], totale=c['totale'])

        dialogo = DialogoChat(tr("Aggiorna elenco"), richiesta, importa, self)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self._scrivi(dialogo.esito)
            self._ricarica()

    def _con_attesa(self, titolo: str, lavoro):
        """Esegue `lavoro` col cursore di attesa; se non riesce avvisa e restituisce None."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            return lavoro()
        except (RuntimeError, OSError, ValueError) as e:
            errore = str(e)
        finally:
            QApplication.restoreOverrideCursor()
        QMessageBox.warning(self, titolo, errore)
        return None

    def _analizza_con_chat(self):
        g = self._gioco_selezionato()
        if g is not None:
            self._chat_per(g["nome"])

    def _chat_per(self, nome: str):
        """Analisi di un gioco fatta a mano nella chat: richiesta da copiare, risposta da incollare."""
        g = dbg.trova(nome)
        richiesta = self._con_attesa(tr("Analizza via chat IA"), lambda: dbg.componi_richiesta(g))
        if richiesta is None:
            return
        self._chiedi_in_chat(nome, DialogoChat(
            tr("Analizza via chat IA — {nome}", nome=nome), richiesta,
            lambda risposta, ia: dbg.registra_risposta(g, dbg.estrai_json(risposta), ia), self))

    def _cerca_regole(self):
        """La chat cerca in rete le regole del gioco scelto e ne scrive l'analisi."""
        g = self._gioco_selezionato()
        if g is None:
            return
        titolo = tr("Cerca regole via chat IA")
        if impostazioni.ia_chat() == impostazioni.OLLAMA:
            QMessageBox.information(self, titolo, tr("Ollama non cerca in rete: scegli un'altra "
                                       "IA con «Cambia IA…» → «IA per la chat»."))
            return
        nome = g["nome"]
        if g["file_analisi"] and QMessageBox.question(
                self, titolo, tr("«{nome}» ha già un'analisi: se la chat trova le regole, "
                   "importando la risposta viene sostituita.\n\nContinuare?", nome=nome),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self._chiedi_in_chat(nome, DialogoChat(
            tr("Cerca regole via chat IA — {nome}", nome=nome),
            dbg.componi_ricerca(g),
            lambda risposta, ia: dbg.registra_ricerca(g, risposta, ia), self,
            nota=tr("Nella chat deve essere attiva la ricerca in rete.")))

    def _chiedi_in_chat(self, nome: str, dialogo):
        """Mostra la finestra della chat per un gioco e, se la risposta è importata, lo aggiorna."""
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self._ricarica()
            riga = self._riga_di(nome)
            if riga >= 0:
                self._tabella.clearSelection()
                self._tabella.selectRow(riga)
                self._porta_in_vista(nome)
            self._scrivi(f"{nome}: {dialogo.esito}", nome)

    def _nuovo_gioco(self):
        """La procedura di «Aiuto → Analizza un nuovo gioco con l'IA», in automatico."""
        dialogo = DialogoNuovoGioco(self)
        while dialogo.exec() == QDialog.DialogCode.Accepted:
            try:
                nome = dbg.aggiungi_gioco(*dialogo.dati())
            except (dbg.ErroreAnalisi, OSError) as e:
                QMessageBox.warning(self, tr("Nuovo gioco"), str(e))
                continue  # la finestra si riapre con quello che era stato scritto
            self._cerca.clear()
            self._filtro.setCurrentText("tutti")
            self._filtro_fonte.setCurrentText(tr(TUTTE_LE_FONTI))
            self._ricarica()
            if dialogo.con_chat:
                self._chat_per(nome)
            else:
                self._avvia(["analizza", "--", nome])
            return

    def _analizza_selezionati(self):
        nomi = self._selezionati()
        rifai = []
        fatti = [g["nome"] for g in self._giochi if g["nome"] in nomi
                 and g["file_analisi"] and not g["esistente"]]
        if fatti and QMessageBox.question(
                self, tr("Analizza"), tr("{n_fatti} giochi sono già analizzati. Li rifaccio?", n_fatti=len(fatti))
        ) == QMessageBox.StandardButton.Yes:
            rifai = ["--rifai"]
        self._avvia(["analizza", *rifai, "--", *nomi])

    def _avvia(self, argomenti: list[str]):
        if self._processo is not None:
            return
        self._registro = []
        self._in_analisi = self._ultimo = self._resto = ""
        self._tabella.clearSelection()
        p = QProcess(self)
        p.setWorkingDirectory(dbg.ROOT)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        p.readyReadStandardOutput.connect(self._leggi_uscita)
        p.finished.connect(self._finito)
        self._processo = p
        p.start(sys.executable, ["-u", "-m", "tools.database_giochi", *argomenti])
        self._notifica(tr("Database Solitari: operazione in corso…"))
        self._abilita()

    def _notifica(self, testo: str, fatte: int | None = None, totali: int | None = None):
        """Operazione in corso: nella riga di stato qui e in quella della finestra principale."""
        self._stato.attivita("database", testo, fatte, totali)  # «Ferma» è nel pannello
        if self._barra_stato is not None:
            self._barra_stato.attivita("database", testo, fatte, totali, ferma=self._ferma)

    def _leggi_uscita(self):
        self._resto += bytes(self._processo.readAllStandardOutput()).decode("utf-8", "replace")
        *righe, self._resto = self._resto.split("\n")
        self._aggiungi(righe)

    def _aggiungi(self, righe: list[str]):
        """Accoda le righe del processo e sposta l'evidenziazione sul gioco annunciato."""
        nuovo = ""
        fatte = totali = None
        for riga in righe:
            inizio = INIZIO_ANALISI.match(riga)
            if inizio:
                numero, totale, nome = inizio.groups()
                nuovo = self._in_analisi = self._ultimo = nome
                if totale and int(totale) > 1:  # con un gioco solo la barra scorre
                    fatte, totali = int(numero) - 1, int(totale)
            self._registro.append((self._ultimo, riga))
        if nuovo:
            self._tabella.clearSelection()  # la selezione coprirebbe l'evidenziazione
            self._notifica(tr("Database Solitari: analisi di {nuovo} in corso…", nuovo=nuovo), fatte, totali)
        self._ricarica()
        if nuovo:
            self._porta_in_vista(nuovo)

    def _finito(self):
        if self._resto:
            self._aggiungi([self._resto])
            self._resto = ""
        self._processo = None
        self._in_analisi = ""
        for barra in (self._stato, self._barra_stato):
            if barra is not None:
                barra.fine("database", tr("Database Solitari: operazione terminata."))
        self._ricarica()
        # a lavoro finito mostra il risultato dell'ultimo gioco analizzato
        riga = self._riga_di(self._ultimo)
        if riga >= 0 and not self._selezionati():
            self._tabella.selectRow(riga)
            self._porta_in_vista(self._ultimo)

    def _ferma(self):
        if self._processo is not None:
            self._registro.append((self._ultimo, tr("Fermato: le analisi finite sono salvate.")))
            self._processo.kill()

    def _modifica_wizard(self):
        """La prima volta fa l'analisi; se c'è già, esegue la modifica."""
        g = self._gioco_selezionato()
        if g is None:
            return
        try:
            nome_assistente = dbg.assistente()
        except dbg.ErroreClaude as e:
            QMessageBox.warning(
                self, tr("Modifica Wizard"),
                tr("Nessun assistente IA disponibile.\n\n{errore}\n\nPuoi comunque leggere e copiare "
                   "il prompt (e l'analisi, se c'è) e darli a un assistente a mano.", errore=e))
            self._leggi_analisi()
            return
        if not dbg.ha_analisi_wizard(g):
            if QMessageBox.question(
                    self, tr("Modifica Wizard"),
                    tr("Per {nome} manca l'analisi di modificabilità.\n\n"
                       "Userò: {nome_assistente}\n\nLegge il progetto senza cambiare nulla, "
                       "impiega qualche minuto e consuma i limiti del piano. La eseguo?",
                       nome=g['nome'], nome_assistente=nome_assistente)
            ) == QMessageBox.StandardButton.Yes:
                self._avvia(["analizza-wizard", "--", g["nome"]])
            return
        if QMessageBox.question(
                self, tr("Modifica Wizard"),
                tr("L'analisi di {nome} c'è già: non la rifaccio.\n\n"
                   "Userò: {nome_assistente}\n\nSi apre un terminale; ogni cambiamento ai file ti "
                   "viene chiesto prima. Eseguo la modifica del wizard?",
                   nome=g['nome'], nome_assistente=nome_assistente)
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            dbg.apri_claude_modifica(g)
        except (RuntimeError, OSError) as e:
            QMessageBox.warning(self, tr("Modifica Wizard"), str(e))
            return
        self._scrivi(tr("Claude Code si apre in un terminale. Quando ha finito, riavvia "
                        "l'applicazione."), g["nome"])

    def _leggi_analisi(self):
        g = self._gioco_selezionato()
        if g is None:
            return
        try:
            FinestraAnalisiWizard(g, self).exec()
        except (RuntimeError, OSError, ValueError) as e:
            QMessageBox.warning(self, tr("Analisi Wizard"), str(e))

    def _installabili_scelti(self) -> list[str]:
        """Nomi dei giochi selezionati che si possono installare."""
        scelti = set(self._selezionati())
        return [g["nome"] for g in self._giochi if g["nome"] in scelti and dbg.installabile(g)]

    def _installa_piu(self, nomi: list[str]):
        """
        Installa più giochi di seguito. Ogni gioco è installato e controllato: se non supera
        i controlli viene tolto, resta installabile e finisce nel rapporto.
        """
        scelti = set(self._selezionati())
        saltati = [g["nome"] for g in self._giochi
                   if g["nome"] in scelti and g["nome"] not in nomi]
        testo = tr("Installo {n_nomi} giochi nel progetto?\n\n", n_nomi=len(nomi)) + \
                "\n".join(f"• {n}" for n in nomi[:10]) + \
                (tr("\n… e altri {n_nomi}", n_nomi=len(nomi) - 10) if len(nomi) > 10 else "")
        testo += (tr("\n\nOgni gioco è controllato dopo l'installazione: quelli che non superano i "
                     "controlli vengono tolti e restano installabili."))
        if saltati:
            testo += (tr("\n\n{n_saltati} giochi selezionati non si installano da qui (non "
                         "analizzati, già installati o non codificabili): per un non codificabile "
                         "scegli il gioco da solo e usa «Installa…».", n_saltati=len(saltati)))
        si, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        if QMessageBox.question(self, tr("Installa"), testo, si | no, no) != si:
            return
        riga = []
        avanzamento = QProgressDialog("", tr("Ferma"), 0, len(nomi), self)
        avanzamento.setWindowTitle(tr("Installazione dei giochi"))
        avanzamento.setWindowModality(Qt.WindowModality.WindowModal)
        avanzamento.setMinimumDuration(0)
        avanzamento.setAutoClose(False)
        avanzamento.setAutoReset(False)
        avanzamento.setMinimumWidth(380)
        barra = avanzamento.findChild(QProgressBar)
        if barra is not None:  # senza altezza minima la percentuale resta tagliata
            barra.setMinimumHeight(max(22, barra.fontMetrics().height() + 8))
        risultati = {"installato": [], "non superato": [], "non installato": []}
        dettagli = []
        for i, nome in enumerate(nomi):
            avanzamento.setValue(i)
            avanzamento.setLabelText(tr("{nome}\n({i} di {n_nomi})", nome=nome, i=i + 1, n_nomi=len(nomi)))
            QApplication.processEvents()
            if avanzamento.wasCanceled():
                break
            esito, gioco, rapporto = dbg.installa_verificato(nome)
            risultati[esito].append(nome)
            if gioco is not None:
                self.gioco_installato.emit(gioco["nome"])
            elif esito != "installato":
                dettagli.append(f"{nome}: {rapporto}")
        avanzamento.close()
        fermati = len(nomi) - sum(len(v) for v in risultati.values())
        riga.append(tr("Installati {n_installato} giochi su {n_nomi}.",
                       n_installato=len(risultati['installato']), n_nomi=len(nomi)))
        if risultati["non superato"]:
            riga.append(tr("NON superano i controlli (tolti, restano installabili): ")
                        + ", ".join(risultati["non superato"]) + ".")
        if risultati["non installato"]:
            riga.append(tr("Non installati: ") + ", ".join(risultati["non installato"]) + ".")
        if fermati:
            riga.append(tr("Fermato: {fermati} giochi non provati.", fermati=fermati))
        self._scrivi("\n".join(riga + [""] + dettagli))
        self._ricarica()
        if risultati["non superato"] or risultati["non installato"]:
            QMessageBox.warning(
                self, tr("Installazione"),
                "\n".join(riga) + tr("\n\nIl dettaglio è nel pannello del database."))

    def _installa(self):
        nomi = self._installabili_scelti()
        if len(self._selezionati()) > 1 and nomi:
            self._installa_piu(nomi)
            return
        g = self._gioco_selezionato()
        if g is None:
            return
        forza = g["codificabile"] != "si"
        if forza and QMessageBox.question(
                self, tr("Installa"),
                tr("{nome} non risulta codificabile col wizard:\n\n{motivo}\n\n"
                   "Il gioco installato potrebbe non rispettare le regole. Continuo?",
                   nome=g['nome'], motivo=g['motivo'])
        ) != QMessageBox.StandardButton.Yes:
            return
        if not forza and QMessageBox.question(
                self, tr("Installa"), tr("Installo {nome_modulo} nel progetto?", nome_modulo=dbg.nome_modulo(g))
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            gioco, rapporto = dbg.installa(g["nome"], forza)
        except (RuntimeError, OSError, ValueError) as e:
            QMessageBox.warning(self, tr("Installazione non riuscita"), str(e))
            return
        self.gioco_installato.emit(gioco["nome"])
        self._scrivi(rapporto, g["nome"])
        self._ricarica()

    def closeEvent(self, evento):
        self._ferma()
        super().closeEvent(evento)

    def reject(self):
        self._ferma()
        super().reject()



class DialogoNuovoGioco(QDialog):
    """Nome e regole di un solitario da far analizzare a Claude."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Nuovo gioco con IA"))
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        automatica = (tr("«Analizza» usa Gemini con la tua chiave.") if impostazioni.usa_gemini()
                      else tr("«Analizza» usa Claude Code e consuma un po' del piano "
                              "(circa l'1% del limite di 5 ore)."))
        spiega = QLabel(tr("L'IA legge le regole e scrive l'analisi; il programma la controlla, "
                           "prova il gioco e la salva nel database. Poi, se vuoi, lo installi con "
                           "«Installa…».\n{automatica} «Con la chat» funziona anche con un "
                           "account gratuito: copi la richiesta e incolli la risposta.", automatica=automatica))
        spiega.setWordWrap(True)
        lay.addWidget(spiega)
        modulo = QFormLayout()
        self._nome = QLineEdit()
        self._link = QLineEdit()
        self._link.setPlaceholderText(tr("https://…"))
        modulo.addRow(tr("Nome del gioco:"), self._nome)
        modulo.addRow(tr("Link delle regole:"), self._link)
        lay.addLayout(modulo)
        lay.addWidget(QLabel(tr("Se il sito non si apre, incolla qui il testo delle regole:")))
        self._testo = QPlainTextEdit()
        self._testo.setPlaceholderText(tr("Testo delle regole (facoltativo)"))
        self._testo.setStyleSheet(f"QPlainTextEdit {{ border: 1px solid {BORDER}; }}")
        lay.addWidget(self._testo)
        #: True se è stato scelto di passare dalla chat invece che da Claude Code
        self.con_chat = False
        pulsanti = QDialogButtonBox()
        analizza = pulsanti.addButton(tr("Analizza"), QDialogButtonBox.ButtonRole.ActionRole)
        analizza.clicked.connect(lambda: self._scegli(False))
        chat = pulsanti.addButton(tr("Con la chat…"), QDialogButtonBox.ButtonRole.ActionRole)
        chat.clicked.connect(lambda: self._scegli(True))
        pulsanti.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        pulsanti.rejected.connect(self.reject)
        lay.addWidget(pulsanti)

    def _scegli(self, con_chat: bool):
        self.con_chat = con_chat
        self.accept()

    def dati(self) -> tuple[str, str, str]:
        """(nome, link, testo incollato)."""
        return self._nome.text(), self._link.text(), self._testo.toPlainText()


class FileDaTrascinare(QLabel):
    """Riquadro che si trascina col mouse nella chat del browser: lì diventa un allegato."""

    def __init__(self, percorso: str, parent=None):
        super().__init__(parent)
        self.percorso = percorso
        self.setText(tr("⠿  {basename}  —  trascinami nella chat", basename=os.path.basename(percorso)))
        self.setToolTip(percorso)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setStyleSheet(f"QLabel {{ border: 2px dashed {ACCENT}; border-radius: 6px; "
                           f"padding: 12px; background: {trasparente(ACCENT, 0.12)}; "
                           "font-weight: bold; }")

    def dati(self) -> QMimeData:
        """Quello che si trascina: il file, non il suo testo."""
        dati = QMimeData()
        dati.setUrls([QUrl.fromLocalFile(self.percorso)])
        return dati

    def mousePressEvent(self, evento):
        if evento.button() == Qt.MouseButton.LeftButton:
            trascina = QDrag(self)
            trascina.setMimeData(self.dati())
            trascina.exec(Qt.DropAction.CopyAction)


class DialogoChat(QDialog):
    """
    Una richiesta fatta a mano nella chat dell'IA scelta in Opzioni → IA per la chat
    (di norma claude.ai; va bene il piano gratuito): la richiesta, lunga, si allega come
    file e accanto si scrive una frase breve; la risposta si incolla qui e
    `importa(risposta, ia)` la registra. La finestra si chiude solo se l'importazione
    riesce; il suo messaggio è in `esito`.

    Con Ollama non c'è niente da copiare: si sceglie un modello installato, la finestra
    gli manda la richiesta e mette qui la risposta.
    """

    #: quello che si scrive nella chat accanto al file allegato
    FRASE = ("Esegui la richiesta scritta nel file allegato e rispondi con il solo oggetto "
             "JSON che chiede.")

    def __init__(self, titolo: str, richiesta: str, importa, parent=None, nota: str = ""):
        super().__init__(parent)
        self._richiesta, self._importa = richiesta, importa
        self._ia = impostazioni.ia_chat()
        locale = self._ia == impostazioni.OLLAMA
        nome_ia = tr("Ollama") if locale else self._ia
        self.esito = ""
        self._occupata = False  # True mentre si controlla la risposta
        self._tentativi = 0
        self.setWindowTitle(titolo)
        self.resize(660, 520)
        lay = QVBoxLayout(self)
        passi = QLabel(
            tr("1. Scegli il modello installato su questo computer.\n"
               "2. Premi «Chiedi a Ollama» e aspetta: può volerci parecchio.\n"
               "3. La risposta compare qui sotto.\n"
               "4. Premi «Importa la risposta».")
            if locale else
            tr("1. Premi «Apri {ia}».\n"
               "2. Trascina il riquadro qui sotto nella chat: il file si allega.\n"
               "3. Premi «Copia la frase», incollala nella chat e invia.\n"
               "4. Copia tutta la risposta, incollala in fondo e premi «Importa la risposta».", ia=self._ia))
        if nota:
            passi.setText(f"{passi.text()}\n{nota}")
        passi.setWordWrap(True)
        lay.addWidget(passi)
        riga = QHBoxLayout()

        def pulsante(etichetta, azione):
            b = QPushButton(etichetta)
            b.setAutoDefault(False)
            b.clicked.connect(azione)
            riga.addWidget(b)
            return b

        if locale:
            pulsante(tr("Copia la richiesta"), self._copia)
            pulsante(tr("Salva in un file…"), self._salva)
            self._modelli = QComboBox()
            self._modelli.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
            riga.addWidget(self._modelli)
            self._chiedi = pulsante(tr("Chiedi a Ollama"), self._chiedi_ollama)
        else:
            self._file = FileDaTrascinare(self._scrivi_file(titolo))
            lay.addWidget(self._file)
            pulsante(tr("Apri {ia}", ia=self._ia), self._apri)
            pulsante(tr("Copia la frase"), self._copia_frase)
            pulsante(tr("Apri la cartella"), self._apri_cartella).setToolTip(
                tr("Se trascinare non funziona, allega il file dalla chat prendendolo da qui"))
            pulsante(tr("Copia tutto il testo"), self._copia).setToolTip(
                tr("Da incollare al posto del file: con alcune chat risulta troppo lungo"))
        riga.addStretch()
        lay.addLayout(riga)
        self._risposta = QPlainTextEdit()
        self._risposta.setPlaceholderText(tr("Qui la risposta di {nome_ia}", nome_ia=nome_ia) if locale
                                          else tr("Incolla qui la risposta di {nome_ia}", nome_ia=nome_ia))
        self._risposta.setStyleSheet(f"QPlainTextEdit {{ border: 1px solid {BORDER}; }}")
        lay.addWidget(self._risposta)
        self._messaggio = QLabel()
        self._messaggio.setWordWrap(True)
        self._messaggio.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self._messaggio)
        self._avanzamento = QProgressBar()
        self._avanzamento.setRange(0, 0)  # senza percentuale: la barra scorre
        self._avanzamento.setTextVisible(False)
        self._avanzamento.hide()
        lay.addWidget(self._avanzamento)
        self._esito_riquadro = QLabel()
        self._esito_riquadro.setTextFormat(Qt.TextFormat.PlainText)
        self._esito_riquadro.setWordWrap(True)
        self._esito_riquadro.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._esito_riquadro.hide()
        lay.addWidget(self._esito_riquadro)
        self._copia_errore = QPushButton(tr("Copia il messaggio per la chat"))
        self._copia_errore.setAutoDefault(False)
        self._copia_errore.clicked.connect(self._copia_messaggio)
        self._copia_errore.hide()
        lay.addWidget(self._copia_errore, 0, Qt.AlignmentFlag.AlignLeft)
        self._errore = ""
        pulsanti = self._pulsanti = QDialogButtonBox()
        pulsanti.addButton(tr("Importa la risposta"), QDialogButtonBox.ButtonRole.AcceptRole)
        pulisci = pulsanti.addButton(tr("Pulisci"), QDialogButtonBox.ButtonRole.ResetRole)
        pulisci.setAutoDefault(False)
        pulisci.setToolTip(tr("Svuota la risposta e toglie il messaggio, per incollarne un'altra"))
        pulisci.clicked.connect(self._pulisci)
        pulsanti.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        pulsanti.accepted.connect(self._conferma)
        pulsanti.rejected.connect(self.reject)
        lay.addWidget(pulsanti)
        if locale:
            self._rete = QNetworkAccessManager(self)
            self._rete.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
            self._in_corso = None
            self.finished.connect(self._interrompi_ollama)
            self._cerca_modelli()

    # ── Ollama ────────────────────────────────────────────────────────

    def _richiesta_http(self, percorso: str) -> QNetworkRequest:
        r = QNetworkRequest(QUrl(impostazioni.CHAT_IA[impostazioni.OLLAMA] + percorso))
        r.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        return r

    @staticmethod
    def _leggi_json(risposta) -> dict:
        try:
            dati = json.loads(bytes(risposta.readAll()))
        except ValueError:
            return {}
        return dati if isinstance(dati, dict) else {}

    def _cerca_modelli(self):
        self._chiedi.setEnabled(False)
        elenco = self._rete.get(self._richiesta_http("/api/tags"))

        def arrivati():
            modelli = [m.get("name", "") for m in self._leggi_json(elenco).get("models", [])]
            self._modelli.addItems(filter(None, modelli))
            self._chiedi.setEnabled(bool(self._modelli.count()))
            if not self._modelli.count():
                self._messaggio.setText(
                    tr("Ollama non risponde o non ha modelli. Installalo da ollama.com, scarica "
                       "un modello (per esempio: ollama pull qwen2.5:7b) e riapri questa finestra."))

        elenco.finished.connect(arrivati)

    def _chiedi_ollama(self):
        # il contesto predefinito di Ollama è troppo corto: taglierebbe la richiesta
        corpo = {"model": self._modelli.currentText(), "prompt": self._richiesta,
                 "stream": False, "format": "json",
                 "options": {"num_ctx": len(self._richiesta) // 3 + 8000}}
        self._chiedi.setEnabled(False)
        self._messaggio.setText(tr("{model} sta lavorando: può volerci parecchio. "
                                   "«Annulla» lo interrompe.", model=corpo['model']))
        attesa = self._in_corso = self._rete.post(self._richiesta_http("/api/generate"),
                                                  json.dumps(corpo).encode())

        def arrivata():
            if self._in_corso is not attesa:  # interrotta chiudendo la finestra
                return
            self._in_corso = None
            self._chiedi.setEnabled(True)
            dati = self._leggi_json(attesa)
            if dati.get("response"):
                self._risposta.setPlainText(dati["response"])
                self._messaggio.setText(tr("Risposta arrivata: premi «Importa la risposta»."))
            else:
                self._messaggio.setText(
                    tr("Ollama non ha risposto: {motivo}", motivo=dati.get('error') or attesa.errorString()))

        attesa.finished.connect(arrivata)

    def _interrompi_ollama(self):
        attesa, self._in_corso = self._in_corso, None
        if attesa is not None:
            attesa.abort()

    # ── Chat sul web ──────────────────────────────────────────────────

    def ia_usata(self) -> str:
        """Come si scrive in «Analizzato da» l'IA che ha dato la risposta."""
        if self._ia == impostazioni.OLLAMA:
            return tr("Ollama ({currentText})", currentText=self._modelli.currentText())
        return tr("{ia} (chat)", ia=self._ia)

    def _copia(self):
        QApplication.clipboard().setText(self._richiesta)
        self._messaggio.setText(tr("Richiesta copiata: incollala nella chat."))

    def _scrivi_file(self, titolo: str) -> str:
        """Scrive la richiesta nella cartella delle richieste, pronta da allegare."""
        nome = re.sub(r"\W+", "_", titolo.split("—")[-1].strip()).strip("_") or "ia"
        percorso = percorsi.proposta("richieste_ia", f"richiesta_{nome}.txt")
        try:
            with open(percorso, "w", encoding="utf-8") as f:
                f.write(self._richiesta)
        except OSError as e:
            QMessageBox.warning(self, tr("Richiesta"), str(e))
        return percorso

    def _copia_frase(self):
        QApplication.clipboard().setText(self.FRASE)
        self._messaggio.setText(tr("Frase copiata: incollala nella chat, accanto al file."))

    def _apri_cartella(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self._file.percorso)))

    def _salva(self):
        percorso, _ = QFileDialog.getSaveFileName(
            self, tr("Salva la richiesta"),
            percorsi.proposta("richieste_ia", "richiesta_claude.md"),
            tr("Testo (*.md)"))
        if not percorso:
            return
        try:
            with open(percorso, "w", encoding="utf-8") as f:
                f.write(self._richiesta)
        except OSError as e:
            QMessageBox.warning(self, tr("Salva"), str(e))
            return
        self._messaggio.setText(tr("Salvata in {percorso}: allega il file alla chat.", percorso=percorso))

    def _apri(self):
        QDesktopServices.openUrl(QUrl(impostazioni.chat_ia()[self._ia]))

    def _conferma(self):
        testo = self._risposta.toPlainText().strip()
        if not testo:
            self._messaggio.setText(tr("Incolla prima la risposta di {ia}.", ia=self._ia))
            return
        self._tentativi += 1
        self._lavoro(True)
        try:
            self.esito = self._importa(testo, self.ia_usata())
        except (RuntimeError, OSError, ValueError) as e:
            self._lavoro(False)
            self._rifiutata(str(e))
            return
        self._lavoro(False)
        self._mostra_esito(tr("✓ Importata: {esito}", esito=self.esito), ACCENT2)
        QMessageBox.information(self, tr("Risposta importata"), tr("✓ Importazione riuscita\n\n"
                                   "{esito}", esito=self.esito))
        self.accept()

    def _lavoro(self, in_corso: bool):
        """Indicatore di importazione: barra che scorre, attesa e pulsanti spenti."""
        self._occupata = in_corso
        self._avanzamento.setVisible(in_corso)
        self._pulsanti.setEnabled(not in_corso)
        self._risposta.setReadOnly(in_corso)
        if in_corso:
            self._esito_riquadro.hide()
            self._copia_errore.hide()
            self._messaggio.setText(tr("Importazione in corso: controllo il formato e provo il "
                                       "gioco, può volerci qualche decina di secondi…"))
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            dbg.INTANTO = QApplication.processEvents
            QApplication.processEvents()
        else:
            dbg.INTANTO = None
            QApplication.restoreOverrideCursor()
            self._messaggio.clear()

    def _mostra_esito(self, testo: str, colore: str):
        self._esito_riquadro.setStyleSheet(
            f"QLabel {{ border: 2px solid {colore}; border-radius: 6px; padding: 10px; "
            f"background: {trasparente(colore, 0.18)}; font-weight: bold; }}")
        self._esito_riquadro.setText(testo)
        self._esito_riquadro.show()

    def _rifiutata(self, errore: str):
        """Il riquadro rosso: con numero e ora si vede che è un esito nuovo anche se uguale."""
        self._errore = errore
        self._mostra_esito(
            tr("✗ RISPOSTA NON ACCETTATA (tentativo {tentativi}, ore "
               "{strftime})\n\n{errore}\n\nCopia il messaggio nella chat, chiedi di "
               "correggere, poi sostituisci tutto il testo qui sopra con la nuova risposta.",
               tentativi=self._tentativi, strftime=time.strftime('%H:%M:%S'), errore=errore), WARN)
        self._copia_errore.show()

    def _pulisci(self):
        """Toglie la risposta incollata e l'esito del tentativo precedente."""
        self._risposta.clear()
        self._esito_riquadro.hide()
        self._copia_errore.hide()
        self._messaggio.clear()
        self._errore = ""
        self._risposta.setFocus()

    def _copia_messaggio(self):
        QApplication.clipboard().setText(
            tr("La risposta è stata rifiutata dal programma. Correggi e rimandami tutto il JSON.\n\n")
            + self._errore)
        self._messaggio.setText(tr("Messaggio copiato: incollalo nella chat."))

    def reject(self):
        if not self._occupata:  # durante il controllo la finestra non si chiude
            super().reject()


class FinestraAnalisiWizard(QDialog):
    """Prompt e analisi di modificabilità di un gioco: si leggono, si copiano, si salvano."""

    def __init__(self, g: dict, parent=None):
        super().__init__(parent)
        self._gioco = g
        prompt = g["prompt_wizard"] or dbg.componi_prompt_wizard(g)
        self.setWindowTitle(tr("Analisi Wizard — {nome}", nome=g['nome']))
        self.resize(820, 660)
        lay = QVBoxLayout(self)
        self._schede = QTabWidget()
        #: testo di ogni scheda, nello stesso ordine: è quello che si copia e si salva
        self._testi = []
        if g["analisi_wizard"]:
            vista = QTextBrowser()
            vista.setMarkdown(g["analisi_wizard"])
            vista.setOpenExternalLinks(True)
            self._schede.addTab(vista, tr("Analisi"))
            self._testi.append(("analisi", g["analisi_wizard"]))
        vista = QPlainTextEdit(prompt)
        vista.setReadOnly(True)
        self._schede.addTab(vista, tr("Prompt"))
        self._testi.append(("prompt", prompt))
        lay.addWidget(self._schede)
        self._esito = QLabel("" if g["analisi_wizard"] else
                             tr("L'analisi non è ancora stata fatta: usa «Modifica Wizard»."))
        self._esito.setWordWrap(True)
        lay.addWidget(self._esito)
        riga = QHBoxLayout()
        for etichetta, azione in ((tr("Copia"), self._copia), (tr("Salva…"), self._salva)):
            b = QPushButton(etichetta)
            b.clicked.connect(azione)
            riga.addWidget(b)
        riga.addStretch()
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(self.reject)
        riga.addWidget(chiudi)
        lay.addLayout(riga)

    def _copia(self):
        tipo, testo = self._testi[self._schede.currentIndex()]
        QApplication.clipboard().setText(testo)
        self._esito.setText(tr("Testo copiato negli appunti ({tipo}).", tipo=tipo))

    def _salva(self):
        tipo, testo = self._testi[self._schede.currentIndex()]
        nome = f"{tipo}_wizard_{self._gioco['nome'].replace(' ', '_')}.md"
        percorso, _ = QFileDialog.getSaveFileName(
            self, tr("Salva"), percorsi.proposta("richieste_ia", nome), tr("Testo (*.md)"))
        if not percorso:
            return
        try:
            with open(percorso, "w", encoding="utf-8") as f:
                f.write(testo)
        except OSError as e:
            QMessageBox.warning(self, tr("Salva"), str(e))
            return
        self._esito.setText(tr("Salvato in {percorso}", percorso=percorso))
