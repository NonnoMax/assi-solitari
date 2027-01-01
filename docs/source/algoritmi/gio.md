# GIO — Motore BT standard

| | |
|---|---|
| Sigla e identificativo | `GIO`, `gioco` |
| Classe | `ModelloDelGioco` (solo nome); l'algoritmo è `_valuta`, scritto dentro il file del gioco |
| Famiglia | ricerca in profondità (backtracking) a profondità limitata |
| Parametri | profondità *d* |
| Memoria | per tutta la partita, chiave (posizione, profondità) |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

È il motore che ogni gioco ha di suo e quello usato dalle analisi se non se ne sceglie un altro. Per ogni mossa candidata esplora **tutte** le successioni di mosse lunghe fino a *d* (la candidata compresa) e le assegna il punteggio più alto incontrato. È il metro di paragone per tutti gli altri.

## Dove sta nel programma

A differenza degli altri non passa da `core/motori_bt.py`: `GiocatoreAutomatico._decidi_lookahead` chiama direttamente `g._valuta`, come fa il `gioca()` generato dal wizard. Le opzioni «Sbircia» sono applicate da fuori con `copri_tallone`, che avvolge `_valuta` senza rigenerare il gioco. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [shape=oval, label="_valuta(profondità)"];
  b [shape=diamond, label="chiave in memoria?"];
  c [label="migliore = punteggio attuale"];
  d [shape=diamond, label="profondità > 0 e\npartita non vinta?"];
  e [label="per ogni mossa verso una posizione non vista:\nfai la mossa, _valuta(profondità - 1),\ntorna indietro, tieni il massimo"];
  f [label="salva in memoria"];
  z [shape=oval, label="restituisci il valore"];
  a -> b; b -> z [label="sì"]; b -> c [label="no"]; c -> d; d -> e [label="sì"]; d -> f [label="no"]; e -> f; f -> z;
}
```

```text
VALUTA(p):
    valore di ogni mossa m ← _valuta(d − 1) sulla posizione dopo m
_valuta(n):
    se (chiave, n) in memoria: restituiscila
    migliore ← punteggio
    se n > 0 e partita non vinta:
        per ogni mossa verso una posizione non già sul cammino:
            migliore ← max(migliore, _valuta(n − 1) dopo la mossa)
    memorizza migliore
```

* Non ha nessun taglio e nessun limite di posizioni: il costo dipende solo da *d* e dal numero di mosse.
* La chiave della memoria non tiene conto delle posizioni già viste, quindi un valore memorizzato può venire da un momento della partita in cui erano diverse.

## Il codice

```{literalinclude} ../../../giochi/S_Golf_wiz.py
:language: python
:pyobject: GolfWiz._valuta
```

Questo è il codice generato per il Golf; negli altri giochi del wizard ha la stessa forma. La copertura del tallone:

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: copri_tallone
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

| Profondità | 7q | 5f | 5p | Mossa scelta |
|---|---|---|---|---|
| 1 | −3400 | −3400 | −3400 | 7q |
| 2 | −3300 | −3300 | −3300 | 7q |
| 3 | −3300 | −3200 | −3200 | 5f |

Solo con profondità 3 la ricerca si accorge che 5f e 5p aprono una catena più lunga di 7q. Con 1 e 2 sono pari e vince la prima nell'ordine delle regole.

## Costo

Con *b* mosse per posizione, al più circa *b*^*d*^ posizioni per decisione: **esponenziale** in *d*, ridotto dalla memoria quando strade diverse portano alla stessa posizione.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| GIO·1 | 0,6 % | 9,29 | 2 | 0,003 |
| GIO·2 | 1,2 % | 8,27 | 3 | 0,005 |
| GIO·3 | 1,6 % | 8,13 | 4 | 0,006 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori gioco --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Semplice, veloce a profondità basse, completo entro il suo orizzonte.

**Limiti.**

* Non vede niente oltre *d* mosse.
* Aumentare *d* costa sempre di più.

## Per studiare ancora

1. Misurare profondità 4, 5, 6: quando smette di convenire?
2. Confrontarlo con BTO alla stessa profondità: le scelte coincidono?
