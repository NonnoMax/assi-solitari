# PIM — Determinizzazione (PIMC)

| | |
|---|---|
| Sigla e identificativo | `PIM`, `pimc` |
| Classe | `Determinizzazione` (estende `BTOrdinato`) |
| Famiglia | Perfect Information Monte Carlo |
| Parametri | profondità *d*; 4 mondi |
| Memoria | memoria separata per i mondi |
| Casualità | rimescolamento seminato dal mazzo |
| Regole del pilota | sì |

## L'idea

Non sapendo l'ordine del tallone, se ne **immaginano 4**: in ciascuno si cerca con BTO a carte scoperte, e la mossa vale la media. Così si ragiona oltre le pescate senza barare.

## Dove sta nel programma

Il codice è di due attributi, `mondi = 4` e `sempre_mondi = True`; il lavoro lo fanno `Motore.valuta`, `valuta_nei_mondi` e `Ricerca.determinizza`. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [label="per ogni mossa"];
  b [label="rimescola le carte ignote"];
  c [label="fai la mossa, cerca con BTO"];
  d [shape=diamond, label="4 mondi?"];
  e [label="valore = media"];
  a -> b -> c -> d; d -> b [label="no"]; d -> e [label="sì"];
}
```

```text
per ogni mossa:
    per 4 mondi: rimescola le carte ignote; v ← BTO dopo la mossa
    valore ← media dei v
```

* **Con «Sbircia il tallone» acceso PIM non rimescola**: `n_mondi` vale 4 solo se ci sono carte ignote, e con l'opzione accesa non ce ne sono (a parte gli scarti non ricordati). Gioca allora come BTO. La descrizione del motore nel programma dice invece che non usa mai l'ordine vero del tallone.
* Limite noto del metodo: in ogni mondo la ricerca «sa» le carte (*strategy fusion*).

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Determinizzazione
```

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Motore.n_mondi
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

Stessi valori di BTO (−3400; −3300; −3300 / −3200 / −3200 alle profondità 1, 2, 3): la pescata non è tra le mosse e il punteggio conta solo le carte delle colonne. Sui 500 mazzi delle misure PIM·2 dà lo stesso risultato di BTO·2 mazzo per mazzo, a opzione accesa e spenta: il Golf non permette di distinguerli.

## Costo

Circa 4 volte BTO.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |
| PIM·1 | 0,6 % | 9,29 | 1 | 0,008 |
| PIM·2 | 1,2 % | 8,27 | 3 | 0,007 |

Con «Sbircia il tallone» **acceso** (PIM coincide con BTO):

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |
| PIM·2 | 1,2 % | 8,27 | 3 | 0,010 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori pimc --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Guarda oltre le pescate senza conoscere il vero ordine (a opzione spenta).

**Limiti.**

* Più lento di BTO.
* Può preferire mosse buone solo a carte note.

## Per studiare ancora

1. Portare `mondi` a 1 e a 20.
