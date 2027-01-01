# IDD — Approfondimento iterativo a budget

| | |
|---|---|
| Sigla e identificativo | `IDD`, `iddfs` |
| Classe | `Approfondimento` (estende `BTOrdinato`) |
| Famiglia | backtracking iterativo (IDDFS) |
| Parametri | budget = 2000 × *d* posizioni; al più 40 livelli |
| Memoria | come BTO |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

Invece di fissare quanto lontano guardare, si fissa **quanto lavoro fare**. IDD cerca a profondità 1, poi 2, poi 3… finché il budget basta, e usa l'ultima profondità completata. Dove le mosse sono poche arriva molto lontano.

## Dove sta nel programma

Ridefinisce `valuta` (tutta la decisione, non la singola mossa) e a ogni giro richiama `Motore.valuta`. Per la finestra della partita ripete l'ultimo giro registrando le posizioni. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [label="p = 1"];
  b [label="valuta tutte le mosse\na profondità p (BTO)"];
  c [shape=diamond, label="budget finito a metà giro?"];
  d [label="vale il giro precedente"];
  e [shape=diamond, label="vittoria, niente di nuovo,\nbudget finito o p = 40?"];
  f [label="p = p + 1"];
  z [shape=oval, label="restituisci i valori"];
  a -> b -> c; c -> d [label="sì"]; c -> e [label="no"]; d -> z; e -> z [label="sì"]; e -> f [label="no"]; f -> b;
}
```

```text
per p = 1 … 40:
    valori ← valuta con BTO a profondità p
    se il budget è finito e c'è un giro completo precedente: tieni quello, esci
    se vittoria, o nessuna posizione nuova, o budget finito: esci
```

* La profondità scelta dall'utente moltiplica il budget: non è un numero di mosse.
* Anche un giro interrotto lascia valori in memoria (vedi BTO).

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Approfondimento
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

Con *d* = 1, 2 o 3: 7q −3300, 5f −3200, 5p −3200, scelta 5f, 425 posizioni. Il budget non si esaurisce mai in questa posizione.

## Costo

Al più 2000 × *d* posizioni per decisione (mai oltre 25 000).

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |
| IDD·1 | 3,2 % | 7,45 | 158 | 0,287 |
| IDD·2 | 3,2 % | 7,43 | 180 | 0,301 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori iddfs --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Si adatta da solo alla complessità della posizione; il budget è in posizioni, quindi i risultati sono riproducibili.

**Limiti.**

* Tempo meno prevedibile.
* Con molte mosse non va oltre una ricerca normale.

## Per studiare ancora

1. Misurare `BUDGET` = 200 e 20 000.
