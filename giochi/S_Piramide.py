"""
giochi/S_Piramide.py
=======================

Regole:
  - Piramide di 28 carte (7 righe). Somma target: 10 (40c) o 13 (52c).
  - I Re (K) si eliminano singolarmente.
  - Il motore utilizza il backtracking per esplorare le mosse migliori.

BT standardizzato:
  - Stato piramide rappresentato come array piatto di 28 slot (no deepcopy).
  - _bt() ricorsivo con memoization completa (dict per partita, max 50k).
  - Alpha-beta pruning.
  - Move ordering: coppie di valore alto prima (liberano più carta sopra).
  - Stop check a ogni frame ricorsivo.
"""

import itertools
import random
import time
from statistics import mean, stdev
from core.output_config import OutputConfigBuilder
from giochi.costanti import * #SEMI, VALORI52, VALORI40
from core.game_engine import GameEngine, GameResult


#: Informazioni per la GUI
GIOCO_INFO = {
    "nome": "S_Piramide",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo, secondo «Mazzo».\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re 11, 12 e 13 con 52 carte, 8, 9 e 10 con 40.\n"
        "- Opzioni: Mazzo: 40 o 52 carte (40).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 24 carte coperte con 52 carte, 12 con 40.\n"
        "- Altre zone: pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e la cima del pozzo.\n"
        "- Eliminazioni: un Re da solo o due carte che insieme fanno 13 con 52 carte, 10 con 40.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: si gira una carta alla volta sul pozzo, solo quando non ci sono altre mosse.\n"
        "- Giri del tallone: due: finito il tallone, il pozzo si capovolge senza mescolare una volta sola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: la piramide è vuota.\n"
        "- Sconfitta: il secondo giro del tallone è finito e restano carte nella piramide.\n"
        "- Risultato: carte rimaste nella piramide (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: dal pozzo si può accoppiare solo la cima con una carta della piramide.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "mazzo", "etichetta": "Mazzo", "tipo": "scelta", "opzioni": ["40 carte", "52 carte"], "default": "40 carte"},
        {"chiave": "n_partite", "etichetta": "Numero mazzi (N)",
         "tipo": "intero", "min": 1, "max": DEFAULT_NMAX_PARTITE, "default": DEFAULT_N_PARTITE},
        {"chiave": "lookahead_max", "etichetta": "Look-ahead massimo",
         "tipo": "intero", "min": 1, "max": 6, "default": 2},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Piramide 7 righe + tallone + pozzo | libere evidenziate | eliminate: --")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {"nome": "carte_eliminate","tipo": "contatore", "etichetta": "Carte Eliminate"},
            {"nome": "tallone",        "tipo": "pila",      "etichetta": "Tallone"},
            {"nome": "pozzo",          "tipo": "pila",      "etichetta": "Pozzo"},
            {"nome": "piramide",       "tipo": "colonne",   "etichetta": "Piramide",
             "scoperte": True, "cima_attiva": True},
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Piramide",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


# ---------------------------------------------------------------------------
# Builder nodi (usato dal renderer esterno)
# ---------------------------------------------------------------------------

def build_nodi_piramide(piramide, width=420):
    nodi = []
    dx = 48 * 0.9
    dy = 64 * 0.6
    cx = width // 2
    for r, riga in enumerate(piramide):
        for c, slot in enumerate(riga):
            carta   = slot['c']
            blocchi = slot['b']
            x = cx + (c - r / 2) * dx - 24
            y = 60 + r * dy
            nodi.append({
                "carta": carta,
                "x": x, "y": y,
                "visibile": carta is not None,
                "cliccabile": (blocchi == 0 and carta is not None)
            })
    return nodi


def format_mossa(m):
    tipo = m[0]
    if tipo == 'K_PIR':    return f"Scarta K piramide ({m[1]},{m[2]})"
    if tipo == 'K_POZ':    return "Scarta K dal pozzo"
    if tipo == 'COPPIA_PIR': return f"Coppia piramide ({m[1]},{m[2]})-({m[3]},{m[4]})"
    if tipo == 'COPPIA_MIX': return f"Coppia pozzo + piramide ({m[1]},{m[2]})"
    return str(m)


# ---------------------------------------------------------------------------
# Stato piramide: array piatto di 28 elementi
# (r*100+c → indice nella lista; blocchi calcolati on-the-fly)
# ---------------------------------------------------------------------------

def _pir_a_array(piramide):
    """Converte la struttura annidata in lista piatta di 28 carte (o None)."""
    arr = []
    for riga in piramide:
        for slot in riga:
            arr.append(slot['c'])
    return arr


def _blocchi(arr, idx, r, c):
    """Conta quante carte non-eliminate coprono la slot (r,c)."""
    if r == 6:
        return 0
    # Le due carte che coprono (r,c) sono in riga r+1, colonne c e c+1
    # Indice nella lista piatta per riga r+1: offset_riga(r+1) + col
    offset = (r + 1) * (r + 2) // 2  # numero di slot prima della riga r+1
    b = 0
    # carta in (r+1, c)
    if arr[offset + c] is not None:
        b += 1
    # carta in (r+1, c+1)
    if arr[offset + c + 1] is not None:
        b += 1
    return b


def _libere_arr(arr):
    """Ritorna lista di (indice_flat, r, c, carta) per slot liberi."""
    libere = []
    idx = 0
    for r in range(7):
        for c in range(r + 1):
            carta = arr[idx]
            if carta is not None and _blocchi(arr, idx, r, c) == 0:
                libere.append((idx, r, c, carta))
            idx += 1
    return libere


def _libera_sopra_arr(arr, r, c):
    """Ritorna una copia di arr con i blocchi degli slot sopra (r,c) decrementati."""
    # Non modificare arr direttamente: ritorna lista modificata
    # I blocchi sono calcolati on-the-fly da _blocchi(); basta azzerare la carta
    # nella slot corrente — le carte sopra diventeranno automaticamente libere.
    return arr  # nessun side-effect necessario: _blocchi usa arr live


# ---------------------------------------------------------------------------
# Classe principale
# ---------------------------------------------------------------------------

class Piramide:

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        if mazzo_fisso:
            self.mazzo = [tuple(c) for c in mazzo_fisso]
        else:
            self.mazzo = list(itertools.product(valori, semi))
            random.shuffle(self.mazzo)
        self.LOOKAHEAD = lookahead
        self.SOMMA     = 10 if len(valori) == 10 else 13
        self.VALORI    = valori
        self.SEMI      = semi
        self._mazzo_orig = list(self.mazzo)

        self.carte_eliminate = 4   # i 4 K si scartano comunque
        self.NUM_TURNI = 2

        self.tallone  = self.mazzo[28:]
        self.pozzo    = []
        self.piramide = self._crea_piramide(self.mazzo[:28])

    def _crea_piramide(self, carte):
        pir = []
        idx = 0
        for r in range(1, 8):
            riga = []
            for _ in range(r):
                contatore = 2 if r < 7 else 0
                riga.append({'c': carte[idx], 'b': contatore, 'r': r})
                idx += 1
            pir.append(riga)
        return pir

    def _get_val(self, carta):
        if not carta:
            return -1
        return self.VALORI.index(carta[0]) + 1

    # ------------------------------------------------------------------
    # Operazioni su array piatto (immutabile: restituiscono nuovo array)
    # ------------------------------------------------------------------

    def _elimina_arr(self, arr, idx):
        """Ritorna nuovo array con la slot `idx` azzerata."""
        nuovo = list(arr)
        nuovo[idx] = None
        return nuovo

    def _trova_mosse_arr(self, arr, pozzo):
        """Trova tutte le mosse legali sullo stato (arr, pozzo)."""
        libere = _libere_arr(arr)
        mosse  = []

        for idx, r, c, carta in libere:
            if carta[0] == 'K':
                mosse.append(('K_PIR', r, c, idx))

        if pozzo and pozzo[0][0] == 'K':
            mosse.append(('K_POZ',))

        for i in range(len(libere)):
            for j in range(i + 1, len(libere)):
                idx1, r1, c1, carta1 = libere[i]
                idx2, r2, c2, carta2 = libere[j]
                if self._get_val(carta1) + self._get_val(carta2) == self.SOMMA:
                    mosse.append(('COPPIA_PIR', r1, c1, r2, c2, idx1, idx2))

        if pozzo:
            vp = self._get_val(pozzo[0])
            for idx, r, c, carta in libere:
                if vp + self._get_val(carta) == self.SOMMA:
                    mosse.append(('COPPIA_MIX', r, c, idx))

        return mosse

    def _applica_arr(self, arr, pozzo, mossa):
        """Applica una mossa su (arr, pozzo) immutabili, ritorna (nuovo_arr, nuovo_pozzo)."""
        nuovo = list(arr)
        npoz  = list(pozzo)

        t = mossa[0]
        if t == 'K_PIR':
            nuovo[mossa[3]] = None
        elif t == 'K_POZ':
            npoz.pop(0)
        elif t == 'COPPIA_PIR':
            nuovo[mossa[5]] = None
            nuovo[mossa[6]] = None
        elif t == 'COPPIA_MIX':
            npoz.pop(0)
            nuovo[mossa[3]] = None

        return tuple(nuovo), tuple(npoz)

    # ------------------------------------------------------------------
    # EURISTICA
    # ------------------------------------------------------------------

    def _valuta_arr(self, arr):
        """Score: carta eliminata in riga alta vale di più (sblocca molte carte)."""
        score = 0
        idx   = 0
        for r in range(7):
            for c in range(r + 1):
                if arr[idx] is None:
                    score += (10 - r)   # riga 0 = 10 pt, riga 6 = 4 pt
                idx += 1
        return score

    # ------------------------------------------------------------------
    # Move ordering
    # ------------------------------------------------------------------

    def _mossa_priority(self, mossa, arr, pozzo):
        """Priorità: coppie di valore alto liberano più slot nelle righe superiori."""
        t = mossa[0]
        if t == 'K_PIR':
            return 50
        if t == 'K_POZ':
            return 45
        if t == 'COPPIA_PIR':
            # priorità per riga più alta (r più piccolo → sblocca di più)
            return 30 + (6 - mossa[1]) + (6 - mossa[3])
        if t == 'COPPIA_MIX':
            return 20 + (6 - mossa[1])
        return 0

    # ------------------------------------------------------------------
    # BT STANDARD
    # ------------------------------------------------------------------

    def _bt(self, arr, pozzo, depth, alpha, beta, visited, stop_check):
        """
        Backtracking standardizzato:
          1. Stop check a ogni frame
          2. Memoization con chiave (arr, pozzo) completa
          3. Cutoff → euristica
          4. Move ordering: sblocca righe alte prima
          5. Alpha-beta pruning
          6. Salva in visited
        """
        # 1. Stop check
        if stop_check and stop_check():
            return self._valuta_arr(arr)

        # 2. Memoization
        key = (arr, tuple(pozzo) if not isinstance(pozzo, tuple) else pozzo)
        if key in visited:
            return visited[key]

        # 3. Mosse disponibili
        mosse = self._trova_mosse_arr(arr, pozzo)

        # Cutoff o nessuna mossa → euristica
        if depth == 0 or not mosse:
            score = self._valuta_arr(arr)
            if len(visited) < 50_000:
                visited[key] = score
            return score

        # 4. Move ordering
        mosse.sort(key=lambda m: self._mossa_priority(m, arr, pozzo), reverse=True)

        # 5. Alpha-beta
        best = self._valuta_arr(arr)

        for m in mosse:
            nuovo_arr, nuovo_poz = self._applica_arr(arr, pozzo, m)
            val = self._bt(nuovo_arr, nuovo_poz, depth - 1,
                           alpha, beta, visited, stop_check)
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
    # Wrapper per interfaccia vecchia (piramide annidata → mosse → applica)
    # ------------------------------------------------------------------

    def _trova_mosse(self, pir, pozzo):
        arr   = tuple(_pir_a_array(pir))
        mosse = self._trova_mosse_arr(arr, pozzo)
        # Converte al formato vecchio (senza idx flat) per _esegui_mossa
        return [m[:5] if m[0].startswith('COPPIA_PIR') else
                m[:3] if m[0] == 'K_PIR' else m
                for m in mosse]

    def _libera_sopra(self, pir, r, c):
        if r > 0:
            if c > 0:    pir[r-1][c-1]['b'] -= 1
            if c < r:    pir[r-1][c]['b']   -= 1

    def _esegui_mossa(self, pir, pozzo, mossa):
        """Applica mossa sulla struttura annidata (usata nel loop principale)."""
        import copy
        new_pir = copy.deepcopy(pir)
        new_poz = list(pozzo)

        t = mossa[0]
        if t == 'K_PIR':
            self._libera_sopra(new_pir, mossa[1], mossa[2])
            new_pir[mossa[1]][mossa[2]]['c'] = None
        elif t == 'K_POZ':
            new_poz.pop(0)
        elif t == 'COPPIA_PIR':
            self._libera_sopra(new_pir, mossa[1], mossa[2])
            self._libera_sopra(new_pir, mossa[3], mossa[4])
            new_pir[mossa[1]][mossa[2]]['c'] = None
            new_pir[mossa[3]][mossa[4]]['c'] = None
        elif t == 'COPPIA_MIX':
            new_poz.pop(0)
            self._libera_sopra(new_pir, mossa[1], mossa[2])
            new_pir[mossa[1]][mossa[2]]['c'] = None

        return new_pir, new_poz

    # ------------------------------------------------------------------
    # SNAPSHOT
    # ------------------------------------------------------------------

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "s_piramide",
                    "data": {
                        "tallone":        list(self.tallone),
                        "pozzo":          list(self.pozzo),
                        "piramide":       self.piramide,
                        "carte_eliminate": self.carte_eliminate,
                    }
                }
            },
            "mossa": label
        }

    def carte_restanti(self):
        return sum(1 for riga in self.piramide for s in riga if s['c'] is not None)

    # ------------------------------------------------------------------
    # GAME LOOP
    # ------------------------------------------------------------------

    def gioca(self, stop_check=None, callback_snapshot=None):

        def emit(label):
            if not callback_snapshot:
                return
            callback_snapshot(self._build_snapshot(label=str(label)))

        # Cache BT condivisa per tutta la partita
        visited = {}
        self._stop_check = stop_check

        emit('Inizio')

        for turno in range(self.NUM_TURNI):
            if turno > 0:
                self.tallone = list(reversed(self.pozzo))
                self.pozzo   = []
                emit("Ribalta il pozzo")

            while self.tallone:
                self.pozzo.insert(0, self.tallone.pop(0))
                emit("Pesca dal tallone")

                while True:
                    mosse = self._trova_mosse(self.piramide, self.pozzo)
                    if not mosse:
                        break

                    if len(mosse) == 1:
                        best_mossa = mosse[0]
                    else:
                        # BT standard su array piatto
                        arr = tuple(_pir_a_array(self.piramide))
                        poz = tuple(self.pozzo)

                        punteggi = []
                        for m in mosse:
                            # Converti mossa vecchio→ nuovo formato per _applica_arr
                            m_ext = self._mossa_a_ext(m, arr)
                            nuovo_arr, nuovo_poz = self._applica_arr(arr, poz, m_ext)
                            punteggi.append(
                                self._bt(nuovo_arr, nuovo_poz,
                                         self.LOOKAHEAD - 1,
                                         float('-inf'), float('inf'),
                                         visited, stop_check)
                            )
                        best_mossa = mosse[punteggi.index(max(punteggi))]

                    self.piramide, self.pozzo = self._esegui_mossa(
                        self.piramide, self.pozzo, best_mossa
                    )
                    t = best_mossa[0]
                    if t in ('K_PIR', 'K_POZ'):
                        self.carte_eliminate += 1
                    elif t in ('COPPIA_PIR', 'COPPIA_MIX'):
                        self.carte_eliminate += 2

                    emit(format_mossa(best_mossa))

            if self.carte_restanti() == 0:
                break

        res = self.carte_restanti()
        emit("VITTORIA!" if res == 0 else f"Perso: {res} carte rimaste")
        return GameResult(res == 0, res)

    def _mossa_a_ext(self, mossa, arr):
        """
        Aggiunge l'indice flat alla mossa (formato vecchio → nuovo per _applica_arr).
        """
        t = mossa[0]
        if t == 'K_PIR':
            r, c = mossa[1], mossa[2]
            idx  = r * (r + 1) // 2 + c
            return ('K_PIR', r, c, idx)
        if t == 'COPPIA_PIR':
            r1, c1, r2, c2 = mossa[1], mossa[2], mossa[3], mossa[4]
            idx1 = r1 * (r1 + 1) // 2 + c1
            idx2 = r2 * (r2 + 1) // 2 + c2
            return ('COPPIA_PIR', r1, c1, r2, c2, idx1, idx2)
        if t == 'COPPIA_MIX':
            r, c = mossa[1], mossa[2]
            idx  = r * (r + 1) // 2 + c
            return ('COPPIA_MIX', r, c, idx)
        return mossa   # K_POZ non ha indici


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
    stop_flag=None
):
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52

    def _genera_mazzo_piramide():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(
        game_class=Piramide,
        semi=SEMI,
        valori=valori,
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
        generator_fn=_genera_mazzo_piramide,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """
    Builder layout per S_Piramide.
    Layout: colonne
    Zona "mazzo": tipo=pila
    Zona "carte_eliminate": tipo=contatore
    Zona "tallone": tipo=pila
    Zona "pozzo": tipo=pila
    Zona "piramide": tipo=colonne
    Generato da tools/migra_giochi.py — personalizzare le
    coordinate x/y in base al look desiderato.
    """
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_PRIMA_RIGA = 60  # Aumentato per lasciare spazio alla label mossa
    GAP_X, GAP_Y = 12, 8

    scale = min(width / 600, height / 500, 1.0)
    cw = int((CARD_W + GAP_X) * scale)
    ch = int((CARD_H + GAP_Y) * scale)
    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)

    margin_x = int(width * 0.03)
    margin_y = int(height * 0.03) + GAP_PRIMA_RIGA

    # ── zona "carte_eliminate" (contatore) ──────────
    carte_eliminate_raw = data.get("carte_eliminate", [])
    _n_carte_eliminate = (
        carte_eliminate_raw if isinstance(carte_eliminate_raw, int)
        else len(carte_eliminate_raw)
    )
    nodi.append({
        "carta": None,
        "x": margin_x + 1 * cw * 2,
        "y": margin_y,
        "visibile": True,
        "cliccabile": False,
        "vuota": False,
        "size": (cw_px, ch_px),
        "depth": _n_carte_eliminate,
        # ── rendering contatore ──
        "tipo": "contatore",
        "label": "Eliminate",
        "valore": _n_carte_eliminate,
    })

    # ── zona "tallone" (pila coperta) ──────────
    tallone_raw = data.get("tallone", [])
    _pila = tallone_raw if isinstance(tallone_raw, list) else []
    nodi.append({
        "carta": "##" if _pila else None,  # dorso se presente, vuoto se esaurito
        "x": margin_x + 2 * cw * 2,
        "y": margin_y,
        "visibile": True,
        "cliccabile": False,
        "vuota": not bool(_pila),
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "pozzo" (pila) ──────────
    pozzo_raw = data.get("pozzo", [])
    _pila = pozzo_raw if isinstance(pozzo_raw, list) else []
    _carta_pila = _pila[0] if _pila else None
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + 3 * cw * 2,
        "y": margin_y,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "piramide" (struttura a righe con slot {'c','b','r'}) ──
    piramide_raw = data.get("piramide", [])
    dx = cw_px * 1.05
    dy = ch_px * 0.62
    cx_center = width / 2 - 20

    for r, riga in enumerate(piramide_raw):
        for c, slot in enumerate(riga):
            carta = slot.get("c") if isinstance(slot, dict) else slot
            bloccata = slot.get("b", 0) > 0 if isinstance(slot, dict) else False
            x = int(cx_center + (c - r / 2) * dx - cw_px / 2)
            y = int(margin_y + ch_px * 0.8 + r * dy) + GAP_PRIMA_RIGA  # lascia spazio per la riga superiore
            nodi.append({
                "carta": carta,
                "x": x,
                "y": y,
                "visibile": carta is not None,
                "cliccabile": (not bloccata and carta is not None),
                "vuota": carta is None,
                "size": (cw_px, ch_px),
                "depth": 1,
            })
    y_piramide_end = margin_y + ch * 4

    return nodi
