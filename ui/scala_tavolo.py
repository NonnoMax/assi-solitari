"""
ui/scala_tavolo.py
==================
Quanto ingrandire il tavolo della scheda Partita.

I disegni dei tavoli (disegna_tavolo dei giochi) mettono carte di 48×64 pixel e
allargano le distanze secondo lo spazio che ricevono. Per avere carte grandi si
chiede al builder una disposizione più raccolta (un tavolo più piccolo, purché
nessuna carta ne copra altre più di prima) e la si ingrandisce, posizioni e
carte insieme, fino a riempire lo spazio disponibile.
"""
from dataclasses import dataclass

CARTA_W, CARTA_H = 48, 64
CONTATORE_W, CONTATORE_H = 56, 40      # più piccolo di una carta e mezza per lato

SCALA_MAX = 2.6
#: il tavolo sta tutto nello spazio visibile, in larghezza e in altezza; solo sotto
#: questa scala (finestra molto piccola, colonne lunghissime) si scorre
SCALA_MIN = 0.6

MARGINE = 12
MARGINE_ALTO = 32          # sopra c'è la riga con la mossa

#: mosse della partita usate per misurare il tavolo
CAMPIONI = 12


@dataclass
class Scala:
    tela: tuple             # (larghezza, altezza) da passare al builder
    fattore: float          # ingrandimento di posizioni e carte
    dx: float               # posizione sullo schermo = d + coordinata × fattore
    dy: float


def _visibili(nodi):
    return [n for n in nodi if n.get("visibile", True)]


def _ingombro(n):
    if n.get("coricata"):
        return n.get("x", 0), n.get("y", 0), CARTA_H, CARTA_W
    if n.get("tipo") == "contatore":
        return n.get("x", 0), n.get("y", 0), CONTATORE_W, CONTATORE_H
    return n.get("x", 0), n.get("y", 0), CARTA_W, CARTA_H


def posto_libero(x, y, w, h, occupati, limite_x, limite_y, passo=4, margine=2) -> tuple:
    """(x, y) più vicino a quello dato in cui un riquadro w × h non tocca gli occupati
    [(x, y, w, h)], dentro (0, 0)-(limite_x, limite_y); quello dato se è già libero o
    se non c'è posto."""
    def libero(a, b):
        return all(a + w + margine <= ox or ox + ow + margine <= a
                   or b + h + margine <= oy or oy + oh + margine <= b
                   for ox, oy, ow, oh in occupati)
    if libero(x, y):
        return x, y
    posti = ((a, b) for a in range(0, int(limite_x - w) + 1, passo)
             for b in range(0, int(limite_y - h) + 1, passo))
    return min((p for p in posti if libero(*p)),
               key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2, default=(x, y))


def sposta_contatori(nodi, partita) -> list:
    """I nodi con ogni contatore fuori da carte e posti di tutte le mosse in `partita`
    (liste di nodi): così non copre nulla e non salta da una mossa all'altra."""
    if not any(n.get("tipo") == "contatore" for n in nodi):
        return nodi
    occupati = {_ingombro(n) for mossa in partita for n in _visibili(mossa)
                if n.get("tipo") != "contatore"}
    limite_x = max((x + w for x, _, w, _ in occupati), default=0) + CONTATORE_W + 8
    limite_y = max((y + h for _, y, _, h in occupati), default=0) + CONTATORE_H + 8
    out = []
    for n in nodi:
        if n.get("tipo") == "contatore":
            x, y = posto_libero(*_ingombro(n), occupati, limite_x, limite_y)
            n = dict(n, x=x, y=y)
            occupati.add(_ingombro(n))
        out.append(n)
    return out


def _sovrapposizione(nodi) -> float:
    """Area totale coperta da più carte (a coppie)."""
    posti = sorted((n.get("x", 0), n.get("y", 0)) for n in _visibili(nodi))
    area = 0.0
    for i, (x, y) in enumerate(posti):
        for x2, y2 in posti[i + 1:]:
            if x2 - x >= CARTA_W:
                break
            area += (CARTA_W - (x2 - x)) * max(0, CARTA_H - abs(y2 - y))
    return area


def calcola(build, snapshots: list, larghezza: int, altezza: int) -> Scala:
    """La scala per una partita intera, così le carte non cambiano misura da una
    mossa all'altra. build(snapshot, larghezza, altezza) → nodi."""
    passo = max(1, len(snapshots) // CAMPIONI)
    campione = snapshots[::passo] + snapshots[-1:]
    grande = (max(larghezza, 800), max(altezza, 600))
    limite = [_sovrapposizione(build(s, *grande)) * 1.01 + 1 for s in campione]

    migliore = None
    tele = [grande] + [(w, h) for w in (700, 600, 520, 440, 360, 280)
                       for h in (grande[1], 500, 400)]
    for tela in tele:
        riquadri = []
        for snap, massimo in zip(campione, limite):
            nodi = build(snap, *tela)
            if tela != grande and _sovrapposizione(nodi) > massimo:
                break
            riquadri += [_ingombro(n) for n in _visibili(nodi)]
        else:
            if not riquadri:
                continue
            x0 = min(x for x, _, _, _ in riquadri)
            y0 = min(y for _, y, _, _ in riquadri)
            w = max(x + lw for x, _, lw, _ in riquadri) - x0
            h = max(y + lh for _, y, _, lh in riquadri) - y0
            per_larghezza = (larghezza - 2 * MARGINE) / w
            per_altezza = (altezza - MARGINE_ALTO - MARGINE) / h
            fattore = max(min(per_larghezza, per_altezza, SCALA_MAX), SCALA_MIN)
            # a parità di ingrandimento, la disposizione che sta tutta nello schermo
            voto = (round(fattore, 2), min(per_altezza, fattore))
            if migliore is None or voto > migliore[0]:
                dx = max(MARGINE, (larghezza - w * fattore) / 2) - x0 * fattore
                dy = MARGINE_ALTO - y0 * fattore
                migliore = (voto, Scala(tela, fattore, dx, dy))
    return migliore[1] if migliore else Scala(grande, 1.0, 0, 0)
