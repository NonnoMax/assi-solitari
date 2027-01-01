"""
ui/editor_descrizione.py
========================
La descrizione del gioco nel passo 1 del wizard: non un testo libero ma le cinque
sezioni e le 21 voci del formato standard (:mod:`core.descrizione`), una sezione per volta.

:class:`EditorDescrizione` si usa come un QTextEdit (``toPlainText``, ``setPlainText``,
``textChanged``), così il resto del wizard lavora sul testo composto. Una voce lasciata
vuota diventa «da compilare»; con la casella «non applicabile» la voce è chiusa.

Un testo che non è nel formato (giochi e analisi vecchi) non si perde: resta com'è, e si
può compilare il formato tenendolo sotto gli occhi.
"""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QTextEdit, QToolButton, QVBoxLayout, QWidget,
)

from core import descrizione as ds
from core.lingua import tr
from ui.palette import (
    ACCENT, AMBER, BORDER, MUTED, PANEL2, TEXT, trasparente,
)


class _Campo(QPlainTextEdit):
    """Una voce: alta quanto il testo (da 1 a 6 righe); Tab passa alla voce dopo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabChangesFocus(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(3)
        self.textChanged.connect(self._adatta)
        self._adatta()

    def _adatta(self):
        # in un QPlainTextEdit l'altezza del documento è in righe, a capo compresi
        righe = max(1, min(6, round(self.document().size().height())))
        self.setFixedHeight(righe * self.fontMetrics().lineSpacing() + 12)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._adatta()

    def keyPressEvent(self, ev):
        # una voce è una riga sola: Invio passa alla prossima
        if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.focusNextChild()
            return
        super().keyPressEvent(ev)


class _Voce(QWidget):
    """Nome della voce, che cosa scriverci, campo e casella «non applicabile»."""

    cambiata = pyqtSignal()

    def __init__(self, nome: str, spiegazione: str, parent=None):
        super().__init__(parent)
        self.nome = nome
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        testa = QHBoxLayout()
        self._titolo = QLabel()
        self._titolo.setTextFormat(Qt.TextFormat.RichText)
        self._titolo.setWordWrap(True)
        self._spiegazione = spiegazione
        testa.addWidget(self._titolo, 1)
        self.chiusa = QCheckBox(tr("non applicabile"))
        self.chiusa.setToolTip(tr("Questa voce non ha senso per il gioco"))
        self.chiusa.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        self.chiusa.setFocusPolicy(Qt.FocusPolicy.ClickFocus)   # Tab va da un campo all'altro
        # queste voci le ha ogni gioco
        self.chiusa.setVisible(nome not in ds.OBBLIGATORIE)
        testa.addWidget(self.chiusa, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(testa)
        self.campo = _Campo()
        self.campo.setPlaceholderText(tr("es. {esempio}", esempio=tr(ds.ESEMPI[nome])))
        self.campo.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {PANEL2}; color: {TEXT};"
            f" border: 1px solid {trasparente(ACCENT, 0.27)}; border-radius: 4px; }}"
            f"QPlainTextEdit:focus {{ border: 1px solid {ACCENT}; }}")
        lay.addWidget(self.campo)
        self.campo.textChanged.connect(self._cambia)
        self.chiusa.toggled.connect(self._chiudi)
        self._cambia()

    def _chiudi(self, si: bool):
        self.campo.setVisible(not si)      # il testo scritto resta, se si riapre la voce
        self._cambia()

    def _cambia(self):
        colore = TEXT if self.compilata else AMBER
        self._titolo.setText(f"<b style='color:{colore}'>{tr(self.nome)}</b> "
                             f"<span style='color:{MUTED}; font-size:11px'>— {tr(self._spiegazione)}</span>")
        self.cambiata.emit()

    @property
    def compilata(self) -> bool:
        return self.chiusa.isChecked() or bool(self.campo.toPlainText().strip())

    def testo(self) -> str:
        """Il testo della voce, "" se è ancora da compilare."""
        if self.chiusa.isChecked():
            return ds.NON_APPLICABILE
        return " ".join(self.campo.toPlainText().split())

    def imposta(self, testo: str):
        chiusa = testo == ds.NON_APPLICABILE and self.nome not in ds.OBBLIGATORIE
        self.campo.setPlainText("" if chiusa or testo in (ds.DA_COMPILARE, ds.NON_APPLICABILE) else testo)
        self.chiusa.setChecked(chiusa)


class EditorDescrizione(QWidget):
    """Le voci della descrizione, una sezione per volta."""

    textChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._vecchio = ""         # testo non nel formato, da cui si è partiti
        self._muto = False
        self._voci: dict[str, _Voce] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        # avviso per i testi vecchi
        self._avviso = QWidget()
        riga = QHBoxLayout(self._avviso)
        riga.setContentsMargins(0, 0, 0, 0)
        self._lbl_avviso = QLabel()
        self._lbl_avviso.setWordWrap(True)
        self._lbl_avviso.setStyleSheet(f"color: {AMBER}; font-size: 11px;")
        riga.addWidget(self._lbl_avviso, 1)
        self._btn_formato = QPushButton()
        self._btn_formato.setObjectName("secondary")
        self._btn_formato.clicked.connect(self._cambia_modo)
        riga.addWidget(self._btn_formato)
        lay.addWidget(self._avviso)

        # sezioni
        self._barra = QWidget()
        barra = QHBoxLayout(self._barra)
        barra.setContentsMargins(0, 0, 0, 0)
        barra.setSpacing(4)
        self._pulsanti: list[QToolButton] = []
        self._pagine = QStackedWidget()
        for i, (titolo, voci) in enumerate(ds.FORMATO.items()):
            b = QToolButton()
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda _=False, i=i: self.vai_a(i))
            b.setStyleSheet(
                f"QToolButton {{ color: {TEXT}; background: {PANEL2}; border: 1px solid {BORDER};"
                f" border-radius: 4px; padding: 4px 6px; font-size: 11px; }}"
                f"QToolButton:checked {{ border: 1px solid {ACCENT}; background: {trasparente(ACCENT, 0.20)}; }}")
            self._pulsanti.append(b)
            barra.addWidget(b)
            pagina = QWidget()
            pag = QVBoxLayout(pagina)
            pag.setContentsMargins(2, 2, 8, 2)
            pag.setSpacing(8)
            for nome, spiegazione in voci.items():
                v = _Voce(nome, spiegazione)
                v.cambiata.connect(self._aggiorna)
                self._voci[nome] = v
                pag.addWidget(v)
            pag.addStretch()
            scorri = QScrollArea()
            scorri.setWidgetResizable(True)
            scorri.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scorri.setStyleSheet("QScrollArea { border: none; }")
            scorri.setWidget(pagina)
            self._pagine.addWidget(scorri)
        lay.addWidget(self._barra)
        lay.addWidget(self._pagine, 3)

        # testo vecchio: solo da leggere mentre si compila, modificabile se si resta con quello
        self._libero = QTextEdit()
        self._libero.setStyleSheet(
            f"QTextEdit {{ background-color: {PANEL2}; color: {TEXT};"
            f" border: 1px solid {trasparente(ACCENT, 0.27)}; border-radius: 4px; }}")
        self._libero.textChanged.connect(self._aggiorna)
        lay.addWidget(self._libero, 2)
        self._guidato = True
        self.setMinimumHeight(240)
        self.vai_a(0)
        self._mostra_modo()
        self._aggiorna()

    def sizeHint(self):
        return QSize(560, 420)

    # ── come un QTextEdit ─────────────────────────────────────────────

    def toPlainText(self) -> str:
        """La descrizione: nel formato standard, o il testo vecchio finché non si compila niente."""
        if not self._guidato or (self._vecchio and not self._iniziata()):
            return self._libero.toPlainText()
        return ds.componi({n: v.testo() for n, v in self._voci.items()}, ds.DA_COMPILARE)

    def setPlainText(self, testo: str):
        """Carica una descrizione; "" prepara tutte le voci vuote di un gioco nuovo."""
        testo = str(testo or "").strip()
        lette = ds.leggi(testo)
        self._muto = True
        try:
            for nome, v in self._voci.items():
                v.imposta((lette or {}).get(nome, ""))
            self._vecchio = testo if lette is None else ""
            self._libero.setPlainText(self._vecchio)
            self._guidato = not self._vecchio
        finally:
            self._muto = False
        self.vai_a(0)
        self._mostra_modo()
        self._aggiorna()

    # ── sezioni ───────────────────────────────────────────────────────

    def sezione(self) -> int:
        return self._pagine.currentIndex()

    def vai_a(self, i: int):
        self._pagine.setCurrentIndex(i)
        for k, b in enumerate(self._pulsanti):
            b.setChecked(k == i)

    def avanza(self, delta: int) -> bool:
        """Sezione dopo (o prima); False se si può cambiare passo: non ce n'è un'altra,
        oppure si va avanti e non c'è più niente da compilare."""
        if not self.titolo_sezione(delta):
            return False
        i = self.sezione() + delta
        self.vai_a(i)
        self.vai_alla_vuota(i)
        return True

    def titolo_sezione(self, delta: int) -> str:
        """Il titolo della sezione a cui porta :meth:`avanza`, "" se si cambia passo."""
        i = self.sezione() + delta
        if not self._guidato or not 0 <= i < len(ds.SEZIONI) or (delta > 0 and not self.da_compilare()):
            return ""
        return tr(ds.SEZIONI[i]).split(". ", 1)[1]

    def da_compilare(self) -> list[str]:
        """Le voci ancora vuote; vuoto anche per un testo vecchio lasciato com'è."""
        if not self._guidato:
            return []
        return [n for n, v in self._voci.items() if not v.compilata]

    def vai_alla_vuota(self, sezione: int | None = None):
        """Mette il cursore sulla prima voce vuota (della sezione, o di tutte)."""
        for i, voci in enumerate(ds.FORMATO.values()):
            if sezione is not None and i != sezione:
                continue
            for n in voci:
                if not self._voci[n].compilata:
                    self.vai_a(i)
                    self._voci[n].campo.setFocus()
                    self._pagine.widget(i).ensureWidgetVisible(self._voci[n])
                    return

    # ── testo vecchio ─────────────────────────────────────────────────

    def _iniziata(self) -> bool:
        return any(v.compilata for v in self._voci.values())

    def _cambia_modo(self):
        self._guidato = not self._guidato
        self._mostra_modo()
        self._aggiorna()

    def _mostra_modo(self):
        self._avviso.setVisible(bool(self._vecchio))
        self._libero.setVisible(bool(self._vecchio))
        self._libero.setReadOnly(self._guidato)
        self._barra.setVisible(self._guidato)
        self._pagine.setVisible(self._guidato)
        self._lbl_avviso.setText(
            tr("Compila le voci: sotto c'è il testo di prima, che vale finché non ne scrivi una.")
            if self._guidato else tr("Questa descrizione non è nel formato a voci."))
        self._btn_formato.setText(tr("Tieni il testo di prima") if self._guidato else tr("Compila il formato"))

    def _aggiorna(self):
        if self._muto or len(self._pulsanti) != len(ds.SEZIONI):
            return
        for b, (titolo, voci) in zip(self._pulsanti, ds.FORMATO.items()):
            mancano = sum(not self._voci[n].compilata for n in voci)
            numero, nome = tr(titolo).split(". ", 1)
            breve = tr(ds.BREVI[titolo])
            b.setText(f"{numero} {breve}  " + (f"({mancano})" if mancano else "✓"))
            b.setToolTip(f"{nome}: " + (tr("voci da compilare: {mancano}", mancano=mancano) if mancano else tr("completa")))
        self.textChanged.emit()
