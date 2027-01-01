# UCT — Monte Carlo Tree Search

| | |
|---|---|
| Sigla e identificativo | `UCT`, `mcts` |
| Classe | `UCT` (estende `MonteCarlo`) |
| Famiglia | albero Monte Carlo |
| Parametri | 40 × *d* iterazioni per decisione; costante C = 1,4 |
| Memoria | l'albero della decisione in corso |
| Casualità | seminato dal mazzo |
| Regole del pilota | **no** |

## L'idea

Il Monte Carlo piatto dà a ogni mossa lo stesso numero di prove. UCT costruisce un albero e **spende più prove dove i risultati sono migliori**, senza trascurare del tutto le altre: è l'equilibrio della formula UCB1.

## Dove sta nel programma

Ridefinisce `valuta` (l'intera decisione). Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [label="selezione: scendi con UCB1"];
  b [label="espansione: aggiungi una mossa nuova"];
  c [label="simulazione: partita a caso"];
  d [label="risalita: aggiorna visite e premi"];
  e [shape=diamond, label="40·d iterazioni?"];
  z [shape=oval, label="valore = premio medio"];
  a -> b -> c -> d -> e; e -> a [label="no"]; e -> z [label="sì"];
}
```

```text
ripeti 40·d volte:
    nodo ← radice
    finché tutte le mosse del nodo sono provate:
        scendi nella mossa con massimo  w/n + 1,4·√(ln N / n)
    aggiungi una mossa nuova
    premio ← 1 se la partita a caso vince,
             se no 0,5·(1 + tanh((migliore − partenza) / 200))
    aggiungi il premio a tutti i nodi attraversati
```

* Il premio satura: un miglioramento di 800 punti (8 carte nel Golf) vale già 0,9997. Dove quasi tutte le partite a caso migliorano così tanto, le mosse hanno premi quasi identici e **UCT distingue pochissimo**.
* L'albero è indicizzato per mosse, non per posizioni, e si butta dopo ogni decisione.
* A tallone coperto ogni iterazione usa un mondo diverso.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: UCT
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

Con ogni profondità le tre mosse valgono «1,00» (differenze alla sesta cifra decimale) e si gioca 7q, contro 5f e 5p preferite dalle ricerche ad albero: è la saturazione descritta sopra.

## Costo

40*d* partite a caso per decisione.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| MCA·2 | 14,0 % | 4,03 | 288 | 0,463 |
| UCT·1 | 7,4 % | 4,88 | 885 | 1,299 |
| UCT·2 | 8,0 % | 4,69 | 1770 | 2,240 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori mcts --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** In generale usa le prove meglio del Monte Carlo piatto.

**Limiti.**

* Il premio va adattato alla scala del punteggio del gioco.
* Lento.

## Per studiare ancora

1. Sostituire 200 con 2000 nella formula del premio e rimisurare.
