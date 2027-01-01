# MCA — Monte Carlo piatto

| | |
|---|---|
| Sigla e identificativo | `MCA`, `montecarlo` |
| Classe | `MonteCarlo` |
| Famiglia | simulazione a caso |
| Parametri | 5 × *d* partite per mossa, di al più 40 mosse |
| Memoria | nessuna |
| Casualità | generatore seminato dal mazzo (riproducibile) |
| Regole del pilota | **no** |

## L'idea

Per giudicare una mossa la si prova e poi si continua **a caso** molte volte. Conta quante volte si vince e, per le altre, fin dove si arriva in media. Non dipende molto da quanto è fine il punteggio.

## Dove sta nel programma

Ridefinisce `valuta_posizione`, `n_mondi` e `testo` («vince 30 % · media −450»). `regola_pesca = False`: i suoi valori non sono punteggi, quindi niente pescata forzata. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [label="per ogni mossa candidata"];
  b [label="gioca mosse a caso (max 40)\nverso posizioni nuove"];
  c [label="annota: vinta? punteggio migliore"];
  d [shape=diamond, label="fatte 5·d partite?"];
  e [label="valore = quota vittorie × 1 000 000 + media"];
  a -> b -> c -> d; d -> b [label="no"]; d -> e [label="sì"];
}
```

```text
per 5·d volte:
    gioca a caso dalla posizione, al più 40 mosse; rimetti a posto
valore ← (vinte / n) · 1 000 000 + media dei punteggi delle non vinte
```

* La quota di vittorie pesa molto più del punteggio: si confronta prima quella.
* A tallone coperto ogni partita si gioca in un «mondo» con il tallone rimescolato; la media è allora fatta su tutti i mondi (una vittoria vale 1 000 000).

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: MonteCarlo
```

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Ricerca.determinizza
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

| Profondità | 7q | 5f | 5p | Scelta |
|---|---|---|---|---|
| 1 | −1680 | −1760 | −1740 | 7q |
| 2 | −1680 | −1750 | −1800 | 7q |
| 3 | −1680 | −1747 | −1747 | 7q |

Valori medi di partite giocate fino a 40 mosse, pescate comprese: per questo sono molto più alti di quelli delle ricerche ad albero.

## Costo

*m* × 5*d* × 40 mosse per decisione, ciascuna con la generazione di tutte le alternative.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| GIO·2 | 1,2 % | 8,27 | 3 | 0,005 |
| MCA·1 | 11,4 % | 4,22 | 144 | 0,250 |
| MCA·2 | 14,0 % | 4,03 | 288 | 0,463 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori montecarlo --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Guarda fino in fondo anche oltre le pescate, senza conoscere il tallone.

**Limiti.**

* Rumoroso con poche partite.
* Gioca a caso: sottovaluta le mosse che richiedono precisione.

## Per studiare ancora

1. Portare a 50 le partite per mossa: la scelta si stabilizza?
