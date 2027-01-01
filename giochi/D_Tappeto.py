"""
giochi/S_Tappeto.py
===================

Solitario Tappeto: costruzione sulle basi per seme partendo dagli Assi.
"""

from typing import Callable, Optional

import itertools
import random
import time
from statistics import mean, stdev

from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, carta_str

#: Informazioni per la GUI
GIOCO_INFO = {
    "nome": "D_Tappeto",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: un rettangolo di 4 file da 5 carte (20 in tutto), il tappeto.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 28 carte coperte.\n"
        "- Altre zone: 4 basi con gli Assi; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle del tappeto e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sul tappeto non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito con la cima del pozzo o, se il pozzo è vuoto, dal tallone.\n"
        "- Uso del tallone: si gira una carta alla volta sul pozzo, solo quando non ci sono altre mosse.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: il tallone è finito e nessuna carta può andare sulle basi.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: una carta che può andare su una base ci va subito.\n"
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
    ],
    "output": (
    OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Tappeto 4x5 + basi (4 semi) + pozzo + tallone | vuoti mostrati come __")
        .build()
    ),
    "tableau_spec": {
        "layout": "griglia",
        "zone": [
            {
                "nome": "assi",
                "tipo": "basi_seme",
                "etichetta": "Assi"
            },
            {
                "nome": "tappeto",
                "tipo": "griglia",
                "righe": 4,
                "colonne": 5,
                "etichetta": "Tappeto"
            },
            {
                "nome": "tallone",
                "tipo": "pila",
                "etichetta": "Tallone"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "carte_su_assi",
                "tipo": "contatore",
                "etichetta": "Carte Su Assi"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Tappeto",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}

class Tappeto:

    PARTITA_TIPO = "Tappeto"

    def __init__(self, SEMI, VALORI, ok_mostra=False, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(VALORI, SEMI))


        self.SEMI = SEMI
        self.VALORI = VALORI
        self.ok_mostra = ok_mostra
        self._mazzo_orig = list(m)
        self.carta = ('','')

        # Estrazione Assi per le basi
        self.assi = {s: [] for s in SEMI}
        resto_mazzo = []
        for carta in m:
            if carta[0] == self.VALORI[0]:
                self.assi[carta[1]].append(carta)
            else:
                resto_mazzo.append(carta)

        if not mazzo_fisso:
            random.shuffle(resto_mazzo)
        self.tappeto = resto_mazzo[0:20]
        self.tallone = resto_mazzo[20:]
        self.pozzo = []
        self.carte_su_assi = self.conta_su_assi()
        self.tot_carte = len(m) #- 4

    def conta_su_assi(self):
        # Conta tutte le carte sulle basi, assi iniziali compresi.
        # La vittoria si ha quando questo valore è uguale a tot_carte.
        return sum(len(v) for v in self.assi.values())

    def impila_su_assi(self):
        ret = False
        csa = ""     # carte impilate sugli assi
        for i, carta in enumerate(self.tappeto):
            if carta == ('[', ']'):
                continue
            seme = carta[1]
            if self.assi[seme]:
                ultima_val_idx = self.VALORI.index(self.assi[seme][-1][0])
                corrente_val_idx = self.VALORI.index(carta[0])
                if corrente_val_idx == ultima_val_idx + 1:
                    self.assi[seme].append(carta)
                    csa += carta_str(carta)+' '
                    self.tappeto[i] = ('[', ']')
                    ret = True
        return ret, csa

    def pesca_una(self):
        # da tallone a pozzo
        ret = False
        if self.tallone:
            self.carta = self.tallone.pop(0)
            self.pozzo.insert(0, self.carta)
            ret = True
        return ret

    def riempi_tappeto(self):
        ret = False
        csa = ""
        while ('[', ']') in self.tappeto:
            idx = self.tappeto.index(('[', ']'))
            if self.pozzo:
                carta = self.pozzo.pop(0)
                self.tappeto[idx] = carta
                csa += carta_str(carta) + ' '
                ret = True
            # elif self.sposta_una():
            #     carta = self.pozzo.pop(0)
            #     self.tappeto[idx] = carta
            #     ret = True
            else:
                break

        return ret, csa

    # def fai_tutte_le_mosse(self):
    #     cs1 = cs2 = ""
    #     while True:
    #         ok1, cs1 = self.impila_su_assi()
    #         ok2, cs2 = self.riempi_tappeto()
    #         if not (ok1 or ok2):
    #             break
    #     return cs1, cs2

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.

        IMPORTANTE: ogni campo deve essere una copia indipendente dello stato
        corrente. Se si passa un riferimento diretto (es. self.assi), tutti gli
        snapshot nel buffer punteranno allo stesso oggetto e il riavvolgimento
        mostrerà sempre lo stato finale invece di quello al momento dello snapshot.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "d_tappeto",
                    "data": {
                        # deep copy: assi è un dict di liste che cambiano nel tempo
                        "assi":          {s: list(pile) for s, pile in self.assi.items()},
                        "tappeto":       list(self.tappeto),
                        "tallone":       list(self.tallone),
                        "pozzo":         list(self.pozzo),
                        "carte_su_assi": self.carte_su_assi,
                    },
                },
            },
            "mossa": label,
        }

    def gioca(self, stop_check=None, callback_snapshot=None):

        def emit(label):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label=str(label)))

        emit(f"Inizio - carte rimaste: {self.tot_carte - self.carte_su_assi}")

        while True:

            if stop_check and stop_check():
                break

            mossa_effettuata = False

            # 1. da tappeto a basi (TP->B)
            ok1, cs1 = self.impila_su_assi()
            if ok1:
                self.carte_su_assi = self.conta_su_assi()
                emit(f"T->B: {cs1}")
                mossa_effettuata = True

            # 2. da pozzo a basi (P->B) - Regola 5
            if self.pozzo:
                c = self.pozzo[0]
                s = c[1]
                if self.assi[s]:
                    if self.VALORI.index(c[0]) == self.VALORI.index(self.assi[s][-1][0]) + 1:
                        self.assi[s].append(self.pozzo.pop(0))
                        self.carte_su_assi = self.conta_su_assi()
                        emit(f"P->B: {carta_str(c)}")
                        mossa_effettuata = True

            # 3. riempi tappeto da pozzo o tallone (P->T o TL->T) - Regola 6
            while ('[', ']') in self.tappeto:
                ok2, cs2 = self.riempi_tappeto()
                if ok2:
                    self.carte_su_assi = self.conta_su_assi()
                    emit(f"P->T: {cs2}")
                    mossa_effettuata = True
                elif self.tallone:
                    self.pesca_una()
                    emit(
                        f"Pesca dal tallone per riempire vuoto {carta_str(self.carta)} ({len(self.tallone)} rimanenti)")
                else:
                    break

            # Se è stata fatta una mossa, riavvia il loop per sbloccare nuove combinazioni
            if mossa_effettuata:
                if self.carte_su_assi == self.tot_carte:
                    # print(f">>>>ESCO dopo mossa {self.carte_su_assi} == {self.tot_carte}")
                    break
                continue

            if self.carte_su_assi == self.tot_carte:
                # print(f">>>>ESCO nessuna mossa {self.carte_su_assi} == {self.tot_carte}")

                break

            # 4. da tallone a pozzo (TL-> P)
            if not self.pesca_una():
                break  # tallone esaurito e nessuna mossa: fine partita

            emit(f"Pesca dal tallone  {carta_str(self.carta)} ({len(self.tallone)} rimanenti)")

        rimaste = self.tot_carte - self.conta_su_assi()
        is_vittoria = (rimaste == 0)
        esito = "VITTORIA!" if is_vittoria else f"Perso: {rimaste} carte rimaste"
        emit(esito)
        return GameResult(is_vittoria, rimaste)

# ---------------------------------------------------------------------------
# Interfaccia GUI  —  firma STANDARD
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
        params,
        callback_partita=None, callback_stat=None,
        callback_progresso=None, callback_distribuzione=None,
        callback_mazzo_vinto=None, callback_fine=None,
        stop_flag=None,
):
    engine = GameEngine(game_class=Tappeto, semi=SEMI, valori=VALORI52)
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
    Builder layout per D_Tappeto.
    Layout: colonne
    Zona "assi": tipo=basi_seme
    Zona "tappeto": tipo=pila
    Zona "tallone": tipo=pila
    Zona "pozzo": tipo=pila
    Zona "carte_su_assi": tipo=contatore
    Generato da tools/migra_giochi.py — personalizzare le
    coordinate x/y in base al look desiderato.
    """
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X, GAP_Y = 12, 8
    GAP_PRIMA_RIGA = 50 
    tappeto_raw = data.get("tappeto", {})
    n_rows, n_cols = 4, 5

    semi_ord = ["c", "q", "f", "p"]
    # Scala: la griglia deve stare tutta in width × (height * 0.75)
    grid_w_needed = n_cols * (CARD_W + GAP_X)
    grid_h_needed = n_rows * (CARD_H + GAP_Y)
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

    # scale = min(width / 600, height / 500, 1.0)
    cw = int((CARD_W + GAP_X) * scale)
    ch = int((CARD_H + GAP_Y) * scale)
    # cw_px = int(CARD_W * scale)
    # ch_px = int(CARD_H * scale)

    # margin_x = int(width * 0.03)
    # margin_y = int(height * 0.03)

    # Centra orizzontalmente
    total_grid_w = n_cols * step_x - gap_x
    margin_x = (width - total_grid_w) // 2
    margin_y = GAP_PRIMA_RIGA + int(height * 0.02)

    # ── zona "assi" (basi_seme) ──────────
    assi_raw = data.get("assi", {})

    for col_i, seme in enumerate(semi_ord):
        pila = assi_raw.get(seme, []) if isinstance(assi_raw, dict) \
            else (assi_raw[col_i] if col_i < len(assi_raw) else [])
        carta = pila[-1] if pila else None
        nodi.append({
            "carta": carta,
            "x": margin_x + col_i * cw,
            "y": margin_y,
            "visibile": True,
            "cliccabile": False,
            "vuoto": carta is None,
            "size": (cw_px, ch_px),
            "depth": len(pila),
        })
    y_assi_end = margin_y + ch + GAP_Y * 2

    # ── zona "carte_su_assi" (contatore) ──────────
    carte_su_assi_raw = data.get("carte_su_assi", [])
    # Zona contatore "carte_su_assi": renderizzata da _ContatoreWidget.
    _v_carte_su_assi = carte_su_assi_raw if isinstance(carte_su_assi_raw, int) \
        else len(carte_su_assi_raw)
    nodi.append({
        "tipo": "contatore",
        "label": "su Assi",
        "valore": _v_carte_su_assi,
        "x": margin_x + 4 * cw +50,
        "y": margin_y,
        "visibile": True,
        "cliccabile": False,
        "size": (cw_px, ch_px),
    })

    # ── zona "tappeto" (Griglia 4 × 5, lista piatta di 20 slot) ──────────
    # tappeto_raw è una lista piatta di 20 carte/placeholder
    for i in range(min(len(tappeto_raw), n_rows * n_cols)):
        row_i = i // n_cols
        col_i = i % n_cols
        carta = tappeto_raw[i]

        # Gestione placeholder vuoto usato nel motore
        is_vuoto = (carta == ('[', ']') or carta is None)

        nodi.append({
            "carta": None if is_vuoto else carta,
            "x": margin_x + col_i * step_x,
            "y": y_assi_end + row_i * step_y,
            "visibile": True,
            "cliccabile": not is_vuoto,
            "vuota": is_vuoto,
            "size": (cw_px, ch_px),
            "depth": 1,
        })

    y_griglia_end = y_assi_end + (n_rows * step_y) + int(10 * scale)

    # ── zona "tallone" (pila coperta) ──────────
    tallone_raw = data.get("tallone", [])
    _pila_t = tallone_raw if isinstance(tallone_raw, list) else []
    nodi.append({
        "carta": "##" if _pila_t else None,   # dorso: le carte del tallone sono coperte
        "x": margin_x,
        "y": y_griglia_end,
        "visibile": True,
        "cliccabile": False,
        "vuota": not bool(_pila_t),
        "size": (cw_px, ch_px),
        "depth": len(_pila_t),
        "label": "Tallone",
    })

    # ── zona "pozzo" (pila scoperta) ──────────
    # sposta_una() fa pozzo.insert(0, carta): la carta più recente è in [0]
    pozzo_raw = data.get("pozzo", [])
    _pila_p = pozzo_raw if isinstance(pozzo_raw, list) else []
    _carta_pozzo = _pila_p[0] if _pila_p else None
    nodi.append({
        "carta": _carta_pozzo,
        "x": margin_x + 2 * cw,
        "y": y_griglia_end,
        "visibile": True,
        "cliccabile": False,
        "vuota": _carta_pozzo is None,
        "size": (cw_px, ch_px),
        "depth": len(_pila_p),
        "label": "Pozzo",
    })

    return nodi
