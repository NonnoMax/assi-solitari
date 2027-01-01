"""
ui/icone.py
================================
Icone disegnate dal programma, nei colori del tema: stessa misura e stesso
colore del testo su ogni sistema, senza dipendere dai simboli dei caratteri.
"""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from ui.palette import TEXT


def icona_disegnata(disegna) -> QIcon:
    """L'icona tracciata da `disegna(painter)` in un quadrato di 16; più chiara se spenta."""
    icona = QIcon()
    for modo, opacita in ((QIcon.Mode.Normal, 1.0), (QIcon.Mode.Disabled, 0.35)):
        immagine = QPixmap(48, 48)          # il triplo di 16: nitida anche sugli schermi densi
        immagine.fill(Qt.GlobalColor.transparent)
        p = QPainter(immagine)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(opacita)
        p.scale(3, 3)
        disegna(p)
        p.end()
        icona.addPixmap(immagine, modo)
    return icona


def _tratto(p: QPainter):
    p.setPen(QPen(QColor(TEXT), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)


def _pieno(p: QPainter):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(TEXT))


def _punti(*coppie) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in coppie])


def _cestino(p: QPainter):
    _tratto(p)
    p.drawLine(QPointF(2.5, 4), QPointF(13.5, 4))
    p.drawPolyline(_punti((6, 4), (6, 2), (10, 2), (10, 4)))
    p.drawPolyline(_punti((3.8, 4), (4.6, 14), (11.4, 14), (12.2, 4)))
    for x in (6.8, 9.2):
        p.drawLine(QPointF(x, 6.8), QPointF(x, 11.3))


def _matita(p: QPainter):
    _tratto(p)
    p.drawPolygon(_punti((2.2, 13.8), (3, 10.4), (10.8, 2.6), (13.4, 5.2), (5.6, 13)))
    p.drawLine(QPointF(9, 4.4), QPointF(11.6, 7))


def _avvia(p: QPainter):
    _pieno(p)
    p.drawPolygon(_punti((4, 2.5), (13, 8), (4, 13.5)))


def _salva(p: QPainter):
    _tratto(p)
    p.drawPolygon(_punti((2.2, 2.2), (11, 2.2), (13.8, 5), (13.8, 13.8), (2.2, 13.8)))
    p.drawPolyline(_punti((5, 2.2), (5, 5.8), (10, 5.8), (10, 2.2)))
    p.drawPolyline(_punti((4.6, 13.8), (4.6, 9), (11.4, 9), (11.4, 13.8)))


def _rigioca(p: QPainter):
    _tratto(p)
    arco = QPainterPath()
    cerchio = QRectF(2.8, 2.8, 10.4, 10.4)
    arco.arcMoveTo(cerchio, 40)
    arco.arcTo(cerchio, 40, 290)            # in senso antiorario, aperto verso destra
    p.drawPath(arco)
    _pieno(p)
    p.drawPolygon(_punti((14.4, 1.4), (14.4, 6.6), (9.4, 6)))


def _apri(p: QPainter):
    _tratto(p)
    p.drawPolygon(_punti((1.8, 3), (6, 3), (7.6, 5), (13.6, 5), (13.6, 13), (1.8, 13)))
    p.drawLine(QPointF(1.8, 7.4), QPointF(13.6, 7.4))


_DISEGNI = {"cestino": _cestino, "matita": _matita, "avvia": _avvia, "salva": _salva,
            "rigioca": _rigioca, "apri": _apri}


def icona(nome: str) -> QIcon:
    """L'icona `nome` (una chiave di _DISEGNI)."""
    return icona_disegnata(_DISEGNI[nome])
