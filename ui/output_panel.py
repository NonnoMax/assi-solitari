"""
ui/output_panel.py
==================
Pannello destra con quattro tab:
  Log         — testo libero monospace
  Statistiche — tabella per livello BT
  Frequenze   — istogramma per livello BT
  Partita     — replay grafico su sfondo verde tavolo
"""
import math as _math
import os
import math
import re
from PyQt6.QtWidgets import (QComboBox,
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget,
    QTextEdit, QTableWidget, QTableWidgetItem,
    QHeaderView, QCheckBox, QToolTip, QLabel,
    QScrollArea, QGridLayout, QFrame, QPushButton,
    QMenu, QApplication, QFileDialog, QToolButton
)
from PyQt6.QtGui import (
    QTextCharFormat, QColor, QFont, QFontMetrics, QTextCursor,
    QPainter, QPen, QMouseEvent, QPainterPath, QImage,
)
from PyQt6.QtCore import QRect, QSize, Qt, QRectF, QPointF, QEvent, QTimer, pyqtSignal

from core.resoconto import righe_statistica
from ui.palette import (
    mescola, ACCENT, ACCENT2, AMBER, PANEL2, BG, LOG_BG, BORDER, TEXT, MUTED, WARN,
)


#: colonne spiegate nella legenda sotto la tabella delle statistiche (le meno
#: consuete; le altre hanno solo il suggerimento sull'intestazione)
_COLONNE_IN_LEGENDA = (
    "pct_min", "pct_max", "media", "std", "media_tutte", "mediana_tutte",
    "partite_2pt", "solo_qui", "solo_prec", "entrambi", "p_mcnemar", "seme",
    "motore",
)


def _a_capo(titolo: str, larghezza: int = 7) -> str:
    """Titolo di colonna su due righe, spezzato allo spazio più vicino al centro."""
    if len(titolo) <= larghezza or " " not in titolo:
        return titolo
    spazi = [i for i, ch in enumerate(titolo) if ch == " "]
    i = min(spazi, key=lambda k: abs(k - len(titolo) / 2))
    return titolo[:i] + "\n" + titolo[i + 1:]


def _stile_pulsante(sfondo: str, testo: str, hover: str) -> str:
    """Foglio di stile per un pulsante pieno colorato (con stato disattivato)."""
    return f"""
        QPushButton {{
            background-color: {sfondo}; color: {testo};
            font-weight: bold; border: none; border-radius: 4px; padding: 5px 12px;
        }}
        QPushButton:hover {{ background-color: {hover}; }}
        QPushButton:disabled {{ background-color: {BORDER}; color: {MUTED}; }}
    """
from giochi.costanti import * #SEMI, VALORI52, _SEMI_ICON, _NOME_SEME

from core import impostazioni
from ui import scala_tavolo
from core.layout_manager import LayoutManager
from datetime import datetime
from core import percorsi
from core import file_salvati
from core.output_config import DESCRIZIONI_METRICHE
from core.statistiche import ALFA
from core.adattamento import adatta_curve, motivo_senza_curva
from core.lingua import decimali, tr

#: sotto questo R² la curva adattata è segnalata come approssimazione scarsa
R2_SCARSO = 0.5

# ── Colori tavolo da gioco ──────────────────────────────────────────────────
FELT_BG     = "#398739"   #409640"   #1a3d1a   # verde tavolo scuro
FELT_CARD   = "#f5f0e8"   # carta: bianco caldo
FELT_EMPTY  = "#153315"   # slot vuoto
FELT_TEXT   = "#e8f4e8"   # testo su verde
FELT_ACCENT = "#7ec87e"   # verde chiaro per etichette
FELT_MOSSA  = "#f0d060"   # giallo oro per la mossa
FELT_BORDER = "#2a5c2a"


# ---------------------------------------------------------------------------
# Istogramma (tab Frequenze)
# ---------------------------------------------------------------------------

_CACHE_FORMULE: dict = {}


def _immagine_formula(latex: str, colore: str, dpr: float, punti: float = 13):
    """
    Formula LaTeX resa come QImage trasparente con il mathtext di matplotlib
    (font Computer Modern, non serve un'installazione di LaTeX). ``dpr`` è il
    devicePixelRatio dello schermo, per un'immagine nitida. Le immagini sono
    in cache; ``None`` se matplotlib manca o la formula non si legge.
    """
    chiave = (latex, colore, round(dpr, 2), punti)
    if chiave in _CACHE_FORMULE:
        return _CACHE_FORMULE[chiave]
    img = None
    try:
        import io
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.font_manager import FontProperties
        # Figura grande e ritaglio "tight": math_to_image taglia gli
        # esponenti annidati e non ha lo sfondo trasparente.
        fig = Figure(figsize=(12, 3))
        FigureCanvasAgg(fig)
        fig.text(0.01, 0.5, f"${latex}$", va="center", color=colore,
                 fontproperties=FontProperties(math_fontfamily="cm", size=punti))
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=100 * dpr, transparent=True,
                    bbox_inches="tight", pad_inches=0.03)
        img = QImage.fromData(buf.getvalue(), "PNG")
        if img.isNull():
            img = None
        else:
            img.setDevicePixelRatio(dpr)
    except Exception:
        img = None
    _CACHE_FORMULE[chiave] = img
    return img


class _IstogrammaWidget(QWidget):
    #: clic sul riquadro delle equazioni: apre l'aiuto sulle distribuzioni
    aiuto_richiesto = pyqtSignal()
    _PALETTE = [ACCENT, AMBER, "#e05c5c", "#b07ff7", "#5dcaa5"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._serie = []
        self._vittoria = None
        self._asse_x_label = ""
        self._asse_y_label = ""
        self._rects_cache = []
        self._mostra_curve = True   # curva della distribuzione adattata
        # Riquadro delle equazioni già reso: (chiave, riquadro). Le formule
        # si rendono FUORI da paintEvent: matplotlib durante il disegno lascia
        # un QPainter attivo e Qt su Wayland va in crash (SIGSEGV).
        self._riq_cache = (None, None)
        self._riq_in_attesa = False
        self._riq_rect = None   # dove è stato disegnato il riquadro (per il clic)
        # spostamento del riquadro rispetto all'angolo in alto a destra del grafico
        # (lo si trascina col mouse) e trascinamento in corso: (punto, spostamento)
        self._riq_spost = QPointF(0, 0)
        self._riq_presa = None
        self.setMinimumHeight(300)
        self.setMouseTracking(True)

    def set_vittoria(self, target, asse_x=None, asse_y=None):
        if target != self._vittoria:
            # la vittoria è esclusa dall'adattamento: va rifatto
            for s in self._serie:
                s["curve"] = adatta_curve(s["dati"], escludi=target)
        self._vittoria = target
        self._asse_x_label = asse_x or ""
        self._asse_y_label = asse_y or ""
        self.update()

    def pulisci(self):
        self._serie.clear()
        self._rects_cache.clear()
        self.update()

    def aggiungi_serie(self, label, dist, colore=None):
        if not colore:
            colore = self._PALETTE[len(self._serie) % len(self._PALETTE)]
        totale_serie = sum(dist.values())
        self._serie.append({
            "label": label, "dati": dist,
            "totale": totale_serie, "colore": colore, "visibile": True,
            # distribuzioni continue che approssimano le partite perse: una, o due (pari e dispari)
            "curve": adatta_curve(dist, escludi=self._vittoria),
        })
        self.update()

    def set_mostra_curve(self, mostra: bool):
        """Mostra o nasconde le curve delle distribuzioni adattate."""
        self._mostra_curve = mostra
        self.update()

    def adattamenti(self) -> list:
        """Coppie (serie, Adattamento o None) delle serie visibili: una per curva. La
        serie è una copia con il nome della curva, la curva stessa (``adatt``) e, per
        quella dei risultati dispari, il tratteggio."""
        coppie = []
        for s in self._serie:
            if not s["visibile"]:
                continue
            for ad in s["curve"] or [None]:
                nome = s["label"]
                if ad is not None and ad.gruppo is not None:
                    nome = (tr("{serie} (dispari)", serie=nome) if ad.gruppo
                            else tr("{serie} (pari)", serie=nome))
                coppie.append(({**s, "label": nome, "adatt": ad,
                                "tratteggio": ad is not None and ad.gruppo == 1}, ad))
        return coppie

    def _con_curva(self) -> list:
        return [s for s, ad in self.adattamenti() if ad is not None]

    # --- riquadro delle equazioni (LaTeX) ----------------------------------

    def _chiave_riquadro(self, serie_con_curva: list):
        return (round(self.devicePixelRatioF(), 2),
                tuple((s["label"], s["colore"], id(s["adatt"]))
                      for s in serie_con_curva))

    def _riquadro_pronto(self, serie_con_curva: list):
        """
        Riquadro già reso per queste serie, o ``None``. Se manca o è vecchio,
        ne programma la preparazione fuori dal disegno e un nuovo update.
        """
        if not serie_con_curva:
            return None
        chiave = self._chiave_riquadro(serie_con_curva)
        if self._riq_cache[0] == chiave:
            return self._riq_cache[1]
        if not self._riq_in_attesa:
            self._riq_in_attesa = True
            QTimer.singleShot(0, self._prepara_riquadro)
        return None

    def _prepara_riquadro(self):
        """Rende le formule delle serie visibili (fuori da paintEvent)."""
        self._riq_in_attesa = False
        serie = self._con_curva()
        if not (self._mostra_curve and serie):
            return
        chiave = self._chiave_riquadro(serie)
        if self._riq_cache[0] != chiave:
            self._riq_cache = (chiave, self._riquadro_formule(serie))
            self.update()

    _MARGINE_RIQ = 8     # margine interno del riquadro
    _SPAZIO_RIGHE = 6    # spazio tra le righe di formule

    def _riquadro_formule(self, serie_con_curva: list, dpr: float = 0):
        """
        Prepara le immagini del riquadro: una riga con la formula generale per
        ogni tipo di distribuzione usato, poi una riga per serie con il
        trattino del colore della curva, il nome e l'equazione coi numeri.
        Restituisce ``{"righe": [...], "w": ..., "h": ...}`` o ``None``.
        ``dpr``: nitidezza delle formule (predefinita, quella dello schermo).
        """
        if not serie_con_curva:
            return None
        dpr = dpr or self.devicePixelRatioF()
        righe = []   # (immagine, colore trattino o None, etichetta o None, tratteggiato)
        visti = []
        for s in serie_con_curva:
            ad = s["adatt"]
            if ad.nome in visti:
                continue
            visti.append(ad.nome)
            img = _immagine_formula(ad.equazione_latex(), TEXT, dpr)
            if img is not None:
                righe.append((img, None, ad.nome, False))
        for s in serie_con_curva:
            ad = s["adatt"]
            img = _immagine_formula(ad.equazione_numerica_latex(),
                                    self.colore_curva(s["colore"]), dpr, 12)
            if img is not None:
                righe.append((img, self.colore_curva(s["colore"]), s["label"], s["tratteggio"]))
        if not righe:
            return None
        fm = self.fontMetrics()
        larg_etich = max((fm.horizontalAdvance(r[2]) for r in righe if r[2]),
                         default=0)
        rientro = (22 + larg_etich + 10) if larg_etich else 0
        w = max((img.width() / dpr) + (rientro if etich else 0)
                for img, _, etich, _ in righe)
        h = sum(img.height() / dpr for img, *_ in righe) \
            + self._SPAZIO_RIGHE * (len(righe) - 1)
        return {"righe": righe, "rientro": rientro, "dpr": dpr,
                "w": w + 2 * self._MARGINE_RIQ, "h": h + 2 * self._MARGINE_RIQ}

    # --- per l'esportazione (ui/esporta_grafico.py) --------------------------

    def serie_visibili(self) -> list:
        """Le serie spuntate, nell'ordine in cui si disegnano."""
        return [s for s in self._serie if s["visibile"]]

    def curve_accese(self) -> bool:
        return self._mostra_curve

    def riquadro_per_esportare(self, scala: float):
        """Riquadro delle equazioni con le formule più nitide; None senza curve.
        Va preparato prima di aprire il painter, come in _prepara_riquadro."""
        if not self._mostra_curve:
            return None
        return self._riquadro_formule(self._con_curva(), scala)

    def disegna_per_esportare(self, painter, riquadro):
        """Lo stesso disegno della finestra, su un altro painter; il riquadro dello
        schermo resta dov'è."""
        spost, rett = QPointF(self._riq_spost), self._riq_rect
        try:
            self._disegna(painter, riquadro, esporta=True)
        finally:
            self._riq_spost, self._riq_rect = spost, rett

    def _disegna_riquadro(self, painter, riq, destra, alto, larg_max):
        """Disegna il riquadro con l'angolo in alto a destra in (destra, alto)."""
        scala = min(1.0, larg_max / riq["w"]) if riq["w"] > 0 else 1.0
        self._riq_rect = QRectF(destra - riq["w"] * scala, alto,
                                riq["w"] * scala, riq["h"] * scala)
        painter.save()
        painter.translate(destra - riq["w"] * scala, alto)
        painter.scale(scala, scala)
        sfondo = QColor(BG)
        sfondo.setAlphaF(0.85)
        painter.setPen(QPen(QColor(BORDER), 1))
        painter.setBrush(sfondo)
        painter.drawRoundedRect(QRectF(0, 0, riq["w"], riq["h"]), 6, 6)
        m, dpr, fm = self._MARGINE_RIQ, riq["dpr"], painter.fontMetrics()
        y = m
        for img, colore, etichetta, tratteggiato in riq["righe"]:
            ih = img.height() / dpr
            x = m
            if etichetta:
                cy = y + ih / 2
                if colore:   # trattino del colore della curva
                    painter.setPen(QPen(QColor(colore), 2.5, Qt.PenStyle.DashLine if tratteggiato
                                        else Qt.PenStyle.SolidLine))
                    painter.drawLine(QPointF(x, cy), QPointF(x + 16, cy))
                painter.setPen(QPen(QColor(TEXT)))
                painter.drawText(QPointF(x + (22 if colore else 0),
                                         cy + fm.ascent() / 2 - 1), etichetta)
                x += riq["rientro"]
            painter.drawImage(QPointF(x, y), img)
            y += ih + self._SPAZIO_RIGHE
        painter.restore()

    @staticmethod
    def colore_curva(colore_serie: str) -> str:
        """Colore della curva: quello della serie schiarito/scurito verso il testo."""
        return mescola(colore_serie, TEXT, 0.45)

    def set_visibile(self, label, visibile):
        for s in self._serie:
            if s["label"] == label:
                s["visibile"] = visibile
        self.update()

    @staticmethod
    def _passo_tondo(grezzo: float) -> int:
        """Il più piccolo passo intero della forma 1, 2, 5 × 10^k che sia ≥ grezzo."""
        if grezzo <= 1:
            return 1
        base = 10 ** _math.floor(_math.log10(grezzo))
        for m in (1, 2, 5, 10):
            if m * base >= grezzo:
                return int(m * base)
        return int(10 * base)

    @staticmethod
    def _fmt_numero(n: int) -> str:
        """Intero con il punto come separatore delle migliaia (es. 12.500)."""
        return f"{n:,}".replace(",", ".")

    def mousePressEvent(self, event: QMouseEvent):
        # sul riquadro: si trascina; se il mouse non si muove, al rilascio si apre l'aiuto
        if (event.button() == Qt.MouseButton.LeftButton and self._riq_rect is not None
                and self._riq_rect.contains(event.position())):
            self._riq_presa = (event.position(), QPointF(self._riq_spost), False)
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        presa, self._riq_presa = self._riq_presa, None
        if presa is not None and event.button() == Qt.MouseButton.LeftButton:
            if not presa[2]:
                self.aiuto_richiesto.emit()
            else:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        # doppio clic sul riquadro: torna al suo posto, in alto a destra
        if self._riq_rect is not None and self._riq_rect.contains(event.position()):
            self._riq_spost = QPointF(0, 0)
            self.update()
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        pos = event.pos()
        if self._riq_presa is not None:
            inizio, spost, mosso = self._riq_presa
            delta = event.position() - inizio
            if mosso or abs(delta.x()) + abs(delta.y()) > 4:
                self._riq_presa = (inizio, spost, True)
                self._riq_spost = spost + delta
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                QToolTip.hideText()
                self.update()
            return
        if self._riq_rect is not None and self._riq_rect.contains(event.position()):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            QToolTip.showText(event.globalPosition().toPoint(),
                              tr("Clic: che cosa vogliono dire la curva e i suoi parametri. "
                                 "Trascina per spostare il riquadro; doppio clic per rimetterlo "
                                 "in alto a destra"),
                              self)
            return
        self.unsetCursor()
        for rect, label, val_x, val_y, totale in self._rects_cache:
            if rect.contains(pos.x(), pos.y()):
                perc = (val_y / totale * 100) if totale > 0 else 0
                testo = (tr("<b>{label}</b><br/>"
                            "{asse_x_label}: {val_x}<br/>"
                            "{asse_y_label}: {val_y} (<b>{perc:.2f}%</b>)",
                            label=label, asse_x_label=self._asse_x_label, val_x=val_x, asse_y_label=self._asse_y_label, val_y=val_y, perc=perc))
                serie = next((s for s in self._serie if s["label"] == label), None)
                curve_s = serie["curve"] if serie else []
                ad = next((c for c in curve_s if c.gruppo in (None, val_x % 2)), None)
                if ad is not None and self._mostra_curve and val_x != ad.escluso:
                    testo += (tr("<br/>Attese ({nome}): "
                                 "{frequenza_attesa:.1f}", nome=tr(ad.nome), frequenza_attesa=ad.attese(val_x)))
                QToolTip.showText(event.globalPosition().toPoint(), testo, self)
                return
        QToolTip.hideText()

    def paintEvent(self, event):
        # Il painter va chiuso anche se il disegno solleva un'eccezione: un
        # painter rimasto attivo fa andare in crash Qt su Wayland.
        painter = QPainter(self)
        try:
            self._disegna(painter)
        finally:
            painter.end()

    def _disegna(self, painter, riquadro=None, esporta: bool = False):
        """Disegna il grafico; esportando, `riquadro` è quello preparato apposta."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(BG))
        if not self._serie:
            return
        self._rects_cache.clear()

        tutte_chiavi = set()
        for s in self._serie:
            if s["visibile"]:
                tutte_chiavi.update(s["dati"].keys())
        if not tutte_chiavi:
            return

        min_x, max_x = min(tutte_chiavi), max(tutte_chiavi)
        if self._vittoria == 12 and max_x <= 12:
            min_x, max_x = 0, 12

        max_y = max(
            (max(s["dati"].values() or [0]) for s in self._serie if s["visibile"]),
            default=1,
        )
        # Curve adattate: campionate da min_x−½ a max_x+½ (una posizione per valore intero)
        curve = []
        if self._mostra_curve:
            passi = max(60, 6 * (max_x - min_x + 1))
            for s in self._serie:
                if not s["visibile"]:
                    continue
                for ad in s["curve"]:
                    punti = []
                    for i in range(passi + 1):
                        x = min_x - 0.5 + (max_x - min_x + 1) * i / passi
                        punti.append((x, ad.frequenza_attesa(x)))
                    curve.append((s, ad, punti))
                    max_y = max(max_y, max(y for _, y in punti))
        if max_y == 0:
            max_y = 1

        # Riquadro delle equazioni: un pannello sovrapposto, che non cambia la scala
        # del grafico (lo si sposta col mouse se copre qualcosa).
        if not esporta:
            riquadro = self._riquadro_pronto(self._con_curva() if curve else [])

        # Scala verticale: passo "tondo" (1, 2, 5 × 10^k) per circa 5 tacche;
        # il fondo scala è il primo multiplo del passo che contiene max_y.
        passo_y = self._passo_tondo(max_y / 5)
        n_tacche = _math.ceil(max_y / passo_y)
        max_y = n_tacche * passo_y

        fm = painter.fontMetrics()
        etichette_y = [self._fmt_numero(i * passo_y) for i in range(n_tacche + 1)]
        larg_etich = max(fm.horizontalAdvance(e) for e in etichette_y)

        w, h = self.width(), self.height()
        m_sx, m_dx, m_top, m_btm = max(50, larg_etich + 16), 20, 40, 50
        area_w = w - m_sx - m_dx
        area_h = h - m_top - m_btm

        # Griglia orizzontale, tacche ed etichette dell'asse verticale
        griglia = QPen(QColor(BORDER), 1, Qt.PenStyle.DotLine)
        for i, etichetta in enumerate(etichette_y):
            y = m_top + area_h - i * area_h / n_tacche
            if i > 0:
                painter.setPen(griglia)
                painter.drawLine(QPointF(m_sx, y), QPointF(m_sx + area_w, y))
            painter.setPen(QPen(QColor(BORDER), 1))
            painter.drawLine(QPointF(m_sx - 4, y), QPointF(m_sx, y))
            painter.setPen(QPen(QColor(TEXT)))
            tw = fm.horizontalAdvance(etichetta)
            painter.drawText(QPointF(m_sx - 7 - tw, y + fm.ascent() / 2 - 1), etichetta)
        painter.setPen(QPen(QColor(BORDER), 1))
        painter.drawLine(m_sx, m_top, m_sx, m_top + area_h)

        n_valori = max_x - min_x + 1
        bar_w    = area_w / (n_valori if n_valori > 0 else 1)

        painter.setPen(QPen(QColor(BORDER), 1))
        painter.drawLine(m_sx, m_top + area_h, m_sx + area_w, m_top + area_h)

        visibili  = [s for s in self._serie if s["visibile"]]
        w_singola = (bar_w - 4) / len(visibili) if visibili else 0

        for x_val in range(min_x, max_x + 1):
            idx      = x_val - min_x
            x_pos_base = m_sx + idx * bar_w

            if n_valori < 25 or x_val % 5 == 0 or x_val in (max_x, min_x):
                lbl_x = str(x_val)
                tx_w  = fm.horizontalAdvance(lbl_x)
                painter.setPen(QPen(QColor(TEXT)))
                painter.drawText(int(x_pos_base + bar_w / 2 - tx_w / 2), h - 25, lbl_x)

            for i_s, serie in enumerate(visibili):
                val_y = serie["dati"].get(x_val, 0)
                if val_y >= 0:
                    bar_h = (val_y / max_y) * area_h
                    y_pos = m_top + area_h - bar_h
                    x_pos = x_pos_base + 2 + i_s * w_singola
                    r     = QRectF(x_pos, y_pos, w_singola - 1, bar_h)
                    color = QColor(ACCENT2) if self._vittoria == x_val else QColor(serie["colore"])
                    painter.fillRect(r, color)
                    hit_r = r if bar_h > 5 else QRectF(x_pos, m_top + area_h - 10, w_singola, 10)
                    self._rects_cache.append((hit_r, serie["label"], x_val, val_y, serie["totale"]))

        # Curve delle distribuzioni adattate, sopra le barre
        for serie, ad, punti in curve:
            percorso = QPainterPath()
            for i, (x, y) in enumerate(punti):
                px = m_sx + (x - min_x + 0.5) * bar_w
                py = m_top + area_h - min(y, max_y) / max_y * area_h
                if i == 0:
                    percorso.moveTo(px, py)
                else:
                    percorso.lineTo(px, py)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(BG), 4.5))   # bordo per staccarla dalle barre
            painter.drawPath(percorso)
            painter.setPen(QPen(QColor(self.colore_curva(serie["colore"])), 2.2,
                                Qt.PenStyle.DashLine if ad.gruppo == 1 else Qt.PenStyle.SolidLine))
            painter.drawPath(percorso)

        self._riq_rect = None
        if riquadro is not None:
            larg = min(riquadro["w"], area_w - 12)
            alt = riquadro["h"] * (larg / riquadro["w"] if riquadro["w"] > 0 else 1)
            # spostato col mouse, ma sempre tutto dentro il widget
            destra = min(max(m_sx + area_w - 6 + self._riq_spost.x(), larg), w)
            alto = min(max(m_top + 4 + self._riq_spost.y(), 0), max(0, h - alt))
            self._riq_spost = QPointF(destra - (m_sx + area_w - 6), alto - (m_top + 4))
            self._disegna_riquadro(painter, riquadro, destra, alto, area_w - 12)

        painter.setPen(QPen(QColor(TEXT)))
        if self._asse_x_label:
            tw = fm.horizontalAdvance(self._asse_x_label)
            painter.drawText(int(m_sx + area_w / 2 - tw / 2), h - 5, self._asse_x_label)
        if self._asse_y_label:
            painter.drawText(5, m_top - 10, self._asse_y_label)


# ---------------------------------------------------------------------------
# Widget singola carta (tab Partita)
# ---------------------------------------------------------------------------

class _CartaWidget(QLabel):
    """Mostra una carta o uno slot vuoto nel layout tavolo."""

    W, H = 48, 64
    #: disegna le carte con le immagini del tavolo della partita a mano
    #: (casella «Carte realistiche» della scheda Partita)
    realistiche = False

    def __init__(self, testo: str = "", vuota: bool = False, parent=None):
        super().__init__(parent)
        self._stile, self._testo, self._vuota = "", "", True
        self._angolo = 0            # gradi in senso orario (disposizione «figura»)
        self.setFixedSize(self.W, self.H)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = QFont("monospace", 9)
        font.setBold(True)
        self.setFont(font)
        self._aggiorna(testo, vuota)

    def _carta_disegnabile(self):
        """«##» (dorso) o la carta (valore, seme) scritta nel widget; None per i
        posti vuoti e per i testi che non sono una carta."""
        if self._vuota:
            return None
        if self._testo == "##":
            return "##"
        m = re.fullmatch(r"(10|JO|[1-9AJQK])([♥♦♣♠★])", self._testo)
        if not m:
            return None
        valore = "1" if m[1] == "A" else m[1]
        return valore, {icona: seme for seme, icona in SEMI_ICON.items()}[m[2]]

    def setStyleSheet(self, stile: str):
        """Lo stile della carta scritta si ricorda: con le immagini non si usa."""
        self._stile = stile
        self.applica_aspetto()

    def applica_aspetto(self):
        """Carta disegnata con l'immagine: niente riquadro bianco dietro (si vedrebbe
        ai lati e agli angoli arrotondati)."""
        immagine = self._angolo or (_CartaWidget.realistiche
                                    and self._carta_disegnabile() is not None)
        super().setStyleSheet("background: transparent; border: none;" if immagine
                              else self._stile)
        self.update()

    def inclina(self, angolo: float):
        """Carta in obliquo: il widget diventa il quadrato che la contiene a ogni angolo."""
        self._angolo, self._misura = angolo, (self.width(), self.height())
        lato = math.ceil(math.hypot(*self._misura))
        self.setFixedSize(lato, lato)
        self.applica_aspetto()

    def _disegna_inclinata(self):
        from ui import gioca_partita
        w, h = self._misura
        r = QRectF(-w / 2 + 0.5, -h / 2 + 0.5, w - 1, h - 1)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(self.width() / 2, self.height() / 2)
        p.rotate(self._angolo)
        carta = self._carta_disegnabile() if _CartaWidget.realistiche else None
        if carta is not None:
            gioca_partita.disegna_carta(p, r, carta, coperta=carta == "##")
        else:
            penna = QPen(QColor(FELT_BORDER if self._vuota else "#bbbbbb"), 1)
            if self._vuota:
                penna.setStyle(Qt.PenStyle.DashLine)
            p.setPen(penna)
            p.setBrush(QColor(FELT_EMPTY if self._vuota else
                              "#2a5c8a" if self._testo == "##" else FELT_CARD))
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QColor(FELT_ACCENT if self._vuota else
                            "#cc2222" if getattr(self, "_colore", None) == "red" else "#111111"))
            p.setFont(self.font())
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "" if self._testo == "##" else self._testo)
        p.end()

    def paintEvent(self, event):
        if self._angolo:
            self._disegna_inclinata()
            return
        carta = self._carta_disegnabile() if _CartaWidget.realistiche else None
        if carta is None:
            super().paintEvent(event)
            return
        from ui import gioca_partita
        prop = gioca_partita.proporzione()
        if self.width() > self.height():        # coricata: disegna_carta la ruota
            r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        else:
            larghezza = min(self.width(), int(self.height() / prop))
            r = QRectF((self.width() - larghezza) / 2 + 0.5, 0.5,
                       larghezza - 1, larghezza * prop - 1)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        gioca_partita.disegna_carta(p, r, carta, coperta=carta == "##")
        p.end()

    def _aggiorna(self, testo: str, vuota: bool):
        self._testo = "" if testo is None else str(testo)
        self._vuota = vuota
        self.applica_aspetto()
        if testo == "##":
            self.setStyleSheet(
                f"background:#2a5c8a; color:#1a3d5c;"  # blu dorso
                f" border:1px solid #1a3d5c; border-radius:4px;"
            )
            self.setText("🂠")  # oppure "═══" o "" a gusto
            return
        colore = getattr(self, "_colore", None)

        if colore == "red":
            self.setStyleSheet("color: red;")
        elif colore == "black":
            self.setStyleSheet("color: black;")

        self.setText("" if testo is None else str(testo))   # slot vuoto: niente «None»
        if vuota:
            self.setStyleSheet(
                f"background:{FELT_EMPTY}; color:{FELT_ACCENT};"
                f" border:1px dashed {FELT_BORDER}; border-radius:4px;"
            )
        else:
            # Colore testo per semi
            testo = "" if testo is None else str(testo)

            colore = getattr(self, "_colore", None)

            if colore == "red":
                col = "#cc2222"
            elif colore == "black":
                col = "#111"
            else:
                col = "#111"

            self.setStyleSheet(f"color: {col};")
            self.setText(testo)
            self.setStyleSheet(
                f"background:{FELT_CARD}; color:{col};"
                f" border:1px solid #bbb; border-radius:4px;"
            )

    def imposta_scala(self, fattore: float):
        """Carta ingrandita: misura e testo."""
        self.setFixedSize(round(self.W * fattore), round(self.H * fattore))
        font = self.font()
        font.setPointSizeF(9 * fattore)
        self.setFont(font)

    def set_carta(self, testo, vuota=False, colore=None):
        self._colore = colore
        self._aggiorna(testo, vuota)

# ---------------------------------------------------------------------------
# Widget contatore (rettangolo label + valore numerico)
# ---------------------------------------------------------------------------

class _ContatoreWidget(QWidget):
    """Rettangolo con etichetta fissa in alto e valore numerico grande al centro."""

    def __init__(self, label: str, valore: int, parent=None, fattore: float = 1.0):
        super().__init__(parent)
        self._label  = label
        self._valore = valore
        self.setFixedSize(round(scala_tavolo.CONTATORE_W * fattore),
                          round(scala_tavolo.CONTATORE_H * fattore))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(0)

        self._lbl_titolo = QLabel(label)
        self._lbl_titolo.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        font_lbl = QFont("monospace", round(6 * fattore))
        # l'etichetta lunga («Carte rimaste») si rimpicciolisce per starci tutta
        while (font_lbl.pointSize() > 4
               and QFontMetrics(font_lbl).horizontalAdvance(label) > self.width() - 8):
            font_lbl.setPointSize(font_lbl.pointSize() - 1)
        self._lbl_titolo.setFont(font_lbl)
        self._lbl_titolo.setStyleSheet(f"color:{FELT_ACCENT}; background:transparent;")

        self._lbl_valore = QLabel(str(valore))
        self._lbl_valore.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font_val = QFont("monospace", round(11 * fattore))
        font_val.setBold(True)
        self._lbl_valore.setFont(font_val)
        self._lbl_valore.setStyleSheet(f"color:{FELT_MOSSA}; background:transparent;")

        layout.addWidget(self._lbl_titolo)
        layout.addWidget(self._lbl_valore, 1)

        self.setStyleSheet(
            f"background:{FELT_EMPTY};"
            f" border:1px solid {FELT_ACCENT};"
            f" border-radius:4px;"
        )

    def set_valore(self, valore: int):
        self._valore = valore
        self._lbl_valore.setText(str(valore))

# ---------------------------------------------------------------------------
# Widget tavolo Nodi (render generico)
# ---------------------------------------------------------------------------

class _AnteprimaGioco(QWidget):
    """Un'immagine adattata allo spazio, senza ingrandirla."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._immagine = None

    def imposta(self, immagine):
        self._immagine = immagine
        self.update()

    def paintEvent(self, _):
        if self._immagine is None:
            return
        misura = self._immagine.size()
        if misura.width() > self.width() or misura.height() > self.height():
            misura.scale(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRect((self.width() - misura.width()) // 2, 0, misura.width(), misura.height()),
                    self._immagine)
        p.end()


class _TavoloNodi(QWidget):
    """
    Renderer generico:
    disegna una lista di nodi con coordinate assolute.
    Nessuna logica di gioco.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {FELT_BG};")

        self._nodi_widgets = []
        self._lbl_mossa = QLabel("", self)
        self._lbl_mossa.setStyleSheet(
            f"color:{FELT_MOSSA}; font-family:monospace; font-size:11px;"
        )

        self._mossa_full = ""
        self._layout = LayoutManager()
        self._content_size = (800, 600)  # dimensione contenuto corrente
        self._partita = []               # snapshot con cui si misura il tavolo
        self._scala = None               # ((larghezza, altezza), scala_tavolo.Scala)
        # ridimensionata la finestra, il tavolo si ridisegna con la nuova misura
        self._timer_misura = QTimer(self)
        self._timer_misura.setSingleShot(True)
        self._timer_misura.setInterval(80)
        self._timer_misura.timeout.connect(self._misura_cambiata)

    def sizeHint(self):
        from PyQt6.QtCore import QSize
        return QSize(*self._content_size)

    def _clear_widgets(self):
        for w in self._nodi_widgets:
            w.hide()
            w.setParent(None)   # stacca subito dal parent → non copre i nuovi widget
            w.deleteLater()
        self._nodi_widgets.clear()

    def _spazio(self):
        """Spazio visibile: quello dell'area di scorrimento, meno la barra verticale
        (non cambia quando la barra compare o sparisce)."""
        area = self.parent().parent() if self.parent() else None
        if isinstance(area, QScrollArea):
            barra = area.verticalScrollBar().sizeHint().width()
            w, h = area.width() - barra - 2, area.height() - 2
        else:
            w, h = self.width(), self.height()
        return max(w, 600), max(h, 240)

    def prepara(self, partita: list):
        """Le mosse della partita: la misura delle carte vale per tutte."""
        self._partita = [s for s in partita if "zones" in s]
        self._scala = None

    def _scala_per(self, snap):
        spazio = self._spazio()
        if self._scala is None or self._scala[0] != spazio:
            self._scala = (spazio, scala_tavolo.calcola(
                self._layout.build, self._partita or [snap], *spazio))
        return self._scala[1]

    def _mosse_per_contatori(self, scala, nodi):
        """I nodi di un campione di mosse della partita (le pile si allungano), calcolati
        una volta per misura del tavolo."""
        chiave = (id(self._partita), scala.tela)
        if getattr(self, "_campione", (None,))[0] != chiave:
            passo = max(1, len(self._partita) // 40)
            mosse = self._partita[::passo] + self._partita[-1:]
            self._campione = (chiave, [self._layout.build(s, *scala.tela) for s in mosse])
        return self._campione[1] + [nodi]

    def eventFilter(self, oggetto, evento):
        if evento.type() == QEvent.Type.Resize:     # l'area di scorrimento cambia misura
            self._timer_misura.start()
        return super().eventFilter(oggetto, evento)

    def _misura_cambiata(self):
        if self._scala is not None and self._scala[0] != self._spazio():
            self.ridisegna()

    def ridisegna(self):
        """Ridisegna l'ultimo snapshot (cambiata un'opzione del tavolo)."""
        if getattr(self, "_ultimo", None) is not None:
            self.aggiorna(self._ultimo)

    def aggiorna(self, snap: dict):
        self._ultimo = snap
        vw, vh = self._spazio()

        # print(">>> TAVOLO NODI aggiorna()")
        # print(">>> USO LAYOUT MANAGER")

        if "zones" in snap:
            scala = self._scala_per(snap)
            z, dx, dy = scala.fattore, scala.dx, scala.dy
            nodi = self._layout.build(snap, *scala.tela)
            if any(n.get("tipo") == "contatore" for n in nodi):
                nodi = scala_tavolo.sposta_contatori(nodi, self._mosse_per_contatori(scala, nodi))
        else:
            z, dx, dy = 1.0, 0, 0
            nodi = snap.get("nodi", [])
        cw_carta, ch_carta = round(_CartaWidget.W * z), round(_CartaWidget.H * z)

        # print("SNAP RICEVUTO:", snap)
        # print("MOSSA LETTA:", snap.get("mossa"))

        self._clear_widgets()
        tutte_le_pile = impostazioni.conta_carte()

        for nodo in nodi:
            # ── Contatore: rettangolo speciale ──────────────────────────
            if nodo.get("tipo") == "contatore":
                w = _ContatoreWidget(
                    label=tr(nodo.get("label", "")),
                    valore=nodo.get("valore", 0),
                    parent=self,
                    fattore=z,
                )
                self._nodi_widgets.append(w)
                w.move(int(dx + nodo.get("x", 0) * z), int(dy + nodo.get("y", 0) * z))
                w.show()
                continue  # ← salta il rendering carta

            # ── Carta normale ────────────────────────────────────────────
            w = _CartaWidget("", parent=self)
            w.imposta_scala(z)
            if nodo.get("coricata"):            # trapunta: carta per traverso
                w.setFixedSize(w.height(), w.width())
            sporge_x = sporge_y = 0
            if nodo.get("angolo"):              # disposizione «figura»: carta in obliquo
                prima = w.width(), w.height()
                w.inclina(nodo["angolo"])
                sporge_x, sporge_y = (w.width() - prima[0]) / 2, (w.height() - prima[1]) / 2
            self._nodi_widgets.append(w)

            carta = nodo.get("carta", "")
            visibile = nodo.get("visibile", True)
            cliccabile = nodo.get("cliccabile", True)
            x = dx + nodo.get("x", 0) * z
            y = dy + nodo.get("y", 0) * z

            if not visibile:
                w.hide()
                continue

            vuoto = nodo.get("vuoto", False)
            colore = nodo.get("colore")
            w.set_carta(carta, vuota=vuoto, colore=colore)
            w.move(int(x - sporge_x), int(y - sporge_y))
            w.show()
            # «conta»: pila di cui si vede solo la cima, il numero c'è sempre;
            # «carte»: carte di ogni altra pila, con l'opzione «Numero di carte su tutte le pile»
            conta = nodo.get("conta", 0) or (nodo.get("carte", 0) if tutte_le_pile else 0)
            if conta and conta > 1:
                # pila di cui si vede solo la cima: quante carte ha, nell'angolo in basso a destra
                n_lbl = QLabel(str(conta), parent=self)
                n_lbl.setStyleSheet(f"background:{FELT_EMPTY}; color:{FELT_TEXT};"
                                    f" border-radius:6px; padding:0 3px; font-size:{round(9 * z)}px;")
                n_lbl.adjustSize()
                n_lbl.move(int(x) + cw_carta - n_lbl.width() + 4,
                           int(y) + ch_carta - n_lbl.height() + 4)
                n_lbl.show()
                self._nodi_widgets.append(n_lbl)

            if vuoto:
                w.setEnabled(False)
                w.setStyleSheet(
                    f"background:{FELT_EMPTY}; color:{FELT_ACCENT};"
                    f" border:1px dashed {FELT_BORDER}; border-radius:4px;"
                    f" font-size:{round(14 * z)}px;"
                )
            elif not cliccabile:
                w.setEnabled(False)
                w.setStyleSheet(
                    f"background:{FELT_CARD}; color:#888;"
                    f" border:1px solid #666; border-radius:4px;"
                )

        # Ridimensiona il widget per contenere tutti i nodi visibili
        if nodi:
            posti = [scala_tavolo._ingombro(n) for n in nodi if n.get("visibile", True)]
            max_x = max((dx + (x + w) * z for x, _, w, _ in posti), default=0)
            max_y = max((dy + (y + h) * z for _, y, _, h in posti), default=0)
            cw = max(int(max_x) + 8, 600)
            ch = max(int(max_y) + 12, 240)
            self._content_size = (cw, ch)
            self.setMinimumSize(cw, ch)
            self.updateGeometry()

        # mossa
        mossa = tr(snap.get("mossa", ""))
        self._mossa_full = f"► {mossa}" if mossa else ""

        self._aggiorna_mossa()
        self._lbl_mossa.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lbl_mossa.setGeometry(10, 5, self.width() - 20, 20)
        self._aggiorna_mossa()
        self._timer_misura.start()

    def _aggiorna_mossa(self):
        if not self._mossa_full:
            self._lbl_mossa.setText("")
            return

        fm = self._lbl_mossa.fontMetrics()
        txt = fm.elidedText(
            self._mossa_full,
            Qt.TextElideMode.ElideRight,
            self._lbl_mossa.width() - 10
        )
        self._lbl_mossa.setText(txt)
        self._lbl_mossa.setToolTip(self._mossa_full)

# ---------------------------------------------------------------------------
# Widget tavolo Canfield (tab Partita)
# ---------------------------------------------------------------------------

class _TavoloCanfield(QWidget):
    """
    Layout fisso del tavolo Canfield su sfondo verde feltro.

    Riga 0: [mossa.................................][Basi: X/52]
    Riga 1: [R] carta  [T]  [P] carta         [B0][B1][B2][B3]
    """

    MAX_RIGHE_TAB = 12

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {FELT_BG};")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(8)

        # Stato mossa completa
        self._mossa_full = ""

        # ── Riga 0: MOSSA + punteggio ───────────────────────────
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self._lbl_mossa = QLabel("")
        self._lbl_mossa.setStyleSheet(
            f"color:{FELT_MOSSA}; font-family:monospace; font-size:11px;"
            f" background:{FELT_BG}; padding:2px;"
        )
        self._lbl_mossa.setFixedHeight(20)
        self._lbl_mossa.setAlignment(
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        )

        self._lbl_score = QLabel(tr("Basi: 0/52"))
        self._lbl_score.setStyleSheet(
            f"color:{FELT_MOSSA}; font-family:monospace; font-size:12px; font-weight:bold;"
        )
        self._lbl_score.setSizePolicy(
            self._lbl_score.sizePolicy().horizontalPolicy(),
            self._lbl_score.sizePolicy().verticalPolicy()
        )

        # Layout: mossa prende tutto lo spazio disponibile
        top_row.addWidget(self._lbl_mossa, 1)  # stretch=1
        top_row.addWidget(self._lbl_score, 0)

        outer.addLayout(top_row)

        # ── Riga 1: riserva / tallone / pozzo + basi ─────────────
        mid_row = QHBoxLayout()
        mid_row.setSpacing(12)
        mid_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self._lbl_ris = QLabel("[R: 0]")
        self._lbl_ris.setStyleSheet(
            f"color:{FELT_ACCENT}; font-family:monospace; font-size:11px;"
        )
        mid_row.addWidget(self._lbl_ris)

        self._ris_card = _CartaWidget("", vuota=True)
        mid_row.addWidget(self._ris_card)

        self._lbl_tal = QLabel("[T: 0]")
        self._lbl_tal.setStyleSheet(
            f"color:{FELT_ACCENT}; font-family:monospace; font-size:11px;"
        )
        mid_row.addWidget(self._lbl_tal)

        self._lbl_pozzo = QLabel("[P: 0]")
        self._lbl_pozzo.setStyleSheet(
            f"color:{FELT_ACCENT}; font-family:monospace; font-size:11px;"
        )
        mid_row.addWidget(self._lbl_pozzo)

        self._pozzo_card = _CartaWidget("", vuota=True)
        mid_row.addWidget(self._pozzo_card)

        mid_row.addStretch()

        self._basi_w = []
        for _ in range(4):
            w = _CartaWidget("", vuota=True)
            self._basi_w.append(w)
            mid_row.addWidget(w)

        outer.addLayout(mid_row)

        # ── Separatore ───────────────────────────────────────────
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color:{FELT_BORDER};")
        outer.addWidget(sep)

        # ── Tableau ──────────────────────────────────────────────
        tab_lbl = QLabel(tr("Tableau:"))
        tab_lbl.setStyleSheet(
            f"color:{FELT_ACCENT}; font-family:monospace; font-size:10px;"
        )
        outer.addWidget(tab_lbl)

        self._tab_grid = QGridLayout()
        self._tab_grid.setSpacing(3)

        self._tab_cards: list[list[_CartaWidget]] = [
            [] for _ in range(4)
        ]

        for col in range(4):
            for row in range(self.MAX_RIGHE_TAB):
                w = _CartaWidget("", vuota=True)
                w.hide()
                self._tab_grid.addWidget(w, row, col)
                self._tab_cards[col].append(w)

        outer.addLayout(self._tab_grid)
        outer.addStretch()

    # ───────────────────────────────────────────────────────────
    # Aggiornamento mossa con spazio dinamico reale
    # ───────────────────────────────────────────────────────────
    def _aggiorna_mossa(self):
        if not self._mossa_full:
            self._lbl_mossa.setText("")
            self._lbl_mossa.setToolTip("")
            return

        total_w = self.width()
        score_w = self._lbl_score.sizeHint().width()

        # spazio disponibile reale per la mossa
        available = total_w - score_w - 40  # margini/layout spacing

        if available < 20:
            self._lbl_mossa.setText(self._mossa_full)
            self._lbl_mossa.setToolTip(self._mossa_full)
            return

        fm = self._lbl_mossa.fontMetrics()
        testo_eliso = fm.elidedText(
            self._mossa_full,
            Qt.TextElideMode.ElideRight,
            available
        )

        self._lbl_mossa.setText(testo_eliso)
        self._lbl_mossa.setToolTip(self._mossa_full)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._aggiorna_mossa()

    # ───────────────────────────────────────────────────────────
    # Aggiornamento snapshot
    # ───────────────────────────────────────────────────────────
    def aggiorna(self, snap: dict):
        riserva = snap.get("riserva", [])
        basi    = snap.get("basi",    [[], [], [], []])
        tableau = snap.get("tableau", [[], [], [], []])
        tal_n   = snap.get("tallone_n", 0)
        pozzo   = snap.get("pozzo",   [])
        mossa   = snap.get("mossa",   "")
        score   = snap.get("score",   0)

        ris_top = riserva[-1] if riserva else ""
        poz_top = pozzo[-1]   if pozzo   else ""

        self._lbl_ris.setText(f"[R:{len(riserva):2d}]")
        self._lbl_tal.setText(f"[T:{tal_n:2d}]")
        self._lbl_pozzo.setText(f"[P:{len(pozzo):2d}]")
        self._lbl_score.setText(tr("Basi: {score}/52", score=score))

        self._ris_card.set_carta(ris_top, vuota=(not ris_top))
        self._pozzo_card.set_carta(poz_top, vuota=(not poz_top))

        # Mossa
        self._mossa_full = f"► {mossa}" if mossa else ""
        self._aggiorna_mossa()

        # Basi
        for i, base in enumerate(basi):
            top = base[-1] if base else ""
            self._basi_w[i].set_carta(top, vuota=(not top))

        # Tableau
        for col_i in range(4):
            col = tableau[col_i] if col_i < len(tableau) else []
            for row in range(self.MAX_RIGHE_TAB):
                w = self._tab_cards[col_i][row]
                if row < len(col):
                    w.set_carta(col[row], vuota=False)
                    w.show()
                elif row == 0 and not col:
                    w.set_carta("", vuota=True)
                    w.show()
                else:
                    w.hide()

# ---------------------------------------------------------------------------
# Widget orologio (tab Partita — D_Orologio)
# ---------------------------------------------------------------------------

class _TavoloOrologio(QWidget):
    """
    Layout circolare reale tipo orologio.

    - 0 = ore 12 (in alto)
    - 6 = ore 6 (in basso)
    - carte disposte su cerchio
    - tallone + pescata al centro
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {FELT_BG};")
        self.setMinimumSize(420, 420)

        # Stato mossa
        self._mossa_full = ""

        # ── Header ──────────────────────────────────────────────
        self._lbl_mossa = QLabel("", self)
        self._lbl_mossa.setStyleSheet(
            f"color:{FELT_MOSSA}; font-family:monospace; font-size:11px;"
            f" background:{FELT_BG}; padding:2px;"
        )
        self._lbl_mossa.setFixedHeight(20)

        self._lbl_info = QLabel("", self)
        self._lbl_info.setStyleSheet(
            f"color:{FELT_ACCENT}; font-family:monospace; font-size:11px;"
        )

        # ── Carte orologio ─────────────────────────────────────
        self._carte_w = []
        for i in range(12):
            w = _CartaWidget("", vuota=False, parent=self)
            self._carte_w.append(w)

        # ── Centro: tallone + pescata ──────────────────────────
        self._lbl_tal = QLabel("", self)
        self._lbl_tal.setStyleSheet(
            f"color:{FELT_ACCENT}; font-family:monospace; font-size:10px;"
        )
        self._lbl_tal.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._card_tal = _CartaWidget("", vuota=True, parent=self)

        self._lbl_pes = QLabel("", self)
        self._lbl_pes.setStyleSheet(
            f"color:{TEXT}; font-family:monospace; font-size:10px;"
        )
        self._lbl_pes.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._card_pes = _CartaWidget("", vuota=True, parent=self)

    # ───────────────────────────────────────────────────────────
    # Layout dinamico
    # ───────────────────────────────────────────────────────────
    def resizeEvent(self, event):
        super().resizeEvent(event)

        w = self.width()
        h = self.height()

        top_offset = 35

        cx = w // 2
        cy = (h + top_offset) // 2

        r = min(w, h - top_offset) * 0.38
        fattore = max(1.0, min(scala_tavolo.SCALA_MAX, min(w, h - top_offset) / 420))
        for card in (*self._carte_w, self._card_tal, self._card_pes):
            card.imposta_scala(fattore)

        # ── Carte circolari ───────────────────────────────────
        for i, card in enumerate(self._carte_w):
            angle = _math.radians(90 - i * 30)

            x = cx + r * _math.cos(angle) - card.width() // 2
            y = cy - r * _math.sin(angle) - card.height() // 2

            card.move(int(x), int(y))

            # ── Centro (tallone + pescata) ────────────────────────
            gap = 12  # Spazio orizzontale tra le due carte

            # Calcolo coordinate X per affiancarle
            x_tal = cx - self._card_tal.width() - gap // 2
            x_pes = cx + gap // 2
            y_carte = cy - self._card_tal.height() // 2

            # Carte affiancate
            self._card_tal.move(x_tal, y_carte)
            self._card_pes.move(x_pes, y_carte)

            # Etichette centrate sopra le rispettive carte
            self._lbl_tal.adjustSize()
            self._lbl_tal.move(
                x_tal + (self._card_tal.width() - self._lbl_tal.width()) // 2,
                y_carte - 18
            )

            self._lbl_pes.adjustSize()
            self._lbl_pes.move(
                x_pes + (self._card_pes.width() - self._lbl_pes.width()) // 2,
                y_carte - 18
            )

        # ── Header ────────────────────────────────────────────
        self._lbl_mossa.setGeometry(10, 5, w - 20, 20)
        self._lbl_info.setGeometry(10, 25, w - 20, 20)

        self._aggiorna_mossa()

    # ───────────────────────────────────────────────────────────
    # Mossa con ellissi
    # ───────────────────────────────────────────────────────────
    def _aggiorna_mossa(self):
        if not self._mossa_full:
            self._lbl_mossa.setText("")
            self._lbl_mossa.setToolTip("")
            return

        fm = self._lbl_mossa.fontMetrics()
        testo = fm.elidedText(
            self._mossa_full,
            Qt.TextElideMode.ElideRight,
            self._lbl_mossa.width() - 10
        )

        self._lbl_mossa.setText(testo)
        self._lbl_mossa.setToolTip(self._mossa_full)

    # ───────────────────────────────────────────────────────────
    # Aggiornamento dati
    # ───────────────────────────────────────────────────────────
    def aggiorna(self, snap: dict):
        orologio = snap.get("orologio", ["?"] * 12)
        eliminate = snap.get("eliminate", [False] * 12)
        tallone_n = snap.get("tallone_n", 0)
        scarti_n  = snap.get("scarti_n",  0)
        pescata   = snap.get("pescata",   [])
        n_ricicli = snap.get("n_ricicli", 0)
        mossa     = snap.get("mossa",     "")
        rimaste   = snap.get("rimaste",   12)

        # ── Carte orologio ───────────────────────────────────
        for i in range(12):
            testo = orologio[i] if i < len(orologio) else "?"
            vuota = eliminate[i] if i < len(eliminate) else False
            self._carte_w[i].set_carta(testo, vuota=vuota)

        # ── Tallone ───────────────────────────────────────────
        self._lbl_tal.setText(f"[T:{tallone_n}]")
        self._card_tal.set_carta("", vuota=True)

        # ── Pescata ───────────────────────────────────────────
        pes = pescata[-1] if pescata else ""
        self._lbl_pes.setText(f"[P:{len(pescata)}]")
        self._card_pes.set_carta(pes, vuota=(not pes))

        # ── Info ───────────────────────────────────────────────
        self._lbl_info.setText(
            tr("Giro:{n_ricicli}   Scarti:{scarti_n}   Rimaste:{rimaste}",
               n_ricicli=n_ricicli+1, scarti_n=scarti_n, rimaste=rimaste)
        )

        # ── Mossa ──────────────────────────────────────────────
        self._mossa_full = f"► {mossa}" if mossa else ""
        self._aggiorna_mossa()


# ---------------------------------------------------------------------------
# Widget generico testuale (Serpentone, Tre_a_tre, Ferroviere, ecc.)
# Per giochi il cui stato si rappresenta bene come testo mono-space
# ---------------------------------------------------------------------------

class _TavoloTestuale(QWidget):
    """Tavolo generico: mostra lo stato come testo monospace su sfondo feltro."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background:{FELT_BG};")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(6)

        self._lbl_titolo = QLabel("")
        self._lbl_titolo.setStyleSheet(f"color:{FELT_MOSSA}; font-size:13px; font-weight:bold;")
        lay.addWidget(self._lbl_titolo)

        self._txt = QTextEdit()
        self._txt.setReadOnly(True)
        self._txt.setFont(QFont("JetBrains Mono, Fira Mono, Consolas, monospace", 11))
        self._txt.setStyleSheet(
            f"background:{FELT_EMPTY}; color:{FELT_TEXT};"
            f" border:1px solid {FELT_BORDER}; border-radius:4px;"
        )
        lay.addWidget(self._txt)

        self._lbl_mossa = QLabel("")
        self._lbl_mossa.setStyleSheet(
            f"color:{FELT_MOSSA}; font-family:monospace; font-size:11px; padding:4px;"
        )
        self._lbl_mossa.setWordWrap(True)
        lay.addWidget(self._lbl_mossa)

    def aggiorna(self, snap: dict):
        tipo  = snap.get("tipo", "")
        mossa = tr(snap.get("mossa", ""))

        if tipo == "serpentone":
            mazzo = snap.get("mazzo", [])
            n     = snap.get("n", len(mazzo))
            riga  = "  ".join(mazzo)
            self._lbl_titolo.setText(tr("Serpentone  [{n} carte]", n=n))
            self._txt.setPlainText(riga if riga else tr("(mazzo vuoto)"))

        elif tipo == "edvige":
            tableau = snap.get("tableau", [])
            kappa   = snap.get("kappa", [])
            tallone = snap.get("tallone", [])
            risolti = snap.get("risolti", 0)
            valori  = snap.get("valori", [str(i) for i in range(12)])
            self._lbl_titolo.setText(tr("Edvige  —  Risolti: {risolti}/12", risolti=risolti))
            righe = []
            righe.append(tr("Tallone: {valore}", valore=' '.join(tallone) if tallone else tr("VUOTO")))
            righe.append(tr("Re: {valore}", valore=' '.join(kappa) if kappa else '—'))
            righe.append("─" * 38)
            for i, mzz in enumerate(tableau):
                lbl = valori[i] if i < len(valori) else str(i)
                carte_s = "  ".join(mzz)
                ok = "✓" if len(mzz) == 4 and all(True for _ in mzz) else " "
                righe.append(tr("{ok} Mzz {lbl:2}: {carte_s}", ok=ok, lbl=lbl, carte_s=carte_s))
            self._txt.setPlainText("\n".join(righe))

        elif tipo == "otto":
            tavolo = snap.get("tavolo", [])
            carta  = snap.get("carta", "")
            mazzo_n = snap.get("mazzo_n", 0)
            somma  = snap.get("somma", 8)
            self._lbl_titolo.setText(tr("D_Otto  —  Tavolo 8 carte  |  somma={somma}  |  mazzo: {mazzo_n}", somma=somma, mazzo_n=mazzo_n))
            riga_tavolo = "  ".join(tavolo) if tavolo else tr("(vuoto)")
            riga_pesca  = f"  →  {carta}" if carta else ""
            self._txt.setPlainText(tr("Tavolo: [ {riga_tavolo} ]{riga_pesca}",
                                      riga_tavolo=riga_tavolo, riga_pesca=riga_pesca))

        elif tipo == "strappacamicia":
            g0    = snap.get("g0", 0)
            g1    = snap.get("g1", 0)
            pozzo = snap.get("pozzo", [])
            att   = snap.get("attivo", 0)
            self._lbl_titolo.setText(tr("Strappacamicia  —  G0:{g0} carte  G1:{g1} carte", g0=g0, g1=g1))
            righe = [
                tr("{valore}G0 [{g0:2d} carte]", valore='► ' if att==0 else '  ', g0=g0),
                tr("Pozzo [{n_pozzo:2d}]: ", n_pozzo=len(pozzo)) + "  ".join(pozzo[-8:]) if pozzo else tr("Pozzo: vuoto"),
                tr("{valore}G1 [{g1:2d} carte]", valore='► ' if att==1 else '  ', g1=g1),
            ]
            self._txt.setPlainText("\n".join(righe))

        elif tipo == "strigoli":
            griglia = snap.get("griglia", {})
            tallone = snap.get("tallone", [])
            kappa   = snap.get("kappa", [])
            coperte = snap.get("coperte", 0)
            valori  = snap.get("valori", [])
            self._lbl_titolo.setText(tr("Strigoli  —  Coperte: {coperte}", coperte=coperte))
            righe = []
            # intestazione colonne
            if valori:
                righe.append("     " + "  ".join(f"{v:3}" for v in valori))
                righe.append("     " + "─" * (len(valori) * 5))
            for seme_icon, riga in griglia.items():
                righe.append(f"{seme_icon}  " + "  ".join(f"{c:3}" for c in riga))
            righe.append("─" * 38)
            righe.append(tr("Tallone: {valore}", valore=' '.join(tallone) if tallone else tr("VUOTO")))
            if kappa: righe.append(tr("Re: {elenco}", elenco=' '.join(kappa)))
            self._txt.setPlainText("\n".join(righe))

        elif tipo == "tappeto":
            tappeto  = snap.get("tappeto", [])
            basi     = snap.get("basi", {})
            su_assi  = snap.get("su_assi", 0)
            totale   = snap.get("totale", 52)
            tal_n    = snap.get("tallone_n", 0)
            poz_n    = snap.get("pozzo_n", 0)
            self._lbl_titolo.setText(tr("Tappeto  —  Su basi: {su_assi}/{totale}", su_assi=su_assi, totale=totale))
            righe = []
            righe.append(tr("Tallone: {tal_n} carte   Pozzo: {poz_n} carte", tal_n=tal_n, poz_n=poz_n))
            righe.append("─" * 38)
            for s, carte in basi.items():
                top = carte[-1] if carte else "—"
                righe.append(tr("Base {s}: {top} ({n_carte} carte)", s=s, top=top, n_carte=len(carte)))
            righe.append("─" * 38)
            # tappeto 4x5
            for row in range(4):
                fila = tappeto[row*5:(row+1)*5]
                righe.append("  ".join(f"{c:4}" for c in fila))
            self._txt.setPlainText("\n".join(righe))

        elif tipo == "tre_a_tre":
            basi    = snap.get("basi", {})
            tal_n   = snap.get("tallone_n", 0)
            poz_n   = snap.get("pozzo_n", 0)
            poz_top = snap.get("pozzo_top", "")
            rimaste = snap.get("rimaste", 0)
            totale  = snap.get("totale", 40)
            mosse   = snap.get("mosse", 0)
            self._lbl_titolo.setText(tr("Tre-a-tre  —  Rimaste: {rimaste}/{totale}  |  Mosse: {mosse}",
                                        rimaste=rimaste, totale=totale, mosse=mosse))
            righe = []
            for s, carte in basi.items():
                top = carte[-1] if carte else "—"
                righe.append(tr("Base {s}: {top} ({n_carte} carte)", s=s, top=top, n_carte=len(carte)))
            righe.append("─" * 38)
            righe.append(tr("Tallone: {tal_n} carte   Pozzo: {poz_n}  Top: {poz_top}",
                            tal_n=tal_n, poz_n=poz_n, poz_top=poz_top))
            self._txt.setPlainText("\n".join(righe))

        else:
            # Fallback generico
            self._lbl_titolo.setText(tipo or tr("Partita"))
            self._txt.setPlainText(str(snap))

        self._lbl_mossa.setText(f"► {mossa}" if mossa else "")


class PannelloFrequenze(QWidget):
    """
    Il contenuto della scheda Frequenze: istogramma, scelta delle serie e curve
    adattate. Lo usa anche la finestra del database partite, che lo ridisegna
    dallo :meth:`stato` salvato.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        # intestazione della pagina esportata: gioco, parametri e semi dei mazzi
        self.titolo = self._sottotitolo = ""
        self._semi = []
        freq_lay = QVBoxLayout(self)
        self._grafico = _IstogrammaWidget()
        freq_lay.addWidget(self._grafico, stretch=1)
        self._serie_controlli_lay = QHBoxLayout()
        freq_lay.addLayout(self._serie_controlli_lay)

        # Curva continua che meglio approssima i dati, con la sua equazione
        self._chk_curve = QCheckBox(tr("Curva approssimante"))
        self._chk_curve.setChecked(True)
        self._chk_curve.setToolTip(
            tr("Sovrappone a ogni serie la distribuzione continua (Normale, "
               "Log-normale, Gamma o Weibull) che meglio approssima le partite "
               "perse, stimata per massima verosimiglianza e scelta per AIC."))
        self._chk_curve.toggled.connect(self._on_curve_toggled)
        riga_curve = QHBoxLayout()
        riga_curve.addWidget(self._chk_curve)
        btn_aiuto_curve = QPushButton("?")
        btn_aiuto_curve.setObjectName("secondary")
        btn_aiuto_curve.setAccessibleName(tr("Che cosa vuol dire?"))
        btn_aiuto_curve.setToolTip(
            tr("Che cosa vuol dire? Spiega in parole semplici la curva, i parametri delle formule, "
               "R² e ΔAIC (anche con un clic sul riquadro delle equazioni)"))
        btn_aiuto_curve.clicked.connect(self._mostra_aiuto_curve)
        riga_curve.addWidget(btn_aiuto_curve)
        riga_curve.addStretch(1)
        freq_lay.addLayout(riga_curve)
        self._grafico.aiuto_richiesto.connect(self._mostra_aiuto_curve)
        self._lbl_curve = QLabel()
        self._lbl_curve.setWordWrap(True)
        self._lbl_curve.setTextFormat(Qt.TextFormat.RichText)
        self._lbl_curve.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._lbl_curve.setStyleSheet(f"color:{TEXT}; padding:4px;")
        # il tasto destro sul testo apre il menu della scheda (contextMenuEvent)
        self._lbl_curve.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self._lbl_curve.hide()
        freq_lay.addWidget(self._lbl_curve)

    def set_vittoria(self, target, asse_x=None, asse_y=None):
        self._grafico.set_vittoria(target, asse_x, asse_y)

    # --- copia e salvataggio (menu del tasto destro) -------------------------

    def imposta_titolo(self, titolo: str, sottotitolo: str = ""):
        """Gioco e parametri, scritti in cima alla pagina esportata."""
        self.titolo, self._sottotitolo, self._semi = titolo, sottotitolo, []

    def aggiungi_seme(self, seme):
        """Il seme dei mazzi di un livello, per poter ripetere l'analisi."""
        if seme is not None and seme not in self._semi:
            self._semi.append(seme)

    def sottotitolo_completo(self) -> str:
        semi = tr("seme {semi}", semi=", ".join(str(s) for s in self._semi)) if self._semi else ""
        return "  ·  ".join(x for x in (self._sottotitolo, semi) if x)

    def testo_curve(self) -> str:
        """La descrizione delle curve sotto il grafico (HTML), "" se non si vede."""
        return "" if self._lbl_curve.isHidden() else self._lbl_curve.text()

    def testo_selezionato(self) -> str:
        return self._lbl_curve.selectedText()

    def contextMenuEvent(self, event):
        from ui.esporta_grafico import menu_grafico
        menu = menu_grafico(self)
        menu.exec(event.globalPos())
        menu.deleteLater()

    def pulisci(self):
        self.imposta_titolo("")
        self._grafico.pulisci()
        self._lbl_curve.clear()
        self._lbl_curve.hide()
        while self._serie_controlli_lay.count():
            child = self._serie_controlli_lay.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

    def aggiungi(self, label: str, dist: dict, colore: str = None):
        dist = {k: v for k, v in dist.items() if k != "_vittoria"}
        self._grafico.aggiungi_serie(label, dist, colore)
        chk = QCheckBox(label)
        chk.setChecked(True)
        chk.stateChanged.connect(
            lambda: (self._grafico.set_visibile(label, chk.isChecked()),
                     self._aggiorna_equazioni())
        )
        self._serie_controlli_lay.addWidget(chk)
        self._aggiorna_equazioni()

    def _mostra_aiuto_curve(self):
        """Finestra di aiuto sulle distribuzioni, con le curve visibili."""
        from ui.aiuto_distribuzioni import mostra_aiuto
        coppie = self._grafico.adattamenti()
        mostra_aiuto(self, [(s["label"], ad) for s, ad in coppie],
                     {s["label"]: motivo_senza_curva(s["dati"], self._grafico._vittoria)
                      for s, ad in coppie if ad is None})

    def _on_curve_toggled(self, mostra: bool):
        self._grafico.set_mostra_curve(mostra)
        self._aggiorna_equazioni()

    def _aggiorna_equazioni(self):
        """
        Scrive sotto l'istogramma, per ogni serie visibile, la distribuzione
        adattata: equazione della densità, parametri stimati, R² rispetto
        alle barre e le altre candidate con il loro ΔAIC.
        """
        if not self._chk_curve.isChecked():
            self._lbl_curve.hide()
            return
        righe = []
        for serie, ad in self._grafico.adattamenti():
            nome = serie["label"]
            if ad is None:
                motivo = motivo_senza_curva(serie["dati"], self._grafico._vittoria)
                righe.append(f"<b>{nome}</b>: {motivo}")
                continue
            colore = self._grafico.colore_curva(serie["colore"])
            # R² misura quanto la curva spiega le differenze tra le barre:
            # per l'uniforme (curva piatta alla media) vale 0 per costruzione.
            r2 = ""
            if ad.r2 is not None and ad.nome != "Uniforme":
                r2 = " · R² = " + decimali(f"{ad.r2:.3f}")
                if ad.r2 < R2_SCARSO:
                    r2 += (f" <span style='color:{WARN}'>"
                           + tr("(approssimazione scarsa: nessuna delle distribuzioni candidate segue bene la forma "
                                "dei dati)") + "</span>")
            escluse = (tr(", escluse le vinte (x = {escluso})", escluso=ad.escluso)
                       if ad.escluso is not None else "")
            altre = ", ".join(f"{tr(n)} +" + decimali(f"{d:.1f}")
                              for n, d in ad.alternative)
            righe.append(
                f"<span style='color:{colore}'>━━</span> <b>{nome}</b> — "
                + tr("<b>{curva}</b> con {parametri}", curva=tr(ad.nome), parametri=ad.parametri_testo())
                + f"{r2}<br/><span style='color:{MUTED}'>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;"
                + tr("adattata su {n} partite", n=ad.n) + escluse
                + (tr("; ΔAIC delle altre: {altre}", altre=altre) if altre else "")
                + "</span>")
        if not righe:
            self._lbl_curve.hide()
            return
        testo = "<br/>".join(righe)
        con_curva = [ad for _, ad in self._grafico.adattamenti() if ad is not None]
        if con_curva:
            testo = (tr("<span style='color:{muted}'>Curva sovrapposta = N · f(x), "
                        "N = partite adattate (barre larghe 1); equazioni nel riquadro "
                        "del grafico</span><br/>", muted=MUTED)
                     + "".join(tr("Dove i risultati vanno di {passo} in {passo} la curva è N · {passo} · f(x).",
                                  passo=p) + "<br/>"
                               for p in sorted({ad.passo for ad in con_curva if ad.passo > 1}))
                     + (tr("Pari e dispari hanno ciascuno la sua curva (tratteggiata quella dei dispari): "
                           "una sola non seguiva le barre.") + "<br/>"
                        if any(ad.gruppo is not None for ad in con_curva) else "")
                     + testo)
        self._lbl_curve.setText(testo)
        self._lbl_curve.show()

    # --- salvataggio e ripristino ------------------------------------------

    def stato(self) -> dict | None:
        """Serie, vittoria ed etichette degli assi, scrivibili in JSON; None se
        non c'è nessuna serie."""
        g = self._grafico
        if not g._serie:
            return None
        return {"vittoria": g._vittoria, "asse_x": g._asse_x_label, "asse_y": g._asse_y_label,
                "serie": [{"label": s["label"], "colore": s["colore"],
                           "dati": [[k, v] for k, v in s["dati"].items()]}
                          for s in g._serie]}

    def carica(self, stato: dict):
        """Ridisegna le frequenze salvate con :meth:`stato`."""
        self.pulisci()
        self.set_vittoria(stato.get("vittoria"), tr(stato.get("asse_x") or ""), tr(stato.get("asse_y") or ""))
        for s in stato.get("serie", []):
            self.aggiungi(s["label"], {k: v for k, v in s["dati"]}, s.get("colore"))


class OutputPanel(QWidget):
    """Pannello destra: Log, Statistiche, Frequenze, Partita."""

    #: Pulsanti della barra correzioni nella scheda Log
    correggi_richiesto = pyqtSignal()
    annulla_correzione_richiesto = pyqtSignal()
    conferma_correzioni_richiesta = pyqtSignal()
    #: scelto un motore nella barra del replay: rigiocare lo stesso mazzo
    motore_replay_scelto = pyqtSignal(str)
    #: «Gioca a mano» nella scheda Partita: il mazzo del replay
    gioca_a_mano_richiesto = pyqtSignal()
    #: pulsante «Allarga»/«Riduci»: True = le schede occupano anche lo spazio
    #: del pannello centrale
    allarga_cambiato = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build()
        self._tavolo_widget = None   # creato on-demand per il gioco corrente

    def _build(self):
        from core.output_config import DEFAULT_OUTPUT_CONFIG
        self._colonne_tabella = DEFAULT_OUTPUT_CONFIG.colonne_tabella

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._tabs = QTabWidget()
        lay.addWidget(self._tabs)

        # Pulsante a destra delle linguette: allarga le schede o le riporta normali
        self._btn_allarga = QToolButton()
        self._btn_allarga.setCheckable(True)
        self._btn_allarga.toggled.connect(self._allarga_premuto)
        self._tabs.setCornerWidget(self._btn_allarga, Qt.Corner.TopRightCorner)
        self.set_allargato(False)

        # ── Tab Log ───────────────────────────────────────────────────
        self._log_tab = QWidget()
        log_lay = QVBoxLayout(self._log_tab)

        # Barra correzioni: visibile solo se il gioco ha correzioni o backup
        self._barra_correzioni = QWidget()
        barra_lay = QHBoxLayout(self._barra_correzioni)
        barra_lay.setContentsMargins(0, 0, 0, 0)
        self._btn_correggi = QPushButton(tr("Correggi struttura…"))
        self._btn_correggi.setToolTip(
            tr("Applica le correzioni del tutorial, con una copia di sicurezza nella "
               "cartella dei backup delle correzioni (File → Percorsi…)"))
        self._btn_correggi.clicked.connect(self.correggi_richiesto)
        self._btn_annulla_corr = QPushButton(tr("Annulla ultima correzione"))
        self._btn_annulla_corr.setToolTip(tr("Ripristina l'ultimo backup delle correzioni del gioco"))
        self._btn_annulla_corr.clicked.connect(self.annulla_correzione_richiesto)
        # Ambra: c'è qualcosa da sistemare; rosso: annulla modifiche ai file
        self._btn_correggi.setStyleSheet(_stile_pulsante(AMBER, "#1a1200", "#ffbf33"))
        self._btn_annulla_corr.setStyleSheet(_stile_pulsante(WARN, "#ffffff", "#c94848"))
        self._btn_conferma_corr = QPushButton(tr("Rendi definitive"))
        self._btn_conferma_corr.setToolTip(
            tr("Le correzioni del gioco non saranno più annullabili da qui; "
               "i backup restano nella cartella dei backup delle correzioni (File → Percorsi…)"))
        self._btn_conferma_corr.clicked.connect(self.conferma_correzioni_richiesta)
        # Verde: chiude le correzioni del gioco
        self._btn_conferma_corr.setStyleSheet(_stile_pulsante(ACCENT2, "#06281b", "#45dba2"))
        barra_lay.addWidget(self._btn_correggi)
        barra_lay.addWidget(self._btn_annulla_corr)
        barra_lay.addWidget(self._btn_conferma_corr)
        barra_lay.addStretch(1)
        self._barra_correzioni.hide()
        log_lay.addWidget(self._barra_correzioni)

        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setStyleSheet(
            f"background-color:{LOG_BG}; color:{TEXT}; font-family:monospace;"
        )
        self._log.installEventFilter(self)
        log_lay.addWidget(self._log)
        #: la schermata di un gioco, sopra il Log finché il mouse è sul suo nome
        self._anteprima_gioco = _AnteprimaGioco()
        self._anteprima_gioco.hide()
        log_lay.addWidget(self._anteprima_gioco)
        self._tabs.addTab(self._log_tab, tr("Log"))

        # ── Tab Statistiche ───────────────────────────────────────────
        self._stat_tab = QWidget()
        stat_lay = QVBoxLayout(self._stat_tab)
        _default_headers = [col[1] for col in self._colonne_tabella]
        self._table = QTableWidget(0, len(_default_headers))
        # le righe che arrivano di seguito (ciclo sui ribaltamenti: una ogni pochi decimi
        # di secondo) adattano le colonne una volta sola: ridimensionare a ogni riga tiene
        # la finestra occupata e il clic su Stop arriva tardi
        self._timer_colonne = QTimer(self)
        self._timer_colonne.setSingleShot(True)
        self._timer_colonne.setInterval(250)
        self._timer_colonne.timeout.connect(self._adatta_colonne)
        self._table.setHorizontalHeaderLabels([_a_capo(h) for h in _default_headers])
        self._suggerimenti_intestazioni()
        # Colonne larghe quanto il contenuto (titoli interi); lo spazio che avanza
        # si ripartisce in _adatta_colonne, quello che manca dà la barra orizzontale
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        # margini interni ridotti rispetto al tema: ci stanno più colonne senza scorrere
        self._table.horizontalHeader().setStyleSheet(
            "QHeaderView::section { padding: 4px 4px; letter-spacing: 0px; }")
        self._table.viewport().installEventFilter(self)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._show_context_menu)
        stat_lay.addWidget(self._table, stretch=1)

        # Legenda delle colonne meno consuete, sotto la tabella
        self._legenda = QLabel()
        self._legenda.setWordWrap(True)
        self._legenda.setTextFormat(Qt.TextFormat.RichText)
        self._legenda.setStyleSheet(f"color:{TEXT}; padding:4px;")
        stat_lay.addWidget(self._legenda, stretch=0)
        self._aggiorna_legenda()
        self._tabs.addTab(self._stat_tab, tr("Statistiche"))

        # ── Tab Frequenze ─────────────────────────────────────────────
        self._frequenze = PannelloFrequenze()
        self._tabs.addTab(self._frequenze, tr("Frequenze"))

        # ── Tab Partita ───────────────────────────────────────────────
        from PyQt6.QtWidgets import QStackedWidget

        self._partita_stack = QStackedWidget()
        self._partita_stack.setStyleSheet(f"background:{FELT_BG};")

        # Pagina 0: placeholder
        self._partita_vuota = QWidget()
        self._partita_vuota.setStyleSheet(f"background:{FELT_BG};")
        _lay_v = QVBoxLayout(self._partita_vuota)
        self._lbl_partita_vuota = QLabel(
            tr("Nessun replay disponibile.\n"
               "Clicca su 'Vinta', 'Migliore' o 'Peggiore' per visualizzare.")
        )
        self._lbl_partita_vuota.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_partita_vuota.setStyleSheet(f"color:{FELT_ACCENT}; font-size:13px;")
        _lay_v.addWidget(self._lbl_partita_vuota)
        self._partita_stack.addWidget(self._partita_vuota)   # indice 0

        # Pagina 1: Canfield
        self._canfield_scroll = QScrollArea()
        self._canfield_scroll.setWidgetResizable(True)
        self._canfield_scroll.setStyleSheet(f"background:{FELT_BG}; border:none;")
        self._canfield_tavolo = _TavoloCanfield()
        self._canfield_scroll.setWidget(self._canfield_tavolo)
        self._partita_stack.addWidget(self._canfield_scroll) # indice 1

        # Pagina 2: Orologio
        self._orologio_scroll = QScrollArea()
        self._orologio_scroll.setWidgetResizable(True)
        self._orologio_scroll.setStyleSheet(f"background:{FELT_BG}; border:none;")
        self._orologio_tavolo = _TavoloOrologio()
        self._orologio_scroll.setWidget(self._orologio_tavolo)
        self._partita_stack.addWidget(self._orologio_scroll) # indice 2

        # Pagina 3: widget testuale generico (Serpentone, Edvige, Otto, ecc.)
        self._testuale_scroll = QScrollArea()
        self._testuale_scroll.setWidgetResizable(True)
        self._testuale_scroll.setStyleSheet(f"background:{FELT_BG}; border:none;")
        self._testuale_tavolo = _TavoloTestuale()
        self._testuale_scroll.setWidget(self._testuale_tavolo)
        self._partita_stack.addWidget(self._testuale_scroll) # indice 3

        # Pagina 4: renderer generico a nodi
        self._nodi_scroll = QScrollArea()
        self._nodi_scroll.setWidgetResizable(True)
        self._nodi_scroll.setStyleSheet(f"background:{FELT_BG}; border:none;")
        self._nodi_tavolo = _TavoloNodi()
        self._nodi_scroll.setWidget(self._nodi_tavolo)
        # rimpicciolita la finestra il tavolo (con la sua misura minima) non cambia da sé
        self._nodi_scroll.installEventFilter(self._nodi_tavolo)
        self._partita_stack.addWidget(self._nodi_scroll)  # nuovo indice 4

        self._partita_stack.setCurrentIndex(0)

        # Indice del tavolo attivo (-1 = nessuno)
        self._tavolo_idx = -1

        # ── Buffer snapshot + controlli mossa-per-mossa ───────────────
        self._snap_buffer: list[dict] = []
        self._snap_pos: int = 0

        # Timer per riproduzione automatica
        self._snap_timer = QTimer()
        self._snap_timer.setInterval(0)     # in auto: alla massima velocità
        self._snap_timer.timeout.connect(self._snap_avanza)

        # Contenitore controlli: una sola riga, col colore dei pannelli (non del tavolo)
        self._ctrl_partita = QWidget()
        self._ctrl_partita.setObjectName("barraReplay")
        self._ctrl_partita.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._ctrl_partita.setStyleSheet(
            f"QWidget#barraReplay {{ background:{PANEL2}; border-top:1px solid {BORDER}; }}"
            f"QWidget#barraReplay QPushButton {{ background:{BG}; color:{TEXT};"
            f" border:1px solid {BORDER}; border-radius:4px; padding:4px 8px; font-weight:bold; }}"
            f"QWidget#barraReplay QPushButton:hover {{ border-color:{ACCENT}; }}"
            f"QWidget#barraReplay QPushButton:disabled {{ color:{MUTED}; }}"
            f"QWidget#barraReplay QLabel, QWidget#barraReplay QCheckBox"
            f" {{ color:{TEXT}; background:transparent; }}")
        ctrl_lay = QHBoxLayout(self._ctrl_partita)
        ctrl_lay.setContentsMargins(8, 5, 8, 5)
        ctrl_lay.setSpacing(6)

        self._btn_inizio = QPushButton("|◀")
        self._btn_prec = QPushButton("◀")
        self._btn_auto = QPushButton(tr("▶ Auto"))
        self._btn_avanti = QPushButton("▶")
        self._btn_fine    = QPushButton("▶|")
        self._btn_mazzo   = QPushButton(tr("📋 Mazzo"))
        self._btn_a_mano = QPushButton(tr("✋ Gioca a mano"))

        self._mazzo_replay = None   # lista carte del replay corrente

        for btn in (self._btn_inizio, self._btn_prec, self._btn_avanti, self._btn_fine):
            btn.setFixedWidth(40)
        self._btn_auto.setFixedWidth(76)

        self._lbl_pos = QLabel("0 / 0")
        self._lbl_pos.setMinimumWidth(72)
        self._lbl_pos.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._chk_realistiche = QCheckBox(tr("Realistiche"))
        self._chk_realistiche.setToolTip(tr("Le carte con le immagini di «Gioca una partita…» "
                                            "(il mazzo scelto lì)"))
        _CartaWidget.realistiche = impostazioni.replay_realistico()
        self._chk_realistiche.setChecked(_CartaWidget.realistiche)
        self._chk_realistiche.toggled.connect(self._cambia_realistiche)

        self._cb_motore_replay = QComboBox()
        self._cb_motore_replay.setToolTip(tr("Motore di ricerca del replay: cambiandolo si rigioca "
                                             "lo stesso mazzo"))
        self._cb_motore_replay.activated.connect(
            lambda i: self.motore_replay_scelto.emit(self._cb_motore_replay.itemData(i)))
        self._cb_motore_replay.hide()

        ctrl_lay.addStretch()
        for w in (self._btn_inizio, self._btn_prec, self._btn_auto, self._btn_avanti,
                  self._btn_fine, self._lbl_pos, self._btn_mazzo, self._btn_a_mano,
                  self._cb_motore_replay, self._chk_realistiche):
            if w is self._btn_mazzo:
                ctrl_lay.addSpacing(10)
            ctrl_lay.addWidget(w)
        ctrl_lay.addStretch()
        self._btn_mazzo.setEnabled(False)
        self._btn_a_mano.clicked.connect(self.gioca_a_mano_richiesto)

        self._btn_inizio.clicked.connect(lambda: self._snap_vai(0))
        self._btn_prec.clicked.connect(lambda: self._snap_vai(self._snap_pos - 1))
        self._btn_avanti.clicked.connect(lambda: self._snap_vai(self._snap_pos + 1))
        self._btn_fine.clicked.connect(lambda: self._snap_vai(len(self._snap_buffer) - 1))
        self._btn_auto.clicked.connect(self._snap_toggle_auto)
        self._btn_mazzo.clicked.connect(self._mostra_popup_mazzo)

        # Wrapper verticale: stack + controlli
        self._partita_wrapper = QWidget()
        pw_lay = QVBoxLayout(self._partita_wrapper)
        pw_lay.setContentsMargins(0, 0, 0, 0)
        pw_lay.setSpacing(0)
        pw_lay.addWidget(self._partita_stack, stretch=1)
        pw_lay.addWidget(self._ctrl_partita)
        self._ctrl_partita.hide()   # nascosta finché non c'è un replay

        self._tabs.addTab(self._partita_wrapper, tr("Partita"))

        # --- Gestione Esportazione Statistiche ---

    def _show_context_menu(self, pos):
        if self._table.rowCount() == 0:
            return

        menu = QMenu(self)
        # Copia della sola cella cliccata (es. il seme da rimettere nel campo)
        cella = self._table.itemAt(pos)
        act_cella = menu.addAction(tr("Copia cella")) if cella else None
        act_copy = menu.addAction(tr("Copia tabella negli appunti"))
        act_txt = menu.addAction(tr("Esporta TXT"))
        act_csv = menu.addAction(tr("Esporta CSV"))

        action = menu.exec(self._table.viewport().mapToGlobal(pos))

        if action is None:
            return
        if action == act_cella:
            QApplication.clipboard().setText(cella.text())
        elif action == act_copy:
            self._export_to_clipboard()
        elif action == act_txt:
            self._export_to_file("txt")
        elif action == act_csv:
            self._export_to_file("csv")

    def _get_table_data(self, delimiter="\t"):
        headers = [self._table.horizontalHeaderItem(i).text().replace("\n", " ")
                   for i in range(self._table.columnCount())]
        rows = [delimiter.join(headers)]

        for r in range(self._table.rowCount()):
            row_data = []
            for c in range(self._table.columnCount()):
                item = self._table.item(r, c)
                row_data.append(item.text() if item else "")
            rows.append(delimiter.join(row_data))

        return "\n".join(rows)

    def _export_to_clipboard(self):
        QApplication.clipboard().setText(self._get_table_data("\t"))

    def _export_to_file(self, fmt):
        delim = "\t" if fmt == "txt" else ","
        nome = f"statistiche_{datetime.now():%Y%m%d_%H%M%S}.{fmt}"
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Salva Statistiche"), percorsi.proposta("statistiche", nome),
            tr("File {upper} (*.{fmt})", upper=fmt.upper(), fmt=fmt)
        )
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self._get_table_data(delim))
            except Exception as e:
                print(tr("Errore durante il salvataggio: {errore}", errore=e))

    # ------------------------------------------------------------------
    # Configurazione per gioco
    # ------------------------------------------------------------------

    def set_vittoria(self, target, asse_x=None, asse_y=None, colonne_tabella=None):
        self._frequenze.set_vittoria(target, asse_x, asse_y)
        if colonne_tabella:
            self._colonne_tabella = colonne_tabella
            headers = [col[1] for col in colonne_tabella]
            self._table.setColumnCount(len(headers))
            self._table.setHorizontalHeaderLabels([_a_capo(h) for h in headers])
            self._suggerimenti_intestazioni()
            self._aggiorna_legenda()
            self._adatta_colonne()

    # ------------------------------------------------------------------
    # Allarga / riduci e larghezza delle colonne
    # ------------------------------------------------------------------

    def set_allargato(self, allargato: bool):
        """Aggiorna il pulsante Allarga/Riduci senza emettere il segnale."""
        self._btn_allarga.blockSignals(True)
        self._btn_allarga.setChecked(allargato)
        self._btn_allarga.blockSignals(False)
        if allargato:
            self._btn_allarga.setText(tr("⇥ Riduci"))
            self._btn_allarga.setToolTip(tr("Riporta le schede alla larghezza normale, "
                                            "con il pannello delle regole e dei parametri"))
        else:
            self._btn_allarga.setText(tr("⇤ Allarga"))
            self._btn_allarga.setToolTip(tr("Allarga le schede nascondendo il pannello "
                                            "delle regole e dei parametri"))

    def _allarga_premuto(self, allargato: bool):
        self.set_allargato(allargato)
        self.allarga_cambiato.emit(allargato)

    def eventFilter(self, oggetto, evento):
        if evento.type() == QEvent.Type.Resize and oggetto is getattr(self, "_log", None):
            QTimer.singleShot(0, self._adatta_schermata)     # la schermata segue la misura del Log
        tabella = getattr(self, "_table", None)             # il Log nasce prima della tabella
        if tabella is not None and oggetto is tabella.viewport() and evento.type() == QEvent.Type.Resize:
            self._adatta_colonne()
        return super().eventFilter(oggetto, evento)

    def _adatta_colonne(self):
        """
        Colonne larghe quanto titolo e valori; se la tabella è più larga, lo
        spazio che avanza si divide in parti uguali, altrimenti compare la barra
        di scorrimento orizzontale.
        """
        t = self._table
        n = t.columnCount()
        if n == 0:
            return
        t.resizeColumnsToContents()
        larghezze = [t.columnWidth(c) + 4 for c in range(n)]
        resto = t.viewport().width() - sum(larghezze)
        if resto > 0:
            larghezze = [w + resto // n for w in larghezze]
        for c, w in enumerate(larghezze):
            t.setColumnWidth(c, w)

    def _aggiorna_legenda(self):
        """Spiega sotto la tabella le colonne meno consuete del gioco corrente."""
        voci = []
        for chiave, titolo, _ in self._colonne_tabella:
            if chiave in _COLONNE_IN_LEGENDA and DESCRIZIONI_METRICHE.get(chiave):
                voci.append(f"<b>{titolo}</b>: {tr(DESCRIZIONI_METRICHE[chiave])}")
        if not voci:
            self._legenda.hide()
            return
        # due colonne di voci, per non rubare troppa altezza alla tabella
        meta = (len(voci) + 1) // 2
        righe = "".join(
            f"<tr><td style='padding-right:24px'>{voci[i]}</td>"
            f"<td>{voci[i + meta] if i + meta < len(voci) else ''}</td></tr>"
            for i in range(meta))
        nota = ""
        if any(c[0] == "p_mcnemar" for c in self._colonne_tabella):
            nota = (tr("<br>Righe colorate: differenza significativa dal livello "
                       "precedente (p &lt; {alfa:g}), "
                       "<span style='color:{accent2}'>verde</span> se migliora, "
                       "<span style='color:{warn}'>rosso</span> se peggiora.", alfa=ALFA, accent2=ACCENT2, warn=WARN))
        self._legenda.setText(
            tr("<span style='color:{muted}'>Legenda</span>"
               "<table cellspacing='2'>{righe}</table>{nota}", muted=MUTED, righe=righe, nota=nota))
        self._legenda.show()

    def _suggerimenti_intestazioni(self):
        """Mette su ogni intestazione della tabella la spiegazione della metrica."""
        for c, (chiave, _, _) in enumerate(self._colonne_tabella):
            item = self._table.horizontalHeaderItem(c)
            if item is not None:
                item.setToolTip(tr(DESCRIZIONI_METRICHE.get(chiave, "")))

    def abilita_tavolo(self, nome_gioco: str):
        self._snap_timer.stop()
        self._snap_buffer.clear()
        self._snap_pos = 0
        self._ctrl_partita.hide()

        if "Canfield" in nome_gioco:
            self._tavolo_idx = 1
        elif "Orologio" in nome_gioco:
            self._tavolo_idx = 2
        elif any(g in nome_gioco for g in (
                tr("Serpentone"), tr("Edvige"), tr("Otto"), tr("Strappacamicia"),
                tr("Strigoli"), tr("Tappeto"),
        )):
            self._tavolo_idx = 3
        else:
            # 🔥 DEFAULT = renderer nodi (nuovo standard)
            self._tavolo_idx = 4

        self._partita_stack.setCurrentIndex(self._tavolo_idx)

    # Compatibilità retroattiva
    def abilita_tavolo_canfield(self, attivo: bool):
        if attivo:
            self.abilita_tavolo(tr("Canfield"))
        else:
            self.abilita_tavolo("")

    # ------------------------------------------------------------------
    # Buffer snapshot + navigazione mossa-per-mossa
    # ------------------------------------------------------------------

    def _snap_tavolo_corrente(self):
        """Restituisce il widget tavolo attivo."""
        if self._tavolo_idx == 1:
            return self._canfield_tavolo
        if self._tavolo_idx == 2:
            return self._orologio_tavolo
        if self._tavolo_idx == 3:
            return self._testuale_tavolo
        if self._tavolo_idx == 4:
            return self._nodi_tavolo
        return None

    def _snap_aggiorna_display(self):
        """Mostra lo snapshot corrente sul tavolo e aggiorna i controlli."""
        if not self._snap_buffer:
            return
        snap = self._snap_buffer[self._snap_pos]
        tavolo = self._snap_tavolo_corrente()
        if tavolo:
            tavolo.aggiorna(snap)
        n = len(self._snap_buffer)
        self._lbl_pos.setText(f"{self._snap_pos + 1} / {n}")
        self._btn_inizio.setEnabled(self._snap_pos > 0)
        self._btn_prec.setEnabled(self._snap_pos > 0)
        self._btn_avanti.setEnabled(self._snap_pos < n - 1)
        self._btn_fine.setEnabled(self._snap_pos < n - 1)

    def _snap_vai(self, pos: int):
        """Naviga alla posizione `pos` nel buffer snapshot."""
        if not self._snap_buffer:
            return
        self._snap_pos = max(0, min(pos, len(self._snap_buffer) - 1))
        self._snap_aggiorna_display()

    def _snap_avanza(self):
        """Chiamato dal timer: avanza di una mossa."""
        if self._snap_pos >= len(self._snap_buffer) - 1:
            self._snap_timer.stop()
            self._btn_auto.setText(tr("▶ Auto"))
            return
        self._snap_pos += 1
        self._snap_aggiorna_display()

    def _snap_toggle_auto(self):
        """Avvia o ferma la riproduzione automatica."""
        if self._snap_timer.isActive():
            self._snap_timer.stop()
            self._btn_auto.setText(tr("▶ Auto"))
        else:
            if self._snap_pos >= len(self._snap_buffer) - 1:
                self._snap_pos = 0     # riparte dall'inizio
            self._btn_auto.setText(tr("⏸ Stop"))
            self._snap_timer.start()

    # ------------------------------------------------------------------
    # Ricezione snapshot dal runner
    # ------------------------------------------------------------------

    def aggiorna_partita(self, snapshot: dict):
        # print("SNAP RICEVUTO:", snapshot)

        # 🔥 Se arriva uno snapshot nuovo formato → forza nodi
        if "zones" in snapshot and self._tavolo_idx != 4:
            print(tr(">>> SWITCH AUTOMATICO A NODI"))
            self._tavolo_idx = 4
            self._partita_stack.setCurrentIndex(4)

        self._snap_buffer.append(snapshot)
        # Le mosse arrivano alla velocità del gioco: si disegnano poi, con i comandi.
        # Intanto solo la prima, per non lasciare il tavolo precedente.
        if len(self._snap_buffer) == 1:
            self._snap_aggiorna_display()

    def imposta_motori_replay(self, motore: str | None):
        """La tendina dei motori nella barra del replay: `motore` è quello in uso,
        None la nasconde (giochi che i motori non sanno giocare)."""
        combo = self._cb_motore_replay
        if motore and not combo.count():
            from core.motori_bt import MOTORI
            for m in MOTORI.values():
                combo.addItem(m.sigla, m.id)
                combo.setItemData(combo.count() - 1, tr(m.nome), Qt.ItemDataRole.ToolTipRole)
        combo.setVisible(bool(motore))
        if motore:
            combo.setCurrentIndex(max(0, combo.findData(motore)))

    def replay_completato(self):
        """
        Chiamato da main_window._on_fine_replay dopo la fine del runner.
        Mostra i controlli e rigioca la partita dall'inizio alla massima
        velocità («Stop» la ferma per andare passo a passo).
        """
        if self._snap_buffer and self._tavolo_idx > 0:
            self._ctrl_partita.show()
            self._snap_timer.stop()
            self._nodi_tavolo.prepara(self._snap_buffer)
            self._snap_vai(0)
            self._snap_toggle_auto()

    # ------------------------------------------------------------------
    # Mazzo di origine del replay
    # ------------------------------------------------------------------

    #: (nome del file del gioco, parametri) del replay corrente
    _origine_replay = ("", {})

    def set_mazzo_replay(self, mazzo, gioco: str = "", parametri: dict | None = None):
        """
        Memorizza il mazzo di origine del replay corrente.
        Chiamato da main_window prima di avviare il replay.
        mazzo: lista di tuple (valore, seme) — es. [('K','p'), ('3','c'), ...]
        """
        self._mazzo_replay = list(mazzo) if mazzo else None
        self._origine_replay = (gioco, dict(parametri or {}))
        self._btn_mazzo.setEnabled(bool(mazzo))

        # Svuota il buffer per evitare di accodare i replay successivi
        self._snap_timer.stop()
        self._btn_auto.setText(tr("▶ Auto"))
        self._nodi_tavolo.prepara([])
        self._snap_buffer.clear()
        self._snap_pos = 0
        self._lbl_pos.setText("0 / 0")

    def abilita_gioco_a_mano(self, motivo: str | None):
        """«Gioca a mano» è spento per i giochi che non si possono giocare a mano."""
        self._btn_a_mano.setEnabled(motivo is None)
        self._btn_a_mano.setToolTip(motivo or tr("Gioca tu questo mazzo, in una finestra a parte"))

    def _cambia_realistiche(self, acceso: bool):
        impostazioni.imposta("replay_realistico", bool(acceso))
        _CartaWidget.realistiche = bool(acceso)
        for carta in self._partita_wrapper.findChildren(_CartaWidget):
            carta.applica_aspetto()

    def _mostra_popup_mazzo(self):
        """Apre un popup con la sequenza completa del mazzo."""
        if not self._mazzo_replay:
            return

        from PyQt6.QtWidgets import (
            QDialog, QVBoxLayout, QHBoxLayout, QTextEdit,
            QPushButton, QLabel, QFileDialog, QApplication
        )
        from PyQt6.QtGui import QFont

        n = len(self._mazzo_replay)
        mazzo, (gioco, parametri) = list(self._mazzo_replay), self._origine_replay
        testo_completo = file_salvati.testo_mazzo(mazzo)

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Mazzo origine replay  ({n} carte)", n=n))
        dlg.resize(420, 560)
        dlg.setStyleSheet(f"background:{FELT_BG}; color:{FELT_TEXT};")

        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        lbl_titolo = QLabel(tr("Sequenza mazzo  ({n} carte dall'alto)", n=n))
        lbl_titolo.setStyleSheet(
            f"color:{FELT_MOSSA}; font-size:13px; font-weight:bold;"
        )
        lay.addWidget(lbl_titolo)

        txt = QTextEdit()
        txt.setReadOnly(True)
        txt.setFont(QFont("JetBrains Mono, Fira Mono, Consolas, monospace", 11))
        txt.setStyleSheet(
            f"background:{FELT_EMPTY}; color:{FELT_TEXT};"
            f" border:1px solid {FELT_BORDER}; border-radius:4px;"
        )
        txt.setPlainText(testo_completo)
        lay.addWidget(txt)

        btn_row = QHBoxLayout()

        btn_copia = QPushButton(tr("📋  Copia negli appunti"))
        btn_copia.setStyleSheet(
            f"background:{FELT_BORDER}; color:{FELT_ACCENT};"
            f" border:1px solid {FELT_ACCENT}; border-radius:4px;"
            f" padding:6px 14px; font-size:12px;"
        )
        def _copia():
            QApplication.clipboard().setText(testo_completo)
            btn_copia.setText(tr("✓  Copiato!"))
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(2000, lambda: btn_copia.setText(tr("📋  Copia negli appunti")))
        btn_copia.clicked.connect(_copia)

        btn_salva = QPushButton(tr("💾  Salva su file..."))
        btn_salva.setStyleSheet(
            f"background:{FELT_BORDER}; color:{FELT_MOSSA};"
            f" border:1px solid {FELT_MOSSA}; border-radius:4px;"
            f" padding:6px 14px; font-size:12px;"
        )
        def _salva():
            path, _ = QFileDialog.getSaveFileName(
                dlg, tr("Salva mazzo"),
                percorsi.proposta("mazzi", file_salvati.nome_file_mazzo(gioco)),
                tr("File di testo (*.txt);;Tutti i file (*)")
            )
            if path:
                file_salvati.scrivi_mazzo(path, gioco, mazzo, parametri)
                btn_salva.setText(tr("✓  Salvato!"))
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(2000, lambda: btn_salva.setText(tr("💾  Salva su file...")))
        btn_salva.clicked.connect(_salva)

        btn_chiudi = QPushButton(tr("Chiudi"))
        btn_chiudi.setStyleSheet(
            f"background:{FELT_EMPTY}; color:{FELT_ACCENT};"
            f" border:1px solid {FELT_BORDER}; border-radius:4px;"
            f" padding:6px 14px; font-size:12px;"
        )
        btn_chiudi.clicked.connect(dlg.accept)

        btn_row.addWidget(btn_copia)
        btn_row.addWidget(btn_salva)
        btn_row.addStretch()
        btn_row.addWidget(btn_chiudi)
        lay.addLayout(btn_row)

        dlg.exec()

    # ------------------------------------------------------------------
    # Pulizia
    # ------------------------------------------------------------------

    def pulisci(self):
        self._brano_schermata = None
        self._log.clear()
        self._table.setRowCount(0)
        self._frequenze.pulisci()
        # Reset buffer snapshot
        self._snap_timer.stop()
        self._snap_buffer.clear()
        self._snap_pos = 0
        self._mazzo_replay = None
        self._btn_mazzo.setEnabled(False)
        self._ctrl_partita.hide()
        self._lbl_pos.setText("0 / 0")

    def pulisci_log(self):
        self._brano_schermata = None
        self._log.clear()

    def imposta_correzioni(self, da_applicare: int, puo_annullare: bool):
        """Mostra la barra correzioni del Log secondo lo stato del gioco corrente."""
        self._btn_correggi.setText(tr("Correggi struttura… ({da_applicare})", da_applicare=da_applicare))
        self._btn_correggi.setVisible(da_applicare > 0)
        self._btn_annulla_corr.setVisible(puo_annullare)
        self._btn_conferma_corr.setVisible(puo_annullare)
        self._barra_correzioni.setVisible(da_applicare > 0 or puo_annullare)

    def abilita_correzioni(self, abilitata: bool):
        """Disattiva la barra correzioni mentre un calcolo è in corso."""
        self._barra_correzioni.setEnabled(abilitata)

    def mostra_log(self):
        self._tabs.setCurrentIndex(0)

    def mostra_stat(self):
        self._tabs.setCurrentIndex(1)

    def mostra_partita(self):
        """Porta in primo piano la tab Partita."""
        if self._tavolo_idx > 0:
            self._partita_stack.setCurrentIndex(self._tavolo_idx)
        self._tabs.setCurrentIndex(self._tabs.indexOf(self._partita_wrapper))
        # Il tab è ora visibile: ri-renderizza l'ultimo snapshot
        # (i widget potrebbero essere stati creati mentre il tab era nascosto)
        if self._snap_buffer:
            self._snap_aggiorna_display()

    # ------------------------------------------------------------------
    # Append
    # ------------------------------------------------------------------

    def anteprima_gioco(self, immagine):
        """Mostra `immagine` al posto del Log, senza toccarne il testo; None rimette il Log."""
        if immagine is not None:
            self._anteprima_gioco.imposta(immagine)
        self._log.setVisible(immagine is None)
        self._anteprima_gioco.setVisible(immagine is not None)

    _brano_schermata = None     # dove sta nel Log la schermata scritta
    _schermata = None           # (immagine intera, posizione nel Log, misura di quella scritta)

    def append_schermata(self, nome: str, immagine):
        """Scrive nel Log la schermata di un gioco, in miniatura, e porta in primo piano il Log."""
        self.anteprima_gioco(None)
        self._tabs.setCurrentIndex(self._tabs.indexOf(self._log_tab))
        if self._brano_schermata is not None:        # nel Log ce n'è una sola
            self._brano_schermata.removeSelectedText()
        cursor = self._log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        inizio = cursor.position()
        self.append_riga(tr("Screenshot di {nome}\n", nome=nome), "head")
        cursor.movePosition(QTextCursor.MoveOperation.End)
        posizione = cursor.position()
        cursor.insertImage(immagine.scaled(1, 1))    # il posto: la misura la dà _adatta_schermata
        cursor.insertText("\n")
        # il brano appena scritto: se la schermata si riscrive, prende il suo posto
        fine = cursor.position()
        cursor.setPosition(inizio)
        cursor.setPosition(fine, QTextCursor.MoveMode.KeepAnchor)
        cursor.setKeepPositionOnInsert(True)    # il testo scritto dopo resta fuori
        self._brano_schermata = cursor
        self._schermata = (immagine, posizione, QSize(1, 1))
        self._adatta_schermata()

    def _adatta_schermata(self):
        """La schermata sta tutta nella scheda Log, con quello che c'è scritto attorno, senza
        barre di scorrimento (se i messaggi sono lunghi, non scende sotto una misura leggibile)."""
        if self._brano_schermata is None:
            return
        immagine, posizione, scritta = self._schermata
        cursor = self._log.textCursor()
        alta = scritta.height()
        documento = self._log.document()
        altro = documento.size().height() - alta     # titolo, messaggi e margini
        spazio = self._log.maximumViewportSize()     # quello senza barre di scorrimento
        largo = spazio.width() - 2 * documento.documentMargin() - 4
        libero = max(200, spazio.height() - altro - 8)
        fattore = min(1.0, largo / immagine.width(), libero / immagine.height())
        misura = QSize(max(1, int(immagine.width() * fattore)), max(1, int(immagine.height() * fattore)))
        if misura == scritta:
            return
        self._schermata = (immagine, posizione, misura)
        piccola = immagine.scaled(misura, Qt.AspectRatioMode.IgnoreAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
        piccola.setDevicePixelRatio(1)
        cursor.setPosition(posizione)
        cursor.setPosition(posizione + 1, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertImage(piccola)
        barra = self._log.verticalScrollBar()
        barra.setValue(barra.maximum())

    def append_riga(self, testo, tag=""):
        fmt = QTextCharFormat()
        if tag == "win":     fmt.setForeground(QColor(ACCENT2))
        elif tag == "info":  fmt.setForeground(QColor(ACCENT2))
        elif tag == "warn":  fmt.setForeground(QColor(WARN))
        elif tag == "head":  fmt.setForeground(QColor(ACCENT))
        elif tag == "muted": fmt.setForeground(QColor(MUTED))
        cursor = self._log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(testo, fmt)
        self._log.verticalScrollBar().setValue(
            self._log.verticalScrollBar().maximum()
        )

    def append_stat(self, dati):
        self._frequenze.aggiungi_seme(dati.get("seme"))
        row = self._table.rowCount()
        self._table.insertRow(row)
        for c, (chiave, _, fmt) in enumerate(self._colonne_tabella):
            valore = dati.get(chiave)
            try:
                testo = fmt.format(valore) if valore is not None else "-"
            except (ValueError, TypeError):
                testo = str(valore)
            item = QTableWidgetItem(testo)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if chiave in ("vinte", "pct_vinte") and valore is not None:
                item.setForeground(QColor(ACCENT2))     # il colore delle vittorie
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self._table.setItem(row, c, item)

        self._evidenzia_significativa(row, dati)
        if row == 0:
            self._adatta_colonne()          # la prima riga subito
        elif not self._timer_colonne.isActive():
            self._timer_colonne.start()     # le altre al più ogni 250 ms
        self._log_stat(dati)

    def _evidenzia_significativa(self, row: int, dati: dict):
        """
        Giochi S_: colora la riga di un livello di look-ahead la cui differenza
        dal livello precedente è significativa (p di McNemar sotto ALFA):
        verde (ACCENT2) se migliora, rosso (WARN) se peggiora; la cella del p
        in grassetto e il suggerimento con l'esito del confronto.
        """
        p = dati.get("p_mcnemar")
        if p is None or p >= ALFA:
            return
        migliora = dati.get("solo_qui", 0) > dati.get("solo_prec", 0)
        colore = QColor(ACCENT2 if migliora else WARN)
        colore.setAlphaF(0.28)
        suggerimento = (tr("Rispetto al livello precedente: "
                           "{esito} (p = {p:.3g})", esito=tr(dati.get("esito_confronto", "")), p=p))
        for c, (chiave, _, _) in enumerate(self._colonne_tabella):
            item = self._table.item(row, c)
            if item is None:
                continue
            item.setBackground(colore)
            item.setToolTip(suggerimento)
            if chiave == "p_mcnemar":
                f = item.font()
                f.setBold(True)
                item.setFont(f)

    def _log_stat(self, dati):
        """Riassume nel Log la riga di statistiche di un livello (core/resoconto.py)."""
        for testo, tag in righe_statistica(dati):
            self.append_riga(testo, tag)

    def append_distribuzione(self, label: str, dist: dict, colore: str = None):
        self._frequenze.aggiungi(label, dist, colore)

    def stato_frequenze(self) -> dict | None:
        """Il contenuto della scheda Frequenze, da salvare nel database partite."""
        return self._frequenze.stato()

    def titolo_frequenze(self, titolo: str, sottotitolo: str):
        """Gioco e parametri dell'analisi, per la pagina esportata delle Frequenze."""
        self._frequenze.imposta_titolo(titolo, sottotitolo)
