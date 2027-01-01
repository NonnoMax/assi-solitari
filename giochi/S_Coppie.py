"""
giochi/S_Coppie.py
==================

Solitario Coppie: eliminazione di coppie di carte libere agli estremi delle righe.

BT standardizzato:
  - Cache `visited` persistente per tutta la partita (non svuotata a ogni mossa).
  - Move ordering: prima le coppie che liberano estremi adiacenti.
  - Alpha-beta pruning.
  - Stato immutabile (tuple of tuples con None per slot vuoti).
"""

from typing import Callable, Optional

import itertools
import random
import time
from statistics import mean, stdev

from core.output_config import OutputConfigBuilder
from giochi.costanti import * #SEMI, VALORI52, _SEMI_ICON
from core.game_engine import GameEngine, GameResult

#: Informazioni per la GUI
GIOCO_INFO = {
    "nome": "S_Coppie",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: contano solo i valori uguali e i semi uguali.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 file da 13 carte (52 in tutto).\n"
        "- Carte coperte: non applicabile.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la prima e l'ultima di ogni fila.\n"
        "- Eliminazioni: due carte dello stesso valore o dello stesso seme.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: non ci sono più coppie da eliminare.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si possono eliminare insieme anche i due estremi della stessa fila.\n"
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
        .tableau("4 righe da 13 | carte presenti o vuoto (eliminata) | libere marcate")
        .build()
    ),
    "tableau_spec": {
        "layout": "righe",
        "zone": [
            {
                "nome": "coppie",
                "tipo": "righe",
                "etichetta": "Tableau",
                "n": 4,
                "scoperte": True,
                "cima_attiva": False
            }
        ]
    }
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Coppie",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class Coppie:

    def __init__(self, SEMI, VALORI, lookahead=2, mazzo_fisso=None):
        self.SEMI     = SEMI
        self.VALORI   = VALORI
        self.LOOKAHEAD = max(1, lookahead)

        if mazzo_fisso:
            full_mazzo = [tuple(c) for c in mazzo_fisso]
        else:
            full_mazzo = list(itertools.product(VALORI, SEMI))
            random.shuffle(full_mazzo)

        self._mazzo_orig = list(full_mazzo)

        self.coppie = [
            list(full_mazzo[k * 13: (k + 1) * 13])
            for k in range(4)
        ]
        self.carte_rimaste = 52

    def get_valore_seme(self, carta):
        if not carta:
            return None, None
        return self.VALORI.index(carta[0]), carta[1]

    # ------------------------------------------------------------------
    # Carte libere (estremi di ogni riga)
    # ------------------------------------------------------------------

    def _get_libere(self, stato_coppie):
        libere = []
        for r in range(4):
            riga = stato_coppie[r]
            for i in range(len(riga)):
                if riga[i] is not None:
                    libere.append((riga[i], r, i))
                    break
            for i in reversed(range(len(riga))):
                if riga[i] is not None:
                    if not (libere and libere[-1][1] == r and libere[-1][2] == i):
                        libere.append((riga[i], r, i))
                    break
        return libere

    # ------------------------------------------------------------------
    # EURISTICA
    # ------------------------------------------------------------------

    def _valuta(self, stato_coppie):
        rimaste = sum(c is not None for riga in stato_coppie for c in riga)
        vuote   = sum(all(c is None for c in riga) for riga in stato_coppie)
        return (52 - rimaste) * 100 + vuote * 50

    # ------------------------------------------------------------------
    # Move ordering: stima dell'immediato guadagno di una mossa
    # ------------------------------------------------------------------

    def _mossa_priority(self, stato, r1, x1, r2, x2):
        """
        Priorità alta se la mossa libera un nuovo estremo
        (la carta rimossa era l'unica carta della riga o scopre un nuovo estremo).
        """
        riga1 = stato[r1]
        riga2 = stato[r2]

        # Conta quante carte resterebbero nella riga dopo la rimozione
        rest1 = sum(1 for c in riga1 if c is not None) - 1
        rest2 = sum(1 for c in riga2 if c is not None) - 1

        # Bonus se la riga si svuota completamente
        bonus = 0
        if rest1 == 0:
            bonus += 200
        if rest2 == 0:
            bonus += 200

        # Bonus lieve se la carta è al centro (rimozione sblocca più opzioni)
        bonus += x1 + x2

        return bonus

    # ------------------------------------------------------------------
    # BT STANDARD
    # ------------------------------------------------------------------

    def _bt(self, stato, depth, alpha, beta, visited):
        """
        Backtracking standardizzato:
          1. Chiave = stato intero (tuple of tuples), cache persistente per partita
          2. Cutoff → euristica
          3. Move ordering: righe che si svuotano prima
          4. Alpha-beta pruning
          5. Salva in visited (mai svuotata durante la partita)
        """
        # 1. Memoization — chiave = stato completo
        key = tuple(tuple(r) for r in stato)
        if key in visited:
            return visited[key]

        # 2. Genera mosse
        libere = self._get_libere(stato)
        mosse  = []
        for i in range(len(libere)):
            for j in range(i + 1, len(libere)):
                c1, r1, x1 = libere[i]
                c2, r2, x2 = libere[j]
                v1, s1 = self.get_valore_seme(c1)
                v2, s2 = self.get_valore_seme(c2)
                if v1 == v2 or s1 == s2:
                    mosse.append((r1, x1, r2, x2))

        # Nessuna mossa o cutoff → euristica
        if not mosse or depth <= 0:
            score = self._valuta(stato)
            if key not in visited:
                visited[key] = score
            return score

        # 3. Move ordering
        mosse.sort(
            key=lambda m: self._mossa_priority(stato, m[0], m[1], m[2], m[3]),
            reverse=True
        )

        # 4. Alpha-beta
        best = self._valuta(stato)

        for m in mosse:
            nuovo_stato = [list(r) for r in stato]
            nuovo_stato[m[0]][m[1]] = None
            nuovo_stato[m[2]][m[3]] = None

            score = self._bt(nuovo_stato, depth - 1, alpha, beta, visited)
            if score > best:
                best = score
            if best > alpha:
                alpha = best
            if beta <= alpha:
                break

        # 5. Salva (cache mai svuotata: gli stati sono riusabili tra mosse)
        if len(visited) < 50_000:
            visited[key] = best
        return best

    # ------------------------------------------------------------------
    # SNAPSHOT
    # ------------------------------------------------------------------

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "s_coppie",
                    "data": {
                        "coppie": [list(riga) for riga in self.coppie]
                    }
                }
            },
            "mossa": label
        }

    # ------------------------------------------------------------------
    # Mosse possibili sul tableau reale
    # ------------------------------------------------------------------

    def _get_mosse_possibili(self):
        libere = []
        for r in range(4):
            riga_attiva = [i for i, c in enumerate(self.coppie[r]) if c is not None]
            if riga_attiva:
                idx_inizio = riga_attiva[0]
                libere.append((r, idx_inizio, self.coppie[r][idx_inizio]))
                idx_fine = riga_attiva[-1]
                if idx_fine != idx_inizio:
                    libere.append((r, idx_fine, self.coppie[r][idx_fine]))

        mosse = []
        for i in range(len(libere)):
            for j in range(i + 1, len(libere)):
                r1, c1, card1 = libere[i]
                r2, c2, card2 = libere[j]
                if card1[0] == card2[0] or card1[1] == card2[1]:
                    mosse.append((r1, c1, r2, c2))
        return mosse

    # ------------------------------------------------------------------
    # GAME LOOP
    # ------------------------------------------------------------------

    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:

        def emit(label):
            if not callback_snapshot:
                return
            callback_snapshot(self._build_snapshot(label=str(label)))

        self.carte_rimaste = 52

        # Cache BT persistente per tutta la partita (non svuotata a ogni mossa)
        visited = {}

        emit("Inizio")

        while True:
            if stop_check and stop_check():
                break

            mosse = self._get_mosse_possibili()
            if not mosse:
                break

            # Selezione mossa tramite BT standard
            if len(mosse) == 1:
                m = mosse[0]
            else:
                punteggi = []
                for m_opt in mosse:
                    t_sim = [list(r) for r in self.coppie]
                    t_sim[m_opt[0]][m_opt[1]] = None
                    t_sim[m_opt[2]][m_opt[3]] = None
                    punteggi.append(
                        self._bt(t_sim, self.LOOKAHEAD - 1,
                                 float('-inf'), float('inf'), visited)
                    )
                m = mosse[punteggi.index(max(punteggi))]

            # Formattazione mossa
            c1, c2 = self.coppie[m[0]][m[1]], self.coppie[m[2]][m[3]]
            s1 = f"{c1[0]}{SEMI_ICON.get(c1[1].lower(), c1[1])}"
            s2 = f"{c2[0]}{SEMI_ICON.get(c2[1].lower(), c2[1])}"
            testo_attuale = f"Mossa: {s1}+{s2}"

            # Esecuzione
            self.coppie[m[0]][m[1]] = None
            self.coppie[m[2]][m[3]] = None
            self.carte_rimaste -= 2

            # Look-ahead per la prossima mossa (solo descrittivo nel log)
            prossime = self._get_mosse_possibili()
            if prossime:
                p  = prossime[0]
                n1, n2 = self.coppie[p[0]][p[1]], self.coppie[p[2]][p[3]]
                sn1 = f"{n1[0]}{SEMI_ICON.get(n1[1].lower(), n1[1])}"
                sn2 = f"{n2[0]}{SEMI_ICON.get(n2[1].lower(), n2[1])}"
                testo_prossima = f" -> Prossima: {sn1}+{sn2}"
            else:
                testo_prossima = " -> (Nessuna mossa successiva)"

            emit(f"{testo_attuale}{testo_prossima}")

        vinto = self.carte_rimaste == 0
        emit("VITTORIA!" if vinto else f"Perso: {self.carte_rimaste} carte rimaste")
        return GameResult(vinto, self.carte_rimaste)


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
    engine = GameEngine(game_class=Coppie, semi=SEMI, valori=VALORI52)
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
    Builder layout per S_Coppie.
    Layout: righe
    Zona "coppie": tipo=righe, n=4
    Generato da tools/migra_giochi.py — personalizzare le
    coordinate x/y in base al look desiderato.
    """
    data  = zona.get("data", {})
    nodi  = []
    CARD_W, CARD_H = 48, 64
    GAP_PRIMA_RIGA = 50
    GAP_X, GAP_Y   = 12, 8
    scale = min(width / 600, height / 500, 1.0)
    cw    = int((CARD_W + GAP_X) * scale)
    ch    = int((CARD_H + GAP_Y) * scale)
    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)

    margin_x = int(width  * 0.03)
    margin_y = int(height * 0.03) + GAP_PRIMA_RIGA

    # ── zona "coppie" (righe) ──────────
    coppie_raw = data.get("coppie", [])
    for row_i, riga in enumerate(coppie_raw):
        for col_i, carta in enumerate(riga):
            nodi.append({
                "carta":     carta,
                "x":         margin_x + col_i * cw,
                "y":         margin_y + row_i * (ch_px + GAP_Y),
                "visibile":  True,
                "cliccabile": carta is not None,
                "vuota":     carta is None,
                "size":      (cw_px, ch_px),
                "depth":     1,
            })
    y_coppie_end = margin_y + 4 * (ch_px + GAP_Y) + GAP_Y

    return nodi
