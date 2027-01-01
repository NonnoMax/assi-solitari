# Partita a mano e gioco automatico

Documentazione per sviluppatori (estratta da `CLAUDE.md`). Tavolo e mazzi di carte:
[tavolo_e_mazzi.md](tavolo_e_mazzi.md); motori di ricerca: [motori_bt.md](motori_bt.md).

## Regole e finestra

Le regole della partita a mano non sanno nulla di Qt e servono anche alla versione web:

- `core/partita_mano.py`: `Mossa`, classe `Partita` (mosse legali, mosse automatiche, annulla,
  suggerimento, spiegazione dei divieti). Chi la usa ridefinisce i ganci `riempie_vuoti`,
  `fa_obbligate`, `ricerca_scelta`, `_foto_tavolo`, `_effetti_dopo`, `_aspetta`, `_aggiorna`.
- `core/tavolo_mano.py`: `DisposizioneTavolo`, dove sta ogni carta (e le scritte) data la misura.
- `ui/gioca_partita.py`: `FinestraGioca(Partita, QDialog)` e `Tavolo(DisposizioneTavolo, QWidget)`,
  cioè disegno, pulsanti, gioco automatico, effetti. Sotto, un metodo attribuito a `FinestraGioca`
  può stare in `Partita`.
- `web/mano.py`: la stessa partita per la pagina web ([web.md](web.md)).

## «Gioca una partita…»

Double click on a game in the list, or right-click → «Gioca una partita…» (`ui/gioca_partita.py`), plays a game by hand: it works for games whose class has `_mosse_da_stato`/`_applica_mossa` (all wizard-generated games); each legal move is applied to a deepcopy and the pile diff (common prefix and suffix: cards removed from a pile, also from the middle or the bottom, cards added, and the index of the first one; `Mossa.prende(k, i)`) tells source and destination, so drag-and-drop, double click and stock click are matched to legal moves without knowing the move tuple format, and forbidden moves are refused.

The hand-play window uses the game's default parameters (lookahead, n_round) and offers a «Carte» combo for games with a «Tipo mazzo» parameter. Whole-table moves (`FinestraGioca._mosse_tavolo`: no stock pile involved and either at least 3 piles both lose and receive cards, like Crescent «Mescola», or at least 3 piles receive cards, like the Cavadenti redeal from the discards alone when the columns are empty) are offered on a button, key M (buttons are drawn on the table, `FinestraGioca.pulsanti_tavolo`, `clic_pulsante`, `Tavolo._disegna_pulsante`: one per Designer item of type `pulsante`, whose prop `azione` names the rule — placed at its Designer x, scaled, and at its Designer distance below the zone above it (`_rettangolo_pulsante`, `_trasformazione` saved by `_disponi`), Cavadenti between Basi and Scarti; plus, for rules `tutta(zona) -> ogni_pila(zona)` without one (`regole_tavolo`), one placed under the single source pile or bottom-right; lit when the move is allowed, with the remaining reshuffles `N_ROUND - _giri_<regola>`; clicking it when off explains why; the «Partita» button only for table moves without a table button); drag moves always have a single destination pile. A stock rule with the vincolo `in_alternativa` (Orologione «ricarica») is offered together with the rule that follows it: it too gets a table button (key M), and clicking the stock makes the other one.

Refused drops (`FinestraGioca.lascia`, `_motivo_divieto`) say which rule is violated: `ui/spiega_regole.py::perche_vietata` (no Qt) finds the rules of the wizard config going from the source zone to the destination zone and writes their conditions in plain Italian (glossary of `ui/glossario_mosse.py`, `costruzione` parameter spelled out, rule constraints from the `ui/dsl_vincoli.py` docstring); with no such rule it says where cards of that zone can go. It reads only the declared rules, so it does not say which of the two cards fails (e.g. wrong colour or wrong value).

Window layout: the table on the left; on the right a command column (`QSplitter` with the table). On top the «Partita» group: first row Nuova, Rigioca, Salva, Partite salvate (icons) and the highlighted «Aiuto (F1)» (`mostra_aiuto`: the rules of `_html_regole()` in a non-modal dialog); the table-move button (M) when needed; `_riga_mano` (Suggerisci, Annulla, Finisci), disabled during automatic play; the counters (`_lbl_contatori`). Under it two collapsible `Sezione` (only «Opzioni» saves its state, in `partita_opzioni_aperte`). «Gioco automatico» has «▶ Avvia» / «■ Ferma» on the right of its header (usable when closed); it is always closed when the window opens; when play starts it opens (`apri_per_ora`) and shows `_riga_auto` (⏸/▶, ⏮, ⏭) above Velocità, Passo passo and, for S_ games, Look-ahead, Esplorazione, Motore; when it stops (Ferma or end of the game) it closes again (`ripristina`). Then «Opzioni» (Mazzo, Carte, Ribaltamenti, «Auto: …» boxes). Below them the look-ahead tree and the move list of the automatic play. Buttons are built with `_pulsante`: full name and shortcut go in the tooltip and in the «comando»/«tasto» properties read by the operations log. Below the table a horizontal line and the status line `RigaStato` (messages of `self._stato`): a fixed two-line height and an ignored horizontal size policy, so no message resizes the window; longer text is clipped and shown whole in the tooltip. A win uses `RigaStato.evidenzia()` (centred, large bold text on a band of the colour); any later `setText` returns to the left.

«Salva partita» (Ctrl+S) and «Partite salvate…» (Ctrl+O) save the starting deck and parameters in the Database Partite and replay them (see `docs/sviluppo/strumenti_e_ui.md`, «Database Partite»).

Special effects (`ui/effetti_carte.py`, option «Effetti speciali nella partita a mano», `impostazioni.effetti_carte()`): `FinestraGioca._foto_tavolo()` records the shown piles and card rectangles before a move (dragged cards at their drop point, `Tavolo.rett_lasciate`), `_effetti_dopo(foto, volo)` compares them after it. Cards missing from every pile afterwards explode (`Esplosione`, staggered when many); with `volo` (double click, click on the stock: flag `_volo_prossimo`) moved cards fly to their new place (`Volo`), hiding the arriving card and keeping the old top of a top-only pile until they land. Effects never block the game: `Tavolo.effetti` (`EffettiTavolo`) draws them over the cards on a 16 ms timer; `_aggiorna` drops running flights because their arrival cards may have changed.

On piles that show only their top card (single piles, grids, circle, frame, foundations) dragging or double-clicking the top card also matches a move that takes more cards up to the top (`FinestraGioca._prende`: Orologio «nessuna_eliminata» moves the whole «Pescate» pile); a move taking exactly that card wins.

When a move only removes cards from a pile (the pile afterwards is a subsequence of the one before), `Mossa.tolte_qui[k]` holds the removed indices and `prende` matches any of them: in Coppie the first and last card of the same row leave together (the diff sees the whole row removed and put back without them), so double-clicking either, or dropping one on its own row (`lascia` with `dest == k`), plays the pair.

Single piles from which a rule takes any card (`ogni_carta(zona)`, Orologio «Pescate») are drawn as a horizontal fan, all cards visible (`FinestraGioca.zone_ventaglio`).

Right-click on the table (`Tavolo.contextMenuEvent`, `FinestraGioca.menu_tavolo`): «Annulla mossa», «Suggerisci» (off during automatic play, like its button), «Indietro»/«Avanti» (enabled during automatic play, like their buttons) and the submenu «Mosse possibili» (web page: right-click or the button of the same name, action `mosse`, then `spiega`), one entry per legal move, which highlights it and writes the rule conditions in the status line (`spiega_mossa`).

On a pile the menu starts with «Mostra le carte di …» (`FinestraGioca.mostra_pila`, `_CartePila`): all its cards from the bottom (1) to the top, face-down ones shown as backs; for piles that show only their top card (pescate, scarti, pozzo).

When a game has an `effetto` «rimuovi_sequenza» move, its `scarti` zones show «N serie» instead of the card count (`FinestraGioca.zone_serie`, Spider).

### Mosse automatiche

Option «Auto: mosse obbligate» (`_chk_obbligate`, setting `mosse_obbligate`, shown when `regole_obbligate(config)` is not empty: `obbligatoria` rules that are not fills, which stay with «Auto: riempi i vuoti»): such a move is made by `_automatiche` like an `automatica` one, but only when `senza_scelta` says there is nothing to decide (one legal move, or all legal moves of the same rule sending cards `fuori_gioco`, where order does not matter). So La Chatelaine's 48 stock cards go to their reserves at the start, Citadel/Louis/Capricieuse deal in turn, Gaps/Maze discard Aces/Kings. Effect `automatica` is generated like `nessuno`; the hand-play window applies such a move by itself while it is the first legal one by priority (`FinestraGioca._automatiche`), undone together with the move that triggered it. After a player's move the position is shown for `ritardo_automatiche` ms (900; tests set 0) before the automatic moves run (`_mostra_in_attesa`, `_fine_attesa`): the table is locked meanwhile, «Annulla» cancels both; so the Orologio drawn cards are seen before they go to the discards.

### Giochi D_ (deterministici)

In hand play of D_ games (no `lookahead_max`) a move is allowed only if the game, continued by itself (`gioca()` on a deepcopy: first legal move by priority), ends with the same result as after its own move (`_finale`: only the risultato, not the final position, so Orologio can eliminate a drawn card on any clock card of that value; `_togli_mosse_che_cambiano_esito`): order is free when indifferent (Tappeto: fill a gap with the waste card that then goes to a base), outcome-changing moves are refused with an explanation; so D_ analyses don't need `nessuna_altra_mossa` just for hand play. Clicking the stock of a D_ game when no draw is allowed but other moves are (Orologio: the drawn cards must eliminate first) is refused with the first allowed move highlighted (`_evidenzia_mossa`, as «Suggerisci»).

`_esito(mosse)` gives vittoria/sconfitta/None for the hand-play window.

Like the generated `gioca()`, every game with `_chiave_posizione` is lost, by hand and in automatic play, when every legal move leads to an already seen position (a stock round without progress: Tre a tre, Orologio; FreeCell moving a card back and forth): seen = `_storia` plus `_viste`, which lists the positions reached by hand (also the intermediate ones of automatic moves), `_viste_storia` (parallel to `_storia`) its length before each move, so «Annulla» forgets the positions seen after the undone move.

### Partita che gira in tondo

Per tutti i giochi, a mano e in automatico: `ui/gioco_automatico.py::senza_sbocco(gioco, record)` esplora in ampiezza tutte le posizioni raggiungibili (chiave: `_salva()` completo, giri del tallone compresi) e dà True se nessuna è una vittoria né migliora il risultato `record`, il migliore avuto in partita (Scala di Piranesi: assi che vanno e vengono tra le basi e i 2 in colonna). Allora `FinestraGioca` dichiara la partita persa (`_aggiorna`) e il gioco automatico si ferma (`_passo_auto`, `_decidi_ora`). Nessun falso allarme: oltre `MAX_POSIZIONI_SBOCCO` posizioni, o con mosse a caso, non dà verdetto. `_in_loop` la chiama solo dopo `MOSSE_PRIMA_DEL_LOOP` mosse senza progressi, perché può costare circa un secondo. Il `gioca()` delle simulazioni non la usa.

«Suggerisci» (key H, `suggerisci`) highlights the move the automatic player would make from here (chosen engine and look-ahead), never the first legal move (which often moves a card back and forth for ever, FreeCell): `_nuovo_giocatore` gives the player the positions, best score and stall count of the game played so far (`_storia`), also when «Gioca automaticamente» starts.

## «Gioca automaticamente»

«Gioca automaticamente» (key A, `ui/gioco_automatico.py::GiocatoreAutomatico`) finishes the game from the current position one move at a time, choosing exactly like the generated `gioca()` (D_: first move to an unseen position; S_: `_valuta` look-ahead with the same memo, `PESCA_DOPO`, `STALLO`); with «Esplorazione» it wraps the instance's `_valuta`/`_applica_mossa` during the decision to record every evaluated position (`Nodo`: move, level, `_salva()` state, score, memo hit), replays a sample of them on the table under a tinted veil with a caption strip and fills a `QTreeWidget` of explored moves (chosen one in bold), then highlights the chosen move before applying it; speed slider (`_VELOCITA`), look-ahead spin box; draws from the stock never reveal the face-down card.

### Controlli da debugger

Debugger-like controls while it runs: P pause/resume, ← back, → step, A stop, checkbox «Passo passo» pauses before every move.

Paused on a decision (`_mostra_pausa`), the side list `_lista_mosse` shows every legal move with its evaluation (S_: look-ahead score from `Decisione.valutate`, «già vista» if excluded; D_: where the game ends if it continues itself, `_finale`), the game's choice in bold and, after going back, the move actually played; selecting previews it on the table, → / double click / dragging on the table plays it (`_prosegui_con`, `Decisione(m)`), and P plays it and resumes; speed can be changed while paused.

`_storia_auto` (parallel to `_storia`) stores `GiocatoreAutomatico.salva_stato()` before each move; going back restores it (`ripristina_stato`: visited positions, record, stallo, and the memo truncated to its earlier length, since `_valuta` only inserts), so the recomputed decision is the original one. The game ends paused, so one can still go back.

Look-ahead depth and search engine («Motore» combo, S_ games) can be changed live, also while paused (`_cambia_ricerca` recomputes the decision). The engines are described in [motori_bt.md](motori_bt.md).

## Mazzi notevoli

Vinta/Migliore/Peggiore rigiocano il mazzo nella scheda Partita: il `RunnerThread` raccoglie senza pause gli snapshot, poi `OutputPanel.replay_completato` li riproduce dall'inizio alla massima velocità (timer a 0 ms; Stop e i pulsanti per andare passo a passo). La casella «Carte realistiche» (`impostazioni.replay_realistico()`, spenta di default) cambia solo il disegno delle carte: `_CartaWidget.paintEvent` usa `gioca_partita.disegna_carta` con il mazzo scelto nella partita a mano.

«Gioca a mano» nella stessa barra apre `FinestraGioca` sul mazzo del replay con `carica_mazzo(mazzo, parametri)` (parametri dell'analisi, fino a «Nuova partita»); è spento per i giochi con `motivo_non_giocabile`.

## Giocare ad analisi avviata

While an analysis (or replay) runs, `GameListPanel.setEnabled(False)` locks the selection with an event filter but keeps the context menu: only «Gioca una partita…» stays enabled. `gioca()` opens `copia_isolata(modulo)`, a second load of the game file with its own class and `random`, so hand play never touches the running analysis (same seed → same results). `RunnerThread` lowers `sys.setswitchinterval` to 1 ms while it runs: with the default 5 ms the GUI is starved.

## Ribaltamenti del pozzo

I giochi il cui costruttore accetta `n_round` (parametro «Max ribaltamenti» o simile) hanno nella finestra «Gioca una partita…», tra le opzioni, la casella «Ribaltamenti» (`_sp_ribalta`): il valore parte dal predefinito del gioco, vale dalla prossima partita (che ricomincia subito), è salvato con la partita (`_parametri_partita`) e ripristinato da `carica_mazzo`. Un parametro `n_round` che il costruttore ignora (D_Herz_zu_Herz_wiz, D_Knockout_wiz) non mostra la casella.

## «Finisci la partita» and status hints

`FinestraGioca._finale_vinto()` runs in `_aggiorna`: when nothing is hidden (`_niente_nascosto`: no cards in a `pila_coperta`, no face-down cards from `coperte_della_zona`) it searches, on a deepcopy with `_salva`/`_ripristina`, a line to result 0 that skips `_casuale` moves and only takes moves that lower `_risultato()` by 0, 1 or 2 (a card or a pair: a big drop such as Royal Flush's would reveal the win too early), within `LIMITE_FINALE` positions. Before searching it plays, as long as there is one, the move that lowers the result the most: if that reaches 0 it is the line (no tries counted, so long endings such as 24 cards in Limited are found); otherwise it searches from the start. If found, the «⏩ Finisci la partita (F)» button is enabled and the status line says the game is won; the button plays the line one move every `PASSO_FINALE` ms (`_passo_finale`, following the line already found while a tail of it still wins, since a new search each step could move the same card back and forth for ever; a new search during the finish skips every position of the game so far; automatic moves with no delay). In deterministic games there is a line only if the game's own play wins from here, and each move of it is that play's move or one that still wins, so that the player is allowed to make it. New game, undo and automatic play stop it (`_ferma_finale`). Note: the class already has a static `_finale(gioco, mossa)`; the found line is `self._strada_vinta`.

When stalled (`_stallo`: no better result in the last `MOSSE_PRIMA_DEL_LOOP` moves) and not won, the same button calls `chiudi_persa()`: `cerca_sbocco` with `POSIZIONI_CHIUSURA` positions and `SECONDI_CHIUSURA` seconds, far more than the automatic check after each move; «persa» is stored in `_loop_verificato`, so `_in_loop` ends the game.

A game may define `_suggerimento() -> str` (generated for `cerca_reale`): its text is shown in the status line when the game is not finished.

**Hand-written games** (`S_Scoundrel`) are playable by hand if they have the wizard's standard methods (`API_MOTORI` in `core/motori_bt.py`, `_esito`, `_carte_tallone`). What the wizard would write in its configuration goes in the module constant `TAVOLO_A_MANO` (`designer`: places of the zones and buttons; `mosse`: only the rules hand play must know, e.g. effect `automatica`), returned by `config_wizard` when there is no WIZARD-CONFIG line. Optional texts, through `tr`: `_testo_mossa(mossa)` (what a legal move does, used by «Mosse possibili», the hint and the message after the move, instead of `Partita._descrivi`), `_etichetta_zona(nome)` (name written above a zone, `""` = the usual one), `_perche_vietata(da, a)` (why a drop is refused; `da = (rule, None)` for a button) and `_testo_fine()` (end of the game). A deck that is not the full product of values and suits needs `generator_fn` in `engine.run(...)`, otherwise analyses play with the wrong cards. `GIOCO_INFO["genere"]` = `"avventura"` puts the game under «Avventure con le carte» in the filters.

`S_Scoundrel` keeps the stock in two lists: `ignote` (never seen, counted by `_carte_tallone` and reshuffled by the engines) and `fondo` (put back by running away, which the player knows); `tallone` is their union. `PESI` (weights of `_punteggio`) were tuned on random decks: 5% → 17% wins at look-ahead 3.

Clic sul tallone: se la carta ha più destinazioni (`_destinazioni_tallone`, solo giochi S_) il clic la scopre (`_girata`, `carte_girate`) e si trascina; con un pozzo o degli scarti un secondo clic (o il doppio clic) la manda lì, e trascinata su una pila dove può andare solo in due passi (dal pozzo, o da una casella che poi torna com'era) li fa da sé, come mossa sola (`_esegui_passando`); con `turno` + `una_per_giro` il clic fa tutto il giro come una mossa sola (`_esegui_giro`) e il trascinamento sceglie la pila, anche dal tallone coperto (`tallone_prendibile`).

Segni sulle pile (`Partita.segni_pile`, finestra e web): «+» sulle pile che aspettano la carta di un giro cominciato (vincoli `turno`, `una_per_giro` e `fine_turno`, Volpe Astuta), «✓» sulle carte a posto (`riga_del_seme`, Sofia). Finché il giro è aperto il messaggio dice quante carte mancano e una mossa ferma per `fine_turno` lo spiega (`_motivo_turno`). Nelle griglie con `riga_del_seme` il tavolo scrive il valore sopra le colonne e il seme accanto alle righe che l'hanno scelto.

Conto alla rovescia del tallone: per i giochi con una regola che ribalta il pozzo (`da: tallone`, effetto `ricicla_*`) o ridistribuisce/raccoglie il tavolo (`da: tutta(...)`) con contatore `_giri_<regola>` e limite `N_ROUND` (1 per `ricicla_tallone`), `FinestraGioca._conto_alla_rovescia()` aggiunge alla riga di stato, a partita in corso, «Tallone: N carte (n pescate) · ribaltamenti rimasti: K» (poi «Tallone finito: si può ribaltare il pozzo») o «Ridistribuzioni rimaste: K». Solo giochi con configurazione wizard; i giochi scritti a mano con contatori propri non lo mostrano.

**Zone in mezzo a una zona a colonne** (`Tavolo._disponi`, `self._attorno`): se nel Designer una zona `colonne`/`flauto_di_pan` contiene, strettamente dentro in orizzontale, un'altra zona (senza disposizione), questa la segue e le pile della zona esterna si dispongono metà a sinistra e metà a destra (Backbone: la Spina dorsale tra le 4+4 Costole). Vale solo nella partita a mano; il tavolo del replay (builder generato) non lo fa ancora.

**Cerchi concentrici** (`self._anelli`): una zona `circolare` disegnata dentro un'altra `circolare` è l'anello interno (Big Ben: 12 basi dentro 12 pile, entrambe `disposizione: "ore"`); il cerchio esterno si allarga di una carta per parte, le sue pile si aprono a ventaglio in fuori (a destra nella metà destra e in cima la cima sporge a destra; nel resto la cima resta sul cerchio e le carte sotto sporgono a sinistra, così l'indice si legge sempre), le pile disegnate dentro l'anello interno stanno affiancate al centro e il nome dell'anello interno non si scrive.

**Pulsanti nel Designer**: le regole con un pulsante sul tavolo (`ui/gioca_partita.py::regola_a_pulsante`) senza un elemento «pulsante» ne ricevono uno quando il gioco si carica nel wizard (`ui/esporta_wizard.py::con_pulsanti_mancanti`), così si vede e si sposta. Le carte delle zone singole non si restringono in base alla larghezza del rettangolo: nel Designer lasciare tra due pile affiancate almeno un quinto del tavolo quando le carte sono grandi (Cribbage).

**Distribuzione animata** (`ui/effetti_carte.py::Distribuzione`, aggiunta da `FinestraGioca._avvia`: partita nuova, rigioca, partita salvata): le carte partono dal tallone (o dall'alto del tavolo) a giri; il tempo parte dal primo disegno; un clic sul tavolo, una mossa o il gioco automatico la chiudono.

**Sotto la carta trascinata**: nelle pile di cui si disegna solo la cima, `Tavolo.paintEvent` disegna la carta che resta (`_coperte_pile` dice se è coperta) già durante il trascinamento.

**Evidenze** (`Tavolo._disegna_evidenze`): cornici sopra tutte le carte, giallo attorno alle carte da muovere e il colore di `evidenzia[k]` sulla pila d'arrivo; lampeggiano solo se `lampeggia is evidenzia` (lo fa `_evidenzia_mossa`: suggerimento).

## Riempimento dei vuoti

Casella «Auto: riempi i vuoti» (chiave `riempi_vuoti`, accesa in partenza), visibile nei giochi con regole di `regole_riempimento`: effetto «obbligatoria» o «automatica», condizione `zona_vuota`, sorgente tallone/pozzo/scarti/riserva/mazzo. `_prossima_automatica` le esegue nell'ordine delle regole (pozzo prima del tallone, se così dichiarate); se la regola può prendere da più pile diverse la scelta resta al giocatore. Spenta, anche i riempimenti «automatica» si fanno a mano. Le regole «nessuno» (facoltative) non si toccano mai.
