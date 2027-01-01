# giochi/S_Stella.py

from typing import Callable, Optional
import itertools
import random
import time
from statistics import mean, stdev

from core.output_config import OutputConfigBuilder
from giochi.costanti import * #SEMI, VALORI52
from core.game_engine import GameEngine, GameResult
from core.engine_callbacks import EngineCallbacks

VALORI_NO_ASSI = [v for v in VALORI52 if v != '1']

GIOCO_INFO = {
    "nome": "S_Stella",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52: 8 Assi già sulle basi e 96 carte da distribuire.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 mazzetti da 12 carte (96 in tutto).\n"
        "- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi con gli Assi; 8 posti della cornice e centro, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto, la cima di ogni posto della cornice e la cima del centro.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: l'ultima di un mazzetto va sulla cornice, su una carta più alta di qualsiasi seme, oppure, se è un Fante, una Donna o un Re, al centro, su una figura uguale o più alta.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto vuoto della cornice va qualsiasi carta di un mazzetto; al centro vuoto una figura; i mazzetti non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: non ci sono più mosse.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: cornice e centro danno carte solo alle basi; una carta di un mazzetto che può andare su una base non va né sulla cornice né al centro.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite",    "etichetta": "Partite",
         "tipo": "intero",  "min": 1, "max": DEFAULT_NMAX_PARTITE, "default": DEFAULT_N_PARTITE},
        {"chiave": "lookahead_max","etichetta": "Lookahead Max", "tipo": "intero",  "min": 1, "max": 8, "default": 2},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Griglia Stella 7x7")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {"nome": "assi",     "tipo": "pila", "etichetta": "Assi"},
            {"nome": "centro",   "tipo": "pila", "etichetta": "Centro"},
            {"nome": "mazzetti", "tipo": "pila", "etichetta": "Mazzetti"},
            {"nome": "cornice",  "tipo": "pila", "etichetta": "Cornice"},
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Stella",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


def format_mossa(m):
    tag, i, j = m
    return f"{tag} ({i}->{j})"


class Stella:

    def __init__(self, semi, valori, lookahead=1, mazzo_fisso=None):
        self.SEMI = semi
        self.VALORI = valori
        self.LOOKAHEAD = max(1, lookahead)

        if mazzo_fisso:
            self.mazzo = list(mazzo_fisso)
        else:
            self.mazzo = list(itertools.product(VALORI_NO_ASSI, semi)) * 2
            random.shuffle(self.mazzo)

        self._mazzo_orig = list(self.mazzo)

        assi_start = [('A', s) for s in semi] * 2
        random.shuffle(assi_start)

        self.assi     = [[c] for c in assi_start]
        self.centro   = []
        self.mazzetti = [self.mazzo[i*12:(i+1)*12] for i in range(8)]
        self.cornice  = [[] for _ in range(8)]

    # =========================================================
    # HELPERS
    # =========================================================

    def _get_val(self, carta):
        if carta[0] == 'A':
            return 1
        return self.VALORI.index(carta[0]) + 1

    # =========================================================
    # GENERAZIONE MOSSE
    # =========================================================

    def _genera_mosse(self, a, ce, m, co):
        """
        M_TO_A  : mazzetto i -> base j   (stesso seme, valore +1)
        CO_TO_A : cornice i  -> base j   (stesso seme, valore +1)
        M_TO_CO : mazzetto i -> cornice j (se carta non va gia a base;
                  cornice vuota o valore strettamente inferiore alla cima)
        CE_TO_A : cima del centro -> base j (stesso seme, valore +1)
        M_TO_CE : mazzetto i -> centro (se carta non va gia a base; solo figure
                  J, Q, K, centro vuoto o valore uguale o inferiore alla cima)
        CO_TO_CO escluso: coppie reversibili che esplodono il BT senza valore.
        """
        mosse = []
        va_a_base = set()

        for i, maz in enumerate(m):
            if maz:
                c = maz[-1]
                for j, ass in enumerate(a):
                    if (c[1] == ass[-1][1] and
                            self._get_val(c) == self._get_val(ass[-1]) + 1):
                        mosse.append(('M_TO_A', i, j))
                        va_a_base.add(i)

        for i, cor in enumerate(co):
            if cor:
                c = cor[-1]
                for j, ass in enumerate(a):
                    if (c[1] == ass[-1][1] and
                            self._get_val(c) == self._get_val(ass[-1]) + 1):
                        mosse.append(('CO_TO_A', i, j))

        if ce:
            c = ce[-1]
            for j, ass in enumerate(a):
                if (c[1] == ass[-1][1] and
                        self._get_val(c) == self._get_val(ass[-1]) + 1):
                    mosse.append(('CE_TO_A', 0, j))

        for i, maz in enumerate(m):
            if maz and i not in va_a_base:
                c = maz[-1]
                if c[0] in ('J', 'Q', 'K') and (
                        not ce or self._get_val(c) <= self._get_val(ce[-1])):
                    mosse.append(('M_TO_CE', i, 0))

        for i, maz in enumerate(m):
            if maz and i not in va_a_base:
                c = maz[-1]
                for j, cor in enumerate(co):
                    if not cor:
                        mosse.append(('M_TO_CO', i, j))
                    elif self._get_val(c) < self._get_val(cor[-1]):
                        mosse.append(('M_TO_CO', i, j))

        return mosse

    # =========================================================
    # ESECUZIONE MOSSA (su copie)
    # =========================================================

    def _esegui_mossa(self, a, ce, m, co, mv):
        na  = [list(x) for x in a]
        nce = list(ce)
        nm  = [list(x) for x in m]
        nco = [list(x) for x in co]
        tag, i, j = mv
        if tag == 'M_TO_A':
            na[j].append(nm[i].pop())
        elif tag == 'CO_TO_A':
            na[j].append(nco[i].pop())
        elif tag == 'M_TO_CO':
            nco[j].append(nm[i].pop())
        elif tag == 'CE_TO_A':
            na[j].append(nce.pop())
        elif tag == 'M_TO_CE':
            nce.append(nm[i].pop())
        return na, nce, nm, nco

    # =========================================================
    # EURISTICA
    # =========================================================

    def _valuta_stato(self, a, co):
        carte_a_base = sum(len(x) for x in a)
        slot_liberi  = sum(1 for c in co if not c)
        return carte_a_base * 10 + slot_liberi

    # =========================================================
    # BACKTRACKING
    #
    # Si mantiene il BT originale SENZA cache: su Stella la chiave
    # (assi + mazzetti[8 pile da 12] + cornice) e' troppo grande.
    # La cache produce quasi sempre miss e occupa memoria inutilmente
    # fino al clear(), con overhead netto negativo rispetto al BT puro.
    #
    # Ottimizzazioni mantenute rispetto all'originale:
    #   1. stop_check a ogni frame (invariato)
    #   2. move ordering: M_TO_A e CO_TO_A prima -> il best viene trovato
    #      piu' in fretta, permettendo di ignorare piu' rami peggiori.
    # =========================================================

    def _backtrack(self, a, ce, m, co, depth, stop_check):
        if stop_check and stop_check():
            return self._valuta_stato(a, co)

        if depth == 0:
            return self._valuta_stato(a, co)

        mosse = self._genera_mosse(a, ce, m, co)
        if not mosse:
            return self._valuta_stato(a, co)

        # Move ordering: basi prima
        mosse.sort(key=lambda mv: 1 if mv[0] in ('M_TO_A', 'CO_TO_A', 'CE_TO_A') else 0,
                   reverse=True)

        best = -1
        for mv in mosse:
            na, nce, nm, nco = self._esegui_mossa(a, ce, m, co, mv)
            val = self._backtrack(na, nce, nm, nco, depth - 1, stop_check)
            if val > best:
                best = val

        return best

    # =========================================================
    # SNAPSHOT
    # =========================================================

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "s_stella",
                    "data": {
                        "assi":     [list(p) for p in self.assi],
                        "centro":   [list(self.centro)] if self.centro else [],
                        "mazzetti": [list(p) for p in self.mazzetti],
                        "cornice":  [list(p) for p in self.cornice],
                    },
                }
            },
            "mossa": label,
        }

    # =========================================================
    # GIOCA UNA PARTITA
    # =========================================================

    def gioca(self, stop_check=None, callback_snapshot=None):

        def emit(label):
            if not callback_snapshot:
                return
            callback_snapshot(self._build_snapshot(label=str(label)))

        emit("Inizio")

        step     = 0
        MAX_STEP = 2000

        while True:

            if stop_check and stop_check():
                break

            mosse = self._genera_mosse(
                self.assi, self.centro, self.mazzetti, self.cornice
            )

            if not mosse:
                break

            if len(mosse) == 1:
                best = mosse[0]
            else:
                best_score = -1
                best       = mosse[0]
                for mv in mosse:
                    na, nce, nm, nco = self._esegui_mossa(
                        self.assi, self.centro, self.mazzetti, self.cornice, mv
                    )
                    score = self._backtrack(
                        na, nce, nm, nco,
                        self.LOOKAHEAD - 1,
                        stop_check,
                    )
                    if score > best_score:
                        best_score = score
                        best       = mv

            self.assi, self.centro, self.mazzetti, self.cornice = \
                self._esegui_mossa(
                    self.assi, self.centro, self.mazzetti, self.cornice, best
                )

            step += 1
            emit(format_mossa(best))

            if callback_snapshot:
                time.sleep(0.005)

            if step > MAX_STEP:
                break

        res = 104 - sum(len(a) for a in self.assi)
        emit("VITTORIA!" if res == 0 else f"Perso: {res} carte rimaste")
        return GameResult(True, 0) if res == 0 else GameResult(False, res)


# =========================================================
# GUI ENTRY
# =========================================================

def _genera_mazzo_stella():
    VALORI_NO_ASSI = [v for v in VALORI52 if v != '1']
    m = list(itertools.product(VALORI_NO_ASSI, SEMI)) * 2
    random.shuffle(m)
    return m


def gioca_n_partite_gui(
    params,
    callback_partita=None,
    callback_stat=None,
    callback_progresso=None,
    callback_distribuzione=None,
    callback_mazzo_vinto=None,
    callback_fine=None,
    stop_flag=None
):
    engine = GameEngine(
        game_class=Stella,
        semi=SEMI,
        valori=VALORI52,
    )
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
        generator_fn=_genera_mazzo_stella
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """
    Layout Stella completo:
    - scalato
    - centrato
    - con slot vuoti (fondamentale per replay/UI)
    """

    data = zona.get("data", {})

    assi = data.get("assi", [])
    centro = data.get("centro", [])
    mazzetti = data.get("mazzetti", [])
    cornice = data.get("cornice", [])

    nodi = []

    # =====================================================
    # 🎨 PARAMETRI BASE
    # =====================================================
    CARD_W = 48
    CARD_H = 64

    GRID = 7

    GAP_X = CARD_W * 0.4
    GAP_Y = CARD_H * 0.35

    cell_w = CARD_W + GAP_X
    cell_h = CARD_H + GAP_Y

    grid_w = GRID * cell_w
    grid_h = GRID * cell_h

    # =====================================================
    # 🔹 SCALA
    # =====================================================
    scale = min(
        width / (grid_w + 40),
        height / (grid_h + 40),
        1.0
    )

    cell_w *= scale
    cell_h *= scale

    # =====================================================
    # 🔹 OFFSET (centratura)
    # =====================================================
    start_x = (width - GRID * cell_w) / 3
    start_y = (height - GRID * cell_h) / 3

    def pos(r, c):
        return (
            int(start_x + c * cell_w),
            int(start_y + r * cell_h)
        )

    # =====================================================
    # 🔧 HELPER UNIVERSALE
    # =====================================================
    def add_slot(r, c, pila, cliccabile):
        """
        Aggiunge SEMPRE uno slot (anche vuoto).
        Questo è il FIX principale per replay e UI.
        """
        carta = pila[-1] if pila else None

        nodi.append({
            "carta": carta,
            "x": pos(r, c)[0],
            "y": pos(r, c)[1],
            "visibile": True,
            "cliccabile": cliccabile,
            "vuota": (carta is None),
            "size": (int(CARD_W * scale), int(CARD_H * scale)),
            "depth": len(pila) if pila else 0
        })

    # =====================================================
    # ⭐ ASSI (sempre presenti)
    # =====================================================
    slot_assi = [(0,0),(0,3),(0,6),(3,0),(3,6),(6,0),(6,3),(6,6)]
    for i, (r,c) in enumerate(slot_assi):
        pila = assi[i] if i < len(assi) else []
        add_slot(r, c, pila, cliccabile=False)

    # =====================================================
    # 🧩 MAZZETTI (sempre presenti)
    # =====================================================
    slot_m = [(2,2),(2,3),(2,4),(3,2),(3,4),(4,2),(4,3),(4,4)]
    for i, (r,c) in enumerate(slot_m):
        pila = mazzetti[i] if i < len(mazzetti) else []
        add_slot(r, c, pila, cliccabile=True)

    # =====================================================
    # 🎯 CENTRO (sempre presente!)
    # =====================================================
    # lo snapshot dà il centro come [pila] (una pila di carte): se ne vede la cima
    pila_centro = centro[0] if centro and isinstance(centro[0], list) \
        and (not centro[0] or isinstance(centro[0][0], (list, tuple))) else centro
    add_slot(3, 3, pila_centro or [], cliccabile=True)

    # =====================================================
    # 🧱 CORNICE (sempre presenti)
    # =====================================================
    slot_co = [(1,1),(1,3),(1,5),(3,1),(3,5),(5,1),(5,3),(5,5)]
    for i, (r,c) in enumerate(slot_co):
        pila = cornice[i] if i < len(cornice) else []
        add_slot(r, c, pila, cliccabile=True)

    return nodi
