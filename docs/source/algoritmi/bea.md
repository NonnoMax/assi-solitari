# BEA — Beam search

| | |
|---|---|
| Sigla e identificativo | `BEA`, `beam` |
| Classe | `Fascio` |
| Famiglia | ricerca ad albero, a livelli |
| Parametri | profondità *d*; `LARGHEZZA` = 5 |
| Memoria | nessuna |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

Seguire tutte le strade costa troppo. La *beam search* scende un livello alla volta e a ogni livello tiene solo le **5 posizioni col punteggio più alto**; le altre le dimentica. Il costo cresce in modo lineare con la distanza e si guarda lontano (4 × *d* livelli dopo la mossa), ma la ricerca è **incompleta**: può scartare la strada che avrebbe vinto.

## Dove sta nel programma

Ridefinisce `valuta_posizione`. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [shape=oval, label="posizione dopo la mossa"];
  b [label="fascio = [posizione]\nmigliore = suo valore"];
  c [shape=diamond, label="4·d livelli fatti, vittoria\no budget finito?"];
  d [label="espandi ogni posizione del fascio\n(solo posizioni nuove, niente mosse casuali\nné pescate ignote)"];
  e [shape=diamond, label="ci sono figli?"];
  f [label="ordina per punteggio, fascio = primi 5\nmigliore = max(migliore, primo)"];
  z [shape=oval, label="restituisci migliore"];
  a -> b -> c; c -> d [label="no"]; c -> z [label="sì"]; d -> e; e -> f [label="sì"]; e -> z [label="no"]; f -> c;
}
```

```text
migliore ← valore; fascio ← [posizione]
ripeti al più 4·d volte:
    figli ← tutte le posizioni nuove raggiungibili dal fascio
    se vuoto: esci
    ordina figli per valore (a parità, ordine di generazione)
    fascio ← primi 5; migliore ← max(migliore, valore del primo)
restituisci migliore
```

* Il risultato è il valore migliore toccato lungo la strada, non quello dell'ultimo livello.
* A parità di punteggio restano le posizioni generate per prime, cioè decide l'ordine delle regole.
* Una mossa che scopre uno scarto non ricordato conta nel massimo ma non viene espansa.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Fascio
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

7q −3300, 5f −3200, 5p −3200, scelta 5f, con profondità 1, 2 e 3.

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  r [label="scarti: 6q\n35 carte"];
  a [label="7q\n−3400"]; a1 [label="8q\n−3300"];
  b [label="5f\n−3400"]; b1 [label="4q\n−3300"]; b2 [label="5p\n−3200"];
  c [label="5p\n−3400"]; c1 [label="4q\n−3300"]; c2 [label="5f\n−3200"];
  r -> a -> a1; r -> b -> b1 -> b2; r -> c -> c1 -> c2;
}
```

Qui il fascio non taglia nulla. In 500 partite intere con profondità 2 il taglio è avvenuto in 4 139 livelli su 40 042 (circa 10 %), con un massimo di 22 figli in un livello.

## Costo

Al più circa *m* × 4*d* × 5 × *b* posizioni per decisione (*m* mosse candidate): **lineare** in *d*. Il limite di 25 000 è unico e le mosse lo consumano nell'ordine.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| GIO·2 | 1,2 % | 8,27 | 3 | 0,005 |
| BEA·1 | 2,6 % | 7,75 | 6 | 0,013 |
| BEA·2 | 3,0 % | 7,54 | 8 | 0,012 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori beam --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Arriva lontano con un costo prevedibile e poca memoria.

**Limiti.**

* Le mosse che «preparano» senza migliorare subito sono le prime a essere tagliate.
* Nel Golf, a tallone coperto, i figli di uno stesso livello hanno lo stesso punteggio: oltre i 5 restano i primi generati, non i più promettenti.
* Nella finestra della partita si vedono solo le mosse candidate: `Fascio` non registra le posizioni interne.

## Per studiare ancora

1. Portare `LARGHEZZA` a 1 e poi a 50.
2. Aggiungere al punteggio del Golf un premio per le carte subito giocabili: il taglio migliora?
