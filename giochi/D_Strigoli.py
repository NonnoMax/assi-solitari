"""
giochi/D_Strigoli.py — con supporto tab PARTITA.
Snapshot: tipo, griglia 4x9 (seme→riga, valore→colonna), tallone, mossa.
"""
import itertools, random, time
from typing import Callable, Optional
from statistics import mean, stdev
from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, VALORI40, carta_str, _SEMI_ICON

PARTITA_TIPO = "strigoli"

GIOCO_INFO = {
    "nome": "D_Strigoli",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo, secondo «Tipo mazzo».\n"
        "- Ordine dei valori: dall'Asso alla Donna, uno per posto; i Re si scartano.\n"
        "- Opzioni: Tipo mazzo: 40 o 52 carte (40).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 righe, una per seme, con un posto per valore: 9 carte per riga con 40 carte, 12 con 52.\n"
        "- Carte coperte: tutte quelle delle righe, tranne quelle già al loro posto.\n"
        "- Tallone: 4 carte coperte.\n"
        "- Altre zone: Re scartati, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta pescata.\n"
        "- Eliminazioni: i Re, appena si trovano.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta pescata va scoperta al suo posto, nella riga del suo seme, e si prende quella che c'era.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re scartato.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono scoperte al loro posto.\n"
        "- Sconfitta: il tallone è finito e restano carte coperte.\n"
        "- Risultato: carte rimaste coperte (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: le carte che la distribuzione mette già al loro posto valgono come scoperte.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {
            "chiave": "mazzo",
            "etichetta": "Tipo mazzo",
            "tipo": "scelta",
            "opzioni": ["40 carte", "52 carte"],
            "default": "40 carte",
        },
        {"chiave": "n_partite", "etichetta": "Numero di partite",
         "tipo": "intero", "min": 1, "max": DEFAULT_NMAX_PARTITE, "default": DEFAULT_N_PARTITE},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte coperte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Griglia 4x9 coperte/scoperte + tallone | Coperta: ⎕ | Scoperta: valore+seme")
        .build()
    ),
    "tableau_spec": {
        "layout": "griglia",
        "zone": [
            {
                "nome": "strigoli",
                "tipo": "griglia_righe",   # 4 righe (semi) × 9/12 slot individuali
                "etichetta": "Strigoli",
                "righe": 4,
                "colonne_mazzo": {"40 carte": 9, "52 carte": 12},
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone",
            },
            {
                "nome": "kappa",
                "tipo": "pila",
                "etichetta": "Re",
            },
        ],
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Strigoli",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class Strigoli:
    def __init__(self, SEMI, VALORI, ok_mostra=True, mazzo_fisso=None):
        if mazzo_fisso:
            mzz = list(mazzo_fisso)
        else:
            mzz = list(itertools.product(VALORI, SEMI))
            random.shuffle(mzz)

        self._mazzo_orig = list(mzz)

        # strigoli[seme][k] = [carta, coperta(1)/scoperta(0)]

        mazzo = [[carta, 1] for carta in mzz]

        self.SEMI = SEMI
        self.VALORI = VALORI
        if len(VALORI) == 10:
            self.CARTE_RIGA = 9
            self.TOT_CARTE = 40
        else:
            self.CARTE_RIGA = 12
            self.TOT_CARTE = 52

        self.ok_mostra = ok_mostra

        # Distribuzione chirurgica: associa porzioni di CARTE_RIGA ai 4 semi
        self.strigoli = {
            SEMI[i]: mazzo[i * self.CARTE_RIGA: (i + 1) * self.CARTE_RIGA]
            for i in range(4)
        }

        # Il tallone prende le ultime 4 carte (quelle non distribuite nelle righe)
        self.tallone = mazzo[4 * self.CARTE_RIGA: 4 * self.CARTE_RIGA + 4]
        self.kappa = []

        # scopri le carte già al posto giusto
        for seme in SEMI:
            for k in range(self.CARTE_RIGA):
                carta = self.strigoli[seme][k]
                if VALORI.index(carta[0][0]) == k and carta[0][1] == seme:
                    self.strigoli[seme][k][1] = 0

    def numero_carte_coperte(self):
        return sum(c[1] for s in self.strigoli for c in self.strigoli[s])


    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay."""
        return {
            "zones": {
                "tableau": {
                    "type": "d_strigoli",
                    "data": {
                        # strigoli[seme] = [[carta, flag], ...]; flag 1 = coperta, 0 = scoperta
                        "strigoli": {
                            seme: [list(slot) for slot in riga]
                            for seme, riga in getattr(self, "strigoli", {}).items()
                        },
                        "tallone": list(getattr(self, "tallone", [])),
                        "kappa": list(getattr(self, "kappa", [])),
                    },
                },
            },
            "mossa": label,
        }

    def gioca(self, stop_check=None, callback_snapshot=None):
        def emit(label):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label=str(label)))

        emit("Inizio Partita")

        while self.tallone:

            if stop_check and stop_check():
                break

            # Pesca dal tallone
            c_obj = self.tallone.pop(0)
            c_carta = c_obj[0]

            if c_carta[0] == 'K':
                self.kappa.append(c_carta)
                emit(f"Re {carta_str(c_carta)} dal tallone -> Scartato")
                continue

            # Ciclo di sostituzione (Turno)
            while True:
                c_seme = c_carta[1]
                c_val_idx = self.VALORI.index(c_carta[0])

                # Prendo la carta coperta nella posizione destinazione
                s_obj_target = self.strigoli[c_seme][c_val_idx]
                old_carta = s_obj_target[0]

                # Piazzo la carta corrente (scoperta)
                self.strigoli[c_seme][c_val_idx] = [c_carta, 0]

                emit(f"Piazzata {carta_str(c_carta)}, scoperta {carta_str(old_carta)}")

                if old_carta[0] == 'K':
                    self.kappa.append(old_carta)
                    break

                # La carta scoperta diventa la nuova carta da piazzare
                c_carta = old_carta

        # Calcolo risultato finale
        coperte_rimaste = self.numero_carte_coperte()
        vittoria = (coperte_rimaste == 0)

        esito_str = "VITTORIA!" if vittoria else f"Perso: {coperte_rimaste} carte coperte"
        emit(esito_str)

        return GameResult(vittoria, coperte_rimaste)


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

    engine = GameEngine(game_class=Strigoli, semi=SEMI, valori=valori)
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

    Builder layout per D_Strigoli.
    Griglia: 4 righe (semi) × 9 slot (mazzo 40) o 12 slot (mazzo 52).
    Ogni slot mostra la singola carta coperta (dorso) o scoperta.
    Tallone e Kappa sono piazzati sotto la griglia.
    """
    data = zona.get("data", {})
    nodi = []

    CARD_W, CARD_H = 48, 64
    GAP_PRIMA_RIGA = 50          # spazio per label mossa in cima
    GAP_X, GAP_Y   = 6, 8       # spazio tra slot nella griglia

    tappeto_raw = data.get("strigoli", {})
    semi_ord = ["c", "q", "f", "p"]

    # Deduce il numero di colonne dal mazzo (9 per 40 carte, 12 per 52)
    n_cols = 9
    if isinstance(tappeto_raw, dict) and tappeto_raw:
        primo_seme = next(iter(tappeto_raw))
        n_cols = len(tappeto_raw[primo_seme])
    elif isinstance(tappeto_raw, list) and tappeto_raw:
        n_cols = len(tappeto_raw[0])
    # fallback sicuro: non scendere sotto 9 né salire oltre 12
    n_cols = max(9, min(n_cols, 12))

    # Scala: la griglia deve stare tutta in width × (height * 0.75)
    grid_w_needed = n_cols * (CARD_W + GAP_X)
    grid_h_needed = 4     * (CARD_H + GAP_Y)
    scale = min(
        (width  * 0.97) / grid_w_needed,
        (height * 0.72) / grid_h_needed,
        1.0,
    )

    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)
    gap_x = int(GAP_X  * scale)
    gap_y = int(GAP_Y  * scale)
    step_x = cw_px + gap_x
    step_y = ch_px + gap_y

    # Centra orizzontalmente
    total_grid_w = n_cols * step_x - gap_x
    margin_x = (width - total_grid_w) // 2
    margin_y = GAP_PRIMA_RIGA + int(height * 0.02)

    # ── Griglia 4 × n_cols ──────────────────────────────────────
    for row_i, seme in enumerate(semi_ord):
        if isinstance(tappeto_raw, dict):
            riga = tappeto_raw.get(seme, [])
        elif isinstance(tappeto_raw, list) and row_i < len(tappeto_raw):
            riga = tappeto_raw[row_i]
        else:
            riga = []

        for col_i in range(n_cols):
            slot = riga[col_i] if col_i < len(riga) else None

            # slot può essere [carta, coperta] oppure una stringa/None
            if isinstance(slot, (list, tuple)) and len(slot) == 2:
                carta_val, coperta = slot[0], slot[1]
                carta = "||" if coperta else carta_val
            elif slot is None:
                carta = None
            else:
                carta = slot  # già formattato

            nodi.append({
                "carta":      carta,
                "x":          margin_x + col_i * step_x,
                "y":          margin_y  + row_i * step_y,
                "visibile":   True,
                "cliccabile": False,
                "vuota":      carta is None,
                "size":       (cw_px, ch_px),
                "depth":      1,
                "seme":       seme,
                "col":        col_i,
            })

    y_griglia_end = margin_y + 4 * step_y + gap_y * 2

    # ── Tallone (pila coperta, a sinistra sotto la griglia) ─────
    tallone_raw  = data.get("tallone", [])
    _pila_t      = tallone_raw if isinstance(tallone_raw, list) else []
    _carta_t     = "##" if _pila_t else None
    nodi.append({
        "carta":      _carta_t,
        "x":          margin_x,
        "y":          y_griglia_end,
        "visibile":   True,
        "cliccabile": False,
        "vuota":      not bool(_pila_t),
        "size":       (cw_px, ch_px),
        "depth":      len(_pila_t),
        "label":      "Tallone",
    })

    # ── Kappa (pila scarti Re, a destra del tallone) ─────────────
    kappa_raw  = data.get("kappa", [])
    _pila_k    = kappa_raw if isinstance(kappa_raw, list) else []
    _carta_k   = _pila_k[-1] if _pila_k else None
    i = 0
    for kappa in kappa_raw:
        _carta_pila = _pila_k[i] if _pila_k else None
        nodi.append({
            "carta":      _carta_pila,
            "x":          margin_x + step_x * (2+i),
            "y":          y_griglia_end,
            "visibile":   True,
            "cliccabile": False,
            "vuota":      not bool(_pila_k),
            "size":       (cw_px, ch_px),
            "depth":      len(_pila_k),
            "label":      "Re",
        })
        i += 1

    # # ── zona "kappa" (pile Re scartati) ──────────
    # kappa_raw = data.get("kappa", [])
    # _pila = kappa_raw if isinstance(kappa_raw, list) else []
    # # _carta_pila = _pila[-1] if _pila else None
    # i=0
    # for kappa in kappa_raw:
    #     _carta_pila = _pila[i] if _pila else None
    #     nodi.append({
    #         "carta": _carta_pila,
    #         "x": margin_x + (6 + i ) * cw,
    #         "y": y_tableau_end,
    #         "visibile": True,  # ← era uTre (NameError)
    #         "cliccabile": False,
    #         "vuoto": _carta_pila is None,
    #         "size": (cw_px, ch_px),
    #         "depth": len(_pila),
    #     })
    #     i += 1

    return nodi
