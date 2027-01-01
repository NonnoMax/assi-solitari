"""
giochi/D_Otto.py
Solitario "D_Otto" con mazzo da 40 o 52 carte.

Meccanica:
  - Tavolo: 8 slot fissi, riempiti dal tallone all'inizio
  - Loop: elimina combinazioni sul tavolo → riempi → ripeti
  - Se il tavolo è bloccato, pesca una carta e usala per sbloccare
  - Se la carta pescata non si combina con nulla → SCONFITTA
  - Si VINCE se la carta pescata (o le eliminazioni che scatena) svuota
    completamente tavolo e tallone
"""
import itertools, random
from typing import Callable, Optional
from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, VALORI40, carta_str, mazzo_str

PARTITA_TIPO = "otto"

GIOCO_INFO = {
    "nome":    "D_Otto",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo.\n"
        "- Ordine dei valori: l'Asso vale 1, le altre carte numerali il loro numero; J, Q e K non hanno un numero.\n"
        "- Opzioni: Tipo mazzo (40 carte).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 posti con una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 32 carte coperte con 40 carte, 44 con 52.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle sul tavolo e la carta pescata.\n"
        "- Eliminazioni: J, Q e K dello stesso seme; due carte numerali che insieme fanno 8 con 40 carte, 11 con 52.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito dal tallone, dopo ogni eliminazione.\n"
        "- Uso del tallone: se sul tavolo non c'è niente da eliminare si pesca una carta, che deve combinarsi con quelle del tavolo.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tavolo e tallone sono vuoti.\n"
        "- Sconfitta: la carta pescata non si combina, oppure il tallone è finito e sul tavolo non c'è niente da eliminare.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: si eliminano prima le figure, poi le coppie a partire dalla carta più bassa.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "mazzo",     "etichetta": "Tipo mazzo",        "tipo": "scelta",
            "opzioni": ["40 carte", "52 carte"], "default": "40 carte"},
        {"chiave": "n_partite", "etichetta": "Numero di partite", "tipo": "intero",
            "min": 1, "max": DEFAULT_NMAX_PARTITE, "default": DEFAULT_N_PARTITE},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("8 slot tavolo (2×4) + carta pescata + tallone + contatore mosse")
        .build()
    ),
    "tableau_spec": {
        "layout": "griglia",
        "zone": [
            {"nome": "carte_eliminate","tipo": "contatore", "etichetta": "Eliminate"},
            {"nome": "tallone",            "tipo": "pila_coperta", "etichetta": "Tallone"},
            {"nome": "tavolo",             "tipo": "griglia", "righe": 2, "colonne": 4, "etichetta": "Tavolo"},
            {"nome": "carta_pescata",      "tipo": "slot_singolo", "etichetta": "Pescata"},
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Otto",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class Otto:
    def __init__(self, SEMI, VALORI, ok_mostra=True, mazzo_fisso=None):
        if mazzo_fisso:
            m = list(mazzo_fisso)
        else:
            m = list(itertools.product(VALORI, SEMI))
            random.shuffle(m)
        self.SEMI           = SEMI
        self.VALORI         = VALORI
        self.ok_mostra      = ok_mostra
        self.SOMMA          = 8 if len(VALORI) == 10 else 11
        self.n_carte_totali = len(m)
        self._mazzo_orig    = list(m)

        # Tavolo: 8 slot fissi, inizialmente vuoti — riempiti da gioca()
        self.tavolo  = [None] * 8
        # Tallone: tutte le carte, coperte
        self.tallone = list(m)
        self.carta_pescata   = None   # slot carta pescata

        # self.mosse           = 0
        self.carte_eliminate = 0

    # ------------------------------------------------------------------
    # Helpers interni
    # ------------------------------------------------------------------

    def _riempi_tavolo(self):
        """Riempie gli slot None del tavolo pescando dal tallone."""
        for i in range(8):
            if self.tavolo[i] is None and self.tallone:
                self.tavolo[i] = self.tallone.pop(0)

    def _carte_tavolo(self):
        """Restituisce le sole carte presenti (non None) nel tavolo."""
        return [c for c in self.tavolo if c is not None]

    def _rimuovi_dal_tavolo(self, *carte):
        """Rimuove le carte specificate dagli slot del tavolo (mette None)."""
        for carta in carte:
            for i, c in enumerate(self.tavolo):
                if c == carta:
                    self.tavolo[i] = None
                    break

    # ------------------------------------------------------------------
    # Elimina UNA combinazione tra le sole carte del tavolo (senza pescare).
    # Restituisce (True, n) se trovata, (False, 0) altrimenti.
    # ------------------------------------------------------------------
    def _elimina_tavolo(self) -> tuple[bool, int]:
        presenti = self._carte_tavolo()

        # --- a) terzetto J+Q+K stesso seme tutto sul tavolo --------------
        for s in self.SEMI:
            trio = [('J', s), ('Q', s), ('K', s)]
            if all(c in presenti for c in trio):
                self._rimuovi_dal_tavolo(*trio)
                self.carte_eliminate += 3
                return True, 3

        # --- b) coppia che somma al target, entrambe sul tavolo ----------
        valori_num = [v for v in self.VALORI if v.isdigit() or v == '10']
        for v1 in valori_num:
            iv1 = int(v1)
            if iv1 > self.SOMMA // 2:
                continue
            v2 = str(self.SOMMA - iv1)
            if v2 not in self.VALORI:
                continue
            for s1 in self.SEMI:
                c1 = (v1, s1)
                if c1 not in presenti:
                    continue
                for s2 in self.SEMI:
                    c2 = (v2, s2)
                    if c2 in presenti and c1 != c2:
                        self._rimuovi_dal_tavolo(c1, c2)
                        self.carte_eliminate += 2
                        return True, 2

        return False, 0

    # ------------------------------------------------------------------
    # Elimina UNA combinazione che coinvolga self.carta_pescata (la carta pescata)
    # con una o due carte del tavolo.
    # Restituisce (True, n) se trovata, (False, 0) altrimenti.
    # ------------------------------------------------------------------
    def _elimina_con_pescata(self) -> tuple[bool, int]:
        presenti = self._carte_tavolo()

        # --- a) terzetto J+Q+K stesso seme che coinvolge self.carta_pescata ----
        if self.carta_pescata and self.carta_pescata[0] in ('J', 'Q', 'K'):
            seme = self.carta_pescata[1]
            altri = [v for v in ('J', 'Q', 'K') if v != self.carta_pescata[0]]
            c1 = (altri[0], seme)
            c2 = (altri[1], seme)
            if c1 in presenti and c2 in presenti:
                self._rimuovi_dal_tavolo(c1, c2)
                self.carta_pescata = None
                self.carte_eliminate += 3
                return True, 3

        # --- b) coppia che somma al target e coinvolge self.carta_pescata -------
        if self.carta_pescata:
            v = self.carta_pescata[0]
            if v.isdigit() or v == '10':
                iv = int(v)
                vp = str(self.SOMMA - iv)
                if vp in self.VALORI and vp != v:
                    for seme2 in self.SEMI:
                        partner = (vp, seme2)
                        if partner in presenti:
                            self._rimuovi_dal_tavolo(partner)
                            self.carta_pescata = None
                            self.carte_eliminate += 2
                            return True, 2
                elif vp == v and iv * 2 == self.SOMMA:
                    for seme2 in self.SEMI:
                        partner = (v, seme2)
                        if partner in presenti and partner != self.carta_pescata:
                            self._rimuovi_dal_tavolo(partner)
                            self.carta_pescata = None
                            self.carte_eliminate += 2
                            return True, 2

        return False, 0

    # ------------------------------------------------------------------
    # Snapshot "ricco" per callback_snapshot (tab TABLEAU)
    # ------------------------------------------------------------------
    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "d_otto",
                    "data": {
                        "tavolo":           list(self.tavolo),       # 8 slot (con None per vuoti)
                        "tallone":          list(self.tallone),      # tallone coperto
                        "carta_pescata":    self.carta_pescata,              # slot pescata (None se non c'è)
                        "carte_eliminate":  self.carte_eliminate,
                    },
                },
            },
            "mossa": label,
        }

    # ------------------------------------------------------------------
    # Loop di gioco principale
    # ------------------------------------------------------------------
    def gioca(self, stop_check=None, callback_snapshot: Optional[Callable]=None):


        def emit(label: str):
            """Snapshot tableau — chiamato ad ogni variazione visiva del tavolo."""
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))


        # ── Setup: riempi il tavolo con le prime 8 carte ───────────────
        self._riempi_tavolo()
        emit("Inizio")

        while True:
            
            if stop_check and stop_check():
                break

            # ── A. Ciclo elimina sul tavolo + riempi ───────────────────
            while True:
                trovata, _ = self._elimina_tavolo()
                if not trovata:
                    break
                emit(f"Eliminazione sul tavolo ({self.carte_eliminate} eliminate)")
                self._riempi_tavolo()
                emit(f"Tavolo riempito ({len(self._carte_tavolo())} carte)")

            # ── B. Controllo vittoria ──────────────────────────────────
            if all(c is None for c in self.tavolo) and not self.tallone:
                emit("VITTORIA!")
                return GameResult(vinto=True, valore=0)

            # ── C. Tavolo bloccato: pesca una carta dal tallone ────────
            if not self.tallone:
                emit("Tallone esaurito")
                emit(f"Perso: {self.n_carte_totali - self.carte_eliminate} carte rimaste")
                return GameResult(vinto=False, valore=self.n_carte_totali - self.carte_eliminate)

            self.carta_pescata = self.tallone.pop(0)
            # self.mosse += 1
            # durata = self.mosse
            emit(f"Mossa: pescata {carta_str(self.carta_pescata)}")

            # ── D. La carta pescata deve combinare con il tavolo ────────
            trovata, _ = self._elimina_con_pescata()
            if not trovata:
                emit(f"{carta_str(self.carta_pescata)} non si combina")
                emit(f"Perso: {self.n_carte_totali - self.carte_eliminate} carte rimaste")
                return GameResult(vinto=False, valore=self.n_carte_totali - self.carte_eliminate)

            # Carta usata: self.carta_pescata è ora None dopo _elimina_con_pescata
            emit(f"Mossa: carta usata ({self.carte_eliminate} eliminate)")
            self.carta_pescata = None
            self._riempi_tavolo()
            emit(f"Mossa: tavolo riempito ({len(self._carte_tavolo())} carte)")

        rimaste = self.n_carte_totali - self.carte_eliminate
        emit(f"Perso: {rimaste} carte rimaste")
        return GameResult(vinto=False, valore=rimaste)


# --------------------------------------------------------------------------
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

    engine = GameEngine(game_class=Otto, semi=SEMI, valori=valori)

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
    Builder layout per D_Otto.

    Struttura visiva:
      ┌────────────────────────────────────────────────────────────────────┐
      │  [Mosse: N]  [Elim: N]                                             │ ← contatori
      │                                                                    │
      │  [##]   [s0] [s1] [s2] [s3]   [pescata]                           │ ← riga 1 tavolo
      │  tall.  [s4] [s5] [s6] [s7]   (slot separato)                     │ ← riga 2 tavolo
      └────────────────────────────────────────────────────────────────────┘

    Dati attesi in data:
      "tavolo"         : lista di 8 elementi (carta o None per slot vuoto)
      "tallone"        : lista di carte coperte ancora da pescare
      "carta_pescata"  : singola carta (o None)
      "mosse"          : int
      "carte_eliminate": int

    Nodi prodotti (indice fisso — l'UI può referenziarli per posizione):
       0   → contatore "Mosse"
       1   → contatore "Eliminate"
       2   → tallone coperto
       3-10 → 8 slot tavolo (s0-s7), None = slot vuoto
       11  → carta pescata (pescata=True)
    """
    data = zona.get("data", {})
    nodi = []

    CARD_W, CARD_H = 48, 64
    GAP_X, GAP_Y   = 10, 12    # gap tra celle nella griglia tavolo
    SEP_TALLONE    = 24         # separazione tallone ↔ griglia
    SEP_PESCATA    = 24         # separazione griglia ↔ carta pescata
    COUNTER_H      = 100        # altezza riga contatori
    COUNTER_GAP    = 12         # spazio tra i due contatori

    # ── Scala adattiva ────────────────────────────────────────
    scale   = min(width / 600, height / 500, 1.0)
    cw_px   = int(CARD_W * scale)
    ch_px   = int(CARD_H * scale)
    gap_x   = int(GAP_X  * scale)
    gap_y   = int(GAP_Y  * scale)
    sep_t   = int(SEP_TALLONE * scale)
    sep_p   = int(SEP_PESCATA * scale)
    cnt_h   = int(COUNTER_H   * scale)
    cnt_gap = int(COUNTER_GAP * scale)
    cnt_w   = int(cw_px * 1.6)   # contatori leggermente più larghi di una carta

    cell_w  = cw_px + gap_x
    cell_h  = ch_px + gap_y

    # Larghezza totale: tallone + sep + 4 colonne tavolo + sep + carta pescata
    tot_w = cw_px + sep_t + 4 * cell_w + sep_p + cw_px
    # Altezza totale: riga contatori + gap + 2 righe carte
    tot_h = cnt_h + gap_y + 2 * cell_h

    # ── Centratura ────────────────────────────────────────────
    GAP_PRIMA_RIGA = 50          # spazio riservato in cima per la label mossa
    x0          = max(int((width  - tot_w) / 2), 4)
    y0          = max(int((height - tot_h) / 2), 4) + GAP_PRIMA_RIGA
    y_contatori = y0
    y_carte     = y0 + cnt_h + gap_y
    y_tallone   = y_carte + (cell_h - ch_px) // 2   # centrato tra le 2 righe
    x_griglia   = x0 + cw_px + sep_t
    x_pescata   = x_griglia + 4 * cell_w + sep_p

    # ── 0. CONTATORE MOSSE ────────────────────────────────────
    # mosse_val = data.get("mosse", 0)
    # mosse_val = mosse_val if isinstance(mosse_val, int) else 0
    # nodi.append({
    #     "tipo":       "contatore",
    #     "label":      "Mosse",
    #     "valore":     mosse_val,
    #     "x":          x0,
    #     "y":          y_contatori,
    #     "visibile":   True,
    #     "cliccabile": False,
    #     "size":       (cnt_w, cnt_h),
    # })

    # ── 1. CONTATORE CARTE ELIMINATE ─────────────────────────
    elim_val = data.get("carte_eliminate", 0)
    elim_val = elim_val if isinstance(elim_val, int) else 0
    nodi.append({
        "tipo":       "contatore",
        "label":      "Eliminate",
        "valore":     elim_val,
        "x":          x0 + cnt_w + cnt_gap,
        "y":          y_contatori,
        "visibile":   True,
        "cliccabile": False,
        "size":       (cnt_w, cnt_h),
    })

    # ── 2. TALLONE (coperto) ──────────────────────────────────
    tallone_raw = data.get("tallone", [])
    _tallone    = tallone_raw if isinstance(tallone_raw, list) else []
    nodi.append({
        "carta":      "##" if _tallone else None,   # dorso se ha carte
        "x":          x0,
        "y":          y_tallone,
        "visibile":   True,
        "cliccabile": False,
        "vuota":      not bool(_tallone),
        "size":       (cw_px, ch_px),
        "depth":      len(_tallone),
        "label":      "Tallone",
    })

    # ── 3-10. TAVOLO — 8 slot fissi, 2 righe × 4 colonne ────
    # "tavolo" è una lista di 8 elementi; None significa slot vuoto.
    tavolo_raw = data.get("tavolo", [])
    _tavolo    = tavolo_raw if isinstance(tavolo_raw, list) else []

    for i in range(8):
        riga  = i // 4
        col   = i %  4
        carta = _tavolo[i] if i < len(_tavolo) else None
        nodi.append({
            "carta":      carta,                   # None → slot vuoto
            "x":          x_griglia + col * cell_w,
            "y":          y_carte   + riga * cell_h,
            "visibile":   True,
            "cliccabile": False,
            "vuota":      carta is None,
            "size":       (cw_px, ch_px),
            "depth":      1,
        })

    # ── 11. CARTA PESCATA (slot separato, a destra) ───────────
    carta_pescata = data.get("carta_pescata")
    if isinstance(carta_pescata, list):         # normalizza lista → singola
        carta_pescata = carta_pescata[-1] if carta_pescata else None

    nodi.append({
        "carta":      carta_pescata,
        "x":          x_pescata,
        "y":          y_tallone,                # stessa y del tallone
        "visibile":   True,
        "cliccabile": False,
        "vuota":      carta_pescata is None,
        "size":       (cw_px, ch_px),
        "depth":      1,
        "pescata":    True,                     # flag per highlight UI
        "label":      "Pescata",
    })

    return nodi
