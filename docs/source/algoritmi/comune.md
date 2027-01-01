# Le parti comuni

## Dall'applicazione al motore

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  analisi [label="Analisi\nGameEngine.run"];
  classe [label="classe_con_motore → usa_motore\nsostituisce gioca() del gioco"];
  mano [label="«Gioca una partita…» e confronto motori\nui/gioca_partita.py, tools/confronta_bt.py"];
  player [label="GiocatoreAutomatico.decidi\nui/gioco_automatico.py"];
  valuta [label="Motore.valuta\nun valore per ogni mossa legale"];
  posiz [label="valuta_posizione\nl'algoritmo del motore"];
  pilota [label="_regole_pilota\npescata forzata, strada più corta"];
  gioco [label="Gioco (file in giochi/)"];
  analisi -> classe [label="params['_motore']"]; classe -> player; mano -> player;
  player -> valuta [label="mosse legali"]; valuta -> posiz [label="per ogni mossa"];
  player -> pilota [label="dopo la scelta"]; posiz -> gioco [style=dashed, label="API dei motori"];
}
```

Un motore **non conosce le regole** di nessun solitario: riceve una posizione e restituisce un
numero. La scelta (la prima tra le mosse col valore più alto) la fa `GiocatoreAutomatico`.
Fanno eccezione GIO, che usa il `_valuta` del gioco, e IDD e UCT, che ridefiniscono l'intera
`valuta`.

## Che cosa si chiede al gioco

| Metodo del gioco | A che serve |
|---|---|
| `_mosse_da_stato(None)` | mosse legali, in ordine di priorità delle regole |
| `_applica_mossa(None, mossa)` | esegue una mossa |
| `_salva()` / `_ripristina(s)` | fotografa e ripristina la posizione |
| `_chiave_posizione()` | identifica la posizione (doppioni) |
| `_punteggio()` | quanto è buona (più alto è meglio) |
| `_risultato()` | 0 = vinta |
| `_carte_tallone()` | carte coperte rimaste |

## L'oggetto `Ricerca`

| Campo o metodo | Significato |
|---|---|
| `r.g` | il gioco |
| `r.lookahead` | la profondità *d* |
| `r.viste` | posizioni già attraversate (mai ripetute) |
| `r.memo` | memoria del motore |
| `r.caso` | generatore casuale seminato dal mazzo |
| `r.casuale(m)` | la mossa ha un effetto casuale |
| `r.foto()` / `r.svela()` | la mossa ha scoperto una carta che il giocatore non conosce? |
| `r.valore()` | punteggio, o `VITTORIA` |
| `r.esplorate`, `r.finita()` | posizioni consumate e limite (25 000 per decisione) |
| `r.apri()` / `r.chiudi()` | registrano l'esplorazione mostrata nella finestra della partita |

## Il giro sulle mosse

```{literalinclude} ../../../core/motori_bt.py
:language: python
:pyobject: Motore.valuta
```

## Le regole del pilota

```{include} ../../meccanismi_BT.md
:start-after: "### La parte comune: il «pilota»"
:end-before: "## I motori"
```

Il codice delle regole 4 e 5:

```{literalinclude} ../../../ui/gioco_automatico.py
:language: python
:pyobject: GiocatoreAutomatico._regole_pilota
```

## Carte coperte: le opzioni «Sbircia»

### «Sbircia il tallone»

```{include} ../../meccanismi_BT.md
:start-after: "### «Sbircia il tallone» (menu Opzioni, spento in partenza)"
:end-before: "### «Sbircia gli scarti»"
```

### «Sbircia gli scarti»

```{include} ../../meccanismi_BT.md
:start-after: "### «Sbircia gli scarti» (menu Opzioni, spento in partenza)"
:end-before: "### `bt_onesto`"
```

## La posizione degli esempi

Golf: si scartano dalle 7 colonne le carte di valore immediatamente superiore o inferiore a quella
in cima agli scarti; il punteggio è −100 per carta rimasta nelle colonne. Mazzo di seme 37, in cima
agli scarti il **6 di quadri**. Carte: valore + seme (c cuori, q quadri, f fiori, p picche).

| Colonna | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|
| dal fondo | 10q | Qp | 2c | Kq | 6p | 5c | 3f |
| | 10c | 3c | 2p | Qc | 9c | 2q | Qf |
| | 8p | Kf | 3q | 4c | 9f | Qq | 1q |
| | 6f | 3p | 1c | 1f | 7p | 4f | 2f |
| scoperta | **8q** | **7q** | **4q** | **5f** | **5p** | **Kc** | **Jf** |

## Tutti i motori a confronto

Golf, 500 mazzi (semi 0–499), «Sbircia il tallone» spento, misure del 30/12/2026 con più
confronti in parallelo (i tempi sono indicativi). Valgono per questo gioco, non per tutti i solitari.
Sui singoli mazzi, a profondità 2, BTO, BTN, BTS e PIM danno gli stessi risultati di GIO.

| Motore | Vinte | Carte rimaste (media) | Posizioni per mossa | Secondi per partita |
|---|---|---|---|---|
| GIO·1 | 0,6 % | 9,29 | 2 | 0,003 |
| GIO·2 | 1,2 % | 8,27 | 3 | 0,005 |
| GIO·3 | 1,6 % | 8,13 | 4 | 0,006 |
| BTO·2 | 1,2 % | 8,27 | 3 | 0,006 |
| BTR·2 | 2,8 % | 7,69 | 6 | 0,013 |
| BTN·2 | 1,2 % | 8,27 | 3 | 0,005 |
| BTS·2 | 1,2 % | 8,27 | 3 | 0,006 |
| TUR·2 | 3,2 % | 7,43 | 13 | 0,017 |
| IDD·2 | 3,2 % | 7,43 | 180 | 0,301 |
| BEA·2 | 3,0 % | 7,54 | 8 | 0,012 |
| BEF·2 | 3,2 % | 7,42 | 14 | 0,024 |
| RIS | 3,2 % | 7,42 | 15 | 0,028 |
| MCA·2 | 14,0 % | 4,03 | 288 | 0,463 |
| UCT·2 | 8,0 % | 4,69 | 1770 | 2,240 |
| NMC·2 | 14,4 % | 3,48 | 516 | 0,797 |
| ROL | 7,6 % | 4,84 | 39 | 0,053 |
| PIM·2 | 1,2 % | 8,27 | 3 | 0,007 |
| PRI | 0,6 % | 9,29 | 1 | 0,003 |
| CAS | 1,0 % | 9,27 | 1 | 0,003 |

## Come si confrontano due motori

```{include} ../../meccanismi_BT.md
:start-after: "## Il confronto"
:end-before: "## Altri BT possibili"
```

## Che cosa resta possibile

Altri motori si possono aggiungere come nuove classi in `core/motori_bt.py`: un A\* vero con un
limite superiore garantito del punteggio, chiavi compatte (Zobrist) e regole di dominanza per il
risolutore, ISMCTS (un solo albero per tutti i mondi), la determinizzazione anche delle carte
coperte nelle colonne, una funzione di valutazione appresa dai confronti.
