"""
giochi/D_Edvige.py
==================
Logica del solitario 'Edvige' con supporto completo al Replay (tab PARTITA).

Snapshot chiavi: tipo, tableau (12 mazzetti), kappa, tallone_top, mossa, risolti.
"""

from typing import Callable, Optional
import itertools
import random
import time
from statistics import mean, stdev

from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, carta_str

PARTITA_TIPO = "edvige"

def rappresenta_edvige(tableau, kappa, tallone):
    linee = []
    linee.append(f"Tallone: {' '.join(carta_str(c) for c in tallone) if tallone else 'VUOTO'}")
    linee.append(f"Scarti Re (K): {' '.join(carta_str(c) for c in kappa) if kappa else 'NESSUNO'}")
    linee.append("-" * 40)
    for i, mazzetto in enumerate(tableau):
        carte_s = " ".join(carta_str(c) for c in mazzetto)
        valore_mzz = VALORI52[i]
        linee.append(f"Mazzetto {valore_mzz:2}: {carte_s}")
    return "\n".join(linee)

GIOCO_INFO = {
    "nome": "D_Edvige",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso alla Donna, uno per mazzetto; i Re si scartano.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 mazzetti da 4 carte (48 in tutto), uno per ogni valore.\n"
        "- Carte coperte: tutte quelle dei mazzetti.\n"
        "- Tallone: 4 carte coperte.\n"
        "- Altre zone: carta in mano e Re scartati, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta in mano.\n"
        "- Eliminazioni: i Re, appena si trovano.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta in mano va scoperta sotto il mazzetto del suo valore e si prende quella in cima.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re scartato.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: ogni mazzetto ha le 4 carte del suo valore.\n"
        "- Sconfitta: il tallone è finito e almeno un mazzetto non è completo.\n"
        "- Risultato: mazzetti non completi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero",
            "min": 1, "max": DEFAULT_NMAX_PARTITE, "default": DEFAULT_N_PARTITE},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Mazzetti risolti", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("12 mazzetti (Asso-Regina) + pile Re | mazzetto risolto evidenziato con v")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {
                "nome": "tableau",
                "tipo": "colonne",
                "etichetta": "Tableau",
                "scoperte": True,
                "cima_attiva": True
            },
            {
                "nome": "tallone",
                "tipo": "pila",
                "etichetta": "Tallone"
            },
            {
                "nome": "kappa",
                "tipo": "pila",
                "etichetta": "Kappa"
            },
            {
                "nome": "carta_in_mano",
                "tipo": "pila",
                "etichetta": "Carta"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Edvige",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class Edvige:
    def __init__(self, semi, valori, ok_mostra=True, mazzo_fisso=None):
        if mazzo_fisso:
            self.mazzo = [tuple(c) for c in mazzo_fisso]
        else:
            self.mazzo = list(itertools.product(valori, semi))
            random.shuffle(self.mazzo)

        self.num_mazzetti = len(valori) - 1
        self.VALORI = valori
        self.ok_mostra = ok_mostra
        self._mazzo_orig = list(self.mazzo)

        self.tableau = []
        self.carta_in_mano = None

        for k in range(self.num_mazzetti):
            self.tableau.append(list(self.mazzo[4 * k: 4 * k + 4]))
        self.tallone = list(self.mazzo[4 * self.num_mazzetti:])
        self.kappa = []

    def get_valore_indice(self, carta):
        return self.VALORI.index(carta[0])

    def conta_mazzetti_risolti(self):
        n = 0
        for i in range(self.num_mazzetti):
            mzz = self.tableau[i]
            if len(mzz) == 4 and all(self.get_valore_indice(c) == i for c in mzz):
                n += 1
        return n

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "d_edvige",
                    "data": {
                        "tableau": [list(c) for c in self.tableau],
                        "tallone": list(self.tallone),
                        "kappa": list(self.kappa),
                        "carta_in_mano": [self.carta_in_mano] if self.carta_in_mano else [],  # ← carta in mano
                    },
                },
            },
            "mossa": label,
        }

    def gioca(self, stop_check=None, callback_snapshot=None):

        def emit(label):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label=str(label)))

        emit("Inizio")

        ctb = None
        passo = 1
        while True:
            if stop_check and stop_check():
                break
            if not ctb:
                if self.tallone:
                    ctb = self.tallone.pop(0)
                    self.carta_in_mano = ctb
                    msg = f"Pesca dal tallone: {carta_str(ctb)}"
                    emit(msg)
                else:
                    break

            val_idx = self.get_valore_indice(ctb)

            if val_idx == 12:
                self.kappa.append(ctb)
                msg = f"PASSO {passo}: Scartato {carta_str(ctb)} (K)"
                emit(msg)
                ctb = None
                self.carta_in_mano = ctb
            else:
                dest = val_idx
                self.tableau[dest].insert(0, ctb)
                nuova_carta = self.tableau[dest].pop(-1)
                self.carta_in_mano = nuova_carta
                msg = f"PASSO {passo}: {carta_str(ctb)} → mzz {self.VALORI[dest]}, pescato {carta_str(nuova_carta)}"
                emit(msg)
                ctb = nuova_carta
                self.carta_in_mano = ctb

            passo += 1

        risolti = self.conta_mazzetti_risolti()

        # Calcolo risultato finale
        rimasti = 12 - risolti
        vittoria = (rimasti == 0)

        esito_str = "VITTORIA!" if vittoria else f"Perso: {rimasti} mazzetti coperti"
        emit(esito_str)

        return GameResult(vittoria, rimasti)


def gioca_n_partite_gui(
        params,
        callback_partita=None, callback_stat=None,
        callback_progresso=None, callback_distribuzione=None,
        callback_mazzo_vinto=None, callback_fine=None,
        stop_flag=None,
):
    engine = GameEngine(game_class=Edvige, semi=SEMI, valori=VALORI52)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """
    Builder layout per D_Edvige.
    Layout: colonne
    Zona "tableau": tipo=colonne
    Zona "tallone": tipo=pila
    Zona "kappa": tipo=pila
    Zona "mazzo": tipo=pila
    Generato da tools/migra_giochi.py — personalizzare le
    coordinate x/y in base al look desiderato.
    """
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X, GAP_Y = 12, 8
    GAP_PRIMA_RIGA = 50
    scale = min(width / 600, height / 500, 1.0)
    cw = int((CARD_W + GAP_X) * scale)
    ch = int((CARD_H + GAP_Y) * scale)
    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)

    margin_x = int(width * 0.03)
    margin_y = int(height * 0.03) + GAP_PRIMA_RIGA

    # ── zona "tableau" (colonne) ──────────
    tableau_raw = data.get("tableau", [])
    for col_i, col in enumerate(tableau_raw):
        for row_i, carta in enumerate(col):
            e_cima = (row_i == len(col) - 1)
            nodi.append({
                "carta": carta,
                "x": margin_x + col_i * cw,
                "y": margin_y + row_i * int(ch_px * 0.7),
                "visibile": True,
                "cliccabile": e_cima,
                "vuoto": False,
                "size": (cw_px, ch_px),
                "depth": 1,
            })
        if not tableau_raw[col_i]:  # slot vuoto
            nodi.append({
                "carta": None,
                "x": margin_x + col_i * cw,
                "y": margin_y,
                "visibile": True,
                "cliccabile": False, "vuoto": True,
                "size": (cw_px, ch_px), "depth": 0,
            })
    y_tableau_end = margin_y + ch * 4

    # ── zona "tallone" (pila COPERTA) ──────────
    tallone_raw = data.get("tallone", [])
    _pila = tallone_raw if isinstance(tallone_raw, list) else []
    nodi.append({
        "carta": "##" if _pila else None,  # ← dorso coperto, non la carta vera
        "x": margin_x + 1 * cw * 2,
        "y": y_tableau_end,
        "visibile": True,  # ← era False: tallone non veniva mostrato
        "cliccabile": False,
        "vuoto": not bool(_pila),
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "kappa" (pile Re scartati) ──────────
    kappa_raw = data.get("kappa", [])
    _pila = kappa_raw if isinstance(kappa_raw, list) else []
    # _carta_pila = _pila[-1] if _pila else None
    i=0
    for kappa in kappa_raw:
        _carta_pila = _pila[i] if _pila else None
        nodi.append({
            "carta": _carta_pila,
            "x": margin_x + (6 + i ) * cw,
            "y": y_tableau_end,
            "visibile": True,  # ← era uTre (NameError)
            "cliccabile": False,
            "vuoto": _carta_pila is None,
            "size": (cw_px, ch_px),
            "depth": len(_pila),
        })
        i += 1

# ── zona "carta" (carta pescata in mano) ──────────
    carta_raw = data.get("carta_in_mano", [])
    _pila_c = carta_raw if isinstance(carta_raw, list) else []
    _carta = _pila_c[0] if _pila_c else None  # ← lista con 1 elemento o vuota
    nodi.append({
        "carta": _carta,
        "x": margin_x + 4 * cw,
        "y": y_tableau_end,
        "visibile": True,
        "cliccabile": False,
        "vuoto": _carta is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila_c),
    })

    return nodi
