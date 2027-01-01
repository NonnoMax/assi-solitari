# Aggiungere un gioco scritto a mano

La via più breve è il [wizard](wizard.rst). Questa pagina serve a chi scrive il codice di un gioco.

## I pezzi di un gioco

Il modo più rapido è il wizard: **Strumenti → Wizard Nuovo Gioco…**, che genera
lo scaffold completo (anche il builder grafico). A mano, crea
`giochi/D_Nome.py` (deterministico) oppure `giochi/S_Nome.py` (strategico) con
i tre elementi seguenti. L'app scopre il file al prossimo avvio.

### 1. Dizionario `GIOCO_INFO`

```python
from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import *

GIOCO_INFO = {
    "nome": "S_Nome",
    "descrizione": "Regole del gioco...",
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero",
         "min": 1, "max": DEFAULT_NMAX_PARTITE, "default": DEFAULT_N_PARTITE},
        # solo per i giochi S_*: livelli di look-ahead da 1 a lookahead_max
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero",
         "min": 1, "max": 4, "default": 2},
        {"chiave": "mazzo", "etichetta": "Tipo mazzo", "tipo": "scelta",
         "opzioni": ["40 carte", "52 carte"], "default": "52 carte"},
    ],
    "output": (
        OutputConfigBuilder()
            .target_valore(0, "Vittoria")          # convenzione: 0 carte rimaste = vittoria
            .istogramma("Carte rimaste", "Frequenza")
            .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
            .tableau("Descrizione testuale del tavolo")
            .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            # "nome" deve corrispondere a un attributo self.<nome> di __init__
            {"nome": "tableau", "tipo": "colonne", "etichetta": "Tableau",
             "n": 4, "scoperte": True},
        ],
    },
}
```

- Tipi di input: `intero` (con `min`/`max`), `scelta` (con `opzioni`), `booleano`.
- Chiavi riconosciute dal motore: `n_partite`, `lookahead_max`, `n_round`.
  La presenza di `lookahead_max` è ciò che rende un gioco
  non deterministico: il motore lo gioca una volta per ogni livello di look-ahead.

### 2. Classe del gioco

```python
class Nome:
    def __init__(self, SEMI, VALORI, lookahead=2, mazzo_fisso=None):
        self.SEMI, self.VALORI = SEMI, VALORI
        self.LOOKAHEAD = lookahead                       # solo giochi S_*
        if mazzo_fisso:                                  # replay di un mazzo notevole
            self.mazzo = [tuple(c) for c in mazzo_fisso]
        else:
            self.mazzo = list(itertools.product(VALORI, SEMI))
            random.shuffle(self.mazzo)
        self._mazzo_orig = list(self.mazzo)              # obbligatorio: usato per il replay
        self.tableau = ...                               # attributi citati in tableau_spec

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "s_nome",                    # nome del file in minuscolo
                    "data": {...},
                },
            },
            "mossa": label,
        }

    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:
        ...
        # ad ogni mossa: if callback_snapshot: callback_snapshot(self._build_snapshot("..."))
        # controlla periodicamente: if stop_check and stop_check(): break
        return GameResult(vinto=(carte_rimaste == 0), valore=carte_rimaste)
```

`GameEngine` passa a `__init__` e a `gioca` solo i parametri che la firma
dichiara, riconoscendoli **per nome**: `semi`/`SEMI`, `valori`/`VALORI`,
`lookahead`, `mazzo_fisso`, `n_round` per il costruttore; `stop_check`,
`callback_snapshot`, `callback_log` per `gioca`. Le carte sono tuple
`(valore, seme)` con i codici di `giochi/costanti.py`.

### 3. Funzione `gioca_n_partite_gui`

Firma standard: delega tutto a `GameEngine`, che genera i mazzi, gioca le
partite, calcola le statistiche e segnala i mazzi notevoli
(vinta / migliore / peggiore).

```python
def gioca_n_partite_gui(
    params,
    callback_partita=None, callback_stat=None,
    callback_progresso=None, callback_distribuzione=None,
    callback_mazzo_vinto=None, callback_fine=None,
    stop_flag=None,
):
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52
    engine = GameEngine(game_class=Nome, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
        # generator_fn=_genera_mazzo,   # opzionale: mazzo non standard
    )
```

Il codice del gioco non deve mai toccare i widget: comunica con la GUI solo
tramite le callback, che `core/runner.py` traduce in segnali Qt.

### 4. Tavolo grafico (tab Partita)

Per vedere il replay grafico scrivi nel file del gioco la funzione
`disegna_tavolo(zona, width, height)`, che dallo snapshot (`zona["data"]`) ricava i nodi
da disegnare: `{"carta", "x", "y", "visibile", "cliccabile", "vuota", "size", "depth"}`.
Si registra da sola al caricamento, con il nome del file in minuscolo: lo stesso che va in
`"type"` nello snapshot. Una prima bozza la scrive `tools.builder_tableau`.

### 5. Validazione

```bash
.venv/bin/python -m core.validator giochi/S_Nome.py
```

Il validatore controlla `GIOCO_INFO`, le firme di `__init__`/`gioca`, l'uso di
`callback_snapshot`, la coerenza tra `tableau_spec` e gli attributi della
classe, il ritorno di `GameResult` e l'uso di `GameEngine`. Viene eseguito
anche dalla GUI quando si seleziona un gioco.

Per i giochi `S_*` vedi `docs/meccanismi_BT.md`, che descrive i modelli di
backtracking standardizzati.
