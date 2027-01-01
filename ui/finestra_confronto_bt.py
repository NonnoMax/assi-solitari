"""
ui/finestra_confronto_bt.py
===========================
Strumenti → «Confronta motori BT…»: gioca gli stessi mazzi con motori di ricerca e
profondità diversi (``core/motori_bt.py``) e ne confronta i risultati.

Il lavoro lo fa ``tools/confronta_bt.py::confronta`` in un thread; la finestra
mostra il riepilogo (una riga per motore × profondità, con il confronto mazzo per
mazzo con la prima riga) e la tabella mazzo per mazzo, dove un doppio clic apre
quel mazzo in «Gioca una partita…» con quel motore, per vedere dove le scelte
divergono (passo passo, ← e →).

Ogni combinazione ha una sigla di pari lunghezza (``core.motori_bt.sigla``:
«BTR·2» = BT con rollout, profondità 2), così le colonne restano strette. La riga
migliore del riepilogo (più vittorie, poi risultato medio più basso, poi meno
tempo) è evidenziata, con il test di McNemar sulle vittorie contro il modello del
gioco; «Installa nel gioco» (Ctrl+I) fa giocare le simulazioni del gioco con il
motore della riga scelta (``tools/motore_gioco.py``).
"""
from __future__ import annotations

import os

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QComboBox, QSpinBox, QListWidget,
    QListWidgetItem, QPushButton, QProgressBar, QLabel, QTabWidget, QTableWidget,
    QTableWidgetItem, QHeaderView, QFileDialog, QMessageBox, QAbstractItemView, QCheckBox,
)

from core import impostazioni, percorsi
from core.motori_bt import (MOTORI, motori_confronto, sbircia_scarti, sbircia_tallone,
                            scheda_motore, sigla)
from core.statistiche import ALFA
from core.lingua import tr
from tools import confronta_bt as cb
from tools.confronta_bt import confronto_vittorie, migliore_voce
from tools import motore_gioco as mg
from ui.icone import icona
from ui.menu_spunte import menu_spunte, spunta_lista
from ui.palette import ACCENT, ACCENT2, WARN, MUTED, BG, mescola


class _Lavoro(QThread):
    avanzamento = pyqtSignal(int, int, object)
    finito = pyqtSignal(object)
    errore = pyqtSignal(str)

    def __init__(self, modulo, motori, profondita, partite, seme, carte, opzioni: dict):
        super().__init__()
        self.args = (modulo, motori, profondita, partite, seme, carte)
        #: sbircia, sbircia_scarti, misura_memoria
        self.opzioni = opzioni
        self._stop = False

    def ferma(self):
        self._stop = True

    def run(self):
        try:
            righe = cb.confronta(*self.args, avanzamento=lambda f, t, r: self.avanzamento.emit(f, t, r),
                                 stop=lambda: self._stop, **self.opzioni)
            self.finito.emit(righe)
        except Exception:
            import traceback
            self.errore.emit(traceback.format_exc())


def _p(p: float) -> str:
    """«= 0.042» o «< 0.001», per un testo in HTML."""
    return "&lt; 0.001" if p < 0.001 else f"= {p:.3f}"


class FinestraConfrontoBT(QDialog):
    #: il motore delle simulazioni di un gioco è cambiato (il modulo vecchio):
    #: la finestra principale ricarica il gioco
    motore_installato = pyqtSignal(object)
    #: «Piano confronto motori BT»
    piano_richiesto = pyqtSignal(object)

    def __init__(self, giochi: dict, scelto=None, parent=None, elenco=None, barra=None):
        """`elenco`: il GameListPanel, i cui filtri valgono anche per la scelta del gioco.
        `barra`: la riga di stato della finestra principale (ui/barra_stato.py)."""
        super().__init__(parent)
        self._elenco = elenco
        self._barra_stato = barra
        self.setWindowTitle(tr("Confronta motori BT"))
        self.resize(1150, 720)
        self.giochi = cb.giochi_confrontabili(giochi)
        self.righe: list[dict] = []
        self._lavoro = None

        lay = QVBoxLayout(self)
        spiega = QLabel(
            tr("Gioca <b>gli stessi mazzi</b> con ogni motore e profondità: le differenze vengono "
               "solo dal modo di cercare la mossa. I numeri sono il risultato della partita "
               "(nei giochi del wizard le carte rimaste): 0 = vittoria, più basso è meglio. "
               "«Meglio/pari/peggio» confronta mazzo per mazzo con la prima riga. La riga "
               "<b>★ evidenziata</b> è la scelta migliore; «Installa nel gioco» (Ctrl+I) fa "
               "giocare le simulazioni con il motore della riga selezionata. Doppio clic su un "
               "risultato in «Mazzo per mazzo» apre quella partita a mano con quel motore."))
        spiega.setWordWrap(True)
        lay.addWidget(spiega)

        alto = QHBoxLayout()
        form = QFormLayout()
        self._cb_gioco = QComboBox()
        self._cb_gioco.addItems(self._nomi_giochi())
        nome_scelto = getattr(scelto, "GIOCO_INFO", {}).get("nome")
        if self._cb_gioco.findText(nome_scelto or "") >= 0:
            self._cb_gioco.setCurrentText(nome_scelto)
        self._cb_gioco.currentIndexChanged.connect(self._gioco_cambiato)
        riga_gioco = QHBoxLayout()
        riga_gioco.addWidget(self._cb_gioco, 1)
        self._btn_filtri = QPushButton(tr("Filtri…"))
        self._btn_filtri.setAutoDefault(False)
        self._btn_filtri.setToolTip(tr("Cambia i filtri dei giochi (come Opzioni → Filtri giochi…)"))
        self._btn_filtri.clicked.connect(self._apri_filtri)
        self._btn_filtri.setVisible(elenco is not None)
        riga_gioco.addWidget(self._btn_filtri)
        form.addRow(tr("Gioco:"), riga_gioco)
        self._lbl_filtro = QLabel()
        self._lbl_filtro.setStyleSheet(f"color: {MUTED};")
        form.addRow("", self._lbl_filtro)
        self._sp_partite = QSpinBox()
        self._sp_partite.setRange(1, 100_000)
        self._sp_partite.setValue(20)
        self._sp_partite.setToolTip(tr("Quanti mazzi: ognuno è giocato da tutti i motori"))
        form.addRow(tr("Mazzi:"), self._sp_partite)
        self._sp_seme = QSpinBox()
        self._sp_seme.setRange(0, 10_000_000)
        self._sp_seme.setToolTip(tr("Seme del primo mazzo: con lo stesso seme si rigiocano gli stessi mazzi"))
        form.addRow(tr("Primo seme:"), self._sp_seme)
        prof = QHBoxLayout()
        self._sp_da, self._sp_a = QSpinBox(), QSpinBox()
        for s in (self._sp_da, self._sp_a):
            s.setRange(1, 12)
            prof.addWidget(s)
        self._sp_da.setPrefix(tr("da "))
        self._sp_a.setPrefix(tr("a ", contesto="intervallo"))
        self._sp_da.setToolTip(tr("Profondità (look-ahead) da provare per i motori che la usano"))
        form.addRow(tr("Profondità:"), prof)
        self._cb_carte = QComboBox()
        self._lbl_carte = QLabel(tr("Carte:"))
        form.addRow(self._lbl_carte, self._cb_carte)
        self._chk_sbircia = QCheckBox(tr("Sbircia il tallone"))
        self._chk_sbircia.setChecked(sbircia_tallone())
        self._chk_sbircia.setToolTip(
            tr("L'opzione generale (menu Opzioni): acceso, le ricerche conoscono l'ordine delle "
               "carte coperte del tallone; spento, non guardano oltre una pescata (i motori Monte "
               "Carlo, il rollout e PIM giocano su talloni rimescolati). Cambiarla qui la cambia "
               "anche per le simulazioni"))
        self._chk_sbircia.toggled.connect(lambda v: impostazioni.imposta("sbircia_tallone", bool(v)))
        self._chk_scarti = QCheckBox(tr("Sbircia gli scarti"))
        self._chk_scarti.setChecked(sbircia_scarti())
        self._chk_scarti.setToolTip(
            tr("L'opzione generale (menu Opzioni), per i giochi con un pozzo degli scarti che "
               "torna nel tallone (Klondike, Canfield): acceso, le ricerche ricordano le carte "
               "del pozzo sotto quella in cima; spento, scoprirne una è una sorpresa e dopo un "
               "riciclo l'ordine del tallone è ignoto. Cambiarla qui la cambia anche per le "
               "simulazioni"))
        self._chk_scarti.toggled.connect(lambda v: impostazioni.imposta("sbircia_scarti", bool(v)))
        self._chk_memoria = QCheckBox(tr("Misura il picco di memoria (2–3× più lento)"))
        self._chk_memoria.setToolTip(
            tr("Acceso: la colonna Memoria è il picco misurato durante ogni partita "
               "(tracemalloc). Spento: è una stima veloce di quanto occupano, a fine partita, "
               "la memoria e le posizioni viste del motore"))
        opzioni = QHBoxLayout()
        for w in (self._chk_sbircia, self._chk_scarti, self._chk_memoria):
            opzioni.addWidget(w)
        opzioni.addStretch()
        form.addRow(tr("Opzioni:"), opzioni)
        alto.addLayout(form)

        self._lista = QListWidget()
        self._lista.setToolTip(tr("I motori da confrontare (passa sopra un motore per pro e contro). "
                                  "Quelli spuntati all'apertura si scelgono in Opzioni → «Motori del "
                                  "confronto…»"))
        predefiniti = motori_confronto()
        for m in MOTORI.values():
            item = QListWidgetItem(f"{m.sigla}  {tr(m.nome)}")
            item.setData(Qt.ItemDataRole.UserRole, m.id)
            item.setToolTip(scheda_motore(m.id))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if m.id in predefiniti else Qt.CheckState.Unchecked)
            self._lista.addItem(item)
        self._lista.setMaximumHeight(190)
        menu_spunte(self._lista, lambda acceso: spunta_lista(self._lista, acceso))
        alto.addWidget(self._lista, 1)
        lay.addLayout(alto)

        bottoni = QHBoxLayout()
        self._btn_avvia = QPushButton(icona("avvia"), tr("Avvia"))
        self._btn_avvia.clicked.connect(self.avvia)
        self._btn_ferma = QPushButton(tr("Ferma"))
        self._btn_ferma.clicked.connect(self.ferma)
        self._btn_ferma.setEnabled(False)
        self._btn_csv = QPushButton(icona("salva"), tr("Salva CSV…"))
        self._btn_csv.setToolTip(tr("Una riga per partita: mazzo, seme, motore, profondità, risultato…"))
        self._btn_csv.clicked.connect(self.salva_csv)
        self._btn_csv.setEnabled(False)
        self._btn_installa = QPushButton(tr("Installa nel gioco"))
        self._btn_installa.setToolTip(
            tr("Le simulazioni del gioco useranno il motore della riga selezionata nel riepilogo "
               "(senza selezione: la riga ★). Ctrl+I"))
        self._btn_installa.clicked.connect(self.installa_motore)
        self._btn_installa.setEnabled(False)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self.installa_motore)
        self._btn_piano = QPushButton(tr("Piano confronto motori BT"))
        self._btn_piano.setToolTip(tr("Confronta i motori su più solitari, in background, con un "
                                      "unico report alla fine"))
        self._btn_piano.clicked.connect(lambda: self.piano_richiesto.emit(self))
        self._barra = QProgressBar()
        self._stato = QLabel()
        for w in (self._btn_avvia, self._btn_ferma, self._btn_csv, self._btn_installa, self._btn_piano):
            bottoni.addWidget(w)
        bottoni.addWidget(self._barra, 1)
        lay.addLayout(bottoni)
        lay.addWidget(self._stato)

        self._schede = QTabWidget()
        self._riepilogo = QTableWidget()
        self._riepilogo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._riepilogo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._riepilogo.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._riepilogo.itemSelectionChanged.connect(self._aggiorna_installa)
        self._schede.addTab(self._riepilogo, tr("Riepilogo"))
        self._dettaglio = QTableWidget()
        self._dettaglio.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._dettaglio.cellDoubleClicked.connect(self._apri_partita)
        self._schede.addTab(self._dettaglio, tr("Mazzo per mazzo"))
        lay.addWidget(self._schede, 1)
        self._lbl_migliore = QLabel()
        self._lbl_migliore.setWordWrap(True)
        self._lbl_migliore.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self._lbl_migliore)
        legenda = QLabel(tr("Sigle: ") + " · ".join(f"<b>{m.sigla}</b> {tr(m.nome)}" for m in MOTORI.values())
                         + tr(". Dopo il punto la profondità (look-ahead)."))
        legenda.setWordWrap(True)
        legenda.setStyleSheet(f"color: {MUTED};")
        lay.addWidget(legenda)
        self._voci: list[dict] = []
        self._aggiorna_nota_filtro()
        self._gioco_cambiato()

    # ── impostazioni ──────────────────────────────────────────────────
    def _nomi_giochi(self) -> list[str]:
        """I giochi confrontabili che passano i filtri dell'elenco principale."""
        if self._elenco is None:
            return sorted(self.giochi)
        return sorted(self.giochi.keys() & self._elenco.nomi_visibili())

    def _apri_filtri(self):
        from ui.finestra_filtri import FinestraFiltri
        FinestraFiltri(self._elenco, self).exec()
        self._aggiorna_giochi()

    def _aggiorna_giochi(self):
        """Rifà la scelta del gioco dopo un cambio di filtri; se il gioco scelto
        resta, restano anche le sue impostazioni."""
        prima = self._cb_gioco.currentText()
        self._cb_gioco.blockSignals(True)
        self._cb_gioco.clear()
        self._cb_gioco.addItems(self._nomi_giochi())
        if self._cb_gioco.findText(prima) >= 0:
            self._cb_gioco.setCurrentText(prima)
        self._cb_gioco.blockSignals(False)
        self._aggiorna_nota_filtro()
        if self._cb_gioco.currentText() != prima:
            self._gioco_cambiato()

    def _aggiorna_nota_filtro(self):
        """Sotto la scelta del gioco: quanti ne restano, se i filtri ne nascondono."""
        mostrati, totale = self._cb_gioco.count(), len(self.giochi)
        if not mostrati:
            testo = tr("Nessun gioco confrontabile con i filtri attivi.")
        else:
            testo = tr("Filtri attivi: {mostrati} giochi di {totale}.", mostrati=mostrati, totale=totale)
        self._lbl_filtro.setText(testo)
        self._lbl_filtro.setVisible(mostrati < totale)

    def _modulo(self):
        return self.giochi.get(self._cb_gioco.currentText())

    def _gioco_cambiato(self):
        mod = self._modulo()
        info = getattr(mod, "GIOCO_INFO", {})
        lk = next((p for p in info.get("input", []) if p.get("chiave") == "lookahead_max"), {})
        d = int(lk.get("default", 2))
        self._sp_da.setValue(max(1, d - 1))
        self._sp_a.setValue(d)
        param = next((p for p in info.get("input", []) if p.get("chiave") == "mazzo"), None)
        self._cb_carte.clear()
        if param:
            self._cb_carte.addItems(param.get("opzioni", [tr("40 carte"), tr("52 carte")]))
            self._cb_carte.setCurrentText(param.get("default", "52 carte"))
        self._cb_carte.setVisible(bool(param))
        self._lbl_carte.setVisible(bool(param))
        self._segna_in_uso()

    def _segna_in_uso(self):
        """Nella lista dei motori, quello con cui il gioco gioca le simulazioni."""
        mod = self._modulo()
        in_uso = mg.motore_installato(mod) if mod is not None else "gioco"
        for i in range(self._lista.count()):
            item = self._lista.item(i)
            m = MOTORI[item.data(Qt.ItemDataRole.UserRole)]
            item.setText(f"{m.sigla}  {tr(m.nome)}" + (tr("   ← usato dalle simulazioni") if m.id == in_uso else ""))

    def _motori(self) -> list[str]:
        return [self._lista.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self._lista.count())
                if self._lista.item(i).checkState() == Qt.CheckState.Checked]

    # ── lavoro ────────────────────────────────────────────────────────
    def avvia(self):
        mod, motori = self._modulo(), self._motori()
        if mod is None or not motori:
            QMessageBox.information(self, tr("Confronta motori BT"), tr("Scegli un gioco e almeno un motore."))
            return
        da, a = sorted((self._sp_da.value(), self._sp_a.value()))
        self._parametri = (mod, motori, list(range(da, a + 1)), self._sp_partite.value(),
                           self._sp_seme.value(), self._cb_carte.currentText() or None)
        self.righe = []
        self._mostra()
        self._btn_installa.setEnabled(False)
        self._opzioni = {"sbircia": self._chk_sbircia.isChecked(),
                         "sbircia_scarti": self._chk_scarti.isChecked(),
                         "misura_memoria": self._chk_memoria.isChecked()}
        self._lavoro = _Lavoro(*self._parametri, dict(self._opzioni))
        self._lavoro.avanzamento.connect(self._avanzamento)
        self._lavoro.finito.connect(self._finito)
        self._lavoro.errore.connect(self._errore)
        self._btn_avvia.setEnabled(False)
        self._btn_filtri.setEnabled(False)
        self._btn_ferma.setEnabled(True)
        self._btn_csv.setEnabled(False)
        self._stato.setText(tr("Confronto in corso…"))
        self._nome_in_corso = self._cb_gioco.currentText()
        self._notifica(tr("Confronto motori di {nome_in_corso} in corso…", nome_in_corso=self._nome_in_corso))
        self._lavoro.start()

    def impostazioni_correnti(self) -> dict:
        """Le scelte della finestra, da cui parte il piano di confronto."""
        da, a = sorted((self._sp_da.value(), self._sp_a.value()))
        return {"motori": self._motori(), "da": da, "a": a, "partite": self._sp_partite.value(),
                "seme": self._sp_seme.value()}

    def _notifica(self, testo, fatte=None, totali=None):
        """Il confronto in corso nella riga di stato della finestra principale."""
        if self._barra_stato is not None:
            self._barra_stato.attivita(f"confronto-{id(self)}", testo, fatte, totali, self.ferma)

    def ferma(self):
        if self._lavoro is not None:
            self._lavoro.ferma()
            self._stato.setText(tr("Fermo il confronto alla fine della partita in corso…"))

    def _avanzamento(self, fatte, totali, riga):
        self.righe.append(riga)
        self._barra.setMaximum(totali)
        self._barra.setValue(fatte)
        self._notifica(tr("Confronto motori di {nome_in_corso}: {fatte} partite di {totali}",
                          nome_in_corso=self._nome_in_corso, fatte=fatte, totali=totali),
                       fatte, totali)
        n_combo = max(1, len(cb.combinazioni(self._parametri[1], self._parametri[2])))
        if fatte % n_combo == 0:            # un mazzo completo: si aggiornano le tabelle
            self._mostra()

    def _finito(self, righe):
        self.righe = righe
        self._lavoro = None
        self._btn_avvia.setEnabled(True)
        self._btn_filtri.setEnabled(True)
        self._btn_ferma.setEnabled(False)
        self._btn_csv.setEnabled(bool(righe))
        self._aggiorna_installa()
        mazzi = len({r["mazzo"] for r in righe})
        o = self._opzioni
        dettagli = ", ".join((
            tr("tallone sbirciato") if o["sbircia"] else tr("tallone coperto"),
            tr("scarti ricordati") if o["sbircia_scarti"] else tr("scarti non ricordati"),
            tr("memoria: picco misurato") if o["misura_memoria"] else tr("memoria: stima")))
        self._stato.setText(tr("Fatto: {n_righe} partite su {mazzi} mazzi ({dettagli}).",
                               n_righe=len(righe), mazzi=mazzi, dettagli=dettagli))
        self._mostra()
        if self._barra_stato is not None:
            self._barra_stato.fine(
                f"confronto-{id(self)}",
                tr("Confronto motori di {nome_in_corso} finito: {n_righe} partite.",
                   nome_in_corso=self._nome_in_corso, n_righe=len(righe)),
                (tr("Mostra"), self._riporta_davanti))

    def _riporta_davanti(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _errore(self, testo):
        self._finito(self.righe)
        QMessageBox.critical(self, tr("Confronta motori BT"), testo)

    def closeEvent(self, e):
        if self._lavoro is not None:
            self._lavoro.ferma()
            self._lavoro.wait(5000)
        super().closeEvent(e)

    # ── tabelle ───────────────────────────────────────────────────────
    @staticmethod
    def _cella(testo, allinea_destra=True, colore=None, grassetto=False):
        item = QTableWidgetItem(testo)
        if allinea_destra:
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if colore:
            item.setForeground(QColor(colore))
        if grassetto:
            f = item.font()
            f.setBold(True)
            item.setFont(f)
        return item

    def _mostra(self):
        # solo i mazzi giocati da tutte le combinazioni, così i confronti sono alla pari
        if not self.righe:
            self._riepilogo.clear()
            self._dettaglio.clear()
            self._riepilogo.setRowCount(0)
            self._dettaglio.setRowCount(0)
            self._voci = []
            self._lbl_migliore.setText("")
            return
        combo = cb.combinazioni(self._parametri[1], self._parametri[2])
        completi = {}
        for r in self.righe:
            completi.setdefault(r["mazzo"], []).append(r)
        completi = {m: rr for m, rr in completi.items() if len(rr) == len(combo)}
        righe = [r for rr in completi.values() for r in rr]
        voci = cb.riepilogo(righe)
        self._voci = voci
        unita = self._unita()
        # titoli su più righe: colonne strette
        intest = [tr("Motore"), tr("Prof."), tr("Partite"), tr("Vinte"), tr("%\nvinte"), tr("{unita}\nmedie", unita=unita),
                  tr("{unita}\nnelle perse", unita=unita), tr("Mosse"), tr("Posizioni\nper mossa"), tr("Secondi\nper partita"),
                  tr("Memoria\nMB"), tr("Meglio / pari /\npeggio")]
        suggerimenti = [tr("Sigla del motore (passa sopra per il nome)"), tr("Profondità (look-ahead)"),
                        tr("Mazzi giocati"), tr("Partite vinte"), tr("Percentuale di partite vinte"),
                        tr("Media del risultato su tutte le partite (0 = vittoria): {lower}", lower=unita.lower()),
                        tr("Media del risultato nelle sole partite perse"),
                        tr("Mosse giocate in media a partita"),
                        tr("Posizioni esplorate dalla ricerca per ogni mossa giocata (il lavoro del motore)"),
                        tr("Tempo medio di una partita"),
                        tr("Memoria media per partita, in MB (nel suggerimento della cella il massimo). ")
                        + (tr("Picco misurato durante la partita (tracemalloc)")
                           if getattr(self, "_opzioni", {}).get("misura_memoria") else
                           tr("Stima di quanto occupano a fine partita la memoria e le posizioni viste "
                              "del motore; «Misura il picco di memoria» dà il picco vero")),
                        tr("Mazzo per mazzo rispetto alla prima riga: su quanti mazzi lascia meno, "
                           "tante o più carte")]
        t = self._riepilogo
        t.clear()
        t.setColumnCount(len(intest))
        t.setHorizontalHeaderLabels(intest)
        for j, testo in enumerate(suggerimenti):
            t.horizontalHeaderItem(j).setToolTip(testo)
        t.setRowCount(len(voci))
        top = migliore_voce(voci) if len(voci) > 1 else None
        fondo_top = QColor(mescola(BG, ACCENT2, 0.22))
        for i, v in enumerate(voci):
            e_top = v is top
            valori = [("★ " if e_top else "") + sigla(v["motore"], None),
                      str(v["profondita"] or "—"), str(v["partite"]),
                      str(v["vinte"]), f"{v['perc_vinte']:.1f}", f"{v['risultato_medio']:.2f}",
                      f"{v['medio_perse']:.2f}", f"{v['mosse_medie']:.0f}",
                      f"{v['esplorate_per_mossa']:.0f}", f"{v['secondi_partita']:.2f}",
                      f"{v['memoria_media']:.2f}",
                      tr("riferimento") if v["riferimento"] else f"{v['meglio']} / {v['pari']} / {v['peggio']}"]
            for j, testo in enumerate(valori):
                cella = self._cella(testo, j > 0, ACCENT if e_top else None, e_top and j in (0, 3, 5))
                if e_top:
                    cella.setBackground(fondo_top)
                t.setItem(i, j, cella)
            t.item(i, 0).setToolTip(f"{tr(MOTORI[v['motore']].nome)}\n{tr(MOTORI[v['motore']].breve)}")
            t.item(i, 10).setToolTip(tr("Massimo in una partita: {memoria_max:.2f} MB", memoria_max=v['memoria_max']))
        t.resizeColumnsToContents()
        t.resizeRowsToContents()
        self._descrivi_migliore(righe, voci, top)

        # mazzo per mazzo: una riga per mazzo, una colonna per combinazione
        d = self._dettaglio
        d.clear()
        d.setColumnCount(1 + len(combo))
        d.setHorizontalHeaderLabels([tr("Seme")] + [sigla(m, p) for m, p in combo])
        for j, (m, p) in enumerate(combo):
            d.horizontalHeaderItem(j + 1).setToolTip(cb.etichetta(m, p))
        d.setRowCount(len(completi))
        self._celle = {}
        for i, (mazzo, rr) in enumerate(sorted(completi.items())):
            per = {(r["motore"], r["profondita"]): r for r in rr}
            d.setItem(i, 0, self._cella(str(rr[0]["seme"]), False, MUTED))
            valori = [per[c]["risultato"] for c in combo]
            for j, c in enumerate(combo):
                r = per[c]
                colore = ACCENT2 if r["vinta"] else (WARN if r["risultato"] > min(valori) else None)
                cella = self._cella(tr("vinta") if r["vinta"] else str(r["risultato"]), True, colore,
                                    len(set(valori)) > 1 and r["risultato"] == min(valori))
                cella.setToolTip(tr("{etichetta}: {mosse} mosse, {esplorate} posizioni esplorate, "
                                    "{secondi:.2f} s, {memoria_mb:.2f} MB — doppio clic per giocarla a mano",
                                    etichetta=cb.etichetta(*c), mosse=r['mosse'], esplorate=r['esplorate'], secondi=r['secondi'], memoria_mb=r.get('memoria_mb', 0)))
                d.setItem(i, j + 1, cella)
                self._celle[(i, j + 1)] = (mazzo, c)
        d.resizeColumnsToContents()

    # ── scelta del motore ─────────────────────────────────────────────
    def _unita(self) -> str:
        """Che cosa misura il risultato (asse x del gioco del wizard, di solito «Carte rimaste»)."""
        from ui.gioca_partita import config_wizard
        mod = self._modulo()
        testo = config_wizard(mod).get("meta", {}).get("asse_x", "") if mod is not None else ""
        return tr(testo or "Risultato")

    def _descrivi_migliore(self, righe, voci, top):
        """Sotto le tabelle: la combinazione migliore e se batte davvero il motore standard."""
        if top is None:
            self._lbl_migliore.setText("")
            return
        nome = f"<b>★ {sigla(top['motore'], top['profondita'])}</b> ({cb.etichetta(top['motore'], top['profondita'])})"
        testo = (tr("Scelta migliore: {nome} — {vinte} vinte su {partite} "
                    "({perc_vinte:.1f}%), risultato medio {risultato_medio:.2f}.",
                    nome=nome, vinte=top['vinte'], partite=top['partite'], perc_vinte=top['perc_vinte'], risultato_medio=top['risultato_medio']))
        # contro il motore standard alla stessa profondità (o alla più vicina), se c'è
        modelli = [v for v in voci if v["motore"] == "gioco"]
        if top["motore"] != "gioco" and modelli:
            rif = min(modelli, key=lambda v: abs((v["profondita"] or 0) - (top["profondita"] or 0)))
            a, b, p = confronto_vittorie(righe, (top["motore"], top["profondita"]),
                                         (rif["motore"], rif["profondita"]))
            nome_rif = sigla(rif["motore"], rif["profondita"])
            if a + b == 0:
                giudizio = (tr("Contro {nome_rif} vince e perde sugli stessi mazzi: la differenza è "
                               "solo nel risultato delle partite perse.", nome_rif=nome_rif))
            elif p < ALFA:
                giudizio = (tr("Contro {nome_rif}: {a} mazzi vinti solo da lui, {b} solo da {nome_rif}; "
                               "p {p} (McNemar): <b>differenza significativa</b>, conviene "
                               "installarlo.", nome_rif=nome_rif, a=a, b=b, p=_p(p)))
            else:
                giudizio = (tr("Contro {nome_rif}: {a} mazzi vinti solo da lui, {b} solo da {nome_rif}; "
                               "p {p} (McNemar): <span style='color:{warn}'>la differenza può "
                               "essere dovuta al caso</span>, prova con più mazzi prima di installarlo.",
                               nome_rif=nome_rif, a=a, b=b, p=_p(p), warn=WARN))
            testo += " " + giudizio
        elif top["motore"] == "gioco":
            testo += tr(" Il motore standard è già il migliore: non serve cambiare motore.")
        if top["motore"] != "gioco" and modelli and rif["secondi_partita"] > 0:
            lento = top["secondi_partita"] / rif["secondi_partita"]
            if lento >= 3:
                testo += (tr(" Attenzione: è circa {lento:.0f} volte più lento di {nome_rif}: "
                             "le simulazioni dureranno di più.", lento=lento, nome_rif=nome_rif))
        self._lbl_migliore.setText(testo)

    def _voce_scelta(self) -> dict | None:
        """La riga selezionata nel riepilogo, o la migliore."""
        righe = {i.row() for i in self._riepilogo.selectedIndexes()}
        if len(righe) == 1 and next(iter(righe)) < len(self._voci):
            return self._voci[next(iter(righe))]
        return migliore_voce(self._voci)

    def _aggiorna_installa(self):
        v = self._voce_scelta() if self._lavoro is None else None
        self._btn_installa.setEnabled(v is not None)
        if v is not None:
            self._btn_installa.setText(tr("Installa nel gioco: {sigla}", sigla=MOTORI[v['motore']].sigla))

    def installa_motore(self):
        """Fa giocare le simulazioni del gioco con il motore della riga scelta."""
        v, mod = self._voce_scelta(), self._modulo()
        if v is None or mod is None or self._lavoro is not None:
            return
        m = MOTORI[v["motore"]]
        nome = self._cb_gioco.currentText()
        in_uso = MOTORI[mg.motore_installato(mod)]
        # la stella: è il motore ★ di un confronto fatto proprio su questo gioco
        top = migliore_voce(self._voci) if len(self._voci) > 1 else None
        migliore = top is not None and top["motore"] == m.id and self._parametri[0] is mod
        solo_stella = m.id == in_uso.id and migliore and not mg.motore_migliore(mod)
        if m.id == in_uso.id and not solo_stella:
            QMessageBox.information(self, tr("Installa nel gioco"),
                                    tr("{nome} usa già {sigla} «{nome2}» nelle simulazioni.",
                                       nome=nome, sigla=m.sigla, nome2=tr(m.nome)))
            return
        prof = (tr("La profondità non si fissa: la simulazione prova ogni look-ahead da 1 a "
                   "«Look-ahead Max», come sempre. ") if m.usa_profondita else "")
        if solo_stella:
            cosa = (tr("{nome} usa già {sigla} «{nome2}», che il confronto segnala come "
                       "migliore: lo reinstallo e il nome nell'elenco dei giochi prende la stella ★.",
                       nome=nome, sigla=m.sigla, nome2=tr(m.nome)))
        else:
            cosa = (tr("Le simulazioni di {nome} useranno {sigla} «{nome2}» invece di "
                       "{sigla2} «{nome3}».",
                       nome=nome, sigla=m.sigla, nome2=tr(m.nome), sigla2=in_uso.sigla, nome3=tr(in_uso.nome)))
            if migliore:
                cosa += (tr(" È il motore migliore del confronto: il nome nell'elenco dei giochi "
                            "prende la stella ★."))
        from core import giochi_installati
        copia = giochi_installati.avviso_copia(giochi_installati.nome_file(mod))
        risposta = QMessageBox.question(
            self, tr("Installa nel gioco"),
            f"{cosa}\n\n{prof}" + (f"{copia}\n\n" if copia else
                                   tr("Il file del gioco viene salvato prima in backup_giochi/. "))
            + tr("Rigenerando il gioco dal "
               "wizard si torna al motore standard.\n\nProcedo?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if risposta != QMessageBox.StandardButton.Yes:
            return
        try:
            cartella = mg.installa_motore(mod, m.id, migliore)
        except Exception as e:                 # noqa: BLE001 — si mostra e non si scrive nulla
            QMessageBox.critical(self, tr("Installa nel gioco"), tr("Non fatto: {errore}", errore=e))
            return
        # il modulo ricaricato prende il posto del vecchio, anche qui
        nuovo = giochi_installati.esegui(giochi_installati.percorso(nome) or mod.__file__)
        self.giochi[nome] = nuovo
        if getattr(self, "_parametri", None) and self._parametri[0] is mod:
            self._parametri = (nuovo,) + tuple(self._parametri[1:])
        self.motore_installato.emit(mod)
        self._segna_in_uso()
        self._stato.setText(tr("{nome}: simulazioni con {sigla} «{nome2}». Backup in {cartella}",
                               nome=nome, sigla=m.sigla, nome2=tr(m.nome), cartella=cartella))

    def _apri_partita(self, riga, colonna):
        if (riga, colonna) not in getattr(self, "_celle", {}):
            return
        mazzo_i, (motore, prof) = self._celle[(riga, colonna)]
        mod, _, _, _, seme, carte = self._parametri
        mazzo = cb.mazzi(mod, mazzo_i + 1, seme, carte)[mazzo_i]
        from ui.gioca_partita import FinestraGioca
        from ui.finestre import mostra_indipendente
        f = FinestraGioca(mod)
        if f._combo_carte is not None and carte:
            f._combo_carte.blockSignals(True)
            f._combo_carte.setCurrentText(carte)
            f._combo_carte.blockSignals(False)
        f._avvia(mazzo)
        f._cb_motore.setCurrentIndex(f._cb_motore.findData(motore))
        if prof:
            f._sp_lookahead.setValue(prof)
        f.setWindowTitle(tr("{windowTitle} — seme {seme}, {etichetta}",
                            windowTitle=f.windowTitle(), seme=seme + mazzo_i, etichetta=cb.etichetta(motore, prof)))
        mostra_indipendente(f)

    def salva_csv(self):
        if not self.righe:
            return
        nome = f"confronto_bt_{self._cb_gioco.currentText()}.csv"
        percorso, _ = QFileDialog.getSaveFileName(
            self, tr("Salva il confronto"), percorsi.proposta("confronti_bt", nome), tr("CSV (*.csv)"))
        if percorso:
            cb.scrivi_csv(self.righe, percorso)
            self._stato.setText(tr("Salvato: {percorso}", percorso=percorso))
