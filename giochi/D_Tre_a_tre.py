"""
giochi/D_Tre_a_tre.py
=====================

REGOLE 'TRE A TRE':
1. Sposta le 40 carte sulle basi (Asso -> Re).
2. Gira 3 carte alla volta dal tallone al pozzo.
3. Se un intero giro avviene senza mosse, la partita termina.
"""

from typing import Callable, Optional

import itertools
import random
import time
from statistics import mean

from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import *  #SEMI, VALORI40, semi_icon, carta_str

#: Informazioni per la GUI
GIOCO_INFO = {
    "nome": "D_Tre_a_tre",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al 7, poi Fante, Donna e Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: non applicabile.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo.\n"
        "- Altre zone: pozzo e 4 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si girano sul pozzo 3 carte alla volta; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone, il pozzo si capovolge senza mescolare, finché in un giro almeno una carta va sulle basi.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 40 carte sono tutte sulle basi.\n"
        "- Sconfitta: un giro intero del tallone non porta carte sulle basi.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: una carta che può andare su una base ci va subito.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {
            "chiave": "n_partite",
            "etichetta": "Partite",
            "tipo": "intero",
            "min": 1,
            "max": DEFAULT_NMAX_PARTITE,
            "default": DEFAULT_N_PARTITE
        },
    ],
    "output": (
    OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Basi (4 semi) con ultima carta + tallone + pozzo | BASI: seme:carta")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {
                "nome": "base",
                "tipo": "basi_seme",
                "etichetta": "Base"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "num_mosse",
                "tipo": "contatore",
                "etichetta": "Num Mosse"
            },
            {
                "nome": "num_ribaltamenti",
                "tipo": "contatore",
                "etichetta": "Num Ribaltamenti"
            },
            {
                "nome": "tallone",
                "tipo": "pila",
                "etichetta": "Tallone"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Tre_a_tre",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}

class TreATre:

    PARTITA_TIPO = "tre_a_tre"

    def __init__(self, semi, valori, mazzo_fisso=None):
        self.SEMI, self.VALORI = semi, valori

        if mazzo_fisso:
            self.tallone = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
            self.tallone = m
            self._mazzo_orig = list(m)

        self.mazzo_iniziale = list(self.tallone)
        self.tot_carte = len(self.tallone)
        self.base = {s: [] for s in semi}
        self.pozzo = []
        self.num_mosse = 0
        self.num_ribaltamenti = 0

    def fmt_c(self, c):
        return f"{c[0]}{semi_icon(c[1])}" if c else "--"

    def get_human_state(self):
        basi_str = "  ".join(
            [f"{semi_icon(s)}:{self.fmt_c(self.base[s][-1] if self.base[s] else None)}" for s in self.SEMI]
        )
        rimanenti = self.tot_carte - sum(len(b) for b in self.base.values())
        return f"BASI -> {basi_str} | RIMANENTI: {rimanenti}"

    def puo_impilare(self, c):
        v_idx = self.VALORI.index(c[0])
        s = c[1]
        if v_idx == 0:
            return len(self.base[s]) == 0
        return len(self.base[s]) > 0 and v_idx == self.VALORI.index(self.base[s][-1][0]) + 1

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay."""
        return {
            "zones": {
                "tableau": {
                    "type": "d_tre_a_tre",
                    "data": {
                        "base": {k: list(v) for k, v in getattr(self, "base", {}).items()},
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "num_mosse": getattr(self, "num_mosse", 0),
                        "num_ribaltamenti": getattr(self, "num_ribaltamenti", 0),
                        "tallone": list(getattr(self, "tallone", [])),
                    },
                },
            },
            "mossa": label,
        }


    def gioca(self, stop_check=None, callback_snapshot=None):


        def emit(label):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label=str(label)))

        emit("Stato iniziale")

        p9 = [self.fmt_c(c) for c in self.mazzo_iniziale[:9]]
        while len(p9) < 9:
            p9.append("--")

        while True:
            if stop_check and stop_check():
                break

            mosse_nel_giro = 0

            while self.tallone:
                if stop_check and stop_check():
                    break
                n = min(3, len(self.tallone))
                carte_pescate = "Pescate: "
                for _ in range(n):
                    c = self.tallone.pop(0)
                    carte_pescate += carta_str(c)+' '
                    self.pozzo.insert(0, c)
                emit(carte_pescate)
                mossa_fatta = True
                while mossa_fatta:
                    mossa_fatta = False
                    if self.pozzo and self.puo_impilare(self.pozzo[0]):
                        c = self.pozzo.pop(0)
                        self.base[c[1]].append(c)
                        self.num_mosse += 1
                        mosse_nel_giro += 1
                        mossa_fatta = True
                        emit(f"Piazzata {self.fmt_c(c)} su base {c[1]}")

            if mosse_nel_giro == 0 or not self.pozzo:
                break

            self.tallone = list(reversed(self.pozzo))
            self.pozzo = []
            emit('Ribaltamento del pozzo')
            self.num_ribaltamenti += 1

        rimaste = self.tot_carte - sum(len(b) for b in self.base.values())

        emit('VITTORIA!' if rimaste == 0 else f'Perso: {rimaste} carte rimaste')

        if rimaste == 0:
            return GameResult(True, 0)
        else:
            return GameResult(False, rimaste)



# ---------------------------------------------------------------------------
# Interfaccia GUI  —  firma STANDARD
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
        params,
        callback_partita=None, callback_stat=None,
        callback_progresso=None, callback_distribuzione=None,
        callback_mazzo_vinto=None, callback_fine=None,
        stop_flag=None,
):
    engine = GameEngine(game_class=TreATre, semi=SEMI, valori=VALORI40)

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
    Builder layout per D_Tre_a_tre.

    Layout visivo (due righe):
      RIGA 1:  [Tallone ##]  [Pozzo top]  GAP  [Base♥][Base♦][Base♣][Base♠]
      RIGA 2:  [Mosse]  [Ribaltamenti]
    """
    data = zona.get("data", {})
    nodi = []

    CARD_W  = 48
    CARD_H  = 64
    GAP_PRIMA_RIGA = 50
    GAP_X   = 14   # spazio tra carte adiacenti nello stesso gruppo
    GAP_GRP = 32   # gap extra tra gruppo tallone/pozzo e gruppo basi
    ROW_GAP = 20   # spazio verticale tra le due righe
    TOP_OFF = 30   # offset verticale iniziale (sotto la label mossa)

    margin_x = max(int(width * 0.04), 16)
    margin_y = TOP_OFF + GAP_PRIMA_RIGA

    col_w = CARD_W + GAP_X   # larghezza di uno slot colonna

    # ── RIGA 1 ──────────────────────────────────────────────────────────────
    y_r1 = margin_y

    # Tallone (dorso se ci sono carte)
    tallone_raw = data.get("tallone", [])
    _tal = tallone_raw if isinstance(tallone_raw, list) else []
    nodi.append({
        "carta": "##" if _tal else None,
        "x": margin_x,
        "y": y_r1,
        "visibile": True,
        "cliccabile": False,
        "vuoto": not bool(_tal),
        "depth": len(_tal),
    })

    # Pozzo (carta in cima, scoperta; [0] = carta visibile)
    pozzo_raw = data.get("pozzo", [])
    _poz = pozzo_raw if isinstance(pozzo_raw, list) else []
    _poz_top = _poz[0] if _poz else None
    nodi.append({
        "carta": _poz_top,
        "x": margin_x + col_w,
        "y": y_r1,
        "visibile": True,
        "cliccabile": False,
        "vuoto": _poz_top is None,
        "depth": len(_poz),
    })

    # Basi (4 semi: ♥♦♣♠)
    base_raw = data.get("base", {})
    semi_ord = ["c", "q", "f", "p"]
    x_basi_start = margin_x + 2 * col_w + GAP_GRP
    for col_i, seme in enumerate(semi_ord):
        pila = base_raw.get(seme, []) if isinstance(base_raw, dict) \
            else (base_raw[col_i] if col_i < len(base_raw) else [])
        carta = pila[-1] if pila else None
        nodi.append({
            "carta": carta,
            "x": x_basi_start + col_i * col_w,
            "y": y_r1,
            "visibile": True,
            "cliccabile": False,
            "vuoto": carta is None,
            "depth": len(pila),
        })

    # ── RIGA 2 ──────────────────────────────────────────────────────────────
    y_r2 = y_r1 + CARD_H + ROW_GAP

    # Contatore: Mosse
    num_mosse_raw = data.get("num_mosse", 0)
    _v_mosse = num_mosse_raw if isinstance(num_mosse_raw, int) else len(num_mosse_raw)
    nodi.append({
        "tipo": "contatore",
        "label": "Mosse",
        "valore": _v_mosse,
        "x": margin_x,
        "y": y_r2,
        "visibile": True,
        "cliccabile": False,
    })

    # Contatore: Ribaltamenti
    num_rib_raw = data.get("num_ribaltamenti", 0)
    _v_rib = num_rib_raw if isinstance(num_rib_raw, int) else len(num_rib_raw)
    nodi.append({
        "tipo": "contatore",
        "label": "Ribalt.",
        "valore": _v_rib,
        "x": margin_x + col_w,
        "y": y_r2,
        "visibile": True,
        "cliccabile": False,
    })

    return nodi
