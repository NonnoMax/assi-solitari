"""
giochi/D_Carcerato.py
=====================

Modulo contenente la logica del solitario 'Il Carcerato'.
Questo solitario è un gioco deterministico basato sulla coincidenza tra il
conteggio ciclico (1-K) e il valore della carta voltata.
"""

from typing import Callable, Optional

import itertools
import random
from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI40, VALORI52, carta_str

#: Informazioni per la GUI
GIOCO_INFO = {
    "nome": "D_Carcerato",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo, secondo «Tipo mazzo».\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Tipo mazzo: 40 o 52 carte (40).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: posto per la carta girata, vuoto.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: nessuna: si guarda solo la carta girata.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si gira una carta alla volta e intanto si dicono i valori in ordine.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: si gira tutto il mazzo senza che una carta abbia il valore detto.\n"
        "- Sconfitta: una carta girata ha il valore appena detto.\n"
        "- Risultato: carte rimaste nel tallone (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: se la coincidenza arriva con l'ultima carta, il tallone è vuoto e la partita vale come vinta.\n"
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
        .tableau("Lineare: [Valore Contatore] -> [Carta Scoperta] | Carte rimanenti: N")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {
                "nome": "carta_corrente",
                "tipo": "pila",
                "etichetta": "Carta Girata",
                "scoperte": True
            },
            {
                "nome": "conteggio_n",
                "tipo": "contatore",
                "etichetta": "Valore Recitato"
            }
        ]
    }
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Carcerato",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class Carcerato:
    """
    Classe che gestisce la logica di una singola partita al Carcerato.
    """

    def __init__(self, SEMI, VALORI, mazzo_fisso=None):
        self.SEMI = SEMI
        self.VALORI = VALORI
        if mazzo_fisso:
            self.mazzo = [tuple(c) for c in mazzo_fisso]
        else:
            self.mazzo = list(itertools.product(VALORI, SEMI))
            random.shuffle(self.mazzo)
        self._mazzo_orig = list(self.mazzo)

        # Stato per il replay — inizializzato qui, aggiornato in gioca()
        self.carta_corrente = None               # ultima carta girata
        self.conteggio_n   = 0                  # indice del conteggio corrente
        self.carte_rimaste = len(self.mazzo)

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "d_carcerato",
                    "data": {
                        "carta_corrente": [self.carta_corrente] if self.carta_corrente else [],
                        "conteggio_n": self.VALORI[self.conteggio_n],  # es. "7", "J", "K"
                    }
                }
                # stock e waste rimossi
            },
            "mossa": label,
        }

    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:
        """
        Esegue la simulazione di una partita.

        :param stop_check: callable → True se l'utente ha premuto STOP.
        :param callback_snapshot: callable che riceve il dict snapshot ad ogni
            carta girata (solo in modalità replay — passata da GameEngine).
        :return: GameResult; valore = carte rimaste nel mazzo (0 in caso di vittoria).
        """
        # Inizializza lo stato del replay
        self.carta_corrente = None
        self.conteggio_n    = 0
        self.carte_rimaste = len(self.mazzo)

        if callback_snapshot:
            callback_snapshot(self._build_snapshot("Inizio"))

        for i, carta in enumerate(self.mazzo):

            if stop_check and stop_check():
                self.carte_rimaste = len(self.mazzo) - i
                break

            valore_detto = self.VALORI[i % len(self.VALORI)]

            # Aggiorna stato per il replay
            self.carta_corrente = carta
            self.conteggio_n    = i % len(self.VALORI)
            self.carte_rimaste -= 1

            if carta[0] == valore_detto:
                if callback_snapshot:
                    callback_snapshot(self._build_snapshot(
                        f"COINCIDENZA: {carta_str(carta)} == {valore_detto}"
                    ))
                break

            if callback_snapshot:
                callback_snapshot(self._build_snapshot(
                    f"{valore_detto} → {carta_str(carta)}"
                ))

        vinto = self.carte_rimaste == 0
        if callback_snapshot:
            esito = "VITTORIA!" if vinto else f"Perso: {self.carte_rimaste} carte rimaste"
            callback_snapshot(self._build_snapshot(esito))
        return GameResult(vinto, self.carte_rimaste)


# ---------------------------------------------------------------------------
# Interfaccia GUI  —  firma STANDARD
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
    params,
    callback_partita=None, callback_stat=None,
    callback_progresso=None, callback_distribuzione=None,
    callback_mazzo_vinto=None, callback_fine=None,
    stop_flag=None,
) -> None:

    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52

    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=Carcerato, semi=SEMI, valori=valori)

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
    Builder layout per D_Carcerato.
    Mostra il tallone coperto e la carta girata al centro dello schermo.
    Lo slot vuoto del contatore è stato rimosso.
    """
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X = 40  # Spazio tra tallone e carta

    scale = min(width / 600, height / 500, 1.0)
    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)

    # ── Centratura dinamica per 2 carte ──────────
    tot_width = (cw_px * 2) + GAP_X
    start_x = int((width - tot_width) / 2)
    start_y = int((height - ch_px) / 2)

    # # ── 1. zona "tallone" (carta coperta) ──────────
    # tallone_raw = data.get("tallone", [])
    # _pila_t = tallone_raw if isinstance(tallone_raw, list) else []
    #
    # nodi.append({
    #     "carta": "##" if _pila_t else None,  # "##" forza il dorso coperto
    #     "x": start_x,
    #     "y": start_y,
    #     "visibile": True,
    #     "cliccabile": False,
    #     "vuota": not bool(_pila_t),
    #     "size": (cw_px, ch_px),
    #     "depth": len(_pila_t),
    # })

    # ── zona "conteggio_n" (valore pronunciato) — contatore ──────────
    nodi.append({
        "tipo": "contatore",
        "label": "Recitato",
        "valore": data.get("conteggio_n", ""),
        "x": start_x,
        "y": start_y,
        "visibile": True,
        "cliccabile": False,
        "size": (cw_px, ch_px),
    })

    # ── 3. zona "carta_corrente" (carta scoperta) ──────────
    corrente_raw = data.get("carta_corrente", [])
    _pila_c = corrente_raw if isinstance(corrente_raw, list) else []
    _carta_c = _pila_c[-1] if _pila_c else None

    nodi.append({
        "carta": _carta_c,
        "x": start_x + cw_px + GAP_X,
        "y": start_y,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_c is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila_c),
    })

    return nodi
