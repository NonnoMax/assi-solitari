# PRI — Prima mossa nuova

| | |
|---|---|
| Sigla e identificativo | `PRI`, `prima` |
| Classe | `PrimaMossa` |
| Famiglia | riferimento, nessuna ricerca |
| Parametri | nessuno |
| Memoria | solo le posizioni viste |
| Casualità | nessuna |
| Regole del pilota | **no** |

## L'idea

Non pensa: gioca la **prima mossa, nell'ordine delle regole**, che porta a una posizione mai vista. È ciò che fanno i giochi D_. Misura quanto vale cercare rispetto al solo ordine delle regole.

## Dove sta nel programma

Ogni mossa vale 0; a parità il giocatore prende la prima. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  p0 [label="elenca le mosse in ordine di regola"];
  p1 [label="scarta quelle verso posizioni già viste"];
  p2 [label="gioca la prima"];
  p0 -> p1 -> p2;
}
```

```text
valore di ogni mossa nuova ← 0
```

* Le mosse con effetto casuale valgono il punteggio di partenza, come in tutti i motori: dove il punteggio è negativo (Golf) passano in coda.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: PrimaMossa
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

Le tre mosse valgono 0: si gioca 7q.

## Costo

Una prova per mossa legale.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| PRI | 0,6 % | 9,29 | 1 | 0,003 |
| GIO·1 | 0,6 % | 9,29 | 2 | 0,003 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori prima --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Immediato.

**Limiti.**

* Non guarda avanti.

## Per studiare ancora

1. Cambiare l'ordine delle regole di un gioco e misurare l'effetto.
