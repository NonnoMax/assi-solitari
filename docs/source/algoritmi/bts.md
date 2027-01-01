# BTS — BT senza memoria

| | |
|---|---|
| Sigla e identificativo | `BTS`, `bt_senza_memoria` |
| Classe | `BTSenzaMemoria` (estende `BTOrdinato`) |
| Famiglia | backtracking |
| Parametri | profondità *d* |
| Memoria | nessuna |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

È BTO senza il quaderno degli appunti: ogni posizione raggiunta di nuovo viene rianalizzata da capo. Serve a misurare **quanto lavoro risparmia la memoria**.

## Dove sta nel programma

Un solo attributo: `memoria = False`. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  p0 [label="come BTO"];
  p1 [label="niente lettura della memoria"];
  p2 [label="niente scrittura della memoria"];
  p0 -> p1 -> p2;
}
```

```text
_cerca di BTO senza le righe che leggono e scrivono la memoria
```

* Restano in uso le posizioni già viste (in partita e sul cammino): senza, la ricerca potrebbe girare in tondo.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: BTSenzaMemoria
```

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: BTOrdinato._cerca
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

Valori e numero di posizioni identici a BTO (3, 6, 9): in questa posizione così piccola non c'è niente da riusare tra le profondità mostrate.

## Costo

Fino a *b*^*d*^ posizioni per decisione, entro le 25 000. Occupa solo il cammino corrente.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |
| BTS·2 | 1,2 % | 8,27 | 3 | 0,006 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori bt_senza_memoria --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Poca memoria occupata.

**Limiti.**

* Rivisita le stesse posizioni: può essere più lento senza giocare meglio.

## Per studiare ancora

1. Provarlo su un gioco dove si spostano carte tra le colonne: quante posizioni in più di BTO?
