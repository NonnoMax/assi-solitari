"""
ui/gioca_partita.py
===================
Finestra «Gioca una partita…» (menu contestuale della lista dei giochi): si
gioca a mano una partita vera del gioco, con le carte disegnate sul tavolo
verde, per controllare che il gioco generato segua le regole vere (le
assunzioni dell'analisi, scheda «Assunzioni» del wizard).

Come si gioca:
  • si trascina una carta (con quelle sopra) su un'altra pila;
  • doppio clic su una carta: la prima mossa che le regole permettono per
    quella carta (di solito verso le basi);
  • clic sul tallone: pesca, distribuisce o ricicla il pozzo;
  • le mosse vietate non si fanno: la carta torna al suo posto.

Le mosse permesse sono quelle che il gioco stesso calcola (``_mosse_da_stato``
e ``_applica_mossa``, presenti nei giochi generati dal wizard). Per capire cosa
fa una mossa la si prova su una copia del gioco e si confrontano le pile prima
e dopo: le carte tolte dalla cima di una pila sono la sorgente, la pila che ne
riceve è la destinazione. Così la finestra non dipende dal formato interno
delle mosse.

Il tavolo segue il Designer tavolo della configurazione del wizard (riga
``# WIZARD-CONFIG`` del gioco), cioè le posizioni delle zone dell'analisi; le
zone senza posizione vanno sotto. Le carte sono le immagini di uno dei mazzi della
libreria ui/carte/ (``ui/mazzi_carte.py``), scelto con la combo «Mazzo»; se
un'immagine manca, o se si sceglie «Carte disegnate», la carta si disegna qui,
e così il dorso dei mazzi che non ne hanno uno.
"""
import copy
import html
import inspect
import math
import os
import sqlite3
import time
from collections import Counter
from datetime import datetime

from PyQt6.QtCore import QUrl, Qt, QRectF, QPointF, QTimer, QSize
from PyQt6.QtGui import (QDesktopServices, QPainter, QColor, QPen, QFont, QFontMetricsF, QFontMetrics, QPainterPath, QKeySequence,
                         QShortcut)
from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QSplitter, QTextBrowser,
    QSizePolicy, QComboBox, QSlider, QCheckBox, QSpinBox, QTreeWidget, QTreeWidgetItem,
    QMenu, QScrollArea, QFrame, QFormLayout, QGridLayout, QGroupBox, QApplication,
)

from core.catalogo_giochi import classe_del_gioco
from giochi.costanti import SEMI_ICON
from ui import mazzi_carte
from ui.casella_non_applicabili import CasellaNonApplicabili, mostra as mostra_na
from ui.icone import icona
from ui.palette import ACCENT, ACCENT_TEXT, ACCENT2, WARN, AMBER, MUTED, TEXT, BORDER, trasparente
from ui.gioco_automatico import Decisione
from ui.effetti_carte import Distribuzione, EffettiTavolo, Esplosione, Volo
from core.motori_bt import MOTORI, testo_valore
from core import db_partite, impostazioni
# le regole della partita e la disposizione del tavolo sono comuni alla versione web
from core.partita_mano import (Mossa, Partita, config_wizard, copia_isolata, effetto,      # noqa: F401
                               motivo_non_giocabile, pile, regola_a_pulsante,
                               regole_obbligate, regole_riempimento)
from core.tavolo_mano import (_A_CORNICE, _A_FILE, _A_GRIGLIA, _ALTO_CONTATORE, _CARTA_SINGOLA,   # noqa: F401
                              _IN_CERCHIO, _SINGOLE, DisposizioneTavolo, _intervallo_coperte,
                              coperte_della_zona)
from core.lingua import data_ora, testi, tr, trn

#: velocità del gioco automatico (1 lento … 5 veloce): (ms per posizione esplorata,
#: ms di pausa sulla mossa scelta, posizioni esplorate mostrate al massimo per mossa)
def _colore_alfa(colore: str, alfa: float) -> QColor:
    """QColor semitrasparente (palette.trasparente() dà rgba() per i fogli di stile)."""
    c = QColor(colore)
    c.setAlphaF(alfa)
    return c


_VELOCITA = {1: (450, 1600, 40), 2: (220, 1000, 80), 3: (90, 550, 150),
             4: (35, 260, 300), 5: (10, 90, 600)}


#: ms tra una mossa e l'altra quando «Finisci la partita» chiude la partita
PASSO_FINALE = 160


FELTRO = "#2f6b3a"
FELTRO_SCURO = "#245530"
ROSSO_CARTA = "#c8102e"
NERO_CARTA = "#1b1b1b"
DORSO = "#24508f"


# ---------------------------------------------------------------------------
# Gioco: classe, configurazione, costruzione
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Pile del gioco e effetto delle mosse
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Disegno delle carte
# ---------------------------------------------------------------------------

def _testo_valore(valore) -> str:
    v = str(valore)
    return {"1": "A"}.get(v, v)


#: mazzo in uso (libreria ui/carte/, vedi ui/mazzi_carte.py); None = carte disegnate qui
_mazzo = mazzi_carte.mazzo_scelto()

_immagini = {}      # (valore, seme) o "dorso" → QPixmap originale (None se manca il file)
_scalate = {}       # (chiave, larghezza) → QPixmap scalata


def mazzo_in_uso():
    """Il mazzo della libreria in uso, o None se si disegnano le carte."""
    return _mazzo


def imposta_mazzo(mazzo):
    """Cambia il mazzo in uso (None = carte disegnate) e svuota le immagini in memoria."""
    global _mazzo
    _mazzo = mazzo
    _immagini.clear()
    _scalate.clear()


def proporzione() -> float:
    """Altezza / larghezza delle carte del mazzo in uso."""
    return _mazzo.proporzione if _mazzo is not None else 1.45


def _immagine(chiave, percorso, larghezza: int):
    from PyQt6.QtGui import QPixmap
    if chiave not in _immagini:
        pm = QPixmap(percorso) if percorso and os.path.exists(percorso) else None
        _immagini[chiave] = pm if pm is not None and not pm.isNull() else None
    originale = _immagini[chiave]
    if originale is None:
        return None
    k = (chiave, larghezza)
    if k not in _scalate:
        if len(_scalate) > 400:          # la finestra ha cambiato misura: si ricomincia
            _scalate.clear()
        _scalate[k] = originale.scaledToWidth(larghezza, Qt.TransformationMode.SmoothTransformation)
    return _scalate[k]


def immagine_carta(carta, larghezza: int):
    """Immagine della carta del mazzo in uso alla larghezza data, o None se non c'è."""
    if _mazzo is None:
        return None
    chiave = (str(carta[0]), carta[1])
    return _immagine(chiave, _mazzo.file_carta(*chiave), larghezza)


def immagine_dorso(larghezza: int):
    """Immagine del dorso del mazzo in uso, o None se il mazzo non ne ha."""
    if _mazzo is None:
        return None
    return _immagine("dorso", _mazzo.file_dorso(), larghezza)


def disegna_indice_destra(p: QPainter, r: QRectF, carta, bordo: float):
    """Valore e seme dritti nell'angolo in alto a destra, per le carte di un ventaglio
    verso sinistra, grandi quanto l'indice stampato sulle carte (cifra alta 0,14 volte la
    larghezza, seme 0,10); bordo è la larghezza della striscia che resta in vista."""
    valore = _testo_valore(carta[0])
    w = r.width()
    scala = min(1.0, max(1.0, bordo - 2) / (w * 0.11))     # ventaglio stretto: più piccolo
    largo = w * (0.10 if len(valore) > 1 else 0.085) * scala
    centro = r.right() - w * 0.035 - w * 0.05 * scala
    p.save()
    colonna = QRectF(centro - w * 0.055 * scala, r.top() + w * 0.04, w * 0.11 * scala, w * 0.27 * scala)
    p.fillRect(colonna, QColor("#ffffff"))
    colore = QColor(ROSSO_CARTA if carta[1] in ("c", "q") else NERO_CARTA)
    f = QFont("DejaVu Sans")
    f.setPixelSize(100)
    for testo, sopra, largo_t, alto in ((valore, 0.05, largo, w * 0.14 * scala),
                                        (SEMI_ICON.get(carta[1], carta[1]), 0.21,
                                         w * 0.09 * scala, w * 0.10 * scala)):
        tracciato = QPainterPath()
        tracciato.addText(0, 0, f, testo)
        box = tracciato.boundingRect()
        p.save()
        p.translate(centro - largo_t / 2, r.top() + w * (0.04 + (sopra - 0.04) * scala))
        p.scale(largo_t / box.width(), alto / box.height())
        p.translate(-box.left(), -box.top())
        p.fillPath(tracciato, colore)
        p.restore()
    p.restore()


def disegna_carta(p: QPainter, r: QRectF, carta, coperta=False, evidenziata=None):
    """Una carta (valore, seme) nel rettangolo r; coperta = dorso. Usa le immagini
    del mazzo in uso (ui/carte/<mazzo>/), altrimenti disegna la carta.
    Un rettangolo più largo che alto è una carta coricata (trapunta)."""
    if r.width() > r.height():
        p.save()
        p.translate(r.center())
        p.rotate(90)
        disegna_carta(p, QRectF(-r.height() / 2, -r.width() / 2, r.height(), r.width()),
                      carta, coperta, evidenziata)
        p.restore()
        return
    raggio = r.width() * 0.08
    percorso = QPainterPath()
    percorso.addRoundedRect(r, raggio, raggio)
    larghezza = max(1, round(r.width()))
    img = immagine_dorso(larghezza) if coperta else immagine_carta(carta, larghezza)
    if img is not None:
        p.save()
        p.setClipPath(percorso)
        p.drawPixmap(r.topLeft(), img)
        p.restore()
    elif coperta:
        p.fillPath(percorso, QColor(DORSO))
        interno = r.adjusted(r.width() * 0.1, r.width() * 0.1, -r.width() * 0.1, -r.width() * 0.1)
        p.setPen(QPen(QColor("#9fb8e0"), 1))
        passo = max(4.0, r.width() / 7)
        p.save()
        p.setClipRect(interno)
        x = interno.left() - interno.height()
        while x < interno.right():
            p.drawLine(QPointF(x, interno.bottom()), QPointF(x + interno.height(), interno.top()))
            p.drawLine(QPointF(x, interno.top()), QPointF(x + interno.height(), interno.bottom()))
            x += passo
        p.restore()
        p.setPen(QPen(QColor("#dfe8f6"), 1))
        p.drawRoundedRect(interno, raggio / 2, raggio / 2)
    else:
        p.fillPath(percorso, QColor("#fbfbf7"))
        valore, seme = carta[0], carta[1]
        colore = QColor(ROSSO_CARTA if seme in ("c", "q") else NERO_CARTA)
        simbolo = SEMI_ICON.get(seme, seme)
        p.setPen(colore)
        f = QFont("DejaVu Sans")
        f.setBold(True)
        f.setPixelSize(max(9, int(r.width() * 0.26)))
        p.setFont(f)
        angolo = QRectF(r.left() + r.width() * 0.06, r.top() + r.height() * 0.03,
                        r.width() * 0.5, r.height() * 0.22)
        p.drawText(angolo, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, _testo_valore(valore))
        f.setPixelSize(max(8, int(r.width() * 0.22)))
        p.setFont(f)
        p.drawText(QRectF(angolo.left(), angolo.bottom() - r.height() * 0.03, angolo.width(),
                          angolo.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, simbolo)
        # angolo opposto, capovolto
        p.save()
        p.translate(r.center())
        p.rotate(180)
        p.translate(-r.center())
        f.setPixelSize(max(9, int(r.width() * 0.26)))
        p.setFont(f)
        p.drawText(angolo, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, _testo_valore(valore))
        p.restore()
        # centro: il seme grande, o la lettera della figura
        figura = str(valore) in ("J", "Q", "K", "JO")
        f.setPixelSize(max(12, int(r.width() * (0.42 if figura else 0.5))))
        p.setFont(f)
        centro = QRectF(r.left(), r.top() + r.height() * 0.22, r.width(), r.height() * 0.56)
        p.drawText(centro, Qt.AlignmentFlag.AlignCenter,
                   f"{valore}\n{simbolo}" if figura else simbolo)
    p.setPen(QPen(QColor(evidenziata) if evidenziata else QColor("#7d7d7d"),
                  3 if evidenziata else 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(r, raggio, raggio)


def disegna_posto_vuoto(p: QPainter, r: QRectF, testo="", evidenziato=None, angolo=0):
    """Il posto di una pila vuota; inclinato di `angolo` gradi, il testo resta diritto."""
    p.save()
    p.translate(r.center())
    p.rotate(angolo)
    p.translate(-r.center())
    raggio = r.width() * 0.08
    p.setPen(QPen(QColor(evidenziato) if evidenziato else QColor("#8fc79a"),
                  3 if evidenziato else 1.4, Qt.PenStyle.SolidLine if evidenziato else Qt.PenStyle.DashLine))
    p.setBrush(QColor(FELTRO_SCURO))
    p.drawRoundedRect(r, raggio, raggio)
    p.restore()
    if testo:
        f = QFont("DejaVu Sans")
        f.setPixelSize(max(10, int(min(r.width(), r.height()) * 0.4)))
        p.setFont(f)
        p.setPen(QColor("#8fc79a"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, testo)


# ---------------------------------------------------------------------------
# Carte di una pila (menu contestuale del tavolo)
# ---------------------------------------------------------------------------

class _CartePila(QWidget):
    """Le carte di una pila in fila, dalla prima posata (in fondo) all'ultima (in cima),
    a capo quando finisce la riga; le coperte si vedono col dorso."""

    def __init__(self, carte, coperte, parent=None):
        super().__init__(parent)
        self.carte, self.coperte = carte, _intervallo_coperte(coperte)
        self.cw = 56
        self.ch = int(self.cw * proporzione())
        self.setMinimumWidth(4 * (self.cw + 6) + 12)

    def _per_riga(self, larghezza) -> int:
        return max(1, int((larghezza - 12) // (self.cw + 6)))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        righe = -(-len(self.carte) // self._per_riga(w))
        return 12 + righe * (self.ch + 22)

    def resizeEvent(self, _):
        self.setMinimumHeight(self.heightForWidth(self.width()))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(FELTRO))
        f = QFont("DejaVu Sans")
        f.setPixelSize(10)
        p.setFont(f)
        n = self._per_riga(self.width())
        for i, c in enumerate(self.carte):
            x = 6 + (i % n) * (self.cw + 6)
            y = 6 + (i // n) * (self.ch + 22)
            disegna_carta(p, QRectF(x, y, self.cw, self.ch), c, coperta=i in self.coperte)
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(x, y + self.ch + 2, self.cw, 16), Qt.AlignmentFlag.AlignCenter, str(i + 1))


# ---------------------------------------------------------------------------
# Tavolo
# ---------------------------------------------------------------------------

class Tavolo(DisposizioneTavolo, QWidget):
    """Il tavolo verde: disegna le pile e gestisce clic, doppio clic e trascinamento."""

    Rett, Punto = QRectF, QPointF

    def proporzione(self) -> float:
        return proporzione()

    def __init__(self, finestra):
        super().__init__(finestra)
        self.f = finestra
        self.setMinimumSize(640, 440)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._carte = []          # [(QRectF, chiave, indice, coperta)] in ordine di disegno
        self._posti = {}          # chiave → QRectF del posto (anche vuoto)
        self._trascina = None     # (chiave, indice, carte, scarto QPointF)
        self._premuto = None      # (QPointF, chiave, indice)
        self._mouse = QPointF()
        self.evidenzia = {}       # chiave → colore (pile da evidenziare)
        self.evidenzia_carte = set()   # (chiave, indice)
        #: le cornici lampeggiano finché `evidenzia` è questo stesso dizionario (il
        #: suggerimento): chi evidenzia altro ne mette uno nuovo e il lampeggio finisce
        self.lampeggia = None
        self._timer_lampeggio = QTimer(self)
        self._timer_lampeggio.setInterval(100)
        self._timer_lampeggio.timeout.connect(self.update)
        self.cw = self.ch = 60
        self.effetti = EffettiTavolo(self)  # esplosioni e voli delle carte (ui/effetti_carte.py)
        self.rett_lasciate = {}   # (chiave, indice) → dove sono state lasciate le carte trascinate

    # ── disposizione ──────────────────────────────────────────────────

    # ── disegno ───────────────────────────────────────────────────────
    def paintEvent(self, _):
        self._contatore = {}
        self._calcola()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(FELTRO))
        f = QFont("DejaVu Sans")
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor("#cfe8d3"))
        for punto, testo in self._etichette:
            p.drawText(punto, testo)
        f_seme = QFont("DejaVu Sans")
        f_seme.setPixelSize(max(14, int(self.cw * 0.6)))
        p.setFont(f_seme)
        for r, seme in self._semi_righe:
            if seme not in SEMI_ICON:       # il valore di una colonna (Sofia)
                f.setPixelSize(16)
                p.setFont(f)
                p.setPen(QColor("#cfe8d3"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, seme)
                f.setPixelSize(11)
                p.setFont(f_seme)
                continue
            p.setPen(QColor(ROSSO_CARTA if seme in ("c", "q") else TEXT))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, SEMI_ICON.get(seme, seme))
        p.setFont(f)
        tipi = {z["nome"]: z["tipo"] for z in self.f.zone}
        nascoste_effetti = self.effetti.nascoste()
        # pile di cui gli effetti nascondono tutte le carte visibili: si vede il posto vuoto
        senza_carte = {k for k, _ in nascoste_effetti} - {
            k for _, k, i, _ in self._carte if (k, i) not in nascoste_effetti}
        for k, r in self._posti.items():
            vuoto = not self.f.pile.get(k) or k in senza_carte
            if vuoto and tipi.get(k[0]) in _A_FILE:
                continue
            if vuoto or (self._trascina and self._trascina[0] == k and self._trascina[1] == 0):
                disegna_posto_vuoto(p, r, self._testo_posto(k), self.evidenzia.get(k), self._angoli.get(k, 0))
        nascoste = set()
        if self._trascina:
            chiave, indice = self._trascina[0], self._trascina[1]
            nascoste = {(chiave, i) for i in range(indice, indice + len(self._trascina[2]))}
        nascoste |= nascoste_effetti
        if self._trascina and self._trascina[1] > 0:
            # nelle pile di cui si disegna solo la cima, sotto la carta trascinata si vede
            # subito quella che resta, coperta o scoperta
            k, sotto = self._trascina[0], self._trascina[1] - 1
            disegnate = any(kk == k and i == sotto for _, kk, i, _ in self._carte)
            if not disegnate and k in self._posti and sotto < len(self.f.pile.get(k, [])):
                self._inclina(p, self._posti[k], k)
                disegna_carta(p, self._posti[k], self.f.pile[k][sotto],
                              sotto in self._coperte_pile.get(k, ()), None)
                p.restore()
        tutte_le_pile = impostazioni.conta_carte()
        for r, k, i, coperta in self._carte:
            if (k, i) in nascoste:
                continue
            carta = self.f.pile[k][i]
            self._inclina(p, r, (k, i) if k in self._stese else k)
            disegna_carta(p, r, carta, coperta)
            if (k, i) in self._indici_destra:
                disegna_indice_destra(p, r, carta, self._indici_destra[(k, i)])
            p.restore()
            n = len(self.f.pile[k])
            # il numero di carte sull'ultima carta della pila: sempre sulle pile di cui si
            # vede solo la cima, su tutte con l'opzione «Numero di carte su tutte le pile»
            if i == n - 1 and self._con_numero(k, tutte_le_pile):
                self._numero(p, r, self._testo_numero(k))
        for k, segno in self.f.segni_pile().items():
            if k in self._posti:
                self._segno(p, self._posti[k], segno)
        self._disegna_pulsante(p)
        for nome, r in self._contatore.items():
            dati = self._valore_contatore(nome)
            p.setBrush(QColor(FELTRO_SCURO))
            p.setPen(QPen(QColor("#8fc79a"), 1))
            p.drawRoundedRect(r, 6, 6)
            f.setBold(True)
            # il numero segue il riquadro, in altezza e in larghezza
            f.setPixelSize(max(8, int(r.height() * 0.6)))
            largo = QFontMetricsF(f).horizontalAdvance(str(dati))
            if largo > r.width() - 8:
                f.setPixelSize(max(8, int(f.pixelSize() * (r.width() - 8) / largo)))
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(dati))
            f.setBold(False)
        self._disegna_evidenze(p, nascoste)
        self.effetti.disegna(p)
        if self._trascina:
            chiave, indice, carte, scarto = self._trascina
            x, y = self._mouse.x() - scarto.x(), self._mouse.y() - scarto.y()
            for j, c in enumerate(carte):
                disegna_carta(p, QRectF(x, y + j * self.ch * 0.24, self.cw, self.ch), c)
        if self.f._striscia:
            self._disegna_striscia(p, *self.f._striscia)
        p.end()

    def _inclina(self, p, r, chiave):
        """Salva il pittore e, per una pila inclinata, lo ruota attorno al centro di r;
        dopo il disegno va chiamato p.restore()."""
        p.save()
        angolo = self._angoli.get(chiave)
        if angolo:
            p.translate(r.center())
            p.rotate(angolo)
            p.translate(-r.center())

    def _disegna_evidenze(self, p, nascoste):
        """Cornici, sopra tutte le carte, attorno alle carte da muovere (un riquadro
        per pila) e a dove vanno; il suggerimento lampeggia."""
        lampo = self.lampeggia is not None and self.lampeggia is self.evidenzia \
            and bool(self.evidenzia or self.evidenzia_carte)
        if lampo != self._timer_lampeggio.isActive():
            self._timer_lampeggio.start() if lampo else self._timer_lampeggio.stop()
        acceso = not lampo or int(time.monotonic() / 0.6) % 2 == 0
        gruppi, cime = {}, {}
        for r, k, i, _ in self._carte:
            if (k, i) in nascoste:
                continue
            cime[k] = r
            if (k, i) in self.evidenzia_carte:
                gruppi[k] = gruppi[k].united(r) if k in gruppi else QRectF(r)
        cornici = [(r, AMBER) for r in gruppi.values()]
        cornici += [(cime.get(k) or self._posti.get(k), colore) for k, colore in self.evidenzia.items()
                    if k not in gruppi]
        for r, colore in cornici:
            if r is None:
                continue
            raggio = self.cw * 0.09
            fuori = r.adjusted(-2, -2, 2, 2)
            tinta = QColor(colore)
            tinta.setAlpha(255 if acceso else 110)          # lampeggio: piena, poi tenue
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 90), 5))          # stacca dal feltro
            p.drawRoundedRect(fuori, raggio, raggio)
            p.setPen(QPen(tinta, 3.5))
            p.drawRoundedRect(fuori, raggio, raggio)

    def _disegna_striscia(self, p, testo, colore, esplorazione):
        """Durante il gioco automatico: velo sul tavolo mentre si esplora (posizioni
        ipotetiche, non ancora giocate) e una striscia in basso con cosa succede."""
        if esplorazione:
            p.fillRect(self.rect(), _colore_alfa(colore, 0.10))
            p.setPen(QPen(QColor(colore), 3, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.rect().adjusted(2, 2, -3, -3))
        f = QFont("DejaVu Sans")
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        alto = 34
        r = QRectF(12, self.height() - alto - 10, self.width() - 24, alto)
        p.setPen(QPen(QColor(colore), 2))
        p.setBrush(_colore_alfa(FELTRO_SCURO, 0.92))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor(colore))
        p.drawText(r.adjusted(12, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter, testo)

    def _disegna_pulsante(self, p):
        """Pulsanti del tavolo (ridistribuisci, rimescola): accesi quando la mossa si
        può fare, con quanti rimescolamenti restano."""
        self._pulsanti = []
        for info in self.f.pulsanti_tavolo():
            r = self._rettangolo_pulsante(info)
            self._pulsanti.append((r, info))
            attivo, testo, rimasti = info["attivo"], info["testo"], info["rimasti"]
            p.setPen(QPen(QColor(ACCENT if attivo else MUTED), 2))
            p.setBrush(QColor(ACCENT) if attivo else QColor(FELTRO_SCURO))
            p.drawRoundedRect(r, 8, 8)
            f = QFont("DejaVu Sans")
            f.setPixelSize(13)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(TEXT if attivo else MUTED))
            if rimasti is None:
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, testo)
                continue
            p.drawText(r.adjusted(0, 4, 0, -r.height() / 2), Qt.AlignmentFlag.AlignCenter, testo)
            f.setPixelSize(11)
            f.setBold(False)
            p.setFont(f)
            p.drawText(r.adjusted(0, r.height() / 2, 0, -4), Qt.AlignmentFlag.AlignCenter,
                       tr("nessun rimescolamento rimasto") if rimasti == 0
                       else trn("{n} rimescolamento rimasto", "{n} rimescolamenti rimasti", rimasti))

    def _numero(self, p, r, n):
        f = QFont("DejaVu Sans")
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        largo = max(20, QFontMetrics(f).horizontalAdvance(str(n)) + 8)
        badge = QRectF(r.right() + 2 - largo, r.bottom() - 14, largo, 15)
        p.setBrush(QColor(0, 0, 0, 150))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(badge, 4, 4)
        p.setPen(QColor("#ffffff"))
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(n))

    def _segno(self, p, r, segno):
        """Un bollo nell'angolo in alto a destra della pila (``Partita.segni_pile``)."""
        lato = max(15, self.cw * 0.26)
        bollo = QRectF(r.right() + 3 - lato, r.top() - 3, lato, lato)
        p.setBrush(QColor(ACCENT2 if segno == "✓" else AMBER))
        p.setPen(QPen(QColor(FELTRO_SCURO), 1.5))
        p.drawEllipse(bollo)
        f = QFont("DejaVu Sans")
        f.setPixelSize(int(lato * 0.72))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(FELTRO_SCURO))
        p.drawText(bollo, Qt.AlignmentFlag.AlignCenter, segno)

    # ── mouse ─────────────────────────────────────────────────────────
    def _carta_in(self, punto):
        """(chiave, indice, coperta) della carta più in alto sotto il punto."""
        for r, k, i, coperta in reversed(self._carte):
            if r.contains(punto):
                return k, i, coperta
        return None

    def _pila_in(self, punto):
        """Pila sotto il punto (carte o posto); se nessuna, la più vicina entro una carta."""
        c = self._carta_in(punto)
        if c:
            return c[0]
        for k, r in self._posti.items():
            if r.contains(punto):
                return k
        migliore, distanza = None, self.cw * 1.2
        for r, k, _, _ in self._carte:
            d = math.hypot(r.center().x() - punto.x(), r.center().y() - punto.y())
            if d < distanza:
                migliore, distanza = k, d
        return migliore

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.effetti.distribuendo():         # un clic salta la distribuzione
            self.effetti.finisci_voli()
            self._premuto = None
            self.update()
            return
        punto = e.position()
        for r, info in getattr(self, "_pulsanti", []):
            if r.contains(punto):
                self._premuto = None
                self.f.clic_pulsante(info)
                return
        c = self._carta_in(punto)
        if c:
            self._premuto = (punto, c[0], c[1], c[2])
        else:
            k = self._pila_in(punto)
            self._premuto = (punto, k, None, False) if k else None

    def mouseMoveEvent(self, e):
        self._mouse = e.position()
        if self._premuto and not self._trascina:
            punto, k, i, coperta = self._premuto
            if i is not None and (not coperta or self.f.tallone_prendibile(k)) and (punto - e.position()).manhattanLength() > 6:
                carte = self.f.pile[k][i:i + 1] if self.f.carta_sola(k) else self.f.pile[k][i:]
                r = next(r for r, kk, ii, _ in self._carte if kk == k and ii == i)
                self._trascina = (k, i, carte, punto - r.topLeft())
        if self._trascina:
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self._trascina:
            k, i, carte, scarto = self._trascina
            self._trascina = None
            dest = self._pila_in(e.position())
            # le carte che spariscono esplodono dove sono state lasciate
            x, y = e.position().x() - scarto.x(), e.position().y() - scarto.y()
            self.rett_lasciate = {(k, i + j): QRectF(x, y + j * self.ch * 0.24, self.cw, self.ch)
                                  for j in range(len(carte))}
            try:
                self.f.lascia(k, i, dest)
            finally:
                self.rett_lasciate = {}
        elif self._premuto:
            _, k, i, _ = self._premuto
            self.f.clic(k, i)
        self._premuto = None
        self.update()

    def contextMenuEvent(self, e):
        """Clic destro sul tavolo: comandi della partita e, su una pila, «Mostra le
        carte…»."""
        self.f.menu_tavolo(self._pila_in(QPointF(e.pos()))).exec(e.globalPos())

    def mouseDoubleClickEvent(self, e):
        c = self._carta_in(e.position())
        if c and not c[2]:
            self.f.doppio_clic(c[0], c[1])
        self._premuto = None


# ---------------------------------------------------------------------------
# Finestra
# ---------------------------------------------------------------------------

class RigaStato(QLabel):
    """Riga di stato della finestra (due righe di testo): l'altezza è fissa e il testo
    non allarga la finestra; un messaggio più lungo è tagliato e si legge intero nel
    suggerimento (tooltip)."""

    RIGHE = 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._aggiorna_altezza()

    def _aggiorna_altezza(self):
        # i messaggi usano 13 px con 4 px di margine (vedi setStyleSheet dei chiamanti)
        f = QFont(self.font())
        f.setPixelSize(13)
        self.setFixedHeight(QFontMetrics(f).lineSpacing() * self.RIGHE + 2 * 4 + 2)

    def setText(self, testo):
        # un messaggio qualunque torna a sinistra, come le righe normali
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        super().setText(testo)
        self.setToolTip(testo if testo else "")

    def evidenzia(self, testo, colore, nota=""):
        """Messaggio importante (la vittoria, la sconfitta): in mezzo alla riga, grande, in
        grassetto, su una fascia del colore dato. `nota`: una spiegazione più piccola sotto."""
        grande, spazio = 20, 2
        if nota:
            testo = (f"{html.escape(testo)}<br><span style='font-size: 12px; font-weight: normal;'>"
                     f"{html.escape(nota)}</span>")
            grande, spazio = 17, 0              # due righe nell'altezza fissa
        self.setText(testo)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(f"color: {colore}; font-size: {grande}px; font-weight: bold; padding: {spazio}px;"
                           f" background: {trasparente(colore, 0.18)};"
                           f" border: 2px solid {colore}; border-radius: 6px;")

    def minimumSizeHint(self):
        return QSize(0, self.height())

    def sizeHint(self):
        return QSize(0, self.height())


#: i nomi di zona più comuni nelle regole, da tradurre quando si descrive una mossa
_NOMI_ZONE = testi(("tallone", "pozzo", "scarti", "scarto", "basi", "colonne", "riserva", "celle", "pile", "mazzetti",
                    "ventagli", "righe", "griglia", "piramide", "fila", "tavolo", "cerchio", "croce"))


def _pulsante(testo: str, comando: str, tasto: str = "", aiuto: str = "", icona_nome: str = "") -> QPushButton:
    """
    Pulsante compatto della colonna dei comandi. Il nome per esteso e il tasto rapido stanno
    nella prima riga del suggerimento e nelle proprietà «comando» e «tasto», che il log delle
    operazioni usa al posto del testo abbreviato.
    """
    b = QPushButton()
    b.setText(testo)
    if icona_nome:
        b.setIcon(icona(icona_nome))
    b.setProperty("comando", comando)
    if tasto:
        b.setProperty("tasto", tasto)
    prima = f"{comando}  ({tasto})" if tasto else comando
    b.setToolTip(f"{prima}\n{aiuto}" if aiuto else prima)
    b.setMinimumWidth(30)
    b.setFixedHeight(30)
    if not any(c.isalpha() for c in testo):     # solo simbolo o icona: poco margine, segno grande
        b.setStyleSheet("padding-left: 2px; padding-right: 2px; font-size: 16px;")
    else:                                       # nella colonna stretta il testo non si taglia
        b.setStyleSheet("padding-left: 4px; padding-right: 4px;")
    return b


class Sezione(QWidget):
    """Riquadro richiudibile: un'intestazione da premere e, sotto, il contenuto. Con `chiave`
    (un'impostazione) aperto o chiuso si ricorda; senza, parte sempre chiuso. `accanto`: pulsanti a destra dell'intestazione,
    che si premono anche a riquadro chiuso."""

    def __init__(self, titolo: str, contenuto, chiave: str = "", accanto=(), parent=None):
        super().__init__(parent)
        self._titolo, self._chiave, self._dettaglio = titolo, chiave, ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self._testa = QPushButton()
        self._testa.setProperty("comando", titolo)
        self._testa.setAutoDefault(False)
        self._testa.setStyleSheet("text-align: left; padding-left: 8px;")
        self._testa.clicked.connect(self._cambia)
        self._testa.setFixedHeight(30)
        riga = QHBoxLayout()
        riga.setSpacing(4)
        riga.addWidget(self._testa, 1)
        for b in accanto:
            riga.addWidget(b)
        lay.addLayout(riga)
        self._corpo = QGroupBox()
        self._corpo.setStyleSheet("QGroupBox { margin-top: 0; padding-top: 4px; }")
        self._corpo.setLayout(contenuto)
        lay.addWidget(self._corpo)
        self.ripristina()

    def imposta_dettaglio(self, testo: str):
        """Testo scritto accanto al titolo quando il riquadro è chiuso."""
        self._dettaglio = testo
        self._mostra()

    def apri_per_ora(self):
        """Apre il riquadro senza cambiare lo stato di partenza."""
        self.aperta = True
        self._mostra()

    def ripristina(self):
        """Torna com'era in partenza: secondo la preferenza salvata, o chiuso."""
        self.aperta = bool(self._chiave and impostazioni.valore(self._chiave))
        self._mostra()

    def _cambia(self):
        self.aperta = not self.aperta
        if self._chiave:
            impostazioni.imposta(self._chiave, self.aperta)
        self._mostra()

    def _mostra(self):
        coda = f"   ({self._dettaglio})" if self._dettaglio and not self.aperta else ""
        self._testa.setText(f"{'▾' if self.aperta else '▸'}  {self._titolo}{coda}")
        self._corpo.setVisible(self.aperta)


class FinestraGioca(Partita, QDialog):
    """Partita giocata a mano, con le mosse controllate dalle regole del gioco."""

    def __init__(self, modulo, parent=None):
        super().__init__(parent)
        info = getattr(modulo, "GIOCO_INFO", {})
        self._prepara(modulo)
        self._timer_automatiche = QTimer(self)
        self._timer_automatiche.setSingleShot(True)
        self._timer_automatiche.timeout.connect(self._fine_attesa)
        self._timer_auto = QTimer(self)
        self._timer_auto.setSingleShot(True)
        self.setWindowTitle(tr("Gioca una partita — {nome}", nome=self.nome))
        self.resize(1200, 780)
        lay = QVBoxLayout(self)
        # colonna a destra del tavolo: un riquadro con i pulsanti su due righe e i contatori,
        # poi il gioco automatico e le opzioni, richiudibili
        barra = QVBoxLayout()
        barra.setSpacing(4)

        def comando(testo, nome, azione, tasto, aiuto, icona_nome="", scorciatoia=None):
            b = _pulsante(testo, nome, tasto, aiuto, icona_nome)
            b.clicked.connect(azione)
            QShortcut(QKeySequence(scorciatoia or tasto), self, activated=azione)
            return b

        btn_nuova = comando(tr("＋ Nuova"), tr("Nuova partita"), self.nuova, tr("Ctrl+N"),
                            tr("Mescola un mazzo nuovo"))
        btn_rigioca = comando("", tr("Rigioca questo mazzo"), self.rigioca, tr("Ctrl+R"),
                              tr("Ricomincia con lo stesso mazzo"), "rigioca")
        btn_salva = comando("", tr("Salva partita"), self.salva_partita, tr("Ctrl+S"),
                            tr("Salva nel database partite il mazzo di questa partita (l'ordine di tutte le carte) "
                               "e i suoi parametri, per rigiocarla quando vuoi"), "salva")
        btn_salvate = comando("", tr("Partite salvate…"), self.apri_partite_salvate, tr("Ctrl+O"),
                              tr("Le partite di questo gioco salvate nel database: scegline una da rigiocare"),
                              "apri")
        btn_suggerisci = comando(tr("Suggerisci"), tr("Suggerisci"), self.suggerisci, "H",
                                 tr("Evidenzia la mossa che farebbe il gioco automatico"))
        self._btn_annulla = comando(tr("↶ Annulla"), tr("Annulla mossa"), self.annulla, tr("Ctrl+Z"),
                                    tr("Torna indietro di una mossa"))
        # Partita già vinta (niente di nascosto, l'ultima strada è sicura): le mosse che
        # restano le fa il pulsante, in fretta
        self._btn_finisci = comando("⏩", tr("Finisci la partita"), self.finisci_partita, "F",
                                    tr("Si accende quando la partita è vinta (le mosse che restano "
                                       "portano alla vittoria, e le fa tutte) o quando da un po' non "
                                       "si progredisce (controlla se è persa e, se sì, la chiude)"))
        # acceso si deve notare: è il momento in cui la partita si può chiudere
        self._btn_finisci.setStyleSheet(
            f"QPushButton {{ {self._btn_finisci.styleSheet()} }} "
            f"QPushButton:enabled {{ background: {ACCENT2}; color: {ACCENT_TEXT}; "
            f"border: 2px solid {TEXT}; }}")
        self._btn_finisci.setEnabled(False)
        self._timer_finale = QTimer(self)
        self._timer_finale.setSingleShot(True)
        self._timer_finale.timeout.connect(self._passo_finale)
        self._btn_auto = comando(tr("▶ Avvia"), tr("Gioca automaticamente"), self.gioca_automaticamente, "A",
                                 tr("Il gioco finisce la partita da solo, una mossa alla volta, "
                                    "scegliendo come nella simulazione"))
        # mentre il gioco gioca, «Ferma» prende il posto di «Avvia»
        self._btn_ferma = _pulsante(tr("■ Ferma"), tr("Ferma il gioco automatico"),
                                    aiuto=tr("Si continua a mano  (A)"))
        self._btn_ferma.clicked.connect(self.gioca_automaticamente)
        self._btn_ferma.hide()
        for b in (self._btn_auto, self._btn_ferma):
            b.setFixedWidth(84)
            b.setAutoDefault(False)
        # le spiegazioni (regole e comandi) in una finestra a parte
        btn_aiuto = comando(tr("Aiuto (F1)"), tr("Aiuto: come si gioca"), self.mostra_aiuto, "F1",
                            tr("Le regole del gioco e i comandi della partita"))
        btn_aiuto.setStyleSheet(f"background: {trasparente(ACCENT, 0.35)}; border: 1px solid {ACCENT}; "
                                f"font-weight: bold; padding-left: 4px; padding-right: 4px;")
        prima = QHBoxLayout()
        prima.setSpacing(4)
        for b, peso in ((btn_nuova, 3), (btn_rigioca, 1), (btn_salva, 1), (btn_salvate, 1),
                        (btn_aiuto, 3)):
            prima.addWidget(b, peso)
        barra.addLayout(prima)
        # Mosse che cambiano molte pile insieme (Mescola di Crescent, ridistribuzioni):
        # non hanno una carta da trascinare, si fanno con questo pulsante.
        self._btn_tavolo = QPushButton()
        self._btn_tavolo.clicked.connect(self.mossa_tavolo)
        QShortcut(QKeySequence("M"), self, activated=self.mossa_tavolo)
        self._btn_tavolo.hide()
        barra.addWidget(self._btn_tavolo)
        # seconda riga: i comandi a mano (spenti mentre il gioco gioca da solo)
        # i controlli del gioco automatico, come in un debugger, stanno nel suo riquadro
        self._riga_mano, self._riga_auto = QWidget(), QWidget()
        mano, riga = QHBoxLayout(self._riga_mano), QHBoxLayout(self._riga_auto)
        for l in (mano, riga):
            l.setContentsMargins(0, 0, 0, 0)
            l.setSpacing(4)
        for b, peso in ((btn_suggerisci, 3), (self._btn_annulla, 3), (self._btn_finisci, 1)):
            mano.addWidget(b, peso)
        self._btn_pausa = _pulsante("⏸", tr("Pausa o riprendi"), "P")
        self._btn_indietro = _pulsante("⏮", tr("Indietro"), "←",
                                       tr("Torna alla decisione precedente, con le mosse possibili, "
                                          "quella scelta dal gioco e quella giocata"))
        self._btn_avanti = _pulsante("⏭", tr("Avanti"), "→",
                                     tr("Fa la mossa selezionata nella lista e si ferma alla "
                                        "decisione successiva"))
        for b, azione, tasto in ((self._btn_pausa, self.pausa, "P"),
                                 (self._btn_indietro, self.indietro, "Left"),
                                 (self._btn_avanti, self.avanti, "Right")):
            b.clicked.connect(azione)
            QShortcut(QKeySequence(tasto), self, activated=azione)
            riga.addWidget(b)
        self._riga_auto.hide()
        barra.addWidget(self._riga_mano)
        self._lbl_contatori = QLabel()
        self._lbl_contatori.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_contatori.setWordWrap(True)
        barra.addWidget(self._lbl_contatori)
        riga_mazzo = QFormLayout()
        self._combo_mazzo = QComboBox()
        self._combo_mazzo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._combo_mazzo.setToolTip(tr("Le immagini delle carte (libreria ui/carte/); "
                                        "la scelta resta per le prossime partite"))
        attuale = mazzo_in_uso()
        for m in mazzi_carte.elenco_mazzi():
            self._combo_mazzo.addItem(m.nome, m.id)
            self._combo_mazzo.setItemData(self._combo_mazzo.count() - 1,
                                          f"{m.autore} — {m.licenza}\n{m.fonte}",
                                          Qt.ItemDataRole.ToolTipRole)
        self._combo_mazzo.addItem(tr("Carte disegnate"), "")
        i = self._combo_mazzo.findData(attuale.id if attuale else "")
        self._combo_mazzo.setCurrentIndex(max(0, i))
        self._combo_mazzo.currentIndexChanged.connect(self._cambia_mazzo)
        riga_mazzo.addRow(tr("Mazzo:"), self._combo_mazzo)
        # Giochi con il parametro «Tipo mazzo»: si sceglie con quante carte giocare
        self._combo_carte = None
        param_mazzo = next((p for p in getattr(modulo, "GIOCO_INFO", {}).get("input", [])
                            if p.get("chiave") == "mazzo"), None)
        if param_mazzo:
            self._combo_carte = QComboBox()
            for scelta in param_mazzo.get("opzioni", ["40 carte", "52 carte"]):
                self._combo_carte.addItem(tr(scelta), scelta)
            self._combo_carte.setCurrentIndex(self._combo_carte.findData(param_mazzo.get("default", "52 carte")))
            self._combo_carte.setToolTip(tr("Con quale mazzo giocare: cambia dalla prossima partita "
                                            "(la partita ricomincia subito)"))
            self._combo_carte.currentIndexChanged.connect(self.nuova)
            riga_mazzo.addRow(tr("Carte:"), self._combo_carte)

        # Giochi con il pozzo che si ribalta: quante volte si può ribaltare
        self._sp_ribalta = None
        par_giri = next((p for p in getattr(modulo, "GIOCO_INFO", {}).get("input", [])
                         if p.get("chiave") == "n_round"), None)
        if par_giri and "n_round" in inspect.signature(classe_del_gioco(modulo).__init__).parameters:
            self._sp_ribalta = QSpinBox()
            self._sp_ribalta.setRange(int(par_giri.get("min", 0)), int(par_giri.get("max", 999999)))
            self._sp_ribalta.setValue(int(par_giri.get("default", 1)))
            self._sp_ribalta.setToolTip(tr("Quante volte si può ribaltare il pozzo (parametro «{parametro}»): vale "
                                           "dalla prossima partita, che ricomincia subito",
                                           parametro=tr(par_giri.get("etichetta", "n_round"))))
            self._sp_ribalta.valueChanged.connect(self.nuova)
            riga_mazzo.addRow(tr("Ribaltamenti:"), self._sp_ribalta)

        # «Con rimescolamento»: il pozzo ribaltato nel tallone si mescola
        self._chk_rimescola = None
        par_rim = next((p for p in getattr(modulo, "GIOCO_INFO", {}).get("input", [])
                        if p.get("chiave") == "rimescola"), None)
        if par_rim and "rimescola" in inspect.signature(classe_del_gioco(modulo).__init__).parameters:
            self._chk_rimescola = QCheckBox(tr(par_rim.get("etichetta", "Con rimescolamento")))
            self._chk_rimescola.setChecked(bool(par_rim.get("default")))
            self._chk_rimescola.setToolTip(tr("Il pozzo si mescola quando torna tallone: vale dalla "
                                              "prossima partita, che ricomincia subito"))
            self._chk_rimescola.toggled.connect(self.nuova)
            riga_mazzo.addRow("", self._chk_rimescola)

        # I vuoti da riempire per regola: da soli o a mano
        self._chk_riempi = None
        if regole_riempimento(self.config):
            self._chk_riempi = QCheckBox(tr("Auto: riempi i vuoti"))
            self._chk_riempi.setChecked(bool(impostazioni.valore("riempi_vuoti")))
            self._chk_riempi.setToolTip(
                tr("I posti vuoti che per regola vanno riempiti subito (dal tallone, dal pozzo o "
                   "dalla riserva, nell'ordine delle regole) si riempiono da soli. Se la regola "
                   "lascia scegliere la carta, la scelta resta a te"))
            self._chk_riempi.toggled.connect(self._cambia_riempi)
            riga_mazzo.addRow("", self._chk_riempi)

        # Le mosse obbligate senza scelta (precaricare le riserve, dare a turno): da sole o a mano
        self._chk_obbligate = None
        if regole_obbligate(self.config):
            self._chk_obbligate = QCheckBox(tr("Auto: mosse obbligate"))
            self._chk_obbligate.setChecked(bool(impostazioni.valore("mosse_obbligate")))
            self._chk_obbligate.setToolTip(
                tr("Le mosse che le regole impongono e che non lasciano scelta si fanno da sole, "
                   "velocemente: le carte del tallone divise nelle riserve (La Chatelaine), la "
                   "carta data a turno, gli Assi o i Re da scartare. Quando c'è da scegliere, "
                   "la mossa resta a te"))
            self._chk_obbligate.toggled.connect(self._cambia_obbligate)
            riga_mazzo.addRow("", self._chk_obbligate)

        # Gioco automatico: velocità, esplorazione del look-ahead, livello
        self._sl_velocita = QSlider(Qt.Orientation.Horizontal)
        self._sl_velocita.setRange(1, 5)
        self._sl_velocita.setValue(3)
        self._sl_velocita.setFixedWidth(90)
        self._sl_velocita.setToolTip(tr("Velocità del gioco automatico (si può cambiare mentre gioca)"))
        self._chk_passo = QCheckBox(tr("Passo passo"))
        self._chk_passo.setToolTip(
            tr("Il gioco automatico si ferma prima di ogni mossa e mostra le mosse possibili, "
               "quella che sceglierebbe e la sua valutazione: puoi farne un'altra e vedere dove "
               "porta. Anche durante il gioco: P mette in pausa, ← torna indietro, → avanza"))
        self._chk_esplora = QCheckBox(tr("Esplorazione"))
        self._chk_esplora.setChecked(True)
        self._chk_esplora.setToolTip(tr("Prima di ogni mossa fa vedere le posizioni che il look-ahead "
                                        "prova (con il loro punteggio) e l'albero delle mosse esplorate"))
        self._sp_lookahead = QSpinBox()
        lk = next((p for p in info.get("input", []) if p.get("chiave") == "lookahead_max"), {})
        self._sp_lookahead.setRange(int(lk.get("min", 1)), int(lk.get("max", 8)))
        self._sp_lookahead.setValue(int(lk.get("default", 2)))
        self._sp_lookahead.setToolTip(tr("Numero mosse in avanti guardate dal gioco automatico "
                                         "(si può cambiare anche mentre gioca o in pausa)"))
        self._sp_lookahead.valueChanged.connect(self._cambia_ricerca)
        # motore di ricerca (core/motori_bt.py), cambiabile al volo
        self._cb_motore = QComboBox()
        self._cb_motore.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for m in MOTORI.values():
            self._cb_motore.addItem(tr(m.nome), m.id)
            self._cb_motore.setItemData(self._cb_motore.count() - 1, tr(m.breve),
                                        Qt.ItemDataRole.ToolTipRole)
        self._cb_motore.setToolTip(tr("Il motore con cui il gioco automatico sceglie le mosse; "
                                      "«Motore BT standard» è quello di partenza di ogni gioco. Si può "
                                      "cambiare anche mentre gioca o in pausa"))
        self._cb_motore.currentIndexChanged.connect(self._cambia_ricerca)
        griglia = QGridLayout()
        griglia.setVerticalSpacing(4)
        griglia.setColumnStretch(1, 1)
        lbl_lookahead, lbl_motore = QLabel(tr("Look-ahead:")), QLabel(tr("Motore:"))
        griglia.addWidget(self._riga_auto, 0, 0, 1, 3)
        griglia.addWidget(QLabel(tr("Velocità:")), 1, 0)
        griglia.addWidget(self._sl_velocita, 1, 1)
        griglia.addWidget(self._chk_passo, 1, 2)
        griglia.addWidget(lbl_lookahead, 2, 0)
        griglia.addWidget(self._sp_lookahead, 2, 1)
        griglia.addWidget(self._chk_esplora, 2, 2)
        griglia.addWidget(lbl_motore, 3, 0)
        griglia.addWidget(self._cb_motore, 3, 1, 1, 2)
        for w in (lbl_lookahead, self._sp_lookahead, self._chk_esplora, lbl_motore, self._cb_motore):
            w.setVisible(self._con_lookahead)
        gruppo_partita = QGroupBox(tr("Partita", contesto="gruppo di comandi"))
        gruppo_partita.setLayout(barra)
        self._sez_opzioni = Sezione(tr("Opzioni"), riga_mazzo, "partita_opzioni_aperte")
        self._sez_auto = Sezione(tr("Gioco automatico"), griglia,
                                 accanto=(self._btn_auto, self._btn_ferma))
        self._auto_in_vista = False
        self._mostra_mazzo_scelto()

        divisore = QSplitter(Qt.Orientation.Horizontal)
        self.tavolo = Tavolo(self)
        divisore.addWidget(self.tavolo)
        colonna = QWidget()
        lay_col = QVBoxLayout(colonna)
        lay_col.setContentsMargins(6, 0, 0, 0)
        for w in (gruppo_partita, self._sez_auto, self._sez_opzioni):
            lay_col.addWidget(w)
        lato = QSplitter(Qt.Orientation.Vertical)
        # albero dell'esplorazione del look-ahead (gioco automatico dei giochi S_)
        self._albero = QTreeWidget()
        self._albero.setHeaderLabels([tr("Mosse esplorate"), tr("Punti")])
        self._albero.setColumnWidth(0, 230)
        self._albero.setToolTip(tr("Le mosse provate dal look-ahead per la mossa attuale: per ognuna il "
                                   "miglior punteggio raggiungibile; in grassetto quella scelta"))
        self._albero.hide()
        lato.addWidget(self._albero)
        # in pausa: le mosse possibili, la scelta del gioco e quella giocata
        self._lista_mosse = QTreeWidget()
        self._lista_mosse.setHeaderLabels([tr("Mosse possibili"), tr("Valutazione"), ""])
        self._lista_mosse.setRootIsDecorated(False)
        self._lista_mosse.setColumnWidth(0, 210)
        self._lista_mosse.setColumnWidth(1, 110)
        self._lista_mosse.setToolTip(tr("Seleziona una mossa per vederla sul tavolo; doppio clic "
                                        "(o →) per farla, P per farla e riprendere il gioco automatico"))
        self._lista_mosse.currentItemChanged.connect(lambda cur, _: self._mossa_selezionata_cambiata(cur))
        self._lista_mosse.itemDoubleClicked.connect(lambda *_: self.avanti())
        self._lista_mosse.hide()
        lato.addWidget(self._lista_mosse)
        lato.setSizes([300, 300])
        lay_col.addWidget(lato, 1)     # sotto i gruppi: albero e lista del gioco automatico
        divisore.addWidget(colonna)
        divisore.setStretchFactor(0, 4)
        divisore.setStretchFactor(1, 1)
        divisore.setSizes([1000, 320])
        lay.addWidget(divisore, 1)

        # linea che separa il tavolo e la colonna dei comandi dalla riga di stato
        linea = QFrame()
        linea.setFrameShape(QFrame.Shape.HLine)
        linea.setFixedHeight(1)
        linea.setStyleSheet(f"background: {BORDER}; border: none;")
        lay.addWidget(linea)
        self._stato = RigaStato()
        lay.addWidget(self._stato)
        self.nuova()

    def mostra_pila(self, k):
        """Finestra con tutte le carte della pila k, dal fondo alla cima. Le carte
        coperte (tallone, coperte delle colonne) restano coperte."""
        carte = self.pile.get(k, [])
        if self.tipo_zona(k) == "pila_coperta":
            coperte = len(carte)
        else:
            cop = coperte_della_zona(self.gioco, k[0])
            coperte = cop[k[1]] if isinstance(cop, list) and isinstance(k[1], int) and k[1] < len(cop) else 0
        coperte = _intervallo_coperte(coperte)
        d = QDialog(self)
        d.setWindowTitle(tr("{nome_pila} — {n_carte} carte", nome_pila=self.nome_pila(k), n_carte=len(carte)))
        lay = QVBoxLayout(d)
        n_cop = len(coperte)
        testo = tr("Dalla prima carta posata (1, in fondo alla pila) all'ultima (in cima).")
        if n_cop and n_cop >= len(carte):
            testo += " " + tr("Sono tutte coperte.")
        elif n_cop and coperte[-1] - coperte[0] >= n_cop:      # alternate alle scoperte
            testo += " " + trn("{n} è coperta.", "{n} sono coperte.", n_cop)
        elif n_cop and coperte[0] == 0:
            testo += " " + tr("Le prime {n} sono coperte.", n=n_cop)
        elif n_cop:
            testo += " " + tr("Sono coperte dalla {da} alla {a}.", da=coperte[0] + 1, a=coperte[-1] + 1)
        lay.addWidget(QLabel(testo))
        area = QScrollArea(d)
        area.setWidgetResizable(True)
        area.setWidget(_CartePila(carte, coperte))
        lay.addWidget(area)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(d.accept)
        lay.addWidget(chiudi, alignment=Qt.AlignmentFlag.AlignRight)
        d.resize(620, 360)
        d.exec()

    def _mostra_mazzo_scelto(self):
        """Il mazzo di carte in uso, scritto sull'intestazione delle opzioni chiuse."""
        self._sez_opzioni.imposta_dettaglio(
            tr("mazzo: {nome}", nome=self._combo_mazzo.currentText()))

    def _cambia_mazzo(self):
        id_mazzo = self._combo_mazzo.currentData() or ""
        mazzo = next((m for m in mazzi_carte.elenco_mazzi() if m.id == id_mazzo), None)
        imposta_mazzo(mazzo)
        mazzi_carte.salva_scelta(id_mazzo)
        self.tavolo.update()

    # ── partite salvate (core/db_partite.py) ──────────────────────────
        self._mostra_mazzo_scelto()

    def _file_gioco(self) -> str:
        """Il nome del file del gioco, con cui il database lo riconosce."""
        return os.path.splitext(os.path.basename(self.modulo.__file__))[0]

    def _parametri_partita(self) -> dict:
        """I parametri con cui rigiocare questa partita: i predefiniti del gioco, quelli
        dell'analisi (mazzo notevole) e le scelte della finestra (carte, look-ahead)."""
        info = getattr(self.modulo, "GIOCO_INFO", {})
        params = {p["chiave"]: p.get("default") for p in info.get("input", [])
                  if "chiave" in p and p["chiave"] != "n_partite"}
        params.update(self._parametri or {})
        if self._combo_carte:
            params["mazzo"] = self._combo_carte.currentData()
        if self._con_lookahead:
            params["lookahead_max"] = self._sp_lookahead.value()
        if self._sp_ribalta:
            params["n_round"] = self._sp_ribalta.value()
        if self._chk_rimescola:
            params["rimescola"] = self._chk_rimescola.isChecked()
        return params

    def salva_partita(self):
        """«Salva partita»: il mazzo di partenza e i parametri nel database partite."""
        if not self._mazzo:
            return
        from PyQt6.QtWidgets import QInputDialog, QMessageBox
        proposta = f"{self.nome} — {data_ora(datetime.now())}"
        titolo, ok = QInputDialog.getText(
            self, tr("Salva partita"), tr("Nome della partita (la ritrovi con «Partite salvate…», Ctrl+O, "
               "o in Strumenti → Database Partite):"), text=proposta)
        if not ok:
            return
        titolo = titolo.strip() or proposta
        try:
            db_partite.salva_partita(self._file_gioco(), self.nome, titolo, self._mazzo,
                                     self._parametri_partita(), self._mosse_fatte,
                                     self._risultato_partita(),
                                     getattr(self, "_esito_attuale", None) == "vittoria")
        except (sqlite3.Error, OSError, TypeError, ValueError) as e:
            QMessageBox.warning(self, tr("Salva partita"), tr("Non riesco a salvare la partita: {errore}", errore=e))
            return
        self._stato.setText(tr("💾  Partita salvata come «{titolo}»: per rigiocarla, «Partite salvate…» "
                               "(Ctrl+O) o Strumenti → Database Partite → scheda «Salvate».", titolo=titolo))
        self._stato.setStyleSheet(f"color: {ACCENT2}; font-size: 13px; padding: 4px;")

    def apri_partite_salvate(self):
        """«Partite salvate…»: le partite salvate di questo gioco; quella scelta si rigioca qui."""
        d = DialogoPartiteSalvate(self._file_gioco(), self.nome, self)
        if d.exec() and d.scelta is not None:
            v = d.scelta
            self.carica_mazzo(v["carte"], v["parametri"], v["titolo"])

    # ── regole a lato ─────────────────────────────────────────────────
    def mostra_aiuto(self):
        """Apre in una finestra a parte le regole del gioco e i comandi della partita.

        Le assunzioni dell'analisi stanno solo nel wizard, scheda «Assunzioni»."""
        d = QDialog(self)
        d.setWindowTitle(tr("Come si gioca — {windowTitle}", windowTitle=self.windowTitle()))
        lay = QVBoxLayout(d)
        testo = QTextBrowser()
        testo.setOpenLinks(False)
        testo.anchorClicked.connect(self._apri_dall_aiuto)
        testo.setHtml(self._html_regole())
        lay.addWidget(testo)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(d.accept)
        fondo = QHBoxLayout()
        fondo.addWidget(CasellaNonApplicabili(lambda: testo.setHtml(self._html_regole())))
        fondo.addStretch()
        fondo.addWidget(chiudi)
        lay.addLayout(fondo)
        d.resize(560, 640)
        d.show()                         # non modale: si può giocare tenendola aperta

    def _apri_dall_aiuto(self, indirizzo: QUrl):
        """Un collegamento dell'aiuto: una pagina della guida («guida:…») o le regole originali."""
        if indirizzo.scheme() == "guida":
            from ui.finestra_info import apri_documentazione_sphinx
            apri_documentazione_sphinx(self, indirizzo.path())
        else:
            QDesktopServices.openUrl(indirizzo)

    def _html_come_si_gioca(self) -> str:
        """Comandi della partita: solo le voci che valgono per questo gioco."""
        def elenco(titolo, voci):
            return f"<h4>{titolo}</h4><ul>" + "".join(f"<li>{v}</li>" for v in voci if v) + "</ul>"

        tallone = any(z["tipo"] == "pila_coperta" for z in self.zone)
        return elenco(tr("Come si gioca"), (
            tr("<b>Trascina</b> una carta, o fai <b>doppio clic</b> per la prima mossa permessa."),
            tallone and tr("<b>Clic sul tallone</b>: pesca. Se la carta può andare su più pile si scopre, e la trascini su quella che vuoi."),
            self.regole_tavolo and tr("<b>M</b>: ridistribuisce o rimescola il tavolo, quando le regole lo permettono."),
            self._chk_obbligate is not None
            and tr("Le mosse obbligate si fanno da sole se è accesa la casella «Auto: mosse obbligate»."),
            tr("Le mosse vietate non si fanno."),
        )) + elenco(tr("Gioco automatico"), (
            tr("<b>A</b>: finisce la partita da solo, una mossa alla volta."),
            tr("<b>P</b>: pausa. <b>←</b> e <b>→</b>: una mossa indietro o avanti."),
            tr("In pausa scegli un'altra mossa dalla lista per vedere dove porta."),
            self._con_lookahead
            and tr("Look-ahead e motore si cambiano anche a partita in corso. "
                   "<a href='guida:confronto_motori.html'>Che cosa sono i motori</a>"),
        ))

    def _html_regole(self) -> str:
        import html
        meta = self.config.get("meta", {})
        a = self.config.get("analisi") or {}
        desc = a.get("descrizione") or meta.get("desc") or \
            getattr(self.modulo, "GIOCO_INFO", {}).get("descrizione", "")
        righe = [f"<h3>{html.escape(a.get('titolo') or self.nome)}</h3>"]
        if a.get("fonte", "").startswith("http"):
            righe.append(f"<p><a href='{html.escape(a['fonte'])}'>{tr('Regole originali')}</a></p>")
        from ui.analisi_gioco import descrizione_html
        righe.append(descrizione_html(desc, mostra_na()))
        righe.append(self._html_come_si_gioca())
        return "".join(righe)

    # ── partita ───────────────────────────────────────────────────────

    def nuova(self):
        self.ferma_automatico()
        self._parametri = None
        self._avvia(None)

    def rigioca(self):
        self.ferma_automatico()
        self._avvia(self._mazzo)

    def _ferma_finale(self):
        """Ferma «Finisci la partita» (partita nuova, mossa annullata, gioco automatico)."""
        self._finendo = False
        self._timer_finale.stop()

    def _avvia(self, mazzo):
        self._ferma_finale()
        self._timer_automatiche.stop()
        scelta = self._combo_carte.currentData() if self._combo_carte else None
        parametri = self._parametri
        if self._sp_ribalta:
            parametri = {**(parametri or {}), "n_round": self._sp_ribalta.value()}
        if self._chk_rimescola:
            parametri = {**(parametri or {}), "rimescola": self._chk_rimescola.isChecked()}
        self._inizia(mazzo, scelta, parametri)
        self.tavolo.effetti.effetti.clear()         # niente resti della partita di prima
        self.tavolo.effetti.aggiungi(Distribuzione(self.tavolo, disegna_carta))

    def carica_mazzo(self, mazzo, parametri: dict, titolo: str | None = None):
        """Partita a mano con un mazzo notevole dell'analisi, o di una partita salvata
        (`titolo`: il suo nome), e i suoi parametri (look-ahead, tipo di mazzo, giri)."""
        self.ferma_automatico()
        self._parametri = {k: v for k, v in parametri.items() if not k.startswith("_")}
        self.setWindowTitle(tr("Partita salvata «{titolo}» — {nome}", titolo=titolo, nome=self.nome) if titolo
                            else tr("Gioca un mazzo notevole — {nome}", nome=self.nome))
        if self._combo_carte and self._parametri.get("mazzo"):
            self._combo_carte.blockSignals(True)       # niente partita nuova a caso
            self._combo_carte.setCurrentText(self._parametri["mazzo"])
            self._combo_carte.blockSignals(False)
        if self._con_lookahead:
            self._sp_lookahead.setValue(int(self._parametri.get("lookahead_max") or 1))
        if self._sp_ribalta and self._parametri.get("n_round") is not None:
            self._sp_ribalta.blockSignals(True)       # niente partita nuova a caso
            self._sp_ribalta.setValue(int(self._parametri["n_round"]))
            self._sp_ribalta.blockSignals(False)
        if self._chk_rimescola and self._parametri.get("rimescola") is not None:
            self._chk_rimescola.blockSignals(True)    # niente partita nuova a caso
            self._chk_rimescola.setChecked(bool(self._parametri["rimescola"]))
            self._chk_rimescola.blockSignals(False)
        self._avvia(list(mazzo))

    def _aggiorna(self, messaggio="", colore=None):
        """Ricalcola la partita (``Partita._ricalcola``) e aggiorna tavolo, pulsanti e contatori."""
        self.tavolo.effetti.finisci_voli()      # le carte d'arrivo dei voli non sono più quelle
        self._ricalcola(messaggio, colore)
        self._btn_annulla.setEnabled(bool(self._storia) and (self._auto is None or self._in_pausa))
        if self.di_tavolo:
            self._btn_tavolo.setText(f"{self.di_tavolo[0].descrizione().replace('_', ' ').capitalize()}  (M)")
            self._btn_tavolo.setToolTip(tr("Mossa che cambia molte pile insieme"))
        # il pulsante in alto resta solo se la mossa non ha un pulsante sul tavolo
        self._btn_tavolo.setVisible(bool(self.di_tavolo)
                                    and self.di_tavolo[0].descrizione() not in self.con_pulsante)
        righe = [f'{tr("Mosse fatte")} <b>{self._mosse_fatte}</b>  ·  {tr("possibili")} <b>{len(self.mosse)}</b>']
        nome, valore = self.conto_rimaste
        if valore is not None:
            righe.append(f"{nome} <b>{valore}</b>")
        self._lbl_contatori.setText("<br>".join(righe))
        self._btn_finisci.setEnabled((bool(self._strada_vinta) or self.puo_chiudere_persa())
                                     and not self._finendo)
        if self._esito_attuale == "vittoria":
            self._stato.evidenzia(self.messaggio, self.colore)
        elif self._esito_attuale == "sconfitta":
            # in grande l'annuncio, sotto in piccolo il resto della spiegazione
            annuncio, punto, nota = self.messaggio.partition(". ")
            self._stato.evidenzia(annuncio + punto.strip(), self.colore, nota)
        else:
            self._mostra_messaggio()
        self.tavolo.update()

    def _mostra_messaggio(self):
        self._stato.setText(self.messaggio)
        self._stato.setStyleSheet(f"color: {self.colore or TEXT}; font-size: 13px; padding: 4px;")

    # ── scelte della finestra ─────────────────────────────────────────
    def riempie_vuoti(self) -> bool:
        return self._chk_riempi is not None and self._chk_riempi.isChecked()

    def fa_obbligate(self) -> bool:
        return self._chk_obbligate is not None and self._chk_obbligate.isChecked()

    def ricerca_scelta(self) -> tuple:
        return self._sp_lookahead.value(), self._cb_motore.currentData()

    def finisci_partita(self):
        """«Finisci la partita»: fa in fretta le mosse che vincono o, in stallo, controlla
        se la partita è persa."""
        if self.puo_chiudere_persa():
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self.chiudi_persa()
            finally:
                QApplication.restoreOverrideCursor()
            return
        if not self._strada_vinta or self._finendo or self._auto is not None:
            return
        self._finendo = True
        self._btn_finisci.setEnabled(False)
        self._passo_finale()

    def _passo_finale(self):
        """Una mossa del finale (:meth:`passo_finale`); la prossima dopo PASSO_FINALE ms."""
        if not self._finendo:
            return
        if self._in_attesa:             # mosse automatiche in arrivo: si aspetta
            self._timer_finale.start(PASSO_FINALE)
            return
        if self.passo_finale():
            self._timer_finale.start(PASSO_FINALE)
        elif self._finendo:             # partita finita, o la strada non si trova più
            self._finendo = False
            if self._esito_attuale is None:
                self._aggiorna(self._stato.text())

    def _esegui(self, mossa: Mossa):
        if self._auto is not None:
            self._volo_prossimo = False
            if self._in_pausa:              # in pausa: la mossa fatta sul tavolo è la scelta
                self._prosegui_con(mossa.mossa, continua=False)
            return
        super()._esegui(mossa)

    # ── database delle partite (core/db_partite.py) ───────────────────

    # ── effetti speciali (ui/effetti_carte.py) ────────────────────────
    def _foto_tavolo(self):
        """Prima di una mossa: le pile mostrate e il posto di ogni carta visibile, per gli
        effetti dopo la mossa; None con l'opzione «Effetti speciali» spenta."""
        if not impostazioni.effetti_carte() or not self.tavolo.isVisible():
            return None
        tav = self.tavolo
        tav._contatore = {}
        tav._calcola()
        posti = {(k, i): (QRectF(r), cop) for r, k, i, cop in tav._carte}
        for chiave, r in tav.rett_lasciate.items():
            if chiave in posti:
                posti[chiave] = (r, False)
        return {k: list(v) for k, v in self.pile.items()}, posti, dict(tav._posti)

    def _effetti_dopo(self, foto, volo=False):
        """Dopo una mossa: le carte sparite dal tavolo esplodono (una dopo l'altra, se sono
        tante); con `volo` le carte spostate volano dal posto di prima a quello nuovo."""
        if foto is None:
            return
        pile_prima, posti_prima, posti_pile = foto
        tav = self.tavolo
        tav._contatore = {}
        tav._calcola()
        posti_dopo = {(k, i): (r, cop) for r, k, i, cop in tav._carte}
        sparite = Counter(c for cs in pile_prima.values() for c in cs) - \
            Counter(c for cs in self.pile.values() for c in cs)
        dpr = tav.devicePixelRatioF()
        n = 0
        for (k, i), (r, cop) in reversed(list(posti_prima.items())):   # dalla carta più in alto
            carta = pile_prima[k][i] if i < len(pile_prima.get(k, [])) else None
            if carta is not None and sparite[carta] > 0 and n < 60:
                sparite[carta] -= 1
                tav.effetti.aggiungi(Esplosione(r, carta, cop, disegna_carta, dpr, ritardo=0.06 * n))
                n += 1
        if not volo:
            return
        cambi = effetto(pile_prima, self.pile)
        da_dove = {}                                   # carta → [(pila, indice) di prima]
        for k, (tolte, _, p0) in cambi.items():
            for j, c in enumerate(tolte):
                da_dove.setdefault(c, []).append((k, p0 + j))
        carte, sotto = [], []
        for k2, (_, aggiunte, p0) in cambi.items():
            for j, c in enumerate(aggiunte):
                if not da_dove.get(c):
                    continue
                k1, i1 = da_dove[c].pop(0)
                if k1 == k2:
                    continue
                if (k1, i1) in posti_prima:
                    da = posti_prima[(k1, i1)][0]
                else:   # carta nascosta sotto la cima (o pila mostrata chiusa): parte dalla cima
                    cima = [r for (kk, _), (r, _) in posti_prima.items() if kk == k1]
                    da = cima[-1] if cima else posti_pile.get(k1)
                arrivo = (k2, p0 + j)
                a, cop = posti_dopo.get(arrivo, (tav._posti.get(k2), False))
                if da is None or a is None:
                    continue
                carte.append((c, cop, da, a, arrivo if arrivo in posti_dopo else None))
            # pila d'arrivo di cui si vede solo la cima: la cima di prima resta finché arrivano
            prima = (k2, p0 - 1)
            if aggiunte and prima in posti_prima and prima not in posti_dopo:
                carta_r, cop_r = posti_prima[prima]
                sotto.append((pile_prima[k2][p0 - 1], cop_r, carta_r))
        if carte:
            tav.effetti.aggiungi(Volo(carte[:60], disegna_carta, sotto))

    def _mostra_in_attesa(self, testo, prossima):
        self.tavolo.effetti.finisci_voli()
        super()._mostra_in_attesa(testo, prossima)
        self._btn_tavolo.setVisible(False)
        self._mostra_messaggio()
        self.tavolo.update()

    def _aspetta(self):
        self._timer_automatiche.start(self.ritardo_automatiche)

    def _fine_attesa(self):
        self._timer_automatiche.stop()
        super()._fine_attesa()

    def _cambia_riempi(self, acceso: bool):
        """Casella «Auto: riempi i vuoti»: accesa a partita in corso, riempie subito."""
        impostazioni.imposta("riempi_vuoti", bool(acceso))
        if acceso and self._auto is None and not self._in_attesa:
            foto = self._foto_tavolo()
            testo = self._automatiche()
            if testo:
                self._aggiorna(tr("Vuoti riempiti") + testo)
                self._effetti_dopo(foto)

    def _cambia_obbligate(self, acceso: bool):
        """Casella «Auto: mosse obbligate»: accesa a partita in corso, le fa subito."""
        impostazioni.imposta("mosse_obbligate", bool(acceso))
        if acceso and self._auto is None and not self._in_attesa:
            foto = self._foto_tavolo()
            testo = self._automatiche()
            if testo:
                self._aggiorna(tr("Mosse obbligate fatte") + testo)
                self._effetti_dopo(foto)

    # ── gioco automatico ──────────────────────────────────────────────
    def gioca_automaticamente(self):
        """Avvia (o ferma) il gioco automatico dalla posizione attuale."""
        self._ferma_finale()
        if self._auto is not None:
            self.ferma_automatico(tr("Gioco automatico fermato."))
            return
        self._fine_attesa()
        self.tavolo.effetti.finisci_voli()
        self._auto = self._nuovo_giocatore()
        self._albero.setVisible(self._con_lookahead and self._chk_esplora.isChecked())
        self._in_pausa, self._fase, self._decisione = False, "dopo", None
        self._aggiorna_barra_debug()
        self._passo_auto()

    def _cambia_ricerca(self, *_):
        """Profondità o motore cambiati: valgono dalla prossima decisione; in pausa
        la decisione attuale si ricalcola subito."""
        motore = MOTORI.get(self._cb_motore.currentData() or "gioco")
        self._sp_lookahead.setEnabled(motore is None or motore.usa_profondita)
        if self._auto is None:
            return
        self._auto.imposta_lookahead(self._sp_lookahead.value())
        self._auto.imposta_motore(motore.id if motore else "gioco")
        if self._in_pausa and self._decisione is not None:
            giocata = self._giocata_qui
            self._decidi_ora()
            self._giocata_qui = giocata
            self._mostra_pausa()

    def _nome_ricerca(self) -> str:
        if self._auto is None or not self._auto.con_lookahead:
            return tr("regole del gioco")
        m = MOTORI[self._auto.motore]
        return tr(m.nome) + (tr(", profondità {lookahead}", lookahead=self._auto.lookahead) if m.usa_profondita else "")

    def ferma_automatico(self, messaggio=None):
        """Fine del gioco automatico: la partita resta dov'è e si continua a mano."""
        if self._auto is None:
            return
        self._timer_auto.stop()
        self._auto, self._vista, self._striscia = None, None, None
        self._in_pausa, self._decisione, self._giocata_qui = False, None, None
        self._ferma_alla_scelta, self._fase = False, "dopo"
        # senza gioco automatico l'esplorazione non dice più niente
        self._albero.clear()
        self._albero.hide()
        self._aggiorna_barra_debug()
        self._aggiorna(messaggio or "")

    def _tempi(self):
        return _VELOCITA[self._sl_velocita.value()]

    def _dopo(self, ms, azione):
        """Fa l'azione dopo ms millisecondi (una sola alla volta)."""
        try:
            self._timer_auto.timeout.disconnect()
        except TypeError:
            pass
        self._timer_auto.timeout.connect(azione)
        self._timer_auto.start(int(ms))

    def _passo_auto(self):
        """Sceglie la prossima mossa; poi l'esplorazione, la mossa scelta, la mossa."""
        if self._auto is None or self._in_pausa:
            return
        esplora = self._con_lookahead and self._chk_esplora.isChecked()
        self._albero.setVisible(esplora)
        decisione = None if self._in_loop() else self._auto.decidi(traccia=esplora)
        if decisione is None:
            # partita finita: torna il pulsante «Gioca automaticamente» (Ctrl+Z torna indietro)
            fine = tr("Gioco automatico: {testo_fine}", testo_fine=self._testo_fine())
            self.ferma_automatico(fine)
            # persa secondo il gioco automatico anche se a mano resta qualche mossa
            if self._esito_attuale is None:
                self._stato.evidenzia("❌  " + fine, WARN)
            return
        self._fase = "esplorazione"
        self._decisione = decisione
        self._descrizioni = {}
        self._fotogrammi = []
        if esplora and decisione.nodi:
            self._riempi_albero(decisione)
            self._fotogrammi = self._scegli_fotogrammi(decisione)
            self._vista = copy.deepcopy(self.gioco)
        self._fotogramma_auto()

    # esplorazione
    def _scegli_fotogrammi(self, decisione):
        """Le posizioni esplorate da mostrare: tutte quelle di livello 1 (una per mossa
        candidata) e, se sono troppe, un campione regolare delle più profonde."""
        massimo = self._tempi()[2]
        nodi = [n for n in decisione.nodi if n.salvato is not None]
        if len(nodi) <= massimo:
            return nodi
        primi = [n for n in nodi if n.livello == 1]
        altri = [n for n in nodi if n.livello > 1]
        posto = max(0, massimo - len(primi))
        scelti = {id(n) for n in primi}
        if posto and altri:
            passo = len(altri) / posto
            scelti |= {id(altri[int(i * passo)]) for i in range(posto)}
        return [n for n in nodi if id(n) in scelti]

    def _pile_di(self, salvato):
        self._vista._ripristina(salvato)
        return pile(self._vista, self.zone)

    def _riempi_albero(self, decisione):
        """L'albero delle mosse esplorate (al più qualche centinaio di righe)."""
        self._albero.clear()
        self._voci = {}
        if self._vista is None:
            self._vista = copy.deepcopy(self.gioco)
        radice_pile = pile(self.gioco, self.zone)
        rimaste = [400]

        def aggiungi(genitore_item, nodo, pile_padre):
            if rimaste[0] <= 0:
                return
            rimaste[0] -= 1
            if nodo.salvato is not None:
                pile_nodo = self._pile_di(nodo.salvato)
                testo = self._descrivi(pile_padre, pile_nodo, nodo.mossa)
            else:
                pile_nodo, testo = None, str(nodo.mossa)
            self._descrizioni[id(nodo)] = testo
            punti = (tr("già vista") if nodo.gia_vista else
                     "" if nodo.punteggio is None else
                     self._punti(nodo.punteggio) + (" " + tr("(memo)") if nodo.in_memoria else ""))
            item = QTreeWidgetItem([testo, punti])
            if nodo.gia_vista:
                item.setForeground(0, QColor(MUTED))
            genitore_item.addChild(item) if isinstance(genitore_item, QTreeWidgetItem) \
                else self._albero.addTopLevelItem(item)
            self._voci[id(nodo)] = item
            if pile_nodo is not None:
                for figlio in nodo.figli:
                    aggiungi(item, figlio, pile_nodo)

        for nodo in decisione.candidati:
            aggiungi(None, nodo, radice_pile)
        scelto = next((n for n in decisione.candidati if n.mossa == decisione.mossa and not n.gia_vista), None)
        if scelto is not None and id(scelto) in self._voci:
            item = self._voci[id(scelto)]
            f = item.font(0)
            f.setBold(True)
            for col in (0, 1):
                item.setFont(col, f)
                item.setForeground(col, QColor(ACCENT))
        n_memo = sum(n.in_memoria for n in decisione.nodi)
        self._albero.setHeaderLabels([tr("Mosse esplorate: {n_nodi} posizioni", n_nodi=len(decisione.nodi))
                                      + (tr(", {n_memo} già in memoria", n_memo=n_memo) if n_memo else ""), tr("Punti")])

    def _percorso(self, nodo, decisione):
        """Le mosse dalla posizione attuale fino al nodo (per la striscia)."""
        def cerca(nodi, cammino):
            for n in nodi:
                if n is nodo:
                    return cammino + [n]
                trovato = cerca(n.figli, cammino + [n])
                if trovato:
                    return trovato
            return None
        cammino = cerca(decisione.candidati, []) or [nodo]
        testi = [self._descrizioni.get(id(n), "…") for n in cammino]
        return " ⟶ ".join([t.split(":")[0] for t in testi[:-1]] + testi[-1:])

    def _fotogramma_auto(self):
        """Mostra la prossima posizione esplorata, o la mossa scelta quando sono finite."""
        if self._auto is None:
            return
        if not self._fotogrammi:
            self._mostra_scelta()
            return
        nodo = self._fotogrammi.pop(0)
        d = self._decisione
        pile_reali = pile(self.gioco, self.zone)
        self._vista._ripristina(nodo.salvato)
        self.pile = pile(self._vista, self.zone)
        cambi = effetto(pile_reali, self.pile)
        self.tavolo.evidenzia = {k: ACCENT2 for k in cambi}
        self.tavolo.evidenzia_carte = {(k, j) for k, (_, aggiunte, i) in cambi.items()
                                       for j in range(i, i + len(aggiunte))}
        if nodo.gia_vista:
            punti = tr("posizione già vista: scartata")
        else:
            punti = tr("valore {punti}", punti=self._punti(nodo.punteggio)) + (" " + tr("(già in memoria)") if nodo.in_memoria else "")
        self._striscia = (tr("🔍 Esplorazione ({nome_ricerca}), livello {livello}: "
                             "{percorso}  ·  {punti}  (adesso {attuale})",
                             nome_ricerca=self._nome_ricerca(), livello=nodo.livello, percorso=self._percorso(nodo, d), punti=punti, attuale=d.attuale),
                          ACCENT2, True)
        item = self._voci.get(id(nodo)) if hasattr(self, "_voci") else None
        if item is not None:
            self._albero.setCurrentItem(item)
            self._albero.scrollToItem(item)
        self.tavolo.update()
        self._dopo(self._tempi()[0], self._fotogramma_auto)

    def _mostra_scelta(self):
        """La mossa scelta evidenziata sul tavolo, prima di farla."""
        d = self._decisione
        self._fase = "scelta"
        self._vista = None
        self.pile = pile(self.gioco, self.zone)
        self._anteprima_mossa(d.mossa)
        testo = self._testo_decisione(d)
        self._striscia = (tr("▶ Mossa: {testo}", testo=testo), AMBER, False)
        self._testo_mossa = testo
        self.tavolo.update()
        if self._ferma_alla_scelta or self._chk_passo.isChecked():
            self._ferma_alla_scelta = False
            self._mostra_pausa()
            return
        self._dopo(self._tempi()[1], self._applica_auto)

    def _testo_decisione(self, d) -> str:
        """«regola: carte da → a · punteggio … · motivo» della mossa scelta dal gioco."""
        testo = self.testo_mossa(d.mossa)
        if d.valore is not None:
            n = len([v for _, v in d.valutate if v is not None])
            v = self._punti(d.valore)
            testo += "  ·  " + (tr("valore {punti} (migliore di {n})", punti=v, n=n) if n > 1 else
                                 tr("valore {punti}", punti=v))
        if d.motivo:
            testo += f"  ·  {d.motivo}"
        return testo

    def _punti(self, v) -> str:
        """Un valore della ricerca come lo legge una persona (dipende dal motore)."""
        if v is None or isinstance(v, str):
            return "" if v is None else tr(v)
        motore = MOTORI.get(self._auto.motore) if self._auto is not None else None
        return motore.testo(v) if motore else testo_valore(v)

    def _anteprima_mossa(self, mossa):
        """Evidenzia sul tavolo le carte che la mossa sposta e dove vanno."""
        prima = pile(self.gioco, self.zone)
        copia = copy.deepcopy(self.gioco)
        copia._applica_mossa(None, mossa)
        m = Mossa(mossa, effetto(prima, pile(copia, self.zone)))
        self.tavolo.evidenzia_carte = {(k, j) for k, tolte in m.sorgenti.items()
                                       for j in range(m.inizio[k], m.inizio[k] + len(tolte))}
        self.tavolo.evidenzia = {k: ACCENT for k in m.destinazioni}
        self.tavolo.update()

    def _applica_auto(self):
        if self._auto is None:
            return
        self._fai_mossa_auto(self._decisione, tr("Automatica: {testo_mossa}", testo_mossa=self._testo_mossa))
        self._dopo(self._tempi()[1] // 3, self._passo_auto)

    def _fai_mossa_auto(self, decisione, testo):
        """Fa la mossa (del gioco o scelta da te) ricordando come tornare indietro."""
        foto = self._foto_tavolo()
        self._storia.append(copy.deepcopy(self.gioco))
        self._storia_auto.append({"auto": self._auto.salva_stato(), "mossa": decisione.mossa})
        self._viste_storia.append(len(self._viste))
        self._auto.applica(decisione)
        self._auto_usato = True
        self._mosse_fatte += 1
        self._striscia = None
        self._decisione, self._fase, self._giocata_qui = None, "dopo", None
        self._aggiorna(testo)
        self._effetti_dopo(foto)

    # ── passo passo (debug) ───────────────────────────────────────────
    def _aggiorna_barra_debug(self):
        attivo = self._auto is not None
        finita = self._in_pausa and self._decisione is None
        self._btn_auto.setVisible(not attivo)
        self._btn_ferma.setVisible(attivo)
        self._riga_mano.setEnabled(not attivo)
        self._riga_auto.setVisible(attivo)
        # all'avvio il riquadro si apre, alla fine (o con «Ferma») si richiude
        if attivo != self._auto_in_vista:
            self._auto_in_vista = attivo
            if attivo:
                self._sez_auto.apri_per_ora()
            else:
                self._sez_auto.ripristina()
        self._btn_pausa.setText("▶" if self._in_pausa else "⏸")
        self._btn_pausa.setToolTip(
            tr("Riprendi  (P): fa la mossa selezionata nella lista e continua") if self._in_pausa
            else tr("Pausa  (P): ferma il gioco automatico sulla prossima decisione"))
        self._btn_pausa.setEnabled(not finita)
        self._btn_avanti.setEnabled(not finita)
        self._btn_indietro.setEnabled(attivo and bool(self._storia))
        self._lista_mosse.setVisible(attivo and self._in_pausa)

    def pausa(self):
        """P: ferma il gioco automatico sulla decisione in corso, o lo fa ripartire."""
        if self._auto is None:
            return
        if self._in_pausa:
            self.riprendi()
            return
        self._timer_auto.stop()
        if self._fase not in ("esplorazione", "scelta") or self._decisione is None:
            self._decidi_ora()
        self._mostra_pausa()

    def riprendi(self):
        """Fa la mossa selezionata nella lista e riprende il gioco automatico."""
        if self._auto is not None and self._in_pausa and self._decisione is not None:
            self._prosegui_con(self._mossa_selezionata(), continua=True)

    def avanti(self):
        """→: in pausa fa la mossa selezionata e si ferma alla decisione dopo;
        mentre gioca, mette in pausa."""
        if self._auto is None:
            return
        if not self._in_pausa:
            self.pausa()
        elif self._decisione is not None:
            self._prosegui_con(self._mossa_selezionata(), continua=False)

    def indietro(self):
        """←: torna alla posizione prima dell'ultima mossa e mostra la decisione di allora."""
        if self._auto is None or not self._storia:
            return
        self._timer_auto.stop()
        voce = self._storia_auto.pop() if len(self._storia_auto) == len(self._storia) else None
        self.gioco = self._storia.pop()
        self._torna_viste()
        self._mosse_fatte = max(0, self._mosse_fatte - 1)
        if voce and voce.get("auto") is not None:
            self._auto.ripristina_stato(voce["auto"], self.gioco)
        else:
            # mossa fatta a mano prima del gioco automatico: si riparte da qui
            self._auto = self._nuovo_giocatore()
        self._ferma_alla_scelta = False
        self._decidi_ora()
        self._giocata_qui = voce["mossa"] if voce else None
        self._mostra_pausa()

    def _decidi_ora(self):
        """Calcola la decisione del gioco nella posizione attuale (con l'albero
        dell'esplorazione se è attivo), senza animazione."""
        esplora = self._con_lookahead and self._chk_esplora.isChecked()
        self._decisione = None if self._in_loop() else self._auto.decidi(traccia=esplora)
        # a partita finita (nessuna decisione) non c'è niente di esplorato da mostrare
        self._albero.setVisible(esplora and self._decisione is not None)
        self._descrizioni = {}
        if esplora and self._decisione is not None and self._decisione.nodi:
            self._riempi_albero(self._decisione)
        self._vista = None
        self._fase = "scelta"

    def _testo_fine(self) -> str:
        g = self.gioco
        esito = g._esito(g._mosse_da_stato(None)) if hasattr(g, "_esito") else None
        ris = g._risultato() if hasattr(g, "_risultato") else None
        if esito == "vittoria":
            return tr("partita vinta! 🎉")
        if esito == "sconfitta":
            return tr("partita persa (risultato {ris})", ris=ris)
        if self._in_loop():
            return tr("partita persa: le mosse rimaste girano in tondo (risultato {ris})", ris=ris)
        if self._auto is not None and self._auto.bloccata:
            return tr("partita persa: da troppe mosse il punteggio non migliora (risultato {ris})", ris=ris)
        return tr("partita persa: ogni mossa riporta a una posizione già vista (risultato {ris})", ris=ris)

    def _mostra_pausa(self):
        """In pausa su una decisione: la lista delle mosse e la scelta del gioco."""
        self._in_pausa = True
        self._timer_auto.stop()
        self._fotogrammi = []
        self._vista = None
        d = self._decisione
        self._aggiorna()
        self._riempi_lista_mosse()
        if d is None:
            fine = self._testo_fine()
            self._striscia = (tr("⏹ Gioco automatico: {fine}  ·  ← per tornare indietro, "
                                 "A per continuare a mano", fine=fine), WARN, False)
            if self._esito_attuale is None:          # altrimenti resta l'annuncio in grande
                self._stato.evidenzia("❌  " + tr("Gioco automatico: {fine}", fine=fine), WARN)
        else:
            self._anteprima_mossa(d.mossa)
            giocata = ""
            if self._giocata_qui is not None and self._giocata_qui != d.mossa:
                giocata = "  ·  " + tr("qui era stata giocata un'altra mossa (in lista)")
            self._striscia = (tr("⏸ In pausa · {nome_ricerca} sceglie: "
                                 "{testo_decisione}{giocata}",
                                 nome_ricerca=self._nome_ricerca(), testo_decisione=self._testo_decisione(d), giocata=giocata),
                              AMBER, False)
            self._stato.setText(tr("In pausa: scegli una mossa nella lista (o trascinala sul tavolo); "
                                   "→ la fa e si ferma alla prossima decisione, P la fa e riprende, "
                                   "← torna indietro. Velocità, profondità e motore si possono "
                                   "cambiare adesso: la scelta si ricalcola."))
        self._aggiorna_barra_debug()
        self.tavolo.update()

    def _riempi_lista_mosse(self):
        """Ogni mossa legale con la sua valutazione; la scelta del gioco in grassetto."""
        self._lista_mosse.clear()
        self._righe_mosse = []
        d = self._decisione
        if d is None:
            self._lista_mosse.setHeaderLabels([tr("Partita finita"), "", ""])
            return
        g = self.gioco
        legali = g._mosse_da_stato(None)
        scelta = next((i for i, m in enumerate(legali) if m == d.mossa), None)
        giocata = next((i for i, m in enumerate(legali) if m == self._giocata_qui), None) \
            if self._giocata_qui is not None else None
        valori = d.valutate if len(d.valutate) == len(legali) else None
        for i, m in enumerate(legali):
            copia = copy.deepcopy(g)
            copia._applica_mossa(None, m)
            testo = self.testo_mossa(m)
            vista = copia._chiave_posizione() in self._auto.viste
            if valori is not None:
                v = valori[i][1]
                valutazione = tr("già vista") if v is None else self._punti(v)
            else:
                # gioco senza scelte: dove arriva la partita continuata dal gioco
                ris = self._finale(g, m)
                valutazione = tr("vinta") if ris == 0 else tr("finisce con {ris}", ris=ris)
                if vista:
                    valutazione += " · " + tr("già vista")
            note = []
            if i == scelta:
                note.append(tr("◀ scelta del gioco") + (f" ({d.motivo})" if d.motivo else ""))
            if i == giocata and giocata != scelta:
                note.append(tr("◀ giocata"))
            item = QTreeWidgetItem([testo, valutazione, ", ".join(note)])
            item.setData(0, Qt.ItemDataRole.UserRole, i)
            if i == scelta:
                f = item.font(0)
                f.setBold(True)
                for col in range(3):
                    item.setFont(col, f)
                    item.setForeground(col, QColor(ACCENT))
            elif i == giocata:
                for col in range(3):
                    item.setForeground(col, QColor(AMBER))
            elif vista:
                for col in range(3):
                    item.setForeground(col, QColor(MUTED))
            self._lista_mosse.addTopLevelItem(item)
            self._righe_mosse.append(m)
        self._lista_mosse.setHeaderLabels([tr("Mosse possibili ({n_legali})", n_legali=len(legali)), tr("Valutazione"), ""])
        riga = scelta if scelta is not None else 0
        if self._lista_mosse.topLevelItemCount():
            self._lista_mosse.blockSignals(True)
            self._lista_mosse.setCurrentItem(self._lista_mosse.topLevelItem(riga))
            self._lista_mosse.blockSignals(False)

    def _mossa_selezionata(self):
        item = self._lista_mosse.currentItem()
        if item is None or not getattr(self, "_righe_mosse", None):
            return None
        i = item.data(0, Qt.ItemDataRole.UserRole)
        return self._righe_mosse[i] if i is not None and i < len(self._righe_mosse) else None

    def _mossa_selezionata_cambiata(self, item):
        if item is None or not self._in_pausa:
            return
        mossa = self._mossa_selezionata()
        if mossa is not None:
            self._anteprima_mossa(mossa)

    def _prosegui_con(self, mossa, continua: bool):
        """Fa la mossa (quella del gioco se None) e riprende: subito se `continua`,
        altrimenti fermandosi alla decisione successiva."""
        d = self._decisione
        if self._auto is None or d is None:
            return
        if mossa is None or mossa == d.mossa:
            dec, testo = d, tr("Automatica: {testo_decisione}", testo_decisione=self._testo_decisione(d))
        else:
            fatta = self.testo_mossa(mossa)
            dec = Decisione(mossa)
            testo = tr("Scelta tua: {fatta}  (il gioco avrebbe fatto: {testo_decisione})",
                       fatta=fatta, testo_decisione=self._testo_decisione(d))
        self._in_pausa = False
        self._ferma_alla_scelta = not continua
        self._fai_mossa_auto(dec, testo)
        self._aggiorna_barra_debug()
        self._dopo(self._tempi()[1] // 3, self._passo_auto)

    def reject(self):
        """Chiusura della finestra (Esc o la X): con una partita in corso chiede conferma,
        perché le mosse fatte andrebbero perse."""
        if self._storia and getattr(self, "_esito_attuale", None) is None and not self._conferma_chiusura():
            return
        self.ferma_automatico()
        super().reject()

    def _conferma_chiusura(self) -> bool:
        from PyQt6.QtWidgets import QMessageBox
        si, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return QMessageBox.question(self, tr("Chiudi la partita"),
                                    tr("La partita è in corso: chiudendo la finestra le mosse fatte vanno "
                                       "perse.\n\nChiudere?"), si | no, no) == si

    def annulla(self):
        self._ferma_finale()
        self._timer_automatiche.stop()
        self._in_attesa = False             # annulla anche la mossa che le aspettava
        if self._auto is not None and self._in_pausa:
            self.indietro()                 # in pausa «Annulla mossa» torna indietro
            return
        self.ferma_automatico()
        super().annulla()

    def _evidenzia_mossa(self, m: Mossa):
        super()._evidenzia_mossa(m)
        self.tavolo.lampeggia = self.tavolo.evidenzia
        self.tavolo.update()

    def menu_tavolo(self, k=None) -> QMenu:
        """Il menu del clic destro sul tavolo; k è la pila cliccata, se c'è."""
        menu = QMenu(self.tavolo)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if k is not None:
            carte = self.pile.get(k, [])
            azione = menu.addAction(tr("Mostra le carte di «{nome_pila}» ({n_carte})…",
                                       nome_pila=self.nome_pila(k), n_carte=len(carte)))
            azione.setEnabled(bool(carte))
            azione.triggered.connect(lambda _=False: self.mostra_pila(k))
            menu.addSeparator()
        # il testo dopo \t è il tasto mostrato a destra (la scorciatoia è già dei pulsanti)
        azione = menu.addAction(tr("Annulla mossa\tCtrl+Z"))
        azione.setEnabled(bool(self._storia) and (self._auto is None or self._in_pausa))
        azione.triggered.connect(lambda _=False: self.annulla())
        # come il pulsante, spento durante il gioco automatico
        azione = menu.addAction(tr("Suggerisci\tH"))
        azione.setEnabled(bool(self.mosse) and not self._in_attesa and self._auto is None)
        azione.triggered.connect(lambda _=False: self.suggerisci())
        # Indietro e Avanti, come i pulsanti, valgono durante il gioco automatico
        for testo, comando, pulsante in ((tr("Indietro\t←"), self.indietro, self._btn_indietro),
                                         (tr("Avanti\t→"), self.avanti, self._btn_avanti)):
            azione = menu.addAction(testo)
            azione.setEnabled(self._auto is not None and pulsante.isEnabled())
            azione.triggered.connect(lambda _=False, c=comando: c())
        spiega = menu.addMenu(tr("Mosse possibili"))
        libero = not self._in_attesa and (self._auto is None or self._in_pausa)
        spiega.setEnabled(libero and bool(self.mosse))
        if spiega.isEnabled():
            for m in self.mosse:
                testo = self.testo_mossa(m.mossa)
                azione = spiega.addAction(testo)
                azione.triggered.connect(lambda _=False, m=m, t=testo: self.spiega_mossa(m, t))
        return menu

    def spiega_mossa(self, m: Mossa, testo: str):
        super().spiega_mossa(m, testo)
        self._mostra_messaggio()

    def suggerisci(self):
        if self._in_attesa or not self.mosse:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            super().suggerisci()
        finally:
            QApplication.restoreOverrideCursor()
        self._mostra_messaggio()

    # ── azioni del tavolo ─────────────────────────────────────────────


class DialogoPartiteSalvate(QDialog):
    """Le partite salvate di un gioco: si sceglie quella da rigiocare (doppio clic o
    «Rigioca») e si eliminano quelle che non servono più. La scelta è in `scelta`."""

    def __init__(self, gioco: str, nome: str, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QTableWidget, QAbstractItemView, QHeaderView
        self.gioco, self.scelta = gioco, None
        self.setWindowTitle(tr("Partite salvate — {nome}", nome=nome))
        self.resize(720, 380)
        lay = QVBoxLayout(self)
        self._tabella = QTableWidget(0, 6)
        self._tabella.setHorizontalHeaderLabels([tr("Nome"), tr("Salvata il"), tr("Carte"), tr("Mosse"), tr("Risultato"),
                                                 tr("Esito")])
        self._tabella.verticalHeader().setVisible(False)
        self._tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._tabella.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        intestazione = self._tabella.horizontalHeader()
        intestazione.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        intestazione.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._tabella.cellDoubleClicked.connect(lambda *_: self._rigioca())
        self._tabella.itemSelectionChanged.connect(self._aggiorna_pulsanti)
        lay.addWidget(self._tabella, 1)
        self._vuota = QLabel(tr("Nessuna partita salvata per questo gioco: usa «Salva partita» (Ctrl+S)."))
        lay.addWidget(self._vuota)
        riga = QHBoxLayout()
        self._btn_rigioca = QPushButton(icona("rigioca"), "")
        self._btn_rigioca.setToolTip(tr("Rigioca"))
        self._btn_rigioca.setAccessibleName(tr("Rigioca"))
        self._btn_rigioca.setDefault(True)
        self._btn_rigioca.clicked.connect(self._rigioca)
        self._btn_elimina = QPushButton(icona("cestino"), tr("Elimina"))
        self._btn_elimina.clicked.connect(self._elimina)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(self.reject)
        riga.addWidget(self._btn_rigioca)
        riga.addWidget(self._btn_elimina)
        riga.addStretch(1)
        riga.addWidget(chiudi)
        lay.addLayout(riga)
        self._voci = []
        self._riempi()

    def _riempi(self):
        from PyQt6.QtWidgets import QTableWidgetItem
        try:
            self._voci = db_partite.partite_salvate(self.gioco)
        except (sqlite3.Error, OSError, ValueError) as e:
            self._voci = []
            self._vuota.setText(tr("Il database non si legge: {errore}", errore=e))
        self._tabella.setRowCount(len(self._voci))
        for r, v in enumerate(self._voci):
            for c, testo in enumerate((v["titolo"], db_partite.data_leggibile(v["data"]),
                                       str(len(v["carte"])), str(v["mosse"]),
                                       "-" if v["risultato"] is None else str(v["risultato"]),
                                       tr("Vinta") if v["vinta"] else "")):
                self._tabella.setItem(r, c, QTableWidgetItem(testo))
        self._vuota.setVisible(not self._voci)
        if self._voci:
            self._tabella.selectRow(0)
        self._aggiorna_pulsanti()

    def _riga(self) -> int:
        righe = self._tabella.selectionModel().selectedRows()
        return righe[0].row() if righe else -1

    def _aggiorna_pulsanti(self):
        for b in (self._btn_rigioca, self._btn_elimina):
            b.setEnabled(self._riga() >= 0)

    def _rigioca(self):
        if self._riga() >= 0:
            self.scelta = self._voci[self._riga()]
            self.accept()

    def _elimina(self):
        from PyQt6.QtWidgets import QMessageBox
        r = self._riga()
        if r < 0:
            return
        v = self._voci[r]
        if QMessageBox.question(self, tr("Elimina partita salvata"),
                                tr("Eliminare la partita salvata «{titolo}»?\n\n"
                                   "L'operazione non si può annullare.", titolo=v['titolo'])) != QMessageBox.StandardButton.Yes:
            return
        try:
            db_partite.cancella(db_partite.SALVATA, [v["id"]])
        except (sqlite3.Error, OSError) as e:
            QMessageBox.warning(self, tr("Elimina partita salvata"), tr("Non riesco a eliminarla: {errore}", errore=e))
        self._riempi()


def gioca(modulo, parent=None):
    """Apre la finestra, indipendente dalla principale, o spiega perché il gioco non
    si può giocare a mano (`parent` serve solo a questo avviso)."""
    from PyQt6.QtWidgets import QMessageBox
    from ui.finestre import mostra_indipendente
    motivo = motivo_non_giocabile(modulo)
    if motivo:
        QMessageBox.information(parent, tr("Gioca una partita"), motivo)
        return None
    finestra = FinestraGioca(copia_isolata(modulo))
    finestra.registra = True
    mostra_indipendente(finestra)
    return finestra
