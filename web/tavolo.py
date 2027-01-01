"""
web/tavolo.py
=============
Il tavolo della scheda Partita per il browser: gli snapshot di un replay diventano
elenchi di carte già posizionate, con la stessa misura che sceglie l'applicazione
(``ui/scala_tavolo.py``). Il browser le disegna e basta.

Ogni mossa è ``{"mossa": testo, "nodi": [...]}``; ogni nodo è
``["c", x, y, carta, rossa, stato, angolo, coricata, conta, conta_tutte]`` (stato: 0 posto vuoto,
1 carta libera, 2 carta non giocabile; ``conta_tutte`` è il numero da scrivere con l'opzione
«Numero di carte su tutte le pile») oppure ``["n", x, y, etichetta, valore]`` per i
contatori. Le coordinate sono quelle dell'area disegnata, la misura della carta è comune.
"""
import math

from core.layout_manager import LayoutManager
from core.lingua import tr
from ui import scala_tavolo
from ui.scala_tavolo import CARTA_H, CARTA_W, CONTATORE_H, CONTATORE_W

#: misure ammesse per l'area del tavolo chiesta dal browser
AREA_MINIMA, AREA_MASSIMA = (600, 240), (2600, 1600)


def _nodo(n: dict, z: float, dx: float, dy: float) -> list:
    x, y = round(dx + n.get("x", 0) * z, 1), round(dy + n.get("y", 0) * z, 1)
    if n.get("tipo") == "contatore":
        return ["n", x, y, tr(str(n.get("label", ""))), n.get("valore", 0)]
    carta = n.get("carta")
    sempre, tutte = n.get("conta", 0), n.get("conta", 0) or n.get("carte", 0)
    return ["c", x, y, "" if carta is None else str(carta), int(n.get("colore") == "red"),
            0 if n.get("vuoto") else 1 if n.get("cliccabile", True) else 2,
            n.get("angolo") or 0, int(bool(n.get("coricata"))),
            *(q if q and q > 1 else 0 for q in (sempre, tutte))]


def _orologio(snap: dict, larghezza: int, altezza: int) -> list:
    """D_Orologio scritto a mano: dodici carte in cerchio, tallone e pescata al centro."""
    sopra = 35
    cx, cy = larghezza / 2, (altezza + sopra) / 2
    r = min(larghezza, altezza - sopra) * 0.38
    z = _fattore_orologio(larghezza, altezza)
    w, h = CARTA_W * z, CARTA_H * z

    def carta(x, y, testo, vuota):
        testo = "" if vuota or testo is None else str(testo)
        return ["c", round(x, 1), round(y, 1), testo, int(testo[-1:] in ("♥", "♦")),
                0 if vuota else 1, 0, 0, 0, 0]

    nodi = []
    ore, eliminate = snap.get("orologio", []), snap.get("eliminate", [])
    for i in range(12):
        a = math.radians(90 - i * 30)
        nodi.append(carta(cx + r * math.cos(a) - w / 2, cy - r * math.sin(a) - h / 2,
                          ore[i] if i < len(ore) else "?", bool(i < len(eliminate) and eliminate[i])))
    tallone, pescata = snap.get("tallone_n", 0), snap.get("pescata", [])
    nodi.append(carta(cx - w - 6, cy - h / 2, "##", not tallone))
    nodi[-1][8:] = [tallone if tallone > 1 else 0] * 2
    nodi.append(carta(cx + 6, cy - h / 2, pescata[-1] if pescata else "", not pescata))
    nodi[-1][8:] = [len(pescata) if len(pescata) > 1 else 0] * 2
    return nodi


def _fattore_orologio(larghezza, altezza) -> float:
    return max(1.0, min(scala_tavolo.SCALA_MAX, min(larghezza, altezza - 35) / 420))


def prepara(snapshots: list, larghezza: int, altezza: int) -> dict:
    """Il replay intero, pronto da disegnare in un'area larghezza × altezza."""
    larghezza = max(AREA_MINIMA[0], min(int(larghezza), AREA_MASSIMA[0]))
    altezza = max(AREA_MINIMA[1], min(int(altezza), AREA_MASSIMA[1]))
    build = LayoutManager().build
    a_zone = [s for s in snapshots if "zones" in s]
    mosse = []
    if a_zone:
        scala = scala_tavolo.calcola(build, a_zone, larghezza, altezza)
        z, dx, dy = scala.fattore, scala.dx, scala.dy
        disegni = [build(s, *scala.tela) for s in a_zone]
        passo = max(1, len(disegni) // 40)
        campione = disegni[::passo] + disegni[-1:]
        posti = {}          # il posto libero dei contatori si cerca una volta per disposizione
        for snap, nodi in zip(a_zone, disegni):
            contatori = [n for n in nodi if n.get("tipo") == "contatore"]
            if contatori:
                chiave = tuple((n.get("x", 0), n.get("y", 0)) for n in contatori)
                if chiave not in posti:
                    posti[chiave] = [(n["x"], n["y"]) for n in scala_tavolo.sposta_contatori(contatori, campione)]
                nodi = ([n for n in nodi if n.get("tipo") != "contatore"]
                        + [dict(n, x=x, y=y) for n, (x, y) in zip(contatori, posti[chiave])])
            mosse.append({"mossa": tr(str(snap.get("mossa", ""))),
                          "nodi": [_nodo(n, z, dx, dy) for n in nodi if n.get("visibile", True)]})
    else:
        z = _fattore_orologio(larghezza, altezza)
        for snap in snapshots:
            if "orologio" in snap:
                mosse.append({"mossa": f"{snap.get('mossa', '')}  ·  giro {snap.get('n_ricicli', 0) + 1}, "
                                       f"scarti {snap.get('scarti_n', 0)}, rimaste {snap.get('rimaste', 12)}",
                              "nodi": _orologio(snap, larghezza, altezza)})
    # la tela si allunga se una pila scende sotto l'area visibile
    w, h = CARTA_W * z, CARTA_H * z
    basso = max((n[2] + (CONTATORE_H * z if n[0] == "n" else h) for m in mosse for n in m["nodi"]), default=0)
    destra = max((n[1] + (CONTATORE_W * z if n[0] == "n" else h if n[7] else w)
                  for m in mosse for n in m["nodi"]), default=0)
    return {"larghezza": max(larghezza, round(destra + 8)), "altezza": max(altezza, round(basso + 12)),
            "carta": [round(w, 1), round(h, 1)], "contatore": [round(CONTATORE_W * z, 1), round(CONTATORE_H * z, 1)],
            "mosse": mosse}
