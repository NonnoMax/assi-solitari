"""
giochi/D_Ferroviere.py
======================

Modulo contenente la logica del solitario 'Ferroviere'.
Il gioco simula un processo di indovinamento iterativo in cui le carte non indovinate
vengono rimescolate e rimesse in gioco finché l'intero mazzo non è stato esaurito.

Nota: questo gioco non ha una condizione di vittoria classica (non si può vincere o
perdere, si conta solo il numero di round necessari). GIOCO_INFO["output"].vittoria = None
segnala alla GUI di non mostrare statistiche di vittoria.
"""

from typing import Callable, Optional

import itertools
import random
import time
from statistics import mean, stdev

from core.output_config import OutputConfigBuilder
from giochi.costanti import * #SEMI, VALORI52, VALORI40, carta_str
from core.game_engine import GameEngine, GameResult

#: Informazioni per la GUI
GIOCO_INFO = {
    "nome": "D_Ferroviere",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo, secondo «Tipo mazzo».\n"
        "- Ordine dei valori: non applicabile.\n"
        "- Opzioni: Tipo mazzo: 40 o 52 carte (52).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: pila di sinistra, con le carte indovinate, e pila di destra, con le altre, vuote.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta girata va a sinistra se è quella pensata, altrimenti a destra.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si pensa una carta non ancora indovinata e se ne gira una, fino a finire il tallone.\n"
        "- Giri del tallone: senza limiti: finito il tallone, le carte di destra si mescolano e tornano tallone.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono indovinate al primo giro.\n"
        "- Sconfitta: per indovinare tutte le carte servono altri giri.\n"
        "- Risultato: giri oltre il primo (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: la carta pensata è scelta a caso fra quelle non ancora indovinate.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {
            "chiave": "mazzo",
            "etichetta": "Tipo mazzo",
            "tipo": "scelta",
            "opzioni": ["40 carte", "52 carte"],
            "default": "52 carte",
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
        .istogramma("Round necessari", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Tre pile: CENTRO | SINISTRA (indovinate) | DESTRA | conteggio carte per pila")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {
                "nome": "pozzo_centrale",
                "tipo": "pila",
                "etichetta": "Pozzo Centrale"
            },
            {
                "nome": "pozzo_sinistro",
                "tipo": "pila",
                "etichetta": "Pozzo Sinistro"
            },
            {
                "nome": "pozzo_destro",
                "tipo": "pila",
                "etichetta": "Pozzo Destro"
            },
            {
                "nome": "round_totali",
                "tipo": "contatore",
                "etichetta": "Round Totali"
            },
            {
                "nome": "carta_pensata",
                "tipo": "pila",
                "etichetta": "Carta Pensata"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Ferroviere",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}

class Ferroviere:
    """
    Classe che gestisce la logica e lo stato di una partita a Ferroviere.

    :param SEMI: Lista dei semi delle carte.
    :param VALORI: Lista dei valori delle carte.
    :param ok_mostra: Flag per abilitare o disabilitare il log delle mosse.
    :param mazzo_fisso: Se fornito, utilizza questo mazzo invece di generarne uno casuale.
    """

    def __init__(self, SEMI, VALORI, ok_mostra=False, mazzo_fisso=None):
        if mazzo_fisso:
            self.mazzo_completo = [tuple(c) for c in mazzo_fisso]
        else:
            self.mazzo_completo = list(itertools.product(VALORI, SEMI))

        # RNG deterministico basato sul mazzo (identico tra run originaria e replay)
        self.rng = random.Random(str(self.mazzo_completo))

        self.pozzo_centrale = list(self.mazzo_completo)
        self.pozzo_sinistro = []
        self.pozzo_destro = []
        self.ok_mostra = ok_mostra
        self.round_totali = 0
        self._mazzo_orig = list(self.mazzo_completo)

    def pensa_carta(self):
        """
        Sceglie casualmente una carta tra quelle non ancora indovinate.

        :return: Tupla rappresentante la carta pensata o None se il mazzo è esaurito.
        """
        indovinabili = [c for c in self.mazzo_completo if c not in self.pozzo_sinistro]
        return self.rng.choice(indovinabili) if indovinabili else None

    def _build_snapshot(self, label: str = "", carta_pensata=None) -> dict:
        """Snapshot nel formato zones/tableau/type per il replay."""
        return {
            "zones": {
                "tableau": {
                    "type": "d_ferroviere",
                    "data": {
                        "pozzo_centrale": list(getattr(self, "pozzo_centrale", [])),
                        "pozzo_sinistro": list(getattr(self, "pozzo_sinistro", [])),
                        "pozzo_destro"  : list(getattr(self, "pozzo_destro", [])),
                        "round_totali"  : self.round_totali,
                        "carta_pensata": [carta_pensata] if carta_pensata else [],
                    },
                },
            },
            "mossa": label,
        }

    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:
        """
        Esegue la partita completa.

        :return: GameResult; valore = round in più rispetto al primo (0 = vittoria).
        """

        interrotta = False
        while True:
            self.round_totali += 1
            self.rng.shuffle(self.pozzo_centrale)

            if callback_snapshot:
                callback_snapshot(self._build_snapshot(f"R: {self.round_totali}"))

            while self.pozzo_centrale:
                if stop_check and stop_check():
                    interrotta = True
                    break

                carta_pensata = self.pensa_carta()
                carta_alzata  = self.pozzo_centrale.pop(0)
                cp = carta_str(carta_pensata)
                ca = carta_str(carta_alzata)

                if carta_alzata == carta_pensata:
                    self.pozzo_sinistro.append(carta_alzata)
                    if callback_snapshot:
                        callback_snapshot(self._build_snapshot(f"Carta pensata: {cp:<3} Carta alzata: {ca:<3} -> SINISTRA",carta_pensata))
                else:
                    self.pozzo_destro.append(carta_alzata)
                    if callback_snapshot:
                        callback_snapshot(self._build_snapshot(f"Carta pensata: {cp:<3} Carta alzata: {ca:<3} -> DESTRA",carta_pensata))



            if interrotta or not self.pozzo_destro:
                break
            else:
                self.pozzo_centrale = list(self.pozzo_destro)
                self.pozzo_destro = []


        res = self.round_totali - 1
        vinto = res == 0 and not interrotta
        valore = 0 if vinto else max(1, res)
        if callback_snapshot:
            esito = "VITTORIA!" if vinto else f"Perso: {valore} round in più"
            callback_snapshot(self._build_snapshot(esito))
        return GameResult(vinto, valore)


# ---------------------------------------------------------------------------
# Interfaccia GUI  —  firma STANDARD
# ---------------------------------------------------------------------------


# Se il mazzo è non standard (es. solo non-assi, 40 carte):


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

    engine = GameEngine(game_class=Ferroviere, semi=SEMI, valori=valori)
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
    Builder layout per D_Ferroviere.
    Layout: colonne
    Zona "pozzo_centrale": tipo=pila
    Zona "pozzo_sinistro": tipo=pila
    Zona "pozzo_destro": tipo=pila
    Zona "round_totali": tipo=contatore
    Zona "mazzo_completo": tipo=pila
    Generato da tools/migra_giochi.py — personalizzare le
    coordinate x/y in base al look desiderato.
    """
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X, GAP_Y = 12, 8
    GAP_PRIMA_RIGA = 60
    scale = min(width / 600, height / 500, 1.0)
    cw = int((CARD_W + GAP_X) * scale)
    ch = int((CARD_H + GAP_Y) * scale)
    cw_px = int(CARD_W * scale)
    ch_px = int(CARD_H * scale)

    margin_x = int(width * 0.03)
    margin_y = int(height * 0.03)

    # ── zona "pozzo_sinistro" (pila) ──────────
    pozzo_sinistro_raw = data.get("pozzo_sinistro", [])
    _pila = pozzo_sinistro_raw if isinstance(pozzo_sinistro_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + 1 * cw * 2,
        "y": margin_y + GAP_PRIMA_RIGA,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "pozzo_destro" (pila) ──────────
    pozzo_destro_raw = data.get("pozzo_destro", [])
    _pila = pozzo_destro_raw if isinstance(pozzo_destro_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + 2 * cw * 2,
        "y": margin_y + GAP_PRIMA_RIGA,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "pozzo_centrale" (pila) ──────────
    carta_pensata_raw = data.get("carta_pensata", [])
    _pila = carta_pensata_raw if isinstance(carta_pensata_raw, list) else []
    _carta_pila = _pila[-1] if _pila else None
    nodi.append({
        "carta": _carta_pila,
        "x": margin_x + cw * 3,
        "y": margin_y + ch * 3,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pila is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila),
    })

    # ── zona "round_totali" (contatore) ──────────

    # Zona contatore "round_totali": non renderizza carte,
    # ma un nodo segnaposto con depth = valore numerico.
    # _n_round_totali = round_totali_raw if isinstance(round_totali_raw, int)  else len(round_totali_raw)
    nodi.append({
        "tipo": "contatore",
        "label": "Round",
        "valore": data.get("round_totali", 0),
        "x": margin_x + 3 * cw,
        "y": margin_y + ch * 5,
        "visibile": True,
        "cliccabile": False,
    })

    # # ── zona "mazzo_completo" (pila) ──────────
    # mazzo_completo_raw = data.get("mazzo_completo", [])
    # _pila = mazzo_completo_raw if isinstance(mazzo_completo_raw, list) else []
    # _carta_pila = _pila[-1] if _pila else None
    # nodi.append({
    #     "carta": _carta_pila,
    #     "x": margin_x + 4 * cw * 2,
    #     "y": margin_y,
    #     "visibile": True,
    #     "cliccabile": False,
    #     "vuota": _carta_pila is None,
    #     "size": (cw_px, ch_px),
    #     "depth": len(_pila),
    # })

    return nodi
