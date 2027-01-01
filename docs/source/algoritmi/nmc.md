# NMC — Nested Monte Carlo Search

| | |
|---|---|
| Sigla e identificativo | `NMC`, `nmcs` |
| Classe | `Annidato` (estende `MonteCarlo`) |
| Famiglia | Monte Carlo annidato (Cazenave) |
| Parametri | livello 1, o 2 se *d* ≥ 3; al più 25 passi per livello, partite di 30 mosse |
| Memoria | nessuna |
| Casualità | seminato dal mazzo |
| Regole del pilota | **no** |

## L'idea

Una partita a caso è un giocatore debole. NMC lo rafforza: a ogni passo prova **tutte le mosse**, giudica ciascuna con una partita a caso e gioca la migliore (livello 1). Al livello 2 il giudice è a sua volta un giocatore di livello 1.

## Dove sta nel programma

Ridefinisce `valuta_posizione` e `n_mondi` (3 a tallone coperto); divide il limite di posizioni tra le mosse. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [shape=oval, label="annidato(livello)"];
  b [shape=diamond, label="livello 0?"];
  c [label="partita a caso"];
  d [label="per ogni mossa: annidato(livello - 1)"];
  e [label="gioca la migliore"];
  f [shape=diamond, label="25 passi, vittoria,\nbudget o nessuna mossa?"];
  z [shape=oval, label="punteggio migliore"];
  a -> b; b -> c [label="sì"]; c -> z; b -> d [label="no"]; d -> e -> f; f -> d [label="no"]; f -> z [label="sì"];
}
```

```text
ANNIDATO(liv):
    se liv = 0: una partita a caso di 30 mosse
    ripeti al più 25 volte:
        gioca la mossa col valore ANNIDATO(liv − 1) più alto
```

* La profondità ha solo due effetti: 1 e 2 sono identiche; da 3 in su si usa il livello 2.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Annidato
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

| Profondità | 7q | 5f | 5p | Scelta | Posizioni |
|---|---|---|---|---|---|
| 1 e 2 | −1600 | −1600 | −1600 | 7q | 1809 |
| 3 | −1500 | −1600 | −1600 | 7q | 23507 |

## Costo

Cresce di un fattore circa (mosse × lunghezza) per ogni livello.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| MCA·2 | 14,0 % | 4,03 | 288 | 0,463 |
| NMC·1 | 14,4 % | 3,48 | 516 | 0,802 |
| NMC·2 | 14,4 % | 3,48 | 516 | 0,797 |
| NMC·3 | 23,0 % | 2,90 | 6258 | 6,788 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori nmcs --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Tra i metodi forti per i giochi a un giocatore.

**Limiti.**

* Tra i più lenti.
* Il livello 2 è frenato dal limite di posizioni nei giochi con molte mosse.

## Per studiare ancora

1. Verificare che NMC·1 e NMC·2 diano risultati identici.
