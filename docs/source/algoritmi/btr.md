# BTR — BT con rollout alle foglie

| | |
|---|---|
| Sigla e identificativo | `BTR`, `bt_rollout` |
| Classe | `BTRollout` (estende `BTOrdinato`) |
| Famiglia | backtracking + continuazione avida |
| Parametri | profondità *d*; rollout di al più 30 mosse, o 6 senza miglioramenti |
| Memoria | come BTO |
| Casualità | nessuna |
| Regole del pilota | sì |

## L'idea

BTO, arrivato a profondità *d*, giudica la posizione con il punteggio così com'è. BTR invece da lì **continua a giocare in modo avido** (sempre la mossa col miglior punteggio immediato) e usa il punteggio migliore toccato. Vede più lontano senza allargare l'albero.

## Dove sta nel programma

Cambia solo l'attributo `rollout`: in `_cerca` la foglia chiama `continuazione_avida`, la stessa funzione usata da ROL. Chiamate, interfaccia col gioco e oggetto `Ricerca` sono comuni a tutti: vedi [Le parti comuni](comune.md).

## L'algoritmo

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  p0 [label="albero di BTO fino a profondità d"];
  p1 [label="alla foglia: scegli la mossa col miglior punteggio immediato"];
  p2 [label="ripeti fino a 30 mosse, o 6 senza miglioramenti"];
  p3 [label="il valore della foglia è il punteggio migliore toccato"];
  p0 -> p1 -> p2 -> p3;
}
```

```text
AVIDA(passi = 30, pazienza = 6):
    ripeti al più `passi` volte:
        scegli la mossa verso una posizione nuova col punteggio più alto
        se non ce n'è: esci
        giocala; aggiorna migliore
        se sono `pazienza` mosse senza miglioramenti: esci
    rimetti la posizione com'era; restituisci migliore
```

* Le posizioni provate dal rollout contano nel budget di 25 000.
* Le pescate da un tallone ignoto non vengono mai giocate.

## Il codice

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: continuazione_avida
```

## Un esempio vero: Golf, mazzo 37

In cima agli scarti il 6 di quadri; si possono giocare 7q, 5f o 5p ([la posizione](comune.md#la-posizione-degli-esempi)).

Già con profondità 1 BTR vale 7q −3300, 5f −3200, 5p −3200 e gioca 5f: quello che GIO e BTO vedono solo a profondità 3. Con profondità 2 e 3 i valori non cambiano.

## Costo

Albero di BTO più, per ogni foglia, fino a 30 × *b* posizioni.

## Quanto rende

Golf, 500 mazzi uguali per tutti (semi 0–499), «Sbircia il tallone» spento.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| BTO·1 | 0,6 % | 9,29 | 1 | 0,005 |
| BTR·1 | 3,0 % | 7,69 | 5 | 0,010 |
| BTR·2 | 2,8 % | 7,69 | 6 | 0,013 |

Per rifare le misure:

```bash
.venv/bin/python -m tools.confronta_bt S_Golf_wiz --motori bt_rollout --profondita 1,2 --partite 500 --sbircia no
```

## Pregi e limiti

**Pregi.** Orizzonte lungo a basso costo: utile quando servono mosse di preparazione.

**Limiti.**

* Se la continuazione avida sbaglia strada, il valore inganna.
* Più lento del motore standard.

## Per studiare ancora

1. Cambiare `pazienza` da 6 a 2 e a 20.
2. BTR·1 e ROL usano la stessa continuazione: in che cosa differiscono?
