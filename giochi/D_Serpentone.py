"""
Serpentone - Solitario
======================
Regole:
  - Si dispone il mazzo in fila da sinistra a destra.
  - Si scansiona da j=2:
      se la carta in posizione j coincide per SEME o per VALORE
      con la carta in posizione j-2, si elimina la carta in j-2.
  - Dopo ogni eliminazione si riparte da j=2 (inizio fila).
  - Si vince se restano esattamente 2 carte.

Probabilita' di vittoria:
  ~0.46% con mazzo da 40 carte
  ~0.10% con mazzo da 52 carte
"""

import itertools
import random
import time
from statistics import mean, stdev
from collections import Counter
from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, VALORI40, carta_str

#: Informazioni per la GUI
GIOCO_INFO = {
    "nome": "D_Serpentone",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo, secondo «Tipo mazzo».\n"
        "- Ordine dei valori: contano solo i valori uguali e i semi uguali.\n"
        "- Opzioni: Tipo mazzo: 40 o 52 carte (40).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: tutto il mazzo in una fila, da sinistra a destra.\n"
        "- Carte coperte: non applicabile.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della fila.\n"
        "- Eliminazioni: una carta con lo stesso seme o lo stesso valore di quella due posti più a destra.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: la fila si richiude.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: dopo ogni eliminazione si ricontrolla la fila dall'inizio.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: restano solo 2 carte.\n"
        "- Sconfitta: non c'è più niente da eliminare e restano più di 2 carte.\n"
        "- Risultato: carte rimaste oltre le ultime 2 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si stende tutto il mazzo e poi si elimina; giocando una carta alla volta, con alcuni mazzi il risultato è diverso.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {
            "chiave":    "mazzo",
            "etichetta": "Tipo mazzo",
            "tipo":      "scelta",
            "opzioni":   ["40 carte", "52 carte"],
            "default":   "40 carte",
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
        .target_valore(0, "Vittoria (2c)")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau(
            "Serpentone: fila orizzontale — ogni carta su 4 caratteri\n"
            "La riga mostra il mazzo corrente da sinistra a destra"
        )
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {
                "nome": "mazzo",
                "tipo": "pila",
                "etichetta": "Mazzo"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Serpentone",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class Serpentone:

    PARTITA_TIPO = "serpentone"

    def __init__(self, SEMI, VALORI, ok_mostra=True, mazzo_fisso=None):
        if mazzo_fisso:
            self.mazzo = list(mazzo_fisso)
        else:
            self.mazzo = list(itertools.product(VALORI, SEMI))
            random.shuffle(self.mazzo)
        self.ok_mostra = ok_mostra
        self._mazzo_orig = list(self.mazzo)

    def _build_snapshot(self, label: str = "", evidenziati: list = None) -> dict:
        # 'self.fila' è la lista delle carte attualmente sul tavolo
        return {
            "zones": {
                "tableau": {
                    "type": "d_serpentone",
                    "data": {
                        "mazzo": [carta_str(c) for c in self.mazzo],
                        "evidenziati": evidenziati or []  # Lista di indici, es: [j, j-2]
                    }
                }
            },
            "mossa": label,
        }

    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:
        # 1. SNAPSHOT INIZIALE: Mostra il mazzo completo appena steso
        if callback_snapshot:
            callback_snapshot(self._build_snapshot("Inizio Partita"))

        j = 2
        while True:
            if stop_check and stop_check():
                rimaste = len(self.mazzo) - 2
                return GameResult(rimaste==0,max(0,rimaste))

            if j >= len(self.mazzo):
                break

            c_att = self.mazzo[j]
            c_prec = self.mazzo[j - 2]

            if c_att[0] == c_prec[0] or c_att[1] == c_prec[1]:
                # 2. SNAPSHOT PRIMA DELL'ELIMINAZIONE
                if callback_snapshot:
                    msg = f"Elimino {carta_str(c_prec)} (coppia con {carta_str(c_att)})"
                    callback_snapshot(self._build_snapshot(msg, evidenziati=[j, j-2]))

                self.mazzo.pop(j - 2)
                j = 2  # Ricomincia come da regole
            else:
                j += 1
                # OPTIONAL: Snapshot di scorrimento (solo se vuoi vedere l'animazione della scansione)
                # if callback_snapshot and j % 5 == 0:
                #    callback_snapshot(self._build_snapshot(f"Scansione... j={j}"))

        # 3. SNAPSHOT FINALE: Mostra il risultato definitivo
        res = len(self.mazzo) - 2
        if res == 0:
            if callback_snapshot:
                callback_snapshot(self._build_snapshot("VITTORIA!"))
            return GameResult(True, 0)
        else:
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(f"Perso: {res} carte rimaste"))
            return GameResult(False, res)


# ---------------------------------------------------------------------------
# Interfaccia GUI principale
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

    engine = GameEngine(game_class=Serpentone, semi=SEMI, valori=valori)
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
    Dispone le carte in una fila continua.
    Man mano che le carte vengono rimosse dal gioco, la fila si accorcia graficamente.
    """
    data = zona.get("data", {})
    nodi = []
    mazzo = data.get("mazzo", []) # Questa è la 'self.fila' passata dallo snapshot
    evidenziati = data.get("evidenziati", [])  # Prende gli indici dal punto 1

    # Parametri di spaziatura
    x_start, y_start = 30, 50
    gap_x = 55  # Larghezza carta + piccolo spazio
    gap_y = 85  # Altezza carta + spazio tra righe

    # Calcola quante carte stanno in una riga in base alla larghezza attuale della finestra
    limite_x = max(1, (width - x_start * 2) // gap_x)

    for i, carta_testo in enumerate(mazzo):
        riga = i // limite_x
        colonna = i % limite_x
        is_highlight = (i in evidenziati)
        nodi.append({
            "carta": carta_testo,
            "x": x_start + (colonna * gap_x),
            "y": y_start + (riga * gap_y) - (10 if is_highlight else 0),
            "visibile": True,
            "cliccabile": False,
            "vuoto": False,
            "highlight": is_highlight,
        })

    return nodi
