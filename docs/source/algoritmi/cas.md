# CAS — Mossa a caso

| | |
|---|---|
| Sigla e identificativo | `CAS`, `casuale` |
| Classe | `Caso` |
| Famiglia | riferimento, nessuna ricerca |
| Parametri | nessuno |
| Memoria | solo le posizioni viste |
| Casualità | seminato dal mazzo (riproducibile) |
| Regole del pilota | **no** |

## L'idea

Sceglie **a caso** tra le mosse che portano a posizioni nuove. È il pavimento: un motore che non lo supera non sta ragionando.

## Dove sta nel programma

Ogni mossa vale un numero casuale tra 0 e 1. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  p0 [label="elenca le mosse verso posizioni nuove"];
  p1 [label="estrai un numero per ciascuna"];
  p2 [label="gioca quella col numero più alto"];
  p0 -> p1 -> p2;
}
```

```text
valore di ogni mossa nuova ← casuale()
```

* Il generatore è seminato dal mazzo: la stessa partita dà le stesse scelte.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Caso
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

7q 0,373 · 5f 0,460 · 5p 0,843: si gioca 5p.

## Costo

Una prova per mossa legale.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| CAS | 1,0 % | 9,27 | 1 | 0,003 |
| PRI | 0,6 % | 9,29 | 1 | 0,003 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori casuale --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Immediato; riferimento minimo.

**Limiti.**

* Nessun criterio.

## Per studiare ancora

1. Quante volte CAS batte GIO·1 sullo stesso mazzo?
