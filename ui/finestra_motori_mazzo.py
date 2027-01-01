"""
ui/finestra_motori_mazzo.py
===========================
Replay dei mazzi notevoli → «Motori sul mazzo…»: rigioca gli stessi mazzi (vinta,
migliore, peggiore, o quello del replay) con più motori di ricerca e profondità.

Per un mazzo vinto interessa l'efficienza dei motori (tempo, posizioni esplorate,
mosse, memoria); per un mazzo perso se le carte rimaste dipendono dal motore.
Le partite le gioca ``tools/confronta_bt.py::confronta``.
"""
from __future__ import annotations

from collections import Counter

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton,
    QProgressBar, QLabel, QSpinBox, QCheckBox, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QMessageBox, QSplitter, QScrollArea, QWidget,
)

from core.motori_bt import MOTORI, motori_confronto, scheda_motore, sigla
from core.lingua import testi, tr, traduci
from tools import confronta_bt as cb
from ui.icone import icona
from ui.menu_spunte import menu_spunte, spunta_lista
from ui.palette import ACCENT, MUTED, BG, mescola

#: motori di riferimento, non fatti per vincere: il giudizio li segnala a parte
_DI_RIFERIMENTO = {"prima", "casuale"}

_COLONNE = testi(("Mazzo", "Motore", "Risultato", "Mosse", "Posizioni\nesplorate",
            "Posizioni\nper mossa", "Secondi", "Memoria\nMB", "Tempo rispetto\nal più rapido"))


class _Lavoro(QThread):
    avanzamento = pyqtSignal(object)
    errore = pyqtSignal(str)

    def __init__(self, modulo, mazzi: list, motori: list, profondita: list):
        super().__init__()
        self.args = (modulo, mazzi, motori, profondita)
        self._stop = False

    def ferma(self):
        self._stop = True

    def run(self):
        modulo, mazzi, motori, profondita = self.args
        try:
            for i, voce in enumerate(mazzi):
                if self._stop:
                    return

                def avanza(_fatte, _totali, riga, i=i):
                    riga["mazzo"] = i
                    self.avanzamento.emit(riga)

                cb.confronta(modulo, motori, profondita, 1, elenco=[voce["mazzo"]],
                             parametri=voce["parametri"], avanzamento=avanza,
                             stop=lambda: self._stop)
        except Exception:
            import traceback
            self.errore.emit(traceback.format_exc())


def _sigle(righe: list) -> str:
    return ", ".join(sigla(r["motore"], r["profondita"]) for r in righe)


def giudizio(righe: list) -> str:
    """Che cosa dicono le partite di uno stesso mazzo (testo per l'utente)."""
    if not righe:
        return ""
    vinte = [r for r in righe if r["vinta"]]
    n = len(righe)
    parti = []
    if vinte:
        # l'efficienza si giudica tra i motori veri, se qualcuno di loro vince
        veri = [r for r in vinte if r["motore"] not in _DI_RIFERIMENTO] or vinte
        rapida = min(veri, key=lambda r: r["secondi"])
        parca = min(veri, key=lambda r: r["esplorate"])
        corta = min(veri, key=lambda r: r["mosse"])
        parti.append(
            tr("<b>Vincono {n_vinte} combinazioni su {n}.</b> Tra chi vince: la più rapida è "
               "{sigla} ({secondi:.3f} s), "
               "esplora meno posizioni {sigla2} "
               "({esplorate}), vince in meno mosse "
               "{sigla3} ({mosse}).",
               n_vinte=len(vinte), n=n, sigla=sigla(rapida['motore'], rapida['profondita']), secondi=rapida['secondi'], sigla2=sigla(parca['motore'], parca['profondita']), esplorate=parca['esplorate'], sigla3=sigla(corta['motore'], corta['profondita']), mosse=corta['mosse']))
        perse = [r for r in righe if not r["vinta"]]
        if perse:
            parti.append(tr("Non vincono: {sigle}.", sigle=_sigle(perse)))
    if len(vinte) < n:
        valori = Counter(r["risultato"] for r in righe)
        if len(valori) == 1:
            parti.append(tr("<b>Carte rimaste indipendenti dal motore:</b> {next} "
                            "con tutte le {n} combinazioni provate.", next=next(iter(valori)), n=n))
        else:
            basso, alto = min(valori), max(valori)
            elenco = " · ".join(f"{v} ({valori[v]}×)" for v in sorted(valori))
            parti.append(
                tr("<b>Le carte rimaste dipendono dal motore:</b> da {basso} "
                   "({sigle}) a {alto} "
                   "({sigle2}). Valori: {elenco}.",
                   basso=basso, sigle=_sigle([r for r in righe if r['risultato'] == basso]), alto=alto, sigle2=_sigle([r for r in righe if r['risultato'] == alto]), elenco=elenco))
            seri = {r["risultato"] for r in righe if r["motore"] not in _DI_RIFERIMENTO}
            if len(seri) == 1:
                parti.append(tr("Senza i motori di riferimento (prima mossa, a caso) il valore è "
                                "sempre {next}.", next=next(iter(seri))))
    return " ".join(parti)


class FinestraMotoriMazzo(QDialog):
    #: (voce del mazzo, motore, profondità): rivedi quella partita nella scheda Partita
    replay_richiesto = pyqtSignal(object, str, object)

    def __init__(self, modulo, mazzi: list, parent=None, barra=None):
        """`mazzi`: [{"nome", "mazzo", "parametri", "profondita"}], i mazzi notevoli."""
        super().__init__(parent)
        self.modulo, self.mazzi = modulo, mazzi
        self._barra_stato = barra
        self._lavoro = None
        self.righe: list[dict] = []
        nome = getattr(modulo, "GIOCO_INFO", {}).get("nome", "")
        self.setWindowTitle(tr("Motori sul mazzo — {nome}", nome=nome))
        self.resize(1300, 720)

        lay = QVBoxLayout(self)
        alto = QHBoxLayout()
        sinistra = QVBoxLayout()
        sinistra.addWidget(QLabel(tr("<b>Mazzi</b>")))
        self._chk_mazzi = []
        for voce in mazzi:
            chk = QCheckBox(voce["nome"])
            chk.setChecked(True)
            sinistra.addWidget(chk)
            self._chk_mazzi.append(chk)
        sinistra.addSpacing(10)
        sinistra.addWidget(QLabel(tr("<b>Profondità</b>")))
        usate = [v["profondita"] for v in mazzi if v["profondita"]] or [2]
        riga = QHBoxLayout()
        self._sp_da, self._sp_a = QSpinBox(), QSpinBox()
        for s, prefisso, valore in ((self._sp_da, tr("da "), min(usate)), (self._sp_a, "a ", max(usate))):
            s.setRange(1, 12)
            s.setPrefix(prefisso)
            s.setValue(int(valore))
            s.setToolTip(tr("Look-ahead dei motori che lo usano (in partenza quello con cui "
                            "i mazzi sono stati trovati)"))
            riga.addWidget(s)
        sinistra.addLayout(riga)
        sinistra.addStretch()
        alto.addLayout(sinistra)

        self._lista = QListWidget()
        self._lista.setToolTip(tr("I motori da provare (tasto destro: tutti o nessuno)"))
        predefiniti = motori_confronto()
        for m in MOTORI.values():
            item = QListWidgetItem(f"{m.sigla}  {tr(m.nome)}")
            item.setData(Qt.ItemDataRole.UserRole, m.id)
            item.setToolTip(scheda_motore(m.id))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if m.id in predefiniti
                               else Qt.CheckState.Unchecked)
            self._lista.addItem(item)
        self._lista.setMaximumHeight(200)
        menu_spunte(self._lista, lambda acceso: spunta_lista(self._lista, acceso))
        alto.addWidget(self._lista, 1)
        lay.addLayout(alto)

        bottoni = QHBoxLayout()
        self._btn_avvia = QPushButton(icona("avvia"), tr("Avvia"))
        self._btn_avvia.clicked.connect(self.avvia)
        self._btn_ferma = QPushButton(tr("Ferma"))
        self._btn_ferma.clicked.connect(self.ferma)
        self._btn_ferma.setEnabled(False)
        self._btn_replay = QPushButton(tr("Rivedi nella scheda Partita"))
        self._btn_replay.setToolTip(tr("Rigioca la partita della riga scelta (anche con un doppio clic)"))
        self._btn_replay.clicked.connect(self._rivedi)
        self._btn_replay.setEnabled(False)
        self._barra = QProgressBar()
        for w in (self._btn_avvia, self._btn_ferma, self._btn_replay):
            w.setAutoDefault(False)
            bottoni.addWidget(w)
        bottoni.addWidget(self._barra, 1)
        lay.addLayout(bottoni)

        self._tabella = QTableWidget(0, len(_COLONNE))
        self._tabella.setHorizontalHeaderLabels(traduci(_COLONNE))
        self._tabella.verticalHeader().setVisible(False)
        self._tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._tabella.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tabella.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._tabella.horizontalHeader().setStretchLastSection(False)
        self._tabella.cellDoubleClicked.connect(lambda *_: self._rivedi())
        self._tabella.itemSelectionChanged.connect(
            lambda: self._btn_replay.setEnabled(self._tabella.currentRow() >= 0))
        self._giudizio = QLabel()
        self._giudizio.setWordWrap(True)
        self._giudizio.setTextFormat(Qt.TextFormat.RichText)
        self._giudizio.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._giudizio.setAlignment(Qt.AlignmentFlag.AlignTop)
        nota = QLabel(tr("Risultato: carte rimaste (0 = vittoria). Il giudizio vale per i mazzi, i "
                         "motori e le profondità provati; i motori che giocano a caso partono sempre "
                         "dallo stesso seme del mazzo."))
        nota.setWordWrap(True)
        nota.setStyleSheet(f"color: {MUTED};")

        # il rapporto sta di fianco alla tabella (con molti motori è lungo: scorre)
        rapporto = QWidget()
        col = QVBoxLayout(rapporto)
        col.addWidget(self._giudizio)
        col.addStretch()
        col.addWidget(nota)
        scorri = QScrollArea()
        scorri.setWidgetResizable(True)
        scorri.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scorri.setWidget(rapporto)
        scorri.setMinimumWidth(240)
        divisore = QSplitter(Qt.Orientation.Horizontal)
        divisore.addWidget(self._tabella)
        divisore.addWidget(scorri)
        divisore.setChildrenCollapsible(False)
        divisore.setStretchFactor(0, 1)
        divisore.setSizes([780, 500])
        lay.addWidget(divisore, 1)
        self._ordinate: list[dict] = []

    # ── lavoro ────────────────────────────────────────────────────────
    def _motori(self) -> list[str]:
        return [self._lista.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self._lista.count())
                if self._lista.item(i).checkState() == Qt.CheckState.Checked]

    def avvia(self):
        motori = self._motori()
        self._scelti = [v for v, c in zip(self.mazzi, self._chk_mazzi) if c.isChecked()]
        if not motori or not self._scelti:
            QMessageBox.information(self, tr("Motori sul mazzo"), tr("Scegli almeno un mazzo e un motore."))
            return
        da, a = sorted((self._sp_da.value(), self._sp_a.value()))
        profondita = list(range(da, a + 1))
        self.righe = []
        self._mostra()
        self._barra.setMaximum(len(self._scelti) * len(cb.combinazioni(motori, profondita)))
        self._barra.setValue(0)
        self._lavoro = _Lavoro(self.modulo, self._scelti, motori, profondita)
        self._lavoro.avanzamento.connect(self._avanzamento)
        self._lavoro.errore.connect(
            lambda testo: QMessageBox.critical(self, tr("Motori sul mazzo"), testo))
        self._lavoro.finished.connect(self._finito)
        self._btn_avvia.setEnabled(False)
        self._btn_ferma.setEnabled(True)
        from ui import log_comandi
        log_comandi.durante_analisi(self._lavoro)
        self._lavoro.start()

    def ferma(self):
        if self._lavoro is not None:
            self._lavoro.ferma()

    def _avanzamento(self, riga: dict):
        self.righe.append(riga)
        self._barra.setValue(len(self.righe))
        if self._barra_stato is not None:
            self._barra_stato.attivita(f"mazzo-{id(self)}", tr("Motori sul mazzo in corso…"),
                                       len(self.righe), self._barra.maximum(), self.ferma)
        self._mostra()

    def _finito(self):
        self._lavoro = None
        self._btn_avvia.setEnabled(True)
        self._btn_ferma.setEnabled(False)
        if self._barra_stato is not None:
            self._barra_stato.fine(f"mazzo-{id(self)}",
                                   tr("Motori sul mazzo finito: {n_righe} partite.", n_righe=len(self.righe)),
                                   (tr("Mostra"), lambda: (self.show(), self.raise_())))

    def closeEvent(self, e):
        if self._lavoro is not None:
            self._lavoro.ferma()
            self._lavoro.wait(5000)
        super().closeEvent(e)

    # ── tabella ───────────────────────────────────────────────────────
    def _mostra(self):
        # per mazzo: prima chi fa meglio, a parità il più rapido
        self._ordinate = sorted(self.righe, key=lambda r: (r["mazzo"], r["risultato"], r["secondi"]))
        self._tabella.setRowCount(len(self._ordinate))
        rapide = {}
        for r in self.righe:
            if r["vinta"]:
                rapide[r["mazzo"]] = min(rapide.get(r["mazzo"], r["secondi"]), r["secondi"])
        for i, r in enumerate(self._ordinate):
            rapida = rapide.get(r["mazzo"])
            testi = (self._scelti[r["mazzo"]]["nome"],
                     sigla(r["motore"], r["profondita"]),
                     tr("0 · vinta") if r["vinta"] else str(r["risultato"]),
                     str(r["mosse"]), str(r["esplorate"]),
                     f"{r['esplorate'] / max(1, r['mosse']):.1f}",
                     f"{r['secondi']:.3f}", f"{r['memoria_mb']:.3f}",
                     f"× {r['secondi'] / max(0.001, rapida):.1f}" if r["vinta"] else "—")
            for c, testo in enumerate(testi):
                item = QTableWidgetItem(testo)
                if c > 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 1:
                    item.setToolTip(tr(MOTORI[r["motore"]].nome))
                if r["vinta"] and rapida is not None and r["secondi"] == rapida:
                    item.setBackground(QColor(mescola(BG, ACCENT, 0.25)))
                self._tabella.setItem(i, c, item)
        testi = []
        for k, voce in enumerate(getattr(self, "_scelti", [])):
            testo = giudizio([r for r in self.righe if r["mazzo"] == k])
            if testo:
                testi.append(f"<p><b>{voce['nome']}</b> — {testo}</p>")
        self._giudizio.setText("".join(testi))

    def _rivedi(self):
        i = self._tabella.currentRow()
        if 0 <= i < len(self._ordinate):
            r = self._ordinate[i]
            self.replay_richiesto.emit(self._scelti[r["mazzo"]], r["motore"], r["profondita"])
