# TUR — DFS per turno + look-ahead tra i turni

| | |
|---|---|
| Sigla e identificativo | `TUR`, `per_turno` |
| Classe | `PerTurno` |
| Famiglia | ricerca in profondità a due livelli |
| Parametri | profondità *d* = numero di **pescate** da guardare avanti; `LIMITE_TURNO` = 400 |
| Memoria | chiave (posizione, turni) |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

Un **turno** è tutto ciò che si può fare senza pescare dal tallone. TUR esplora l'intero turno (entro 400 posizioni) e, per ogni pescata possibile, ripete il ragionamento sul turno successivo. La profondità non conta le mosse ma i turni.

## Dove sta nel programma

Ridefinisce `valuta_posizione`, che chiama `_turno`. Usa una pila esplicita dentro il turno e la ricorsione tra un turno e l'altro. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [label="pila = [posizione]"];
  b [label="estrai una posizione, aggiorna migliore"];
  c [shape=diamond, label="la mossa pesca?"];
  d [label="aggiungi alla pila\n(stesso turno)"];
  e [label="se restano turni:\n_turno(turni - 1)"];
  f [shape=diamond, label="pila vuota o vittoria?"];
  z [shape=oval, label="restituisci migliore"];
  a -> b -> c; c -> d [label="no"]; c -> e [label="sì, carta nota"]; d -> f; e -> f; f -> b [label="no"]; f -> z [label="sì"];
}
```

```text
_turno(turni):
    pila ← [posizione]
    finché pila non vuota:
        p ← estrai; migliore ← max(migliore, punteggio(p))
        per ogni mossa da p:
            pesca di carta ignota  → ignorata
            pesca di carta nota    → _turno(turni − 1), se turni > 0
            altra mossa            → in pila, se posizione nuova
```

* **Con «Sbircia il tallone» spento la profondità non ha effetto**: ogni pescata è ignorata, quindi la ricerca non passa mai al turno successivo. TUR·1, TUR·2, TUR·3 giocano allo stesso modo.
* Dentro il turno non c'è limite di lunghezza delle catene di mosse.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: PerTurno
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

| «Sbircia il tallone» | Profondità | 7q | 5f | 5p | Scelta |
|---|---|---|---|---|---|
| spento | 1, 2, 3 | −3300 | −3200 | −3200 | 5f |
| acceso | 1 | −3300 | −3200 | −3200 | 5f |
| acceso | 2 | −2200 | −2800 | −2800 | 7q |
| acceso | 3 | −1900 | −2700 | −2700 | 7q |

Sapendo che cosa uscirà, la scelta si rovescia.

## Costo

Per turno al più 400 posizioni; con *d* turni il costo cresce al più come 400^*d*^, entro le 25 000 per decisione.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| TUR·1 | 3,2 % | 7,43 | 13 | 0,021 |
| TUR·2 | 3,2 % | 7,43 | 13 | 0,017 |

Con «Sbircia il tallone» **acceso**:

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| TUR·1 | 3,2 % | 7,43 | 18 | 0,033 |
| TUR·2 | 4,6 % | 6,09 | 39 | 0,039 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori per_turno --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Sfrutta fino in fondo ciò che si può fare prima di pescare.

**Limiti.**

* Costoso se i turni sono lunghi.
* A tallone coperto il parametro profondità è inutile.

## Per studiare ancora

1. Abbassare `LIMITE_TURNO` a 20: in quali giochi si nota?
