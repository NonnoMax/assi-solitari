# Meccanismi di Backtracking — Giochi `S_*.py`

Documento di riferimento per i modelli BT elaborati e standardizzati.

---

## Modello 1 — DFS per-turno + look-ahead inter-turno
**Gioco:** `S_Aces_up`

### Struttura
```
_dfs_turno(tableau)  →  set di stati finali del turno
_bt(tableau, turni_rimasti, memo)  →  (carte_minime, colonne_vuote)
risolvi_turno(...)  →  (tableau_ottimo, path_mosse)
```

### Meccanismo
1. **DFS iterativa con stack esplicito** su tutte le sequenze di mosse
   del turno corrente (scarta + sposta). Deduplicazione con `set` locale
   per-turno — impedisce cicli senza overhead globale.
2. **Look-ahead inter-turno ricorsivo**: per ogni stato finale del turno,
   simula i turni successivi con `_bt()`.
3. **Memoization inter-turno**: chiave `(tableau_tuple, mazzo[:8], turni_rimasti)`.
   Le prime 8 carte del mazzo bastano perché rappresentano i prossimi 2 turni.
4. **Metrica**: minimizza `carte_rimaste`, a parità massimizza `colonne_vuote`.

### Quando usarlo
Giochi a **scoperta periodica** (N carte per turno): il turno forma un
sotto-problema ben delimitato. La DFS per-turno è esatta all'interno del
turno; il look-ahead gestisce l'orizzonte temporale.

---

## Modello 2 — BT ricorsivo + alpha-beta + memoization completa + rollout
**Gioco:** `S_Canfield`

### Struttura
```
_auto_base(stato)      →  stato (dopo mosse obbligatorie)
_rollout(stato)        →  score (simulazione greedy al foglio)
_bt(stato, depth, giri, alpha, beta, visited)  →  score
```

### Meccanismo
1. **Auto-moves**: ogni frame ricorsivo inizia applicando tutte le mosse
   obbligatorie (carte verso le basi). Riduce il branching factor reale.
2. **Early exit**: se `score >= soglia_vittoria` ritorna immediatamente.
3. **Memoization con chiave COMPLETA**: `basi + tableau + riserva + pozzo`.
   Chiave parziale (es. `last3`) causa false hit su stati con code identiche
   ma corpi diversi — errore della versione precedente.
4. **Cutoff → rollout**: a `depth == 0` esegue una simulazione greedy
   (basi prima, max 40 passi) invece di restituire l'euristica statica.
   Il rollout è un stima molto più accurata del valore foglio.
5. **Move ordering**: `*_BASE` → `TAB_TAB/RIS_TAB` → `GIRA` (per ultimo).
6. **Alpha-beta pruning**: taglia rami con `β ≤ α`.
7. **Cache con limite**: `max 50_000` entry; oltre questo soglia smette di
   salvare ma continua a girare (no clear, no crash).

### Quando usarlo
Giochi con **tableau strutturato + riserva + pozzo** (Canfield, FreeCell-like)
dove le mosse hanno effetti chiari e l'euristica da sola è insufficiente.

---

## Modello 3 — BT ricorsivo + alpha-beta + memo, stop pre-re-deal
**Gioco:** `S_Cavadenti`

### Struttura
```
_auto_base_stato(stato)           →  stato immutabile
_mosse_da_stato(stato)            →  lista mosse
_applica_mossa_stato(stato, m)    →  nuovo stato immutabile
_bt(stato, depth, alpha, beta, visited)  →  score
```

### Meccanismo
Identico al Modello 2, con una differenza critica:

**Il look-ahead si ferma prima del re-deal casuale.**

Il re-deal usa `random.shuffle()` — non è deterministico. Se il BT
attraversasse il re-deal, ogni ramo esplorerebbe distribuzioni diverse,
rendendo il confronto tra rami privo di significato.
La soluzione: il look-ahead valuta solo lo stato corrente con euristica
locale; il re-deal avviene nel game loop esterno come evento discreto.

Conseguenza: nessun `deepcopy` (la versione originale usava `deepcopy +
gioca()` ricorsivo, molto più lento). Lo stato è immutabile (tuple).

### Quando usarlo
Giochi con **ridistribuzione casuale** (re-deal, rimescolamento) che
interrompe la catena causale delle mosse.

---

## Modello 4 — BT puro + cache persistente per partita
**Giochi:** `S_Coppie`, `S_Piramide`

### Struttura
```
_bt(stato, depth, alpha, beta, visited)  →  score
```

### Meccanismo
1. **Cache dict persistente**: `visited` non viene mai svuotato durante la
   partita (a differenza della versione originale di `S_Coppie` che faceva
   `self._cache.clear()` a ogni mossa, buttando via tutto il lavoro).
   Gli stati sono riusabili tra mosse consecutive.
2. **Chiave = stato intero**: `tuple(tuple(r) for r in stato)`. Nessuna
   approssimazione parziale.
3. **Move ordering**: mosse che svuotano righe/slot prima (Coppie: coppie
   che liberano estremi; Piramide: coppie in righe alte).
4. **Alpha-beta pruning**.
5. **Nessun rollout**: il gioco ha un albero finito e abbastanza compatto
   da non richiedere stima al foglio.

**Differenza `S_Piramide`**: la rappresentazione dello stato è un
**array piatto di 28 slot** (invece di struttura annidata con `deepcopy`).
I blocchi vengono calcolati on-the-fly da `_blocchi(arr, r, c)`. Questo
elimina completamente il `deepcopy` dal ciclo interno.

### Quando usarlo
Giochi con **struttura a righe/griglia** e spazio degli stati moderato,
dove gli stessi stati si ripresentano spesso tra mosse consecutive
(es. eliminazione a coppie con poche mosse disponibili).

---

## Modello 5 — BT puro senza cache + move ordering
**Gioco:** `S_Stella`

### Struttura
```
_backtrack(stato, depth, stop_check)  →  score
```

### Meccanismo
**Nessuna memoization**: il BT è completamente stateless.

Il motivo: con 8 mazzetti da 12 carte ciascuno + 8 slot di cornice,
la chiave di stato è enorme. Le collisioni di cache sono rarissime
(quasi sempre miss), l'hashing costa più del risparmio, e la memoria
si riempie in poche mosse costringendo a `clear()` continui.

Ottimizzazioni mantenute:
1. **Move ordering**: `M_TO_A` e `CO_TO_A` (verso le basi) esaminate
   per prime. Il `best` viene trovato presto nei rami più promettenti,
   permettendo di ignorare implicitamente i rami peggiori — effetto
   pruning senza alpha-beta esplicito.
2. **Stop check a ogni frame ricorsivo**: permette di interrompere
   il BT quando l'utente ferma la partita o il timeout scatta.
3. **Filtro CO_TO_CO**: le mosse cornice→cornice reversibili (A→B e B→A
   entrambe legali) sono escluse dalla generazione — impediscono cicli
   infiniti senza apportare valore strategico.

### Quando usarlo
Giochi con **spazio degli stati molto grande** (molte pile, molte carte)
dove la cache produce overhead netto negativo. Il move ordering da solo
garantisce una qualità decisionale sufficiente con `LOOKAHEAD` basso (2-3).

---

## Tabella comparativa

| Modello | Gioco | Cache | Alpha-beta | Rollout | Auto-moves | Stop pre-evento |
|---------|-------|-------|-----------|---------|-----------|----------------|
| 1 DFS per-turno | Aces_up | inter-turno (chiave ridotta) | — | — | — | — |
| 2 BT + AB + rollout | Canfield | completa (50k) | ✓ | ✓ | ✓ | — |
| 3 BT + AB + stop | Cavadenti | completa (50k) | ✓ | — | ✓ | re-deal |
| 4 BT + cache persistente | Coppie, Piramide | per partita (50k) | ✓ | — | — | — |
| 5 BT puro + ordering | Stella | — | — | — | — | — |

---

## Principi generali emersi

**Chiave cache**: deve essere **completa** (tutto lo stato rilevante).
Chiavi parziali (last3, hash ridotto) causano false hit che portano a
decisioni errate.

**Cache vs overhead**: la cache aiuta solo se la probabilità di hit è
alta. Con spazio degli stati > 10^10 (Stella), il costo dell'hashing
supera il risparmio. Misurare prima di aggiungere memoization.

**Rollout vs euristica statica**: per giochi con molte mosse "neutre"
(che non cambiano il punteggio immediato), il rollout greedy al foglio
è molto più informativo dell'euristica statica.

**Auto-moves**: forzare le mosse obbligatorie prima di ogni frame
riduce il branching factor reale e rende la cache più efficiente
(stati canonici equivalenti collassano in uno solo).

**Cache lifetime**: non svuotare la cache a ogni mossa reale.
Gli stati sono riusabili tra mosse consecutive — ogni reset butta via
lavoro già fatto per stati che si ripresentano identici.

---

# Parte seconda — I motori generici e il confronto

## I modelli 1–5 valgono per ogni gioco S_?

**Così come sono scritti, no.** Ognuno vive dentro il suo gioco: lavora sulle strutture di
quel gioco (`tableau`, `mazzo_rimanente`, l'array dei 28 slot della Piramide…), con le sue
mosse e il suo punteggio. Nel wizard i cinque modelli compaiono come **schemi** con parti
«DA COMPLETARE» (`_dfs_turno`, `_auto_moves`, `_score`, `_mosse`…): nessun gioco del wizard
li usa e non funzionano senza scrivere codice.

**I meccanismi invece sono generali.** Tutti i giochi del wizard hanno le stesse funzioni:

| Funzione | Cosa fa |
|---|---|
| `_mosse_da_stato(None)` | le mosse legali, nell'ordine delle regole (= priorità) |
| `_applica_mossa(None, m)` | fa la mossa sul gioco |
| `_salva()` / `_ripristina(s)` | fotografia della posizione e ritorno |
| `_chiave_posizione()` | la posizione come tupla: posizioni già viste, memoria |
| `_punteggio()` | la valutazione (più alta è meglio) |
| `_risultato()` | 0 = vittoria (di solito le carte rimaste) |
| `_carte_tallone()` | carte nel tallone coperto: se cambia, la mossa ha pescato |

Su queste funzioni i meccanismi dei modelli 1–5 sono riscritti **una volta sola** in
`core/motori_bt.py`, e ogni motore funziona con ogni gioco S_ del wizard. Così si può
studiare l'effetto del BT a parità di gioco e di mazzi: Strumenti → «Confronta motori BT…»
(`ui/finestra_confronto_bt.py`) o `.venv/bin/python -m tools.confronta_bt <gioco>`.
I giochi S_ scritti a mano (S_Coppie, S_Canfield…) restano con il loro solutore: non hanno
le funzioni di mossa standard. Le loro versioni `_wiz` sì.

### La parte comune: il «pilota»

Tutti i motori sono guidati dallo stesso ciclo (`ui/gioco_automatico.py::GiocatoreAutomatico`,
identico al `gioca()` generato):

1. si elencano le mosse legali; quelle che portano a una **posizione già vista nella
   partita** sono escluse (niente cicli: spostare avanti e indietro la stessa carta);
2. il motore dà un **valore** a ogni mossa rimasta;
3. si sceglie la mossa col valore più alto; **a parità vince la prima nell'ordine delle
   regole** (l'ordine delle regole nel wizard è quindi una vera scelta strategica);
4. **niente rinvii**: se da `PESCA_DOPO` (3) mosse non c'è un nuovo record ma una mossa
   porta oltre il record entro l'orizzonte, tra le mosse che valgono quanto la migliore si
   sceglie quella che ci arriva in meno mosse (`_piu_vicina`). Senza questa regola un
   miglioramento che resta a portata qualunque cosa si faccia veniva rimandato per sempre
   (a parità vince la prima mossa, e una mossa neutra lo lascia sempre a portata);
5. **pescata forzata**: se da `PESCA_DOPO` mosse non c'è un nuovo record e si è *fermi*
   (nessuna mossa migliora la posizione attuale o, dopo `GIRO_A_VUOTO` (30) mosse, nessuna
   supera il record) si pesca dal tallone invece di spostare carte a vuoto. Se per pescare
   non ci devono essere pile vuote (Spider: «nessuna_pila_vuota») prima si riempiono, una
   dopo l'altra, e poi si pesca. Le regole 4 e 5 valgono solo per i motori i cui valori
   sono punteggi: non per «prima mossa», «a caso», Monte Carlo;
6. **resa**: dopo `STALLO` (300) mosse senza un nuovo record di punteggio la partita è
   bloccata.

La regola 4 e la soglia `GIRO_A_VUOTO` sono del dicembre 2026 (difetto 14 del giro di
prove: in S_Spider1seme_wiz il gioco spostava sequenze avanti e indietro per 300 mosse con
colonne vuote e il tallone ancora pieno, senza mai scoprire la carta a portata né
riempire le colonne per distribuire). I giochi generati prima (senza `_piu_vicina`)
hanno solo la pescata forzata quando nessuna mossa migliora la posizione, e il giocatore
automatico gioca con loro come il loro `gioca()`. Misura su 50 mazzi (semi 0–49):
S_Spider1seme_wiz a profondità 1 da 21 a 23 vittorie (media 45,2 → 43,9), a profondità 2
da 34 a 36 (24,2 → 21,6), nessuna partita persa con il tallone ancora pieno (prima 1 e 3);
S_Klondike_wiz rigenerato cambierebbe poco (profondità 1: 4 mazzi meglio e 1 peggio;
profondità 2: 6 meglio e 0 peggio); gli altri giochi S_ del wizard (Coppie, Piramide,
Aces up, Cavadenti, Stella, Crescent, Canfield) danno gli stessi risultati.

Quindi i motori differiscono **solo nel passo 2**. In più, per tutti i motori tranne quello
del gioco: le mosse di regole con effetto casuale (`mescola`, `ridistribuisci`) non si
esplorano oltre, e lo stato del generatore casuale del gioco (`_rng`) si rimette com'era
dopo ogni decisione, così la ricerca non cambia le carte che usciranno davvero.

### La funzione di valutazione

Il punteggio generato dal wizard (`_punteggio`) è
`−100 × risultato − 10 × carte coperte + 2 × coppie già in ordine` (le ultime due voci solo
se il gioco ha carte coperte o una regola di costruzione). **Tutti i motori lo usano**: un
motore cerca meglio o peggio, ma «meglio» è definito da questa funzione. Se il punteggio non
vede una risorsa del gioco, nessun motore la protegge. Esempio misurato: in Aces up il
punteggio conta solo le carte scartate; il motore «per turno» scarta il più possibile nel
turno e per farlo occupa le colonne vuote, che sono la risorsa decisiva, e così fa
**peggio** del look-ahead a 1 mossa (risultato medio 14,9 contro 11,5 su 10 mazzi).
Migliorare `_punteggio` del gioco (si può fare a mano) aiuta tutti i motori.

## I motori

Notazione: *b* = mosse legali per posizione (fattore di ramificazione), *d* = profondità.
Il valore di una posizione vinta è `VITTORIA` (10⁹), più di qualunque punteggio.

### `gioco` — Motore BT standard (look-ahead sulle regole)

È il `_valuta` scritto nel gioco dal wizard (modello `lookahead_regole`), quello delle
statistiche dell'Analizzatore. Per ogni mossa: il **miglior punteggio raggiungibile entro
d mosse** (massimo, non media: il giocatore sceglie). Ricerca in profondità completa fino a
*d*, con:

* **memoria** con chiave `(posizione, profondità rimasta)`, valida per tutta la partita
  (non si svuota tra una mossa e l'altra: principio «cache lifetime»);
* le posizioni del cammino corrente e quelle già viste nella partita non si rivisitano;
* nessun ordinamento, nessun taglio: costo *O(b^d)* nel caso peggiore, molto meno grazie
  alla memoria quando le mosse commutano (due spostamenti indipendenti in ordine diverso
  danno la stessa posizione).

Approssimazione nota: la memoria ignora il cammino, quindi un valore calcolato quando certe
posizioni erano escluse può essere riusato quando non lo sono più. È un'approssimazione
accettata (come nei modelli 2–4).

### `bt_ordinato` — BT + memoria + ordinamento (modelli 3 e 4: Cavadenti, Coppie, Piramide)

Stessa ricerca, più:

* **ordinamento delle mosse**: si provano prima le mosse col miglior valore immediato;
* **taglio alla vittoria**: appena un ramo vince, i fratelli non si esplorano (meglio della
  vittoria non c'è);
* **stop prima del caso**: una mossa casuale vale il punteggio della posizione, non si
  guarda oltre.

**Perché non alpha-beta.** I modelli 2–4 passano `alpha, beta` e tagliano con
`if beta <= alpha`, ma in un solitario c'è un solo giocatore che massimizza: nessuno
abbassa `beta`, che resta `+∞` (si parte da `float('inf')`), e il taglio non scatta mai.
Il codice è corretto ma l'alpha-beta non fa niente. Con un solo giocatore l'equivalente è
il **branch and bound**: si taglia un ramo se il suo *massimo possibile* non supera il
migliore già trovato. Serve un limite superiore garantito del punteggio; l'unico sempre
disponibile è la vittoria, ed è quello usato qui. Conseguenza pratica: `bt_ordinato` dà
quasi sempre gli **stessi valori** del motore standard (stessa ricerca completa a
profondità *d*); cambia la velocità quando ci sono vittorie a portata, e cambia il
comportamento nei giochi con mosse casuali.

### `bt_senza_memoria` — BT senza memoria (modello 5: Stella)

Come `bt_ordinato` senza memoria. Stessi valori (a parte l'approssimazione della memoria
detta sopra), più posizioni esplorate: serve a **misurare quanto lavoro risparmia la
memoria** (colonna «Posizioni/mossa» del confronto). Il modello 5 rinunciava alla memoria
perché in Stella le chiavi sono enormi e gli stati quasi mai ripetuti; il confronto dice se
è vero per un dato gioco.

### `bt_rollout` — BT + rollout alle foglie (modello 2: Canfield)

Alla profondità massima invece del punteggio statico si gioca una **continuazione avida**:
fino a 30 mosse, ogni volta quella col miglior valore immediato verso una posizione nuova,
fermandosi dopo 6 mosse senza miglioramenti; la foglia vale il miglior punteggio toccato.
Allunga l'orizzonte a basso costo (*b* × 30 valutazioni per foglia invece di *b^30*) e
risolve l'**effetto orizzonte**: mosse «neutre» (che preparano senza migliorare subito)
non valgono più come restare fermi. In S_Coppie_wiz, su 6 mazzi di prova, è passato da 2
a 6 vittorie rispetto al motore standard; dove la continuazione avida sbaglia può fare
peggio (S_Klondike_wiz: 1 vittoria contro 2 sugli stessi 6 mazzi). Sono prove piccole:
il confronto su molti mazzi dice quanto è vero. Il modello 2 forzava anche le «mosse obbligatorie» (`_auto_moves`, carte sulle
basi) all'inizio di ogni nodo: in generale non si sa quali mosse siano sicure (in Klondike
mandare una carta in base può togliere un appoggio), perciò qui non c'è.

### «Sbircia il tallone» (menu Opzioni, spento in partenza)

È l'opzione generale che decide se le ricerche possono usare l'ordine delle carte coperte
del tallone. **Spenta** (il predefinito):

* le ricerche ad albero (`gioco`, `bt_*`, `per_turno`, `iddfs`, `beam`, `best_first`,
  `risolutore`) trattano una pescata come una mossa casuale: vale la posizione da cui parte
  e non si guarda oltre (la carta che esce non si conosce prima). Per il motore standard
  lo fa `copri_tallone`, che avvolge il `_valuta` generato senza rigenerare i giochi;
* i motori Monte Carlo e il rollout (`montecarlo`, `mcts`, `nmcs`, `rollout`) giocano in
  **mondi** possibili: le carte coperte del tallone si rimescolano (determinizzazione),
  in quel mondo si gioca a carte scoperte, e si fa la media; anche `pimc` fa così.

**Accesa**: tutto come prima, con la «chiaroveggenza» spiegata per il motore `bt_onesto`: percentuali
ottimistiche rispetto a un giocatore umano. Il Log di ogni analisi dice quale si è usata.

### «Sbircia gli scarti» (menu Opzioni, spento in partenza)

Conta solo nei giochi con un **pozzo degli scarti riutilizzabile**, cioè rimesso nel
tallone da una regola `ricicla_*` (Klondike, Canfield). Spenta, la ricerca simula un
giocatore che **non ricorda** le carte del pozzo sotto quella in cima:

* giocare la carta in cima ne scopre un'altra: la mossa vale la posizione raggiunta, ma
  oltre non si guarda (come una pescata, la carta nuova è una sorpresa);
* dopo il primo riciclo il tallone è fatto di carte già viste ma non ricordate: le pescate
  sono ignote anche con «Sbircia il tallone» acceso;
* nei mondi della determinizzazione anche le carte del pozzo sotto la cima si rimescolano.

Con tutte e due le opzioni spente si gioca come una persona che vede solo le carte
scoperte; con tutte e due accese, come i solutori classici.

### `bt_onesto` — BT che non sbircia il tallone

Come `bt_ordinato`, ma **una pescata dal tallone è una foglia** anche con «Sbircia il
tallone» acceso (spento, è uguale a `bt_ordinato`). Tutti gli altri motori, e
anche i solutori scritti a mano (Aces up usa `mazzo_rimanente[:8]`), quando provano una
pescata conoscono la carta che esce davvero: giocano **con il tallone scoperto**
(«chiaroveggenza»). Un giocatore vero non lo sa. Il confronto `bt_ordinato` /
`bt_onesto` misura quanto vale questa informazione nascosta, cioè quanto le percentuali
delle statistiche sono ottimistiche rispetto a un giocatore umano perfetto. Limite: le
carte coperte nelle colonne (Klondike) si vedono ancora quando una mossa le scopre;
trattarle correttamente richiede la *determinizzazione* (vedi sotto).

### `per_turno` — DFS per turno + look-ahead tra i turni (modello 1: Aces up)

Un **turno** è tutto ciò che si può fare senza pescare. Dalla posizione dopo la mossa:
DFS iterativa (pila esplicita, al più 400 posizioni) su tutte le posizioni raggiungibili
senza pescare, deduplicate; per ogni pescata possibile, se restano turni, si ripete dal
turno dopo. Il valore è il massimo trovato; memoria con chiave `(posizione, turni)`.
Qui la **profondità conta i turni** (le pescate), non le mosse: con profondità 1 si
ottimizza il turno corrente per intero, con 2 anche il turno dopo la prossima pescata.
Esatto dentro il turno, cieco su ciò che il punteggio non misura (vedi Aces up sopra).
Costoso nei giochi con turni lunghi (Klondike: centinaia di posizioni per turno).

### `montecarlo` — Monte Carlo piatto

Per ogni mossa si giocano 5 × *d* continuazioni **a caso** (mosse verso posizioni nuove)
di 40 mosse; si conta quante arrivano alla vittoria e la media del miglior punteggio
toccato dalle altre. Valore = quota di vittorie × 10⁶ + media: conta prima la probabilità
di vincere, poi il punteggio («vince 30 % · media −450» nella lista delle mosse). Non
dipende dalla forma del punteggio quanto gli altri e vede lontano, ma è rumoroso: con
poche continuazioni la scelta oscilla. Il generatore è seminato dal mazzo: la stessa
partita dà le stesse scelte.

### `prima` e `casuale` — riferimenti

`prima`: la prima mossa, nell'ordine delle regole, verso una posizione nuova (come i giochi
D_): misura quanto vale **cercare** rispetto al solo ordine delle regole. `casuale`: una
mossa a caso; è il pavimento.

### `iddfs` — Approfondimento iterativo a budget

BT ordinato a profondità 1, 2, 3… finché le posizioni esplorate restano entro 2000 ×
profondità; vale l'ultima profondità completata (una profondità interrotta dal budget non
conta). Dove le mosse sono poche guarda molto più lontano della profondità scelta; con la
memoria le iterazioni ripetute costano poco. Il budget è in posizioni, non in secondi: lo
stesso mazzo dà sempre le stesse scelte.

### `beam` — Beam search

Dalla posizione dopo la mossa, a ogni livello si tengono solo le 5 posizioni col punteggio
più alto, fino a 4 × profondità livelli; vale il miglior punteggio toccato. Costo lineare
nella profondità; rischia di scartare la strada giusta se passa per un punteggio basso.

### `best_first` — Best-first

Si espande sempre la posizione col punteggio più alto tra quelle trovate (coda con
priorità), fino a 300 × profondità posizioni. Segue una strada promettente anche se è
lunga. Senza un limite superiore garantito del punteggio non è un A\* vero (non taglia).

### `risolutore` — BT fino alla fine, a budget

BT ordinato con memoria e profondità 200 (in pratica fino alla fine della partita), con le
25 000 posizioni per decisione divise in parti uguali tra le mosse candidate. Se la
vittoria è raggiungibile entro il budget la trova; con il tallone sbirciato è il tetto
«chiaroveggente» con cui misurare gli altri motori.

### `rollout` — Rollout di Bertsekas

Per ogni mossa si gioca il resto della partita (fino a 300 mosse, o 40 senza
miglioramenti) con la **politica avida** (la mossa col miglior valore immediato verso una
posizione nuova); la mossa vale dove si arriva. È il metodo che Bertsekas ha proposto per
migliorare una politica base, studiato proprio sul Klondike (Yan, Diaconis, Rusmevichientong,
Van Roy, 2005). Con il tallone coperto: media su 3 mondi.

### `mcts` — MCTS / UCT

Un albero di partite a caso: a ogni iterazione si scende scegliendo la mossa con la
formula UCB1 (media delle ricompense + 1,4 · √(ln N / n)), si aggiunge una mossa nuova, si
gioca a caso fino a 40 mosse e si propaga la ricompensa (1 per la vittoria, se no tra 0 e 1
secondo quanto il punteggio migliora). 40 × profondità iterazioni per decisione. Spende le
prove sulle mosse promettenti invece di dividerle in parti uguali come `montecarlo`. Con il
tallone coperto ogni iterazione si gioca in un mondo diverso.

### `nmcs` — Nested Monte Carlo Search

La continuazione di livello *n* sceglie ogni mossa provando tutte le mosse con una
continuazione di livello *n−1* (livello 0 = partita a caso) e gioca la migliore; livello 1,
o 2 con profondità ≥ 3. È il metodo di Cazenave (2009), che l'ha provato su
Morpion Solitaire (un gioco con carta e matita), SameGame e Sudoku. Costa:
il limite di posizioni è diviso tra le mosse. Con il tallone coperto: media su 3 mondi.

### `pimc` — Determinizzazione

*Perfect Information Monte Carlo*: le carte coperte del tallone si rimescolano in 4 mondi,
in ognuno si cerca con `bt_ordinato` a carte scoperte e la mossa vale la media. È il modo
classico di guardare oltre le pescate senza conoscere l'ordine vero del tallone. Con
«Sbircia il tallone» acceso però non rimescola e gioca come `bt_ordinato`. Limite noto: in ogni mondo la ricerca «sa» le carte, quindi
può preferire mosse che vanno bene in tutti i mondi solo per caso (*strategy fusion*).

## Il confronto

`tools/confronta_bt.py` (riga di comando) e la finestra Strumenti → «Confronta motori BT…»:

* gli stessi *N* mazzi (semi consecutivi a partire da quello scelto) per ogni motore ×
  profondità; i mazzi si giocano uno alla volta con tutte le combinazioni, così anche un
  confronto fermato a metà è alla pari;
* per combinazione: vittorie, risultato medio e deviazione, risultato medio delle perse,
  mosse, posizioni esplorate per mossa, secondi per partita;
* **meglio / pari / peggio**: mazzo per mazzo rispetto alla prima riga. È più affidabile
  della differenza tra le medie: con 20 mazzi due medie possono differire per caso, mentre
  «18 meglio / 2 pari / 0 peggio» è un segnale netto (test del segno: con *n* mazzi non
  pari, se i due motori fossero equivalenti meglio e peggio sarebbero circa metà ciascuno);
* nella scheda «Mazzo per mazzo» un doppio clic su un risultato apre quella partita a mano
  con quel motore: con «Passo passo» si vede dove le scelte divergono e si possono provare
  le alternative (← indietro, lista delle mosse con i valori).

Nella partita a mano motore e profondità si cambiano anche **a partita in corso**: in pausa
la decisione si ricalcola subito, ogni motore ha la sua memoria (chiavi con la profondità,
quindi sempre valide) e tornando indietro le memorie si troncano a com'erano, così la
decisione ricalcolata con le stesse impostazioni è quella di allora.

## Altri BT possibili

Quelli realizzati sono descritti sopra (`iddfs`, `beam`, `best_first`, `risolutore`,
`mcts`, `nmcs`, `rollout`, `pimc`). Restano possibili, sempre come nuove classi in
`core/motori_bt.py`: un A\* vero con un limite superiore garantito del punteggio, chiavi
compatte (Zobrist) e regole di dominanza per il risolutore, ISMCTS (un solo albero per tutti
i mondi), la determinizzazione anche delle carte coperte nelle colonne e la valutazione
appresa. L'elenco originale:

* **Approfondimento iterativo con tempo fisso** (IDDFS): profondità 1, 2, 3… finché c'è
  tempo; con la memoria il lavoro ripetuto costa poco. Permette di confrontare motori a
  parità di tempo invece che di profondità.
* **Beam search**: a ogni livello si tengono solo le *k* posizioni migliori. Profondità
  grandi a costo lineare; rischia di scartare la strada giusta se passa per un punteggio
  basso.
* **Best-first / A\***: si espande sempre la posizione più promettente fino a un budget di
  nodi. Con un limite superiore garantito (per esempio «carte sistemate + carte che
  potrebbero ancora andare in base») diventa un **branch and bound** vero, che taglia
  davvero e trova la soluzione ottima quando esiste.
* **Risolutore completo**: DFS fino alla fine con memoria di tutte le posizioni (tabella
  di trasposizione, chiavi compatte tipo Zobrist) e regole di dominanza (mosse sicure,
  simmetrie tra colonne vuote). Dice se un mazzo è vincibile *conoscendo tutte le carte*:
  è il tetto teorico con cui misurare i motori.
* **MCTS / UCT**: Monte Carlo che concentra le continuazioni sulle mosse promettenti
  (bilancio esplorazione/sfruttamento); molto più efficiente del Monte Carlo piatto.
* **Nested Monte Carlo Search (NMCS)**: la continuazione di livello *n* sceglie ogni mossa
  con continuazioni di livello *n−1*. Tra i metodi più forti per i solitari a
  informazione completa.
* **Determinizzazione / ISMCTS**: per l'informazione nascosta (tallone, carte coperte):
  si campionano più ordini possibili delle carte non viste, si cerca su ognuno e si
  sceglie la mossa migliore in media. È il modo corretto di fare un giocatore «onesto».
* **Valutazione appresa**: pesi del punteggio (carte sistemate, coperte, colonne vuote,
  ordine…) tarati con il confronto stesso, scegliendo quelli che vincono di più sugli
  stessi mazzi.

## Un difetto corretto: il look-ahead attraversava il caso

Il `_valuta` generato saltava già le mosse casuali (`mescola`, `ridistribuisci`), ma alla
radice di `gioca()` ogni mossa veniva provata davvero per vedere se porta a una posizione
nuova: la «ridistribuisci» di S_Cavadenti_wiz mescolava con `self._rng`, il look-ahead
valutava quel mescolamento (che non era quello vero) e lo stato del generatore non tornava
indietro, così la ridistribuzione vera dipendeva da quante mosse erano state provate. Lo
stesso valeva per le prove dei giochi D_ con mescolamenti o carta pensata (D_Ferroviere_wiz).

Ora il generatore del wizard:

* mette lo stato di `_rng` in `_salva()` e lo rimette in `_ripristina()` (nei giochi che
  hanno regole casuali o una carta pensata): provare una mossa e tornare indietro non
  cambia più le carte che usciranno;
* alla radice dà a una mossa casuale il punteggio della posizione di partenza: il suo
  esito non si conosce prima, e con il generatore ripristinato provarla mostrerebbe proprio
  il mescolamento vero.

I motori generici fanno lo stesso. Effetto misurato su 200 mazzi: S_Cavadenti_wiz a
profondità 1 è passato da 93,5 % di vittorie (media 0,75) a 94,5 % (media 0,64), gli stessi
numeri dell'originale scritto a mano S_Cavadenti; D_Ferroviere_wiz non cambia.
