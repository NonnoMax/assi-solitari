# Motori BT intercambiabili e confronto

Documentazione per sviluppatori (estratta da `CLAUDE.md`). La teoria completa è in
`docs/meccanismi_BT.md` (da leggere prima di cambiare o aggiungere un solutore `S_*`).

## Modelli di backtracking dei giochi scritti a mano

`docs/meccanismi_BT.md` documents the standardized solver patterns used by `S_*` games (per-turn DFS + inter-turn look-ahead; recursive BT with alpha-beta, full-state memo key, rollout at cutoff; stopping look-ahead before random re-deals; persistent per-game cache with immutable tuple state). Key points: memo keys must be the full state, avoid `deepcopy` in inner loops, never search through `random.shuffle` events.

## `core/motori_bt.py`

Engines live in `core/motori_bt.py` (`MOTORI`, each with a 3-letter `sigla` used in tables, `sigla(motore, prof)` → «BTR·2»: `gioco` GIO = the game's own `_valuta`, identical to the simulation; `bt_ordinato` BTO, `bt_rollout` BTR, `bt_onesto` BTN, `bt_senza_memoria` BTS, `per_turno` TUR, `iddfs` IDD, `beam` BEA, `best_first` BEF, `risolutore` RIS, `montecarlo` MCA, `mcts` UCT, `nmcs` NMC, `rollout` ROL (Bertsekas), `pimc` PIM, `prima` PRI, `casuale` CAS), written once on the standard wizard-game API (`_mosse_da_stato`, `_applica_mossa`, `_salva`/`_ripristina`, `_chiave_posizione`, `_punteggio`, `_risultato`, `_carte_tallone`), so every engine works on every wizard S_ game; they only change how moves are valued — choice, no-procrastination (`_piu_vicina`: after `PESCA_DOPO` moves without a record, the shortest way to a reachable record), forced draw (`PESCA_DOPO`, `GIRO_A_VUOTO`), filling empty piles before a «nessuna_pila_vuota» draw and give-up (`STALLO`) stay in `GiocatoreAutomatico::_regole_pilota`, identical to the generated `gioca()` (games generated before `_piu_vicina` keep the old forced draw only); each engine has its own memo; they stop at random-effect rules (`regole_casuali`) and restore the game's `_rng` after each decision.

Engine attributes: `usa_profondita`, `regola_pesca`, `guarda` (searches ahead), `onesto` (never looks past a draw), `mondi`/`n_mondi` + `sempre_mondi` (determinization), `dividi_limite` (the `LIMITE_NODI` budget is split evenly among the candidate moves, via `Ricerca.limite`). `Motore.valuta` handles the root (already-seen positions, random moves, draws, worlds); a new engine usually only writes `valuta_posizione` (UCT and IDDFS override `valuta`).

The engine is chosen live in the hand-play window («Motore» combo, see [partita_a_mano.md](partita_a_mano.md)), in the wizard (step «Strategia», combo «Motore di ricerca», `meta["motore"]`, only with the `lookahead_regole` model; `strategia.motore` in the JSON analysis, e.g. S_Aces_up_wiz → `per_turno`), installed from the comparison window, and for a single analysis in the «Motore» field of the parameters (see below).

## «Sbircia il tallone» (Opzioni, default off)

`core/impostazioni.py` key `sbircia_tallone` (`core.motori_bt.sbircia_tallone()`), menu Opzioni → «Sbircia il tallone», also the checkbox in the comparison window and `--sbircia si|no` on the command line. Read when a run starts (`GameEngine.run`, `GiocatoreAutomatico.__init__`, `confronta`); the Log of an analysis says which one was used. Off: no search uses the order of the face-down stock cards (`_carte_tallone`; a draw = that count decreases, `Ricerca.pescata`):

* tree searches (GIO, BTO, BTR, BTS, TUR, IDD, BEA, BEF, RIS) treat a draw like a random move: it is worth the position it starts from and is not explored;
* Monte Carlo engines and the rollout (MCA, UCT, NMC, ROL) play in «worlds» where the stock cards are reshuffled (`Ricerca.determinizza`, stock attributes read from the source of `_carte_tallone` by `attributi_tallone`) and average; PIM always does (`sempre_mondi`), with BTO inside each world; world memo is kept apart (`memo["__mondi__"]`);
* GIO: `copri_tallone(classe)` wraps the generated `_valuta`/`_mosse_da_stato` once (`_mosse_da_stato` called outside `_valuta` remembers the root, each `_valuta` its children's parent), driven by `SBIRCIA_TALLONE` (class attribute set by `GameEngine.run`, instance attribute set by `GiocatoreAutomatico`): works on already installed games, no regeneration.

«Sbircia gli scarti» (key `sbircia_scarti`, default off, `--sbircia-scarti si|no`) matters only for games with a reusable waste: zones that a rule with effect `ricicla_*` puts back into the stock (`pozzi_riciclabili(classe)`, read from the WIZARD-CONFIG line of the game file; the file is found through a method's `__code__`, since games are not in `sys.modules`). Off: the player does not remember the waste cards below the top, so a move that uncovers one (waste length decreases and stays ≥ 1) is a leaf worth the reached position, and after the first recycle (`_giri_pesca > 0`) the stock is unknown even with «Sbircia il tallone» on; in the worlds those waste cards are reshuffled too (the top card stays). Both options go through `foto(g, tallone_visto, scarti_visti)` before a move and `svela(g, foto)` after it («pescata», «scarti» or None), used by every engine (`Ricerca.foto`/`svela`/`ha_ignoti`/`determinizza`) and by `copri_tallone` (`SBIRCIA_TALLONE`, `SBIRCIA_SCARTI`).

Not covered: face-down cards inside the columns (Klondike) are still seen when a move uncovers them. With both options on the results match the old ones (clairvoyant, optimistic percentages).

## Motore delle simulazioni

`core.motori_bt.usa_motore(classe, motore, regole_casuali)` replaces `classe.gioca` with a game played by `GiocatoreAutomatico` with that engine (same pilot rules, depth = the level's `LOOKAHEAD`; the original stays in `gioca_modello`, the engine in `MOTORE_BT`). It is called by a block at the end of the game file, between `# >>> MOTORE-BT` and `# <<< MOTORE-BT`, written by the wizard or by `tools/motore_gioco.py` (`installa_motore`: backup in `backup_giochi/<Nome>/<data>/` with manifest type «motore», also updates `meta["motore"]` in the WIZARD-CONFIG line; installing `gioco` removes the block and the key, leaving the file as it was). Command line: `.venv/bin/python -m tools.motore_gioco S_Golf_wiz [motore]`.

## Motore scelto all'avvio dell'analisi

Pannello «Regole e parametri», riga «Motore» sotto «Seme dei mazzi» (`ui/param_panel.py::_prepara_motore`): una combo con tutti i `MOTORI` («sigla · nome», scheda del motore come suggerimento), visibile solo nei giochi S_ (input `lookahead_max`) la cui classe ha l'API dei motori (`core.motori_bt.giocabile_dai_motori`, `API_MOTORI`; la usa anche `tools/confronta_bt.py::confrontabile`). Il predefinito, marcato «(del gioco)», è il motore della classe (`motore_della_classe`: `MOTORE_BT` del blocco MOTORE-BT, altrimenti «gioco»); il campo si riempie di nuovo a ogni cambio di gioco (`carica_gioco_con_params`), quindi torna al predefinito. `get_params()` mette l'id in `params["_motore"]`, che segue anche i replay dei mazzi notevoli.

`GameEngine.run` legge `params["_motore"]` e per quella sola analisi gioca con `core.motori_bt.classe_con_motore(classe, motore)`: una sottoclasse con lo stesso nome a cui `usa_motore` sostituisce `gioca()` (regole casuali dalla riga WIZARD-CONFIG, `config_della_classe`); con «gioco» in un gioco che ha installato un altro motore torna a `gioca_modello`; con il motore già in uso restituisce la classe stessa. Né la classe né il file del gioco cambiano (`self.game_class` è ripristinato alla fine); `copri_tallone` resta sulla classe base e la sottoclasse lo eredita. `_file_della_classe` cerca il file lungo l'MRO, così `pozzi_riciclabili` funziona anche sulla sottoclasse.

Il motore usato è nel Log («Motore di ricerca: … (BTR; scelto nel campo Motore; quello del gioco è GIO)», `RunnerThread._scrivi_motore`, con un avviso per i motori che non usano la profondità) e nella colonna automatica «Motore» delle Statistiche (chiave `motore` = sigla, dopo «Seme», `core/output_config.py`; tolta dalla tabella nei giochi senza campo Motore, `ui/main_window.py`). Stesso seme + motori diversi = stessi mazzi, quindi le due righe si confrontano direttamente. Per scegliere il motore in modo permanente resta «Installa nel gioco» del confronto.

## Confronto dei motori

Strumenti → «Confronta motori BT…» (Ctrl+B, `ui/finestra_confronto_bt.py`) and `.venv/bin/python -m tools.confronta_bt <gioco> [--motori …] [--profondita 1,2] [--partite N] [--seme S]` play the same decks (seeds seme, seme+1…) with every engine × depth and report wins, mean result, positions per move, time and better/equal/worse per deck vs the first row; double click in «Mazzo per mazzo» opens that deck in hand play with that engine. The window's game combo lists only the games passing the main list filters; «Filtri…» next to it opens the same panel as Opzioni → Filtri giochi… (disabled while a comparison runs). Columns use the engine `sigla` and two-line headers; results are the game's result (wizard games: cards left, 0 = win). The best row (most wins, then lowest mean result, then fastest: `migliore_voce`) is starred and highlighted; below the tables it is compared with the game model at the closest depth (McNemar on wins, `confronto_vittorie`, plus a warning if ≥ 3× slower). «Installa nel gioco» (Ctrl+I) installs the selected row's engine (or the starred one) as the simulation engine (see above) and emits `motore_installato`, which makes the main window reload the game; the engine in use is marked in the list. Options row: «Sbircia il tallone», «Sbircia gli scarti» (they change the general options) and «Misura il picco di memoria». Column «Memoria MB» (`memoria_mb` per game, mean in the summary, max in the tooltip): by default `core.memoria.stima_mb` of the engine's memo (worlds memo apart) and seen positions at the end of the game, cheap; with the checkbox (`--misura-memoria`) the peak measured with `tracemalloc` (`core.memoria.Picco`), exact but about 2.5× slower (Klondike: 106 s → 270 s).

## Motori sul replay dei mazzi notevoli

Due modi, solo per i giochi che i motori sanno giocare (`giocabile_dai_motori`):

* tendina «Motore» nella barra del replay (`OutputPanel.imposta_motori_replay`, segnale `motore_replay_scelto`): `MainWindow._rigioca_con_motore` rigioca lo stesso mazzo con `params["_motore"]`;
* pulsante «Motori sul mazzo…» accanto a Vinta/Migliore/Peggiore (`ui/finestra_motori_mazzo.py`): mazzi notevoli (e quello del replay) × motori × profondità, con `tools/confronta_bt.py::confronta(elenco=[mazzo], parametri=…)`; i parametri di ogni mazzo sono quelli del replay (`_params_notevole`: look-ahead e ribaltamenti con cui è stato trovato). `giudizio()` dà per le vittorie l'efficienza (tempo, posizioni, mosse, fra i motori che non sono di riferimento) e per le sconfitte se le carte rimaste dipendono dal motore. Doppio clic: replay di quella riga.

## Stella ★ nell'elenco dei giochi

Se «Installa nel gioco» installa il motore ★ di un confronto fatto su quel gioco (anche se è già in uso, o è il motore standard), il blocco MOTORE-BT ha la riga `<Classe>.MOTORE_MIGLIORE = True` (`tools/motore_gioco.py::motore_migliore`) e `ui/game_list.py` disegna «nome ★» con un delegate: il testo della voce resta il nome del gioco. Installare un altro motore o rigenerare il gioco la toglie.

## Motori spuntati in partenza

Opzioni → «Motori del confronto…» (`ui/finestra_motori.py`): un riquadro per motore con casella, descrizione, pro e contro; la scelta sta nella chiave `motori_confronto` di `impostazioni.json` (None = quelli di `MOTIVI_PREDEFINITI`, con il motivo di ciascuno) e la leggono confronto e piano all'apertura (`motori_confronto()`). `PRO_CONTRO`, `MOTIVI_PREDEFINITI` e `scheda_motore` (il box che compare sopra un motore) stanno in `core/motori_bt.py`: un motore nuovo deve avere la sua voce in `PRO_CONTRO`.

Nelle tre scelte dei motori (confronto, piano, Opzioni) il tasto destro dà «Seleziona tutti» / «Deseleziona tutti» (`ui/menu_spunte.py`).

## Piano confronto motori BT

Strumenti → «Piano confronto motori BT» (anche pulsante nella finestra di confronto, che gli passa motori, profondità, mazzi e seme): `ui/finestra_piano.py::FinestraPiano` fa spuntare più giochi (quelli che passano i filtri); `PianoInCorso`, tenuto dalla finestra principale, esegue `tools/confronta_bt.py::confronta_piano` in un thread (un gioco dopo l'altro, un errore non ferma gli altri), annuncia ogni cambio di gioco nella riga di stato e alla fine salva e mostra un unico report (`report_piano`: migliore per gioco con McNemar contro il modello, classifica dei motori, tabella di ogni gioco) come `piano_confronto_<data_ora>.md` + `.csv` nella cartella `report`. Un piano alla volta; fermato (o chiudendo l'applicazione) salva i mazzi completi. Il salvataggio è `confronta_bt.salva_piano`, comune con la versione web (`web/confronto.py`).

**«Installa i motori migliori…»** (report at the end of a plan): `confronta_bt.proposte_motori(esiti)` lists the games whose best voice (`migliore_voce`) is not the game's own model, compared with the model at the nearest depth; `FinestraProposte` shows them with checkboxes and installs through `motore_gioco.installa_motore(..., migliore=True)` (one backup per game). Two McNemar tests, on wins and on decks ending better/worse (for games almost never won); since the best is picked among many combinations on the same decks, `sicuro` divides `ALFA` by their number (Bonferroni). Pre-checked = `sicuro` and at most `LENTEZZA_MASSIMA` times slower. Without «gioco» among the plan's engines there is nothing to propose.

## `docs/meccanismi_BT.md`, parte seconda

`docs/meccanismi_BT.md` part two explains the engines, why the hand-written models' alpha-beta never prunes (single player, beta stays +inf), the stock «clairvoyance» of all searches, other possible engines, and a fixed generator defect: games with random rules or a thought card save `_rng`'s state in `_salva()`/`_ripristina()`, and at the root of the generated S_ `gioca()` a random move is worth the starting score (its outcome is not looked at); S_Cavadenti_wiz now matches S_Cavadenti on 200 decks.
