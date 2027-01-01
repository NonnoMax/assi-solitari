"""
ui/param_panel.py
=================

Pannello centrale: descrizione del gioco, parametri dinamici, pulsante AVVIA.
"""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit,
    QSpinBox, QComboBox, QCheckBox, QFrame, QPushButton,
    QProgressBar, QSizePolicy, QGroupBox,
)
from PyQt6.QtCore import pyqtSignal, Qt
from ui.palette import ACCENT2, WARN
from ui.analisi_gioco import descrizione_html
from ui.casella_non_applicabili import CasellaNonApplicabili, mostra as mostra_na
from core.lingua import tr


class _SpinSeme(QSpinBox):
    """Campo del seme: «Incolla» dal menu contestuale sostituisce il valore."""

    def contextMenuEvent(self, evento):
        # Senza selezione il testo incollato si accoderebbe allo «0» presente,
        # dando un seme sbagliato o venendo rifiutato
        self.selectAll()
        super().contextMenuEvent(evento)


class ParamPanel(QWidget):
    avvia_richiesto = pyqtSignal(dict)
    """Segnale emesso per richiedere l'avvio con i parametri raccolti dalla UI."""

    stop_richiesto = pyqtSignal()
    """Segnale emesso per richiedere l'interruzione dell'analisi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._param_widgets    = []
        self._modulo           = None
        self._running          = False
        self._in_param_change  = False
        self._on_change_ext    = None   # callback esterno da MainWindow
        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ── Intestazione sezione ──────────────────────────────────────
        # la riga di separazione è della testata intera, così passa anche sotto la casella
        testata = QWidget()
        testata.setObjectName("testata_lista")
        testata.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        titolo = QHBoxLayout(testata)
        titolo.setContentsMargins(0, 0, 16, 0)
        lbl_sec = QLabel(tr("REGOLE E PARAMETRI"))
        lbl_sec.setObjectName("section")
        titolo.addWidget(lbl_sec, stretch=1)
        titolo.addWidget(CasellaNonApplicabili(self._scrivi_descrizione))
        lay.addWidget(testata)

        # ── Scrollabile interno ───────────────────────────────────────
        inner = QWidget()
        inner_lay = QVBoxLayout(inner)
        inner_lay.setContentsMargins(16, 12, 16, 16)
        inner_lay.setSpacing(8)

        # Nome gioco
        self._lbl_nome = QLabel(tr("← Scegli un solitario"))
        self._lbl_nome.setObjectName("game_title")
        self._lbl_nome.setWordWrap(True)
        inner_lay.addWidget(self._lbl_nome)

        # Descrizione / regole
        self._desc = QTextEdit()
        self._desc.setReadOnly(True)
        self._desc.setMinimumHeight(120)
        # La Policy Expanding permette alla descrizione di occupare tutto lo spazio verticale
        self._desc.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        # Assegnando stretch=1, questo widget assorbe lo spazio extra
        inner_lay.addWidget(self._desc, stretch=1)

        # Divisore
        div = QFrame()
        div.setObjectName("divider")
        inner_lay.addWidget(div)

        # Area parametri (popolata dinamicamente)
        self._param_area = QWidget()
        self._param_lay  = QVBoxLayout(self._param_area)
        self._param_lay.setContentsMargins(0, 8, 0, 8)
        self._param_lay.setSpacing(10)
        # Assegnando stretch=0, l'area parametri occupa solo lo spazio necessario ai suoi campi
        inner_lay.addWidget(self._param_area, stretch=0)

        # Rimosso inner_lay.addStretch() per evitare che schiacciasse la descrizione verso l'alto

        # Seme dei mazzi (fisso per tutti i giochi): 0 = scelto a caso
        self._riga_seme = QWidget()
        seme_lay = QHBoxLayout(self._riga_seme)
        seme_lay.setContentsMargins(0, 0, 0, 8)
        seme_lay.setSpacing(12)
        lbl_seme = QLabel(tr("Seme dei mazzi (0 = casuale)"))
        lbl_seme.setMinimumWidth(200)
        seme_lay.addWidget(lbl_seme)
        self._spin_seme = _SpinSeme()
        self._spin_seme.setRange(0, 2_147_483_647)
        self._spin_seme.setValue(0)
        self._spin_seme.setToolTip(
            tr("Con lo stesso seme e gli stessi parametri l'analisi gioca gli "
               "stessi mazzi e dà gli stessi risultati. Il seme usato (anche "
               "quello scelto a caso) è scritto nel Log e nella colonna Seme."))
        seme_lay.addWidget(self._spin_seme)
        seme_lay.addStretch()
        self._riga_seme.setVisible(False)
        inner_lay.addWidget(self._riga_seme, stretch=0)

        # Motore di backtracking (solo giochi S_ del wizard, che li possono usare
        # tutti): passa a GameEngine come params["_motore"], il file non cambia
        self._riga_motore = QWidget()
        motore_lay = QHBoxLayout(self._riga_motore)
        motore_lay.setContentsMargins(0, 0, 0, 8)
        motore_lay.setSpacing(12)
        lbl_motore = QLabel(tr("Motore"))
        lbl_motore.setMinimumWidth(200)
        motore_lay.addWidget(lbl_motore)
        self._combo_motore = QComboBox()
        self._combo_motore.setToolTip(
            tr("Motore di backtracking con cui giocare questa analisi (il file del "
               "gioco non cambia). In partenza è quello del gioco; con lo stesso seme "
               "e motori diversi si confrontano gli stessi mazzi. Il motore usato è "
               "scritto nel Log e nella colonna Motore."))
        motore_lay.addWidget(self._combo_motore)
        motore_lay.addStretch()
        self._riga_motore.setVisible(False)
        self._motore_predefinito = None
        inner_lay.addWidget(self._riga_motore, stretch=0)

        # Quando fermare la partita (giochi strategici del wizard): soglie di arresto,
        # passate a GameEngine come params["stallo"], ["pesca_dopo"], ["giro_a_vuoto"]
        self._riga_arresto = QGroupBox(tr("Quando fermare la partita (personalizza)"))
        self._riga_arresto.setCheckable(True)
        self._riga_arresto.setChecked(False)
        arresto_lay = QVBoxLayout(self._riga_arresto)
        arresto_lay.setContentsMargins(8, 4, 8, 6)
        arresto_lay.setSpacing(4)
        self._spin_arresto = {}
        from core.opzioni_arresto import OPZIONI
        for chiave, _attr, etichetta, predefinito, massimo, aiuto in OPZIONI:
            riga = QHBoxLayout()
            aiuto = tr(aiuto)
            lbl = QLabel(tr(etichetta))
            lbl.setToolTip(aiuto)
            riga.addWidget(lbl)
            spin = QSpinBox()
            spin.setRange(1, massimo)
            spin.setValue(predefinito)
            spin.setToolTip(aiuto + tr("\nPredefinito: {predefinito}.", predefinito=predefinito))
            riga.addStretch()
            riga.addWidget(spin)
            arresto_lay.addLayout(riga)
            self._spin_arresto[chiave] = spin
        self._riga_arresto.toggled.connect(self._mostra_righe_arresto)
        self._arresto_attivo = False    # il gioco caricato ha le soglie
        self._riga_arresto.setVisible(False)
        inner_lay.addWidget(self._riga_arresto, stretch=0)

        # ── Barra progresso ───────────────────────────────────────────
        self._progress = QProgressBar()
        self._progress.setVisible(False)
        self._progress.setTextVisible(False)
        inner_lay.addWidget(self._progress)

        # ── Pulsanti ──────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self._btn_avvia = QPushButton(tr("▶  AVVIA ANALISI"))
        self._btn_avvia.setObjectName("avvia")
        self._btn_avvia.setEnabled(False)
        self._btn_avvia.clicked.connect(self._on_avvia)
        btn_row.addWidget(self._btn_avvia)

        self._btn_stop = QPushButton(tr("■  Stop"))
        self._btn_stop.setObjectName("secondary")
        self._btn_stop.setVisible(False)
        self._btn_stop.clicked.connect(self.stop_richiesto.emit)
        btn_row.addWidget(self._btn_stop)

        btn_row.addStretch()
        inner_lay.addLayout(btn_row)

        # ── Etichetta stato ───────────────────────────────────────────
        self._lbl_stato = QLabel("")
        self._lbl_stato.setStyleSheet(f"color: {ACCENT2}; font-size: 11px;")
        inner_lay.addWidget(self._lbl_stato)

        lay.addWidget(inner)

    # ------------------------------------------------------------------
    def _scrivi_descrizione(self):
        if self._modulo is not None:
            self._desc.setHtml(descrizione_html(self._modulo.GIOCO_INFO.get("descrizione", ""), mostra_na()))

    def carica_gioco(self, modulo):
        """Caricamento base del modulo gioco."""
        self._modulo = modulo
        info = modulo.GIOCO_INFO
        self._lbl_nome.setText(info.get("nome", ""))
        self._scrivi_descrizione()
        self._popola_parametri(info.get("input", info.get("parametri", [])))
        self._riga_seme.setVisible(True)
        self._prepara_motore(modulo)
        self._prepara_arresto(modulo)
        self._btn_avvia.setEnabled(True)
        self._lbl_stato.setText("")

    def carica_gioco_con_params(self, modulo, params: list, on_change_ext=None):
        """
        Variante usata da MainWindow che passa la lista completa di parametri
        (gia' arricchita con modalita' GUI) e un callback esterno per i cambi.
        """
        self._modulo        = modulo
        self._on_change_ext = on_change_ext
        info = modulo.GIOCO_INFO
        self._lbl_nome.setText(info.get("nome", ""))
        self._scrivi_descrizione()
        self._popola_parametri(params)
        self._riga_seme.setVisible(True)
        self._prepara_motore(modulo)
        self._prepara_arresto(modulo)
        self._btn_avvia.setEnabled(True)
        self._lbl_stato.setText("")

    def _prepara_motore(self, modulo):
        """Riempie il campo «Motore» per il gioco appena scelto, sul motore del
        gioco; lo nasconde se il gioco non è un S_ che può usare i motori."""
        from core.motori_bt import (MOTORI, giocabile_dai_motori, motore_della_classe,
                                    scheda_motore)
        from ui.gioca_partita import classe_del_gioco
        info = getattr(modulo, "GIOCO_INFO", {})
        strategico = any(isinstance(p, dict) and p.get("chiave") == "lookahead_max"
                         for p in info.get("input", info.get("parametri", [])))
        classe = classe_del_gioco(modulo)
        self._combo_motore.clear()
        if not (strategico and giocabile_dai_motori(classe)):
            self._motore_predefinito = None
            self._riga_motore.setVisible(False)
            return
        self._motore_predefinito = motore_della_classe(classe)
        for i, (mid, m) in enumerate(MOTORI.items()):
            testo = f"{m.sigla} · {tr(m.nome)}"
            if mid == self._motore_predefinito != "gioco":
                testo += tr("  (installato nel gioco)")
            self._combo_motore.addItem(testo, mid)
            self._combo_motore.setItemData(i, scheda_motore(mid), Qt.ItemDataRole.ToolTipRole)
        self._combo_motore.setCurrentIndex(self._combo_motore.findData(self._motore_predefinito))
        self._riga_motore.setVisible(True)

    def _mostra_righe_arresto(self, visibile: bool):
        """Aperto mostra le soglie, chiuso le nasconde (e si usano quelle del gioco)."""
        for i in range(self._riga_arresto.layout().count()):
            lay = self._riga_arresto.layout().itemAt(i).layout()
            for k in range(lay.count()):
                w = lay.itemAt(k).widget()
                if w is not None:
                    w.setVisible(visibile)

    def _prepara_arresto(self, modulo):
        """Mostra le soglie di arresto solo ai giochi che le hanno; tornano ai valori del gioco."""
        from core.opzioni_arresto import OPZIONI, opzioni_del_gioco
        from ui.gioca_partita import classe_del_gioco
        for chiave, _a, _e, predefinito, _m, _h in OPZIONI:
            self._spin_arresto[chiave].setValue(predefinito)
        self._riga_arresto.setChecked(False)
        self._arresto_attivo = bool(opzioni_del_gioco(classe_del_gioco(modulo)))
        self._riga_arresto.setVisible(self._arresto_attivo)
        self._mostra_righe_arresto(False)

    def motore_disponibile(self) -> bool:
        """Il gioco caricato ha il campo «Motore»."""
        return self._motore_predefinito is not None

    def set_valore_param(self, chiave: str, valore: str):
        """Imposta il valore di un parametro di tipo scelta senza triggare l'hook."""
        self._in_param_change = True
        try:
            for k, widget, tipo in self._param_widgets:
                if k == chiave and tipo == "scelta":
                    idx = widget.findData(valore)
                    if idx >= 0:
                        widget.setCurrentIndex(idx)
                    break
        finally:
            self._in_param_change = False

    def _popola_parametri(self, params: list):
        # Rimuovi widget precedenti
        while self._param_lay.count():
            item = self._param_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._param_widgets = []
        self._ciclo_round = None   # (casella, spin del massimo) se il gioco ha n_round
        self._ciclo_soglie = None  # (casella, spin da, a, passo) se il gioco è a punti

        for p in params:
            row = QWidget()
            row_lay = QHBoxLayout(row)
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(12)

            lbl = QLabel(tr(p["etichetta"]))
            lbl.setMinimumWidth(200)
            lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            row_lay.addWidget(lbl)

            tipo = p["tipo"]
            widget = None

            if tipo == "intero":
                widget = QSpinBox()
                widget.setMinimum(p.get("min", 0))
                widget.setMaximum(p.get("max", 999999))
                widget.setValue(p.get("default", 1))

            elif tipo == "scelta":
                widget = QComboBox()
                for opt in p.get("opzioni", []):
                    widget.addItem(tr(opt), opt)
                default = p.get("default", "")
                idx = widget.findData(default)
                if idx >= 0:
                    widget.setCurrentIndex(idx)
                # Hook: ricostruisce i parametri se il modulo lo supporta
                _chiave = p["chiave"]
                widget.currentIndexChanged.connect(
                    lambda _, k=_chiave, w=widget: self._on_param_change(k, w.currentData())
                )

            elif tipo == "booleano":
                widget = QCheckBox()
                widget.setChecked(bool(p.get("default", False)))
                if p.get("forzato", False):
                    widget.setEnabled(False)

            if widget:
                row_lay.addWidget(widget)
                if p["chiave"] == "n_round" and tipo == "intero":
                    self._aggiungi_ciclo_round(row_lay, widget, p)
                row_lay.addStretch()
                self._param_widgets.append((p["chiave"], widget, tipo))

            self._param_lay.addWidget(row)
        self._aggiungi_ciclo_soglie()

    def _aggiungi_ciclo_soglie(self):
        """Nei giochi a punti (classe con ``SOGLIA``): «Cicla le soglie» da… a…"""
        soglia = next((v.SOGLIA for v in vars(self._modulo).values()
                       if isinstance(v, type) and hasattr(v, "SOGLIA")), None) if self._modulo else None
        if soglia is None:
            return
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lbl = QLabel(tr("Soglia"))
        lbl.setToolTip(tr("Per vincere questo gioco servono {soglia} punti", soglia=soglia))
        lbl.setMinimumWidth(lbl.sizeHint().width())
        lay.addWidget(lbl)
        casella = QCheckBox(tr("Cicla da"))
        casella.setToolTip(tr("Valuta le stesse partite a ogni soglia da… a…: nel Log, per ognuna, "
                              "la % di vittorie e se è significativa."))
        lay.addWidget(casella)
        passo = max(1, round(soglia / 20))
        spin = []
        for testo, valore in (("", max(1, round(soglia / 10))), ("a", soglia), ("passo", passo)):
            if testo:
                lay.addWidget(QLabel(testo))
            s = QSpinBox()
            s.setRange(1, 9999)
            s.setValue(valore)
            s.setEnabled(False)
            casella.toggled.connect(s.setEnabled)
            lay.addWidget(s)
            spin.append(s)
        lay.addStretch()
        self._ciclo_soglie = (casella, *spin)
        self._param_lay.addWidget(row)

    def _aggiungi_ciclo_round(self, row_lay, spin_min, p: dict):
        """Accanto ai ribaltamenti: «fino a» ripete l'analisi per ogni valore
        da quello scelto al massimo indicato, sugli stessi mazzi."""
        casella = QCheckBox(tr("fino a"))
        casella.setToolTip(tr("Ripete l'analisi per ogni numero di ribaltamenti dal valore scelto "
                              "a quello indicato, sugli stessi mazzi: una riga di statistiche "
                              "(e una serie nelle frequenze) per ogni valore."))
        spin_max = QSpinBox()
        spin_max.setMinimum(spin_min.value())
        spin_max.setMaximum(p.get("max", 999999))
        spin_max.setValue(min(spin_min.value() + 3, spin_max.maximum()))
        spin_max.setEnabled(False)
        casella.toggled.connect(spin_max.setEnabled)
        spin_min.valueChanged.connect(lambda v: (spin_max.setMinimum(v),
                                                 spin_max.value() < v and spin_max.setValue(v)))
        row_lay.addWidget(casella)
        row_lay.addWidget(spin_max)
        self._ciclo_round = (casella, spin_max)

    # ------------------------------------------------------------------
    def _on_param_change(self, chiave: str, valore: str):
        """Chiamato quando l'utente cambia un parametro di tipo scelta."""
        if self._modulo is None or self._in_param_change:
            return

        # 1. Hook esterno (da MainWindow) — ha la precedenza
        if self._on_change_ext:
            self._on_change_ext(chiave, valore)
            return

        # 2. Hook del modulo (es. Serpentone on_param_change)
        hook = getattr(self._modulo, "on_param_change", None)
        if hook is None:
            return
        nuovi_params = hook(chiave, valore)
        if nuovi_params is not None:
            self._in_param_change = True
            try:
                self._popola_parametri(nuovi_params)
            finally:
                self._in_param_change = False

    # ------------------------------------------------------------------
    def get_params(self) -> dict:
        """Restituisce i parametri attuali impostati nella UI."""
        params = {}
        for chiave, widget, tipo in self._param_widgets:
            if tipo == "intero":
                params[chiave] = widget.value()
            elif tipo == "scelta":
                params[chiave] = widget.currentData()
            elif tipo == "booleano":
                params[chiave] = widget.isChecked()
        ciclo = getattr(self, "_ciclo_round", None)
        if ciclo is not None and ciclo[0].isChecked() and ciclo[1].value() > params.get("n_round", 0):
            params["n_round_max"] = ciclo[1].value()
        soglie = getattr(self, "_ciclo_soglie", None)
        if soglie is not None and soglie[0].isChecked():
            params.update(soglia_da=soglie[1].value(), soglia_a=max(soglie[1].value(), soglie[2].value()),
                          soglia_passo=soglie[3].value())
        if self._spin_seme.value():
            params["_seme"] = self._spin_seme.value()
        if self._arresto_attivo and self._riga_arresto.isChecked():
            from core.opzioni_arresto import OPZIONI
            for chiave, _a, _e, predefinito, _m, _h in OPZIONI:
                if self._spin_arresto[chiave].value() != predefinito:
                    params[chiave] = self._spin_arresto[chiave].value()   # solo se cambiato
        if self._motore_predefinito is not None and self._combo_motore.currentData():
            params["_motore"] = self._combo_motore.currentData()
        return params

    # ------------------------------------------------------------------
    def _on_avvia(self):
        """Emette il segnale di avvio con i parametri correnti."""
        self.avvia_richiesto.emit(self.get_params())

    # ------------------------------------------------------------------
    def set_running(self, running: bool):
        self._running = running
        self._btn_avvia.setEnabled(not running)
        self._btn_stop.setVisible(running)
        self._btn_stop.setEnabled(True)
        self._progress.setVisible(running)
        if running:
            self._progress.setRange(0, 0)   # indeterminato
            self._lbl_stato.setText(tr("In esecuzione…"))
            # Avvia è appena stato disattivato: il focus va subito su Stop, così
            # Invio o Spazio fermano l'analisi senza cercare il pulsante col mouse
            self._btn_stop.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self._lbl_stato.setText("")

    def set_progresso(self, valore: int, massimo: int):
        self._progress.setRange(0, massimo)
        self._progress.setValue(valore)

    def set_stato(self, testo: str, ok: bool = True):
        colore = ACCENT2 if ok else WARN
        self._lbl_stato.setStyleSheet(f"color: {colore}; font-size: 11px;")
        self._lbl_stato.setText(testo)