# BTO — BT con memoria e ordinamento delle mosse

| | |
|---|---|
| Sigla e identificativo | `BTO`, `bt_ordinato` |
| Classe | `BTOrdinato` |
| Famiglia | ricerca in profondità (backtracking) |
| Parametri | profondità *d* |
| Memoria | per tutta la partita, chiave (posizione, profondità) |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

Come GIO esplora in profondità, con due accorgimenti: prova **per prime le mosse che danno subito il punteggio migliore** e si ferma appena trova una vittoria. Ha anche il limite di 25 000 posizioni per decisione. È la base da cui derivano BTR, BTN, BTS, IDD, RIS e PIM.

## Dove sta nel programma

Ridefinisce `valuta_posizione`, che chiama `_cerca` con profondità *d* − 1. `_figli` genera e ordina le mosse. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [shape=oval, label="_cerca(n)"];
  v [shape=diamond, label="vittoria?"];
  l [shape=diamond, label="n = 0 o budget finito?"];
  m [shape=diamond, label="in memoria?"];
  f [label="mosse ordinate per punteggio immediato"];
  e [label="prova la prossima mossa:\n_cerca(n - 1), tieni il massimo"];
  t [shape=diamond, label="vittoria trovata\no mosse finite?"];
  s [label="salva in memoria"];
  z [shape=oval, label="restituisci"];
  a -> v; v -> z [label="sì"]; v -> l [label="no"]; l -> z [label="sì: punteggio"]; l -> m [label="no"];
  m -> z [label="sì"]; m -> f [label="no"]; f -> e -> t; t -> e [label="no"]; t -> s [label="sì"]; s -> z;
}
```

```text
_cerca(n):
    se vittoria, o n = 0, o budget finito: restituisci il punteggio
    se (chiave, n) in memoria: restituiscila
    migliore ← punteggio
    per ogni mossa, dalla più promettente:
        v ← punteggio di partenza      se la mossa è casuale o pesca una carta ignota
            punteggio raggiunto        se scopre uno scarto non ricordato
            _cerca(n − 1)              altrimenti
        migliore ← max(migliore, v); se è vittoria: interrompi
    memorizza migliore
```

* L'ordinamento non cambia il valore finale: serve a trovare prima la vittoria e tagliare.
* Quando il budget finisce, le posizioni non esplorate valgono il loro punteggio, ma i risultati delle posizioni sopra di esse finiscono lo stesso in memoria e possono essere riusati nelle decisioni successive come se fossero completi.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: BTOrdinato
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

| Profondità | 7q | 5f | 5p | Scelta | Posizioni |
|---|---|---|---|---|---|
| 1 | −3400 | −3400 | −3400 | 7q | 3 |
| 2 | −3300 | −3300 | −3300 | 7q | 6 |
| 3 | −3300 | −3200 | −3200 | 5f | 9 |

Stessi valori di GIO.

## Costo

Come GIO, con un limite superiore di 25 000 posizioni per decisione. L'ordinamento costa una generazione di mosse in più per nodo.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| GIO·2 | 1,2 % | 8,27 | 3 | 0,005 |
| BTO·1 | 0,6 % | 9,29 | 1 | 0,005 |
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori bt_ordinato --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Si ferma alla vittoria, ha un tetto di costo, registra l'esplorazione per la finestra della partita.

**Limiti.**

* Il taglio scatta solo su una vittoria: lontano dalla fine vale quanto GIO.
* I valori calcolati a budget esaurito restano in memoria.

## Per studiare ancora

1. Togliere l'ordinamento in `_figli`: cambiano le vittorie o solo le posizioni?
2. Perché in un gioco a un giocatore l'alpha-beta classico non taglia nulla?
