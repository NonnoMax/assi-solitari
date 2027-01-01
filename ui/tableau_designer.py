"""
ui/tableau_designer.py
======================

Designer grafico drag-and-drop per il tavolo di gioco.

Integrazione in wizard_scaffold.FinestraScaffoldGioco:
  1. Importare DesignerWidgetTableau
  2. In _build_ui(), aggiungere un tab "Designer tavolo" nel pannello destro:
       self._designer = TableauDesignerWidget(parent=self)
       self._designer.codice_cambiato.connect(self._on_designer_changed)
       self._tabs_anteprima.addTab(self._designer, "Designer tavolo")
  3. In _on_designer_changed():
       self._anteprima_builder.setPlainText(self._designer.genera_builder(self._get_nome_key()))

Widget disponibili nella palette:
  pila          — pila di carte (singola, mostra la cima)
  tallone       — pila coperta (dorso)
  pozzo         — pila scoperta prominente
  riga          — N carte in fila orizzontale (colonne classiche)
  colonna       — N carte in fila verticale (tableau)
  griglia       — MxN slot di carte (es. piramide quadrata)
  circolare     — N slot disposti in cerchio (es. Orologio)
  cornice       — N pile lungo i lati di un rettangolo (props «lati», es. sinistra:3,alto:10,destra:3), si vede la cima (es. Crescent)
  flauto_di_pan — N pile verticali di altezza variabile (es. Serpentone)
  contatore     — etichetta + valore numerico

Ogni item sul canvas:
  - Si seleziona con click
  - Si sposta con drag (tasto sinistro)
  - Si ridimensiona trascinando l'angolo in basso a destra
  - Le proprietà si modificano nel pannello destro
"""

from __future__ import annotations
import json
import textwrap
import math
from typing import Optional

from core.geometria import cornice_in_rettangolo, misura as misura_cornice, ripartisci as ripartisci_lati, \
    arco_in_rettangolo, carta_arco
from core.geometria import (disposizione as disposizione_zona, posti_celle, stella_in_rettangolo, misura_stella,
                            serpente)

from core.elementi_designer import (
    Elemento, MIN_H, MIN_W, TIPI_ELEMENTO, TIPI_NON_ZONA, zone_degli_elementi, _TIPO_ICON,
    _TIPO_LABEL, _TIPO_PROPS, _TIPO_SIZE)
from core.lingua import testi, tr

from PyQt6.QtCore import (
    QTimer,
    Qt, QPoint, QRect, QSize, QPointF, QRectF, pyqtSignal, QMimeData,
)
from PyQt6.QtGui import (
    QColor, QPainter, QPen, QBrush, QFont, QFontMetrics,
    QAction, QDrag, QIcon, QPixmap, QPainterPath,
)
from PyQt6.QtWidgets import (
    QMenu,
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit,
    QSpinBox, QScrollArea, QFrame, QSizePolicy, QSplitter,
    QGroupBox, QFormLayout, QPushButton, QApplication,
    QToolButton, QComboBox, QCheckBox,
)

from ui.icone import icona_disegnata
from ui.palette import (ACCENT, ACCENT2, BG, BORDER, COLORI_WIDGET as _TIPO_COLOR, MUTED, PANEL2,
                        TEXT, WARN, stile_pannello)


# ---------------------------------------------------------------------------
# Costanti visive
# ---------------------------------------------------------------------------

CANVAS_W   = 680
CANVAS_H   = 420
SNAP_GRID  = 8
HANDLE_SZ  = 10          # px angolo resize
SEL_COLOR  = ACCENT


def _minimo(tipo: str) -> int:
    """Lato più piccolo di un elemento: il contatore può essere minuto."""
    return 24 if tipo == "contatore" else MIN_W

# ---------------------------------------------------------------------------
# Modello dati di un item sul canvas
# ---------------------------------------------------------------------------

class CanvasItem(Elemento):
    """Un elemento del Designer sulla tela."""
    _counter = 0

    def __init__(self, tipo: str, x: int = 60, y: int = 60):
        CanvasItem._counter += 1
        self.tipo    = tipo
        self.nome    = f"{tipo}_{CanvasItem._counter}"
        self.label   = _TIPO_LABEL[tipo]
        self.x       = x
        self.y       = y
        w, h         = _TIPO_SIZE[tipo]
        self.w       = w
        self.h       = h
        # Proprietà strutturali
        self.props   = dict(_TIPO_PROPS.get(tipo, {}))

    #: riquadro dove la zona compare sul tavolo vero (None = coordinate del Designer)
    vista = None

    def rect(self) -> QRect:
        return QRect(self.vista) if self.vista is not None \
            else QRect(self.x, self.y, self.w, self.h)

    def handle_rect(self) -> QRect:
        r = self.rect()
        lato = HANDLE_SZ
        return QRect(r.x() + r.width() - lato, r.y() + r.height() - lato, lato, lato)

    def snap(self, passo: int = SNAP_GRID):
        self.x = round(self.x / passo) * passo
        self.y = round(self.y / passo) * passo
        self.w = max(_minimo(self.tipo), round(self.w / passo) * passo)
        self.h = max(_minimo(self.tipo), round(self.h / passo) * passo)


# ---------------------------------------------------------------------------
# Palette laterale
# ---------------------------------------------------------------------------

class _PaletteEntry(QLabel):
    """Singola voce della palette, draggable."""

    def __init__(self, tipo: str, parent=None):
        super().__init__(parent)
        self._tipo  = tipo
        icon  = _TIPO_ICON[tipo]
        label = tr(_TIPO_LABEL[tipo])
        self.setText(f"  {icon}  {label}")
        color = _TIPO_COLOR[tipo]
        self.setStyleSheet(f"""
            QLabel {{
                background: {PANEL2};
                color: {color};
                border: 1px solid {color}44;
                border-radius: 6px;
                padding: 6px 8px;
                font-size: 12px;
                font-weight: 600;
            }}
            QLabel:hover {{
                background: {color}22;
                border-color: {color};
            }}
        """)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            drag = QDrag(self)
            md   = QMimeData()
            md.setText(self._tipo)
            drag.setMimeData(md)
            # Pixmap di anteprima
            pm = QPixmap(120, 36)
            pm.fill(QColor(0, 0, 0, 0))
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            color = QColor(_TIPO_COLOR[self._tipo])
            p.setBrush(QBrush(color.darker(130)))
            p.setPen(QPen(color, 2))
            p.drawRoundedRect(2, 2, 116, 32, 6, 6)
            p.setPen(QPen(QColor(TEXT)))
            p.setFont(QFont("monospace", 10, QFont.Weight.Bold))
            p.drawText(8, 22, f"{_TIPO_ICON[self._tipo]}  {tr(_TIPO_LABEL[self._tipo])}")
            p.end()
            drag.setPixmap(pm)
            drag.setHotSpot(QPoint(60, 18))
            drag.exec(Qt.DropAction.CopyAction)


class WidgetPalette(QWidget):
    """Pannello palette con tutti i tipi di widget."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(4)

        title = QLabel("WIDGET")
        title.setStyleSheet(f"color: {MUTED}; font-size: 10px; "
                             f"font-weight: 700; letter-spacing: 2px;")
        lay.addWidget(title)
        lay.addSpacing(4)

        for tipo in _TIPO_COLOR:
            lay.addWidget(_PaletteEntry(tipo, self))

        lay.addStretch()

        # Istruzione
        hint = QLabel(tr("Trascina sul canvas →"))
        hint.setStyleSheet(f"color: {MUTED}; font-size: 10px; font-style: italic;")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.setFixedWidth(168)
        self.setObjectName("designerPalette")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(stile_pannello("designerPalette", PANEL2, "border-right"))


# ---------------------------------------------------------------------------
# Canvas
# ---------------------------------------------------------------------------

#: comandi del menu «Allinea»: (chiave per CanvasDesigner.allinea, voce, spiegazione,
#: oggetti che servono); None = separatore. Le stesse voci sono in web/statico/index.html
_COMANDI_ALLINEA = (
    ("alto",       testi("In alto"),           testi("I bordi superiori all'altezza del più alto"),         2),
    ("basso",      testi("In basso"),          testi("I bordi inferiori all'altezza del più basso"),        2),
    ("sinistra",   testi("A sinistra"),        testi("I bordi sinistri su quello più a sinistra"),          2),
    ("destra",     testi("A destra"),          testi("I bordi destri su quello più a destra"),              2),
    ("centro_o",   testi("In colonna"),        testi("Uno sopra l'altro, con i centri sulla stessa verticale"), 2),
    ("centro_v",   testi("In riga"),           testi("Uno accanto all'altro, con i centri alla stessa altezza"), 2),
    None,
    ("distr_o",    testi("Spazi orizzontali"), testi("Lo stesso spazio fra un oggetto e l'altro, in orizzontale (da 3 oggetti)"), 3),
    ("distr_v",    testi("Spazi verticali"),   testi("Lo stesso spazio fra un oggetto e l'altro, in verticale (da 3 oggetti)"),   3),
    None,
    ("larghezza",  testi("Stessa larghezza"),  testi("Tutti larghi come il più largo"),                     2),
    ("altezza",    testi("Stessa altezza"),    testi("Tutti alti come il più alto"),                        2),
)

#: disegno delle icone di «Allinea» in un quadrato di 16: riquadri (x, y, w, h) e
#: linee di riferimento (x1, y1, x2, y2)
_ICONE_ALLINEA = {
    "alto":      (((3, 3, 4, 11), (9, 3, 4, 6)),              ((1, 1, 15, 1),)),
    "basso":     (((3, 2, 4, 11), (9, 7, 4, 6)),              ((1, 15, 15, 15),)),
    "sinistra":  (((3, 3, 11, 4), (3, 9, 6, 4)),              ((1, 1, 1, 15),)),
    "destra":    (((2, 3, 11, 4), (7, 9, 6, 4)),              ((15, 1, 15, 15),)),
    "centro_o":  (((2, 3, 12, 4), (5, 9, 6, 4)),              ((8, 0, 8, 16),)),
    "centro_v":  (((3, 2, 4, 12), (9, 5, 4, 6)),              ((0, 8, 16, 8),)),
    "distr_o":   (((1, 4, 3, 8), (6.5, 4, 3, 8), (12, 4, 3, 8)), ()),
    "distr_v":   (((4, 1, 8, 3), (4, 6.5, 8, 3), (4, 12, 8, 3)), ()),
    "larghezza": (((2, 2, 12, 4), (2, 10, 12, 4)),            ((2, 8, 14, 8),)),
    "altezza":   (((2, 2, 4, 12), (10, 2, 4, 12)),            ((8, 2, 8, 14),)),
}


def _icona_allinea(chiave: str) -> QIcon:
    """L'icona di un comando di «Allinea», nei colori del tema (più chiara se è spento)."""
    riquadri, linee = _ICONE_ALLINEA[chiave]

    def disegna(p: QPainter):
        p.setPen(QPen(QColor(ACCENT), 1.4))
        for x1, y1, x2, y2 in linee:
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(TEXT))
        for r in riquadri:
            p.drawRoundedRect(QRectF(*r), 0.8, 0.8)

    return icona_disegnata(disegna)


class CanvasDesigner(QWidget):
    """Widget di disegno: drag-drop, move, resize, selezione.

    Con `tavolo_vero` (una funzione che restituisce il tavolo della partita a
    mano) e la casella «Tavolo vero» accesa, ogni elemento si vede e si afferra
    dove la sua zona compare davvero (CanvasItem.vista); le coordinate del
    Designer restano quelle salvate, e gli spostamenti vi vengono riportati.
    """

    selection_changed = pyqtSignal(object)   # CanvasItem | None
    layout_changed    = pyqtSignal()
    # azioni dell'utente, per chi tiene le zone del gioco (il wizard)
    aggiunto  = pyqtSignal(object)           # CanvasItem trascinato dalla palette
    eliminati = pyqtSignal(list)             # [CanvasItem] eliminati

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items:     list[CanvasItem] = []
        self._selected: Optional[CanvasItem] = None
        self._altri: list[CanvasItem] = []   # gli altri selezionati insieme a _selected
        self._origini: list = []       # (elemento, x, y) all'inizio del trascinamento
        self._spostato = False
        self._banda = None             # (partenza, punto) del riquadro di selezione
        self._drag_off  = QPoint(0, 0)
        self._mode      = "none"   # "none" | "move" | "resize"
        self._resize_origin = QPoint(0, 0)
        self._resize_orig_wh = (0, 0)

        # Le dimensioni logiche del canvas seguono il contenitore (resizeEvent).
        self._canvas_w = CANVAS_W
        self._canvas_h = CANVAS_H

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(200, 200)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self._grid_visible = True
        self._aggancio = True          # posizioni e misure agganciate alla griglia
        self._passo = SNAP_GRID
        # Immagine del tavolo del gioco esportato, sotto le zone: (QPixmap, x, y)
        self.sfondo: Optional[tuple] = None
        self._sfondo_acceso = True     # casella «Tavolo vero» della barra
        #: (elementi, rigenera) → dict di ui.tavolo_vero.TavoloVero.disegna, o None
        self.tavolo_vero = None
        self._vero = None              # il tavolo vero mostrato adesso
        self.avviso = ""               # perché si vede lo schema (lo scrive tavolo_vero)
        #: () → nomi delle zone del gioco; gli altri elementi non sono nelle immagini sotto
        self.nomi_zone = None
        self._scala_vera = 1.0         # pixel del canvas per pixel del tavolo
        self._rigenera = True          # zone o regole cambiate: il tavolo va rifatto
        self._presa = []               # (elemento, vista) all'inizio del trascinamento
        self._timer_vero = QTimer(self)
        self._timer_vero.setSingleShot(True)
        self._timer_vero.setInterval(600)
        self._timer_vero.timeout.connect(self.aggiorna_vero)

        self.setStyleSheet(f"background: {BG}; border: 1px solid {BORDER};")

    def imposta_sfondo(self, immagine: Optional[QPixmap], x: float = 0, y: float = 0):
        """Mostra (o toglie, con None) l'immagine del tavolo originale sotto le zone."""
        self.sfondo = (immagine, int(x), int(y)) if immagine is not None else None
        self.update()

    # ── Tavolo vero ───────────────────────────────────────────────────

    def scaduto(self):
        """Il gioco è cambiato (zone, distribuzione, regole): il tavolo vero si rifà."""
        self._rigenera = True
        if self.isVisible():
            self._timer_vero.start()

    def aggiorna_vero(self):
        """Ridisegna il tavolo della partita a mano e mette ogni elemento dove compare."""
        vero = None
        self.avviso = ""
        if self.tavolo_vero and self._sfondo_acceso and self.items and self.isVisible():
            vero = self.tavolo_vero([i.to_dict() for i in self.items], self._rigenera)
            self._rigenera = False
        self._vero = vero
        for it in self.items:
            it.vista = None
        if vero:
            immagine = vero["immagine"]
            misura = immagine.deviceIndependentSize()
            k = max(0.05, min((self.width() - 8) / misura.width(),
                              (self.height() - 8) / misura.height()))
            self._scala_vera = k
            for it in self.items:
                r = vero["riquadri"].get(it.nome)
                if r is not None:
                    it.vista = QRect(int(4 + r.x() * k) - 3, int(4 + r.y() * k) - 3,
                                     int(r.width() * k) + 6, int(r.height() * k) + 6)
        self.update()

    def showEvent(self, ev):
        super().showEvent(ev)
        self._timer_vero.start(0)

    def _porta_nel_designer(self):
        """Fine di un trascinamento sul tavolo vero: lo spostamento (o la misura)
        in pixel diventa uno spostamento nelle coordinate del Designer."""
        k, sx, sy = self._scala_vera, self._vero["sx"], self._vero["sy"]
        for it, prima in self._presa:
            dopo = it.vista
            if self._mode == "move" and it.tipo == "pulsante":
                # posizione assoluta, non lo spostamento: il pulsante poteva essere
                # stato rimesso altrove dalla partita (riquadro = pulsante + 3 pixel)
                (x0, y0), (mx, cima) = self._vero["origine"], self._vero["cima"]
                it.x = round(x0 + ((dopo.x() + 3 - 4) / k - mx) * sx)
                it.y = round(y0 + ((dopo.y() + 3 - 4) / k - cima) * sy)
                it.props["libero"] = True
            elif self._mode == "move":
                it.x += round((dopo.x() - prima.x()) / k * sx)
                it.y += round((dopo.y() - prima.y()) / k * sy)
            else:
                it.w = max(_minimo(it.tipo), it.w + round((dopo.width() - prima.width()) / k * sx))
                # in altezza il contatore è in scala come in larghezza
                per_h = sx / _vero_alto_contatore() if it.tipo == "contatore" else sy
                it.h = max(_minimo(it.tipo), it.h + round((dopo.height() - prima.height()) / k * per_h))

    def resizeEvent(self, ev):
        """Aggiorna le dimensioni logiche del canvas al resize del contenitore."""
        super().resizeEvent(ev)
        self._canvas_w = self.width()
        self._canvas_h = self.height()
        if self.tavolo_vero:
            self._timer_vero.start(50)

    # ── Drop dalla palette ─────────────────────────────────────────────

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasText():
            ev.acceptProposedAction()

    def dragMoveEvent(self, ev):
        ev.acceptProposedAction()

    def dropEvent(self, ev):
        tipo = ev.mimeData().text()
        if tipo in _TIPO_COLOR:
            pos  = ev.position().toPoint()
            item = CanvasItem(tipo, pos.x() - 30, pos.y() - 20)
            self._aggancia(item)
            self.items.append(item)
            self.aggiunto.emit(item)
            self._select(item)
            self.layout_changed.emit()
            self.update()
        ev.acceptProposedAction()

    # ── Mouse: move + resize ───────────────────────────────────────────

    def mousePressEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        pos = ev.position().toPoint()
        # Ctrl o Maiusc: aggiunge o toglie dalla selezione
        aggiungi = bool(ev.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                          | Qt.KeyboardModifier.ShiftModifier))

        # Controlla dall'alto (z-order inverso)
        for item in reversed(self._in_ordine()):
            if item.handle_rect().contains(pos) and not aggiungi:
                self._select(item)
                self._mode = "resize"
                self._resize_origin  = pos
                self._resize_orig_wh = (item.w, item.h)
                self._spostato = False
                self._presa = [(item, QRect(item.vista))] if item.vista is not None else []
                return
            if item.rect().contains(pos):
                scelti = self.selezionati()
                if aggiungi:
                    if item in scelti:
                        scelti.remove(item)
                    else:
                        scelti.append(item)
                    self._scegli(scelti)
                    self._mode = "none"
                    return
                if item in scelti:          # il gruppo resta, per spostarlo insieme
                    self._select(item, [it for it in scelti if it is not item])
                else:
                    self._select(item)
                self._mode     = "move"
                self._spostato = False
                self._drag_off = pos - item.rect().topLeft()
                self._resize_origin = pos
                self._presa = [(it, QRect(it.vista)) for it in self.selezionati()
                               if it.vista is not None]
                self._origini  = [(it, it.x, it.y) for it in self.selezionati()]
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                return

        # sul vuoto: si traccia un riquadro, che prende gli oggetti tutti dentro
        if not aggiungi:
            self._select(None)
        self._mode  = "banda"
        self._banda = (pos, pos)
        self.setFocus()

    def mouseMoveEvent(self, ev):
        pos = ev.position().toPoint()

        # Cursore hover
        for item in reversed(self._in_ordine()):
            if item.handle_rect().contains(pos):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                break
            if item.rect().contains(pos):
                self.setCursor(Qt.CursorShape.OpenHandCursor)
                break
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

        if not (ev.buttons() & Qt.MouseButton.LeftButton):
            return
        if self._mode == "banda":
            self._banda = (self._banda[0], pos)
            self.update()
            return
        if self._selected is None:
            return

        if self._vero and self._selected.vista is not None and self._mode in ("move", "resize"):
            d = pos - self._resize_origin
            self._spostato = self._spostato or bool(d.x() or d.y())
            for it, prima in self._presa:
                it.vista = (prima.translated(d) if self._mode == "move"
                            else prima.adjusted(0, 0, max(d.x(), 12 - prima.width()),
                                                max(d.y(), 12 - prima.height())))
            self.update()

        elif self._mode == "move":
            new_pos = pos - self._drag_off
            if self._aggancio:          # già durante il trascinamento
                new_pos = QPoint(round(new_pos.x() / self._passo) * self._passo,
                                 round(new_pos.y() / self._passo) * self._passo)
            x0, y0 = next((x, y) for it, x, y in self._origini if it is self._selected)
            dx, dy = new_pos.x() - x0, new_pos.y() - y0
            if self._grid_visible:
                # Con griglia: confina dentro il canvas (tutto il gruppo)
                dx = max(-min(x for _, x, _y in self._origini),
                         min(dx, self._canvas_w - max(x + it.w for it, x, _y in self._origini)))
                dy = max(-min(y for _, _x, y in self._origini),
                         min(dy, self._canvas_h - max(y + it.h for it, _x, y in self._origini)))
            # Senza griglia: posizione libera (può uscire dal canvas durante il drag)
            self._spostato = self._spostato or bool(dx or dy)
            for it, x, y in self._origini:
                it.x, it.y = x + dx, y + dy
                if it.tipo == "pulsante" and (dx or dy):
                    it.props["libero"] = True
            self.update()

        elif self._mode == "resize":
            delta = pos - self._resize_origin
            ow, oh = self._resize_orig_wh
            w, h = ow + delta.x(), oh + delta.y()
            if self._aggancio:
                w = round(w / self._passo) * self._passo
                h = round(h / self._passo) * self._passo
            self._selected.w = max(_minimo(self._selected.tipo), w)
            self._selected.h = max(_minimo(self._selected.tipo), h)
            self.update()

    def mouseReleaseEvent(self, ev):
        if self._mode == "banda":
            riquadro = QRect(*self._banda).normalized()
            scelti = self.selezionati()
            scelti += [it for it in self.items
                       if riquadro.contains(it.rect()) and it not in scelti]
            self._banda = None
            self._scegli(scelti)
        elif self._mode == "move" and not self._spostato:
            self._select(self._selected)          # un clic semplice: resta solo quello
        elif self._selected and self._mode in ("move", "resize"):
            fuori, sul_vero = [], False
            if self._vero and self._selected.vista is not None:
                if not self._spostato:
                    self._mode = "none"
                    return
                self._porta_nel_designer()
                sul_vero = True
            elif not self._grid_visible:
                # Senza griglia: elimina i widget rilasciati fuori dal canvas
                fuori = [it for it in self.selezionati()
                         if it.x + it.w <= 0 or it.x >= self._canvas_w
                         or it.y + it.h <= 0 or it.y >= self._canvas_h]
            if fuori:
                for it in fuori:
                    self.items.remove(it)
                self._select(None)
                self.eliminati.emit(fuori)
            elif self._mode == "resize":
                self._aggancia(self._selected)
            elif self._aggancio and not (sul_vero and self._selected.tipo == "pulsante"):
                # il gruppo si aggancia insieme: le distanze tra gli oggetti non cambiano
                x, y = self._selected.x, self._selected.y
                dx = round(x / self._passo) * self._passo - x
                dy = round(y / self._passo) * self._passo - y
                for it in self.selezionati():
                    it.x, it.y = it.x + dx, it.y + dy
            self.layout_changed.emit()
        self._mode = "none"
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def mouseDoubleClickEvent(self, ev):
        pass  # futuro: rename inline

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
        elif ev.key() == Qt.Key.Key_A and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._scegli(list(self.items))
        # Frecce: movimento fine
        elif self._selected:
            fine = ev.modifiers() & Qt.KeyboardModifier.ShiftModifier or not self._aggancio
            d = 1 if fine else self._passo
            k = ev.key()
            passi = {Qt.Key.Key_Left: (-d, 0), Qt.Key.Key_Right: (d, 0),
                     Qt.Key.Key_Up: (0, -d), Qt.Key.Key_Down: (0, d)}
            if k not in passi:
                return
            for it in self.selezionati():
                it.x, it.y = it.x + passi[k][0], it.y + passi[k][1]
                if it.tipo == "pulsante":
                    it.props["libero"] = True
            self.layout_changed.emit()
            self.update()

    # ── Selezione e allineamento ──────────────────────────────────────

    def selezionati(self) -> list:
        """Gli elementi selezionati; il primo è quello mostrato nelle proprietà."""
        return ([self._selected] if self._selected else []) + self._altri

    def _scegli(self, elementi: list):
        """Seleziona gli elementi dati; l'ultimo è quello mostrato nelle proprietà."""
        self._select(elementi[-1] if elementi else None, elementi[:-1])

    def allinea(self, come: str):
        """Allinea, distribuisce o uguaglia gli oggetti selezionati (_COMANDI_ALLINEA).
        Le posizioni risultanti sono esatte: non si agganciano alla griglia."""
        scelti = self.selezionati()
        if len(scelti) < (3 if come.startswith("distr") else 2):
            return
        sinistra = min(it.x for it in scelti)
        alto     = min(it.y for it in scelti)
        destra   = max(it.x + it.w for it in scelti)
        basso    = max(it.y + it.h for it in scelti)
        if come.startswith("distr"):
            pos, lato = ("x", "w") if come == "distr_o" else ("y", "h")
            fila = sorted(scelti, key=lambda it: getattr(it, pos))
            fine = max(getattr(it, pos) + getattr(it, lato) for it in fila)
            spazio = (fine - getattr(fila[0], pos)
                      - sum(getattr(it, lato) for it in fila)) / (len(fila) - 1)
            qui = float(getattr(fila[0], pos))
            for it in fila:
                setattr(it, pos, round(qui))
                qui += getattr(it, lato) + spazio
        else:
            larga, alta = max(it.w for it in scelti), max(it.h for it in scelti)
            for it in scelti:
                if come == "alto":
                    it.y = alto
                elif come == "basso":
                    it.y = basso - it.h
                elif come == "sinistra":
                    it.x = sinistra
                elif come == "destra":
                    it.x = destra - it.w
                elif come == "centro_o":
                    it.x = round((sinistra + destra - it.w) / 2)
                elif come == "centro_v":
                    it.y = round((alto + basso - it.h) / 2)
                elif come == "larghezza":
                    it.w = larga
                elif come == "altezza":
                    it.h = alta
        for it in scelti:
            if it.tipo == "pulsante":
                it.props["libero"] = True
        self.layout_changed.emit()
        self.update()

    def menu_allinea(self, menu: QMenu):
        """Riempie il menu con i comandi; spenti quelli a cui mancano oggetti."""
        menu.clear()
        menu.setToolTipsVisible(True)
        quanti = len(self.selezionati())
        for voce in _COMANDI_ALLINEA:
            if voce is None:
                menu.addSeparator()
                continue
            chiave, testo, spiegazione, servono = voce
            azione = menu.addAction(_icona_allinea(chiave), tr(testo))
            azione.setToolTip(tr(spiegazione))
            azione.setEnabled(quanti >= servono)
            azione.triggered.connect(lambda _=False, c=chiave: self.allinea(c))

    def contextMenuEvent(self, ev):
        for item in reversed(self._in_ordine()):
            if item.rect().contains(ev.pos()):
                if item not in self.selezionati():
                    self._select(item)
                break
        menu = QMenu(self)
        self.menu_allinea(menu)
        # col tasto destro manca il pulsante «Allinea» a dire di che cosa si tratta
        titolo = QAction(tr("Allinea"), menu)
        titolo.setEnabled(False)
        menu.insertAction(menu.actions()[0], titolo)
        menu.exec(ev.globalPos())

    def _aggancia(self, item):
        if self._aggancio:
            item.snap(self._passo)

    def _select(self, item, altri=()):
        self._selected = item
        self._altri = list(altri)
        self.selection_changed.emit(item)
        self.setFocus()
        self.update()

    # ── Rendering ─────────────────────────────────────────────────────

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Sfondo
        p.fillRect(self.rect(), QColor(BG))

        # Griglia
        if self._grid_visible:
            p.setPen(QPen(QColor(BORDER).darker(115), 1, Qt.PenStyle.DotLine))
            # linee a ogni passo, o ogni quattro se il passo è troppo fitto
            tratto = self._passo if self._passo >= 16 else self._passo * 4
            for gx in range(0, self._canvas_w, tratto):
                p.drawLine(gx, 0, gx, self._canvas_h)
            for gy in range(0, self._canvas_h, tratto):
                p.drawLine(0, gy, self._canvas_w, gy)

        if self._vero:                         # il tavolo della partita a mano
            immagine = self._vero["immagine"]
            misura = immagine.deviceIndependentSize()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(QRectF(4, 4, misura.width() * self._scala_vera,
                                misura.height() * self._scala_vera),
                         immagine, QRectF(immagine.rect()))

        # Tavolo del gioco esportato, come nella rigiocata
        elif self.sfondo and self._sfondo_acceso:
            immagine, sx, sy = self.sfondo
            p.setOpacity(0.55)
            p.drawPixmap(sx, sy, immagine)
            p.setOpacity(1.0)

        # Items
        for item in self._in_ordine():
            self._draw_item(p, item, item in self.selezionati())
        if self.avviso:
            p.setPen(QPen(QColor(MUTED)))
            p.setFont(QFont("sans-serif", 8))
            p.drawText(self.rect().adjusted(8, 8, -8, -6),
                       Qt.AlignmentFlag.AlignBottom | Qt.TextFlag.TextWordWrap, self.avviso)
        if self._banda:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(SEL_COLOR), 1, Qt.PenStyle.DashLine))
            p.drawRect(QRect(*self._banda).normalized())

    def _in_ordine(self) -> list:
        """Elementi dal più basso al più alto: le cornici stanno sotto, perché dentro ci
        sono altre zone (le basi del Crescent); tra gli altri prima i più grandi, così un
        riquadro dentro un altro (le basi tra le righe di Fortress, gli anelli di una
        stella) resta visibile e si può cliccare."""
        return sorted(self.items, key=lambda it: (it.tipo != "cornice", -(it.rect().width() * it.rect().height())))

    def _draw_item(self, p: QPainter, item: CanvasItem, selected: bool):
        r      = item.rect()
        tipo   = item.tipo
        color  = QColor(_TIPO_COLOR[tipo])
        sel_c  = QColor(SEL_COLOR)

        # solo la cornice se sotto il tavolo vero lo disegna già
        if self._vero and item.nome not in self._vero.get("vuoti", ()):
            fondo = QColor(color)
            fondo.setAlpha(60 if selected else 0)
            p.setBrush(QBrush(fondo))
            p.setPen(QPen(sel_c if selected else color, 2 if selected else 1,
                          Qt.PenStyle.DashLine))
            p.drawRoundedRect(r, 6, 6)
            p.setBrush(QBrush(sel_c if selected else color))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(item.handle_rect())
            if selected:
                p.setFont(QFont("monospace", 8, QFont.Weight.Bold))
                nome = QRect(r.x(), r.bottom() + 2,
                             p.fontMetrics().horizontalAdvance(item.nome) + 10, 16)
                p.setBrush(QBrush(QColor(0, 0, 0, 190)))
                p.drawRoundedRect(nome, 3, 3)
                p.setPen(QPen(QColor("#ffffff")))
                p.drawText(nome, Qt.AlignmentFlag.AlignCenter, item.nome)
            return

        # --- Corpo widget (trasparente se sotto c'è il tavolo originale) ---
        bg_c = color.darker(260)
        sotto = (not self._vero and self.sfondo is not None and self._sfondo_acceso
                 and item.tipo not in TIPI_NON_ZONA
                 and (self.nomi_zone is None or item.nome in self.nomi_zone()))
        if sotto:
            bg_c.setAlpha(70)
        p.setBrush(QBrush(bg_c))
        border_c = sel_c if selected else color
        p.setPen(QPen(border_c, 2 if selected else 1))
        p.drawRoundedRect(r, 6, 6)

        # --- Anteprima visiva per tipo ---
        p.save()
        p.setClipRect(r.adjusted(2, 2, -2, -2))
        # Con il tavolo vero sotto, il widget è solo il riquadro della zona:
        # le carte sono quelle dell'immagine.
        if not sotto:
            self._draw_preview(p, item, r, color)
        p.restore()

        # --- Label ---
        p.setPen(QPen(QColor(TEXT)))
        p.setFont(QFont("monospace", 9, QFont.Weight.Bold))
        fm   = p.fontMetrics()
        lbl  = item.nome
        tw   = fm.horizontalAdvance(lbl)
        # Sfondo label
        label_r = QRect(r.x() + 4, r.y() + 4, min(tw + 8, r.width() - 8), 18)
        p.setBrush(QBrush(QColor(0, 0, 0, 140)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(label_r, 3, 3)
        p.setPen(QPen(color.lighter(160)))
        p.setFont(QFont("monospace", 8, QFont.Weight.Bold))
        p.drawText(label_r.adjusted(4, 2, 0, 0), Qt.AlignmentFlag.AlignLeft, lbl)

        # --- Handle resize ---
        handle = item.handle_rect()
        hc     = sel_c if selected else color.lighter(130)
        p.setBrush(QBrush(hc))
        p.setPen(QPen(hc, 1))
        p.drawRect(handle)

        # --- Selezione: highlight bordo ---
        if selected:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(sel_c, 2, Qt.PenStyle.DashLine))
            p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 7, 7)

    def _draw_preview(self, p: QPainter, item: CanvasItem, r: QRect, color: QColor):
        """Anteprima simbolica del tipo di widget."""
        tipo = item.tipo
        cx, cy = r.center().x(), r.center().y()
        cw, ch = r.width(), r.height()
        card_w  = min(36, max(20, cw // 4))
        card_h  = int(card_w * 1.4)

        def draw_card(x, y, w=card_w, h=card_h, faceup=True, alpha=200):
            cc = QColor(color)
            cc.setAlpha(alpha)
            bg = QColor(PANEL2)
            bg.setAlpha(alpha)
            p.setBrush(QBrush(bg if faceup else cc.darker(150)))
            p.setPen(QPen(cc, 1))
            p.drawRoundedRect(int(x), int(y), w, h, 3, 3)
            if faceup:
                p.setPen(QPen(cc.lighter(160)))
                p.setFont(QFont("serif", max(7, w // 4)))
                p.drawText(int(x + 3), int(y + w // 3 + 4), "A")

        disp, anello = disposizione_zona(item.props)
        if disp == "stella":
            # pile sull'anello della stella: angoli e metà dei lati del rettangolo
            n = int(item.props.get("n", 8))
            x0, y0, w0, h0 = r.x() + 4, r.y() + 22, cw - 8, ch - 26
            uno = misura_stella(anello, 1, 1.4)
            mw = max(6, min(card_w, int(w0 / uno[0]), int(h0 / uno[1])))
            mh = int(mw * 1.4)
            for ex, ey in stella_in_rettangolo(anello, n, anello, x0, y0, w0, h0, mw, mh):
                draw_card(int(ex), int(ey), w=mw, h=mh, alpha=180)
            return
        if disp in ("triangolo", "celle"):
            posti = posti_celle(item.props, int(item.props.get("n", 10)))
            x_min, y_min = min(x for x, _ in posti), min(y for _, y in posti)
            posti = [(x - x_min, y - y_min) for x, y in posti]
            colonne = max(x for x, _ in posti) + 1
            righe = max(y for _, y in posti) + 1
            x0, y0, w0, h0 = r.x() + 4, r.y() + 22, cw - 8, ch - 26
            mw = max(6, min(card_w, int(w0 / colonne) - 3, int((h0 / righe - 3) / 1.4)))
            mh = int(mw * 1.4)
            sinistra = x0 + (w0 - colonne * (mw + 3)) / 2
            for x, riga in posti:
                draw_card(int(sinistra + x * (mw + 3)), int(y0 + riga * (mh + 3)), w=mw, h=mh, alpha=180)
            return
        if disp == "trapunta":
            colonne = max(1, int(item.props.get("n_cols", 8) or 8))
            n = int(item.props.get("n", 64))
            righe = -(-n // colonne)
            x0, y0, w0, h0 = r.x() + 4, r.y() + 22, cw - 8, ch - 26
            # passo = 1,2 larghezze di carta; l'ultima cella è lunga 1,4
            mw = max(4, min(card_w, int(w0 / (1.2 * colonne + 0.2)), int(h0 / (1.2 * righe + 0.2))))
            mh, passo = int(mw * 1.4), mw * 1.2 + 1
            sinistra = x0 + (w0 - (colonne - 1) * passo - mh) / 2
            for i in range(n):
                riga, col = divmod(i, colonne)
                cx, cy = sinistra + mh / 2 + col * passo, y0 + mh / 2 + riga * passo
                w_, h_ = (mw, mh) if (riga + col) % 2 == 0 else (mh, mw)
                draw_card(int(cx - w_ / 2), int(cy - h_ / 2), w=w_, h=h_, alpha=180)
            return
        if disp == "due_colonne":
            righe = (int(item.props.get("n_cols", 0) or 0) * int(item.props.get("n_rows", 1) or 1)
                     or int(item.props.get("n", 12)))
            righe = (righe + 1) // 2
            x0, y0, w0, h0 = r.x() + 4, r.y() + 22, cw - 8, ch - 26
            mh = max(8, min(int(h0 / max(1, righe)) - 2, int(card_w * 1.4)))
            mw = int(mh / 1.4)
            for riga in range(righe):
                for x in (x0, x0 + w0 - mw):
                    draw_card(int(x), int(y0 + riga * (mh + 2)), w=mw, h=mh, alpha=180)
            return
        if disp == "specchio":
            # file a coppie ai lati del centro, aperte verso l'esterno
            righe = (int(item.props.get("n", 10)) + 1) // 2
            x0, y0, w0, h0 = r.x() + 4, r.y() + 22, cw - 8, ch - 26
            mh = max(8, min(int(h0 / max(1, righe)) - 2, int(card_w * 1.4)))
            mw = int(mh / 1.4)
            for riga in range(righe):
                for verso in (-1, 1):
                    for k in range(4):
                        x = x0 + w0 / 2 + verso * (mw * 0.7 + k * mw * 0.45) - (mw if verso < 0 else 0)
                        draw_card(int(x), int(y0 + riga * (mh + 2)), w=mw, h=mh, alpha=180)
            return
        if disp == "serpente":
            # carte affiancate; al bordo si scende e si torna indietro
            x0, y0, w0, h0 = r.x() + 4, r.y() + 22, cw - 8, ch - 26
            mw = max(6, min(card_w, int(h0 / 1.4 / 2) - 3))
            mh = int(mw * 1.4)
            per_riga = max(1, int((w0 + 3) // (mw + 3)))
            for ex, ey in serpente(per_riga + per_riga // 2, x0, y0, w0, mw, mh, 3):
                draw_card(int(ex), int(ey), w=mw, h=mh, alpha=180)
            return

        if tipo in ("pila", "pozzo"):
            # 3 carte sfalsate, ultima scoperta
            for i in range(3):
                draw_card(cx - card_w//2 + i*3, cy - card_h//2 + i*2,
                          faceup=(i==2), alpha=100 + i*50)

        elif tipo == "tallone":
            # Dorso coperto
            for i in range(3):
                draw_card(cx - card_w//2 + i*3, cy - card_h//2 + i*2,
                          faceup=False, alpha=120 + i*40)

        elif tipo == "riga":
            n    = max(1, min(int(item.props.get("n", 4)), 26))
            step = min(card_w + 4, (cw - 8) / n)
            larg = int(max(6, min(card_w, step - 2)))
            x0   = cx - (step * (n - 1) + larg) / 2
            for i in range(n):
                draw_card(x0 + i * step, cy - card_h//2, w=larg, alpha=180)

        elif tipo == "colonna":
            n    = item.props.get("n", 5)
            step = min(card_h // 3, (ch - 16) // max(n, 1))
            y0   = r.y() + 24
            for i in range(min(n, 8)):
                draw_card(cx - card_w//2, y0 + i * step, alpha=180)

        elif tipo == "griglia":
            nc   = max(1, min(int(item.props.get("n_cols", 3)), 26))
            nr   = max(1, min(int(item.props.get("n_rows", 2)), 12))
            sw   = min(card_w + 4, (cw - 8) // nc)
            sh   = min(card_h + 4, (ch - 26) // nr)
            x0   = cx - (sw * nc) // 2
            y0   = r.y() + 24
            for row in range(nr):
                for col in range(nc):
                    draw_card(x0 + col*sw, y0 + row*sh, w=max(4, sw-3), h=max(4, sh-3))

        elif tipo == "circolare":
            n    = item.props.get("n", 6)
            rad  = min(cw, ch) // 2 - card_h // 2 - 8
            for i in range(min(n, 12)):
                angle  = 2 * math.pi * i / n - math.pi / 2
                ex     = cx + rad * math.cos(angle) - card_w // 2
                ey     = cy + rad * math.sin(angle) - card_h // 2
                draw_card(ex, ey, alpha=180)

        elif tipo == "cornice":
            n = int(item.props.get("n", 16))
            x0, y0, w0, h0 = r.x() + 4, r.y() + 22, cw - 8, ch - 26
            if str(item.props.get("disposizione", "")).replace(" ", "") == "arco":
                # pile su un arco: carte piccole quanto serve perché non si sovrappongano
                mw = max(8, min(card_w, int(carta_arco(n, w0, h0, 1.4))))
                mh = int(mw * 1.4)
                posti = arco_in_rettangolo(n, x0, y0, w0, h0, mw, mh)
            else:
                lati = ripartisci_lati(n, item.props.get("lati", ""), w0, h0)
                larghe, alte = misura_cornice(lati)
                # carte piccole quanto serve perché stiano affiancate lungo i lati
                mw = max(8, min(card_w, int(w0 / larghe) - 3, int(h0 / alte / 1.4) - 3))
                mh = int(mw * 1.4)
                posti = cornice_in_rettangolo(lati, x0, y0, w0, h0, mw, mh)
            for ex, ey in posti:
                draw_card(int(ex), int(ey), w=mw, h=mh, alpha=180)

        elif tipo == "flauto_di_pan":
            n      = item.props.get("n", 5)
            flip_h = bool(item.props.get("flip_h", 0))
            flip_v = bool(item.props.get("flip_v", 0))
            step   = min(card_w + 6, (cw - 12) // max(n, 1))
            x0     = r.x() + 8
            y_base = r.y() + ch - 20
            for i in range(min(n, 8)):
                # flip_h: specchia l'indice colonna (pile più alte a sinistra)
                col_i  = (n - 1 - i) if flip_h else i
                pile_h = min(5, 1 + col_i)
                for j in range(pile_h):
                    # flip_v: pile crescono dall'alto verso il basso
                    if flip_v:
                        draw_card(x0 + i*step, r.y() + 16 + j * (card_h // 3),
                                  w=step-4, h=card_h-4, faceup=(j==pile_h-1), alpha=160)
                    else:
                        draw_card(x0 + i*step, y_base - j * (card_h // 3) - card_h,
                                  w=step-4, h=card_h-4, faceup=(j==pile_h-1), alpha=160)

        elif tipo == "piramide":
            # PIRAMIDE CLASSICA: righe separate, 1 cima, ogni riga ha row+1 carte.
            # Carta (r,c) è libera se (r+1,c) e (r+1,c+1) sono entrambe rimosse.
            n_righe = item.props.get("n_righe", 4)
            CW_P    = 34
            CH_P    = int(CW_P * 1.4)          # ~47px
            SX      = CW_P + 2                 # 36px
            GAP_Y   = 8                        # gap tra righe (non sovrapposte)
            SY      = CH_P + GAP_Y             # 55px
            cx      = r.x() + cw // 2         # centro orizzontale del widget
            y0      = r.y() + 20
            for row in range(n_righe):
                n_in_row = row + 1
                x_start  = cx - (n_in_row * SX) // 2
                y        = y0 + row * SY
                for ci in range(n_in_row):
                    # Libera solo se è l'ultima riga o non coperta
                    libera = (row == n_righe - 1)
                    draw_card(x_start + ci * SX, y,
                              w=CW_P, h=CH_P,
                              faceup=libera, alpha=130 + row * 25)

        elif tipo == "tripeaks":
            # TRIPEAKS: N picchi sovrapposti con riga base condivisa.
            # Le righe si sovrappongono verticalmente (SY < CH_P).
            # Carta libera = entrambe le carte sottostanti rimosse.
            # n_base = N*(R-1)+1  (base condivisa tra picchi).
            n_picchi = item.props.get("n_picchi", 3)
            n_righe  = item.props.get("n_righe", 4)
            CW_P     = 34
            CH_P     = int(CW_P * 1.4)         # ~47px
            SX       = CW_P + 2                # 36px
            SY       = CH_P - CH_P // 3        # ~32px (sovrapposizione ~15px)
            n_base   = n_picchi * (n_righe - 1) + 1
            # x_orig centra la riga BASE nel widget
            cx     = r.x() + cw // 2
            x_orig = cx - (n_base * SX) // 2
            y0     = r.y() + 20
            slots_pk = n_righe - 1             # slot base per picco
            for row in range(n_righe):
                y = y0 + row * SY
                if row < n_righe - 1:
                    n_in_row = row + 1
                    for pk in range(n_picchi):
                        # x_start centra n_in_row carte nei slots_pk slot del picco pk
                        # + SX//2 allinea il baricentro dei picchi con quello della base
                        pk_x0   = x_orig + pk * slots_pk * SX
                        x_start = pk_x0 + ((slots_pk - n_in_row) * SX) // 2 + SX // 2
                        for ci in range(n_in_row):
                            draw_card(x_start + ci * SX, y,
                                      w=CW_P, h=CH_P,
                                      faceup=(row == n_righe - 2),
                                      alpha=110 + row * 30)
                else:
                    # Riga base: n_base carte, centrate con x_orig
                    for ci in range(n_base):
                        draw_card(x_orig + ci * SX, y,
                                  w=CW_P, h=CH_P,
                                  faceup=True, alpha=210)

        elif tipo == "contatore":
            p.setPen(QPen(color.lighter(160)))
            f = QFont("monospace", 14, QFont.Weight.Bold)
            f.setPixelSize(max(8, min(r.height() - 22, r.width() // 2)))
            p.setFont(f)
            p.drawText(r.adjusted(4, 20, -4, -2),        # sotto il nome
                       Qt.AlignmentFlag.AlignCenter, "42")

        elif tipo == "pulsante":
            p.setPen(QPen(color.lighter(160)))
            p.setFont(QFont("monospace", 10, QFont.Weight.Bold))
            azione = str(item.props.get("azione", "")) or tr("(azione?)")
            p.drawText(r.adjusted(6, 18, -6, -2), Qt.AlignmentFlag.AlignCenter,
                       azione.replace("_", " ").capitalize())

    # ── API pubblica ───────────────────────────────────────────────────

    def clear(self):
        self.items.clear()
        self.sfondo = None
        self._select(None)
        self.layout_changed.emit()
        self.update()

    def delete_selected(self):
        scelti = [it for it in self.selezionati() if it in self.items]
        if scelti:
            for it in scelti:
                self.items.remove(it)
            self._select(None)
            self.eliminati.emit(scelti)
            self.layout_changed.emit()
            self.update()

    def svuota(self):
        """«Svuota» della barra: come clear, ma è l'utente che elimina i widget."""
        scelti = list(self.items)
        self.items.clear()
        self.sfondo = None
        self._select(None)
        if scelti:
            self.eliminati.emit(scelti)
        self.layout_changed.emit()
        self.update()

    def to_json(self) -> str:
        return json.dumps([i.to_dict() for i in self.items], indent=2)

    def from_json(self, s: str):
        try:
            data = json.loads(s)
            CanvasItem._counter = 0
            self.items = [CanvasItem.from_dict(d) for d in data]
            self._select(None)
            self.layout_changed.emit()
            self.update()
        except Exception:
            pass

    def get_zones(self) -> list[dict]:
        """
        Ritorna lista zone compatibile con tableau_spec["zone"]. Un elemento
        creato da una zona del gioco («Esporta in Wizard») ricorda il tipo di
        zona vero in props["tipo_zona"] (es. basi_seme, che non ha un widget).
        """
        return zone_degli_elementi(self.items)

    def carica_elementi(self, elementi: list[dict]):
        """Sostituisce gli elementi del canvas (formato di CanvasItem.to_dict)."""
        self.items = [CanvasItem.from_dict(d) for d in elementi
                      if d.get("tipo") in TIPI_ELEMENTO]
        self._select(None)
        self.layout_changed.emit()
        self.update()


def _vero_alto_contatore() -> float:
    from ui.gioca_partita import _ALTO_CONTATORE      # qui: importarlo in testa è un ciclo
    return _ALTO_CONTATORE


# ---------------------------------------------------------------------------
# Pannello proprietà (item selezionato)
# ---------------------------------------------------------------------------

class _ElencoRegole(QComboBox):
    """Elenco a discesa delle regole del gioco, riletto a ogni apertura: nel frattempo
    la scheda Mosse può essere cambiata."""

    def __init__(self, regole, scelta: str, parent=None):
        super().__init__(parent)
        self._regole = regole           # () → nomi delle regole, o None
        self.riempi(scelta)

    def riempi(self, scelta: str):
        nomi = list(dict.fromkeys(self._regole() if self._regole else []))
        self.clear()
        self.addItem(tr("(nessuna)"), "")
        for nome in nomi:
            self.addItem(nome, nome)
        # trattino e trattino basso nel nome di una regola si equivalgono
        uguale = next((n for n in nomi if n.replace("-", "_") == scelta.replace("-", "_")), None)
        if scelta and uguale is None:              # resta visibile quella scritta
            self.addItem(tr("{scelta} (non c'è)", scelta=scelta), scelta)
        self.setCurrentIndex(self.findData(uguale or scelta))
        self._spiega()

    def _spiega(self):
        """Suggerimento su ogni voce: che cosa fa la regola (scheda Mosse)."""
        from ui import glossario_mosse
        mosse = getattr(self.window(), "_get_mosse_dsl", lambda: [])()
        testi_voci = {m["nome"]: glossario_mosse.descrizione_mossa(m) for m in mosse}
        for i in range(self.count()):
            testo = testi_voci.get(self.itemData(i))
            if self.itemData(i) == "":
                testo = tr("Il pulsante non fa nessuna regola.")
            if testo:
                self.setItemData(i, textwrap.fill(testo, 80), Qt.ItemDataRole.ToolTipRole)

    def showPopup(self):
        self.riempi(self.currentData())
        super().showPopup()


class _ElencoConteggi(_ElencoRegole):
    """Elenco a discesa di ciò che un contatore può contare, riletto a ogni apertura."""

    def riempi(self, scelta: str):
        voci = list(self._regole() if self._regole else [])
        self.clear()
        for testo, valore in voci:
            self.addItem(testo, valore)
        if self.findData(scelta) < 0:               # resta visibile quello scritto
            self.addItem(scelta, scelta)
        self.setCurrentIndex(self.findData(scelta))
        self._spiega()

    def _spiega(self):
        """Suggerimento su ogni voce: che cosa conta."""
        from ui import glossario_mosse
        significati = glossario_mosse.significati("zone.conta")
        for i in range(self.count()):
            valore = str(self.itemData(i))
            # «mosse(pesca)» è la voce «mosse(regola)» del vocabolario
            testo = significati.get(valore) or next(
                (t for v, t in significati.items()
                 if "(" in v and valore.startswith(v.split("(")[0] + "(")), None)
            if testo:
                self.setItemData(i, textwrap.fill(testo, 80), Qt.ItemDataRole.ToolTipRole)


class PropPanel(QWidget):
    """Pannello laterale destro: proprietà dell'item selezionato."""

    changed = pyqtSignal()
    modificato = pyqtSignal(object, str)     # elemento, nome che aveva prima
    configura = pyqtSignal(object)           # pulsante da configurare

    def __init__(self, parent=None):
        super().__init__(parent)
        self._item: Optional[CanvasItem] = None
        self._updating = False
        self.regole = None              # () → nomi delle regole (per i pulsanti)
        self.conteggi = None            # () → [(testo, valore)] di ciò che un contatore può contare

        self.setFixedWidth(190)
        self.setObjectName("designerProps")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(stile_pannello("designerProps", PANEL2, "border-left"))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        title = QLabel(tr("PROPRIETÀ"))
        title.setStyleSheet(f"color: {MUTED}; font-size: 10px; font-weight: 700; "
                             f"letter-spacing: 2px;")
        lay.addWidget(title)

        # Form
        form_box = QGroupBox()
        form_box.setStyleSheet(f"QGroupBox {{ border: none; }}")
        self._form = QFormLayout(form_box)
        self._form.setSpacing(6)
        self._form.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(form_box)

        def field(label):
            lbl = QLabel(label)
            lbl.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
            return lbl

        # Nome
        self._ed_nome = QLineEdit()
        self._ed_nome.setStyleSheet(self._inp_style())
        self._ed_nome.textChanged.connect(self._on_nome)
        self._form.addRow(field(tr("Nome:")), self._ed_nome)

        # Etichetta
        self._ed_label = QLineEdit()
        self._ed_label.setStyleSheet(self._inp_style())
        self._ed_label.textChanged.connect(self._on_label)
        self._form.addRow(field(tr("Etichetta:")), self._ed_label)

        # X, Y
        self._sp_x = self._spinbox(); self._sp_x.setRange(0, CANVAS_W)
        self._sp_y = self._spinbox(); self._sp_y.setRange(0, CANVAS_H)
        self._sp_x.valueChanged.connect(lambda v: self._set_attr("x", v))
        self._sp_y.valueChanged.connect(lambda v: self._set_attr("y", v))
        self._form.addRow(field("X:"), self._sp_x)
        self._form.addRow(field("Y:"), self._sp_y)

        # W, H
        self._sp_w = self._spinbox(); self._sp_w.setRange(MIN_W, CANVAS_W)
        self._sp_h = self._spinbox(); self._sp_h.setRange(MIN_H, CANVAS_H)
        self._sp_w.valueChanged.connect(lambda v: self._set_attr("w", v))
        self._sp_h.valueChanged.connect(lambda v: self._set_attr("h", v))
        self._form.addRow(field("W:"), self._sp_w)
        self._form.addRow(field("H:"), self._sp_h)

        # Separatore proprietà strutturali
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {BORDER};")
        lay.addWidget(sep)

        struct_title = QLabel(tr("STRUTTURA"))
        struct_title.setStyleSheet(f"color: {MUTED}; font-size: 10px; font-weight: 700; "
                                    f"letter-spacing: 2px;")
        lay.addWidget(struct_title)

        struct_box = QGroupBox()
        struct_box.setStyleSheet("QGroupBox { border: none; }")
        self._struct_form = QFormLayout(struct_box)
        self._struct_form.setSpacing(6)
        self._struct_form.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(struct_box)
        self._struct_widgets: list[QWidget] = []

        lay.addStretch()
        self.set_item(None)

    def _inp_style(self):
        return (f"background: {BG}; color: {TEXT}; border: 1px solid {BORDER}; "
                f"border-radius: 4px; padding: 3px 6px; font-size: 11px;")

    def _spinbox(self):
        sb = QSpinBox()
        sb.setStyleSheet(self._inp_style())
        sb.setRange(0, 9999)
        sb.setFixedHeight(26)
        return sb

    def set_item(self, item: Optional[CanvasItem]):
        self._item = item
        self._updating = True
        has = item is not None

        self._ed_nome.setEnabled(has)
        self._ed_label.setEnabled(has)
        for sp in (self._sp_x, self._sp_y, self._sp_w, self._sp_h):
            sp.setEnabled(has)

        if has:
            self._ed_nome.setText(item.nome)
            self._ed_label.setText(item.label)
            self._sp_w.setMinimum(_minimo(item.tipo))
            self._sp_h.setMinimum(_minimo(item.tipo))
            self._sp_x.setValue(item.x)
            self._sp_y.setValue(item.y)
            self._sp_w.setValue(item.w)
            self._sp_h.setValue(item.h)

        # Ricostruisce i campi strutturali
        for w in self._struct_widgets:
            self._struct_form.removeRow(0)
        self._struct_widgets.clear()

        if has and item.props:
            # Proprietà flip (solo flauto_di_pan): usa QCheckBox
            FLIP_KEYS = {"flip_h", "flip_v"}
            FLIP_LABELS = {"flip_h": tr("Specchio D/S:"), "flip_v": tr("Specchio A/B:")}
            for k, v in item.props.items():
                if k == "n" and "n_cols" in item.props:
                    continue        # nelle griglie viene da colonne × righe
                lbl_text = FLIP_LABELS.get(k, f"{k}:")
                lbl = QLabel(lbl_text)
                lbl.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
                if k in FLIP_KEYS:
                    chk = QCheckBox()
                    chk.setChecked(bool(v))
                    chk.setStyleSheet(f"color: {TEXT};")
                    key = k
                    chk.toggled.connect(lambda checked, _k=key: self._set_prop(_k, int(checked)))
                    self._struct_form.addRow(lbl, chk)
                    self._struct_widgets.append(chk)
                elif k == "lati":
                    # Lati di una cornice: modificabili (es. sinistra:3,alto:10,destra:3)
                    ed = QLineEdit(v)
                    ed.setToolTip(tr("Lati con le pile, nell'ordine delle pile, ognuno con :pile "
                                     "facoltativo (es. sinistra:3,alto:10,destra:3)"))
                    ed.editingFinished.connect(lambda _e=ed: self._set_prop("lati", _e.text().replace(" ", "")))
                    self._struct_form.addRow(lbl, ed)
                    self._struct_widgets.append(ed)
                elif k == "conta":
                    # Contatore: che cosa conta (carte, mosse di una regola, ribaltamenti)
                    ed = _ElencoConteggi(self.conteggi, v)
                    ed.setStyleSheet(self._inp_style())
                    ed.setSizeAdjustPolicy(
                        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                    ed.setToolTip(tr("Che cosa conta il contatore: lo stesso campo «conta» della riga "
                                     "della zona nella scheda Tavolo"))
                    ed.activated.connect(lambda _i, _e=ed: self._set_prop("conta", _e.currentData()))
                    self._struct_form.addRow(QLabel(tr("conta:")), ed)
                    self._struct_widgets.append(ed)
                elif k == "azione":
                    # Pulsante: la regola che fa (il nome di una mossa del gioco)
                    ed = _ElencoRegole(self.regole, v)
                    ed.setStyleSheet(self._inp_style())
                    ed.setSizeAdjustPolicy(
                        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                    ed.setToolTip(tr("La regola (scheda Mosse) che il pulsante fa nella partita a mano"))
                    ed.activated.connect(lambda _i, _e=ed: self._set_prop("azione", _e.currentData()))
                    self._struct_form.addRow(lbl, ed)
                    self._struct_widgets.append(ed)
                    b = QPushButton(tr("Configura…"))
                    b.setToolTip(tr("Scegli che cosa fa il pulsante e su quali zone; "
                                    "zone e regola mancanti vengono create"))
                    b.setStyleSheet(self._inp_style())
                    b.clicked.connect(lambda _=False, _i=item: self.configura.emit(_i))
                    self._struct_form.addRow(b)
                    self._struct_widgets.append(b)
                elif isinstance(v, str):
                    # Proprietà testuali (es. tipo_zona di una zona esportata): sola lettura
                    val = QLabel(v)
                    val.setStyleSheet(f"color: {TEXT}; font-size: 11px;")
                    self._struct_form.addRow(lbl, val)
                    self._struct_widgets.append(val)
                else:
                    sp = self._spinbox()
                    sp.setRange(1, 52)
                    sp.setValue(int(v))
                    key = k
                    sp.valueChanged.connect(lambda val, _k=key: self._set_prop(_k, val))
                    self._struct_form.addRow(lbl, sp)
                    self._struct_widgets.append(sp)

        self._updating = False

    def _on_nome(self, txt):
        if self._item and not self._updating:
            prima = self._item.nome
            self._item.nome = txt or f"zona_{id(self._item)}"
            self.modificato.emit(self._item, prima)
            self.changed.emit()

    def _on_label(self, txt):
        if self._item and not self._updating:
            self._item.label = txt
            self.modificato.emit(self._item, self._item.nome)
            self.changed.emit()

    def _set_attr(self, attr, val):
        if self._item and not self._updating:
            setattr(self._item, attr, val)
            if self._item.tipo == "pulsante" and attr in ("x", "y"):
                self._item.props["libero"] = True
            self.changed.emit()

    def _set_prop(self, key, val):
        if self._item and not self._updating:
            self._item.props[key] = val
            if key in ("n_cols", "n_rows") and "n" in self._item.props:
                self._item.props["n"] = (int(self._item.props.get("n_cols", 1))
                                         * int(self._item.props.get("n_rows", 1)))
            self.modificato.emit(self._item, self._item.nome)
            self.changed.emit()

    def refresh_from_item(self):
        """Aggiorna i campi X/Y/W/H dopo un drag sul canvas."""
        if self._item and not self._updating:
            self._updating = True
            self._sp_x.setValue(self._item.x)
            self._sp_y.setValue(self._item.y)
            self._sp_w.setValue(self._item.w)
            self._sp_h.setValue(self._item.h)
            self._updating = False


# ---------------------------------------------------------------------------
# Generazione codice builder da canvas
# ---------------------------------------------------------------------------

def genera_builder_da_canvas(nome_key: str, items: list[CanvasItem]) -> str:
    """
    Genera la funzione disegna_tavolo(zona, width, height) dal canvas.

    Le coordinate vengono normalizzate sul bounding box minimo che contiene
    tutti gli item, eliminando i bordi vuoti. La scala sx/sy è calcolata
    sulla dimensione del bounding box, non del canvas intero.
    """
    items = [it for it in items if it.tipo not in TIPI_NON_ZONA]   # i pulsanti non hanno carte
    if not items:
        return "def disegna_tavolo(zona, width, height):\n    return []\n"

    # ── Bounding box di tutti gli item ────────────────────────────────
    bb_x = min(it.x for it in items)
    bb_y = min(it.y for it in items)
    bb_r = max(it.x + it.w for it in items)
    bb_b = max(it.y + it.h for it in items)
    bb_w = bb_r - bb_x   # larghezza bounding box
    bb_h = bb_b - bb_y   # altezza  bounding box

    lines = [
        "def disegna_tavolo(zona, width, height):",
        f'    """',
        f'    Builder layout per {nome_key}.',
        f'    Generato da TableauDesigner — bounding box {bb_w}x{bb_h} px.',
        f'    """',
        f"    data    = zona.get(\"data\", {{}})",
        f"    nodi    = []",
        f"    sx      = width  / {bb_w}   # fattore scala X (su bounding box)",
        f"    sy      = height / {bb_h}   # fattore scala Y (su bounding box)",
        f"    CARD_W  = int(48 * min(sx, sy, 1.0))",
        f"    CARD_H  = int(64 * min(sx, sy, 1.0))",
        f"",
    ]

    for item in items:
        tipo  = item.tipo
        nome  = item.nome
        label = item.label
        # Coordinate normalizzate: offset rispetto al bounding box
        ax = item.x - bb_x
        ay = item.y - bb_y
        aw, ah = item.w, item.h

        lines.append(f"    # ── {nome} ({tipo}) ──────────────────────────")
        lines.append(f"    {nome}_raw = data.get(\"{nome}\", [])")
        lines.append(f"    _x{nome} = int({ax} * sx)")
        lines.append(f"    _y{nome} = int({ay} * sy)")
        lines.append(f"    _w{nome} = int({aw} * sx)")
        lines.append(f"    _h{nome} = int({ah} * sy)")

        if tipo in ("pila", "pozzo"):
            lines += [
                f"    _{nome}_lst = {nome}_raw if isinstance({nome}_raw, list) else []",
                f"    _{nome}_top = _{nome}_lst[-1] if _{nome}_lst else None",
                f"    nodi.append({{",
                f"        \"carta\":      _{nome}_top,",
                f"        \"x\":          _x{nome},",
                f"        \"y\":          _y{nome},",
                f"        \"visibile\":   True,",
                f"        \"cliccabile\": False,",
                f"        \"vuoto\":      _{nome}_top is None,",
                f"        \"depth\":      len(_{nome}_lst),",
                f"        \"size\":       (_w{nome}, _h{nome}),",
                f"    }})",
            ]

        elif tipo == "tallone":
            lines += [
                f"    _{nome}_lst = {nome}_raw if isinstance({nome}_raw, list) else []",
                f"    nodi.append({{",
                f"        \"carta\":      \"##\" if _{nome}_lst else None,",
                f"        \"x\":          _x{nome},",
                f"        \"y\":          _y{nome},",
                f"        \"visibile\":   True,",
                f"        \"cliccabile\": False,",
                f"        \"vuoto\":      not _{nome}_lst,",
                f"        \"depth\":      len(_{nome}_lst),",
                f"        \"size\":       (_w{nome}, _h{nome}),",
                f"    }})",
            ]

        elif tipo == "riga":
            n = item.props.get("n", 5)
            lines += [
                f"    _{nome}_lst = {nome}_raw if isinstance({nome}_raw, list) else []",
                f"    _step_{nome} = _w{nome} // {n}",
                f"    for _i in range({n}):",
                f"        _c = _{nome}_lst[_i] if _i < len(_{nome}_lst) else None",
                f"        nodi.append({{",
                f"            \"carta\":      _c,",
                f"            \"x\":          _x{nome} + _i * _step_{nome},",
                f"            \"y\":          _y{nome},",
                f"            \"visibile\":   True,",
                f"            \"cliccabile\": False,",
                f"            \"vuoto\":      _c is None,",
                f"            \"size\":       (CARD_W, CARD_H),",
                f"            \"depth\":      0,",
                f"        }})",
            ]

        elif tipo == "colonna":
            n = item.props.get("n", 6)
            lines += [
                f"    _{nome}_lst = {nome}_raw if isinstance({nome}_raw, list) else []",
                f"    _step_{nome} = _h{nome} // {n}",
                f"    for _i in range(len(_{nome}_lst)):",
                f"        _c = _{nome}_lst[_i]",
                f"        nodi.append({{",
                f"            \"carta\":      _c,",
                f"            \"x\":          _x{nome},",
                f"            \"y\":          _y{nome} + _i * _step_{nome},",
                f"            \"visibile\":   True,",
                f"            \"cliccabile\": _i == len(_{nome}_lst) - 1,",
                f"            \"vuoto\":      False,",
                f"            \"size\":       (CARD_W, _step_{nome}),",
                f"            \"depth\":      0,",
                f"        }})",
                f"    if not _{nome}_lst:",
                f"        nodi.append({{\"carta\": None, \"x\": _x{nome}, "
                f"\"y\": _y{nome}, \"visibile\": True, \"vuoto\": True, "
                f"\"size\": (CARD_W, CARD_H), \"depth\": 0}})",
            ]

        elif tipo == "griglia":
            nc = item.props.get("n_cols", 4)
            nr = item.props.get("n_rows", 3)
            lines += [
                f"    _{nome}_raw = {nome}_raw  # lista di liste o lista piatta",
                f"    _cw_{nome}  = _w{nome} // {nc}",
                f"    _ch_{nome}  = _h{nome} // {nr}",
                f"    for _r in range({nr}):",
                f"        for _c in range({nc}):",
                f"            _idx = _r * {nc} + _c",
                f"            if isinstance(_{nome}_raw, list) and isinstance(_{nome}_raw[0] if _{nome}_raw else None, list):",
                f"                _carta = _{nome}_raw[_r][_c] if _r < len(_{nome}_raw) and _c < len(_{nome}_raw[_r]) else None",
                f"            else:",
                f"                _carta = _{nome}_raw[_idx] if _idx < len(_{nome}_raw) else None",
                f"            nodi.append({{",
                f"                \"carta\":    _carta,",
                f"                \"x\":        _x{nome} + _c * _cw_{nome},",
                f"                \"y\":        _y{nome} + _r * _ch_{nome},",
                f"                \"visibile\": True,",
                f"                \"vuoto\":    _carta is None,",
                f"                \"size\":     (_cw_{nome} - 2, _ch_{nome} - 2),",
                f"                \"depth\":    0,",
                f"            }})",
            ]

        elif tipo == "circolare":
            n = item.props.get("n", 8)
            lines += [
                f"    import math as _math",
                f"    _{nome}_lst = {nome}_raw if isinstance({nome}_raw, list) else []",
                f"    _cx_{nome}  = _x{nome} + _w{nome} // 2",
                f"    _cy_{nome}  = _y{nome} + _h{nome} // 2",
                f"    _rad_{nome} = min(_w{nome}, _h{nome}) // 2 - CARD_H // 2 - 4",
                f"    for _i in range({n}):",
                f"        _angle = 2 * _math.pi * _i / {n} - _math.pi / 2",
                f"        _ex = int(_cx_{nome} + _rad_{nome} * _math.cos(_angle) - CARD_W / 2)",
                f"        _ey = int(_cy_{nome} + _rad_{nome} * _math.sin(_angle) - CARD_H / 2)",
                f"        _c  = _{nome}_lst[_i] if _i < len(_{nome}_lst) else None",
                f"        nodi.append({{",
                f"            \"carta\":    _c,",
                f"            \"x\":        _ex,",
                f"            \"y\":        _ey,",
                f"            \"visibile\": True,",
                f"            \"vuoto\":    _c is None,",
                f"            \"size\":     (CARD_W, CARD_H),",
                f"            \"depth\":    0,",
                f"        }})",
            ]

        elif tipo == "cornice":
            n = item.props.get("n", 16)
            lati = ripartisci_lati(n, item.props.get("lati", ""), aw, ah)
            if str(item.props.get("disposizione", "")).replace(" ", "") == "arco":
                lines += [
                    f"    from core.geometria import arco_in_rettangolo as _arco",
                    f"    _{nome}_lst = {nome}_raw if isinstance({nome}_raw, list) else []",
                    f"    for _i, (_ex, _ey) in enumerate(_arco({n}, _x{nome}, _y{nome}, _w{nome}, _h{nome},",
                    f"                                         CARD_W, CARD_H)):",
                ]
            else:
                lines += [
                    f"    from core.geometria import cornice_in_rettangolo as _cornice",
                    f"    _{nome}_lst = {nome}_raw if isinstance({nome}_raw, list) else []",
                    f"    for _i, (_ex, _ey) in enumerate(_cornice({lati!r}, _x{nome}, _y{nome}, _w{nome}, _h{nome},",
                    f"                                            CARD_W, CARD_H)):",
                ]
            lines += [
                f"        _p = _{nome}_lst[_i] if _i < len(_{nome}_lst) else []",
                f"        _c = _p[-1] if isinstance(_p, list) and _p else None",
                f"        nodi.append({{",
                f"            \"carta\":    _c,",
                f"            \"x\":        int(_ex),",
                f"            \"y\":        int(_ey),",
                f"            \"visibile\": True,",
                f"            \"vuoto\":    _c is None,",
                f"            \"size\":     (CARD_W, CARD_H),",
                f"            \"depth\":    len(_p) if isinstance(_p, list) else 0,",
                f"            \"conta\":    len(_p) if isinstance(_p, list) else 0,",
                f"        }})",
            ]

        elif tipo == "flauto_di_pan":
            n      = item.props.get("n", 5)
            flip_h = bool(item.props.get("flip_h", 0))
            flip_v = bool(item.props.get("flip_v", 0))
            lines += [
                f"    _{nome}_lst = {nome}_raw if isinstance({nome}_raw, list) else []",
                f"    _step_{nome}   = _w{nome} // {n}",
                f"    _y_base_{nome} = _y{nome} + _h{nome}",
                f"    for _i in range({n}):",
                # flip_h: l'indice della colonna dati si specchia
                f"        _col_i = ({n} - 1 - _i) if {flip_h} else _i",
                f"        _pile = _{nome}_lst[_col_i] if _col_i < len(_{nome}_lst) else []",
                f"        _pile = _pile if isinstance(_pile, list) else []",
                f"        _card_step = min(CARD_H // 3, (_h{nome} - CARD_H) // max(len(_pile), 1))",
                f"        for _j, _c in enumerate(_pile):",
                f"            nodi.append({{",
                f"                \"carta\":    _c,",
                f"                \"x\":        _x{nome} + _i * _step_{nome},",
                # flip_v: le pile crescono dall'alto verso il basso
                f"                \"y\":        (_y{nome} + _j * _card_step) if {flip_v} else (_y_base_{nome} - CARD_H - _j * _card_step),",
                f"                \"visibile\": True,",
                f"                \"vuoto\":    False,",
                f"                \"size\":     (_step_{nome} - 4, CARD_H),",
                f"                \"depth\":    0,",
                f"            }})",
                f"        if not _pile:",
                f"            _empty_y = _y{nome} if {flip_v} else (_y_base_{nome} - CARD_H)",
                f"            nodi.append({{\"carta\": None, \"x\": _x{nome} + _i * _step_{nome},",
                f"                          \"y\": _empty_y, \"visibile\": True,",
                f"                          \"vuoto\": True, \"size\": (_step_{nome}-4, CARD_H), \"depth\": 0}})",
            ]

        elif tipo == "piramide":
            # Piramide classica: riga r ha r+1 carte, nessuna sovrapposizione.
            # Carta (r,c) libera se (r+1,c) e (r+1,c+1) sono None.
            n_righe = item.props.get("n_righe", 4)
            lines += [
                f"    # ── {nome} (piramide classica {n_righe} righe) ──",
                f"    _{nome}_tab = {nome}_raw if isinstance({nome}_raw, list) else []",
                f"    for _r in range({n_righe}):",
                f"        _n_in_row = _r + 1",
                f"        _row_data = _{nome}_tab[_r] if _r < len(_{nome}_tab) else []",
                f"        for _c in range(_n_in_row):",
                f"            _carta = _row_data[_c] if _c < len(_row_data) else None",
                f"            if _r + 1 < {n_righe}:",
                f"                _rd   = _{nome}_tab[_r+1] if _r+1 < len(_{nome}_tab) else []",
                f"                _esp  = ((len(_rd) <= _c   or _rd[_c]   is None) and",
                f"                         (len(_rd) <= _c+1 or _rd[_c+1] is None))",
                f"            else:",
                f"                _esp = True",
                f"            nodi.append({{",
                f"                \"carta\":      _carta,",
                f"                \"x\":          _x{nome} + _c * _step_x_{nome} + ({n_righe}-1-_r)*_step_x_{nome}//2,",
                f"                \"y\":          _y{nome} + _r * _step_y_{nome},",
                f"                \"visibile\":   True,",
                f"                \"cliccabile\": _esp and _carta is not None,",
                f"                \"vuoto\":      _carta is None,",
                f"                \"size\":       (_step_x_{nome}-2, _step_y_{nome}-2),",
                f"                \"depth\":      0,",
                f"                \"riga\":       _r,",
                f"                \"col\":        _c,",
                f"            }})",
                f"    _step_x_{nome} = _w{nome} // {n_righe}",
                f"    _step_y_{nome} = _h{nome} // {n_righe}",
            ]

        elif tipo == "tripeaks":
            # TriPeaks: N picchi sovrapposti, base condivisa N*(R-1)+1 carte.
            # Carta libera = entrambe le sottostanti rimosse.
            n_picchi = item.props.get("n_picchi", 3)
            n_righe  = item.props.get("n_righe", 4)
            n_base   = n_picchi * (n_righe - 1) + 1
            slots_pk = n_righe - 1
            lines += [
                f"    # ── {nome} (TriPeaks {n_picchi} picchi x {n_righe} righe) ──",
                f"    _{nome}_tab = {nome}_raw if isinstance({nome}_raw, list) else []",
                f"    _sx_{nome}  = _w{nome} // {n_base}",
                f"    _sy_{nome}  = _h{nome} // {n_righe}",
                f"    _x0_{nome}  = _x{nome}",
                f"    for _r in range({n_righe}):",
                f"        if _r < {n_righe} - 1:",
                f"            _n_in_row = _r + 1",
                f"            for _pk in range({n_picchi}):",
                f"                _pk_x0   = _x0_{nome} + _pk * {slots_pk} * _sx_{nome}",
                f"                _x_start = _pk_x0 + (({slots_pk} - _n_in_row) * _sx_{nome}) // 2 + _sx_{nome} // 2",
                f"                _c0      = _pk * _n_in_row",
                f"                _row_data = _{nome}_tab[_r] if _r < len(_{nome}_tab) else []",
                f"                for _ci in range(_n_in_row):",
                f"                    _abs_c = _c0 + _ci",
                f"                    _carta = _row_data[_abs_c] if _abs_c < len(_row_data) else None",
                f"                    _rd    = _{nome}_tab[_r+1] if _r+1 < len(_{nome}_tab) else []",
                f"                    _esp   = ((len(_rd) <= _abs_c   or _rd[_abs_c]   is None) and",
                f"                              (len(_rd) <= _abs_c+1 or _rd[_abs_c+1] is None))",
                f"                    nodi.append({{",
                f"                        \"carta\":      _carta,",
                f"                        \"x\":          _x_start + _ci * _sx_{nome},",
                f"                        \"y\":          _y{nome} + _r * _sy_{nome},",
                f"                        \"visibile\":   True,",
                f"                        \"cliccabile\": _esp and _carta is not None,",
                f"                        \"vuoto\":      _carta is None,",
                f"                        \"size\":       (_sx_{nome}-2, _sy_{nome}-2),",
                f"                        \"depth\":      0,",
                f"                        \"riga\":       _r,",
                f"                        \"col\":        _abs_c,",
                f"                    }})",
                f"        else:",
                f"            _row_data = _{nome}_tab[_r] if _r < len(_{nome}_tab) else []",
                f"            for _ci in range({n_base}):",
                f"                _carta = _row_data[_ci] if _ci < len(_row_data) else None",
                f"                nodi.append({{",
                f"                    \"carta\":      _carta,",
                f"                    \"x\":          _x0_{nome} + _ci * _sx_{nome},",
                f"                    \"y\":          _y{nome} + ({n_righe}-1) * _sy_{nome},",
                f"                    \"visibile\":   True,",
                f"                    \"cliccabile\": _carta is not None,",
                f"                    \"vuoto\":      _carta is None,",
                f"                    \"size\":       (_sx_{nome}-2, _sy_{nome}-2),",
                f"                    \"depth\":      0,",
                f"                    \"riga\":       _r,",
                f"                    \"col\":        _ci,",
                f"                }})",
            ]
        elif tipo == "contatore":
            lines += [
                f"    _{nome}_v = {nome}_raw if isinstance({nome}_raw, int) else 0",
                f"    nodi.append({{",
                f"        \"tipo\":       \"contatore\",",
                f"        \"label\":      \"{label}\",",
                f"        \"valore\":     _{nome}_v,",
                f"        \"x\":          _x{nome},",
                f"        \"y\":          _y{nome},",
                f"        \"visibile\":   True,",
                f"        \"cliccabile\": False,",
                f"        \"size\":       (_w{nome}, _h{nome}),",
                f"    }})",
            ]

        lines.append("")

    lines += [
        "    return nodi",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Widget principale del designer (da inserire come tab nel wizard)
# ---------------------------------------------------------------------------

class TableauDesignerWidget(QWidget):
    """
    Layout a due colonne:
      ┌─────────────────────────────────┬──────────────┐
      │  Toolbar (tutta larghezza)                      │
      ├─────────────────────────────────┼──────────────┤
      │                                 │  WIDGET      │
      │  Canvas / ScrollArea            │  (palette)   │
      │  (si espande)                   ├──────────────┤
      │                                 │  PROPRIETÀ   │
      │                                 │  (props)     │
      └─────────────────────────────────┴──────────────┘
    Colonna destra larghezza fissa; canvas occupa tutto il resto.
    Nessun overlay.
    Emette codice_cambiato(str) a ogni modifica del canvas.
    """

    codice_cambiato    = pyqtSignal(str)
    fullscreen_toggled = pyqtSignal(bool)   # True = espandi, False = ripristina

    def __init__(self, nome_key: str = "mio_gioco", parent=None):
        super().__init__(parent)
        self._nome_key    = nome_key
        self._fullscreen  = False

        # Layout radice: VBox con toolbar in cima, poi riga con canvas + pannello destra
        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # Canvas istanziato prima della toolbar (che vi fa riferimento)
        self._canvas = CanvasDesigner()

        # ── Toolbar a tutta larghezza ─────────────────────────────────
        self._toolbar = self._build_toolbar()
        root_lay.addWidget(self._toolbar)

        # ── Riga principale: canvas | pannello destra ─────────────────
        body = QWidget()
        body_lay = QHBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)

        # Canvas in ScrollArea — si espande per riempire tutto lo spazio a sinistra
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(f"background: {BG}; border: none;")
        self._scroll.setWidget(self._canvas)
        body_lay.addWidget(self._scroll, stretch=1)

        # ── Colonna destra: palette in alto, props in basso ───────────
        right = QWidget()
        self._right_col = right   # riferimento per toggle fullscreen
        right.setFixedWidth(196)
        right.setObjectName("designerDestra")
        right.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        right.setStyleSheet(stile_pannello("designerDestra", PANEL2, "border-left"))
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

        self._palette = WidgetPalette(right)
        right_lay.addWidget(self._palette, stretch=1)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {BORDER};")
        right_lay.addWidget(sep)

        self._props = PropPanel(right)
        right_lay.addWidget(self._props, stretch=1)

        body_lay.addWidget(right)

        root_lay.addWidget(body, stretch=1)

        # ── Connessioni ───────────────────────────────────────────────
        self._canvas.selection_changed.connect(self._on_selection)
        self._canvas.layout_changed.connect(self._on_layout_changed)
        self._canvas.layout_changed.connect(self._canvas.aggiorna_vero)
        self._props.changed.connect(self._on_props_changed)

    def _build_toolbar(self) -> QWidget:
        tb = QWidget()
        tb.setFixedHeight(36)
        tb.setObjectName("designerBarra")
        tb.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tb.setStyleSheet(stile_pannello("designerBarra", PANEL2, "border-bottom"))
        lay = QHBoxLayout(tb)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(6)

        def btn(label, tip, fn):
            b = QToolButton()
            b.setText(label)
            b.setToolTip(tip)
            b.setStyleSheet(f"""
                QToolButton {{ background: {BG}; color: {TEXT}; border: 1px solid {BORDER};
                               border-radius: 4px; padding: 3px 8px; font-size: 11px; }}
                QToolButton:hover {{ border-color: {ACCENT}; color: {ACCENT}; }}
            """)
            b.clicked.connect(fn)
            return b

        lay.addWidget(btn(tr("🗑 Svuota"),  tr("Rimuovi tutti i widget"), self._canvas.svuota))
        lay.addWidget(btn(tr("⌫ Elimina"),  tr("Elimina selezionato (Canc)"), self._canvas.delete_selected))
        allinea = btn(tr("⇤ Allinea"), tr("Allinea gli oggetti selezionati (anche col tasto destro);\n"
                         "Ctrl+clic o un riquadro sul vuoto per sceglierne più di uno"), lambda: None)
        menu = QMenu(allinea)
        menu.aboutToShow.connect(lambda: self._canvas.menu_allinea(menu))
        allinea.setMenu(menu)
        allinea.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        lay.addWidget(allinea)
        lay.addSpacing(12)

        chk_grid = QCheckBox(tr("Griglia"))
        chk_grid.setChecked(True)
        chk_grid.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        chk_grid.toggled.connect(lambda v: (setattr(self._canvas, "_grid_visible", v),
                                            self._canvas.update()))
        lay.addWidget(chk_grid)

        chk_aggancio = QCheckBox(tr("Aggancia"))
        chk_aggancio.setChecked(True)
        chk_aggancio.setToolTip(tr("Aggancia posizioni e misure alla griglia mentre si trascina;\n"
                                   "senza, si spostano di un pixel alla volta"))
        chk_aggancio.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        lay.addWidget(chk_aggancio)

        passo = QSpinBox()
        passo.setRange(2, 64)
        passo.setValue(SNAP_GRID)
        passo.setSuffix(" px")
        passo.setToolTip(tr("Passo della griglia"))
        lay.addWidget(passo)

        def imposta_passo(v):
            self._canvas._passo = v
            self._canvas.update()

        def imposta_aggancio(v):
            self._canvas._aggancio = v
            passo.setEnabled(v or chk_grid.isChecked())

        passo.valueChanged.connect(imposta_passo)
        chk_aggancio.toggled.connect(imposta_aggancio)

        chk_sfondo = QCheckBox(tr("Tavolo vero"))
        chk_sfondo.setChecked(True)
        chk_sfondo.setToolTip(tr("Mostra il tavolo com'è nella partita a mano, con i riquadri dove le zone\n"
                                 "compaiono davvero: spostandoli il tavolo si ridisegna. In altezza la\n"
                                 "partita avvicina le zone, quindi un riquadro può tornare al suo posto.\n"
                                 "Spenta: lo schema del Designer."))
        chk_sfondo.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        chk_sfondo.toggled.connect(lambda v: (setattr(self._canvas, "_sfondo_acceso", v),
                                            self._canvas.aggiorna_vero()))
        lay.addWidget(chk_sfondo)

        lay.addSpacing(12)

        chk_full = QCheckBox(tr("⛶ Espandi"))
        chk_full.setChecked(False)
        chk_full.setToolTip(tr("Nasconde palette e proprietà per usare tutto lo spazio come canvas"))
        chk_full.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        chk_full.toggled.connect(self._toggle_fullscreen)
        lay.addWidget(chk_full)

        lay.addStretch()

        hint = QLabel(tr("Ctrl+clic=più oggetti  •  Canc=elimina  •  Frecce=sposta"))
        hint.setStyleSheet(f"color: {MUTED}; font-size: 10px;")
        lay.addWidget(hint)
        return tb

    def _toggle_fullscreen(self, espandi: bool):
        """Notifica il wizard di nascondere il suo pannello sinistro.
        La colonna destra (palette + props) rimane sempre visibile."""
        self._fullscreen = espandi
        self.fullscreen_toggled.emit(espandi)

    def _on_selection(self, item):
        self._props.set_item(item)

    def _on_layout_changed(self):
        self._props.refresh_from_item()
        code = genera_builder_da_canvas(self._nome_key, self._canvas.items)
        self.codice_cambiato.emit(code)

    def _on_props_changed(self):
        self._canvas.aggiorna_vero()
        code = genera_builder_da_canvas(self._nome_key, self._canvas.items)
        self.codice_cambiato.emit(code)

    def set_nome_key(self, nome_key: str):
        self._nome_key = nome_key
        self._on_layout_changed()

    def genera_builder(self, nome_key: str | None = None) -> str:
        return genera_builder_da_canvas(
            nome_key or self._nome_key,
            self._canvas.items,
        )

    def get_zones(self) -> list[dict]:
        return self._canvas.get_zones()


