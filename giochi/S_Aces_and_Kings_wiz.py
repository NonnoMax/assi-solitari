from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c']  # semi delle carte del mazzo
N_MAZZI = 8  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Aces_and_Kings_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 posti con una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 74 carte coperte.\n"
        "- Altre zone: due riserve da 13 carte; pozzo e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle dei 4 posti, la cima delle due riserve, del pozzo e delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4 dall'Asso al Re e 4 dal Re all'Asso, di qualsiasi seme.\n"
        "- Spostamenti: la cima di una base può passare su un'altra base non vuota.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: i 4 posti si riempiono subito dal tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "su1",
                "tipo": "basi_seme",
                "etichetta": "Crescente 1"
            },
            {
                "nome": "su2",
                "tipo": "basi_seme",
                "etichetta": "Crescente 2"
            },
            {
                "nome": "su3",
                "tipo": "basi_seme",
                "etichetta": "Crescente 3"
            },
            {
                "nome": "su4",
                "tipo": "basi_seme",
                "etichetta": "Crescente 4"
            },
            {
                "nome": "giu1",
                "tipo": "basi_seme",
                "etichetta": "Decrescente 1"
            },
            {
                "nome": "giu2",
                "tipo": "basi_seme",
                "etichetta": "Decrescente 2"
            },
            {
                "nome": "giu3",
                "tipo": "basi_seme",
                "etichetta": "Decrescente 3"
            },
            {
                "nome": "giu4",
                "tipo": "basi_seme",
                "etichetta": "Decrescente 4"
            },
            {
                "nome": "riserva_sx",
                "tipo": "pila",
                "etichetta": "Riserva sinistra"
            },
            {
                "nome": "riserva_dx",
                "tipo": "pila",
                "etichetta": "Riserva destra"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "tavolo",
                "tipo": "griglia",
                "etichetta": "Tavolo",
                "n": 4
            },
            {
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte rimaste",
                "conta": "carte_rimaste"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Aces_and_Kings_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class AcesAndKingsWiz:
    """Logica di una singola partita a S_Aces_and_Kings_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi
        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone
        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.su1: dict = {s: [] for s in semi}  # basi per seme
        self.su2: dict = {s: [] for s in semi}  # basi per seme
        self.su3: dict = {s: [] for s in semi}  # basi per seme
        self.su4: dict = {s: [] for s in semi}  # basi per seme
        self.giu1: dict = {s: [] for s in semi}  # basi per seme
        self.giu2: dict = {s: [] for s in semi}  # basi per seme
        self.giu3: dict = {s: [] for s in semi}  # basi per seme
        self.giu4: dict = {s: [] for s in semi}  # basi per seme
        self.riserva_sx: list = []  # pila singola
        self.riserva_dx: list = []  # pila singola
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.tavolo: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riserva_sx: n_carte (13)
        self.riserva_sx.extend(_carte[_pos:_pos + 13])
        _pos += 13
        # riserva_dx: n_carte (13)
        self.riserva_dx.extend(_carte[_pos:_pos + 13])
        _pos += 13
        # tavolo: per_pila (1)
        for _i in range(len(self.tavolo)):
            self.tavolo[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # tallone: resto, coperte: tutte
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_aces_and_kings_wiz",
                    "data": {
                        "su1": {s: list(v) for s, v in getattr(self, "su1", {}).items()},
                        "su2": {s: list(v) for s, v in getattr(self, "su2", {}).items()},
                        "su3": {s: list(v) for s, v in getattr(self, "su3", {}).items()},
                        "su4": {s: list(v) for s, v in getattr(self, "su4", {}).items()},
                        "giu1": {s: list(v) for s, v in getattr(self, "giu1", {}).items()},
                        "giu2": {s: list(v) for s, v in getattr(self, "giu2", {}).items()},
                        "giu3": {s: list(v) for s, v in getattr(self, "giu3", {}).items()},
                        "giu4": {s: list(v) for s, v in getattr(self, "giu4", {}).items()},
                        "riserva_sx": list(getattr(self, "riserva_sx", [])),
                        "riserva_dx": list(getattr(self, "riserva_dx", [])),
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "tavolo": [list(c) for c in getattr(self, "tavolo", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_tavolo        cima(zona)(tallone) -> ogni_pila(zona)(tavolo)  SE zona_vuota  EFF obbligatoria
    # MOSSA riservasx_su1        cima(zona)(riserva_sx) -> base_del_seme(zona)(su1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riservasx_su2        cima(zona)(riserva_sx) -> base_del_seme(zona)(su2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riservasx_su3        cima(zona)(riserva_sx) -> base_del_seme(zona)(su3)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riservasx_su4        cima(zona)(riserva_sx) -> base_del_seme(zona)(su4)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riservasx_giu1       cima(zona)(riserva_sx) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA riservasx_giu2       cima(zona)(riserva_sx) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA riservasx_giu3       cima(zona)(riserva_sx) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA riservasx_giu4       cima(zona)(riserva_sx) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA riservadx_su1        cima(zona)(riserva_dx) -> base_del_seme(zona)(su1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riservadx_su2        cima(zona)(riserva_dx) -> base_del_seme(zona)(su2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riservadx_su3        cima(zona)(riserva_dx) -> base_del_seme(zona)(su3)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riservadx_su4        cima(zona)(riserva_dx) -> base_del_seme(zona)(su4)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riservadx_giu1       cima(zona)(riserva_dx) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA riservadx_giu2       cima(zona)(riserva_dx) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA riservadx_giu3       cima(zona)(riserva_dx) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA riservadx_giu4       cima(zona)(riserva_dx) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA tavolo_su1           ogni_pila(zona)(tavolo) -> base_del_seme(zona)(su1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA tavolo_su2           ogni_pila(zona)(tavolo) -> base_del_seme(zona)(su2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA tavolo_su3           ogni_pila(zona)(tavolo) -> base_del_seme(zona)(su3)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA tavolo_su4           ogni_pila(zona)(tavolo) -> base_del_seme(zona)(su4)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA tavolo_giu1          ogni_pila(zona)(tavolo) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA tavolo_giu2          ogni_pila(zona)(tavolo) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA tavolo_giu3          ogni_pila(zona)(tavolo) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA tavolo_giu4          ogni_pila(zona)(tavolo) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA pozzo_su1            pozzo(pozzo) -> base_del_seme(zona)(su1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_su2            pozzo(pozzo) -> base_del_seme(zona)(su2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_su3            pozzo(pozzo) -> base_del_seme(zona)(su3)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_su4            pozzo(pozzo) -> base_del_seme(zona)(su4)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_giu1           pozzo(pozzo) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA pozzo_giu2           pozzo(pozzo) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA pozzo_giu3           pozzo(pozzo) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA pozzo_giu4           pozzo(pozzo) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA su1_su2              base_del_seme(zona)(su1) -> base_del_seme(zona)(su2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su1_su3              base_del_seme(zona)(su1) -> base_del_seme(zona)(su3)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su1_su4              base_del_seme(zona)(su1) -> base_del_seme(zona)(su4)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su1_giu1             base_del_seme(zona)(su1) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su1_giu2             base_del_seme(zona)(su1) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su1_giu3             base_del_seme(zona)(su1) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su1_giu4             base_del_seme(zona)(su1) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su2_su1              base_del_seme(zona)(su2) -> base_del_seme(zona)(su1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su2_su3              base_del_seme(zona)(su2) -> base_del_seme(zona)(su3)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su2_su4              base_del_seme(zona)(su2) -> base_del_seme(zona)(su4)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su2_giu1             base_del_seme(zona)(su2) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su2_giu2             base_del_seme(zona)(su2) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su2_giu3             base_del_seme(zona)(su2) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su2_giu4             base_del_seme(zona)(su2) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su3_su1              base_del_seme(zona)(su3) -> base_del_seme(zona)(su1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su3_su2              base_del_seme(zona)(su3) -> base_del_seme(zona)(su2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su3_su4              base_del_seme(zona)(su3) -> base_del_seme(zona)(su4)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su3_giu1             base_del_seme(zona)(su3) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su3_giu2             base_del_seme(zona)(su3) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su3_giu3             base_del_seme(zona)(su3) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su3_giu4             base_del_seme(zona)(su3) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su4_su1              base_del_seme(zona)(su4) -> base_del_seme(zona)(su1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su4_su2              base_del_seme(zona)(su4) -> base_del_seme(zona)(su2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su4_su3              base_del_seme(zona)(su4) -> base_del_seme(zona)(su3)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su4_giu1             base_del_seme(zona)(su4) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su4_giu2             base_del_seme(zona)(su4) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su4_giu3             base_del_seme(zona)(su4) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme  EFF nessuno
    # MOSSA su4_giu4             base_del_seme(zona)(su4) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu1_su1             base_del_seme(zona)(giu1) -> base_del_seme(zona)(su1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu1_su2             base_del_seme(zona)(giu1) -> base_del_seme(zona)(su2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu1_su3             base_del_seme(zona)(giu1) -> base_del_seme(zona)(su3)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu1_su4             base_del_seme(zona)(giu1) -> base_del_seme(zona)(su4)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu1_giu2            base_del_seme(zona)(giu1) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu1_giu3            base_del_seme(zona)(giu1) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu1_giu4            base_del_seme(zona)(giu1) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu2_su1             base_del_seme(zona)(giu2) -> base_del_seme(zona)(su1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu2_su2             base_del_seme(zona)(giu2) -> base_del_seme(zona)(su2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu2_su3             base_del_seme(zona)(giu2) -> base_del_seme(zona)(su3)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu2_su4             base_del_seme(zona)(giu2) -> base_del_seme(zona)(su4)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu2_giu1            base_del_seme(zona)(giu2) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu2_giu3            base_del_seme(zona)(giu2) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu2_giu4            base_del_seme(zona)(giu2) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu3_su1             base_del_seme(zona)(giu3) -> base_del_seme(zona)(su1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu3_su2             base_del_seme(zona)(giu3) -> base_del_seme(zona)(su2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu3_su3             base_del_seme(zona)(giu3) -> base_del_seme(zona)(su3)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu3_su4             base_del_seme(zona)(giu3) -> base_del_seme(zona)(su4)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu3_giu1            base_del_seme(zona)(giu3) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu3_giu2            base_del_seme(zona)(giu3) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu3_giu4            base_del_seme(zona)(giu3) -> base_del_seme(zona)(giu4)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu4_su1             base_del_seme(zona)(giu4) -> base_del_seme(zona)(su1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu4_su2             base_del_seme(zona)(giu4) -> base_del_seme(zona)(su2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu4_su3             base_del_seme(zona)(giu4) -> base_del_seme(zona)(su3)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu4_su4             base_del_seme(zona)(giu4) -> base_del_seme(zona)(su4)  SE stesso_seme_sale  EFF nessuno
    # MOSSA giu4_giu1            base_del_seme(zona)(giu4) -> base_del_seme(zona)(giu1)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu4_giu2            base_del_seme(zona)(giu4) -> base_del_seme(zona)(giu2)  SE scende_stesso_seme  EFF nessuno
    # MOSSA giu4_giu3            base_del_seme(zona)(giu4) -> base_del_seme(zona)(giu3)  SE scende_stesso_seme  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se n_carte_rimaste(0)
    # SCONFITTA    se nessuna_mossa()

    def _rango(self, carta) -> int:
        # Rango numerico: posizione del valore nel mazzo (Asso = 1, Re = len(VALORI)).
        if carta is None: return 0
        ranghi = self.__dict__.get('_ranghi')
        if ranghi is None:  # tabella calcolata una volta sola: è chiamata molto spesso
            ranghi = self._ranghi = {v: i + 1 for i, v in enumerate(self.VALORI)}
        return ranghi.get(carta[0], 0)

    def _colore_alterno_e_scende(self, da, a) -> bool:
        # Colori alterni (cuori e quadri rossi) e rango che scende di 1.
        if da is None or a is None: return False
        rossi = {'c', 'q'}
        return (da[1] in rossi) != (a[1] in rossi) and self._rango(da) == self._rango(a) - 1

    def _mosse_riempi_tavolo(self, stato) -> list:
        """Mosse legali: riempi_tavolo - cima(zona)(tallone) -> ogni_pila(zona)(tavolo) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_tavolo', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_tavolo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _mosse_riservasx_su1(self, stato) -> list:
        """Mosse legali: riservasx_su1 - cima(zona)(riserva_sx) -> base_del_seme(zona)(su1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_sx, 1)] if self.riserva_sx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riservasx_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_riservasx_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_sx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_riservasx_su2(self, stato) -> list:
        """Mosse legali: riservasx_su2 - cima(zona)(riserva_sx) -> base_del_seme(zona)(su2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_sx, 1)] if self.riserva_sx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riservasx_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_riservasx_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_sx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_riservasx_su3(self, stato) -> list:
        """Mosse legali: riservasx_su3 - cima(zona)(riserva_sx) -> base_del_seme(zona)(su3) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_sx, 1)] if self.riserva_sx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riservasx_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_riservasx_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_sx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_riservasx_su4(self, stato) -> list:
        """Mosse legali: riservasx_su4 - cima(zona)(riserva_sx) -> base_del_seme(zona)(su4) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_sx, 1)] if self.riserva_sx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riservasx_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_riservasx_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_sx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_riservasx_giu1(self, stato) -> list:
        """Mosse legali: riservasx_giu1 - cima(zona)(riserva_sx) -> base_del_seme(zona)(giu1) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_sx, 1)] if self.riserva_sx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riservasx_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_riservasx_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_sx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_riservasx_giu2(self, stato) -> list:
        """Mosse legali: riservasx_giu2 - cima(zona)(riserva_sx) -> base_del_seme(zona)(giu2) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_sx, 1)] if self.riserva_sx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riservasx_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_riservasx_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_sx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_riservasx_giu3(self, stato) -> list:
        """Mosse legali: riservasx_giu3 - cima(zona)(riserva_sx) -> base_del_seme(zona)(giu3) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_sx, 1)] if self.riserva_sx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riservasx_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_riservasx_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_sx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_riservasx_giu4(self, stato) -> list:
        """Mosse legali: riservasx_giu4 - cima(zona)(riserva_sx) -> base_del_seme(zona)(giu4) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_sx, 1)] if self.riserva_sx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riservasx_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_riservasx_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_sx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_riservadx_su1(self, stato) -> list:
        """Mosse legali: riservadx_su1 - cima(zona)(riserva_dx) -> base_del_seme(zona)(su1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_dx, 1)] if self.riserva_dx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riservadx_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_riservadx_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_dx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_riservadx_su2(self, stato) -> list:
        """Mosse legali: riservadx_su2 - cima(zona)(riserva_dx) -> base_del_seme(zona)(su2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_dx, 1)] if self.riserva_dx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riservadx_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_riservadx_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_dx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_riservadx_su3(self, stato) -> list:
        """Mosse legali: riservadx_su3 - cima(zona)(riserva_dx) -> base_del_seme(zona)(su3) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_dx, 1)] if self.riserva_dx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riservadx_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_riservadx_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_dx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_riservadx_su4(self, stato) -> list:
        """Mosse legali: riservadx_su4 - cima(zona)(riserva_dx) -> base_del_seme(zona)(su4) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_dx, 1)] if self.riserva_dx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riservadx_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_riservadx_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_dx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_riservadx_giu1(self, stato) -> list:
        """Mosse legali: riservadx_giu1 - cima(zona)(riserva_dx) -> base_del_seme(zona)(giu1) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_dx, 1)] if self.riserva_dx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riservadx_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_riservadx_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_dx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_riservadx_giu2(self, stato) -> list:
        """Mosse legali: riservadx_giu2 - cima(zona)(riserva_dx) -> base_del_seme(zona)(giu2) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_dx, 1)] if self.riserva_dx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riservadx_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_riservadx_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_dx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_riservadx_giu3(self, stato) -> list:
        """Mosse legali: riservadx_giu3 - cima(zona)(riserva_dx) -> base_del_seme(zona)(giu3) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_dx, 1)] if self.riserva_dx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riservadx_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_riservadx_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_dx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_riservadx_giu4(self, stato) -> list:
        """Mosse legali: riservadx_giu4 - cima(zona)(riserva_dx) -> base_del_seme(zona)(giu4) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva_dx, 1)] if self.riserva_dx else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riservadx_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_riservadx_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva_dx
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_su1(self, stato) -> list:
        """Mosse legali: tavolo_su1 - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(su1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('tavolo_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_su2(self, stato) -> list:
        """Mosse legali: tavolo_su2 - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(su2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('tavolo_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_su3(self, stato) -> list:
        """Mosse legali: tavolo_su3 - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(su3) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('tavolo_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_su4(self, stato) -> list:
        """Mosse legali: tavolo_su4 - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(su4) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('tavolo_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_giu1(self, stato) -> list:
        """Mosse legali: tavolo_giu1 - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(giu1) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('tavolo_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_giu2(self, stato) -> list:
        """Mosse legali: tavolo_giu2 - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(giu2) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('tavolo_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_giu3(self, stato) -> list:
        """Mosse legali: tavolo_giu3 - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(giu3) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('tavolo_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_giu4(self, stato) -> list:
        """Mosse legali: tavolo_giu4 - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(giu4) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('tavolo_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su1(self, stato) -> list:
        """Mosse legali: pozzo_su1 - pozzo(pozzo) -> base_del_seme(zona)(su1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su2(self, stato) -> list:
        """Mosse legali: pozzo_su2 - pozzo(pozzo) -> base_del_seme(zona)(su2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su3(self, stato) -> list:
        """Mosse legali: pozzo_su3 - pozzo(pozzo) -> base_del_seme(zona)(su3) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su4(self, stato) -> list:
        """Mosse legali: pozzo_su4 - pozzo(pozzo) -> base_del_seme(zona)(su4) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_giu1(self, stato) -> list:
        """Mosse legali: pozzo_giu1 - pozzo(pozzo) -> base_del_seme(zona)(giu1) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pozzo_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_giu2(self, stato) -> list:
        """Mosse legali: pozzo_giu2 - pozzo(pozzo) -> base_del_seme(zona)(giu2) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pozzo_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_giu3(self, stato) -> list:
        """Mosse legali: pozzo_giu3 - pozzo(pozzo) -> base_del_seme(zona)(giu3) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pozzo_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_giu4(self, stato) -> list:
        """Mosse legali: pozzo_giu4 - pozzo(pozzo) -> base_del_seme(zona)(giu4) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pozzo_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_su1_su2(self, stato) -> list:
        """Mosse legali: su1_su2 - base_del_seme(zona)(su1) -> base_del_seme(zona)(su2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su1_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_su1_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_su1_su3(self, stato) -> list:
        """Mosse legali: su1_su3 - base_del_seme(zona)(su1) -> base_del_seme(zona)(su3) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su1_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_su1_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_su1_su4(self, stato) -> list:
        """Mosse legali: su1_su4 - base_del_seme(zona)(su1) -> base_del_seme(zona)(su4) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su1_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_su1_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_su1_giu1(self, stato) -> list:
        """Mosse legali: su1_giu1 - base_del_seme(zona)(su1) -> base_del_seme(zona)(giu1) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su1_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_su1_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_su1_giu2(self, stato) -> list:
        """Mosse legali: su1_giu2 - base_del_seme(zona)(su1) -> base_del_seme(zona)(giu2) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su1_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_su1_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_su1_giu3(self, stato) -> list:
        """Mosse legali: su1_giu3 - base_del_seme(zona)(su1) -> base_del_seme(zona)(giu3) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su1_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_su1_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_su1_giu4(self, stato) -> list:
        """Mosse legali: su1_giu4 - base_del_seme(zona)(su1) -> base_del_seme(zona)(giu4) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su1_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_su1_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_su2_su1(self, stato) -> list:
        """Mosse legali: su2_su1 - base_del_seme(zona)(su2) -> base_del_seme(zona)(su1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su2_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_su2_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_su2_su3(self, stato) -> list:
        """Mosse legali: su2_su3 - base_del_seme(zona)(su2) -> base_del_seme(zona)(su3) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su2_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_su2_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_su2_su4(self, stato) -> list:
        """Mosse legali: su2_su4 - base_del_seme(zona)(su2) -> base_del_seme(zona)(su4) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su2_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_su2_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_su2_giu1(self, stato) -> list:
        """Mosse legali: su2_giu1 - base_del_seme(zona)(su2) -> base_del_seme(zona)(giu1) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su2_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_su2_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_su2_giu2(self, stato) -> list:
        """Mosse legali: su2_giu2 - base_del_seme(zona)(su2) -> base_del_seme(zona)(giu2) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su2_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_su2_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_su2_giu3(self, stato) -> list:
        """Mosse legali: su2_giu3 - base_del_seme(zona)(su2) -> base_del_seme(zona)(giu3) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su2_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_su2_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_su2_giu4(self, stato) -> list:
        """Mosse legali: su2_giu4 - base_del_seme(zona)(su2) -> base_del_seme(zona)(giu4) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su2_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_su2_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_su3_su1(self, stato) -> list:
        """Mosse legali: su3_su1 - base_del_seme(zona)(su3) -> base_del_seme(zona)(su1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su3_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_su3_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_su3_su2(self, stato) -> list:
        """Mosse legali: su3_su2 - base_del_seme(zona)(su3) -> base_del_seme(zona)(su2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su3_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_su3_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_su3_su4(self, stato) -> list:
        """Mosse legali: su3_su4 - base_del_seme(zona)(su3) -> base_del_seme(zona)(su4) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su3_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_su3_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_su3_giu1(self, stato) -> list:
        """Mosse legali: su3_giu1 - base_del_seme(zona)(su3) -> base_del_seme(zona)(giu1) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su3_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_su3_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_su3_giu2(self, stato) -> list:
        """Mosse legali: su3_giu2 - base_del_seme(zona)(su3) -> base_del_seme(zona)(giu2) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su3_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_su3_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_su3_giu3(self, stato) -> list:
        """Mosse legali: su3_giu3 - base_del_seme(zona)(su3) -> base_del_seme(zona)(giu3) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su3_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_su3_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_su3_giu4(self, stato) -> list:
        """Mosse legali: su3_giu4 - base_del_seme(zona)(su3) -> base_del_seme(zona)(giu4) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su3_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_su3_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_su4_su1(self, stato) -> list:
        """Mosse legali: su4_su1 - base_del_seme(zona)(su4) -> base_del_seme(zona)(su1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su4_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_su4_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_su4_su2(self, stato) -> list:
        """Mosse legali: su4_su2 - base_del_seme(zona)(su4) -> base_del_seme(zona)(su2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su4_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_su4_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_su4_su3(self, stato) -> list:
        """Mosse legali: su4_su3 - base_del_seme(zona)(su4) -> base_del_seme(zona)(su3) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su4_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_su4_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_su4_giu1(self, stato) -> list:
        """Mosse legali: su4_giu1 - base_del_seme(zona)(su4) -> base_del_seme(zona)(giu1) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su4_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_su4_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_su4_giu2(self, stato) -> list:
        """Mosse legali: su4_giu2 - base_del_seme(zona)(su4) -> base_del_seme(zona)(giu2) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su4_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_su4_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_su4_giu3(self, stato) -> list:
        """Mosse legali: su4_giu3 - base_del_seme(zona)(su4) -> base_del_seme(zona)(giu3) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su4_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_su4_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_su4_giu4(self, stato) -> list:
        """Mosse legali: su4_giu4 - base_del_seme(zona)(su4) -> base_del_seme(zona)(giu4) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.su4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su4_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_su4_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.su4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_giu1_su1(self, stato) -> list:
        """Mosse legali: giu1_su1 - base_del_seme(zona)(giu1) -> base_del_seme(zona)(su1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu1_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_giu1_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_giu1_su2(self, stato) -> list:
        """Mosse legali: giu1_su2 - base_del_seme(zona)(giu1) -> base_del_seme(zona)(su2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu1_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_giu1_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_giu1_su3(self, stato) -> list:
        """Mosse legali: giu1_su3 - base_del_seme(zona)(giu1) -> base_del_seme(zona)(su3) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu1_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_giu1_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_giu1_su4(self, stato) -> list:
        """Mosse legali: giu1_su4 - base_del_seme(zona)(giu1) -> base_del_seme(zona)(su4) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu1_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_giu1_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_giu1_giu2(self, stato) -> list:
        """Mosse legali: giu1_giu2 - base_del_seme(zona)(giu1) -> base_del_seme(zona)(giu2) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu1_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_giu1_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_giu1_giu3(self, stato) -> list:
        """Mosse legali: giu1_giu3 - base_del_seme(zona)(giu1) -> base_del_seme(zona)(giu3) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu1_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_giu1_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_giu1_giu4(self, stato) -> list:
        """Mosse legali: giu1_giu4 - base_del_seme(zona)(giu1) -> base_del_seme(zona)(giu4) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu1.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu1_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_giu1_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_giu2_su1(self, stato) -> list:
        """Mosse legali: giu2_su1 - base_del_seme(zona)(giu2) -> base_del_seme(zona)(su1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu2_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_giu2_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_giu2_su2(self, stato) -> list:
        """Mosse legali: giu2_su2 - base_del_seme(zona)(giu2) -> base_del_seme(zona)(su2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu2_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_giu2_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_giu2_su3(self, stato) -> list:
        """Mosse legali: giu2_su3 - base_del_seme(zona)(giu2) -> base_del_seme(zona)(su3) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu2_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_giu2_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_giu2_su4(self, stato) -> list:
        """Mosse legali: giu2_su4 - base_del_seme(zona)(giu2) -> base_del_seme(zona)(su4) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu2_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_giu2_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_giu2_giu1(self, stato) -> list:
        """Mosse legali: giu2_giu1 - base_del_seme(zona)(giu2) -> base_del_seme(zona)(giu1) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu2_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_giu2_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_giu2_giu3(self, stato) -> list:
        """Mosse legali: giu2_giu3 - base_del_seme(zona)(giu2) -> base_del_seme(zona)(giu3) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu2_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_giu2_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_giu2_giu4(self, stato) -> list:
        """Mosse legali: giu2_giu4 - base_del_seme(zona)(giu2) -> base_del_seme(zona)(giu4) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu2.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu2_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_giu2_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_giu3_su1(self, stato) -> list:
        """Mosse legali: giu3_su1 - base_del_seme(zona)(giu3) -> base_del_seme(zona)(su1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu3_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_giu3_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_giu3_su2(self, stato) -> list:
        """Mosse legali: giu3_su2 - base_del_seme(zona)(giu3) -> base_del_seme(zona)(su2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu3_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_giu3_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_giu3_su3(self, stato) -> list:
        """Mosse legali: giu3_su3 - base_del_seme(zona)(giu3) -> base_del_seme(zona)(su3) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu3_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_giu3_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_giu3_su4(self, stato) -> list:
        """Mosse legali: giu3_su4 - base_del_seme(zona)(giu3) -> base_del_seme(zona)(su4) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu3_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_giu3_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_giu3_giu1(self, stato) -> list:
        """Mosse legali: giu3_giu1 - base_del_seme(zona)(giu3) -> base_del_seme(zona)(giu1) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu3_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_giu3_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_giu3_giu2(self, stato) -> list:
        """Mosse legali: giu3_giu2 - base_del_seme(zona)(giu3) -> base_del_seme(zona)(giu2) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu3_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_giu3_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_giu3_giu4(self, stato) -> list:
        """Mosse legali: giu3_giu4 - base_del_seme(zona)(giu3) -> base_del_seme(zona)(giu4) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu3.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu3_giu4', _i_da, _k, _i_a))
        return mosse

    def _applica_giu3_giu4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu4[_i_a].extend(_carte)
        return stato

    def _mosse_giu4_su1(self, stato) -> list:
        """Mosse legali: giu4_su1 - base_del_seme(zona)(giu4) -> base_del_seme(zona)(su1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu4_su1', _i_da, _k, _i_a))
        return mosse

    def _applica_giu4_su1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su1[_i_a].extend(_carte)
        return stato

    def _mosse_giu4_su2(self, stato) -> list:
        """Mosse legali: giu4_su2 - base_del_seme(zona)(giu4) -> base_del_seme(zona)(su2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu4_su2', _i_da, _k, _i_a))
        return mosse

    def _applica_giu4_su2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su2[_i_a].extend(_carte)
        return stato

    def _mosse_giu4_su3(self, stato) -> list:
        """Mosse legali: giu4_su3 - base_del_seme(zona)(giu4) -> base_del_seme(zona)(su3) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu4_su3', _i_da, _k, _i_a))
        return mosse

    def _applica_giu4_su3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su3[_i_a].extend(_carte)
        return stato

    def _mosse_giu4_su4(self, stato) -> list:
        """Mosse legali: giu4_su4 - base_del_seme(zona)(giu4) -> base_del_seme(zona)(su4) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.su4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('giu4_su4', _i_da, _k, _i_a))
        return mosse

    def _applica_giu4_su4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.su4[_i_a].extend(_carte)
        return stato

    def _mosse_giu4_giu1(self, stato) -> list:
        """Mosse legali: giu4_giu1 - base_del_seme(zona)(giu4) -> base_del_seme(zona)(giu1) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu4_giu1', _i_da, _k, _i_a))
        return mosse

    def _applica_giu4_giu1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu1[_i_a].extend(_carte)
        return stato

    def _mosse_giu4_giu2(self, stato) -> list:
        """Mosse legali: giu4_giu2 - base_del_seme(zona)(giu4) -> base_del_seme(zona)(giu2) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu4_giu2', _i_da, _k, _i_a))
        return mosse

    def _applica_giu4_giu2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu2[_i_a].extend(_carte)
        return stato

    def _mosse_giu4_giu3(self, stato) -> list:
        """Mosse legali: giu4_giu3 - base_del_seme(zona)(giu4) -> base_del_seme(zona)(giu3) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.giu4.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.giu3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('giu4_giu3', _i_da, _k, _i_a))
        return mosse

    def _applica_giu4_giu3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.giu4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.giu3[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            self._giri_pesca += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi_tavolo(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_riservasx_su1(stato)
        mosse += self._mosse_riservasx_su2(stato)
        mosse += self._mosse_riservasx_su3(stato)
        mosse += self._mosse_riservasx_su4(stato)
        mosse += self._mosse_riservasx_giu1(stato)
        mosse += self._mosse_riservasx_giu2(stato)
        mosse += self._mosse_riservasx_giu3(stato)
        mosse += self._mosse_riservasx_giu4(stato)
        mosse += self._mosse_riservadx_su1(stato)
        mosse += self._mosse_riservadx_su2(stato)
        mosse += self._mosse_riservadx_su3(stato)
        mosse += self._mosse_riservadx_su4(stato)
        mosse += self._mosse_riservadx_giu1(stato)
        mosse += self._mosse_riservadx_giu2(stato)
        mosse += self._mosse_riservadx_giu3(stato)
        mosse += self._mosse_riservadx_giu4(stato)
        mosse += self._mosse_tavolo_su1(stato)
        mosse += self._mosse_tavolo_su2(stato)
        mosse += self._mosse_tavolo_su3(stato)
        mosse += self._mosse_tavolo_su4(stato)
        mosse += self._mosse_tavolo_giu1(stato)
        mosse += self._mosse_tavolo_giu2(stato)
        mosse += self._mosse_tavolo_giu3(stato)
        mosse += self._mosse_tavolo_giu4(stato)
        mosse += self._mosse_pozzo_su1(stato)
        mosse += self._mosse_pozzo_su2(stato)
        mosse += self._mosse_pozzo_su3(stato)
        mosse += self._mosse_pozzo_su4(stato)
        mosse += self._mosse_pozzo_giu1(stato)
        mosse += self._mosse_pozzo_giu2(stato)
        mosse += self._mosse_pozzo_giu3(stato)
        mosse += self._mosse_pozzo_giu4(stato)
        mosse += self._mosse_su1_su2(stato)
        mosse += self._mosse_su1_su3(stato)
        mosse += self._mosse_su1_su4(stato)
        mosse += self._mosse_su1_giu1(stato)
        mosse += self._mosse_su1_giu2(stato)
        mosse += self._mosse_su1_giu3(stato)
        mosse += self._mosse_su1_giu4(stato)
        mosse += self._mosse_su2_su1(stato)
        mosse += self._mosse_su2_su3(stato)
        mosse += self._mosse_su2_su4(stato)
        mosse += self._mosse_su2_giu1(stato)
        mosse += self._mosse_su2_giu2(stato)
        mosse += self._mosse_su2_giu3(stato)
        mosse += self._mosse_su2_giu4(stato)
        mosse += self._mosse_su3_su1(stato)
        mosse += self._mosse_su3_su2(stato)
        mosse += self._mosse_su3_su4(stato)
        mosse += self._mosse_su3_giu1(stato)
        mosse += self._mosse_su3_giu2(stato)
        mosse += self._mosse_su3_giu3(stato)
        mosse += self._mosse_su3_giu4(stato)
        mosse += self._mosse_su4_su1(stato)
        mosse += self._mosse_su4_su2(stato)
        mosse += self._mosse_su4_su3(stato)
        mosse += self._mosse_su4_giu1(stato)
        mosse += self._mosse_su4_giu2(stato)
        mosse += self._mosse_su4_giu3(stato)
        mosse += self._mosse_su4_giu4(stato)
        mosse += self._mosse_giu1_su1(stato)
        mosse += self._mosse_giu1_su2(stato)
        mosse += self._mosse_giu1_su3(stato)
        mosse += self._mosse_giu1_su4(stato)
        mosse += self._mosse_giu1_giu2(stato)
        mosse += self._mosse_giu1_giu3(stato)
        mosse += self._mosse_giu1_giu4(stato)
        mosse += self._mosse_giu2_su1(stato)
        mosse += self._mosse_giu2_su2(stato)
        mosse += self._mosse_giu2_su3(stato)
        mosse += self._mosse_giu2_su4(stato)
        mosse += self._mosse_giu2_giu1(stato)
        mosse += self._mosse_giu2_giu3(stato)
        mosse += self._mosse_giu2_giu4(stato)
        mosse += self._mosse_giu3_su1(stato)
        mosse += self._mosse_giu3_su2(stato)
        mosse += self._mosse_giu3_su3(stato)
        mosse += self._mosse_giu3_su4(stato)
        mosse += self._mosse_giu3_giu1(stato)
        mosse += self._mosse_giu3_giu2(stato)
        mosse += self._mosse_giu3_giu4(stato)
        mosse += self._mosse_giu4_su1(stato)
        mosse += self._mosse_giu4_su2(stato)
        mosse += self._mosse_giu4_su3(stato)
        mosse += self._mosse_giu4_su4(stato)
        mosse += self._mosse_giu4_giu1(stato)
        mosse += self._mosse_giu4_giu2(stato)
        mosse += self._mosse_giu4_giu3(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_tavolo':
            stato = self._applica_riempi_tavolo(stato, mossa)
        elif tipo == 'riservasx_su1':
            stato = self._applica_riservasx_su1(stato, mossa)
        elif tipo == 'riservasx_su2':
            stato = self._applica_riservasx_su2(stato, mossa)
        elif tipo == 'riservasx_su3':
            stato = self._applica_riservasx_su3(stato, mossa)
        elif tipo == 'riservasx_su4':
            stato = self._applica_riservasx_su4(stato, mossa)
        elif tipo == 'riservasx_giu1':
            stato = self._applica_riservasx_giu1(stato, mossa)
        elif tipo == 'riservasx_giu2':
            stato = self._applica_riservasx_giu2(stato, mossa)
        elif tipo == 'riservasx_giu3':
            stato = self._applica_riservasx_giu3(stato, mossa)
        elif tipo == 'riservasx_giu4':
            stato = self._applica_riservasx_giu4(stato, mossa)
        elif tipo == 'riservadx_su1':
            stato = self._applica_riservadx_su1(stato, mossa)
        elif tipo == 'riservadx_su2':
            stato = self._applica_riservadx_su2(stato, mossa)
        elif tipo == 'riservadx_su3':
            stato = self._applica_riservadx_su3(stato, mossa)
        elif tipo == 'riservadx_su4':
            stato = self._applica_riservadx_su4(stato, mossa)
        elif tipo == 'riservadx_giu1':
            stato = self._applica_riservadx_giu1(stato, mossa)
        elif tipo == 'riservadx_giu2':
            stato = self._applica_riservadx_giu2(stato, mossa)
        elif tipo == 'riservadx_giu3':
            stato = self._applica_riservadx_giu3(stato, mossa)
        elif tipo == 'riservadx_giu4':
            stato = self._applica_riservadx_giu4(stato, mossa)
        elif tipo == 'tavolo_su1':
            stato = self._applica_tavolo_su1(stato, mossa)
        elif tipo == 'tavolo_su2':
            stato = self._applica_tavolo_su2(stato, mossa)
        elif tipo == 'tavolo_su3':
            stato = self._applica_tavolo_su3(stato, mossa)
        elif tipo == 'tavolo_su4':
            stato = self._applica_tavolo_su4(stato, mossa)
        elif tipo == 'tavolo_giu1':
            stato = self._applica_tavolo_giu1(stato, mossa)
        elif tipo == 'tavolo_giu2':
            stato = self._applica_tavolo_giu2(stato, mossa)
        elif tipo == 'tavolo_giu3':
            stato = self._applica_tavolo_giu3(stato, mossa)
        elif tipo == 'tavolo_giu4':
            stato = self._applica_tavolo_giu4(stato, mossa)
        elif tipo == 'pozzo_su1':
            stato = self._applica_pozzo_su1(stato, mossa)
        elif tipo == 'pozzo_su2':
            stato = self._applica_pozzo_su2(stato, mossa)
        elif tipo == 'pozzo_su3':
            stato = self._applica_pozzo_su3(stato, mossa)
        elif tipo == 'pozzo_su4':
            stato = self._applica_pozzo_su4(stato, mossa)
        elif tipo == 'pozzo_giu1':
            stato = self._applica_pozzo_giu1(stato, mossa)
        elif tipo == 'pozzo_giu2':
            stato = self._applica_pozzo_giu2(stato, mossa)
        elif tipo == 'pozzo_giu3':
            stato = self._applica_pozzo_giu3(stato, mossa)
        elif tipo == 'pozzo_giu4':
            stato = self._applica_pozzo_giu4(stato, mossa)
        elif tipo == 'su1_su2':
            stato = self._applica_su1_su2(stato, mossa)
        elif tipo == 'su1_su3':
            stato = self._applica_su1_su3(stato, mossa)
        elif tipo == 'su1_su4':
            stato = self._applica_su1_su4(stato, mossa)
        elif tipo == 'su1_giu1':
            stato = self._applica_su1_giu1(stato, mossa)
        elif tipo == 'su1_giu2':
            stato = self._applica_su1_giu2(stato, mossa)
        elif tipo == 'su1_giu3':
            stato = self._applica_su1_giu3(stato, mossa)
        elif tipo == 'su1_giu4':
            stato = self._applica_su1_giu4(stato, mossa)
        elif tipo == 'su2_su1':
            stato = self._applica_su2_su1(stato, mossa)
        elif tipo == 'su2_su3':
            stato = self._applica_su2_su3(stato, mossa)
        elif tipo == 'su2_su4':
            stato = self._applica_su2_su4(stato, mossa)
        elif tipo == 'su2_giu1':
            stato = self._applica_su2_giu1(stato, mossa)
        elif tipo == 'su2_giu2':
            stato = self._applica_su2_giu2(stato, mossa)
        elif tipo == 'su2_giu3':
            stato = self._applica_su2_giu3(stato, mossa)
        elif tipo == 'su2_giu4':
            stato = self._applica_su2_giu4(stato, mossa)
        elif tipo == 'su3_su1':
            stato = self._applica_su3_su1(stato, mossa)
        elif tipo == 'su3_su2':
            stato = self._applica_su3_su2(stato, mossa)
        elif tipo == 'su3_su4':
            stato = self._applica_su3_su4(stato, mossa)
        elif tipo == 'su3_giu1':
            stato = self._applica_su3_giu1(stato, mossa)
        elif tipo == 'su3_giu2':
            stato = self._applica_su3_giu2(stato, mossa)
        elif tipo == 'su3_giu3':
            stato = self._applica_su3_giu3(stato, mossa)
        elif tipo == 'su3_giu4':
            stato = self._applica_su3_giu4(stato, mossa)
        elif tipo == 'su4_su1':
            stato = self._applica_su4_su1(stato, mossa)
        elif tipo == 'su4_su2':
            stato = self._applica_su4_su2(stato, mossa)
        elif tipo == 'su4_su3':
            stato = self._applica_su4_su3(stato, mossa)
        elif tipo == 'su4_giu1':
            stato = self._applica_su4_giu1(stato, mossa)
        elif tipo == 'su4_giu2':
            stato = self._applica_su4_giu2(stato, mossa)
        elif tipo == 'su4_giu3':
            stato = self._applica_su4_giu3(stato, mossa)
        elif tipo == 'su4_giu4':
            stato = self._applica_su4_giu4(stato, mossa)
        elif tipo == 'giu1_su1':
            stato = self._applica_giu1_su1(stato, mossa)
        elif tipo == 'giu1_su2':
            stato = self._applica_giu1_su2(stato, mossa)
        elif tipo == 'giu1_su3':
            stato = self._applica_giu1_su3(stato, mossa)
        elif tipo == 'giu1_su4':
            stato = self._applica_giu1_su4(stato, mossa)
        elif tipo == 'giu1_giu2':
            stato = self._applica_giu1_giu2(stato, mossa)
        elif tipo == 'giu1_giu3':
            stato = self._applica_giu1_giu3(stato, mossa)
        elif tipo == 'giu1_giu4':
            stato = self._applica_giu1_giu4(stato, mossa)
        elif tipo == 'giu2_su1':
            stato = self._applica_giu2_su1(stato, mossa)
        elif tipo == 'giu2_su2':
            stato = self._applica_giu2_su2(stato, mossa)
        elif tipo == 'giu2_su3':
            stato = self._applica_giu2_su3(stato, mossa)
        elif tipo == 'giu2_su4':
            stato = self._applica_giu2_su4(stato, mossa)
        elif tipo == 'giu2_giu1':
            stato = self._applica_giu2_giu1(stato, mossa)
        elif tipo == 'giu2_giu3':
            stato = self._applica_giu2_giu3(stato, mossa)
        elif tipo == 'giu2_giu4':
            stato = self._applica_giu2_giu4(stato, mossa)
        elif tipo == 'giu3_su1':
            stato = self._applica_giu3_su1(stato, mossa)
        elif tipo == 'giu3_su2':
            stato = self._applica_giu3_su2(stato, mossa)
        elif tipo == 'giu3_su3':
            stato = self._applica_giu3_su3(stato, mossa)
        elif tipo == 'giu3_su4':
            stato = self._applica_giu3_su4(stato, mossa)
        elif tipo == 'giu3_giu1':
            stato = self._applica_giu3_giu1(stato, mossa)
        elif tipo == 'giu3_giu2':
            stato = self._applica_giu3_giu2(stato, mossa)
        elif tipo == 'giu3_giu4':
            stato = self._applica_giu3_giu4(stato, mossa)
        elif tipo == 'giu4_su1':
            stato = self._applica_giu4_su1(stato, mossa)
        elif tipo == 'giu4_su2':
            stato = self._applica_giu4_su2(stato, mossa)
        elif tipo == 'giu4_su3':
            stato = self._applica_giu4_su3(stato, mossa)
        elif tipo == 'giu4_su4':
            stato = self._applica_giu4_su4(stato, mossa)
        elif tipo == 'giu4_giu1':
            stato = self._applica_giu4_giu1(stato, mossa)
        elif tipo == 'giu4_giu2':
            stato = self._applica_giu4_giu2(stato, mossa)
        elif tipo == 'giu4_giu3':
            stato = self._applica_giu4_giu3(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'su1': {_s: list(_p) for _s, _p in self.su1.items()},
            'su2': {_s: list(_p) for _s, _p in self.su2.items()},
            'su3': {_s: list(_p) for _s, _p in self.su3.items()},
            'su4': {_s: list(_p) for _s, _p in self.su4.items()},
            'giu1': {_s: list(_p) for _s, _p in self.giu1.items()},
            'giu2': {_s: list(_p) for _s, _p in self.giu2.items()},
            'giu3': {_s: list(_p) for _s, _p in self.giu3.items()},
            'giu4': {_s: list(_p) for _s, _p in self.giu4.items()},
            'riserva_sx': list(self.riserva_sx),
            'riserva_dx': list(self.riserva_dx),
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'tavolo': [list(_p) for _p in self.tavolo],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.su1 = {_s: list(_p) for _s, _p in salvato['su1'].items()}
        self.su2 = {_s: list(_p) for _s, _p in salvato['su2'].items()}
        self.su3 = {_s: list(_p) for _s, _p in salvato['su3'].items()}
        self.su4 = {_s: list(_p) for _s, _p in salvato['su4'].items()}
        self.giu1 = {_s: list(_p) for _s, _p in salvato['giu1'].items()}
        self.giu2 = {_s: list(_p) for _s, _p in salvato['giu2'].items()}
        self.giu3 = {_s: list(_p) for _s, _p in salvato['giu3'].items()}
        self.giu4 = {_s: list(_p) for _s, _p in salvato['giu4'].items()}
        self.riserva_sx = list(salvato['riserva_sx'])
        self.riserva_dx = list(salvato['riserva_dx'])
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.tavolo = [list(_p) for _p in salvato['tavolo']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.su1.values()), tuple(tuple(_p) for _p in self.su2.values()), tuple(tuple(_p) for _p in self.su3.values()), tuple(tuple(_p) for _p in self.su4.values()), tuple(tuple(_p) for _p in self.giu1.values()), tuple(tuple(_p) for _p in self.giu2.values()), tuple(tuple(_p) for _p in self.giu3.values()), tuple(tuple(_p) for _p in self.giu4.values()), tuple(self.riserva_sx), tuple(self.riserva_dx), tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.tavolo)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.su1.values()) + sum(len(p) for p in self.su2.values()) + sum(len(p) for p in self.su3.values()) + sum(len(p) for p in self.su4.values()) + sum(len(p) for p in self.giu1.values()) + sum(len(p) for p in self.giu2.values()) + sum(len(p) for p in self.giu3.values()) + sum(len(p) for p in self.giu4.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() <= 0) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato()

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return len(self.tallone)

    def _valuta(self, profondita: int, viste: set, memo: dict) -> int:
        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""
        chiave = (self._chiave_posizione(), profondita)
        if chiave in memo:
            return memo[chiave]
        migliore = self._punteggio()
        if profondita > 0 and self._risultato() > 0:
            salvato = self._salva()
            for mossa in self._mosse_da_stato(None):
                self._applica_mossa(None, mossa)
                k = self._chiave_posizione()
                if k not in viste:
                    viste.add(k)
                    migliore = max(migliore, self._valuta(profondita - 1, viste, memo))
                    viste.discard(k)
                self._ripristina(salvato)
        memo[chiave] = migliore
        return migliore

    def _piu_vicina(self, mosse: list, valore: int, viste: set, memo: dict):
        """Tra mosse che valgono `valore`, quella che lo raggiunge in meno mosse
        (a parità la prima). Senza, un miglioramento che resta a portata qualunque
        cosa si faccia viene rimandato per sempre: vince sempre la prima mossa."""
        salvato = self._salva()
        scelta, distanza = mosse[0], None
        for mossa in mosse:
            self._applica_mossa(None, mossa)
            chiave = self._chiave_posizione()
            viste.add(chiave)
            d = next((d for d in range(self.LOOKAHEAD)
                      if self._valuta(d, viste, memo) >= valore), self.LOOKAHEAD)
            viste.discard(chiave)
            self._ripristina(salvato)
            if distanza is None or d < distanza:
                scelta, distanza = mossa, d
        return scelta

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP
        memo = {}  # valutazioni del look-ahead, valide per tutta la partita
        record, stallo = self._punteggio(), 0  # miglior punteggio e mosse senza migliorarlo

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if self._carte_rimaste() <= 0:  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta con look-ahead: per ogni mossa che porta a una posizione
            # mai vista, il miglior punteggio raggiungibile in LOOKAHEAD mosse.
            # A parità vince la prima nell'ordine delle regole. Se nessuna
            # mossa porta a una posizione nuova la partita è bloccata.
            # Da PESCA_DOPO mosse senza un nuovo record: se una mossa supera il
            # record ci si va per la strada più corta; se si è fermi si pesca dal
            # tallone (se si può) invece di spostare carte a vuoto.
            # Dopo STALLO mosse senza record la partita è bloccata.
            scelta, valore, pesca = None, None, None
            pari = []  # le mosse che valgono quanto la migliore
            attuale, tallone = self._punteggio(), self._carte_tallone()
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    if pesca is None and self._carte_tallone() != tallone:
                        pesca = mossa
                    viste.add(chiave)
                    v = self._valuta(self.LOOKAHEAD - 1, viste, memo)
                    viste.discard(chiave)
                    if valore is None or v > valore:
                        scelta, valore, pari = mossa, v, []
                    if v == valore:
                        pari.append(mossa)
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
            # fermo: nessuna mossa migliora la posizione o, dopo GIRO_A_VUOTO mosse,
            # nessuna supera il record (si gira tra posizioni che non portano avanti)
            fermo = stallo >= self.PESCA_DOPO and (valore <= attuale or
                                                   (stallo >= self.GIRO_A_VUOTO and valore <= record))
            if stallo >= self.PESCA_DOPO and valore > record and len(pari) > 1:
                scelta = self._piu_vicina(pari, valore, viste, memo)
            if fermo and pesca is not None:
                scelta = pesca
            stato = self._applica_mossa(stato, scelta)
            viste.add(self._chiave_posizione())
            if self._punteggio() > record:
                record, stallo = self._punteggio(), 0
            else:
                stallo += 1
                if stallo >= self.STALLO:
                    break  # si gira a vuoto: partita bloccata
            emit(str(scelta))

        # Esito: anche con STOP la partita vale per il suo risultato,
        # ma non risulta mai vinta se non è finita.
        rimaste = self._risultato()
        if interrotta and rimaste == 0:
            rimaste = 1  # fermata prima della fine: non è una vittoria
        emit('VITTORIA!' if rimaste == 0 else f'Perso: {rimaste} carte rimaste')
        return GameResult(rimaste == 0, rimaste)


# ---------------------------------------------------------------------------
# Interfaccia GUI - firma STANDARD
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
    params,
    callback_partita=None, callback_stat=None,
    callback_progresso=None, callback_distribuzione=None,
    callback_mazzo_vinto=None, callback_fine=None,
    stop_flag=None,
):
    valori = VALORI52
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=AcesAndKingsWiz, semi=SEMI_USATI, valori=valori)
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
    """Builder layout per S_Aces_and_Kings_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 356, 332
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.11), max(_sc, 0.62)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── su1 (basi_seme) ──
    _su1_x0 = margin_x + int((12 - BB_X) * _sx)
    _su1_y0 = margin_y + int((12 - BB_Y) * _sy)
    _su1_w, _su1_h = int(40 * _sc), int(78 * _sc)
    _su1_dx, _su1_dy = max(_su1_w // 4, CARD_W + 4), 0
    _su1_nc, _su1_dr = 4, 0   # una sola fila
    su1_raw = data.get("su1", {})
    _semi_ord_su1 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_su1):
        _p = su1_raw.get(_s, []) if isinstance(su1_raw, dict) \
            else (su1_raw[_i] if _i < len(su1_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _su1_x0 + (_i % _su1_nc) * _su1_dx,
            "y":          _su1_y0 + (_i // _su1_nc) * _su1_dr + _i * _su1_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── su2 (basi_seme) ──
    _su2_x0 = margin_x + int((44 - BB_X) * _sx)
    _su2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _su2_w, _su2_h = int(40 * _sc), int(78 * _sc)
    _su2_dx, _su2_dy = max(_su2_w // 4, CARD_W + 4), 0
    _su2_nc, _su2_dr = 4, 0   # una sola fila
    su2_raw = data.get("su2", {})
    _semi_ord_su2 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_su2):
        _p = su2_raw.get(_s, []) if isinstance(su2_raw, dict) \
            else (su2_raw[_i] if _i < len(su2_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _su2_x0 + (_i % _su2_nc) * _su2_dx,
            "y":          _su2_y0 + (_i // _su2_nc) * _su2_dr + _i * _su2_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── su3 (basi_seme) ──
    _su3_x0 = margin_x + int((77 - BB_X) * _sx)
    _su3_y0 = margin_y + int((12 - BB_Y) * _sy)
    _su3_w, _su3_h = int(40 * _sc), int(78 * _sc)
    _su3_dx, _su3_dy = max(_su3_w // 4, CARD_W + 4), 0
    _su3_nc, _su3_dr = 4, 0   # una sola fila
    su3_raw = data.get("su3", {})
    _semi_ord_su3 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_su3):
        _p = su3_raw.get(_s, []) if isinstance(su3_raw, dict) \
            else (su3_raw[_i] if _i < len(su3_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _su3_x0 + (_i % _su3_nc) * _su3_dx,
            "y":          _su3_y0 + (_i // _su3_nc) * _su3_dr + _i * _su3_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── su4 (basi_seme) ──
    _su4_x0 = margin_x + int((109 - BB_X) * _sx)
    _su4_y0 = margin_y + int((12 - BB_Y) * _sy)
    _su4_w, _su4_h = int(40 * _sc), int(78 * _sc)
    _su4_dx, _su4_dy = max(_su4_w // 4, CARD_W + 4), 0
    _su4_nc, _su4_dr = 4, 0   # una sola fila
    su4_raw = data.get("su4", {})
    _semi_ord_su4 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_su4):
        _p = su4_raw.get(_s, []) if isinstance(su4_raw, dict) \
            else (su4_raw[_i] if _i < len(su4_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _su4_x0 + (_i % _su4_nc) * _su4_dx,
            "y":          _su4_y0 + (_i // _su4_nc) * _su4_dr + _i * _su4_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── giu1 (basi_seme) ──
    _giu1_x0 = margin_x + int((180 - BB_X) * _sx)
    _giu1_y0 = margin_y + int((12 - BB_Y) * _sy)
    _giu1_w, _giu1_h = int(40 * _sc), int(78 * _sc)
    _giu1_dx, _giu1_dy = max(_giu1_w // 4, CARD_W + 4), 0
    _giu1_nc, _giu1_dr = 4, 0   # una sola fila
    giu1_raw = data.get("giu1", {})
    _semi_ord_giu1 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_giu1):
        _p = giu1_raw.get(_s, []) if isinstance(giu1_raw, dict) \
            else (giu1_raw[_i] if _i < len(giu1_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _giu1_x0 + (_i % _giu1_nc) * _giu1_dx,
            "y":          _giu1_y0 + (_i // _giu1_nc) * _giu1_dr + _i * _giu1_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── giu2 (basi_seme) ──
    _giu2_x0 = margin_x + int((213 - BB_X) * _sx)
    _giu2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _giu2_w, _giu2_h = int(40 * _sc), int(78 * _sc)
    _giu2_dx, _giu2_dy = max(_giu2_w // 4, CARD_W + 4), 0
    _giu2_nc, _giu2_dr = 4, 0   # una sola fila
    giu2_raw = data.get("giu2", {})
    _semi_ord_giu2 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_giu2):
        _p = giu2_raw.get(_s, []) if isinstance(giu2_raw, dict) \
            else (giu2_raw[_i] if _i < len(giu2_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _giu2_x0 + (_i % _giu2_nc) * _giu2_dx,
            "y":          _giu2_y0 + (_i // _giu2_nc) * _giu2_dr + _i * _giu2_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── giu3 (basi_seme) ──
    _giu3_x0 = margin_x + int((245 - BB_X) * _sx)
    _giu3_y0 = margin_y + int((12 - BB_Y) * _sy)
    _giu3_w, _giu3_h = int(40 * _sc), int(78 * _sc)
    _giu3_dx, _giu3_dy = max(_giu3_w // 4, CARD_W + 4), 0
    _giu3_nc, _giu3_dr = 4, 0   # una sola fila
    giu3_raw = data.get("giu3", {})
    _semi_ord_giu3 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_giu3):
        _p = giu3_raw.get(_s, []) if isinstance(giu3_raw, dict) \
            else (giu3_raw[_i] if _i < len(giu3_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _giu3_x0 + (_i % _giu3_nc) * _giu3_dx,
            "y":          _giu3_y0 + (_i // _giu3_nc) * _giu3_dr + _i * _giu3_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── giu4 (basi_seme) ──
    _giu4_x0 = margin_x + int((278 - BB_X) * _sx)
    _giu4_y0 = margin_y + int((12 - BB_Y) * _sy)
    _giu4_w, _giu4_h = int(40 * _sc), int(78 * _sc)
    _giu4_dx, _giu4_dy = max(_giu4_w // 4, CARD_W + 4), 0
    _giu4_nc, _giu4_dr = 4, 0   # una sola fila
    giu4_raw = data.get("giu4", {})
    _semi_ord_giu4 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_giu4):
        _p = giu4_raw.get(_s, []) if isinstance(giu4_raw, dict) \
            else (giu4_raw[_i] if _i < len(giu4_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _giu4_x0 + (_i % _giu4_nc) * _giu4_dx,
            "y":          _giu4_y0 + (_i // _giu4_nc) * _giu4_dr + _i * _giu4_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── riserva_sx (pila) ──
    _riserva_sx_x0 = margin_x + int((100 - BB_X) * _sx)
    _riserva_sx_y0 = margin_y + int((129 - BB_Y) * _sy)
    _riserva_sx_w, _riserva_sx_h = int(40 * _sc), int(78 * _sc)
    _riserva_sx_dx, _riserva_sx_dy = max(_riserva_sx_w // 5, CARD_W + 4), 0
    _riserva_sx_nc, _riserva_sx_dr = 5, 0   # una sola fila
    riserva_sx_raw = data.get("riserva_sx", [])
    _riserva_sx_lst = riserva_sx_raw if isinstance(riserva_sx_raw, list) else []
    _riserva_sx_top = _riserva_sx_lst[-1] if _riserva_sx_lst else None
    nodi.append({
        "carta":      _riserva_sx_top,
        "x":          _riserva_sx_x0,
        "y":          _riserva_sx_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _riserva_sx_top is None,
        "depth":      len(_riserva_sx_lst),
        "carte":      len(_riserva_sx_lst),   # numero di carte (opzione del tavolo)
    })

    # ── riserva_dx (pila) ──
    _riserva_dx_x0 = margin_x + int((208 - BB_X) * _sx)
    _riserva_dx_y0 = margin_y + int((128 - BB_Y) * _sy)
    _riserva_dx_w, _riserva_dx_h = int(40 * _sc), int(80 * _sc)
    _riserva_dx_dx, _riserva_dx_dy = max(_riserva_dx_w // 5, CARD_W + 4), 0
    _riserva_dx_nc, _riserva_dx_dr = 5, 0   # una sola fila
    riserva_dx_raw = data.get("riserva_dx", [])
    _riserva_dx_lst = riserva_dx_raw if isinstance(riserva_dx_raw, list) else []
    _riserva_dx_top = _riserva_dx_lst[-1] if _riserva_dx_lst else None
    nodi.append({
        "carta":      _riserva_dx_top,
        "x":          _riserva_dx_x0,
        "y":          _riserva_dx_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _riserva_dx_top is None,
        "depth":      len(_riserva_dx_lst),
        "carte":      len(_riserva_dx_lst),   # numero di carte (opzione del tavolo)
    })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((261 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0
    _tallone_nc, _tallone_dr = 5, 0   # una sola fila
    tallone_raw = data.get("tallone", [])
    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []
    _tallone_top = _tallone_lst[-1] if _tallone_lst else None
    nodi.append({
        "carta":      "##" if _tallone_lst else None,
        "x":          _tallone_x0,
        "y":          _tallone_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _tallone_top is None,
        "depth":      len(_tallone_lst),
        "carte":      len(_tallone_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((261 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(78 * _sc)
    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0
    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila
    pozzo_raw = data.get("pozzo", [])
    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []
    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None
    nodi.append({
        "carta":      _pozzo_top,
        "x":          _pozzo_x0,
        "y":          _pozzo_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pozzo_top is None,
        "depth":      len(_pozzo_lst),
        "carte":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)
    })

    # ── tavolo (griglia) ──
    _tavolo_x0 = margin_x + int((224 - BB_X) * _sx)
    _tavolo_y0 = margin_y + int((264 - BB_Y) * _sy)
    _tavolo_w, _tavolo_h = int(144 * _sc), int(80 * _sc)
    _tavolo_dx, _tavolo_dy = max(_tavolo_w // 4, CARD_W + 4), 0
    _tavolo_nc, _tavolo_dr = 4, 0   # una sola fila
    tavolo_raw = data.get("tavolo", [])
    _tavolo_lst = tavolo_raw if isinstance(tavolo_raw, list) else []
    for _ci in range(4):
        _col = _tavolo_lst[_ci] if _ci < len(_tavolo_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _tavolo_x0 + (_ci % _tavolo_nc) * _tavolo_dx,
            "y":          _tavolo_y0 + (_ci // _tavolo_nc) * _tavolo_dr + _ci * _tavolo_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((136 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((296 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = data.get("rimaste_detto") or (rimaste_raw if isinstance(rimaste_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte rimaste",
        "valore":     _rimaste_v,
        "x":          _rimaste_x0,
        "y":          _rimaste_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le basi partono vuote e accolgono Assi (crescenti) e Re (decrescenti) quando diventano disponibili: la pagina dice che «iniziano» con un Asso o un Re, ma non che vengano tolti dal mazzo alla distribuzione.", "Poiché nessuna regola dipende dal seme, il mazzo è simulato con 8 serie di cuori, e ognuna delle 8 basi è una zona «basi_seme» con una sola pila.", "La carta in cima al pozzo si può giocare sulle basi (regola classica; la pagina nomina il pozzo ma non lo dice).", "Dal tallone si gira una carta alla volta e il pozzo non si ribalta: la pagina dice solo che a tallone vuoto la partita è finita.", "A tallone vuoto si possono ancora giocare le carte disponibili di pozzo, riserve e tavolo: la partita finisce quando non restano mosse.", "I posti vuoti del tavolo si riempiono subito dal tallone; a tallone finito restano vuoti.", "Una carta si trasferisce da una base solo su un'altra base non vuota, crescente o decrescente; spostare un Asso o un Re su una base vuota non cambierebbe nulla.", "Le due riserve sono mostrate come pile di cui si gioca solo la carta in cima; la pagina non dice se le carte sotto siano visibili."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 4 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 74 carte coperte.\n- Altre zone: due riserve da 13 carte; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle dei 4 posti, la cima delle due riserve, del pozzo e delle basi.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re e 4 dal Re all'Asso, di qualsiasi seme.\n- Spostamenti: la cima di una base può passare su un'altra base non vuota.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i 4 posti si riempiono subito dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 4 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 74 carte coperte.\n- Altre zone: due riserve da 13 carte; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle dei 4 posti, la cima delle due riserve, del pozzo e delle basi.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re e 4 dal Re all'Asso, di qualsiasi seme.\n- Spostamenti: la cima di una base può passare su un'altra base non vuota.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i 4 posti si riempiono subito dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Aces_and_Kings", "regole_non_esprimibili": [], "titolo": "Aces and Kings", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Dal tallone si gira una carta alla volta e il pozzo non si ribalta: la pagina dice solo che a tallone vuoto la partita è finita.", "modifiche": [["m", "pesca", {"effetto": "ricicla_tallone"}]], "frasi": [["Dal tallone si gira una carta alla volta e il pozzo non si ribalta: la pagina dice solo che a tallone vuoto la partita è finita.", "Risposta «No»: il pozzo si ribalta una volta."]]}, {"assunzione": "I posti vuoti del tavolo si riempiono subito dal tallone; a tallone finito restano vuoti.", "modifiche": [["m", "riempi_tavolo", {"effetto": "nessuno"}]], "frasi": [["I posti vuoti del tavolo si riempiono subito dal tallone; a tallone finito restano vuoti.", "Risposta «No»: riempire i posti vuoti è facoltativo."]]}, {"assunzione": "Una carta si trasferisce da una base solo su un'altra base non vuota, crescente o decrescente; spostare un Asso o un Re su una base vuota non cambierebbe nulla.", "modifiche": [["-m", "su1_su2"], ["-m", "su1_su3"], ["-m", "su1_su4"], ["-m", "su1_giu1"], ["-m", "su1_giu2"], ["-m", "su1_giu3"], ["-m", "su1_giu4"], ["-m", "su2_su1"], ["-m", "su2_su3"], ["-m", "su2_su4"], ["-m", "su2_giu1"], ["-m", "su2_giu2"], ["-m", "su2_giu3"], ["-m", "su2_giu4"], ["-m", "su3_su1"], ["-m", "su3_su2"], ["-m", "su3_su4"], ["-m", "su3_giu1"], ["-m", "su3_giu2"], ["-m", "su3_giu3"], ["-m", "su3_giu4"], ["-m", "su4_su1"], ["-m", "su4_su2"], ["-m", "su4_su3"], ["-m", "su4_giu1"], ["-m", "su4_giu2"], ["-m", "su4_giu3"], ["-m", "su4_giu4"], ["-m", "giu1_su1"], ["-m", "giu1_su2"], ["-m", "giu1_su3"], ["-m", "giu1_su4"], ["-m", "giu1_giu2"], ["-m", "giu1_giu3"], ["-m", "giu1_giu4"], ["-m", "giu2_su1"], ["-m", "giu2_su2"], ["-m", "giu2_su3"], ["-m", "giu2_su4"], ["-m", "giu2_giu1"], ["-m", "giu2_giu3"], ["-m", "giu2_giu4"], ["-m", "giu3_su1"], ["-m", "giu3_su2"], ["-m", "giu3_su3"], ["-m", "giu3_su4"], ["-m", "giu3_giu1"], ["-m", "giu3_giu2"], ["-m", "giu3_giu4"], ["-m", "giu4_su1"], ["-m", "giu4_su2"], ["-m", "giu4_su3"], ["-m", "giu4_su4"], ["-m", "giu4_giu1"], ["-m", "giu4_giu2"], ["-m", "giu4_giu3"]], "frasi": [["Una carta si trasferisce da una base solo su un'altra base non vuota, crescente o decrescente; spostare un Asso o un Re su una base vuota non cambierebbe nulla.", "Risposta «No»: le carte delle basi non passano su altre basi."]]}, {"assunzione": "La carta in cima al pozzo si può giocare sulle basi (regola classica; la pagina nomina il pozzo ma non lo dice).", "modifiche": [["-m", "pozzo_su1"], ["-m", "pozzo_su2"], ["-m", "pozzo_su3"], ["-m", "pozzo_su4"], ["-m", "pozzo_giu1"], ["-m", "pozzo_giu2"], ["-m", "pozzo_giu3"], ["-m", "pozzo_giu4"]], "frasi": [["La carta in cima al pozzo si può giocare sulle basi (regola classica; la pagina nomina il pozzo ma non lo dice).", "Risposta «No»: la cima del pozzo non va sulle basi."]]}], "note": ["Poiché nessuna regola dipende dal seme, il mazzo è simulato con 8 serie di cuori, e ognuna delle 8 basi è una zona «basi_seme» con una sola pila."]}, "builder_originale": {"codice": "def build_s_aces_and_kings_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Aces_and_Kings_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 327\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.11), max(_sc, 0.62)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── su1 (basi_seme) ──\n    _su1_x0 = margin_x + int((12 - BB_X) * _sx)\n    _su1_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _su1_w, _su1_h = int(40 * _sc), int(78 * _sc)\n    _su1_dx, _su1_dy = max(_su1_w // 4, CARD_W + 4), 0\n    _su1_nc, _su1_dr = 4, 0   # una sola fila\n    su1_raw = data.get(\"su1\", {})\n    _semi_ord_su1 = list(su1_raw) if isinstance(su1_raw, dict) and su1_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_su1):\n        _p = su1_raw.get(_s, []) if isinstance(su1_raw, dict) \\\n            else (su1_raw[_i] if _i < len(su1_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _su1_x0 + (_i % _su1_nc) * _su1_dx,\n            \"y\":          _su1_y0 + (_i // _su1_nc) * _su1_dr + _i * _su1_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── su2 (basi_seme) ──\n    _su2_x0 = margin_x + int((44 - BB_X) * _sx)\n    _su2_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _su2_w, _su2_h = int(40 * _sc), int(78 * _sc)\n    _su2_dx, _su2_dy = max(_su2_w // 4, CARD_W + 4), 0\n    _su2_nc, _su2_dr = 4, 0   # una sola fila\n    su2_raw = data.get(\"su2\", {})\n    _semi_ord_su2 = list(su2_raw) if isinstance(su2_raw, dict) and su2_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_su2):\n        _p = su2_raw.get(_s, []) if isinstance(su2_raw, dict) \\\n            else (su2_raw[_i] if _i < len(su2_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _su2_x0 + (_i % _su2_nc) * _su2_dx,\n            \"y\":          _su2_y0 + (_i // _su2_nc) * _su2_dr + _i * _su2_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── su3 (basi_seme) ──\n    _su3_x0 = margin_x + int((77 - BB_X) * _sx)\n    _su3_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _su3_w, _su3_h = int(40 * _sc), int(78 * _sc)\n    _su3_dx, _su3_dy = max(_su3_w // 4, CARD_W + 4), 0\n    _su3_nc, _su3_dr = 4, 0   # una sola fila\n    su3_raw = data.get(\"su3\", {})\n    _semi_ord_su3 = list(su3_raw) if isinstance(su3_raw, dict) and su3_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_su3):\n        _p = su3_raw.get(_s, []) if isinstance(su3_raw, dict) \\\n            else (su3_raw[_i] if _i < len(su3_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _su3_x0 + (_i % _su3_nc) * _su3_dx,\n            \"y\":          _su3_y0 + (_i // _su3_nc) * _su3_dr + _i * _su3_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── su4 (basi_seme) ──\n    _su4_x0 = margin_x + int((109 - BB_X) * _sx)\n    _su4_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _su4_w, _su4_h = int(40 * _sc), int(78 * _sc)\n    _su4_dx, _su4_dy = max(_su4_w // 4, CARD_W + 4), 0\n    _su4_nc, _su4_dr = 4, 0   # una sola fila\n    su4_raw = data.get(\"su4\", {})\n    _semi_ord_su4 = list(su4_raw) if isinstance(su4_raw, dict) and su4_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_su4):\n        _p = su4_raw.get(_s, []) if isinstance(su4_raw, dict) \\\n            else (su4_raw[_i] if _i < len(su4_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _su4_x0 + (_i % _su4_nc) * _su4_dx,\n            \"y\":          _su4_y0 + (_i // _su4_nc) * _su4_dr + _i * _su4_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── giu1 (basi_seme) ──\n    _giu1_x0 = margin_x + int((180 - BB_X) * _sx)\n    _giu1_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _giu1_w, _giu1_h = int(40 * _sc), int(78 * _sc)\n    _giu1_dx, _giu1_dy = max(_giu1_w // 4, CARD_W + 4), 0\n    _giu1_nc, _giu1_dr = 4, 0   # una sola fila\n    giu1_raw = data.get(\"giu1\", {})\n    _semi_ord_giu1 = list(giu1_raw) if isinstance(giu1_raw, dict) and giu1_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_giu1):\n        _p = giu1_raw.get(_s, []) if isinstance(giu1_raw, dict) \\\n            else (giu1_raw[_i] if _i < len(giu1_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _giu1_x0 + (_i % _giu1_nc) * _giu1_dx,\n            \"y\":          _giu1_y0 + (_i // _giu1_nc) * _giu1_dr + _i * _giu1_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── giu2 (basi_seme) ──\n    _giu2_x0 = margin_x + int((213 - BB_X) * _sx)\n    _giu2_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _giu2_w, _giu2_h = int(40 * _sc), int(78 * _sc)\n    _giu2_dx, _giu2_dy = max(_giu2_w // 4, CARD_W + 4), 0\n    _giu2_nc, _giu2_dr = 4, 0   # una sola fila\n    giu2_raw = data.get(\"giu2\", {})\n    _semi_ord_giu2 = list(giu2_raw) if isinstance(giu2_raw, dict) and giu2_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_giu2):\n        _p = giu2_raw.get(_s, []) if isinstance(giu2_raw, dict) \\\n            else (giu2_raw[_i] if _i < len(giu2_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _giu2_x0 + (_i % _giu2_nc) * _giu2_dx,\n            \"y\":          _giu2_y0 + (_i // _giu2_nc) * _giu2_dr + _i * _giu2_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── giu3 (basi_seme) ──\n    _giu3_x0 = margin_x + int((245 - BB_X) * _sx)\n    _giu3_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _giu3_w, _giu3_h = int(40 * _sc), int(78 * _sc)\n    _giu3_dx, _giu3_dy = max(_giu3_w // 4, CARD_W + 4), 0\n    _giu3_nc, _giu3_dr = 4, 0   # una sola fila\n    giu3_raw = data.get(\"giu3\", {})\n    _semi_ord_giu3 = list(giu3_raw) if isinstance(giu3_raw, dict) and giu3_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_giu3):\n        _p = giu3_raw.get(_s, []) if isinstance(giu3_raw, dict) \\\n            else (giu3_raw[_i] if _i < len(giu3_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _giu3_x0 + (_i % _giu3_nc) * _giu3_dx,\n            \"y\":          _giu3_y0 + (_i // _giu3_nc) * _giu3_dr + _i * _giu3_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── giu4 (basi_seme) ──\n    _giu4_x0 = margin_x + int((278 - BB_X) * _sx)\n    _giu4_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _giu4_w, _giu4_h = int(40 * _sc), int(78 * _sc)\n    _giu4_dx, _giu4_dy = max(_giu4_w // 4, CARD_W + 4), 0\n    _giu4_nc, _giu4_dr = 4, 0   # una sola fila\n    giu4_raw = data.get(\"giu4\", {})\n    _semi_ord_giu4 = list(giu4_raw) if isinstance(giu4_raw, dict) and giu4_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_giu4):\n        _p = giu4_raw.get(_s, []) if isinstance(giu4_raw, dict) \\\n            else (giu4_raw[_i] if _i < len(giu4_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _giu4_x0 + (_i % _giu4_nc) * _giu4_dx,\n            \"y\":          _giu4_y0 + (_i // _giu4_nc) * _giu4_dr + _i * _giu4_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── riserva_sx (pila) ──\n    _riserva_sx_x0 = margin_x + int((100 - BB_X) * _sx)\n    _riserva_sx_y0 = margin_y + int((129 - BB_Y) * _sy)\n    _riserva_sx_w, _riserva_sx_h = int(40 * _sc), int(78 * _sc)\n    _riserva_sx_dx, _riserva_sx_dy = max(_riserva_sx_w // 5, CARD_W + 4), 0\n    _riserva_sx_nc, _riserva_sx_dr = 5, 0   # una sola fila\n    riserva_sx_raw = data.get(\"riserva_sx\", [])\n    _riserva_sx_lst = riserva_sx_raw if isinstance(riserva_sx_raw, list) else []\n    _riserva_sx_top = _riserva_sx_lst[-1] if _riserva_sx_lst else None\n    nodi.append({\n        \"carta\":      _riserva_sx_top,\n        \"x\":          _riserva_sx_x0,\n        \"y\":          _riserva_sx_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _riserva_sx_top is None,\n        \"depth\":      len(_riserva_sx_lst),\n        \"carte\":      len(_riserva_sx_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── riserva_dx (pila) ──\n    _riserva_dx_x0 = margin_x + int((189 - BB_X) * _sx)\n    _riserva_dx_y0 = margin_y + int((129 - BB_Y) * _sy)\n    _riserva_dx_w, _riserva_dx_h = int(40 * _sc), int(78 * _sc)\n    _riserva_dx_dx, _riserva_dx_dy = max(_riserva_dx_w // 5, CARD_W + 4), 0\n    _riserva_dx_nc, _riserva_dx_dr = 5, 0   # una sola fila\n    riserva_dx_raw = data.get(\"riserva_dx\", [])\n    _riserva_dx_lst = riserva_dx_raw if isinstance(riserva_dx_raw, list) else []\n    _riserva_dx_top = _riserva_dx_lst[-1] if _riserva_dx_lst else None\n    nodi.append({\n        \"carta\":      _riserva_dx_top,\n        \"x\":          _riserva_dx_x0,\n        \"y\":          _riserva_dx_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _riserva_dx_top is None,\n        \"depth\":      len(_riserva_dx_lst),\n        \"carte\":      len(_riserva_dx_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((261 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((261 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(78 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── tavolo (griglia) ──\n    _tavolo_x0 = margin_x + int((165 - BB_X) * _sx)\n    _tavolo_y0 = margin_y + int((261 - BB_Y) * _sy)\n    _tavolo_w, _tavolo_h = int(142 * _sc), int(78 * _sc)\n    _tavolo_dx, _tavolo_dy = max(_tavolo_w // 4, CARD_W + 4), 0\n    _tavolo_nc, _tavolo_dr = 4, 0   # una sola fila\n    tavolo_raw = data.get(\"tavolo\", [])\n    _tavolo_lst = tavolo_raw if isinstance(tavolo_raw, list) else []\n    for _ci in range(4):\n        _col = _tavolo_lst[_ci] if _ci < len(_tavolo_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _tavolo_x0 + (_ci % _tavolo_nc) * _tavolo_dx,\n            \"y\":          _tavolo_y0 + (_ci // _tavolo_nc) * _tavolo_dr + _ci * _tavolo_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── rimaste (contatore) ──\n    _rimaste_x0 = margin_x + int((145 - BB_X) * _sx)\n    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)\n    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0\n    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila\n    rimaste_raw = data.get(\"rimaste\", [])\n    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0\n    nodi.append({\n        \"tipo\":       \"contatore\",\n        \"label\":      \"Carte rimaste\",\n        \"valore\":     _rimaste_v,\n        \"x\":          _rimaste_x0,\n        \"y\":          _rimaste_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n    })\n\n    return nodi", "nome": "build_s_aces_and_kings_wiz"}, "designer": [{"h": 78, "label": "Crescente 1", "nome": "su1", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Crescente 2", "nome": "su2", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 44, "y": 12}, {"h": 78, "label": "Crescente 3", "nome": "su3", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 77, "y": 12}, {"h": 78, "label": "Crescente 4", "nome": "su4", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 109, "y": 12}, {"h": 78, "label": "Decrescente 1", "nome": "giu1", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 180, "y": 12}, {"h": 78, "label": "Decrescente 2", "nome": "giu2", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 213, "y": 12}, {"h": 78, "label": "Decrescente 3", "nome": "giu3", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 245, "y": 12}, {"h": 78, "label": "Decrescente 4", "nome": "giu4", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 278, "y": 12}, {"h": 78, "label": "Riserva sinistra", "nome": "riserva_sx", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 100, "y": 129}, {"h": 80, "label": "Riserva destra", "nome": "riserva_dx", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 208, "y": 128}, {"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 261}, {"h": 78, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 261}, {"h": 80, "label": "Tavolo", "nome": "tavolo", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 144, "x": 224, "y": 264}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 136, "y": 296}], "distrib": [{"carte": 13, "coperte": "nessuna", "schema": "n_carte", "zona": "riserva_sx"}, {"carte": 13, "coperte": "nessuna", "schema": "n_carte", "zona": "riserva_dx"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tavolo"}, {"carte": 74, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 4 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 74 carte coperte.\n- Altre zone: due riserve da 13 carte; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle dei 4 posti, la cima delle due riserve, del pozzo e delle basi.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re e 4 dal Re all'Asso, di qualsiasi seme.\n- Spostamenti: la cima di una base può passare su un'altra base non vuota.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i 4 posti si riempiono subito dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 8, "nome": "S_Aces_and_Kings_wiz", "risultato": "carte_rimaste", "semi": "c", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_tavolo", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva_sx", "effetto": "nessuno", "nome": "riservasx_su1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva_sx", "effetto": "nessuno", "nome": "riservasx_su2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva_sx", "effetto": "nessuno", "nome": "riservasx_su3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva_sx", "effetto": "nessuno", "nome": "riservasx_su4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "riserva_sx", "effetto": "nessuno", "nome": "riservasx_giu1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "riserva_sx", "effetto": "nessuno", "nome": "riservasx_giu2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "riserva_sx", "effetto": "nessuno", "nome": "riservasx_giu3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "riserva_sx", "effetto": "nessuno", "nome": "riservasx_giu4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva_dx", "effetto": "nessuno", "nome": "riservadx_su1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva_dx", "effetto": "nessuno", "nome": "riservadx_su2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva_dx", "effetto": "nessuno", "nome": "riservadx_su3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva_dx", "effetto": "nessuno", "nome": "riservadx_su4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "riserva_dx", "effetto": "nessuno", "nome": "riservadx_giu1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "riserva_dx", "effetto": "nessuno", "nome": "riservadx_giu2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "riserva_dx", "effetto": "nessuno", "nome": "riservadx_giu3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "riserva_dx", "effetto": "nessuno", "nome": "riservadx_giu4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_su1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_su2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_su3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_su4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_giu1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_giu2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_giu3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_giu4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_giu1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_giu2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_giu3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_giu4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su1", "effetto": "nessuno", "nome": "su1_su2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su1", "effetto": "nessuno", "nome": "su1_su3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su1", "effetto": "nessuno", "nome": "su1_su4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su1", "effetto": "nessuno", "nome": "su1_giu1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su1", "effetto": "nessuno", "nome": "su1_giu2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su1", "effetto": "nessuno", "nome": "su1_giu3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su1", "effetto": "nessuno", "nome": "su1_giu4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su2", "effetto": "nessuno", "nome": "su2_su1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su2", "effetto": "nessuno", "nome": "su2_su3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su2", "effetto": "nessuno", "nome": "su2_su4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su2", "effetto": "nessuno", "nome": "su2_giu1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su2", "effetto": "nessuno", "nome": "su2_giu2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su2", "effetto": "nessuno", "nome": "su2_giu3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su2", "effetto": "nessuno", "nome": "su2_giu4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su3", "effetto": "nessuno", "nome": "su3_su1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su3", "effetto": "nessuno", "nome": "su3_su2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su3", "effetto": "nessuno", "nome": "su3_su4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su3", "effetto": "nessuno", "nome": "su3_giu1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su3", "effetto": "nessuno", "nome": "su3_giu2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su3", "effetto": "nessuno", "nome": "su3_giu3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su3", "effetto": "nessuno", "nome": "su3_giu4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su4", "effetto": "nessuno", "nome": "su4_su1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su4", "effetto": "nessuno", "nome": "su4_su2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su4", "effetto": "nessuno", "nome": "su4_su3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su4", "effetto": "nessuno", "nome": "su4_giu1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su4", "effetto": "nessuno", "nome": "su4_giu2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su4", "effetto": "nessuno", "nome": "su4_giu3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "su4", "effetto": "nessuno", "nome": "su4_giu4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu1", "effetto": "nessuno", "nome": "giu1_su1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu1", "effetto": "nessuno", "nome": "giu1_su2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu1", "effetto": "nessuno", "nome": "giu1_su3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu1", "effetto": "nessuno", "nome": "giu1_su4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu1", "effetto": "nessuno", "nome": "giu1_giu2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu1", "effetto": "nessuno", "nome": "giu1_giu3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu1", "effetto": "nessuno", "nome": "giu1_giu4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu2", "effetto": "nessuno", "nome": "giu2_su1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu2", "effetto": "nessuno", "nome": "giu2_su2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu2", "effetto": "nessuno", "nome": "giu2_su3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu2", "effetto": "nessuno", "nome": "giu2_su4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu2", "effetto": "nessuno", "nome": "giu2_giu1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu2", "effetto": "nessuno", "nome": "giu2_giu3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu2", "effetto": "nessuno", "nome": "giu2_giu4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu3", "effetto": "nessuno", "nome": "giu3_su1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu3", "effetto": "nessuno", "nome": "giu3_su2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu3", "effetto": "nessuno", "nome": "giu3_su3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu3", "effetto": "nessuno", "nome": "giu3_su4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu3", "effetto": "nessuno", "nome": "giu3_giu1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu3", "effetto": "nessuno", "nome": "giu3_giu2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu4", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu3", "effetto": "nessuno", "nome": "giu3_giu4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu4", "effetto": "nessuno", "nome": "giu4_su1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu4", "effetto": "nessuno", "nome": "giu4_su2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su3", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu4", "effetto": "nessuno", "nome": "giu4_su3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "su4", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu4", "effetto": "nessuno", "nome": "giu4_su4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu1", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu4", "effetto": "nessuno", "nome": "giu4_giu1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu2", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu4", "effetto": "nessuno", "nome": "giu4_giu2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "giu3", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "base_del_seme(zona)", "da_zona": "giu4", "effetto": "nessuno", "nome": "giu4_giu3", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Crescente 1", "nome": "su1", "tipo": "basi_seme"}, {"etichetta": "Crescente 2", "nome": "su2", "tipo": "basi_seme"}, {"etichetta": "Crescente 3", "nome": "su3", "tipo": "basi_seme"}, {"etichetta": "Crescente 4", "nome": "su4", "tipo": "basi_seme"}, {"etichetta": "Decrescente 1", "nome": "giu1", "tipo": "basi_seme"}, {"etichetta": "Decrescente 2", "nome": "giu2", "tipo": "basi_seme"}, {"etichetta": "Decrescente 3", "nome": "giu3", "tipo": "basi_seme"}, {"etichetta": "Decrescente 4", "nome": "giu4", "tipo": "basi_seme"}, {"etichetta": "Riserva sinistra", "nome": "riserva_sx", "tipo": "pila"}, {"etichetta": "Riserva destra", "nome": "riserva_dx", "tipo": "pila"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Tavolo", "n": 4, "nome": "tavolo", "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
