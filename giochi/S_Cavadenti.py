"""
giochi/S_Cavadenti.py
=====================

Solitario Cavadenti con BT standardizzato e re-deal.

BT standardizzato:
  - Stato immutabile (tuple) passato per valore, nessun deepcopy.
  - _bt() ricorsivo con memoization (dict visited per partita, max 50k).
  - Move ordering: prima le mosse che liberano più carte verso le basi.
  - Cutoff al re-deal: il look-ahead si ferma prima del rimescolamento
    casuale (non deterministico) e usa l'euristica locale.
  - Alpha-beta pruning.
  - Nessun random.getstate(): il BT lavora solo su stato corrente.
"""

from typing import Callable, Optional

import itertools
import random
import time
from statistics import mean, stdev

from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, carta_str

#: Informazioni per la GUI
GIOCO_INFO = {
    "nome": "S_Cavadenti",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Re-deal massimi, da 2 a 9 (9).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 colonne da 6 carte (48 in tutto).\n"
        "- Carte coperte: non applicabile.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 4 basi con gli Assi; pila degli scarti, vuota.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna.\n"
        "- Eliminazioni: due carte dello stesso valore, che vanno negli scarti; non più dopo l'ultima ridistribuzione.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono solo con la ridistribuzione.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: una carta che può andare su una base ci va subito; quando non ci sono più mosse, le carte delle colonne e degli scarti si mescolano e si ridistribuiscono a giro, fino a «Re-deal massimi» volte.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: dopo l'ultima ridistribuzione nessuna carta può andare sulle basi e ne restano fuori.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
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
        {
            "chiave": "n_round",
            "etichetta": "Re-deal massimi",
            "tipo": "intero",
            "min": 2,
            "max": 9,
            "default": 9
        },
        {
            "chiave": "lookahead_max",
            "etichetta": "Look-ahead Max",
            "tipo": "intero",
            "min": 1,
            "max": 4,
            "default": 2
        },
    ],
    "output": (
    OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Basi (4 assi) + Tableau 8 colonne + scarti | ultima carta evidenziata")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi",
                "n": 4
            },
            {
                "nome": "tableau",
                "tipo": "colonne",
                "etichetta": "Tableau",
                "n": 8,
                "scoperte": True,
                "cima_attiva": True
            },
            {
                "nome": "scarti",
                "tipo": "pila",
                "etichetta": "Scarti"
            },
            {
                "nome": "re_deals",
                "tipo": "contatore",
                "etichetta": "Round"
            },
        ]
    }
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Cavadenti",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


# ---------------------------------------------------------------------------
# Helpers di stato
# ---------------------------------------------------------------------------

def _stato_da_gioco(basi, tableau, scarti, re_deals, fase_finale):
    """Serializza lo stato in una tupla immutabile e hashabile."""
    return (
        tuple(sorted((k, tuple(v)) for k, v in basi.items())),
        tuple(tuple(col) for col in tableau),
        tuple(scarti),
        re_deals,
        fase_finale,
    )


def _basi_da_stato(stato_basi):
    return {k: list(v) for k, v in stato_basi}


# ---------------------------------------------------------------------------
# Classe principale
# ---------------------------------------------------------------------------

class Cavadenti:

    def __init__(self, SEMI, VALORI, lookahead=2, mazzo_fisso=None, n_round=9):
        self.SEMI      = SEMI
        self.VALORI    = VALORI
        self.tot_carte = len(SEMI) * len(VALORI)
        self.LOOKAHEAD = max(1, lookahead)

        if mazzo_fisso:
            full_mazzo = [tuple(c) for c in mazzo_fisso]
        else:
            full_mazzo = list(itertools.product(VALORI, SEMI))
            random.shuffle(full_mazzo)

        self._mazzo_orig = list(full_mazzo)
        # Generatore dei re-deal legato al mazzo: rigiocando lo stesso mazzo
        # (replay dei mazzi notevoli) i rimescolamenti sono gli stessi.
        self._rng = random.Random(repr(self._mazzo_orig))

        # Estrazione Assi per le basi
        self.basi = {s: [] for s in SEMI}
        resto = []
        for c in full_mazzo:
            if c[0] == '1':
                self.basi[c[1]].append(c)
            else:
                resto.append(c)

        # Tableau: 8 colonne da 6 carte
        self.tableau   = [resto[i * 6:(i + 1) * 6] for i in range(8)]
        self.scarti    = []
        self.re_deals  = n_round
        self.fase_finale = False

    # ------------------------------------------------------------------
    # Mosse verso le basi (automatiche)
    # ------------------------------------------------------------------

    def _muovi_a_basi(self, callback_snapshot=None):
        cambiato = True
        while cambiato:
            cambiato = False
            for col in self.tableau:
                if col:
                    c = col[-1]
                    v_idx = self.VALORI.index(c[0])
                    base  = self.basi[c[1]]
                    if ((not base and c[0] == '1') or
                            (base and self.VALORI.index(base[-1][0]) == v_idx - 1)):
                        base.append(col.pop())
                        if callback_snapshot:
                            callback_snapshot(
                                self._build_snapshot(f"Muovi a basi: {carta_str(c)}")
                            )
                        cambiato = True

    # ------------------------------------------------------------------
    # Mosse (su stato immutabile)
    # ------------------------------------------------------------------

    def _get_mosse_scarto(self):
        """Coppie di carte libere (ultima di ogni colonna) con stesso valore."""
        mosse = []
        libere = [(i, col[-1]) for i, col in enumerate(self.tableau) if col]
        for i in range(len(libere)):
            for j in range(i + 1, len(libere)):
                if libere[i][1][0] == libere[j][1][0]:
                    mosse.append((libere[i][0], libere[j][0]))
        return mosse

    def _mosse_da_stato(self, stato):
        """Genera le mosse di scarto sullo stato immutabile."""
        _, tab_t, _, _, fase = stato
        tableau = [list(col) for col in tab_t]
        libere  = [(i, col[-1]) for i, col in enumerate(tableau) if col]
        mosse   = []
        for i in range(len(libere)):
            for j in range(i + 1, len(libere)):
                if libere[i][1][0] == libere[j][1][0]:
                    mosse.append((libere[i][0], libere[j][0]))
        return mosse

    def _applica_mossa_stato(self, stato, mossa):
        """Applica una mossa di scarto sullo stato immutabile, ritorna nuovo stato."""
        basi_t, tab_t, scarti_t, re_deals, fase = stato
        tableau = [list(col) for col in tab_t]
        scarti  = list(scarti_t)

        i, j = mossa
        c1 = tableau[i].pop()
        c2 = tableau[j].pop()
        scarti.append(c1)
        scarti.append(c2)

        return (
            basi_t,
            tuple(tuple(col) for col in tableau),
            tuple(scarti),
            re_deals,
            fase,
        )

    def _auto_base_stato(self, stato):
        """
        Applica mosse verso le basi sullo stato immutabile finché possibile.
        Ritorna il nuovo stato.
        """
        basi_t, tab_t, scarti_t, re_deals, fase = stato
        basi    = _basi_da_stato(basi_t)
        tableau = [list(col) for col in tab_t]

        cambiato = True
        while cambiato:
            cambiato = False
            for col in tableau:
                if col:
                    c     = col[-1]
                    v_idx = self.VALORI.index(c[0])
                    base  = basi[c[1]]
                    if ((not base and c[0] == '1') or
                            (base and self.VALORI.index(base[-1][0]) == v_idx - 1)):
                        base.append(col.pop())
                        cambiato = True

        return (
            tuple(sorted((k, tuple(v)) for k, v in basi.items())),
            tuple(tuple(col) for col in tableau),
            scarti_t,
            re_deals,
            fase,
        )

    # ------------------------------------------------------------------
    # EURISTICA
    # ------------------------------------------------------------------

    def _score(self, stato):
        """
        Stima la bontà dello stato:
          - Carte già sulle basi (da massimizzare)
          - Penalità per carte bloccate in colonne lunghe
          - Bonus per colonne libere (flessibilità)
        """
        basi_t, tab_t, scarti_t, re_deals, fase = stato
        basi    = _basi_da_stato(basi_t)

        carte_a_base = sum(len(v) for v in basi.values())
        score = carte_a_base * 10

        # Penalità per colonne con carte difficili (basso valore, in fondo)
        for col in tab_t:
            if len(col) > 3:
                score -= (len(col) - 3)

        # Bonus colonne vuote
        vuote = sum(1 for col in tab_t if not col)
        score += vuote * 3

        # Bonus re-deals rimanenti (più possibilità di risolvere)
        score += re_deals * 2

        return score

    # ------------------------------------------------------------------
    # BT STANDARD
    # ------------------------------------------------------------------

    def _bt(self, stato, depth, alpha, beta, visited):
        """
        Backtracking standardizzato:
          1. Auto-mosse obbligatorie (verso le basi)
          2. Memoization con chiave completa
          3. Cutoff → euristica locale (no re-deal nel BT: non deterministico)
          4. Move ordering: prima le coppie che liberano più carte
          5. Alpha-beta pruning
          6. Salva in visited e ritorna
        """
        # 1. Auto-mosse
        stato = self._auto_base_stato(stato)

        # 2. Memoization
        key = stato  # stato è già una tupla hashabile
        if key in visited:
            return visited[key]

        # 3. Cutoff o blocco → euristica
        mosse = self._mosse_da_stato(stato)
        if depth == 0 or not mosse:
            score = self._score(stato)
            if len(visited) < 50_000:
                visited[key] = score
            return score

        # 4. Move ordering: preferire coppie di valore alto (più liberate a basi)
        def mossa_priority(m):
            _, tab_t, _, _, _ = stato
            tableau = [list(col) for col in tab_t]
            v1 = self.VALORI.index(tableau[m[0]][-1][0]) if tableau[m[0]] else 0
            v2 = self.VALORI.index(tableau[m[1]][-1][0]) if tableau[m[1]] else 0
            return v1 + v2

        mosse.sort(key=mossa_priority, reverse=True)

        # 5. Alpha-beta
        best = self._score(stato)

        for m in mosse:
            s2  = self._applica_mossa_stato(stato, m)
            val = self._bt(s2, depth - 1, alpha, beta, visited)
            if val > best:
                best = val
            if best > alpha:
                alpha = best
            if beta <= alpha:
                break

        # 6. Salva
        if len(visited) < 50_000:
            visited[key] = best
        return best

    # ------------------------------------------------------------------
    # Scelta mossa (usa _bt)
    # ------------------------------------------------------------------

    def _scegli_mossa(self, mosse):
        if self.LOOKAHEAD <= 1 or len(mosse) == 1:
            return mosse[0]

        stato_corrente = _stato_da_gioco(
            self.basi, self.tableau, self.scarti,
            self.re_deals, self.fase_finale
        )
        visited = {}
        best_mossa = mosse[0]
        best_val   = float('-inf')

        for m in mosse:
            s2  = self._applica_mossa_stato(stato_corrente, m)
            val = self._bt(s2, self.LOOKAHEAD - 1,
                           float('-inf'), float('inf'), visited)
            if val > best_val:
                best_val   = val
                best_mossa = m

        return best_mossa

    # ------------------------------------------------------------------
    # Esecuzione mossa reale
    # ------------------------------------------------------------------

    def _esegui_mossa(self, mossa, callback_snapshot=None):
        i, j = mossa
        c1 = self.tableau[i].pop()
        c2 = self.tableau[j].pop()
        self.scarti.append(c1)
        self.scarti.append(c2)
        if callback_snapshot:
            callback_snapshot(
                self._build_snapshot(
                    f"Elimina dal tableau: {carta_str(c1)} e {carta_str(c2)}"
                )
            )

    def _re_deal(self):
        rimaste = []
        for col in self.tableau:
            rimaste.extend(col)
        rimaste.extend(self.scarti)
        self._rng.shuffle(rimaste)

        self.scarti  = []
        self.tableau = [[] for _ in range(8)]
        for i, c in enumerate(rimaste):
            self.tableau[i % 8].append(c)
        self.re_deals -= 1

    # ------------------------------------------------------------------
    # SNAPSHOT
    # ------------------------------------------------------------------

    def _build_snapshot(self, label: str = "") -> dict:
        snap = {
            "zones": {
                "tableau": {
                    "type": "s_cavadenti",
                    "data": {
                        "basi":     {seme: list(pila) for seme, pila in self.basi.items()},
                        "tableau":  [list(c) for c in self.tableau],
                        "scarti":   list(self.scarti),
                        "re_deals": self.re_deals,
                    },
                },
            },
            "mossa": label,
        }
        return snap

    # ------------------------------------------------------------------
    # GAME LOOP
    # ------------------------------------------------------------------

    def gioca(self, stop_check=None, callback_snapshot=None):

        if callback_snapshot:
            callback_snapshot(self._build_snapshot(f"Inizio - LK = {self.LOOKAHEAD}"))

        while True:
            if stop_check and stop_check():
                break

            self._muovi_a_basi(callback_snapshot)

            if not self.fase_finale:
                mosse = self._get_mosse_scarto()
                if not mosse:
                    # dopo l'ultima ridistribuzione non si scartano più coppie:
                    # restano solo le mosse verso le basi
                    if self.re_deals > 0:
                        self._re_deal()
                    self.fase_finale = self.re_deals <= 0
                    continue

                mossa = self._scegli_mossa(mosse)
                self._esegui_mossa(mossa, callback_snapshot)
            else:
                break

        tot_carte_su_basi = sum(len(b) for b in self.basi.values())
        rimaste  = self.tot_carte - tot_carte_su_basi
        vittoria = (rimaste == 0)

        esito = "VITTORIA!" if vittoria else f"Perso: {rimaste} carte rimaste"
        if callback_snapshot:
            callback_snapshot(self._build_snapshot(esito))

        return GameResult(vittoria, rimaste)


# ---------------------------------------------------------------------------
# Interfaccia GUI
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
        params,
        callback_partita=None,
        callback_stat=None,
        callback_progresso=None,
        callback_distribuzione=None,
        callback_mazzo_vinto=None,
        callback_fine=None,
        stop_flag=None,
) -> None:
    engine = GameEngine(game_class=Cavadenti, semi=SEMI, valori=VALORI52)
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
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_PRIMA_RIGA = 60  # Aumentato per lasciare spazio alla label mossa
    GAP_X, GAP_Y = 12, 12

    scale = min(width / 600, height / 500, 1.0)
    cw = int((CARD_W + GAP_X) * scale)
    ch = int((CARD_H + GAP_Y) * scale)
    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)

    # --- CALCOLO CENTRAMENTO ---
    # 8 colonne totali nel tableau
    larghezza_totale = 8 * cw
    margin_x = (width - larghezza_totale) // 2
    margin_y = int(height * 0.02) + GAP_PRIMA_RIGA

    # --- PARAMETRO DISTANZIAMENTO VERTICALE ---
    # Cambia 0.35 per aumentare/diminuire lo spazio tra le carte sovrapposte
    DISTANZA_CASCATA = int(ch_px * 0.7)

    # ── zona "Round" (contatore) ──────────
    round_raw = data.get("re_deals", [])
    _v_round = round_raw if isinstance(round_raw, int) \
        else len(round_raw)
    nodi.append({
        "tipo": "contatore",
        "label": "Round",
        "valore": _v_round,
        "x": 20,
        "y": margin_y,
        "visibile": True,
        "cliccabile": False,
        "size": (cw_px, ch_px),
    })

    # ── zona "basi" ────────────────────────
    basi_raw = data.get("basi", {})
    semi_ord = ["c", "q", "f", "p"]
    for col_i, seme in enumerate(semi_ord):
        pila = basi_raw.get(seme, []) if isinstance(basi_raw, dict) else []
        carta = pila[-1] if pila else None
        nodi.append({
            "carta": carta,
            "x": margin_x + col_i * cw,  # Allineate alle prime 4 colonne
            "y": margin_y,
            "visibile": True,
            "cliccabile": False,
            "vuota": carta is None,
            "size": (cw_px, ch_px),
            "depth": len(pila),
        })

    # Spazio tra basi e tableau
    y_basi_end = margin_y + ch_px + 30

    # ── zona "tableau" ──────────────────────
    tableau_raw = data.get("tableau", [])
    for col_i, col in enumerate(tableau_raw):
        for row_i, carta in enumerate(col):
            e_cima = (row_i == len(col) - 1)
            nodi.append({
                "carta": carta,
                "x": margin_x + col_i * cw,
                "y": y_basi_end + (row_i * DISTANZA_CASCATA),  # <--- INTERVENTO QUI
                "visibile": True,
                "cliccabile": e_cima,
                "vuota": False,
                "size": (cw_px, ch_px),
                "depth": 1,
            })
        if not col:  # Slot vuoto se la colonna finisce
            nodi.append({
                "carta": None,
                "x": margin_x + col_i * cw,
                "y": y_basi_end,
                "visibile": True,
                "cliccabile": False,
                "vuota": True,
                "size": (cw_px, ch_px),
                "depth": 0,
            })

    # ── zona "scarti" ───────────────────────
    scarti_raw = data.get("scarti", [])
    _pila = scarti_raw if isinstance(scarti_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None

    # Posizioniamo lo scarto a destra del tableau
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + 7 * cw,  # Sotto l'ultima colonna
        "y": margin_y,  # Allineato alle basi
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    return nodi
