"""
ui/finestra_tema.py
===================
Finestra Opzioni → Tema e colori…: sceglie il tema (``ui/palette.py::TEMI``) e
cambia i singoli colori, con un'anteprima dal vivo.

Mentre si sceglie, l'app intera prende subito il foglio di stile dei nuovi
colori; alcune parti (wizard, log, designer, tavolo) li leggono all'avvio, per
cui alla conferma la finestra propone di riavviare. La scelta sta in
``tema.json`` (``palette.salva_scelta``); «Annulla» rimette i colori salvati.
"""
import os
import sys

from PyQt6.QtCore import Qt, QProcess
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QComboBox,
    QPushButton, QToolButton, QColorDialog, QScrollArea, QWidget, QGroupBox, QCheckBox,
    QRadioButton, QSpinBox, QLineEdit, QListWidget, QTabWidget, QProgressBar, QMessageBox,
)

from core import percorsi
from core.lingua import tr, traduci
from ui import palette


class FinestraTema(QDialog):
    """Scelta del tema e dei singoli colori."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Tema e colori"))
        self.resize(940, 640)
        self._tema, self._sovrascritti = palette.leggi_scelta()
        self._sovrascritti = dict(self._sovrascritti)
        self._salvato = (self._tema, dict(self._sovrascritti))

        lay = QVBoxLayout(self)
        intro = QLabel(tr("Scegli un tema, se cambi i colori anteprima e finestre aperte "
                          "si aggiornano subito. Wizard, log, designer e tavolo prendono i colori "
                          "nuovi al riavvio dell'applicazione."))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        riga = QHBoxLayout()
        riga.addWidget(QLabel(tr("Tema:")))
        self._cb_tema = QComboBox()
        for nome in palette.TEMI:
            self._cb_tema.addItem(tr(nome), nome)
        self._cb_tema.setCurrentIndex(self._cb_tema.findData(self._tema))
        self._cb_tema.currentIndexChanged.connect(lambda _: self._cambia_tema(self._cb_tema.currentData()))
        riga.addWidget(self._cb_tema)
        self._btn_azzera = QPushButton(tr("Togli le modifiche ai colori"))
        self._btn_azzera.setToolTip(tr("Rimette tutti i colori come nel tema scelto"))
        self._btn_azzera.clicked.connect(self._azzera)
        riga.addWidget(self._btn_azzera)
        riga.addStretch()
        lay.addLayout(riga)

        centro = QHBoxLayout()
        lay.addLayout(centro, 1)

        # ── Colori ────────────────────────────────────────────────────
        scorri = QScrollArea()
        scorri.setWidgetResizable(True)
        interno = QWidget()
        griglia = QGridLayout(interno)
        griglia.setColumnStretch(0, 1)
        self._etichette, self._campioni, self._ripristina = {}, {}, {}
        for i, (chiave, (nome, descr)) in enumerate(traduci(palette.COLORI).items()):
            etichetta = QLabel(nome)
            etichetta.setToolTip(descr)
            campione = QPushButton()
            campione.setFixedWidth(110)
            campione.setToolTip(descr + "\n" + tr("Clic per scegliere il colore"))
            campione.clicked.connect(lambda _, k=chiave: self._scegli_colore(k))
            ripristina = QToolButton()
            ripristina.setText("↺")
            ripristina.setToolTip(tr("Rimette il colore del tema"))
            ripristina.clicked.connect(lambda _, k=chiave: self._ripristina_colore(k))
            griglia.addWidget(etichetta, i, 0)
            griglia.addWidget(campione, i, 1)
            griglia.addWidget(ripristina, i, 2)
            self._etichette[chiave], self._campioni[chiave], self._ripristina[chiave] = \
                etichetta, campione, ripristina
        scorri.setWidget(interno)
        centro.addWidget(scorri, 1)

        # ── Anteprima ─────────────────────────────────────────────────
        centro.addWidget(self._anteprima(), 1)

        self._lbl_avvisi = QLabel()
        self._lbl_avvisi.setWordWrap(True)
        lay.addWidget(self._lbl_avvisi)

        pulsanti = QHBoxLayout()
        pulsanti.addStretch()
        btn_ok = QPushButton("OK")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self._conferma)
        btn_annulla = QPushButton(tr("Annulla"))
        btn_annulla.clicked.connect(self.reject)
        pulsanti.addWidget(btn_ok)
        pulsanti.addWidget(btn_annulla)
        lay.addLayout(pulsanti)

        self._aggiorna()

    # ------------------------------------------------------------------
    def _anteprima(self) -> QGroupBox:
        """Esempi dei controlli dell'app, per vedere subito i colori."""
        box = QGroupBox(tr("Anteprima"))
        v = QVBoxLayout(box)
        titolo = QLabel("S_Klondike_wiz")
        titolo.setObjectName("game_title")
        v.addWidget(titolo)
        nota = QLabel(tr("Testo secondario: etichette e note"))
        self._lbl_nota = nota
        v.addWidget(nota)
        r = QHBoxLayout()
        c1 = QCheckBox(tr("Casella spuntata"))
        c1.setChecked(True)
        r.addWidget(c1)
        r.addWidget(QCheckBox(tr("Non spuntata")))
        c3 = QCheckBox(tr("Disattivata"))
        c3.setEnabled(False)
        r.addWidget(c3)
        v.addLayout(r)
        r = QHBoxLayout()
        rb = QRadioButton(tr("Scelta"))
        rb.setChecked(True)
        r.addWidget(rb)
        r.addWidget(QRadioButton(tr("Altra scelta")))
        r.addStretch()
        v.addLayout(r)
        r = QHBoxLayout()
        cb = QComboBox()
        cb.addItems([tr("colonne"), tr("righe"), tr("griglia")])
        r.addWidget(cb)
        sp = QSpinBox()
        sp.setValue(7)
        r.addWidget(sp)
        le = QLineEdit(tr("tallone"))
        r.addWidget(le)
        v.addLayout(r)
        schede = QTabWidget()
        lista = QListWidget()
        lista.addItems(["D_Otto", "D_Otto_wiz", "S_Klondike_wiz", "S_Spider1seme_wiz"])
        lista.setCurrentRow(2)
        schede.addTab(lista, tr("Elenco"))
        schede.addTab(QLabel("  " + tr("Seconda scheda")), tr("Altra scheda"))
        v.addWidget(schede, 1)
        barra = QProgressBar()
        barra.setValue(60)
        barra.setTextVisible(False)
        v.addWidget(barra)
        r = QHBoxLayout()
        avvia = QPushButton(tr("▶  AVVIA ANALISI"))
        avvia.setObjectName("avvia")
        r.addWidget(avvia)
        r.addWidget(QPushButton(tr("Pulsante")))
        spento = QPushButton(tr("Disattivato"))
        spento.setEnabled(False)
        r.addWidget(spento)
        v.addLayout(r)
        return box

    def _colori(self) -> dict:
        return palette.colori_tema(self._tema, self._sovrascritti)

    def _aggiorna(self):
        """Ridisegna campioni e avvisi e applica i colori all'app."""
        colori = self._colori()
        for chiave, campione in self._campioni.items():
            col = colori[chiave]
            testo = "#000000" if palette.luminanza(col) > 0.35 else "#ffffff"
            campione.setText(col)
            campione.setStyleSheet(f"QPushButton {{ background-color: {col}; color: {testo};"
                                   f" border: 1px solid {colori['BORDER']}; border-radius: 4px; }}")
            cambiato = chiave in self._sovrascritti
            f = self._etichette[chiave].font()
            f.setBold(cambiato)
            self._etichette[chiave].setFont(f)
            self._ripristina[chiave].setEnabled(cambiato)
        self._btn_azzera.setEnabled(bool(self._sovrascritti))
        self._lbl_nota.setStyleSheet(f"color: {colori['MUTED']};")
        avvisi = palette.avvisi_contrasto(colori)
        if avvisi:
            self._lbl_avvisi.setText(tr("⚠ Si leggono poco: {avvisi}.", avvisi="; ".join(avvisi)))
            self._lbl_avvisi.setStyleSheet(f"color: {colori['AMBER']};")
        else:
            self._lbl_avvisi.setText(tr("✓ Testo, bordi e selezioni si distinguono bene dallo sfondo."))
            self._lbl_avvisi.setStyleSheet(f"color: {colori['ACCENT2']};")
        palette.applica(QApplication.instance(), colori)

    def _cambia_tema(self, tema: str):
        self._tema = tema
        self._aggiorna()

    def _azzera(self):
        self._sovrascritti.clear()
        self._aggiorna()

    def _ripristina_colore(self, chiave: str):
        self._sovrascritti.pop(chiave, None)
        self._aggiorna()

    def _scegli_colore(self, chiave: str):
        attuale = QColor(self._colori()[chiave])
        scelto = QColorDialog.getColor(attuale, self, tr("Colore: {nome}", nome=tr(palette.COLORI[chiave][0])))
        if not scelto.isValid():
            return
        nuovo = scelto.name()
        if nuovo == palette.TEMI[self._tema][chiave]:
            self._sovrascritti.pop(chiave, None)
        else:
            self._sovrascritti[chiave] = nuovo
        self._aggiorna()

    # ------------------------------------------------------------------
    def _conferma(self):
        palette.salva_scelta(self._tema, self._sovrascritti)
        self._salvato = (self._tema, dict(self._sovrascritti))
        self.accept()
        if (self._tema, self._sovrascritti) == (palette.TEMA, palette.SOVRASCRITTI):
            return   # uguale a quello con cui l'app è partita
        if QMessageBox.question(
                self.parent(), tr("Tema e colori"),
                tr("Tema salvato. Wizard, log, designer e tavolo prendono i colori nuovi al "
                   "riavvio dell'applicazione.\n\nRiavvio adesso?")
        ) == QMessageBox.StandardButton.Yes:
            riavvia()

    def reject(self):
        """Annulla (anche Esc o chiusura della finestra): rimette i colori salvati."""
        palette.applica(QApplication.instance(), palette.colori_tema(*self._salvato))
        super().reject()


def riavvia():
    """Riavvia l'applicazione (stesso interprete e stessi argomenti)."""
    app = QApplication.instance()
    finestre = [w for w in app.topLevelWidgets() if w.isVisible() and w.parent() is None]
    for w in finestre:
        if not w.close():
            return   # chi chiude ha detto di no (per esempio un'analisi in corso)
    if percorsi.APPIMAGE:     # il Python al suo interno sparisce quando l'applicazione si chiude
        QProcess.startDetached(percorsi.APPIMAGE, sys.argv[1:], os.path.expanduser("~"))
        app.quit()
        return
    QProcess.startDetached(sys.executable, [os.path.abspath(sys.argv[0])] + sys.argv[1:])
    app.quit()
