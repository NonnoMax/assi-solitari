# La struttura comune dei giochi

*Riferimento per tutti i file in `giochi/` e indice dei tutorial di correzione*

Aggiornato il 3 dicembre 2026 · Analizzatore Solitari

## 1. A cosa serve questo documento

Ogni gioco in `giochi/` è un modulo indipendente che la GUI scopre e lancia
attraverso `GameEngine`. Perché statistiche, replay e tavolo grafico funzionino
allo stesso modo per tutti, ogni file deve seguire la stessa struttura.

Questo documento descrive quella struttura. I tutorial `tutorial_<gioco>.docx`
elencano, per ogni gioco, solo le correzioni che mancano ancora per
rispettarla.

La conformità si controlla con lo strumento di verifica:

```bash
.venv/bin/python -m tools.verifica_struttura              # tutti i giochi
.venv/bin/python -m tools.verifica_struttura D_Otto       # un solo gioco
```

Lo strumento esegue davvero ogni gioco: gioca una partita con un mazzo fisso,
raccoglie gli snapshot e ne controlla il formato. Un gioco è conforme quando
stampa `OK`.

Le correzioni descritte nei tutorial si possono anche applicare in automatico,
con backup dei file e possibilità di annullare. Dalla GUI: scheda Log, pulsanti
«Correggi struttura…» e «Annulla ultima correzione» (il gioco viene ricaricato
senza riavviare). Dal terminale:

```bash
.venv/bin/python -m tools.correggi_giochi                      # stato di tutti i giochi
.venv/bin/python -m tools.correggi_giochi analizza D_Otto      # problemi e correzioni, senza modifiche
.venv/bin/python -m tools.correggi_giochi correggi D_Otto      # applica, chiedendo conferma
.venv/bin/python -m tools.correggi_giochi annulla D_Otto       # ripristina l'ultimo backup
.venv/bin/python -m tools.correggi_giochi backup               # elenca i backup
```

I backup sono in `backup_correzioni/<gioco>/<data-ora>/`. Se dopo una
correzione il file del gioco cambia ancora, `annulla` lo segnala e chiede conferma
prima di ripristinarlo.

Il catalogo delle correzioni automatiche è in `tools/correzioni.py`; i testi dei
tutorial sono in `tools/tutorial_sorgenti/`. Ogni tutorial per gioco elenca solo
le correzioni non ancora applicate: dopo una correzione viene rigenerato, o
eliminato se non resta nulla da fare, e l'annullamento ripristina quello di
prima. Per rigenerarli tutti:

```bash
.venv/bin/python -m tools.genera_tutorial            # tutti i giochi e la struttura comune
.venv/bin/python -m tools.genera_tutorial D_Otto     # un solo gioco
.venv/bin/python -m tools.genera_tutorial --prova    # mostra cosa farebbe, senza scrivere
```

## 2. La struttura comune

### 2.1 File e import

- Il nome del file è `D_<Nome>.py` per i giochi deterministici e
  `S_<Nome>.py` per quelli strategici (backtracking con look-ahead).
- Un gioco importa solo da `core` e da `giochi.costanti`. **Mai da un altro
  gioco**: la GUI carica i giochi dinamicamente e una dipendenza tra giochi
  li accoppia in modo fragile.
- Nessun `print()`, nessun blocco `if __name__ == "__main__"`, nessun codice
  commentato lasciato dalla versione precedente (vecchi `_snapshot()`, righe
  `stock`/`waste`).
- Le funzioni di supporto a livello di modulo sono ammesse (per esempio le
  funzioni pure del backtracking).

### 2.2 GIOCO_INFO

`GIOCO_INFO` contiene **solo** queste chiavi:

| Chiave | Contenuto |
|--------|----------------------------------|
| `nome` | Uguale al nome del file senza `.py` (es. `"S_Aces_up"`). |
| `descrizione` | Regole del gioco, mostrate nella GUI. |
| `input` | Parametri: `tipo` è `intero` (con `min`/`max`), `scelta` (con `opzioni`) o `booleano`. Ogni parametro ha un'`etichetta` comprensibile, diversa dalla chiave. |
| `output` | Costruito con `OutputConfigBuilder`, con `.target_valore(0, "Vittoria")`. |
| `tableau_spec` | `layout` e `zone` del tavolo. Ogni zona ha un `nome` uguale a una chiave dei dati dello snapshot. |

Chiavi di `input` riconosciute dal motore: `n_partite`, `mazzo`,
`lookahead_max` (solo giochi `S_*`, ed è proprio la sua presenza che rende il
gioco non deterministico), `n_round`, `mostra_log`.

La chiave `"mossa"` **non** va in `GIOCO_INFO`: la mossa è un campo dello
snapshot, non un parametro del gioco.

### 2.3 La classe di gioco

Il nome della classe è in CamelCase (`Serpentone`, `AcesUp`, `TreATre`).

**`__init__`** accetta `SEMI`/`semi`, `VALORI`/`valori`, `mazzo_fisso` e, per i
giochi `S_*`, `lookahead`. `GameEngine` passa i parametri **per nome**, quindi i
nomi contano. Se `mazzo_fisso` è `None` il gioco crea e mescola un mazzo
proprio; in ogni caso salva `self._mazzo_orig`, che serve al replay.

**`_build_snapshot(label)`** restituisce sempre questo formato:

```python
{
    "zones": {
        "tableau": {
            "type": "d_nome",      # nome del file in minuscolo
            "data": {...},         # una chiave per ogni zona di tableau_spec
        },
    },
    "mossa": label,
}
```

- Nient'altro in `zones` (niente `stock` o `waste`) e niente altro in `tableau`.
- I valori in `data` sono **copie indipendenti** dello stato (`list(...)`,
  `[list(r) for r in ...]`), mai riferimenti agli attributi: il replay conserva
  gli snapshot, e un riferimento mostrerebbe sempre lo stato finale.
- Carte come tuple `(valore, seme)` con i codici di `giochi/costanti.py`.
- Contatori (zona di tipo `contatore`) come numero intero o stringa breve, mai
  liste o dizionari.
- Chiavi in più rispetto alle zone sono ammesse solo come suggerimenti per il
  disegno (es. `evidenziati` in D_Serpentone).

**`gioca(stop_check=None, callback_snapshot=None)`** restituisce sempre un
`GameResult(vinto, valore)`, dove `valore` è 0 in caso di vittoria:

- Anche quando l'utente preme STOP: in quel caso restituisce un
  `GameResult` **non vinto** con il valore corrente.
- Nessun altro parametro: `GameEngine` passa sempre `None` a `callback_log` e
  `callback_riga`, quindi il codice che li usa non viene mai eseguito.
- L'ultimo snapshot riporta l'esito: `"VITTORIA!"` oppure
  `"Perso: N <cosa resta>"` (es. `"Perso: 7 carte rimaste"`).
- L'annotazione di ritorno, se presente, è `-> GameResult`.

### 2.4 gioca_n_partite_gui

Firma standard, un solo `GameEngine`, una sola chiamata a `run`:

```python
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
        generator_fn=_genera_mazzo,
    )
```

I `valori` passati a `GameEngine` sono quelli scelti dall'utente, non una
costante fissa: la classe li usa per confrontare i ranghi delle carte.

### 2.5 Tavolo grafico

Il file del gioco contiene anche il disegno del suo tavolo, in una funzione
`disegna_tavolo(zona, width, height)` che legge le chiavi di `data` e restituisce i
nodi da disegnare. Si registra da sola quando il gioco viene caricato, con la chiave
`type` dello snapshot: il nome del file in minuscolo (`d_nome`).

Se si cambia il formato di una chiave di `data`, va aggiornato anche
`disegna_tavolo`.

## 3. Eccezioni documentate

| Gioco | Eccezione | Motivo |
|----------|------------------|------------------|
| D_Orologio | Snapshot piatto (`tipo`, `orologio`, ...) invece di `zones/tableau`. | Lo disegna il renderer circolare dedicato `_TavoloOrologio` in `ui/output_panel.py`. |
| D_Strappacamicia | Non usa `GameEngine`; `gioca()` ha il parametro `giocatore_inizia`; l'esito non è "carte rimaste". | Gioco a due giocatori con statistiche per giocatore e replay da storia registrata. Le correzioni di pulizia (chiave `"mossa"`, righe `stock`/`waste` commentate) valgono comunque. |
| S_Stella | Generatore di mazzo proprio (`_genera_mazzo_stella`). | Si gioca con due mazzi senza assi. Rientra comunque nella struttura comune tramite `generator_fn`. |

Lo strumento di verifica conosce le prime due eccezioni e salta i controlli
corrispondenti.

## 4. Stato dei giochi e tutorial

| Gioco | Priorità | Tutorial |
|----------|------|--------------------------|
| D_Ferroviere | Alta | tutorial_D_Ferroviere.docx |
| D_Otto | Alta | tutorial_D_Otto.docx |
| D_Strigoli | Alta | tutorial_D_Strigoli.docx |
| D_Carcerato | Media | tutorial_D_Carcerato.docx |
| D_Tre_a_tre | Media | tutorial_D_Tre_a_tre.docx |
| S_Canfield | Media | tutorial_S_Canfield.docx |
| S_Cavadenti | Media | tutorial_S_Cavadenti.docx |
| S_Coppie | Media | tutorial_S_Coppie.docx |
| S_Piramide | Media | tutorial_S_Piramide.docx (nuovo) |
| D_Edvige | Bassa | tutorial_D_Edvige.docx (nuovo) |
| D_Orologio | Bassa | tutorial_D_Orologio.docx |
| D_Serpentone | Bassa | tutorial_D_Serpentone.docx |
| D_Tappeto | Bassa | tutorial_D_Tappeto.docx |
| S_Aces_up | Bassa | tutorial_S_Aces_up.docx |
| S_Stella | Bassa | tutorial_S_Stella.docx (nuovo) |

Priorità **Alta**: bug che alterano i risultati o il replay. **Media**:
formati non standard che toccano il tavolo grafico o la GUI. **Bassa**:
pulizia e uniformità.

`tutorial_wizard_piramide_strigoli.docx` non è un tutorial di correzione: spiega
come creare un gioco nuovo con il wizard ed è coerente con questa struttura.

### 4.1 Correzioni dei vecchi tutorial già applicate

Queste correzioni risultano già nel codice e non compaiono più nei tutorial:

- **D_Carcerato**: rimosso l'import da S_Aces_up; STOP aggiorna `carte_rimaste`.
- **D_Ferroviere**: rimossa la prima `engine.run()`; rimossi `stock`/`waste`.
- **D_Orologio**: rimossa la seconda `engine.run()`; rimosso il vecchio `_snapshot()`.
- **D_Otto**: `tableau_spec` usa `layout: griglia`; il builder disegna le celle `None` come vuote.
- **D_Serpentone**: tutte e quattro le correzioni (`_snapshot()`, STOP, snapshot finale, blocco `__main__`).
- **D_Tappeto**: rimossi i tre `print()` di debug.
- **S_Canfield**: `stock`/`waste` rimossi dallo snapshot; la copia delle basi non serve perché lo stato è immutabile e ricaricato a ogni emissione.
- **S_Cavadenti**: `stock`/`waste` rimossi da `zones.tableau`.

Non sono più richieste: lo spostamento delle funzioni di S_Aces_up dentro la
classe (le funzioni di modulo sono ammesse) e la documentazione di
`carte_rimaste()` in S_Aces_up (nessun gioco la importa più).

## 5. Punti aperti (fuori dai tutorial)

- **`mostra_log` non ha effetto** nei giochi che usano `GameEngine`: il motore
  non passa mai una callback di log a `gioca()`. Va deciso se rimuovere il
  parametro dalla GUI o far passare una callback dal motore.
- **Doppio snapshot finale nel replay**: in modalità replay `GameEngine` emette
  a sua volta uno snapshot finale (`"Vinto!"` o `"Perso (N resti)"`) dopo
  quello del gioco.
- `core/validator.py` segnala per tutti i giochi l'avviso `GIOCO_INFO senza
  'layout'`, ma la chiave `layout` sta in `tableau_spec`; segnala anche
  `giochi/costanti.py` come gioco non valido.
