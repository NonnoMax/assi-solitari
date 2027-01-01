# RIS — Risolutore (BT fino alla fine, a budget)

| | |
|---|---|
| Sigla e identificativo | `RIS`, `risolutore` |
| Classe | `Risolutore` (estende `BTOrdinato`) |
| Famiglia | backtracking senza orizzonte |
| Parametri | profondità 200; 25 000 posizioni per decisione divise tra le mosse |
| Memoria | come BTO |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

Non si ferma a poche mosse: cerca **fino alla fine della partita**. Se una vittoria è raggiungibile entro il budget, la trova. A tallone sbirciato è il termine di paragone «chiaroveggente».

## Dove sta nel programma

`valuta_posizione` chiama `_cerca` con profondità 199. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  p0 [label="dividi il budget tra le mosse candidate"];
  p1 [label="per ogni mossa: BT di BTO fino a 199 mosse"];
  p2 [label="stop alla vittoria o a budget finito"];
  p3 [label="valore = punteggio migliore raggiunto"];
  p0 -> p1 -> p2 -> p3;
}
```

```text
per ogni mossa: valore ← BTO._cerca(199) con la sua quota di budget
```

* La profondità scelta dall'utente è ignorata.
* A budget esaurito i valori parziali restano in memoria (vedi BTO): nelle decisioni successive possono essere riletti come completi.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Risolutore
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

A tallone coperto: 7q −3300, 5f −3200, 5p −3200. A tallone sbirciato: 7q −1500, 5f −1600, 5p −1600 (1757 posizioni), e si gioca 7q.

## Costo

Il più alto tra le ricerche ad albero nei giochi ricchi di mosse: fino a 25 000 posizioni per decisione, e memoria proporzionale.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |
| RIS | 3,2 % | 7,42 | 15 | 0,028 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori risolutore --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Indica il massimo raggiungibile nel budget.

**Limiti.**

* Lento e pesante in memoria nei giochi grandi.
* Con il tallone sbirciato è ottimistico; coperto, non può superare le pescate.

## Per studiare ancora

1. Misurarlo con «Sbircia il tallone» acceso: quanto si avvicina al 100 %?
