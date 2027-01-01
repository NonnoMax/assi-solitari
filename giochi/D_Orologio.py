"""
giochi/D_Orologio.py
====================

Solitario Orologio: 12 carte in cerchio, coppie dal tallone eliminano
le carte corrispondenti per valore. Vinto se si eliminano tutte e 12.

Replay: supporta callback_partita per la tab PARTITA (layout orologio grafico).
"""

import itertools
import random
import time
from statistics import mean, stdev
from typing import Callable, Optional

from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, VALORI40, carta_str, _SEMI_ICON

# ---------------------------------------------------------------------------
# GIOCO_INFO
# ---------------------------------------------------------------------------

GIOCO_INFO = {
    "nome": "D_Orologio",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che i valori siano uguali.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 carte in cerchio, come le ore di un orologio.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 40 carte coperte.\n"
        "- Altre zone: pila degli scarti, vuota.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: le due carte girate.\n"
        "- Eliminazioni: ogni carta girata elimina la prima carta dell'orologio con lo stesso valore.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: si girano due carte alla volta: se almeno una serve escono dal gioco, altrimenti vanno negli scarti.\n"
        "- Giri del tallone: finito il tallone, gli scarti tornano tallone nello stesso ordine, finché un giro elimina almeno una carta.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 12 carte dell'orologio sono eliminate.\n"
        "- Sconfitta: un giro intero del tallone non elimina nulla, o il tallone finisce senza scarti.\n"
        "- Risultato: carte rimaste nell'orologio (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {
            "chiave":    "n_partite",
            "etichetta": "Partite",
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
        .tableau(
            "Orologio circolare — 12 posizioni (ore 12, 1, …, 11)\n"
            "Carte attive: valore+seme  |  Eliminate: ---\n"
            "Tallone e scarti al centro"
        )
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {
                "nome": "orologio",
                "tipo": "circolare",
                "etichetta": "Orologio",
                "n": 12
            },
            {
                "nome": "tallone_base",
                "tipo": "pila",
                "etichetta": "Tallone Base"
            },
            {
                "nome": "eliminate",
                "tipo": "pila",
                "etichetta": "Eliminate"
            },
            {
                "nome": "n_ricicli",
                "tipo": "contatore",
                "etichetta": "N Ricicli"
            }
        ]
    },

    # Aggiungere anche (se non presente):
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Orologio",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}

# Tipo gioco per la tab PARTITA (riconosciuto da output_panel)
PARTITA_TIPO = "orologio"


# ---------------------------------------------------------------------------
# Classe Orologio
# ---------------------------------------------------------------------------

class Orologio:
    """Logica di una singola partita a Orologio."""

    def __init__(self, SEMI, VALORI, mazzo_fisso=None):
        if mazzo_fisso:
            m = list(mazzo_fisso)
        else:
            m = list(itertools.product(VALORI, SEMI))
            random.shuffle(m)

        self._mazzo_orig  = list(m)
        self.orologio     = m[:12]      # le 12 carte del quadrante
        self.tallone_base = m[12:]      # il tallone iniziale
        self.eliminate    = [False] * 12
        self.n_ricicli    = 0
        # stato corrente del tallone e degli scarti (aggiornato durante gioca)
        self._tallone_cur  = []
        self._scarti_cur   = []
        self._pescate_cur  = []         # ultima coppia pescata

    # ------------------------------------------------------------------
    # Rendering testuale (log)
    # ------------------------------------------------------------------

    def _riga_stato(self, msg: str, pescata: list) -> str:
        """Layout circolare per il log testuale."""
        def c(i: int) -> str:
            if self.eliminate[i]:
                return "---"
            v, s = self.orologio[i]
            raw = v + SEMI_ICON.get(s, s)
            return f"{raw:^3}"

        p = " ".join(carta_str(x) for x in pescata) if pescata else "nessuna"
        visuale = (
            f"\n"
            f"               {c(0)}\n"
            f"          {c(11)}      {c(1)}\n"
            f"       {c(10)}            {c(2)}\n"
            f"    {c(9)}                  {c(3)}        [{p:^9}] \n"
            f"       {c(8)}             {c(4)}\n"
            f"          {c(7)}       {c(5)}\n"
            f"               {c(6)}\n"
            f"     {'─' * 29}\n"
        )
        return f"  ▶ {msg}\n{visuale}"


    def _build_snapshot(self, label: str = "", pescata: list = None) -> dict:
        """
        Emette il formato flat letto da _TavoloOrologio.aggiorna().
        NON usa il formato zones/tableau per questo gioco:
        _TavoloOrologio ha il proprio renderer circolare dedicato.
        """
        from giochi.costanti import carta_str
        return {
            "tipo": "orologio",  # ← riconosciuto dal routing in output_panel
            "orologio": [
                carta_str(self.orologio[i]) if not self.eliminate[i] else "---"
                for i in range(12)
            ],
            "eliminate": list(self.eliminate),
            "tallone_n": len(self._tallone_cur),
            "scarti_n": len(self._scarti_cur),
            "pescata": [carta_str(c) for c in (pescata or [])],
            "n_ricicli": self.n_ricicli,
            "mossa": label,
            "rimaste": 12 - sum(self.eliminate),
        }

    # ------------------------------------------------------------------
    # Gioca
    # ------------------------------------------------------------------

    def gioca(self, stop_check=None, callback_snapshot=None):

        # unico emit helper
        def emit(label, pescata=None):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label, pescata))

        self._tallone_cur = list(self.tallone_base)
        self._scarti_cur = []
        continua_riciclo = True

        emit("Inizio")

        while continua_riciclo and sum(self.eliminate) < 12:

            if stop_check and stop_check():
                break

            eliminazioni_in_questo_giro = 0
            scarti_giro = []

            while self._tallone_cur and sum(self.eliminate) < 12:

                if stop_check and stop_check():
                    break

                c1 = self._tallone_cur.pop(0)
                c2 = self._tallone_cur.pop(0) if self._tallone_cur else None
                pescate = [c for c in [c1, c2] if c is not None]
                self._pescate_cur = pescate

                trovata = False
                for p in pescate:
                    for i in range(12):
                        if not self.eliminate[i] and self.orologio[i][0] == p[0]:
                            self.eliminate[i] = True
                            eliminazioni_in_questo_giro += 1
                            trovata = True
                            msg = f"Eliminata {carta_str(self.orologio[i])} con {carta_str(p)}"
                            emit(msg, pescate)
                            break

                if not trovata:
                    scarti_giro.extend(pescate)
                    self._scarti_cur.extend(pescate)
                    msg = f"Pesca {' '.join(carta_str(c) for c in pescate)} — nessuna coincidenza"
                    emit(msg, pescate)
            if eliminazioni_in_questo_giro == 0:
                continua_riciclo = False
            else:
                if sum(self.eliminate) < 12:
                    self.n_ricicli += 1
                    self._tallone_cur = list(scarti_giro)
                    self._scarti_cur = []
                    if not self._tallone_cur:
                        continua_riciclo = False

        rimaste = 12 - sum(self.eliminate)
        esito = "VITTORIA!" if rimaste == 0 else f"Perso: {rimaste} carte rimaste"
        emit(esito)

        if rimaste == 0:
            return GameResult(True, 0)
        else:
            return GameResult(False, rimaste)


# ---------------------------------------------------------------------------
# Interfaccia GUI — firma STANDARD + callback_partita
# ---------------------------------------------------------------------------



def gioca_n_partite_gui(
        params,
        callback_partita=None, callback_stat=None,
        callback_progresso=None, callback_distribuzione=None,
        callback_mazzo_vinto=None, callback_fine=None,
        stop_flag=None,
):

    # Se il mazzo è non standard (es. solo non-assi, 40 carte):
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52

    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=Orologio, semi=SEMI, valori=valori)

    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
        generator_fn=_genera_mazzo
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """
    Builder layout per D_Orologio.
    Layout: colonne
    Zona "orologio": tipo=pila
    Zona "tallone_base": tipo=pila
    Zona "eliminate": tipo=pila
    Zona "n_ricicli": tipo=contatore
    Generato da tools/migra_giochi.py — personalizzare le
    coordinate x/y in base al look desiderato.
    """
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X, GAP_Y = 12, 8
    scale = min(width / 600, height / 500, 1.0)
    cw = int((CARD_W + GAP_X) * scale)
    ch = int((CARD_H + GAP_Y) * scale)
    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)

    margin_x = int(width * 0.03)
    margin_y = int(height * 0.03)

    # ── zona "orologio" (pila) ──────────
    orologio_raw = data.get("orologio", [])
    _pila = orologio_raw if isinstance(orologio_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + 0 * cw * 2,
        "y": margin_y,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "tallone_base" (pila) ──────────
    tallone_base_raw = data.get("tallone_base", [])
    _pila = tallone_base_raw if isinstance(tallone_base_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + 1 * cw * 2,
        "y": margin_y,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "eliminate" (pila) ──────────
    eliminate_raw = data.get("eliminate", [])
    _pila = eliminate_raw if isinstance(eliminate_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + 2 * cw * 2,
        "y": margin_y,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "n_ricicli" (contatore) ──────────
    n_ricicli_raw = data.get("n_ricicli", [])
    # Zona contatore "n_ricicli": non renderizza carte,
    # ma un nodo segnaposto con depth = valore numerico.
    _n_n_ricicli = n_ricicli_raw if isinstance(n_ricicli_raw, int) \
        else len(n_ricicli_raw)
    nodi.append({
        "carta": None, "x": margin_x + 3 * cw * 2,
        "y": margin_y, "visibile": True,
        "cliccabile": False, "vuota": True,
        "size": (cw_px, ch_px), "depth": _n_n_ricicli,
    })

    return nodi
