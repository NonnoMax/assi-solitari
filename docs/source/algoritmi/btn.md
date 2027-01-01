# BTN — BT che non sbircia il tallone

| | |
|---|---|
| Sigla e identificativo | `BTN`, `bt_onesto` |
| Classe | `BTOnesto` (estende `BTOrdinato`) |
| Famiglia | backtracking |
| Parametri | profondità *d* |
| Memoria | come BTO |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

Una persona non sa quale carta uscirà dal tallone. BTN è BTO con un vincolo in più: **non guarda mai oltre una pescata**, anche se l'opzione «Sbircia il tallone» è accesa. Confrontarlo con BTO a opzione accesa misura quanto vale quell'informazione nascosta.

## Dove sta nel programma

Tutto il codice è un attributo: `onesto = True`. Lo leggono `Motore.valuta`, `_figli` e le continuazioni tramite `r.foto(self.onesto)`. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [label="mossa nell'albero di BTO"];
  b [shape=diamond, label="pesca dal tallone?"];
  c [label="vale il punteggio di partenza\n(non si guarda oltre)"];
  d [label="si continua a cercare"];
  a -> b; b -> c [label="sì"]; b -> d [label="no"];
}
```

```text
come BTO, ma una pescata è sempre una foglia che vale il punteggio di partenza
```

* Con «Sbircia il tallone» spento (il predefinito) è **identico** a BTO.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: BTOnesto
```

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: foto
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

Valori identici a BTO: −3400 (tutte), −3300 (tutte), poi −3300 / −3200 / −3200 alle profondità 1, 2, 3, anche con l'opzione accesa: in questa posizione la pescata non è tra le mosse.

## Costo

Uguale o minore di BTO: i rami dopo le pescate non vengono esplorati.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |
| BTN·2 | 1,2 % | 8,27 | 3 | 0,005 |

Con «Sbircia il tallone» **acceso**:

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |
| BTN·2 | 1,2 % | 8,27 | 3 | 0,009 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori bt_onesto --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Percentuali più vicine a quelle di un giocatore vero.

**Limiti.**

* Vince meno di chi sbircia.
* Le carte coperte nelle colonne (per esempio nel Klondike) si vedono comunque quando una mossa le scopre.

## Per studiare ancora

1. Ripetere il confronto su un gioco senza tallone: che cosa ci si aspetta?
