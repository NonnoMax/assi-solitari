"""
giochi/S_Canfield.py
====================

Solitario Canfield (52 carte).

Setup:
    RISERVA  : 13 carte, solo la cima è visibile/giocabile.
    TABLEAU  : 4 colonne, 1 carta ciascuna.
    BASI     : 4 fondamenta. La prima carta del tallone apre la base e fissa il valore iniziale delle altre basi.
    TALLONE  : carte rimanenti, girate a gruppi di 3 nel POZZO.
    POZZO    : solo la cima è giocabile; riciclabile infinitamente.
    VITTORIA : tutte le 52 carte sulle basi (rimaste = 0).
BT standardizzato:
  - Stato immutabile (tuple) passato per valore, nessun deepcopy.
  - Chiave cache COMPLETA: basi + tab + riserva intera + pozzo intero.
  - Memoization tramite dict `visited` per partita (max 50k entry).
  - Move ordering: mosse verso le basi prima.
  - auto_base() forza mosse obbligatorie.
  - Alpha-beta pruning.
  - Rollout greedy al nodo foglio (depth == 0).
"""

import itertools
import random
from statistics import mean, stdev

from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, carta_str

# ---------------------------------------------------------------------------
# GIOCO_INFO
# ---------------------------------------------------------------------------

GIOCO_INFO = {
    "nome": "S_Canfield",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 colonne da una carta (4 in tutto).\n"
        "- Carte coperte: quelle della riserva, tranne la cima.\n"
        "- Tallone: 34 carte coperte.\n"
        "- Altre zone: riserva di 13 carte; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima della riserva, l'ultima di ogni colonna e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle colonne in discesa a colori alterni, con il Re sull'Asso.\n"
        "- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n"
        "- Posti vuoti: in una colonna vuota va subito la cima della riserva; finita la riserva, le colonne vuote non si riempiono.\n"
        "- Uso del tallone: si girano sul pozzo 3 carte alla volta; si gioca solo la cima.\n"
        "- Giri del tallone: senza limiti: finito il tallone, il pozzo si capovolge senza mescolare.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: la partita torna in una situazione già vista.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: dopo ogni mossa, le carte che possono andare sulle basi ci vanno subito.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite",    "etichetta": "Partite",
         "tipo": "intero",  "min": 1, "max": DEFAULT_NMAX_PARTITE, "default": DEFAULT_N_PARTITE},
        {"chiave": "lookahead_max","etichetta": "Look-ahead Max",
         "tipo": "intero",  "min": 1, "max": 8,          "default": 2},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau(
            "[R]    [T]  [S]\n"
            "[B0] [B1] [B2] [B3]\n"
            "[P0]\n[P1]\n[P2]\n[P3]\n"
            "[mossa]"
        )
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {"nome": "basi",    "tipo": "basi_seme", "etichetta": "Basi",    "n": 4},
            {"nome": "tableau", "tipo": "colonne",   "etichetta": "Tableau", "n": 4,
             "scoperte": True, "cima_attiva": True},
            {"nome": "riserva", "tipo": "pila",      "etichetta": "Riserva"},
            {"nome": "pozzo",   "tipo": "pila",      "etichetta": "Pozzo"},
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Canfield",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}

# ---------------------------------------------------------------------------
# COSTANTI INTERNE
# ---------------------------------------------------------------------------

_ROSSI = {'c', 'q'}

def _colore(s):
    return 'R' if s in _ROSSI else 'N'


# ---------------------------------------------------------------------------
# CLASSE PRINCIPALE
# ---------------------------------------------------------------------------

class Canfield:
    """Logica del solitario Canfield con BT standardizzato."""

    SCOPRI = 3

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        """
        Prepara i parametri ma NON distribuisce le carte: lo fa inizializza(),
        chiamata all'inizio di gioca(). GameEngine non chiama mai inizializza().
        """
        self.SEMI      = semi
        self.VALORI    = valori
        self.LOOKAHEAD = max(1, lookahead)
        self._idx      = {v: i for i, v in enumerate(VALORI52)}

        self.riserva    = []
        self.basi       = [[], [], [], []]
        self.tableau    = [[], [], [], []]
        self.tallone    = []
        self.pozzo      = []
        self.prima_base = None

        self._mazzo_fisso = list(mazzo_fisso) if mazzo_fisso else None
        self._mazzo_orig  = list(mazzo_fisso) if mazzo_fisso else []

    # ------------------------------------------------------------------
    # SETUP
    # ------------------------------------------------------------------

    def inizializza(self, mazzo_fisso=None):
        mazzo = mazzo_fisso or self._mazzo_fisso

        if mazzo:
            mazzo = list(mazzo)
        else:
            mazzo = list(itertools.product(VALORI52, SEMI))
            random.shuffle(mazzo)
            self._mazzo_orig = list(mazzo)

        self.riserva = [mazzo.pop() for _ in range(13)]
        self.tableau = [[mazzo.pop()] for _ in range(4)]

        prima = mazzo.pop()
        self.prima_base = prima[0]
        self.basi = [[], [], [], []]
        self.basi[0].append(prima)

        self.tallone = mazzo
        self.pozzo   = []

    # ------------------------------------------------------------------
    # REGOLE
    # ------------------------------------------------------------------

    def _can_base(self, c, b):
        if not b:
            return c[0] == self.prima_base
        t = b[-1]
        if c[1] != t[1]:
            return False
        return self._idx[c[0]] == (self._idx[t[0]] + 1) % 13

    def _can_tab(self, a, b):
        if _colore(a[1]) == _colore(b[1]):
            return False
        return self._idx[a[0]] == (self._idx[b[0]] - 1) % 13

    # ------------------------------------------------------------------
    # STATO (immutabile, chiave COMPLETA per memoization corretta)
    # ------------------------------------------------------------------

    def _stato(self):
        return (
            tuple(tuple(b) for b in self.basi),
            tuple(tuple(c) for c in self.tableau),
            tuple(self.riserva),
            tuple(self.tallone),
            tuple(self.pozzo),
        )

    def _chiave_bt(self, stato):
        """
        Chiave COMPLETA per la cache BT.
        La versione precedente usava solo last3 di riserva e pozzo,
        causando false hit su stati con code identiche ma corpi diversi.
        """
        basi, tab, ris, tal, poz = stato
        return (
            tuple(tuple(b) for b in basi),
            tuple(tuple(c) for c in tab),
            tuple(ris),     # riserva completa
            tuple(poz),     # pozzo completo
            # tallone escluso: influenza solo le mosse GIRA future,
            # già gestite dal look-ahead in profondità
        )

    # ------------------------------------------------------------------
    # MOSSE
    # ------------------------------------------------------------------

    def _mosse(self, stato):
        basi, tab, ris, tal, poz = stato
        mosse = []

        vuote = [i for i in range(4) if not tab[i]]
        if vuote and ris:
            return [('FORZATA', vuote[0])]

        if ris:
            c = ris[-1]
            for i in range(4):
                if self._can_base(c, basi[i]):
                    mosse.append(('RIS_BASE', i))

        for s in range(4):
            if tab[s]:
                c = tab[s][-1]
                for i in range(4):
                    if self._can_base(c, basi[i]):
                        mosse.append(('TAB_BASE', s, i))

        if poz:
            c = poz[-1]
            for i in range(4):
                if self._can_base(c, basi[i]):
                    mosse.append(('POZ_BASE', i))

        if ris:
            c = ris[-1]
            for i in range(4):
                if tab[i] and self._can_tab(c, tab[i][-1]):
                    mosse.append(('RIS_TAB', i))

        for s in range(4):
            for depth in range(len(tab[s])):
                c = tab[s][depth]
                for d in range(4):
                    if s == d:
                        continue
                    if tab[d] and self._can_tab(c, tab[d][-1]):
                        mosse.append(('TAB_TAB', s, d, depth))

        if poz:
            c = poz[-1]
            for i in range(4):
                if tab[i] and self._can_tab(c, tab[i][-1]):
                    mosse.append(('POZ_TAB', i))

        if tal or poz:
            mosse.append(('GIRA',))

        return mosse

    # ------------------------------------------------------------------
    # APPLICA
    # ------------------------------------------------------------------

    def _applica(self, stato, m):
        basi = [list(b) for b in stato[0]]
        tab  = [list(c) for c in stato[1]]
        ris  = list(stato[2])
        tal  = list(stato[3])
        poz  = list(stato[4])

        t = m[0]
        if   t == 'FORZATA':  tab[m[1]].append(ris.pop())
        elif t == 'RIS_BASE': basi[m[1]].append(ris.pop())
        elif t == 'TAB_BASE': basi[m[2]].append(tab[m[1]].pop())
        elif t == 'POZ_BASE': basi[m[1]].append(poz.pop())
        elif t == 'RIS_TAB':  tab[m[1]].append(ris.pop())
        elif t == 'TAB_TAB':
            s, d, depth = m[1], m[2], m[3]
            chunk = tab[s][depth:]
            tab[s] = tab[s][:depth]
            tab[d].extend(chunk)
        elif t == 'POZ_TAB':  tab[m[1]].append(poz.pop())
        elif t == 'GIRA':
            if not tal:
                tal = poz[::-1]
                poz = []
            for _ in range(min(self.SCOPRI, len(tal))):
                poz.append(tal.pop())

        return (
            tuple(tuple(b) for b in basi),
            tuple(tuple(c) for c in tab),
            tuple(ris), tuple(tal), tuple(poz),
        )

    # ------------------------------------------------------------------
    # EURISTICA
    # ------------------------------------------------------------------

    def _score(self, stato):
        basi, tab, ris, tal, poz = stato

        score = sum(len(b) for b in basi) * 10
        score -= len(ris) * 3

        for col in tab:
            if col:
                score += 2
            else:
                score -= 5

        giocabili = 0
        if ris:
            c = ris[-1]
            for b in basi:
                if self._can_base(c, b):
                    giocabili += 1
        if poz:
            c = poz[-1]
            for b in basi:
                if self._can_base(c, b):
                    giocabili += 1
        score += giocabili * 4

        penalita_blocco = 0
        for col in tab:
            for i, c in enumerate(col[:-1]):
                if c[0] in ('A', '2', '3'):
                    penalita_blocco += (len(col) - i)
        score -= penalita_blocco
        score -= len(tal) * 0.5

        return score

    # ------------------------------------------------------------------
    # MOSSE OBBLIGATORIE
    # ------------------------------------------------------------------

    def _auto_base(self, stato):
        """Forza automaticamente tutte le mosse verso le basi."""
        while True:
            mosse = self._mosse(stato)
            fatto = False
            for m in mosse:
                if m[0] in ("RIS_BASE", "TAB_BASE", "POZ_BASE"):
                    stato = self._applica(stato, m)
                    fatto = True
                    break
            if not fatto:
                return stato

    # ------------------------------------------------------------------
    # ROLLOUT GREEDY (sostituisce la foglia BT)
    # ------------------------------------------------------------------

    def _rollout(self, stato, max_steps=40):
        """Simulazione greedy veloce senza ricorsione BT."""
        stato = self._auto_base(stato)

        for _ in range(max_steps):
            mosse = self._mosse(stato)
            if not mosse:
                break

            def p(m):
                if m[0].endswith("BASE"):
                    return 100
                if m[0] == "GIRA":
                    return -5
                return 0

            mosse.sort(key=p, reverse=True)
            stato = self._applica(stato, mosse[0])
            stato = self._auto_base(stato)

        return self._score(stato)

    # ------------------------------------------------------------------
    # BT STANDARD: ricorsivo, alpha-beta, memoization completa
    # ------------------------------------------------------------------

    def _bt(self, stato, depth, giri, alpha, beta, visited):
        """
        Backtracking standardizzato:
          1. Mosse obbligatorie + score di vittoria early exit
          2. Memoization con chiave COMPLETA
          3. Cutoff → rollout greedy (nessuna ricorsione)
          4. Move ordering: basi prima, GIRA per ultimo
          5. Alpha-beta pruning
          6. Salva in visited e ritorna
        """
        # 1. Auto-mosse + early exit su vittoria
        stato = self._auto_base(stato)
        score = self._score(stato)
        if score >= 520:
            return score

        # 2. Memoization con chiave completa
        key = self._chiave_bt(stato)
        if key in visited:
            return visited[key]

        # 3. Cutoff → rollout
        if depth == 0:
            result = self._rollout(stato)
            if len(visited) < 50_000:
                visited[key] = result
            return result

        mosse = self._mosse(stato)

        # 4. Move ordering
        def priority(m):
            if m[0].endswith("BASE"):
                return 100
            if m[0] == "GIRA":
                return -10
            return 0

        mosse.sort(key=priority, reverse=True)

        best = score

        # 5. Alpha-beta
        for m in mosse:
            if m[0] == "GIRA":
                if giri <= 0:
                    continue
                giri_next = giri - 1
            else:
                giri_next = giri

            s2  = self._applica(stato, m)
            val = self._bt(s2, depth - 1, giri_next, alpha, beta, visited)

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
    # LOAD STATE
    # ------------------------------------------------------------------

    def _load_state(self, stato):
        self.basi    = [list(b) for b in stato[0]]
        self.tableau = [list(c) for c in stato[1]]
        self.riserva = list(stato[2])
        self.tallone = list(stato[3])
        self.pozzo   = list(stato[4])

    # ------------------------------------------------------------------
    # SNAPSHOT
    # ------------------------------------------------------------------

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "s_canfield",
                    "data": {
                        "basi":    self.basi,
                        "tableau": self.tableau,
                        "riserva": self.riserva,
                        "pozzo":   self.pozzo,
                    }
                },
            },
            "mossa": label,
        }

    # ------------------------------------------------------------------
    # GAME LOOP
    # ------------------------------------------------------------------

    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:

        def emit(label):
            if callback_snapshot:
                self._load_state(stato)
                callback_snapshot(self._build_snapshot(label=str(label)))

        self.inizializza()
        stato   = self._stato()
        visited_loop = set()    # rilevamento cicli nel game loop
        visited_bt   = {}       # cache BT condivisa per tutta la partita

        def fine(stato):
            """Emette l'esito e restituisce il GameResult."""
            rimaste = 52 - sum(len(b) for b in stato[0])
            emit("VITTORIA!" if rimaste == 0 else f"Perso: {rimaste} carte rimaste")
            return GameResult(rimaste == 0, rimaste)

        emit("Inizio")

        while True:
            if stop_check and stop_check():
                return fine(stato)

            if stato in visited_loop:
                return fine(stato)
            visited_loop.add(stato)

            mosse = self._mosse(stato)

            best     = mosse[0]
            best_val = float('-inf')
            giri_max = 2

            for m in mosse:
                s2   = self._applica(stato, m)
                giri = giri_max - (1 if m[0] == 'GIRA' else 0)
                val  = self._bt(s2, self.LOOKAHEAD, giri,
                                float('-inf'), float('inf'), visited_bt)

                if val > best_val:
                    best_val = val
                    best     = m

            stato = self._applica(stato, best)
            stato = self._auto_base(stato)

            emit(str(best))

            carte_su_basi = sum(len(b) for b in stato[0])
            if carte_su_basi == 52:
                return fine(stato)


# ---------------------------------------------------------------------------
# INTERFACCIA GUI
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
    engine = GameEngine(game_class=Canfield, semi=SEMI, valori=VALORI52)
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
    Builder layout per S_Canfield.
    Layout: colonne
    Zona "basi": tipo=basi_seme, n=4
    Zona "tableau": tipo=colonne, n=4
    Zona "riserva": tipo=pila
    Zona "pozzo": tipo=pila
    Generato da tools/migra_giochi.py — personalizzare le
    coordinate x/y in base al look desiderato.
    """
    data  = zona.get("data", {})
    nodi  = []
    CARD_W, CARD_H = 48, 64

    GAP_PRIMA_RIGA = 60  # Aumentato per lasciare spazio alla label mossa
    GAP_X, GAP_Y   = 12, 8
    scale = min(width / 600, height / 500, 1.0)
    cw    = int((CARD_W + GAP_X) * scale)
    ch    = int((CARD_H + GAP_Y) * scale)
    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)

    margin_x = int(width  * 0.03)
    margin_y = int(height * 0.03) + GAP_PRIMA_RIGA

    # --- PARAMETRO DISTANZIAMENTO VERTICALE ---
    # Cambia 0.25 per aumentare/diminuire lo spazio tra le carte sovrapposte
    DISTANZA_CASCATA = 0.7


    # ── zona "basi" (basi_seme) ──────────
    basi_raw = data.get("basi", {})
    semi_ord = ["c", "q", "f", "p"]
    for col_i, seme in enumerate(semi_ord):
        pila = basi_raw.get(seme, []) if isinstance(basi_raw, dict) \
               else (basi_raw[col_i] if col_i < len(basi_raw) else [])
        carta = pila[-1] if pila else None
        nodi.append({
            "carta":     carta,
            "x":         margin_x + col_i * cw,
            "y":         margin_y,
            "visibile":  True,
            "cliccabile": False,
            "vuota":     carta is None,
            "size":      (cw_px, ch_px),
            "depth":     len(pila),
        })
    x_basi_end = margin_x + 6 * cw
    y_basi_end = margin_y + ch + GAP_Y * 2

    # ── zona "riserva" (pila) ──────────
    riserva_raw = data.get("riserva", [])
    _pila = riserva_raw if isinstance(riserva_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta":     _carta_pila,
        "x":         x_basi_end,
        "y":         y_basi_end,
        "visibile":  True,
        "cliccabile": False,
        "vuota":     _carta_pila is None,
        "size":      (cw_px, ch_px),
        "depth":     len(_pila),
    })

    # ── zona "pozzo" (pila) ──────────
    pozzo_raw = data.get("pozzo", [])
    _pila = pozzo_raw if isinstance(pozzo_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta":     _carta_pila,
        "x":         x_basi_end + cw * 2,
        "y":         y_basi_end,
        "visibile":  True,
        "cliccabile": False,
        "vuota":     _carta_pila is None,
        "size":      (cw_px, ch_px),
        "depth":     len(_pila),
    })





    # ── zona "tableau" (colonne) ──────────
    tableau_raw = data.get("tableau", [])
    for col_i, col in enumerate(tableau_raw):
        for row_i, carta in enumerate(col):
            e_cima = (row_i == len(col) - 1)
            nodi.append({
                "carta":     carta,
                "x":         margin_x + col_i * cw,
                "y":         y_basi_end + row_i * int(ch_px * DISTANZA_CASCATA),
                "visibile":  True,
                "cliccabile": e_cima,
                "vuota":     False,
                "size":      (cw_px, ch_px),
                "depth":     1,
            })
        if not tableau_raw[col_i]:   # slot vuoto
            nodi.append({
                "carta": None, "x": margin_x + col_i * cw,
                "y": y_basi_end, "visibile": True,
                "cliccabile": False, "vuota": True,
                "size": (cw_px, ch_px), "depth": 0,
            })
    y_tableau_end = y_basi_end + ch + int(max((len(c) for c in tableau_raw), default=0) * ch_px * DISTANZA_CASCATA)

    # # ── zona "riserva" (pila) ──────────
    # riserva_raw = data.get("riserva", [])
    # _pila = riserva_raw if isinstance(riserva_raw, list) else []
    # _carta_pila = _pila[-1] if _pila else None
    # nodi.append({
    #     "carta":     _carta_pila,
    #     "x":         margin_x + 2 * cw * 2,
    #     "y":         y_tableau_end,
    #     "visibile":  True,
    #     "cliccabile": False,
    #     "vuota":     _carta_pila is None,
    #     "size":      (cw_px, ch_px),
    #     "depth":     len(_pila),
    # })
    #
    # # ── zona "pozzo" (pila) ──────────
    # pozzo_raw = data.get("pozzo", [])
    # _pila = pozzo_raw if isinstance(pozzo_raw, list) else []
    # _carta_pila = _pila[-1] if _pila else None
    # nodi.append({
    #     "carta":     _carta_pila,
    #     "x":         margin_x + 3 * cw * 2,
    #     "y":         y_tableau_end,
    #     "visibile":  True,
    #     "cliccabile": False,
    #     "vuota":     _carta_pila is None,
    #     "size":      (cw_px, ch_px),
    #     "depth":     len(_pila),
    # })

    return nodi
