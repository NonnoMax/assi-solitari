"""
Spiegazione e disegno delle disposizioni delle pile (campo «disposizione» di una zona).

Un'unica fonte per il tooltip della tendina nel wizard (`tooltip_html`) e per la
documentazione: ``python -m ui.immagini_disposizioni`` riscrive le immagini in
``docs/source/_static/disposizioni/`` e ``docs/source/disposizioni.inc``.
I posti delle pile vengono da core/geometria.py, come sul tavolo.
"""

import base64
import os
import sys

from PyQt6.QtCore import Qt, QRectF, QBuffer, QByteArray, QIODevice
from PyQt6.QtGui import QImage, QPainter, QColor, QPen, QFont

from core import geometria, percorsi
from core.lingua import testi, tr

LARGA, ALTA = 260, 180
_CW, _CH = 18, 25

#: chiave → (nome, spiegazione)
SPIEGAZIONI = testi({
    "normale": ("normale", "La disposizione prevista dal tipo di zona: per esempio le colonne "
                "affiancate con le carte a ventaglio verso il basso, o la griglia a file e colonne."),
    "croce": ("croce", "Quattro pile nelle braccia di una croce, nell'ordine alto, destra, basso, "
              "sinistra, attorno al centro di una stella (una zona «stella:0»)."),
    "angoli": ("angoli", "Quattro pile agli angoli dello stesso quadrato della croce (di solito le basi)."),
    "stella:0": ("stella:0", "Il centro della stella: una pila sola, con gli anelli attorno."),
    "stella": ("stella:N", "Le pile sull'anello N attorno al centro di una stella: angoli e metà "
               "dei lati di un quadrato. Più zone «stella» sono anelli concentrici con lo stesso "
               "centro; sull'anello 1, nove pile formano una griglia 3×3."),
    "serpente": ("serpente", "Le carte una alla volta da sinistra a destra senza sovrapporsi; al "
                 "bordo si scende sotto l'ultima e si torna indietro."),
    "due_colonne": ("due_colonne", "Solo per «griglia»: la prima metà delle pile in una colonna a "
                    "destra, l'altra in una colonna a sinistra; in mezzo restano le basi."),
    "specchio": ("specchio", "Solo per «righe»: le file a coppie ai due lati del centro; le "
                 "dispari (1ª, 3ª…) si aprono verso sinistra, le pari verso destra."),
    "triangolo": ("triangolo", "Solo per «griglia»: file sempre più corte e centrate, la più lunga "
                  "in alto (i 10 birilli del bowling: 4, 3, 2, 1)."),
    "celle": ("celle:x,y;x,y;…", "Ogni pila al posto scritto, come colonna,riga (anche a metà): "
              "piramidi, croci, quadrati. Di ogni pila si vede la cima. Una zona «celle» disegnata "
              "dentro un'altra usa la stessa griglia di posti."),
    "trapunta": ("trapunta", "Solo per «griglia»: carte alternate in piedi e coricate a scacchiera, "
                 "incastrate tra loro; la prima in alto a sinistra è in piedi."),
    "orologio": ("orologio", "Solo per «circolare»: le pile sono le ore (la prima è l'ora 1) e "
                 "l'ultima sta al centro."),
    "ore": ("ore", "Solo per «circolare»: tutte le pile sono le ore, la prima è l'ora 1 e "
            "l'ultima è in alto; il centro è libero per un'altra zona."),
    "cerchio": ("cerchio", "Solo per «circolare»: le pile su un cerchio dal diametro che si disegna "
                "nel Designer, la prima in alto e poi in senso orario. Le carte restano della misura "
                "normale e possono sovrapporsi; due cerchi concentrici (Aldebaran) hanno le carte "
                "sugli stessi raggi."),
    "arco": ("arco", "Solo per «cornice»: le pile su un arco, dalla prima in basso a sinistra, "
             "su per la curva e giù fino all'ultima in basso a destra; sotto l'arco restano le "
             "zone disegnate dentro (Archway, La Chatelaine)."),
})

#: valore disegnato nella documentazione per le voci con un parametro
ESEMPI = {"stella": "stella:2",
          "celle": "celle:1,0;0,1;2,1;0,2;2,2;1,3"}


def chiave(testo) -> str:
    """La voce di SPIEGAZIONI per il testo scritto nel campo ("" = non valido)."""
    testo = str(testo or "").replace(" ", "")
    if testo in ("", "normale"):
        return "normale"
    if testo in SPIEGAZIONI and testo not in ("stella", "celle"):
        return testo
    try:
        tipo, _ = geometria.leggi_disposizione(testo)
    except ValueError:
        return ""
    return tipo if tipo in SPIEGAZIONI else ""


def _disegno(p: QPainter, testo: str, k: str):
    """Le carte della disposizione, numerate nell'ordine delle pile."""
    from ui.gioca_partita import FELTRO_SCURO, NERO_CARTA

    cx, cy = LARGA / 2, ALTA / 2
    carta_f = QColor("#fbfbf7")

    def carta(x, y, n=None, w=_CW, h=_CH):
        r = QRectF(x, y, w, h)
        p.setPen(QPen(QColor("#6d6d6d"), 1))
        p.setBrush(carta_f)
        p.drawRoundedRect(r, 2.5, 2.5)
        if n is not None:
            p.setPen(QColor(NERO_CARTA))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(n))

    def vuoto(x, y, w=_CW, h=_CH):
        """Posto per un'altra zona (le basi, il centro)."""
        p.setPen(QPen(QColor("#8fc79a"), 1.2, Qt.PenStyle.DashLine))
        p.setBrush(QColor(FELTRO_SCURO))
        p.drawRoundedRect(QRectF(x, y, w, h), 2.5, 2.5)

    def a_posti(posti, px, py):
        """Carte ai posti (colonna, riga), centrate nel disegno."""
        x0, y0 = min(x for x, _ in posti), min(y for _, y in posti)
        largo = (max(x for x, _ in posti) - x0) * px + _CW
        alto = (max(y for _, y in posti) - y0) * py + _CH
        s = min(1.0, (LARGA - 16) / largo, (ALTA - 16) / alto)
        for i, (x, y) in enumerate(posti):
            carta(cx - largo * s / 2 + (x - x0) * px * s, cy - alto * s / 2 + (y - y0) * py * s,
                  i + 1, _CW * s, _CH * s)

    if k == "normale":
        for i in range(5):
            for j in range(3):
                carta(cx - 70 + i * 30, 45 + j * 9, i + 1 if j == 2 else None, 20, 28)
    elif k in ("croce", "angoli"):
        vuoto(cx - _CW / 2, cy - _CH / 2)
        for i, (x, y) in enumerate(geometria.FIGURE[k]):
            carta(cx - _CW / 2 + x * 34, cy - _CH / 2 + y * 40, i + 1)
    elif k in ("stella:0", "stella"):
        anello = 0 if k == "stella:0" else max(1, geometria.leggi_disposizione(testo)[1])
        massimo = max(1, anello)
        uno = geometria.misura_stella(massimo, 1, 1.4)
        cw = min(_CW, (LARGA - 16) / uno[0], (ALTA - 16) / uno[1])
        ch = cw * 1.4
        larga, alta = geometria.misura_stella(massimo, cw, ch)
        for a in range(massimo + 1):
            quante = 1 if a == 0 else 8
            posti = geometria.stella_in_rettangolo(a, quante, massimo, cx - larga / 2,
                                                   cy - alta / 2, larga, alta, cw, ch)
            for i, (x, y) in enumerate(posti):
                if a == anello:
                    carta(x, y, i + 1, cw, ch)
                else:
                    vuoto(x, y, cw, ch)
    elif k == "serpente":
        for i, (x, y) in enumerate(geometria.serpente(22, 20, 25, LARGA - 40, _CW, _CH, 6)):
            carta(x, y, i + 1)
    elif k == "due_colonne":
        for i in range(8):
            carta(cx + 40 if i < 4 else cx - 40 - _CW, 24 + (i % 4) * 34, i + 1)
        for j in range(4):
            vuoto(cx - _CW / 2, 24 + j * 34)
    elif k == "specchio":
        for j in range(4):
            vuoto(cx - _CW / 2, 24 + j * 34)
        for i in range(8):
            verso = -1 if i % 2 == 0 else 1
            x = cx + verso * 18 - (_CW if verso < 0 else 0)
            for c in range(5):
                carta(x + verso * c * 10, 24 + (i // 2) * 34, i + 1 if c == 4 else None)
    elif k == "triangolo":
        a_posti(geometria.posti_triangolo(10), _CW + 6, _CH + 4)
    elif k == "celle":
        a_posti(list(geometria.leggi_disposizione(testo)[1]), _CW + 6, _CH + 4)
    elif k == "trapunta":
        w, h = 16, 22
        passo = (w + h) / 2 + 2
        for i in range(30):
            riga, col = divmod(i, 6)
            lw, lh = (w, h) if (riga + col) % 2 == 0 else (h, w)
            carta(cx + (col - 2.5) * passo - lw / 2, cy + (riga - 2) * passo - lh / 2,
                  i + 1, lw, lh)
    elif k == "arco":
        for i, (x, y) in enumerate(geometria.arco_in_rettangolo(13, 14, 12, LARGA - 28, ALTA - 30,
                                                                16, 22)):
            carta(x, y, i + 1, 16, 22)
        for i in range(4):
            vuoto(cx - 46 + i * 24, cy + 8, 16, 22)
    elif k == "cerchio":                        # due cerchi concentrici, le carte sugli stessi raggi
        for r, a, b in ((70, 14, 20), (38, 14, 20)):
            for i in range(8):
                c, s = geometria.posto_in_cerchio(i, 8, False)
                carta(cx + r * c - a / 2, cy + r * s - b / 2, i + 1, a, b)
    else:                                       # orologio, ore
        n = 13 if k == "orologio" else 12
        for i in range(n):
            c, s = geometria.posto_in_cerchio(i, n, k)
            carta(cx + 68 * c - 7, cy + 68 * s - 10, i + 1, 14, 20)
        if k == "ore":
            vuoto(cx - 7, cy - 10, 14, 20)


def immagine(testo) -> QImage:
    """Il disegno della disposizione scritta (voce con parametro vuota: l'esempio)."""
    from ui.gioca_partita import FELTRO

    k = chiave(testo)
    testo = str(testo or "").replace(" ", "")
    img = QImage(LARGA, ALTA, QImage.Format.Format_ARGB32)
    img.fill(QColor(FELTRO))
    if not k:
        return img
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    f = QFont("DejaVu Sans")
    f.setPixelSize(8)
    f.setBold(True)
    p.setFont(f)
    _disegno(p, testo, k)
    p.end()
    return img


def tooltip_html(testo) -> str:
    """Spiegazione della voce scelta con il disegno, per il tooltip."""
    k = chiave(testo)
    if not k:
        return (tr("Disposizione non riconosciuta: si scrive stella:N, croce, angoli, serpente, "
                   "triangolo, specchio, due_colonne, trapunta, celle:x,y;…, orologio, ore, cerchio o arco."))
    nome, spiegazione = SPIEGAZIONI[k]
    if k in ("stella", "celle"):
        nome = str(testo).replace(" ", "")
    dati = QByteArray()
    buffer = QBuffer(dati)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    immagine(testo).save(buffer, "PNG")
    b64 = base64.b64encode(bytes(dati)).decode()
    return (f'<table width="{LARGA}"><tr><td><b>{nome}</b><br>{tr(spiegazione)}<br>'
            f'<i>{tr("Cambia solo il disegno, non le regole.")}</i></td></tr>'
            f'<tr><td><img src="data:image/png;base64,{b64}"></td></tr></table>')


def scrivi_documentazione() -> str:
    """Riscrive immagini e tabella della documentazione Sphinx; restituisce il file."""
    radice = os.path.join(percorsi.PROGRAMMA, "docs", "source")
    cartella = os.path.join(radice, "_static", "disposizioni")
    os.makedirs(cartella, exist_ok=True)
    righe = [".. Generato da «python -m ui.immagini_disposizioni»: non modificare a mano.", "",
             ".. list-table::", "   :header-rows: 1", "   :widths: 18 42 40", "",
             "   * - Voce", "     - Significato", "     - Disposizione"]
    for k, (nome, spiegazione) in SPIEGAZIONI.items():
        file = k.replace(":", "_") + ".png"
        immagine(ESEMPI.get(k, k)).save(os.path.join(cartella, file), "PNG")
        esempio = f" Nel disegno: ``{ESEMPI[k]}``." if k in ESEMPI else ""
        righe += [f"   * - ``{nome}``", f"     - {spiegazione}{esempio}",
                  f"     - .. image:: /_static/disposizioni/{file}",
                  f"          :alt: disposizione {nome}"]
    destinazione = os.path.join(radice, "disposizioni.inc")
    with open(destinazione, "w", encoding="utf-8") as f:
        f.write("\n".join(righe) + "\n")
    return destinazione


if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    print("Scritto", scrivi_documentazione())
