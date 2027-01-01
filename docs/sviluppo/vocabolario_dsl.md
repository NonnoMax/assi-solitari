# Vocabolario del DSL del wizard e codice generato

Documentazione per sviluppatori (estratta da `CLAUDE.md`). Le liste del vocabolario
(`TIPI_ZONA`, `_DSL_*`, `_DISTRIB_SCHEMI`) sono la fonte di `docs/formato_analisi_gioco.md`:
quando cambiano, rigenerarlo con `.venv/bin/python -m ui.analisi_gioco --doc`.
Il wizard in generale è descritto in [wizard.md](wizard.md).

I commenti delle liste `_DSL_*` li legge anche l'utente: sono i significati del glossario
della Guida e dei tooltip della scheda Mosse (`ui/glossario_mosse.py`, dove stanno anche la
documentazione dei campi e cosa si scrive in «par» per ogni voce). Ogni voce nuova vuole il
suo commento, in italiano chiaro.

## Mosse di gruppo e sequenze

Le mosse di gruppo (`coppia(zona)`, `terna(zona)`, `gruppo(zona)`, `_genera_metodo_gruppo`) prendono carte libere da una o più zone separate da virgole e le tolgono dal gioco (`fuori_gioco`); le loro condizioni si valutano sull'intero gruppo (`_espr_condizione_gruppo`), con `valori_elenco` (parametro come `J,Q,K`) per gli insiemi fissi.

`sequenza(zona)` ha come parametro `tutte` (sequenze parziali) o `libere(z1,…)` (parziali, al più 1 + le pile vuote di quelle zone: le celle di FreeCell/Eight Off); la condizione `scende_seq_stesso_seme` costruisce in discesa su qualsiasi seme ma sposta solo serie dello stesso seme (`_COND_ORDINE_SEQUENZA`, Spider a 2 e 4 semi).

`carta_e_sopra(zona)`: una qualsiasi carta scoperta di una pila con tutte le carte che ha sopra, in qualunque ordine (Yukon, Scorpion, Wasp); la condizione guarda la carta più in basso del gruppo, le mosse sono `(nome, i_da, k, i_a)` come per le sequenze.

La condizione `nessuna_altra_mossa` funziona con ogni sorgente (anche pescata e distribuzione dal tallone, gruppi, `compatta`): la applica `_mosse_da_stato`, non il metodo della regola.

## Condizione `costruzione`

Una sola regola con parametri invece di una condizione per gioco: `ui/dsl_costruzione.py` (senza Qt; la sua docstring elenca le parole di `parametro`: direzione, vincolo di seme compreso `rotazione:cfqp`, `passo:N|scelta`, `giro`, `giro_salvo_base_asso`, `massimo:N`, `base:V`, `non_su:V`, `blocco:…`). `_espr_condizione` la trasforma in un'espressione in linea; per l'ordine delle sequenze e il punteggio del look-ahead (`da` = `_s[…]` / `_su`) si confrontano solo le due carte, e `blocco:` sostituisce il vincolo di seme. `passo:scelta` aggiunge il parametro di gioco «passo» (`self.PASSO`). Le nuove regole di costruzione vanno aggiunte qui, non come nuove voci di `_DSL_CONDIZIONI`.

Condizioni per aprire le basi (`dsl_costruzione.APERTURE`, costruite da `apertura()`, leggono le altre pile della zona di destinazione): `valore_delle_basi`, `valore_basi_avviate`, `seme_delle_basi`, `base_unica`, `base_in_sequenza`, `apre_colonna_basi`, `apre_a_colori`, `osmosi`, `colore_diverso`. La distribuzione `re_sulle_prime` mette un Re sulle prime `carte` pile di una zona a più pile (`re` su una zona a più pile non è ancora realizzata: distribuisce carte normali).

Schemi di distribuzione oltre a quelli di base: `scelte` (carte indicate prese dal mazzo, campo di passo `scelte`; questi passi vanno per primi), `in_fondo`, `per_pila_distinte`, `fino_a`, `becco` (Penguin), `al_posto` (zona a più pile: ogni carta rimasta nel mazzo va nella pila del suo valore tramite `_posto_della_carta`, senza bisogno di tallone; Archway) e `n_carte` con `scelte: "1>basi"` (valori dirottati). La chiave `scelte` si scrive solo se non è vuota, così il codice generato degli altri giochi non cambia. Mazzi ridotti: `mazzo.senza` / meta `senza` (campo «Senza:» del wizard) → costante `SENZA` che filtra `valori`. Altre parole di `costruzione`: `passo:posto`, `passo:zona=<z>`, `fino:V`, `fino_posto`, `stessa_posizione`; condizioni `prima_pila_vuota`, `solo_carta_di_partenza`, `apre_o_continua` (dare carta per carta come mossa), `vuota_sotto_base`.

**Vincoli delle regole** (`ui/dsl_vincoli.py`): il testo dopo `|` in `parametro`; `_get_mosse_dsl` lo separa in `m["vincoli"]`, il generatore produce i filtri `_ammesse_<rule>()` e i contatori `_usi_*`, `_turno_*`, `_ultima_*` (che fanno parte della posizione). Le parole ammesse sono elencate nella docstring del modulo; le nuove vanno aggiunte lì.

Adiacenze nella griglia (lotto 7): vincoli `trapunta`, `rovesciata`, `estremi`, `corta`, `adiacenti`, `di`, `birilli`, `accanto`, `labirinto`; condizione `blocco_somma`; ridistribuzione `righe:N`; risultati `fuori_fila(zona:N)`, `fuori_labirinto(zona)`.

Punteggi e vittorie speciali (lotto 8): vincoli `solo`, `contato`, `in_serie`, `vicina`, `azzera`, `a_vuoto`; condizione `tra_uguali`; risultati `somma_cime`, `fuori_torre`, `punti_poker`, `punti_cribbage(zone:N,starter:1)`. Un contatore `mosse(...)` non conta il ribaltamento del tallone.

Gruppi e basi per colore (lotto 10): vincoli `ordine`, `figura_e_somma`, `diversi`, `per_colore`; schemi di distribuzione `quante`, `di_mezzo`. Una distribuzione dal tallone condizionata a `nessuna_altra_mossa` non può mai avvenire se le mosse rimaste fanno solo andare avanti e indietro le carte.

Distribuzioni speciali (lotto 11): vincoli `sotto_libera`, `catena`; effetti `nuova_riga`, `semina`, `esilio`; schemi di distribuzione `in_base`, `con_basi`, `esilio`; opzione di raccolta `colonne:N`.

Lotto 12: vincoli `indicata`, `in_linea`, `buchi`, `non_a_posto`, `scambio`, `sostituibile`; effetti `cribbage`, `cerca_reale`, `scambia_re`; schema di distribuzione `doppio`; risultati `punti_mancanti`, `coperte_o_fuori_posto`; `coppia(zona)` può andare a `base_del_seme`. Gli effetti in `_EFFETTI_A_PULSANTE` (`ui/gioca_partita.py`) hanno un pulsante sul tavolo.

Lotto 13 (giochi di Dossena): vincoli `su_vuota:<seme>`, `apre_con:<valore>`, `seme_unico`, `da_min:N`, `tiene_una` (mossa di gruppo: la prima carta resta) e `re_in_fondo:<zona>` (dopo la mossa — e dopo la distribuzione, `_genera_distribuzione` — ogni Re rimasto scoperto in cima a una pila di quella zona va in fondo alla pila, aggiornando `<zona>_coperte`); parametro `+Nm` di `ogni_carta(zona)` (la carta di mezzo esce, Biscione); fine `coincidenza` con zone `banco:3` (il conteggio riparte dopo il 3, `_ciclo_conteggio`); il risultato `punti_poker(zona:Nd)` conta anche le due diagonali; una distribuzione dal tallone con `zona_vuota` avviene solo quando la zona di destinazione è vuota.

Opzioni di ridistribuzione (`_par_raccolta`, nelle mosse `tutta(zona)`): `giri:N` (limite di usi, parametro `n_round`, anche per `capovolgi`/`mescola`), `inverso`, `ordine`, `per:N`. Parametri delle mosse dal tallone: `mescola` (rimescola il tallone riciclato), `extra:N>zona[,salvo_ultimo]` (distribuisce anche in una pila). Condizioni `tallone_vuoto`, `a_turno`; parola `sequenza:K.1.J…` di `costruzione`.

Risultato `fuori_base(zona:valore,…)`: carte del mazzo che non stanno in pile con quel valore come carta in fondo (Devil's Grip).

Lotto 14 (ultimi giochi di Dossena): vincoli `legata`, `apre_prima`, `apre_dopo`, `a_rotazione`, `una_per_giro`, `dopo_carta`, `progresso`, `intera`, `valori`, `mai_su`, `al_massimo`, `arrivo_libero`, `contigua`, `sul_bordo`, `riga_del_seme`, `doppia_a_posto`, `ponte`, `primo_posto`, `catena:<su>+<giu>+colore` (basi a più pile); effetto `scivola`; opzioni di ridistribuzione `ordine_libero:N`, `vuoti_a_caso`, `vuoti_prima`; opzione di distribuzione dal tallone `salta:<zona>=N`; schemi di distribuzione `al_massimo`, `mazzi_in_fila`; risultati `fuori_serie(zona:sale)`, `fuori_riga(zona)`. Significati: docstring di `ui/dsl_vincoli.py` (fa anche da glossario). Lo stato che cambia le mosse legali (`_prossima_*`, `_serviti_*`, `_da_sistemare_*`, `_uscita_*`, `_semi_riga`, `_verso_*`: `_NELLA_CHIAVE` nel generatore) sta nella chiave della posizione, a differenza dei semplici contatori. I vincoli in cui conta il posto nella griglia (`dsl_vincoli.DI_POSTO`) tengono come mossa «pila intera su una pila vuota»; quelli controllati carta per carta (`CARTA_PER_CARTA`) richiedono `cima(zona)` del tallone, non `tallone`. In `sequenza:` l'Asso si può scrivere `A` o `1`.

## Zone «sistemate»

Campo `sistemate` della zona (casella nella riga della zona, `zone[].sistemate` nell'analisi, tipi `vocabolario_wizard.TIPI_SISTEMATE`): le carte della zona non contano in `_carte_rimaste()` (basi senza seme o due per seme, Black Hole); la zona resta fuori da `tutte_zone_vuote`. `basi_complete` su una zona così, o su una zona a più pile riempita dalla distribuzione `assi`, significa `_carte_rimaste() == 0`. In un gioco con meno di quattro semi e basi `assi` di questo tipo il motore riceve `SEMI_USATI` (altrimenti alcune basi partono con un seme che il mazzo non ha).

## Tipi di zona

- `file_aperte` (file di carte scoperte, entrambe le estremità libere).
- `carta_pensata` (una carta che il gioco «pensa» a caso tra quelle non ancora in `scarti`/basi, `_pensa()` dopo la distribuzione e a ogni mossa, `self._rng` seminato dal mazzo).
- `piramide` (distribuzione `piramide`, sorgente `esposta(zona)`, i posti liberati diventano None).
- `tripeaks` (distribuzione `tripeaks` con N righe: 3, 6, 9… carte e una base comune di 3·(N-1)+1; stessa `esposta(zona)`; le coperture sono date da `core/geometria.py::coprenti_tripeaks`, le carte coperte sono disegnate a faccia in giù dal builder e dal tavolo della partita a mano; esempi `S_TriPeaks_wiz`, `S_TriPeaks_a_giro_wiz`).
- `circolare` come lista di pile.
- `cornice` (Crescent: pile lungo i lati di un rettangolo, campo `lati` della zona come `sinistra:3,alto:10,destra:3` — lati nell'ordine delle pile, in senso orario, le righe prendono gli angoli, i numeri sono facoltativi e altrimenti si dividono secondo la forma della zona nel Designer; un lato aperto o tutti e quattro; si vedono solo la carta in cima e il numero di carte; geometria in `core/geometria.py`, comune a builder generati, partita a mano e Designer; le zone il cui rettangolo sta dentro — le basi — sono messe dentro la cornice dal `_disponi` della partita a mano e disegnate sopra di essa nel Designer).
- `contatore`: può mostrare `_carte_rimaste()` (campo `conta` della zona: `carte_rimaste`, `carte_uscite` o `a_mano`, lista `_CONTEGGI_CONTATORE`), calcolato in `_build_snapshot`.

### Disposizione (campo `disposizione` della zona)

`croce` / `angoli`: 4 pile nelle braccia / agli angoli di un quadrato 3×3, condiviso con le zone `stella` (`stella:0` = centro); Florentine Patience: bracci, basi (`basi_seme`: la base della carta iniziale in alto a sinistra nella partita a mano) e centro.

`specchio` (solo `righe`): file a coppie ai due lati del centro, le pari aperte verso sinistra e le dispari verso destra (Fortress; le basi in colonna in mezzo sono una zona a parte).

`due_colonne` (solo `griglia`): la prima metà delle pile in una colonna a destra, l'altra a sinistra; le zone in mezzo sono a parte. Con la distribuzione `con_basi` (Four Corners) il gioco salva `_righe_semi` e la partita a mano mette le basi di ogni seme sulla sua riga.

`triangolo` (solo `griglia`): file sempre più corte e centrate, la più lunga in alto (Bowling: 10 pile → 4, 3, 2, 1; la pila 0 è in alto a sinistra), `core/geometria.py::posti_triangolo`.

Il campo `disposizione` della zona (lista `_DISPOSIZIONI`, tendina modificabile «Disposizione» nella riga della zona, solo per `pila`, `colonne`, `righe`, `griglia`, `file_aperte` = `vocabolario_wizard.TIPI_DISPOSIZIONE`; `props["disposizione"]` dell'oggetto del Designer; chiave `zone[].disposizione` dell'analisi) cambia solo come si disegnano le pile, mai le regole o la logica del gioco generato. Geometria in `core/geometria.py` (`leggi_disposizione`, `stella_in_rettangolo`, `serpente`), comune a builder generati, partita a mano e Designer:

- `stella:N` — pile sull'anello N attorno al centro di una stella (1 = attorno al centro): fino a 8 pile negli angoli e a metà dei lati, in senso orario dall'alto a sinistra; 9 pile sull'anello 1 = griglia 3×3 riga per riga; con più pile si usa tutto l'anello. Più zone `stella` sono anelli concentrici con lo stesso centro, disegnati nel rettangolo che li contiene tutti nel Designer (rettangoli concentrici; lo possiede la zona dell'anello esterno, quelle interne la seguono nel `_disponi` della partita a mano, riquadro `_stella_*` del builder). `stella:0` è il centro stesso (una pila, per esempio una `pila`: il builder avvolge la sua lista piatta di carte come una pila sola). Si vedono solo la carta in cima e il numero di carte. Stella: basi `stella:3`, cornice `stella:2`, mazzetti `stella:1`, centro `stella:0`.
- `serpente` — le carte di ogni pila posate una alla volta da sinistra a destra senza sovrapporsi; al bordo la carta seguente va sotto l'ultima e il verso si inverte. La partita a mano dimensiona le carte perché ci stia tutto il mazzo (`_mazzo_orig`), così non cambiano misura durante il gioco; la scheda Partita (carte fisse 48×64) usa la larghezza del tavolo e cresce verso il basso. Serpentone: `fila` (`file_aperte`, 1 pila).

La chiave facoltativa `"conta"` di un nodo fa mostrare alla scheda Partita il numero di carte della pila; `"carte"` lo mostra solo con l'opzione «Numero di carte su tutte le pile» (vedi [tavolo_e_mazzi.md](tavolo_e_mazzi.md)).

## Sorgenti, destinazioni, effetti

- Sorgenti `ogni_carta(zona)` (qualsiasi carta di una pila; il parametro `+N` la confronta con la carta N posti dopo, Serpentone) e `tutta(z1,z2)` (effetti `capovolgi`, `mescola`, `ridistribuisci` al massimo `n_round` volte).
- Condizione di gruppo `stessa_riga_o_colonna` (solo `coppia`/`terna`/`gruppo` su una zona `griglia`, parametro `colonne:N`, che può stare accanto a una somma da raggiungere, come `13,colonne:5`).
- Condizione di gruppo `stesso_seme_senza_assi`: stesso seme e nessun Asso nel gruppo (Aces Square: alla fine restano i quattro Assi).
- Effetto `compatta` (solo `tallone` → `ogni_pila(zona)` di una `griglia`): le carte scivolano nelle prime caselle in ordine di lettura e il resto si distribuisce dal tallone; è lecita quando c'è un buco prima di una carta, o una casella vuota e carte nel tallone. È una mossa facoltativa; la partita a mano le dà un pulsante sul tavolo (tasto M). Aces Square.
- Effetto `porta_al_posto` (solo `ogni_carta(zona)` su una zona `file_aperte`, destinazione `fuori_gioco`, parametro `+N`/`-N`; altrimenti è elencato in «Cosa resta da fare»): la carta scelta esce dal gioco e la carta N posti dopo ne prende il posto (Accordion, `+1` e `+3`).
- Sorgente `tutta(zona)` con effetto `ruota`: porta in cima la carta in fondo a ogni pila, al massimo `n_round` volte («Mescola» di Crescent; la finestra della partita a mano offre queste mosse su tutto il tavolo con un pulsante, tasto M).
- Destinazione `posto_della_carta(zona)` con effetto `scambia_cima` (Edvige, Strigoli); `scambia_cima` scopre una pila le cui carte sono state tutte sostituite; in una zona coperta la carta va scoperta sotto quelle coperte, contata in `self.<zona>_scoperte_sotto` (tra le prime `<zona>_coperte` carte dal fondo, quante sono scoperte; la leggono `gioca_partita.coperte_della_zona` e il builder generato).
- La destinazione `sotto(zona)` mette le carte sotto una pila (carte vinte sotto il tallone).
- La sorgente `tallone` verso una zona a più pile dà una carta per pila (`_genera_metodo_distribuisci`); i parametri `per_pila:N`, `lascia:K` (lascia K carte nel tallone) e `ultime:K` (lecita solo quando restano al più K carte) la modificano (`_par_distribuzione`; queste regole non aggiungono «Carte per pescata»; Algerian Patience).
- La sorgente `tallone` (pesca `CARTE_PESCATE` carte in una pila, `_genera_metodo_pesca`) rispetta solo la condizione `zona_vuota` (pesca solo su una destinazione vuota: Orologio); le altre condizioni restano come commento `DA COMPLETARE`.
- Effetto `obbligatoria` (se è lecita è l'unica mossa) e condizione `nessuna_altra_mossa`.
- Effetto `automatica` (generato come `nessuno`; la finestra della partita a mano applica da sé questa mossa finché è la prima lecita per priorità — vedi [partita_a_mano.md](partita_a_mano.md)).
- Contatore `conta: mosse(<regola>)` con fine `coincidenza` (Carcerato) o opzione di mossa `contato:<contatore>` (Hit or Miss). Il contatore conta le carte girate; lo snapshot ha anche `<contatore>_detto`, il valore detto con l'ultima carta («Asso», 2 … K: `_contatore_detto()`), che il tavolo della partita a mano e il builder generato mostrano al posto del numero.

## Condizioni

- `stesso_seme_adiacente_circolare` (stesso seme, ±1 con l'Asso accanto al Re).
- `non_carta_di_partenza` (la carta di partenza di una base non si muove).
- `sale_dalla_base` (con il passo di distribuzione `prima_carta`, sotto).
- `scende_seq_stesso_seme`, `nessuna_altra_mossa` (vedi sopra).
- Fine `quarto_re` (zona = l'orologio: la carta rivelata è un Re e tre sono già sotto l'ultima pila; The Clock). Effetto `gira_sotto` (`ogni_pila(zona)` → `posto_della_carta(zona)` nella stessa zona): la carta scoperta in cima alla pila corrente (`self._corrente`, all'inizio l'ultima pila rivelata) va scoperta sotto la pila del suo posto e si gira la carta in cima a quella pila. Disposizione `orologio` in una zona `circolare`: le prime n-1 pile sono le ore (pila 0 = ore 1) e l'ultima sta al centro (`core/geometria.py::posto_in_cerchio`, usata da builder e partita a mano); disposizione `arco` in una zona `cornice`: le pile sulla metà superiore di un'ellisse che riempie la zona, dal basso a sinistra passando in alto fino al basso a destra (stesso ordine di `sinistra,alto,destra`; `core/geometria.py::arco_in_rettangolo`, misura delle carte da `carta_arco`, usata da builder, Designer e partita a mano), con le zone disegnate dentro che restano sotto l'arco (La Chatelaine); disposizione `ore`: tutte le n pile sono le ore (pila 0 = ore 1, l'ultima in alto) e il centro è un'altra zona dentro il cerchio (Watch; una zona disegnata dentro una zona `circolare` nel Designer la segue nella partita a mano, come le zone dentro una `cornice`); le zone `circolare` con `_coperte` mostrano le cime coperte.
- `non_maggiore` (destinazione vuota, o rango ≤ quello della carta in cima, qualsiasi seme; centro di Stella: `valori_elenco` J,Q,K **e** `non_maggiore`).

## Distribuzione

- Passi di distribuzione `in_fila`, `prima_carta` (le basi partono da `_valore_base`, condizione `sale_dalla_base`) e `assi` su una zona a più pile (le basi di due mazzi; se il mazzo non ha assi vengono aggiunti, `_assi_aggiunti`).
- Il passo di distribuzione `re` mette un Re su ogni base (basi che scendono, Crescent).
- L'avviso sulla distribuzione per il passo `resto` mancante scatta solo quando avanzano davvero carte (`_carte_distribuite`).

## Risultato e vittoria

Il valore di una partita è il campo «risultato» dell'Output (`meta.risultato`, `output.risultato` nell'analisi, lista `_RISULTATI`: `carte_rimaste`, `carte_in(z,…)`, `contatore(z)`, `fuori_posto(z)`, `coperte(z,…)` = carte ancora coperte (zone a più pile con `_coperte`: quelle non ancora girate; altre zone: tutte le loro carte — The Clock), `fuori_serie(z,…)` = carte non comprese in una serie completa K→A scoperta e dello stesso seme lasciata sul tavolo (`z:colori_alterni`, `z:qualsiasi_seme`: altre serie, `z:sale`: A→K; questi tre contano anche le carte che non stanno in quelle pile; un suffisso vale per tutte le zone, tabella `_SERIE` nel generatore), con ` - N` facoltativo; il tipo di fine `risultato_zero` ferma appena vale 0 — Scorpion, Wasp), generato come `_risultato()`: una partita è vinta quando finisce con risultato 0 (le condizioni di fine la fermano soltanto; una partita fermata con STOP non è mai vinta), e `_esito(mosse)` dà vittoria/sconfitta/None alla finestra della partita a mano.

## Mazzo e parametri

Scelta del mazzo: `mazzo.valori` dell'analisi `"40|52"` / `"52|40"` (il primo è il predefinito del parametro «Tipo mazzo», tendina `_cb_mazzo_def` del wizard, meta `mazzo_def`); un parametro numerico di condizione `"8|11"` significa 8 con 40 carte, 11 con 52 (`_par_numero`, Otto); con la scelta del mazzo, le zone riempite da `posto_della_carta` hanno una pila per posto secondo il mazzo scelto (`_pile_secondo_mazzo`: Strigoli 36/48).

I parametri interi hanno minimo e massimo (campi della riga del parametro; `parametri[].min/max` e `strategia.lookahead_min_max` nell'analisi, look-ahead massimo predefinito 8). Il parametro `mostra_log` non c'è più (non aveva mai effetto: il motore passa `ok_mostra=False`).

## Come il codice generato tratta il mazzo

I giochi generati trattano il mazzo come a mano: le pile sono liste il cui ultimo elemento è la cima; il mazzo mescolato `m` si tiene coperto e si distribuisce da `m[0]`, le carte date una alla volta si ammucchiano, `resto` posa la mano rimasta così com'è (`reversed`, quindi la cima del tallone è la carta seguente del mazzo: per questo D_Otto_wiz è identico a D_Otto su ogni mazzo), dal tallone si pesca sempre dalla cima, un pozzo riciclato si capovolge e va sotto il tallone (`[0:0] = pozzo[::-1]`), e la destinazione `sotto(zona)` mette le carte sotto una pila (carte vinte sotto il tallone). `_carte_rimaste()` conta il mazzo meno le carte in `basi_seme`, `scarti` e `_uscite`.

## Look-ahead generato

Il look-ahead generato (`lookahead_regole`) dà punti alle carte sistemate, alle carte coperte e a quelle già in ordine di costruzione, pesca dal tallone dopo `PESCA_DOPO` mosse senza miglioramenti, riempie prima le pile vuote quando la distribuzione richiede `nessuna_pila_vuota`, e si arrende dopo `STALLO` mosse senza un nuovo punteggio migliore. Motori alternativi: [motori_bt.md](motori_bt.md).

- «Con rimescolamento»: ogni regola dal tallone con effetto `ricicla_*` (`_ricicli_pozzo()`), e ogni regola `capovolgi` che porta `tutta(<una sola pila>)` in una `pila_coperta` (`_capovolgi_pozzo()`, Orologio), dà al gioco il parametro sì/no `rimescola` («Con rimescolamento»; acceso in partenza con l'opzione di regola `mescola`, o da una riga di parametro `rimescola`) e `self.RIMESCOLA`; il riciclo fa allora `self._rng.shuffle(tallone)` (`_rng` seminato dal mazzo, salvato in `_salva`). La `_casuale(mossa)` generata dice quali mosse sono casuali (regole `mescola`/`ridistribuisci`, e il riciclo o quel `capovolgi` quando `RIMESCOLA`): il look-ahead generato, `core/motori_bt.py::Ricerca.casuale` e `ui/gioco_automatico.py` le saltano, così una ricerca non vede mai l'ordine rimescolato.

- `cerca_reale` (Royal Flush): una mossa per pila, da sinistra; le pile senza niente da scartare si saltano nella stessa mossa, quindi ogni mossa scarta da una sola pila (o ridistribuisce). Stato `_tolte`, `_reale`, `_cercata`. La `_suggerimento()` generata dice che cosa fa la prossima mossa; `ui/gioca_partita.py` mostra nella riga di stato la `_suggerimento()` di qualsiasi gioco.

**Disposizione `celle`**: `celle:x,y;x,y;…` dà un posto (colonna,riga, anche a metà) a ogni pila: piramidi, croci, quadrati (si vede la cima). Una zona `celle` il cui rettangolo sta dentro quello di un'altra zona `celle` usa la griglia di posti di quella che la contiene (basi in mezzo al quadrato, Sultano al centro); il suo rettangolo va comunque messo dove cadono le sue celle, per la scheda «Partita». Le zone `colonne` con `forma` su più righe si dispongono su più file nella partita a mano.

**Disposizione `trapunta`** (griglia): carte alternate in piedi e coricate, incastrate (`Tavolo._disponi`); `disegna_carta` ruota la carta quando il rettangolo è più largo che alto. Nella scheda «Partita» (builder del wizard) i nodi coricati hanno `"coricata": True`: `output_panel` e `scala_tavolo` scambiano larghezza e altezza.

### Disposizione `cerchio` (solo `circolare`)
Pile su un cerchio dal diametro disegnato nel Designer (la prima in alto, poi in senso orario). Le carte hanno la misura normale e non si rimpiccioliscono né si sovrappongono per forza (`ui/gioca_partita.py::_disponi`): un cerchio più piccolo disegnato dentro un altro gli è concentrico (Aldebaran: 8 carte a stella e 8 sui prolungamenti dei raggi). Senza `cerchio` il diametro si adatta alla carta e un anello interno impone un minimo all'esterno.

## Giochi a punti: soglia e ciclo sulle soglie

Con un risultato `punti_*(…:N)` il codice generato ha l'attributo di classe `SOGLIA = N` e `_risultato` usa `self.SOGLIA`. Chi scrive un gioco a punti a mano faccia lo stesso: la scheda dei parametri mostra «Cicla da… a… passo» (`ui/param_panel.py`), `GameEngine` gioca puntando alla soglia più alta, valuta le stesse partite a ogni soglia (`core/statistiche.py::valuta_soglie`, significativa con almeno 30 vittorie e 30 sconfitte) e il Log ne scrive la tabella. Le altre statistiche restano riferite a `SOGLIA`.

- Disposizione `figura:x,y,angolo;…` (Udienze reali): figura libera, con le carte anche in obliquo. Per ogni pila il centro in larghezze di carta e i gradi in senso orario (90 = coricata); le zone «figura» hanno la stessa origine e stanno nel rettangolo che le contiene nel Designer (`core/geometria.py::quadro_figura`, partita a mano e rigiocata; lo schema del Designer non le inclina).
  In una zona «figura» a pila singola con più posti (l'arco di Ventaglio) le carte sono stese: la cima al primo posto. Le zone `colonne` scendono a ventaglio; un contatore disegnato dentro la figura resta al suo posto; il nome di una zona compare solo se non finisce sotto una carta.
  Dopo l'angolo, `destra` o `basso` apre quella pila a ventaglio in quel verso, centrata sul suo posto (Sette-campana): `core/geometria.py::versi_figura` e `spazi_ventagli`, che stringe il ventaglio prima delle pile vicine. `leggi_disposizione` restituisce comunque terne (x, y, angolo).

## Avventure con le carte: punti, arma, stanze (28/12/2026)

Scritto per Scoundrel (`analisi/S_Scoundrel_wiz.json`, stessi risultati di `giochi/S_Scoundrel.py` scritto a mano), senza nomi suoi nel generatore.

- **Contatore di punti**: zona `contatore` con `conta: punti(start:max)` (`_contatori_punti`). Vincolo `punti:<counter>=+valore|-valore|-differenza|+N|-N` (`_righe_punti`, dopo la mossa, limitato a 0..max); `punti_volte:N` solo per i primi N usi dall'`azzera` di un'altra regola.
- **Fine `punti_a_zero`** come sconfitta fa di quel contatore i punti vita (`_punti_vita()`), e solo allora il gioco generato cambia forma: nessuna mossa a 0, `_risultato` +1 per la carta che ha ucciso, `_valuta` con mosse obbligate (la posizione attuale non è mai un'opzione), `_punteggio` da `_righe_punteggio_vita` (pesi `PESI`), niente `STALLO`/`PESCA_DOPO`, `_usi_*` nella chiave della posizione e gli scarti fuori, `_conosciute` (carte rimesse sotto il tallone, già viste: `_carte_tallone` non le conta), `_testo_mossa` e `_etichetta_zona` per la partita a mano. I ruoli (arma, con l'arma, danno, cura) vengono dalle regole: `_regole_avventura`.
- **`deboli:pari|meno|scelta`**: con due o più carte sulla destinazione, la carta spostata non vale più dell'ultima; `scelta` legge il parametro di gioco sì/no `pari` (aggiunto se il wizard non ne ha).
- **`unica`**: come l'effetto `obbligatoria`, qualunque sia l'effetto. Effetto **`sostituisce`**: prima la pila di destinazione va negli scarti. Opzione del tallone **`nei_vuoti:N`**: una carta in ogni pila vuota, quando ne sono vuote almeno N.
- **Mazzo**: `meta["senza"]` accetta `J:cq` (`carte_tolte`, costante `SENZA_CARTE`); `meta["forza"]` (`A=14`, costante `FORZA`, metodo `_forza`) è il valore in punti, `_rango` resta il rango. `meta["genere"]` → `GIOCO_INFO["genere"]`.

## Jolly, basi legate, pile legate (27/12/2026)

- **Jolly**: campo del mazzo `meta["jolly"]` (`mazzo.jolly` nell'analisi), scritto solo se diverso da zero. La carta è `JOLLY = ("JO", "j")` (`core/vocabolario_wizard.py`), disegnata `JO★`. `_rango` dà -100, e `_espr_condizione` avvolge ogni condizione di rango o colore (`_COND_SENZA_JOLLY`) perché sia falsa quando una delle due carte è un jolly; solo la condizione `jolly` (la carta spostata o che riceve è un jolly) lo lascia muovere. `base_del_seme` non ha una pila per lui. Il codice che legge il testo delle carte deve accettare `JO` e `★` (`ui/output_panel.py`, `web/statico/app.js`), e i semi letti dal mazzo devono saltare `j` (`core/semi.py`). I mazzi di carte non hanno l'immagine del jolly: si usa la carta disegnata.
- **`ordine_comune`** (condizione, Genesis): ogni base prende alla posizione k il rango che le basi più lunghe hanno già in k. **`verso_comune`** (vincolo, The Little Corporal): la prima base con due carte fissa il verso per tutte. `prima_carta` con `scelte: "tutte"` mette sulle basi tutte le carte del rango estratto.
- **`coperte: alternate`** (distribuzione, Trillium): `<zona>_coperte` conta ancora dal fondo fino alla carta coperta più alta; `<zona>_viste` contiene le posizioni date scoperte sotto di essa, e `_scopri_<zona>()`, chiamata dopo ogni mossa, le unisce alla serie quando nulla le copre più.
- **`<zona>_girate`** (proprietà): posizioni coperte di ogni pila, solo per le zone in cui non sono semplicemente le prime: distribuzioni alternate e pile bloccate. La vista del tavolo (snapshot) e la partita a mano (`core/tavolo_mano.py::coperte_della_zona`) la leggono quando c'è.
- **`riempi_da_destra`** (vincolo, Moving Left): dopo una mossa che svuota la pila di partenza, questa prende le carte scoperte della pila alla sua destra, e così via. Va messo in ogni regola che toglie carte da quella zona.
- **`bloccata_da:<zona>`** (Flipper) e **`sovrapposte:3+4+5`** (Guardian): la pila non si può usare come sorgente o destinazione finché la casella corrispondente è occupata, o finché una delle due pile sopra di essa ha carte (`dsl_vincoli.pile_sopra`). `posti_arrivo:1+2+3` limita le pile di destinazione.
