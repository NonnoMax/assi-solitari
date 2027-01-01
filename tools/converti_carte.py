"""
tools/converti_carte.py
=======================
Converte in PNG un mazzo di carte SVG e lo aggiunge alla libreria dei mazzi
(``ui/carte/<id>/``, vedi ``ui/mazzi_carte.py``) usata dalla finestra
«Gioca una partita…». I file prendono i nomi del programma:
``<valore><seme>.png`` con valore 1–10, J, Q, K e seme c, q, f, p
(cuori, quadri, fiori, picche), più ``dorso.png`` se si passa ``--dorso``;
``mazzo.json`` raccoglie nome, autore, fonte, licenza e proporzione.

Nomi delle SVG riconosciuti da soli (``--schema`` per sceglierne uno):

* ``knoll``: ``AS.svg``, ``10H.svg`` (github.com/notpeter/vector-playing-cards);
* ``fomin``: ``English_pattern_ace_of_spades.svg`` (Wikimedia Commons);
* ``austin``: ``ace of spades.svg`` (github.com/AustinGabriel/Public-Domain-and-CC0-Playing-Cards).

Uso::

    .venv/bin/python -m tools.converti_carte <cartella SVG> --mazzo inglese \\
        --nome "Inglese (Fomin)" --autore "..." --fonte URL --licenza CC0 [--dorso dorso.svg]

Le SVG sono pesanti e lente da disegnare: i PNG (larghezza 250 px, compressione
massima) bastano per il tavolo e il programma li scala.
"""
import argparse
import json
import os
import sys

from ui.mazzi_carte import CARTELLA_MAZZI_UTENTE

#: seme del programma → (lettera, nome inglese) nei file SVG
SEMI_SVG = {"c": ("H", "hearts"), "q": ("D", "diamonds"), "f": ("C", "clubs"), "p": ("S", "spades")}
#: valore del programma → (rango breve, nome inglese) nei file SVG
VALORI_SVG = {"1": ("A", "ace"), **{str(v): (str(v), str(v)) for v in range(2, 11)},
              "J": ("J", "jack"), "Q": ("Q", "queen"), "K": ("K", "king")}

#: schema dei nomi → funzione (valore, seme) → nome del file SVG
SCHEMI = {
    "knoll": lambda v, s: f"{VALORI_SVG[v][0]}{SEMI_SVG[s][0]}.svg",
    "fomin": lambda v, s: f"English_pattern_{VALORI_SVG[v][1]}_of_{SEMI_SVG[s][1]}.svg",
    "austin": lambda v, s: f"{VALORI_SVG[v][1]} of {SEMI_SVG[s][1]}.svg",
}



def riconosci_schema(sorgente: str) -> str | None:
    """Lo schema dei nomi di cui c'è l'asso di picche nella cartella."""
    for nome, schema in SCHEMI.items():
        if os.path.exists(os.path.join(sorgente, schema("1", "p"))):
            return nome
    return None


def _renderer(svg: str):
    from PyQt6.QtSvg import QSvgRenderer
    r = QSvgRenderer(svg)
    return r if r.isValid() else None


def _dimensioni(r) -> tuple[float, float]:
    """Larghezza e altezza dell'SVG (viewBox se c'è: width="100%" non dà misure)."""
    vb = r.viewBoxF()
    if vb.width() > 0 and vb.height() > 0:
        return vb.width(), vb.height()
    d = r.defaultSize()
    return d.width(), d.height()


def _salva_png(r, file: str, larghezza: int):
    from PyQt6.QtCore import Qt, QRectF
    from PyQt6.QtGui import QImage, QPainter
    w, h = _dimensioni(r)
    altezza = round(larghezza * h / w)
    img = QImage(larghezza, altezza, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    r.render(p, QRectF(0, 0, larghezza, altezza))
    p.end()
    img.save(file, "PNG", 0)  # 0 = massima compressione


def converti(sorgente: str, destinazione: str, larghezza: int = 250, schema: str | None = None,
             dorso: str | None = None, dati: dict | None = None) -> int:
    """Converte le 52 carte (e il dorso) in destinazione e scrive mazzo.json.
    Restituisce quante carte ha scritto."""
    from PyQt6.QtGui import QGuiApplication
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    schema = schema or riconosci_schema(sorgente)
    if schema not in SCHEMI:
        print(f"nomi dei file non riconosciuti in {sorgente} (schemi: {', '.join(SCHEMI)})")
        return 0
    os.makedirs(destinazione, exist_ok=True)
    scritte, proporzione = 0, None
    for v in VALORI_SVG:
        for s in SEMI_SVG:
            svg = os.path.join(sorgente, SCHEMI[schema](v, s))
            r = _renderer(svg)
            if r is None:
                print(f"manca o non valida: {svg}")
                continue
            if proporzione is None:
                w, h = _dimensioni(r)
                proporzione = round(h / w, 3)
            _salva_png(r, os.path.join(destinazione, f"{v}{s}.png"), larghezza)
            scritte += 1
    file_dorso = None
    if dorso:
        r = _renderer(dorso)
        if r is None:
            print(f"dorso non valido: {dorso}")
        else:
            file_dorso = "dorso.png"
            _salva_png(r, os.path.join(destinazione, file_dorso), larghezza)
    meta = {"nome": os.path.basename(destinazione), "autore": "", "fonte": "", "licenza": "",
            "note": ""}
    meta.update({k: v for k, v in (dati or {}).items() if v})
    meta["proporzione"] = proporzione or 1.4
    meta["dorso"] = file_dorso
    with open(os.path.join(destinazione, "mazzo.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return scritte


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("sorgente", help="cartella con le 52 SVG")
    ap.add_argument("--mazzo", required=True, help="id del mazzo: cartella ui/carte/<id>")
    ap.add_argument("--nome", help="nome mostrato nella scelta del mazzo")
    ap.add_argument("--autore", default="")
    ap.add_argument("--fonte", default="", help="indirizzo da cui vengono le SVG")
    ap.add_argument("--licenza", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--dorso", help="SVG del dorso (se manca lo disegna il programma)")
    ap.add_argument("--schema", choices=sorted(SCHEMI), help="nomi dei file (di solito riconosciuti)")
    ap.add_argument("--larghezza", type=int, default=250, help="larghezza dei PNG in pixel")
    a = ap.parse_args(argv)
    destinazione = os.path.join(CARTELLA_MAZZI_UTENTE, a.mazzo)
    n = converti(a.sorgente, destinazione, a.larghezza, a.schema, a.dorso,
                 {"nome": a.nome, "autore": a.autore, "fonte": a.fonte, "licenza": a.licenza,
                  "note": a.note})
    print(f"Scritte {n} carte in {os.path.relpath(destinazione)}")
    return 0 if n == 52 else 1


if __name__ == "__main__":
    sys.exit(main())
