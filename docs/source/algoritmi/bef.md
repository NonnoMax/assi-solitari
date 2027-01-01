# BEF — Best-first

| | |
|---|---|
| Sigla e identificativo | `BEF`, `best_first` |
| Classe | `MigliorePrima` |
| Famiglia | ricerca guidata da coda con priorità |
| Parametri | al più 300 × *d* espansioni per mossa |
| Memoria | nessuna tra le decisioni |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

Tiene in un elenco tutte le posizioni trovate e non ancora sviluppate, e sviluppa **sempre quella col punteggio più alto**, a qualunque distanza sia. Segue fino in fondo le strade promettenti e torna indietro quando si spengono.

## Dove sta nel programma

Ridefinisce `valuta_posizione`; usa `heapq`. Ha `dividi_limite`: le 25 000 posizioni si dividono tra le mosse candidate. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [label="coda = [posizione]"];
  b [shape=diamond, label="coda vuota, vittoria\no budget finito?"];
  c [label="estrai la posizione col punteggio più alto"];
  d [label="genera i figli nuovi,\naggiorna migliore, mettili in coda"];
  z [shape=oval, label="restituisci migliore"];
  a -> b; b -> c [label="no"]; c -> d -> b; b -> z [label="sì"];
}
```

```text
coda ← {posizione}
finché coda non vuota e budget disponibile:
    p ← estrai il massimo
    per ogni figlio nuovo q di p:
        migliore ← max(migliore, valore(q)); metti q in coda
```

* Senza un limite superiore garantito sul punteggio non è un A\*: non taglia rami.
* A parità di punteggio esce la posizione trovata prima.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: MigliorePrima
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

A tallone coperto: 7q −3300, 5f −3200, 5p −3200, scelta 5f (11 posizioni). Con «Sbircia il tallone» acceso e *d* = 1: 7q −1500, 5f −1600, 5p −1600, scelta 7q (799 posizioni).

## Costo

Lineare nel budget; in memoria restano coda e posizioni viste della mossa in esame.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BEA·2 | 3,0 % | 7,54 | 8 | 0,012 |
| BEF·1 | 3,2 % | 7,43 | 13 | 0,017 |
| BEF·2 | 3,2 % | 7,42 | 14 | 0,024 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori best_first --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Non scarta per sempre nessuna strada: la riprende se le altre si rivelano peggiori.

**Limiti.**

* Dipende molto dal punteggio.
* La coda può diventare grande.
* Come BEA, non registra le posizioni interne per la finestra.

## Per studiare ancora

1. Confrontare BEF e BEA a parità di posizioni per mossa.
