"""
ui/finestra_piano_analisi.py
============================
Strumenti → «Piano analisi partite…»: l'analisi automatica di più giochi in background.

:class:`FinestraPianoAnalisi` fa scegliere l'etichetta del piano, i giochi (tra quelli che
passano i filtri dell'elenco), quante partite giocare, il motore BT e il look-ahead;
``core.piano_analisi.avvisi_prima_dell_avvio`` dice quali giochi hanno altri parametri (che restano ai
valori di default) o non usano motore e look-ahead; :class:`PianoAnalisiInCorso` esegue
``core/piano_analisi.py`` in un thread e annuncia nella riga di stato ogni cambio di gioco.
Ogni analisi entra nel database partite con l'etichetta del piano, che lì è un filtro.
"""
from __future__ import annotations

import sys

from PyQt6.QtCore import QObject, Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from core import piano_analisi as pa
from core.motori_bt import MOTORI, scheda_motore
from core.lingua import tr
from ui.menu_spunte import menu_spunte, spunta_lista


class FinestraPianoAnalisi(QDialog):
    def __init__(self, giochi: dict, visibili: set, parent=None, precedente: dict | None = None,
                 etichetta: str | None = None, elenco=None):
        """`giochi`: tutti i moduli; `visibili`: i nomi che passano i filtri dell'elenco.
        `precedente`: le scelte di un piano da ripetere (``db_partite.scelte_del_piano``):
        i suoi giochi sono già spuntati e ne ripropone partite, motore e look-ahead;
        `etichetta`: l'etichetta proposta; `elenco`: il GameListPanel dei filtri, per il
        pulsante «Filtri…» (senza, il pulsante non c'è)."""
        super().__init__(parent)
        precedente = precedente or {}
        da_spuntare = set(precedente.get("giochi", ()))
        visibili = set(visibili) | da_spuntare
        self.setWindowTitle(tr("Piano analisi partite"))
        self.resize(760, 640)
        self.giochi = giochi
        self._elenco = elenco
        self._nascosti_dal_filtro = len(giochi) - len(giochi.keys() & visibili)

        lay = QVBoxLayout(self)
        spiega = QLabel(
            tr("Spunta i giochi da analizzare: si analizzano <b>in background</b>, uno dopo l'altro, "
               "e ogni analisi entra nel Database Partite con l'etichetta del piano. Lì il piano è "
               "un filtro, per confrontare i giochi analizzati insieme. I parametri che qui non "
               "si chiedono restano ai valori di default di ogni gioco."))
        spiega.setWordWrap(True)
        lay.addWidget(spiega)

        form = QFormLayout()
        self._etichetta = QLineEdit(etichetta or pa.etichetta_predefinita())
        self._etichetta.setToolTip(tr("Il nome con cui il piano si ritrova nel Database Partite. "
                                      "Con la stessa etichetta si aggiungono analisi allo stesso piano."))
        self._etichetta.textChanged.connect(self._aggiorna)
        form.addRow(tr("Etichetta del piano:"), self._etichetta)
        self._sp_partite = QSpinBox()
        self._sp_partite.setRange(1, 999_999)
        self._sp_partite.setValue(precedente.get("partite") or 100)
        self._sp_partite.setToolTip(tr("Quante partite (mazzi) per ogni livello di look-ahead di ogni gioco"))
        form.addRow(tr("Partite per gioco:"), self._sp_partite)
        self._cb_motore = QComboBox()
        for i, (mid, m) in enumerate(MOTORI.items()):
            self._cb_motore.addItem(f"{m.sigla} · {tr(m.nome)}", mid)
            self._cb_motore.setItemData(i, scheda_motore(mid), Qt.ItemDataRole.ToolTipRole)
        self._cb_motore.setCurrentIndex(
            max(0, self._cb_motore.findData(precedente.get("motore") or pa.MOTORE_PREDEFINITO)))
        self._cb_motore.setToolTip(tr("Il motore di backtracking dei giochi S_ del wizard "
                                      "(gli altri giochi giocano come sempre)"))
        form.addRow(tr("Motore BT:"), self._cb_motore)
        self._sp_lookahead = QSpinBox()
        self._sp_lookahead.setRange(1, 12)
        self._sp_lookahead.setValue(precedente.get("lookahead") or pa.LOOKAHEAD_PREDEFINITO)
        self._sp_lookahead.setToolTip(tr("Look-ahead massimo: si giocano i livelli da 1 a questo valore"))
        form.addRow(tr("Look-ahead massimo:"), self._sp_lookahead)
        # Ciclo sui ribaltamenti: si offre solo se tra i giochi scelti ce n'è uno con n_round
        self._riga_ribalt = QWidget()
        rl = QHBoxLayout(self._riga_ribalt)
        rl.setContentsMargins(0, 0, 0, 0)
        self._cb_ribalt = QCheckBox(tr("Cicla da"))
        self._cb_ribalt.setToolTip(
            tr("Ogni gioco con i ribaltamenti si analizza per ogni numero di ribaltamenti dal primo "
               "valore al secondo, sugli stessi mazzi; gli altri giochi non cambiano."))
        self._sp_rib_da = QSpinBox()
        self._sp_rib_a = QSpinBox()
        for sp in (self._sp_rib_da, self._sp_rib_a):
            sp.setRange(0, 99)
        rib = precedente.get("ribaltamenti")
        self._sp_rib_da.setValue(int(rib[0]) if rib else 0)
        self._sp_rib_a.setValue(int(rib[1]) if rib else 3)
        self._cb_ribalt.setChecked(bool(rib))
        self._sp_rib_da.valueChanged.connect(lambda v: (self._sp_rib_a.setMinimum(v),
                                                        self._sp_rib_a.value() < v and self._sp_rib_a.setValue(v)))
        self._sp_rib_a.setMinimum(self._sp_rib_da.value())
        self._cb_ribalt.toggled.connect(self._aggiorna)
        for w in (self._cb_ribalt, self._sp_rib_da, QLabel(tr("a", contesto="intervallo")), self._sp_rib_a, QLabel(tr("ribaltamenti"))):
            rl.addWidget(w)
        rl.addStretch()
        self._lbl_ribalt = QLabel(tr("Ribaltamenti:"))
        form.addRow(self._lbl_ribalt, self._riga_ribalt)
        lay.addLayout(form)

        intestazione = QHBoxLayout()
        intestazione.addWidget(QLabel(tr("Giochi (quelli che passano i filtri dell'elenco):")))
        intestazione.addStretch()
        if elenco is not None:
            b_filtri = QPushButton(tr("Filtri…"))
            b_filtri.setAutoDefault(False)
            b_filtri.setToolTip(tr("Le opzioni di Opzioni → Filtri giochi…: scegli quali giochi mostrare"))
            b_filtri.clicked.connect(self._apri_filtri)
            intestazione.addWidget(b_filtri)
        lay.addLayout(intestazione)
        self._cerca = QLineEdit()
        self._cerca.setPlaceholderText(tr("Cerca per nome…"))
        self._cerca.setClearButtonEnabled(True)
        self._cerca.textChanged.connect(self._filtra)
        lay.addWidget(self._cerca)
        self._lista = QListWidget()
        self._riempi(visibili, da_spuntare)
        self._lista.itemChanged.connect(self._aggiorna)
        menu_spunte(self._lista, lambda acceso: self._spunta_visibili(acceso))
        lay.addWidget(self._lista, 1)
        tutti = QHBoxLayout()
        for testo, acceso in ((tr("Tutti quelli in elenco"), True), (tr("Nessuno"), False)):
            b = QPushButton(testo)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _, a=acceso: self._spunta_visibili(a))
            tutti.addWidget(b)
        tutti.addStretch()
        lay.addLayout(tutti)

        self._lbl_totale = QLabel()
        self._lbl_totale.setWordWrap(True)
        lay.addWidget(self._lbl_totale)
        bottoni = QDialogButtonBox()
        self._btn_avvia = bottoni.addButton(tr("Avvia in background"),
                                            QDialogButtonBox.ButtonRole.AcceptRole)
        bottoni.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bottoni.accepted.connect(self._conferma)
        bottoni.rejected.connect(self.reject)
        lay.addWidget(bottoni)
        self._aggiorna()

    # ── elenco ────────────────────────────────────────────────────────
    def _riempi(self, visibili: set, spuntati: set):
        """Mette in lista i giochi che passano i filtri; sono spuntati quelli di `spuntati`."""
        self._lista.blockSignals(True)
        self._lista.clear()
        for nome in sorted(self.giochi.keys() & set(visibili)):
            item = QListWidgetItem(nome)
            item.setData(Qt.ItemDataRole.UserRole, nome)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if nome in spuntati
                               else Qt.CheckState.Unchecked)
            self._lista.addItem(item)
        self._lista.blockSignals(False)

    def _apri_filtri(self):
        """«Filtri…»: il pannello dei filtri dell'elenco giochi; poi si rifà la lista.
        I giochi già spuntati restano in lista anche se i nuovi filtri li escludono."""
        from ui.finestra_filtri import FinestraFiltri
        spuntati = set(self._scelti())
        FinestraFiltri(self._elenco, self).exec()
        visibili = self._elenco.nomi_visibili() | spuntati
        self._nascosti_dal_filtro = len(self.giochi) - len(self.giochi.keys() & visibili)
        self._riempi(visibili, spuntati)
        self._filtra(self._cerca.text())
        self._aggiorna()

    def _filtra(self, testo: str):
        testo = testo.strip().lower()
        for i in range(self._lista.count()):
            self._lista.item(i).setHidden(testo not in self._lista.item(i).text().lower())

    def _spunta_visibili(self, acceso: bool):
        """«Tutti» e «Nessuno» valgono per le sole voci che la ricerca lascia vedere."""
        stato = Qt.CheckState.Checked if acceso else Qt.CheckState.Unchecked
        for i in range(self._lista.count()):
            if not self._lista.item(i).isHidden():
                self._lista.item(i).setCheckState(stato)

    def _scelti(self) -> list[str]:
        return [self._lista.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self._lista.count())
                if self._lista.item(i).checkState() == Qt.CheckState.Checked]

    def _aggiorna(self, *_):
        if not hasattr(self, "_btn_avvia"):
            return
        n = len(self._scelti())
        testo = tr("{n} giochi scelti.", n=n)
        if self._nascosti_dal_filtro:
            testo += " " + tr("({nascosti_dal_filtro} esclusi dai filtri dell'elenco dei giochi.)",
                        nascosti_dal_filtro=self._nascosti_dal_filtro)
        self._lbl_totale.setText(testo)
        con_rib = [g for g in self._scelti() if pa.ha_ribaltamenti(self.giochi[g])]
        self._lbl_ribalt.setVisible(bool(con_rib))
        self._riga_ribalt.setVisible(bool(con_rib))
        if con_rib:
            self._sp_rib_da.setEnabled(self._cb_ribalt.isChecked())
            self._sp_rib_a.setEnabled(self._cb_ribalt.isChecked())
            self._cb_ribalt.setText(tr("Cicla ({n_con_rib} giochi) da", n_con_rib=len(con_rib)))
        self._btn_avvia.setEnabled(bool(n and self._etichetta.text().strip()))

    # ── scelte ────────────────────────────────────────────────────────
    def piano(self) -> dict:
        return {
            "etichetta": self._etichetta.text().strip(),
            "giochi": {nome: self.giochi[nome] for nome in self._scelti()},
            "partite": self._sp_partite.value(),
            "motore": self._cb_motore.currentData(),
            "lookahead": self._sp_lookahead.value(),
            "ribaltamenti": self._ribaltamenti_scelti(),
        }

    def _ribaltamenti_scelti(self) -> tuple[int, int] | None:
        """``(da, a)`` se il ciclo è acceso e almeno un gioco scelto ha i ribaltamenti, altrimenti None."""
        if self._cb_ribalt.isChecked() and any(pa.ha_ribaltamenti(self.giochi[g]) for g in self._scelti()):
            return (self._sp_rib_da.value(), self._sp_rib_a.value())
        return None

    def _conferma(self):
        """Prima dell'avvio dice quali giochi hanno altri parametri o non usano motore e look-ahead."""
        p = self.piano()
        schede = {nome: pa.caratteristiche(m) for nome, m in p["giochi"].items()}
        avvisi = pa.avvisi_prima_dell_avvio(schede, p.get("ribaltamenti"))
        if avvisi:
            riquadro = QMessageBox(QMessageBox.Icon.Question, tr("Piano analisi partite"),
                                   pa.avvisi_sommario(p, schede, avvisi), parent=self)
            riquadro.setDetailedText(pa.avvisi_dettaglio(avvisi))
            riquadro.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            riquadro.setDefaultButton(QMessageBox.StandardButton.Yes)
            if riquadro.exec() != QMessageBox.StandardButton.Yes:
                return
        self.accept()


class _LavoroPianoAnalisi(QThread):
    inizio_gioco = pyqtSignal(int, int, str)
    avanzamento = pyqtSignal(int, int, int, int)
    finito = pyqtSignal(object)
    errore = pyqtSignal(str)

    def __init__(self, piano: dict):
        super().__init__()
        self.piano = piano
        self.fermato = False
        self.esiti: list = []

    def run(self):
        p = self.piano
        intervallo = sys.getswitchinterval()
        sys.setswitchinterval(0.001)          # l'interfaccia resta pronta (vedi core/runner.py)
        try:
            self.esiti = pa.esegui_piano(
                p["giochi"], p["etichetta"], p["partite"], p["motore"], p["lookahead"],
                inizio_gioco=self.inizio_gioco.emit, progresso=self.avanzamento.emit,
                stop=lambda: self.fermato, ribaltamenti=p.get("ribaltamenti"))
            self.finito.emit(self.esiti)
        except Exception:
            import traceback
            self.errore.emit(traceback.format_exc())
        finally:
            sys.setswitchinterval(intervallo)


class PianoAnalisiInCorso(QObject):
    """Un piano di analisi in esecuzione: vive nella finestra principale e continua in background."""

    CHIAVE = "piano_analisi"
    #: la barra di avanzamento va da 0 a SCATTI per ogni gioco
    SCATTI = 1000

    def __init__(self, piano: dict, barra, parent, apri_database=None):
        """`apri_database(etichetta)`: apre il Database Partite filtrato sul piano."""
        super().__init__(parent)
        self._barra = barra
        self._apri_database = apri_database
        self._lavoro = _LavoroPianoAnalisi(piano)
        self._lavoro.inizio_gioco.connect(self._inizio_gioco)
        self._lavoro.avanzamento.connect(self._avanzamento)
        self._lavoro.finito.connect(self._finito)
        self._lavoro.errore.connect(self._errore)
        self._attivo = False
        self._gioco = ""
        self._fatte = 0
        self._totali = len(piano["giochi"]) * self.SCATTI
        self._etichetta = piano["etichetta"]

    def avvia(self):
        self._attivo = True
        self._mostra(tr("avvio…"))
        from ui import log_comandi
        log_comandi.durante_analisi(self._lavoro)   # il log non rallenti la finestra
        self._lavoro.start()

    def in_corso(self) -> bool:
        return self._attivo

    def ferma(self):
        self._lavoro.fermato = True
        self._barra.attivita(self.CHIAVE, tr("Piano «{etichetta}»: mi fermo dopo la partita "
                                "in corso…", etichetta=self._etichetta), self._fatte, self._totali, None)

    def chiudi(self):
        """Alla chiusura dell'applicazione: ferma e aspetta (le analisi fatte sono già nel database)."""
        self._lavoro.finito.disconnect()
        self._lavoro.fermato = True
        self._lavoro.wait()
        self._attivo = False

    def _mostra(self, testo: str):
        self._barra.attivita(self.CHIAVE, tr("Piano «{etichetta}»: {testo}", etichetta=self._etichetta, testo=testo),
                             self._fatte, self._totali, self.ferma)

    def _inizio_gioco(self, i: int, n: int, nome: str):
        self._gioco = tr("analizzo {nome} (gioco {i} di {n})", nome=nome, i=i, n=n)
        self._fatte = (i - 1) * self.SCATTI
        if not self._lavoro.fermato:
            self._mostra(self._gioco)

    def _avanzamento(self, i: int, n: int, valore: int, massimo: int):
        self._fatte = (i - 1) * self.SCATTI + (self.SCATTI * valore // massimo if massimo else 0)
        if not self._lavoro.fermato:
            self._mostra(self._gioco)

    def _finito(self, esiti: list):
        self._attivo = False
        fermato = self._lavoro.fermato
        registrate = sum(e.registrata for e in esiti)
        errori = [e for e in esiti if e.errore]
        totale = len(self._lavoro.piano["giochi"])
        messaggio = ((tr("Piano «{piano}» fermato: {registrate} analisi registrate su {totale} giochi",
                         piano=self._etichetta, registrate=registrate, totale=totale) if fermato else
                      tr("Piano «{piano}» finito: {registrate} analisi registrate su {totale} giochi",
                         piano=self._etichetta, registrate=registrate, totale=totale))
                     + (tr(", {n} con errori", n=len(errori)) if errori else "") + ".")
        azione = (tr("Apri Database Partite"), lambda: self._apri_database(self._etichetta)) \
            if self._apri_database and registrate else None
        self._barra.fine(self.CHIAVE, messaggio, azione)
        if errori:
            QMessageBox.warning(
                self.parent(), tr("Piano analisi partite"),
                messaggio + "\n\n" + "\n".join(f"{e.gioco}: {e.errore}" for e in errori))

    def _errore(self, testo: str):
        self._attivo = False
        self._barra.fine(self.CHIAVE, tr("Piano analisi partite non riuscito."))
        QMessageBox.critical(self.parent(), tr("Piano analisi partite"), testo)
