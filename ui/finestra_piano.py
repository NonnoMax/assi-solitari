"""
ui/finestra_piano.py
====================
«Piano confronto motori BT»: il confronto dei motori BT su più solitari, in background.

:class:`FinestraPiano` fa scegliere giochi, motori e impostazioni;
:class:`PianoInCorso` esegue ``tools/confronta_bt.py::confronta_piano`` in un
thread, annuncia nella riga di stato della finestra principale ogni cambio di
gioco e alla fine salva e mostra un unico report (Markdown, più il CSV con una
riga per partita) nella cartella dei report.
"""
from __future__ import annotations

import sys

from PyQt6.QtCore import QObject, Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QTextBrowser, QVBoxLayout,
)

from core import percorsi
from core.motori_bt import (MOTORI, motori_confronto, sbircia_scarti, sbircia_tallone,
                            scheda_motore)
from core.lingua import testi, tr, traduci
from tools import confronta_bt as cb
from tools import motore_gioco as mg
from ui.menu_spunte import menu_spunte, spunta_lista


def _spuntabile(testo: str, dato, spuntato: bool) -> QListWidgetItem:
    item = QListWidgetItem(testo)
    item.setData(Qt.ItemDataRole.UserRole, dato)
    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
    item.setCheckState(Qt.CheckState.Checked if spuntato else Qt.CheckState.Unchecked)
    return item


def _spuntati(lista: QListWidget) -> list:
    return [lista.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lista.count())
            if lista.item(i).checkState() == Qt.CheckState.Checked]


class FinestraPiano(QDialog):
    def __init__(self, giochi: dict, visibili: set, scelte: dict, parent=None):
        """`giochi`: tutti i moduli; `visibili`: i nomi che passano i filtri;
        `scelte`: motori, profondità, mazzi e seme di «Confronta motori BT» (o {})."""
        super().__init__(parent)
        self.setWindowTitle(tr("Piano confronto motori BT"))
        self.resize(820, 560)
        self.giochi = cb.giochi_confrontabili(giochi)

        lay = QVBoxLayout(self)
        spiega = QLabel(
            tr("Spunta i solitari: i motori scelti li giocano uno dopo l'altro, <b>in background</b>. "
               "La riga di stato in fondo alla finestra principale dice a che gioco si è arrivati; "
               "alla fine esce un unico report con i risultati di tutti."))
        spiega.setWordWrap(True)
        lay.addWidget(spiega)

        elenchi = QHBoxLayout()
        sinistra = QVBoxLayout()
        sinistra.addWidget(QLabel(tr("Solitari (quelli che passano i filtri):")))
        self._lista_giochi = QListWidget()
        for nome in sorted(self.giochi.keys() & visibili):
            self._lista_giochi.addItem(_spuntabile(nome, nome, False))
        self._lista_giochi.itemChanged.connect(self._aggiorna)
        sinistra.addWidget(self._lista_giochi)
        tutti = QHBoxLayout()
        for testo, stato in ((tr("Tutti"), Qt.CheckState.Checked), (tr("Nessuno"), Qt.CheckState.Unchecked)):
            b = QPushButton(testo)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _, s=stato: self._spunta_tutti(s))
            tutti.addWidget(b)
        tutti.addStretch()
        sinistra.addLayout(tutti)
        elenchi.addLayout(sinistra, 1)

        destra = QVBoxLayout()
        destra.addWidget(QLabel(tr("Motori:")))
        self._lista_motori = QListWidget()
        motori = scelte.get("motori") or motori_confronto()
        for m in MOTORI.values():
            item = _spuntabile(f"{m.sigla}  {tr(m.nome)}", m.id, m.id in motori)
            item.setToolTip(scheda_motore(m.id))
            self._lista_motori.addItem(item)
        self._lista_motori.itemChanged.connect(self._aggiorna)
        menu_spunte(self._lista_motori,
                    lambda acceso: spunta_lista(self._lista_motori, acceso))
        destra.addWidget(self._lista_motori)
        elenchi.addLayout(destra, 1)
        lay.addLayout(elenchi, 1)

        numeri = QHBoxLayout()

        def numero(etichetta, minimo, massimo, valore):
            numeri.addWidget(QLabel(etichetta))
            s = QSpinBox()
            s.setRange(minimo, massimo)
            s.setValue(valore)
            s.valueChanged.connect(self._aggiorna)
            numeri.addWidget(s)
            return s

        self._sp_partite = numero(tr("Mazzi per gioco:"), 1, 100_000, scelte.get("partite", 20))
        self._sp_seme = numero(tr("Primo seme:"), 0, 10_000_000, scelte.get("seme", 0))
        self._sp_da = numero(tr("Profondità da"), 1, 12, scelte.get("da", 1))
        self._sp_a = numero("a", 1, 12, scelte.get("a", 2))
        numeri.addStretch()
        self._sp_partite.setToolTip(tr("Quanti mazzi per ogni solitario: ognuno è giocato da tutti i motori"))
        lay.addLayout(numeri)

        opzioni = QHBoxLayout()
        self._chk_sbircia = QCheckBox(tr("Sbircia il tallone"))
        self._chk_sbircia.setChecked(sbircia_tallone())
        self._chk_scarti = QCheckBox(tr("Sbircia gli scarti"))
        self._chk_scarti.setChecked(sbircia_scarti())
        self._chk_memoria = QCheckBox(tr("Misura il picco di memoria (2–3× più lento)"))
        for w in (self._chk_sbircia, self._chk_scarti, self._chk_memoria):
            opzioni.addWidget(w)
        opzioni.addStretch()
        lay.addLayout(opzioni)

        self._lbl_totale = QLabel()
        lay.addWidget(self._lbl_totale)
        bottoni = QDialogButtonBox()
        self._btn_avvia = bottoni.addButton(tr("Avvia in background"),
                                            QDialogButtonBox.ButtonRole.AcceptRole)
        bottoni.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bottoni.accepted.connect(self.accept)
        bottoni.rejected.connect(self.reject)
        lay.addWidget(bottoni)
        self._aggiorna()

    def _spunta_tutti(self, stato):
        for i in range(self._lista_giochi.count()):
            self._lista_giochi.item(i).setCheckState(stato)

    def _aggiorna(self, *_):
        if not hasattr(self, "_btn_avvia"):
            return
        p = self.piano()
        n, m = len(p["giochi"]), len(p["motori"])
        partite = n * p["partite"] * len(cb.combinazioni(p["motori"], p["profondita"]))
        self._lbl_totale.setText(tr("{n} solitari, {m} motori: {partite} partite in tutto.",
                                    n=n, m=m, partite=partite))
        self._btn_avvia.setEnabled(bool(n and m))

    def piano(self) -> dict:
        da, a = sorted((self._sp_da.value(), self._sp_a.value()))
        return {
            "giochi": {nome: self.giochi[nome] for nome in _spuntati(self._lista_giochi)},
            "motori": _spuntati(self._lista_motori),
            "profondita": list(range(da, a + 1)),
            "partite": self._sp_partite.value(),
            "seme": self._sp_seme.value(),
            "opzioni": {"sbircia": self._chk_sbircia.isChecked(),
                        "sbircia_scarti": self._chk_scarti.isChecked(),
                        "misura_memoria": self._chk_memoria.isChecked()},
        }


class _LavoroPiano(QThread):
    inizio_gioco = pyqtSignal(int, int, str)
    avanzamento = pyqtSignal(int, int)
    finito = pyqtSignal(object)
    errore = pyqtSignal(str)

    def __init__(self, piano: dict):
        super().__init__()
        self.piano = piano
        self.fermato = False
        self.esiti = None

    def run(self):
        p = self.piano
        intervallo = sys.getswitchinterval()
        sys.setswitchinterval(0.001)          # l'interfaccia resta pronta (vedi core/runner.py)
        try:
            self.esiti = cb.confronta_piano(
                p["giochi"], p["motori"], p["profondita"], p["partite"], p["seme"],
                inizio_gioco=self.inizio_gioco.emit, avanzamento=self.avanzamento.emit,
                stop=lambda: self.fermato, **p["opzioni"])
            self.finito.emit(self.esiti)
        except Exception:
            import traceback
            self.errore.emit(traceback.format_exc())
        finally:
            sys.setswitchinterval(intervallo)


class FinestraProposte(QDialog):
    """Dopo un piano: in quali giochi mettere il motore migliore come predefinito."""

    TITOLI = testi(("Gioco", "Motore", "In uso", "Vinte %", "Risultato", "Mazzi meglio / peggio",
                    "Differenza", "Tempo"))

    def __init__(self, proposte: list[dict], giochi: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Installa i motori migliori"))
        self.resize(980, 520)
        self._proposte, self._giochi = proposte, giochi
        lay = QVBoxLayout(self)
        spiega = QLabel(
            tr("I giochi in cui un motore ha battuto il <b>motore standard</b> (secondo valore delle "
               "colonne). Sono spuntati quelli con una differenza <b>sicura</b>, tenendo conto di "
               "quanti motori sono stati provati, e al massimo {lentezza_massima} volte più lenti. "
               "Il motore installato è quello delle simulazioni: la profondità resta «Look-ahead Max».",
               lentezza_massima=cb.LENTEZZA_MASSIMA))
        spiega.setWordWrap(True)
        lay.addWidget(spiega)
        self._tabella = t = QTableWidget(len(proposte), len(self.TITOLI))
        t.setHorizontalHeaderLabels(traduci(self.TITOLI))
        t.verticalHeader().hide()
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        for r, p in enumerate(proposte):
            top, rif = p["top"], p["modello"]
            in_uso = mg.motore_installato(giochi[p["nome"]])
            testi = (p["nome"], cb.sigla(top["motore"], top["profondita"]), MOTORI[in_uso].sigla,
                     f"{top['perc_vinte']:.1f} / {rif['perc_vinte']:.1f}",
                     f"{top['risultato_medio']:.2f} / {rif['risultato_medio']:.2f}",
                     f"{p['meglio']} / {p['peggio']}",
                     tr("sicura") if p["sicuro"] else tr("può essere il caso"), f"× {p['lentezza']:.1f}")
            for c, testo in enumerate(testi):
                t.setItem(r, c, QTableWidgetItem(testo))
            t.item(r, 1).setToolTip(scheda_motore(top["motore"]))
            nome = t.item(r, 0)
            if in_uso == top["motore"]:
                nome.setText(tr("{nome} (già in uso)", nome=p['nome']))
                nome.setFlags(Qt.ItemFlag.ItemIsEnabled)
            else:
                nome.setFlags(nome.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                nome.setCheckState(Qt.CheckState.Checked if p["consigliato"]
                                   else Qt.CheckState.Unchecked)
        t.resizeColumnsToContents()
        t.itemChanged.connect(self._aggiorna)
        lay.addWidget(t)
        lay.addWidget(QLabel(tr("Il file di ogni gioco viene salvato prima in backup_giochi/ "
                                "(si annulla da File → File salvati…).")))
        bottoni = QDialogButtonBox()
        self._btn = bottoni.addButton("", QDialogButtonBox.ButtonRole.AcceptRole)
        bottoni.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bottoni.accepted.connect(self.accept)
        bottoni.rejected.connect(self.reject)
        lay.addWidget(bottoni)
        self._aggiorna()

    def scelti(self) -> list[dict]:
        return [p for r, p in enumerate(self._proposte)
                if self._tabella.item(r, 0).flags() & Qt.ItemFlag.ItemIsUserCheckable
                and self._tabella.item(r, 0).checkState() == Qt.CheckState.Checked]

    def _aggiorna(self, *_):
        n = len(self.scelti())
        self._btn.setText(tr("Installa in 1 gioco") if n == 1 else tr("Installa in {n} giochi", n=n))
        self._btn.setEnabled(n > 0)

    def installa(self) -> tuple[list[str], list[str]]:
        """Installa i motori spuntati: (giochi fatti, errori)."""
        fatti, errori = [], []
        for p in self.scelti():
            try:
                mg.installa_motore(self._giochi[p["nome"]], p["top"]["motore"], migliore=True)
                fatti.append(p["nome"])
            except Exception as e:             # noqa: BLE001 — un gioco non ferma gli altri
                errori.append(f"{p['nome']}: {e}")
        return fatti, errori


class FinestraReport(QDialog):
    #: motore cambiato nel gioco del modulo: la finestra principale lo rilegge
    motore_installato = pyqtSignal(object)

    def __init__(self, testo: str, percorso: str, parent=None, esiti=(), giochi=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Report del piano di confronto"))
        self.resize(1100, 720)
        lay = QVBoxLayout(self)
        vista = QTextBrowser()
        vista.setMarkdown(testo)
        lay.addWidget(vista)
        dove = QLabel(tr("Salvato in {cartella} (accanto, il CSV con ogni partita).", cartella=percorsi.mostra(percorso)))
        dove.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(dove)
        self._giochi = dict(giochi or {})
        self._proposte = cb.proposte_motori(list(esiti))
        self._btn_motori = QPushButton(tr("Installa i motori migliori…"))
        self._btn_motori.setAutoDefault(False)
        self._btn_motori.setEnabled(bool(self._proposte))
        self._btn_motori.setToolTip(
            tr("Sceglie in quali giochi le simulazioni useranno il motore migliore del piano")
            if self._proposte else tr("In nessun gioco un motore ha battuto il motore standard "
                                      "(o il modello non era nel piano)"))
        self._btn_motori.clicked.connect(self._installa)
        riga = QHBoxLayout()
        riga.addStretch()
        riga.addWidget(self._btn_motori)
        lay.addLayout(riga)

    def _installa(self):
        finestra = FinestraProposte(self._proposte, self._giochi, self)
        if finestra.exec() != QDialog.DialogCode.Accepted:
            return
        fatti, errori = finestra.installa()
        for nome in fatti:
            modulo = self._giochi[nome]
            self.motore_installato.emit(modulo)
            self._giochi[nome] = _riletto(modulo)
        testo = tr("Motore installato in {n_fatti} giochi.", n_fatti=len(fatti)) if len(fatti) != 1 \
            else tr("Motore installato in {fatti}.", fatti=fatti[0])
        if errori:
            QMessageBox.warning(self, tr("Installa i motori migliori"),
                                testo + tr("\n\nNon fatti:\n") + "\n".join(errori))
        else:
            QMessageBox.information(self, tr("Installa i motori migliori"), testo)


def _riletto(modulo):
    """Il gioco riletto dal suo file, dopo il cambio di motore."""
    from core import giochi_installati
    nome = giochi_installati.nome_file(modulo)
    return giochi_installati.esegui(giochi_installati.percorso(nome) or modulo.__file__)


class PianoInCorso(QObject):
    """Un piano in esecuzione: vive nella finestra principale, così continua anche se
    si chiude «Confronta motori BT»."""

    CHIAVE = "piano"
    #: dal report: motore cambiato nel gioco del modulo
    motore_installato = pyqtSignal(object)

    def __init__(self, piano: dict, barra, parent):
        super().__init__(parent)
        self._barra = barra
        self._lavoro = _LavoroPiano(piano)
        self._lavoro.inizio_gioco.connect(self._inizio_gioco)
        self._lavoro.avanzamento.connect(self._avanzamento)
        self._lavoro.finito.connect(self._finito)
        self._lavoro.errore.connect(self._errore)
        self._attivo = False
        self._gioco = ""
        self._fatte = 0
        self._totali = (len(piano["giochi"]) * piano["partite"]
                        * len(cb.combinazioni(piano["motori"], piano["profondita"])))
        self.report = None

    def avvia(self):
        self._attivo = True
        self._mostra(tr("Piano confronto motori BT: avvio…"))
        self._lavoro.start()

    def in_corso(self) -> bool:
        return self._attivo

    def ferma(self):
        self._lavoro.fermato = True
        self._mostra(tr("Piano confronto motori BT: mi fermo dopo la mossa in corso…"))

    def chiudi(self):
        """Alla chiusura dell'applicazione: ferma, aspetta e salva quello che c'è."""
        self._lavoro.finito.disconnect()
        self._lavoro.fermato = True
        self._lavoro.wait()
        self._attivo = False
        if self._lavoro.esiti:
            cb.salva_piano(self._lavoro.piano, self._lavoro.esiti, True)

    def _mostra(self, testo: str):
        self._barra.attivita(self.CHIAVE, testo, self._fatte, self._totali, self.ferma)

    def _inizio_gioco(self, i: int, n: int, nome: str):
        self._gioco = tr("inizio l'analisi di {nome} (gioco {i} di {n})", nome=nome, i=i, n=n)
        self._mostra(tr("Piano confronto motori BT: {gioco}", gioco=self._gioco))

    def _avanzamento(self, fatte: int, totali: int):
        self._fatte = fatte
        if not self._lavoro.fermato:
            self._mostra(tr("Piano confronto motori BT: {gioco}", gioco=self._gioco))

    def _finito(self, esiti: list):
        self._attivo = False
        fermato = self._lavoro.fermato
        try:
            testo, percorso = cb.salva_piano(self._lavoro.piano, esiti, fermato)
        except OSError as e:
            self._errore(tr("Il report non si salva: {errore}", errore=e))
            return
        self.report = percorso
        errori = sum(bool(e["errore"]) for e in esiti)
        fatti, totale = len(esiti), len(self._lavoro.piano["giochi"])
        messaggio = ((tr("Piano confronto motori BT fermato: {giochi} di {totale} giochi", giochi=fatti, totale=totale)
                      if fermato else
                      tr("Piano confronto motori BT finito: {giochi} di {totale} giochi", giochi=fatti, totale=totale))
                     + (tr(", {n} con errori", n=errori) if errori else "") + ".")
        finestra = FinestraReport(testo, percorso, self.parent(), esiti,
                                  self._lavoro.piano["giochi"])
        finestra.motore_installato.connect(self.motore_installato)
        self._barra.fine(self.CHIAVE, messaggio, (tr("Apri report"), finestra.show))
        finestra.show()

    def _errore(self, testo: str):
        self._attivo = False
        self._barra.fine(self.CHIAVE, tr("Piano confronto motori BT non riuscito."))
        QMessageBox.critical(self.parent(), tr("Piano confronto motori BT"), testo)
