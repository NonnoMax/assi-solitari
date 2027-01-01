"""
ui/finestra_correzioni.py
=========================

Finestra «Correggi struttura…» aperta dalla scheda Log: mostra le correzioni
del catalogo (tools/correzioni.py) per il gioco selezionato, con spiegazione e
differenze, e applica quelle scelte.

È la versione grafica di `tools.correggi_giochi correggi`: usa le stesse
funzioni (stati_correzioni, diff_correzione, applica_correzioni), quindi il
backup finisce in backup_correzioni/ e si può annullare indifferentemente
dalla GUI o dal terminale.
"""

import html
import os

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QSplitter, QTextEdit, QVBoxLayout, QWidget,
)

from tools.correggi_giochi import (
    APPLICATA, DA_APPLICARE, ROOT, _leggi_manifest, applica_correzioni,
    diff_correzione, stati_correzioni,
)
from core import giochi_installati
from core.lingua import tr
from ui.palette import ACCENT, ACCENT2, LOG_BG, MUTED, TEXT, WARN

_RUOLO_PASSO = Qt.ItemDataRole.UserRole


class FinestraCorrezioni(QDialog):
    """
    Dopo exec(), se l'utente ha applicato qualcosa, `self.esito` contiene
    {"cartella", "applicati", "saltati", "tutorial"}; altrimenti è None.
    "tutorial" dice se il tutorial è stato rigenerato o eliminato.
    """

    def __init__(self, gioco: str, avvisi: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Correggi struttura — {gioco}", gioco=gioco))
        self.resize(1100, 680)
        self._gioco = gioco
        self._passi = {i: (c, stato) for i, c, stato in stati_correzioni(gioco)}
        self.esito = None
        self._build(avvisi)

    # ------------------------------------------------------------------
    # Costruzione
    # ------------------------------------------------------------------

    def _build(self, avvisi: list[str]):
        lay = QVBoxLayout(self)

        testa = QLabel(
            tr("<b>{n_avvisi} avvisi della struttura comune</b>", n_avvisi=len(avvisi))
            + "".join(tr("<br>⚠ {a}", a=html.escape(a)) for a in avvisi)
        )
        testa.setWordWrap(True)
        testa.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(testa)

        divisore = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(divisore, stretch=1)

        # ── Elenco dei passi, spuntabili quelli da applicare
        self._lista = QListWidget()
        for i, (c, stato) in self._passi.items():
            simbolo = {DA_APPLICARE: "", APPLICATA: "✓ "}.get(stato, "✗ ")
            item = QListWidgetItem(tr("{simbolo}Passo {i} — {titolo}", simbolo=simbolo, i=i, titolo=c.titolo))
            item.setData(_RUOLO_PASSO, i)
            if stato == DA_APPLICARE:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                item.setForeground(Qt.GlobalColor.gray)
            self._lista.addItem(item)
        self._lista.currentItemChanged.connect(lambda cur, _: self._mostra_passo(cur))
        self._lista.itemChanged.connect(lambda _: self._aggiorna_pulsanti())
        divisore.addWidget(self._lista)

        # ── Dettaglio del passo selezionato
        destra = QWidget()
        dlay = QVBoxLayout(destra)
        dlay.setContentsMargins(0, 0, 0, 0)
        self._perche = QLabel()
        self._perche.setWordWrap(True)
        dlay.addWidget(self._perche)
        self._diff = QTextEdit()
        self._diff.setReadOnly(True)
        self._diff.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self._diff.setStyleSheet(f"background-color:{LOG_BG}; color:{TEXT}; font-family:monospace;")
        dlay.addWidget(self._diff, stretch=1)
        divisore.addWidget(destra)
        divisore.setSizes([380, 720])

        # ── Pulsanti
        barra = QHBoxLayout()
        btn_tutorial = QPushButton(tr("Apri tutorial"))
        btn_tutorial.clicked.connect(self._apri_tutorial)
        barra.addWidget(btn_tutorial)
        btn_tutti = QPushButton(tr("Seleziona tutti"))
        btn_tutti.clicked.connect(lambda: self._spunta(True))
        barra.addWidget(btn_tutti)
        btn_nessuno = QPushButton(tr("Nessuno"))
        btn_nessuno.clicked.connect(lambda: self._spunta(False))
        barra.addWidget(btn_nessuno)
        barra.addStretch(1)
        self._btn_applica = QPushButton()
        self._btn_applica.setDefault(True)
        self._btn_applica.clicked.connect(self._applica)
        barra.addWidget(self._btn_applica)
        btn_chiudi = QPushButton(tr("Chiudi"))
        btn_chiudi.clicked.connect(self.reject)
        barra.addWidget(btn_chiudi)
        lay.addLayout(barra)

        self._aggiorna_pulsanti()
        if self._lista.count():
            self._lista.setCurrentRow(0)

    # ------------------------------------------------------------------
    # Interazione
    # ------------------------------------------------------------------

    def _scelti(self) -> list[int]:
        return [self._lista.item(r).data(_RUOLO_PASSO) for r in range(self._lista.count())
                if self._lista.item(r).checkState() == Qt.CheckState.Checked
                and self._passi[self._lista.item(r).data(_RUOLO_PASSO)][1] == DA_APPLICARE]

    def _spunta(self, si: bool):
        for r in range(self._lista.count()):
            item = self._lista.item(r)
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(Qt.CheckState.Checked if si else Qt.CheckState.Unchecked)

    def _aggiorna_pulsanti(self):
        n = len(self._scelti())
        self._btn_applica.setText(tr("Applica {n} correzioni", n=n) if n != 1 else tr("Applica 1 correzione"))
        self._btn_applica.setEnabled(n > 0)

    def _mostra_passo(self, item):
        if item is None:
            return
        c, stato = self._passi[item.data(_RUOLO_PASSO)]
        nota = ""
        if stato == APPLICATA:
            nota = tr("<br><span style='color:{accent2}'>Già applicata.</span>", accent2=ACCENT2)
        elif stato != DA_APPLICARE:
            nota = (tr("<br><span style='color:{warn}'>Il codice non corrisponde a quello previsto: "
                       "questo passo va fatto a mano seguendo il tutorial.</span>", warn=WARN))
        self._perche.setText(f"<b>{html.escape(c.titolo)}</b><br>{html.escape(c.perche)}{nota}")

        if stato != DA_APPLICARE:
            self._diff.clear()
            return
        righe = []
        for riga in diff_correzione(c):
            colore = TEXT
            if riga.startswith(("+++", "---")):
                colore = MUTED
            elif riga.startswith("+"):
                colore = ACCENT2
            elif riga.startswith("-"):
                colore = WARN
            elif riga.startswith("@@"):
                colore = ACCENT
            righe.append(f"<span style='color:{colore}'>{html.escape(riga) or '&nbsp;'}</span>")
        self._diff.setHtml("<pre style='margin:0'>" + "\n".join(righe) + "</pre>")

    def _apri_tutorial(self):
        percorso = os.path.join(ROOT, "tutorials", f"tutorial_{self._gioco}.docx")
        if not os.path.exists(percorso):
            QMessageBox.information(
                self, tr("Tutorial"),
                tr("Tutorial non trovato:\n{percorso}\n\n"
                   "Si genera con: .venv/bin/python -m tools.genera_tutorial {gioco}",
                   percorso=percorso, gioco=self._gioco))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(percorso))

    def _applica(self):
        scelti = self._scelti()
        avviso = giochi_installati.avviso_copia(self._gioco)
        if avviso and QMessageBox.question(
                self, tr("Correggi struttura"), avviso + tr("\n\nProcedo?")) != QMessageBox.StandardButton.Yes:
            return
        try:
            cartella, applicati, saltati = applica_correzioni(self._gioco, scelti)
        except Exception as exc:
            QMessageBox.critical(self, tr("Correzione non riuscita"), repr(exc))
            return
        tutorial = _leggi_manifest(cartella)["tutorial"]["esito"] if cartella else ""
        self.esito = {"cartella": cartella, "applicati": applicati,
                      "saltati": saltati, "tutorial": tutorial}
        self.accept()
