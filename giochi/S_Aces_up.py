"""
giochi/S_Aces_up.py
===================

Regole:
  - Si scoprono 4 carte alla volta (una per colonna).
  - Si può scartare la carta in cima a una colonna (l'ultima della lista) se esiste un'altra carta
    dello stesso seme di valore superiore in cima ad un'altra colonna.
  - Si può spostare la carta in cima a una colonna NON VUOTA in una colonna
    VUOTA (una mossa alla volta).
  - Si vince se a fine mazzo restano esattamente 4 carte (un asso per seme).

Approccio BT standardizzato:
  - DFS iterativo (stack esplicito) per esplorare tutte le sequenze di mosse
    in un singolo turno; stato hashabile (tuple) con deduplicazione.
  - Look-ahead multi-turno: _bt() ricorsivo con memoization inter-turno
    tramite dizionario condiviso per l'intera partita.
  - Nessun deepcopy: lo stato è immutabile (tuple di tuple).
"""

import itertools
import random
from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, VALORI40, carta_str, mazzo_str, tableau_str, _LK_MAX

BORDO40 = 40 * '-'
BORDO80 = 80 * '-'

GIOCO_INFO = {
    "nome": "S_Aces_up",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52 o 40, un mazzo, secondo «Tipo mazzo».\n"
        "- Ordine dei valori: dal 2 (basso) al Re e poi l'Asso, il più alto.\n"
        "- Opzioni: Tipo mazzo: 52 o 40 carte (52).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 colonne, vuote.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo.\n"
        "- Altre zone: pila degli scarti, vuota.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna.\n"
        "- Eliminazioni: una carta, se l'ultima di un'altra colonna ha lo stesso seme e valore più alto.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una colonna vuota va l'ultima carta di una colonna che ne ha almeno due.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni colonna, solo quando non ci sono altre mosse.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: restano solo i 4 Assi.\n"
        "- Sconfitta: il tallone è finito, non ci sono altre mosse e restano più di 4 carte.\n"
        "- Risultato: carte rimaste oltre le ultime 4 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: con più colonne vuote si riempie prima quella più a sinistra.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {
            "chiave":    "mazzo",
            "etichetta": "Tipo mazzo",
            "tipo":      "scelta",
            "opzioni":   ["40 carte", "52 carte"],
            "default":   "52 carte",
        },
        {
            "chiave":    "lookahead_max",
            "etichetta": "Look-ahead massimo (turni)",
            "tipo":      "intero",
            "min":       1,
            "max":       LK_MAX,
            "default":   2,
        },
        {
            "chiave":    "n_partite",
            "etichetta": "Numero di partite",
            "tipo":      "intero",
            "min":       1,
            "max":       DEFAULT_NMAX_PARTITE,
            "default":   DEFAULT_N_PARTITE,
        },
    ],
    "output": (
    OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("4 colonne verticali + scarti | Col0 Col1 Col2 Col3 | Scarti: N")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {
                "nome": "tableau",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 4,
                "scoperte": True,
                "cima_attiva": True
            },
            {
                "nome": "scarti",
                "tipo": "pila",
                "etichetta": "Scarti"
            },
            {
                "nome": "mazzo",
                "tipo": "contatore",
                "etichetta": "Tallone"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Aces_up",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}

class Stato:
    """Rappresenta lo stato completo delle 4 colonne come tuple hashabile."""
    __slots__ = ('tableau',)

    def __init__(self, tableau):
        self.tableau = tuple(tuple(col) for col in tableau)

    def __eq__(self, other):
        return self.tableau == other.tableau

    def __hash__(self):
        return hash(self.tableau)

    def as_lists(self):
        return [list(col) for col in self.tableau]


# ---------------------------------------------------------------------------
# Logica di gioco (funzioni pure)
# ---------------------------------------------------------------------------

def _rank(carta, valori_ordinati):
    return valori_ordinati.index(carta[0])

def mosse_scarta(tableau, valori_ordinati):
    mosse = []
    for k in range(4):
        if not tableau[k]:
            continue
        ck = tableau[k][-1]
        rkv = _rank(ck, valori_ordinati)
        cks = ck[1]
        for j in range(4):
            if j == k or not tableau[j]:
                continue
            cj = tableau[j][-1]
            if cj[1] == cks and _rank(cj, valori_ordinati) > rkv:
                mosse.append(k)
                break
    return mosse

def applica_scarta(tableau, col):
    t = [list(c) for c in tableau]
    t[col].pop()
    return t

def mosse_sposta(tableau):
    vuote  = [k for k in range(4) if not tableau[k]]
    spesse = [k for k in range(4) if len(tableau[k]) > 1]
    if not vuote or not spesse:
        return []
    prima_vuota = vuote[0]
    return [(da, prima_vuota) for da in spesse]

def applica_sposta(tableau, da, a):
    t = [list(c) for c in tableau]
    carta = t[da].pop()
    t[a].append(carta)
    return t

def carte_rimaste(tableau):
    return sum(len(col) for col in tableau)


# ---------------------------------------------------------------------------
# DFS su un singolo turno (stack esplicito, deduplicazione per-turno)
# ---------------------------------------------------------------------------

def _dfs_turno(tableau_iniziale, valori_ordinati, limite_depth=300):
    """
    DFS completa su un singolo turno.
    Ritorna dict {Stato: path} con tutti gli stati finali raggiungibili.
    """
    stato0   = Stato(tableau_iniziale)
    stack    = [(stato0, [])]
    visitati = {stato0}
    stati_finali = {}

    while stack:
        stato_cur, path = stack.pop()
        if len(path) > limite_depth:
            continue

        t  = stato_cur.as_lists()
        ms = mosse_scarta(t, valori_ordinati)
        mp = mosse_sposta(t)

        if not ms and not mp:
            if stato_cur not in stati_finali:
                stati_finali[stato_cur] = path
            continue

        for col in ms:
            t2 = applica_scarta(t, col)
            s2 = Stato(t2)
            if s2 not in visitati:
                visitati.add(s2)
                desc = f"scarta col {col} ({t[col][-1][0]+t[col][-1][1]})"
                stack.append((s2, path + [desc]))

        for da, a in mp:
            t2 = applica_sposta(t, da, a)
            s2 = Stato(t2)
            if s2 not in visitati:
                visitati.add(s2)
                desc = f"sposta col {da}\u2192{a} ({t[da][-1][0]+t[da][-1][1]})"
                stack.append((s2, path + [desc]))

    if not stati_finali:
        stati_finali[stato0] = []

    return stati_finali


# ---------------------------------------------------------------------------
# BT standard: look-ahead con memoization inter-turno
# ---------------------------------------------------------------------------

def _bt(tableau, valori_ordinati, mazzo_res, turni_rimasti, memo):
    """
    Valuta ricorsivamente un tableau con look-ahead multi-turno.

    BT standardizzato:
      - Chiave completa: (tableau_tuple, mazzo_tuple_parziale, turni_rimasti)
      - Memoization tramite dizionario `memo` condiviso per tutta la partita
      - Nessun deepcopy: stato immutabile (tuple)
      - Ritorna (carte_minime, colonne_vuote_massime)
    """
    if turni_rimasti == 0 or len(mazzo_res) < 4:
        cr    = carte_rimaste(tableau)
        vuote = sum(1 for col in tableau if not col)
        return cr, vuote

    # Chiave per la memoization: rappresentazione completa dello stato
    key = (
        tuple(tuple(col) for col in tableau),
        tuple(mazzo_res[:8]),
        turni_rimasti,
    )
    if key in memo:
        return memo[key]

    # Scopri le 4 carte del prossimo turno
    nuovo_mazzo = list(mazzo_res)
    t2 = [list(col) for col in tableau]
    for k in range(4):
        t2[k].append(nuovo_mazzo.pop(0))

    # DFS completa su quel turno
    stati_finali = _dfs_turno(t2, valori_ordinati)

    miglior_cr    = 9999
    miglior_vuote = 0
    for stato_f in stati_finali:
        cr, vuote = _bt(stato_f.as_lists(), valori_ordinati,
                        nuovo_mazzo, turni_rimasti - 1, memo)
        if cr < miglior_cr or (cr == miglior_cr and vuote > miglior_vuote):
            miglior_cr    = cr
            miglior_vuote = vuote

    result = (miglior_cr, miglior_vuote)
    if len(memo) < 50_000:
        memo[key] = result
    return result

def risolvi_turno(tableau_iniziale, valori_ordinati, mazzo_rimanente=None,
                  lookahead=1, memo=None):
    """
    Trova la sequenza ottimale di mosse per il turno corrente.
    Usa il dizionario `memo` condiviso per memoization inter-turno.
    """
    if mazzo_rimanente is None:
        mazzo_rimanente = []
    if memo is None:
        memo = {}

    stati_finali = _dfs_turno(tableau_iniziale, valori_ordinati)

    miglior_path    = []
    miglior_tableau = tableau_iniziale
    miglior_cr      = 9999
    miglior_vuote   = 0

    for stato_f, path in stati_finali.items():
        t_f = stato_f.as_lists()
        if lookahead <= 1:
            cr    = carte_rimaste(t_f)
            vuote = sum(1 for col in t_f if not col)
        else:
            cr, vuote = _bt(t_f, valori_ordinati,
                            list(mazzo_rimanente), lookahead - 1, memo)

        if cr < miglior_cr or (cr == miglior_cr and vuote > miglior_vuote):
            miglior_cr      = cr
            miglior_vuote   = vuote
            miglior_path    = path
            miglior_tableau = t_f

    return miglior_tableau, miglior_path


# ---------------------------------------------------------------------------
# Classe principale
# ---------------------------------------------------------------------------

class AcesUp:
    def __init__(self, semi, valori, ok_mostra=True, mazzo_fisso=None, lookahead=1):
        if mazzo_fisso:
            self.mazzo = list(mazzo_fisso)
        else:
            self.mazzo = list(itertools.product(valori, semi))
            random.shuffle(self.mazzo)

        self._mazzo_orig = list(self.mazzo)
        self.tallone = list(self.mazzo)
        valori_ord = list(valori)
        asso = valori_ord.pop(0)
        valori_ord.append(asso)
        self.valori_ordinati = valori_ord

        self.ok_mostra  = ok_mostra
        self.lookahead  = lookahead
        self.tableau    = [[], [], [], []]
        self.scarti     = []

    def _scopri4carte(self):
        for k in range(4):
            carta = self.mazzo.pop(0)
            self.tableau[k].append(carta)

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "s_aces_up",
                    "data": {
                        "tableau": [list(c) for c in self.tableau],
                        "scarti": list(self.scarti),
                        "mazzo": len(self.mazzo),
                    },
                }
            },
            "mossa": label,
        }

    def gioca(self, stop_check=None, callback_snapshot=None):
        def emit(label):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label=str(label)))

        emit('Inizio')

        # Dizionario di memoization condiviso per tutta la partita (BT std)
        memo = {}
        turno = 0
        while self.mazzo:
            if stop_check and stop_check():
                break
            turno += 1
            self._scopri4carte()
            emit(f'Turno {turno} – scopri 4 carte')

            carte_prima = sum(len(c) for c in self.tableau)
            tableau_ottimo, mosse = risolvi_turno(
                self.tableau, self.valori_ordinati,
                mazzo_rimanente=list(self.mazzo),
                lookahead=self.lookahead,
                memo=memo,
            )
            self._applica_tableau_ottimo(tableau_ottimo, carte_prima, mosse, callback_snapshot)

        cr = sum(len(col) for col in self.tableau) - 4
        vittoria = (cr == 0)
        emit("VITTORIA!" if vittoria else f"Perso: {cr} carte rimaste")
        return GameResult(vittoria, cr)

    def _applica_tableau_ottimo(self, tableau_ottimo, carte_prima, mosse, callback_snapshot):
        def emit(label):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label=str(label)))

        for mossa in mosse:
            carta_s = mossa.split('(')[1].rstrip(')')
            seme = carta_s[-1]
            valore = carta_s[:-1]

            if mossa.startswith('scarta'):
                col_idx = int(mossa.split('col ')[1].split(' ')[0])
                self.tableau[col_idx].pop()
                self.scarti.insert(0, (valore, seme))
            elif mossa.startswith('sposta'):
                da_a = mossa.split('col ')[1].split(' ')[0]
                da, a = map(int, da_a.split('\u2192'))
                carta = self.tableau[da].pop()
                self.tableau[a].append(carta)

            carta_ss = carta_str((valore, seme))
            mossa_formattata = mossa.replace(carta_s, carta_ss)
            emit(mossa_formattata)

        self.tableau = [list(col) for col in tableau_ottimo]


# ---------------------------------------------------------------------------
# Interfaccia GUI
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
        params,
        callback_partita=None, callback_stat=None,
        callback_progresso=None, callback_distribuzione=None,
        callback_mazzo_vinto=None, callback_fine=None,
        stop_flag=None,
):
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52

    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=AcesUp, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
        generator_fn=_genera_mazzo,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """
    Builder layout per S_Aces_up.
    Layout: colonne
    Zona "tableau": tipo=colonne, n=4
    Zona "scarti": tipo=pila
    Zona "mazzo": tipo=contatore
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
                "y": margin_y + row_i * int(ch_px * 0.7),   # 0.25 > 0.7
                "visibile": True,
                "cliccabile": e_cima,
                "vuoto": False,
                "size": (cw_px, ch_px),
                "depth": 1,
            })
        if not tableau_raw[col_i]:  # slot vuoto
            nodi.append({
                "carta": None, "x": margin_x + col_i * cw,
                "y": margin_y, "visibile": True,
                "cliccabile": False, "vuoto": True,
                "size": (cw_px, ch_px), "depth": 0,
            })
    y_tableau_end = margin_y + ch + int(max((len(c) for c in tableau_raw), default=0) * ch_px * 0.25)

    # ── zona "scarti" (pila) ──────────
    scarti_raw = data.get("scarti", [])
    _pila = scarti_raw if isinstance(scarti_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + 2 * cw * 3,
        "y": margin_y,                         #may_tableau_end,
        "visibile": True,
        "cliccabile": False,
        "vuoto": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "mazzo" (contatore) ──────────
    mazzo_raw = data.get("mazzo", [])
    # Zona contatore "mazzo": renderizzata da _ContatoreWidget.
    _v_mazzo = mazzo_raw if isinstance(mazzo_raw, int) \
        else len(mazzo_raw)
    nodi.append({
        "tipo": "contatore",
        "label": "Tallone",
        "valore": _v_mazzo,
        "x": margin_x + 2 * cw * 2,
        "y": margin_y,                ##may_tableau_end,
        "visibile": True,
        "cliccabile": False,
        "size": (cw_px, ch_px),
    })

    return nodi
