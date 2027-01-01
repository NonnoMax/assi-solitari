"""Effetti speciali del tavolo della partita a mano («Gioca una partita…»).

- `Esplosione`: una carta che sparisce dal tavolo va in pezzi, con un lampo e delle scintille;
- `Distribuzione`: a inizio partita le carte partono dal tallone (o dall'alto del tavolo) e
  raggiungono una dopo l'altra il loro posto;
- `Volo`: le carte spostate con il doppio clic (o pescate dal tallone) volano fino alla pila
  dove arrivano.

Gli effetti non fermano la partita: la posizione nuova è già quella del gioco e gli effetti
si disegnano sopra il tavolo, finché durano. `EffettiTavolo` li tiene, li fa avanzare con un
timer e chiede al tavolo di ridisegnarsi. Le carte si disegnano con la funzione data
(`disegna(p, rettangolo, carta, coperta)`), la stessa del tavolo."""

import math
import random
import time

from PyQt6.QtCore import QObject, QPointF, QRectF, QTimer, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap

from ui.palette import AMBER, WARN, mescola

#: millisecondi tra un fotogramma e l'altro
_PASSO_MS = 16


def _dolce(t: float) -> float:
    """Accelera e rallenta (ease-in-out cubica)."""
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


class _Effetto:
    DURATA = 0.5

    def __init__(self):
        self.inizio = time.monotonic()

    def avanzamento(self) -> float:
        return min(1.0, (time.monotonic() - self.inizio) / self.DURATA)

    def finito(self) -> bool:
        return self.avanzamento() >= 1.0

    def nascoste(self) -> set:
        """Le carte del tavolo (chiave, indice) da non disegnare mentre l'effetto dura."""
        return set()

    def disegna(self, p: QPainter):
        raise NotImplementedError


class Esplosione(_Effetto):
    """La carta va in pezzi: i pezzi volano via ruotando e cadono, svanendo."""
    DURATA = 0.9
    COLONNE, RIGHE = 4, 5

    def __init__(self, rettangolo: QRectF, carta, coperta, disegna, dpr: float = 1.0, ritardo: float = 0.0):
        super().__init__()
        self.inizio += ritardo
        self.r = QRectF(rettangolo)
        w, h = self.r.width(), self.r.height()
        # la carta disegnata una volta su un'immagine, poi tagliata a pezzi
        self.img = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        self.img.setDevicePixelRatio(dpr)
        self.img.fill(Qt.GlobalColor.transparent)
        pi = QPainter(self.img)
        pi.setRenderHint(QPainter.RenderHint.Antialiasing)
        disegna(pi, QRectF(0, 0, w, h), carta, coperta)
        pi.end()
        self.dpr = dpr
        c = self.r.center()
        pw, ph = w / self.COLONNE, h / self.RIGHE
        self.pezzi = []
        for riga in range(self.RIGHE):
            for col in range(self.COLONNE):
                sorgente = QRectF(col * pw, riga * ph, pw, ph)
                centro = QPointF(self.r.left() + (col + 0.5) * pw, self.r.top() + (riga + 0.5) * ph)
                dx, dy = centro.x() - c.x(), centro.y() - c.y()
                d = math.hypot(dx, dy) or 1
                v = random.uniform(160, 420)
                self.pezzi.append({
                    "sorgente": sorgente, "centro": centro,
                    "v": QPointF(dx / d * v + random.uniform(-60, 60),
                                 dy / d * v - random.uniform(80, 240)),
                    "rot": random.uniform(-600, 600),
                })
        colori = [QColor(AMBER), QColor(WARN), QColor(mescola(AMBER, WARN, 0.5))]
        self.scintille = []
        for _ in range(18):
            a = random.uniform(0, 2 * math.pi)
            v = random.uniform(220, 560)
            self.scintille.append((QPointF(math.cos(a) * v, math.sin(a) * v - 120),
                                   random.uniform(1.5, 3.5), random.choice(colori)))

    def disegna(self, p: QPainter):
        t = self.avanzamento()
        if t <= 0:          # non ancora iniziata (esplosioni a catena): la carta resta lì
            p.drawPixmap(self.r, self.img, QRectF(self.img.rect()))
            return
        s = t * self.DURATA                 # secondi trascorsi
        gravita = 900
        c = self.r.center()
        p.save()
        # lampo: un alone chiaro che si allarga e svanisce subito
        if t < 0.25:
            k = t / 0.25
            lampo = QColor(AMBER)
            lampo.setAlphaF(0.45 * (1 - k))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(lampo)
            raggio = max(self.r.width(), self.r.height()) * (0.5 + 0.6 * k)
            p.drawEllipse(c, raggio, raggio)
        # pezzi della carta
        p.setOpacity(max(0.0, 1 - t ** 1.6))
        for pz in self.pezzi:
            x = pz["centro"].x() + pz["v"].x() * s
            y = pz["centro"].y() + pz["v"].y() * s + gravita * s * s / 2
            src = pz["sorgente"]
            p.save()
            p.translate(x, y)
            p.rotate(pz["rot"] * s)
            p.drawPixmap(QRectF(-src.width() / 2, -src.height() / 2, src.width(), src.height()), self.img,
                         QRectF(src.left() * self.dpr, src.top() * self.dpr,
                                src.width() * self.dpr, src.height() * self.dpr))
            p.restore()
        # scintille
        p.setPen(Qt.PenStyle.NoPen)
        p.setOpacity(max(0.0, 1 - t / 0.7) if t < 0.7 else 0.0)
        for v, raggio, colore in self.scintille:
            p.setBrush(colore)
            p.drawEllipse(QPointF(c.x() + v.x() * s, c.y() + v.y() * s + gravita * s * s / 3),
                          raggio, raggio)
        p.restore()


class Volo(_Effetto):
    """Le carte volano dal posto di prima a quello nuovo, con un piccolo arco; intanto la
    carta d'arrivo sul tavolo non si disegna."""
    DURATA = 0.32

    def __init__(self, carte, disegna, sotto=()):
        """carte: [(carta, coperta, da QRectF, a QRectF, (chiave, indice) d'arrivo o None)];
        sotto: [(carta, coperta, QRectF)] carte di prima delle pile d'arrivo di cui si vede
        solo la cima, da mostrare finché le carte non arrivano."""
        super().__init__()
        self.carte = carte
        self.sotto = list(sotto)
        self.disegna_carta = disegna
        # più carte insieme: partono una dopo l'altra
        self.scaglione = min(0.05, 0.3 / max(1, len(carte)))
        self.DURATA = Volo.DURATA + self.scaglione * (len(carte) - 1)

    def nascoste(self) -> set:
        return {arrivo for *_, arrivo in self.carte if arrivo is not None}

    def disegna(self, p: QPainter):
        s = (time.monotonic() - self.inizio)
        for carta, coperta, r in self.sotto:
            self.disegna_carta(p, r, carta, coperta)
        for j, (carta, coperta, da, a, _) in enumerate(self.carte):
            t = max(0.0, min(1.0, (s - j * self.scaglione) / Volo.DURATA))
            e = _dolce(t)
            x = da.left() + (a.left() - da.left()) * e
            y = da.top() + (a.top() - da.top()) * e
            # arco verso l'alto, più alto per i voli lunghi
            dist = math.hypot(a.left() - da.left(), a.top() - da.top())
            y -= math.sin(math.pi * t) * min(da.height() * 0.6, dist * 0.15)
            scala = 1 + 0.08 * math.sin(math.pi * t)
            w, h = da.width() * scala, da.height() * scala
            r = QRectF(x - (w - da.width()) / 2, y - (h - da.height()) / 2, w, h)
            if 0 < t < 1:   # ombra sotto la carta in volo
                p.save()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 70))
                p.drawRoundedRect(r.translated(4, 6), 6, 6)
                p.restore()
            self.disegna_carta(p, r, carta, coperta)


class Distribuzione(_Effetto):
    """La distribuzione iniziale: ogni carta del tavolo parte dal mazzo e vola al suo posto,
    un giro alla volta (prima la carta in fondo a ogni pila). Posti e carte si leggono dal
    tavolo mentre si disegna, così vale per qualunque disposizione e segue la finestra; il
    tempo parte dal primo disegno (la finestra può non essere ancora aperta)."""
    VOLO = 0.22          # secondi di volo di una carta
    PASSO = 0.035        # tra la partenza di una carta e della successiva
    TOTALE = 1.8         # le partenze stanno tutte in questo tempo

    def __init__(self, tavolo, disegna):
        self.tavolo = tavolo
        self.disegna_carta = disegna
        self.inizio = None
        self.ritardi = {}        # (chiave, indice) → quando parte

    def _trascorso(self) -> float:
        if self.inizio is None:
            tav = self.tavolo
            carte = [(k, i) for _, k, i, _ in tav._carte if tav.f.tipo_zona(k) != "pila_coperta"]
            carte.sort(key=lambda c: c[1])      # stabile: a parità di giro l'ordine delle pile
            passo = min(self.PASSO, self.TOTALE / max(1, len(carte)))
            self.ritardi = {c: n * passo for n, c in enumerate(carte)}
            self.inizio = time.monotonic()
        return time.monotonic() - self.inizio

    def finito(self) -> bool:
        if self.inizio is None:
            return False
        return self._trascorso() >= max(self.ritardi.values(), default=0) + self.VOLO

    def nascoste(self) -> set:
        s = self._trascorso()
        return {c for c, ritardo in self.ritardi.items() if s < ritardo + self.VOLO}

    def _mazzo(self) -> QRectF:
        tav = self.tavolo
        for k, r in tav._posti.items():
            if tav.f.tipo_zona(k) == "pila_coperta":
                return r
        return QRectF((tav.width() - tav.cw) / 2, 8, tav.cw, tav.ch)

    def disegna(self, p: QPainter):
        s = self._trascorso()
        tav = self.tavolo
        mazzo = self._mazzo()
        in_volo, restano = [], None
        for r, k, i, coperta in tav._carte:
            ritardo = self.ritardi.get((k, i))
            if ritardo is None or s >= ritardo + self.VOLO:
                continue
            if s < ritardo:
                restano = tav.f.pile[k][i]
            else:
                in_volo.append((ritardo, r, tav.f.pile[k][i], coperta))
        if restano is not None:              # il mazzo ancora da dare
            self.disegna_carta(p, mazzo, restano, True)
        for ritardo, a, carta, coperta in sorted(in_volo, key=lambda v: v[0]):
            e = _dolce((s - ritardo) / self.VOLO)
            r = QRectF(mazzo.left() + (a.left() - mazzo.left()) * e,
                       mazzo.top() + (a.top() - mazzo.top()) * e, a.width(), a.height())
            self.disegna_carta(p, r, carta, coperta)


class EffettiTavolo(QObject):
    """Gli effetti in corso su un tavolo: li fa avanzare e li disegna sopra le carte."""

    def __init__(self, tavolo):
        super().__init__(tavolo)
        self.tavolo = tavolo
        self.effetti = []
        self.timer = QTimer(self)
        self.timer.setInterval(_PASSO_MS)
        self.timer.timeout.connect(self._passo)

    def aggiungi(self, effetto: _Effetto):
        self.effetti.append(effetto)
        if not self.timer.isActive():
            self.timer.start()
        self.tavolo.update()

    def finisci_voli(self):
        """Toglie i voli in corso (la posizione cambia di nuovo: le carte d'arrivo non
        sono più quelle)."""
        self.effetti = [e for e in self.effetti if not isinstance(e, (Volo, Distribuzione))]

    def distribuendo(self) -> bool:
        return any(isinstance(e, Distribuzione) for e in self.effetti)

    def nascoste(self) -> set:
        out = set()
        for e in self.effetti:
            out |= e.nascoste()
        return out

    def disegna(self, p: QPainter):
        # prima le esplosioni, poi i voli (sopra)
        for e in sorted(self.effetti, key=lambda e: isinstance(e, (Volo, Distribuzione))):
            e.disegna(p)

    def _passo(self):
        self.effetti = [e for e in self.effetti if not e.finito()]
        if not self.effetti:
            self.timer.stop()
        self.tavolo.update()
