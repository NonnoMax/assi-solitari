# ROL — Rollout di Bertsekas

| | |
|---|---|
| Sigla e identificativo | `ROL`, `rollout` |
| Classe | `Rollout` |
| Famiglia | miglioramento di una politica base |
| Parametri | continuazione avida di al più 300 mosse, o 40 senza miglioramenti; 3 mondi |
| Memoria | nessuna |
| Casualità | solo nel rimescolare i mondi (riproducibile) |
| Regole del pilota | sì |

## L'idea

Si parte da un giocatore semplice (l'avido) e lo si migliora: per ogni mossa si **lascia finire la partita all'avido** e si sceglie la mossa da cui arriva più lontano.

## Dove sta nel programma

`valuta_posizione` chiama `continuazione_avida` (la stessa di BTR) con limiti lunghi. A tallone coperto `mondi = 3`: media su tre tallone rimescolati. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  p0 [label="per ogni mossa candidata"];
  p1 [label="(a tallone coperto: in 3 mondi)"];
  p2 [label="gioca in modo avido fino in fondo"];
  p3 [label="valore = media del punteggio migliore raggiunto"];
  p0 -> p1 -> p2 -> p3;
}
```

```text
valore(mossa) ← AVIDA(passi = 300, pazienza = 40) dopo la mossa, mediato sui mondi
```

* La profondità è ignorata.
* Il metodo è quello studiato sul Klondike da Yan, Diaconis, Rusmevichientong e Van Roy (2005).

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Rollout
```

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Motore.valuta_nei_mondi
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

7q, 5f e 5p valgono tutte −1800 (113 posizioni): si gioca 7q. Portata fino in fondo dall'avido, la scelta iniziale qui non fa differenza.

## Costo

*m* × mondi × lunghezza della partita × *b*.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTR·1 | 3,0 % | 7,69 | 5 | 0,010 |
| ROL | 7,6 % | 4,84 | 39 | 0,053 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori rollout --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Semplice, solido, vede la fine della partita.

**Limiti.**

* Vale quanto la sua politica avida.

## Per studiare ancora

1. Sostituire l'avido con la prima mossa nell'ordine delle regole.
