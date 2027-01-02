# Versione web (in locale e nel browser)

Documentazione per sviluppatori. `python -m web` (o `python main.py --web`) avvia un server su
`http://127.0.0.1:8421/` e apre il browser; lo si spegne con Ctrl+C o con «Spegni» nella pagina.
Usa la stessa cartella dei dati dell'applicazione (`core/percorsi.py`): tema, mazzo di carte, note,
giochi modificati e Database Partite, dove entrano anche le analisi fatte dal web. Solo libreria
standard di Python: nessun pacchetto nuovo, e PyQt non serve.

| File | Che cosa fa |
|---|---|
| `web/server.py` | richieste HTTP, file della pagina, controlli di provenienza |
| `web/servizio.py` | elenco e schede dei giochi, controllo dei parametri, analisi e replay; non sa nulla di HTTP |
| `web/lavoro.py` | un'analisi o un replay in un processo a parte: riga JSON in ingresso, notizie JSON in uscita |
| `web/tavolo.py` | snapshot di un replay → carte già posizionate (`ui/scala_tavolo.py`) |
| `web/mano.py` | gioco a mano: partite aperte, azioni della pagina, tavolo da disegnare |
| `web/wizard.py` | il wizard: vocabolario, apertura di un gioco, codice e «Cosa resta da fare», giochi in prova |
| `web/archivio.py` | Database Partite e scelte dei piani: tabelle già scritte, cancellazione, registrazione delle analisi |
| `web/piani.py` | il piano di analisi e quello di confronto in corso nel server, un gioco dopo l'altro (`Piano`, `Confronto`) |
| `web/confronto.py` | piano di confronto: controllo della richiesta, un gioco con più motori, report |
| `web/solitari.py` | Database Solitari: elenco, scheda, modifiche, richiesta per la chat e importazione della risposta |
| `web/menu.py` | riga dei menu: opzioni, temi, testi di aiuto; controllo delle opzioni arrivate dalla pagina |
| `web/rifiuto.py` | `Rifiuto`: l'errore che la pagina mostra così com'è |
| `web/statico/` | la pagina: `index.html`, `stile.css`, `app.js`, `mano.js`, `wizard.js`, `designer.js`, `palette.js`, `miei_giochi.js`, `archivio.js`, `piani.js`, `confronto.js`, `solitari.js`, `scrivi.js` («Scrivi all'autore…», compone il messaggio come `core/commenti.py`), `tema.js`, `menu.js` (JavaScript senza librerie) |
| `web/nel_browser.py`, `web/statico/browser/` | la versione senza server (vedi sotto) |

- **Codice comune con l'applicazione**: `core/esecuzione.py` (l'analisi), `core/resoconto.py` (righe
  del Log e colonne), `core/catalogo_giochi.py` (elenco e filtri). A parità di seme i numeri sono gli stessi.
- **Processi**: ogni lavoro è `sys.executable -m web.lavoro`. `stop` sull'ingresso ferma l'analisi
  dopo la partita in corso; se il server sparisce l'ingresso si chiude e il processo finisce. Al
  massimo `MASSIMO_LAVORI` insieme; gli ultimi `LAVORI_TENUTI` finiti restano per i mazzi notevoli.
- **Notizie**: la pagina chiede `/api/lavori/<id>?da=N` e il server risponde appena c'è qualcosa.
- **Sicurezza**: ascolto solo su 127.0.0.1; si rifiutano `Host` e `Origin` estranei e i POST non JSON
  (una pagina di un altro sito non può comandare il programma). Il gioco si sceglie per nome
  dall'elenco, mai per percorso; i parametri si controllano con `controlla_parametri`.
- **Colori**: `/tema.css` dà i colori scelti nell'applicazione, presi da `ui/palette.py`, come variabili CSS (`--accent2`…).
- **Frequenze**: un istogramma per livello, con gli stessi assi; niente curve adattate.
- **Replay**: tutte le mosse arrivano insieme, disegnate in SVG; la misura si calcola una volta
  sull'area della scheda. `D_Orologio` ha un disegno suo (`tavolo._orologio`).
  I comandi stanno sopra il tavolo, così si vedono anche se il fondo della finestra è coperto.
- **Finestra della partita**: come nell'applicazione, la partita a mano ha una finestra sua (`window.open`, la stessa
  pagina con `?finestra=mano`, di cui si vede solo `#mano`). `apriPartita` (`mano.js`) la apre subito, finché vale il
  clic, poi le lascia in `sessionStorage` scheda, parametri ed eventuale mazzo. Senza server usa il Python della pagina
  che l'ha aperta (`ponte.js`). Carte, tema e opzioni cambiati in un'altra finestra arrivano con l'evento `storage`.
- **Gioco a mano**: regole di `core/partita_mano.py` e disposizione di `core/tavolo_mano.py`, le stesse
  della finestra «Gioca» dell'applicazione. La pagina manda clic e trascinamenti a
  `/api/mano/azione` e riceve il tavolo intero (`PartitaWeb.stato`); le carte coperte arrivano come
  `##`. `turno` cambia a ogni posizione: un'azione su un tavolo vecchio non si fa. Al massimo
  `MASSIMO_PARTITE` partite aperte; col server le partite finite entrano nel Database Partite.
  Nella pagina manca ancora il gioco automatico.
- **Effetti speciali**: quali carte volano o esplodono lo dicono `carte_sparite` e `voli_delle_carte`
  (`core/partita_mano.py`), le stesse della finestra; `web/mano.py` le mette in `stato()["effetti"]` e `mano.js` le
  anima (come `ui/effetti_carte.py`: chi cambia un effetto guardi l'altro). Spenti da Opzioni o con «riduci animazioni».
- **Riga di stato** in fondo (`attivita()` in `app.js`): lavoro in corso, avanzamento, durata; il
  suggerimento elenca le ultime notizie con l'ora, come `ui/barra_stato.py`.
- **Filtri**: finestra `<dialog>` con gli stessi gruppi di `ui/finestra_filtri.py` (`FILTRI`, `SEZIONI_FILTRI`).
- **Salva mazzo**: `/api/mazzo` scrive il file con `file_salvati.scrivi_mazzo`, lo stesso dell'applicazione,
  nella cartella dei mazzi: da File → «File salvati…» lo si rigioca.
- **Su un altro computer**: basta Python con la cartella del programma, ma il server è fatto per una
  persona sola (niente accesso con password, dati e limiti comuni, «Spegni» per chiunque). Per usarlo
  da lontano così com'è: `ssh -L 8421:127.0.0.1:8421 <server>`. Non va esposto su Internet.

## Riga dei menu

File, Strumenti, Opzioni, Aiuto e «🎲 Solitario del giorno», come nell'applicazione (`menu.js`, tabella `MENU`).
Voci e testi arrivano da `/api/menu` (nel sito `dati/<lingua>/menu.json`): sono quelli comuni con la finestra
(`impostazioni.OPZIONI_GIOCO`, `core/semi.py`, `ui/palette.py`, `core/testo_scopo.py`). Un'opzione sì/no
nuova in `OPZIONI_GIOCO` compare da sola nella pagina.

- **Le scelte restano nel browser** (`localStorage`: `opzioni`, `tema`, `mazzo`) e non toccano
  `impostazioni.json` né `tema.json`. `opzioni` contiene solo quelle diverse dall'applicazione.
- **Opzioni di gioco**: `chiedi()` le aggiunge a ogni richiesta; server e Python del browser le controllano con
  `menu.opzioni` e le mettono in vigore con `impostazioni.solo_qui`, che vale per quella richiesta sola.
  Al processo di un'analisi passano nella riga d'ingresso. Il codice dei giochi legge `impostazioni.valore`
  come sempre.
- **Numero di carte sulle pile**: ogni carta di un replay porta i due numeri (con l'opzione accesa e spenta),
  così cambiarla ridisegna subito.
- **Tema**: `tema.js` sta in testa alla pagina e mette le variabili CSS prima del disegno. Le tinte dei widget
  si scuriscono con `--quota-tinta` nei temi chiari.
- **Tastiera**: frecce, Home, Fine, Esc e F1; con una finestra aperta i tasti del tavolo non valgono.
- Solo nell'applicazione: percorsi, importazione dei dati, file salvati, log
  operazioni, autore dei giochi, lingua.

## Database Partite e piani

- **Testi comuni con l'applicazione**: colonne, righe e riepiloghi in `core/archivio_partite.py`; avvisi,
  parametri ed etichette dei piani in `core/piano_analisi.py`. La pagina (`archivio.js`, `#partite`) riceve celle già scritte.
- **Registrazione**: `archivio.registra`, alla notizia «fine» di un'analisi (anche fermata, se ha almeno una riga). I giochi in prova no.
- **Piano**: `caratteristiche(modulo)` arriva con l'elenco dei giochi (voce `piano`), così la finestra non carica i giochi.
  Con il server `web/piani.py` avvia un `Lavoro` per gioco e continua se la pagina si ricarica; la pagina chiede `/api/piano`.
  Senza server lo stesso giro è `eseguiPiano` in `ponte.js`: chi cambia uno guardi l'altro (anche il messaggio finale).
- **Senza server** il database è il file `partite.db`, conservato in IndexedDB (`browser/deposito.js`). Prima di ogni azione
  che lo usa (`CON_DB` in `python.js`) il file si copia nel Python e dopo torna indietro, se è cambiato (contatore
  nell'intestazione SQLite); un blocco (`navigator.locks`) impedisce a due Python o due schede di sovrascriversi.
  Le azioni vanno al Python libero (`libero()` in `ponte.js`), così la finestra risponde anche durante un piano.
  I giochi già giocati stanno anche in `localStorage` (`giocati`), per i filtri prima che Python sia pronto.
- **Unione** con un altro file: `db_partite.unisci`, che controlla la forma dei dati prima di aggiungerli.
- **Riga di avanzamento**: `creaRiga` in `piani.js` serve ai due piani (stima di quanto manca, «Ferma», ripresa dopo la ricarica).
- **Avviso sui tempi**: `avvisoTempi` in `piani.js`; `LENTEZZA` viene dalle misure in fondo a questa pagina. Il collegamento
  per scaricare l'applicazione è `info_app.SCARICA`: finché è vuoto l'avviso non mette indirizzi.

## Piano confronto motori BT

- Il calcolo e il report sono quelli di `tools/confronta_bt.py` (`confronta`, `report_del_piano`, `csv_del_piano`); con il
  server i file vanno nella cartella dei report dell'applicazione. Senza server lo stesso giro è in `ponte.js` e il report sta in memoria.
- Un piano alla volta; senza server, durante un confronto le analisi si rifiutano.

## Database Solitari

- `web/solitari.py` chiama `tools/database_giochi.py`, come la finestra dell'applicazione (`modifica`, `componi_richiesta`,
  `importa`…). Restano solo là analisi automatiche, backup, «Modifica Wizard» e installazione dei giochi.
- **Senza server** `solitari.zip` si scarica alla prima apertura. Le modifiche del visitatore stanno in IndexedDB (chiave
  `solitari`: `{segno, pacco}`, con i soli file diversi da quelli forniti); ogni Python rilegge quando `segno` cambia.
- **Che cosa entra in `solitari.zip`** (`crea_sito._solitari`): il database senza giochi eliminati o archiviati, le analisi e, al
  posto delle regole copiate in `database_giochi/pagine/`, la sola riga della fonte (`database_giochi.testo_da_distribuire`, usata
  anche da `crea_portatile`). Quei testi non vanno mai pubblicati; dove mancano (`solo_fonte`) si chiede di incollarli.
- Il browser legge da sé solo Wikipedia; per le altre pagine `richiesta` risponde `serve_testo` e le regole si incollano.

## Guida

Le differenze fra applicazione, sito locale e sito sono in `docs/source/versioni.rst`: una funzione aggiunta o tolta va segnata lì.

`/guida/` serve `docs/build/html` (`percorsi.guida()`), con una politica di sicurezza sua (`_CSP_GUIDA`): Sphinx ha script
dentro le pagine. `crea_sito` la rigenera e la copia in `guida/` (`--senza-guida` la salta).

## Wizard

Pulsante «Wizard» (`#wizard`) per un gioco nuovo (da dentro diventa «Abbandona wizard», che chiede conferma e
lascia la bozza nel browser), «Apri nel Wizard» nella scheda di un gioco per
partire da quello. Sei passi, come nella finestra; a destra «Cosa resta da fare», il codice e la
spiegazione del campo in uso.

- **La configurazione sta nella pagina** (`lavoroW.config`, formato di `core/configurazione_wizard.py`):
  ogni modifica la rimanda intera a `/api/wizard/genera`, che risponde con nome, codice, problemi, frasi
  delle mosse e carte dei passi «resto». Vale solo la risposta all'ultima modifica.
- **Stesso generatore della finestra**: `web/wizard.py` completa la configurazione con `completa()` e usa
  `GeneratoreDaConfigurazione`. Passi e spiegazioni dei campi sono `PASSI` e `AIUTI` di
  `core/configurazione_wizard.py`; le voci delle tendine vengono dal vocabolario. Un campo nuovo del
  wizard va aggiunto anche in `wizard.js` (`RIGHE_W`, `PASSI_W`).
- **Dalla pagina non arriva codice**: i testi che finiscono nel codice passano da `_FORME` e `_LIBERO`. Il
  disegno di un gioco aperto si indica con `base` (il nome del gioco) e vale finché non si toccano le zone.
- **Designer** (scheda «Tavolo», `designer.js`): sotto i riquadri c'è il tavolo della partita a mano.
  `/api/wizard/tavolo` risponde con il tavolo (`mano.PartitaWeb.stato`), il riquadro di ogni elemento e la
  scala per riportare gli spostamenti nelle coordinate del Designer: il calcolo è
  `DisposizioneTavolo.riquadri_designer` (`core/tavolo_mano.py`), lo stesso della finestra. La partita si rifà
  solo se cambia il gioco, non a ogni spostamento. Se il gioco non si distribuisce o una zona non si vede
  senza carte, la risposta è uno schema (`tavolo: null`) con il motivo in `avviso`.
- **Palette dei widget** (`palette.js`): un widget trascinato sul tavolo (o un clic) crea elemento e riga della
  zona, già pronti nel vocabolario (`wizard._palette_widget`). Un pulsante apre «Configura il pulsante»:
  `/api/wizard/pulsante` dà le scelte proposte e, con `scelta`, la regola e le zone nuove da
  `core/azioni_pulsante.py`, lo stesso del riquadro dell'applicazione. I pulsanti seguono il nome della loro
  regola; eliminare un widget toglie la riga della zona, eliminare un pulsante toglie la sua regola.
- **Tavolo predefinito**: `/api/wizard/predefinito`, con `configurazione_wizard.con_tavolo_predefinito`.
- **Disposizione automatica**: con un gioco nuovo `designer` è vuoto; il primo spostamento lo riempie con gli
  elementi dov'erano. Le posizioni restano non negative. In un gioco aperto la pagina elenca in `cambiate` le zone toccate e `allinea_designer` aggiorna solo quelle: nel
  Designer le pile sono quelle di una fila, non sempre tutte.
- **«Prova il gioco»** scrive il file in una cartella temporanea e gli dà il nome `prova-<impronta>`, con cui
  scheda, analisi, replay e gioco a mano funzionano come per gli altri (`servizio.modulo_del_gioco`).
  Le prove non entrano nel Database Partite e il mazzo non si salva; se ne tengono `PROVE_TENUTE`.
- **La bozza** resta nel browser (`localStorage`, voce `wizard`) e si ritrova riaprendo la pagina.
- **I giochi del visitatore** (`miei_giochi.js`): «Salva» li conserva nel browser (`localStorage`, voce
  `giochi_miei`) come configurazione, mai come codice; `#mio/<nome>` li apre come giochi in prova. «Scarica»
  e «Apri un file…» usano l'analisi JSON dell'applicazione (`wizard.esporta`, `wizard.importa`), che nel
  wizard dell'applicazione si apre con Esempi → Importa da esempio… o Importa da database….
- **Mancano ancora**: assunzioni delle analisi, installazione del gioco nell'applicazione dalla pagina.

## Senza server: Python nel browser

`python -m tools.crea_sito` prepara `distribuzione/sito/`, una cartella di file fissi (40 MB di cui 18 di guida, 335
giochi) da mettere su GitHub Pages; `--prova` la apre in locale. La pagina è la stessa: `ponte.js`
prende il posto del server (`window.senzaServer`, chiamata da `chiedi()`).

- **Home page**: `web/home/index.html`, un file solo senza script, messo in cima al sito; l'applicazione sta in `app/` e la
  guida in `app/guida/`. `crea_sito._home` scrive numero dei giochi, versione e pulsanti per scaricare: finché
  `info_app.SCARICA` è vuoto al loro posto c'è «Disponibile a breve». Le schermate sono quelle della guida.
- **Python** è Pyodide, preso dal suo CDN: circa 10 MB alla prima visita, poi restano nel browser.
  Gira in due `Worker` (`python.js`): uno per analisi e replay, uno per il gioco a mano, che parte
  alla prima partita. «Ferma» butta il primo e ne prepara un altro.
- **Che cosa si scarica**: elenco, schede e mazzi già pronti in `dati/`; il programma senza Qt in
  `programma.zip` (200 KB); il file di un gioco solo quando lo si usa.
- **Nel pacchetto** entrano solo file che stanno in git e non importano PyQt6 in testa. Nessun dato
  dell'utente: `tools/crea_sito.py` prepara elenchi e schede con una cartella dei dati vuota.
- **Wizard**: `wizard.json` porta il vocabolario già pronto; il resto lo fa il Python delle analisi, quindi
  aprendo il wizard l'analisi in corso si ferma. `ponte.js` tiene il codice delle prove e lo ripassa ai
  due Python (che non condividono i file, e uno riparte da vuoto dopo «Ferma»).
- **Indirizzi relativi** in tutta la pagina: il sito può stare in una sottocartella.
- «Salva mazzo» scarica il file.

Misure del 24/12/2026 (stesso seme, stesse partite dell'applicazione):

| | Applicazione | Chromium 156 | Firefox |
|---|---|---|---|
| Python pronto (prima volta / poi) | – | 5 s / – | 7 s / 4 s |
| D_Otto, 5000 partite | 0,7 s | 2,5 s | 3,2 s |
| S_Golf_wiz, 300 partite, LK 1–2 | 1,1 s | 3,1 s | 4,1 s |
| S_Klondike_wiz, 6 partite, LK 1–4 | 2,9 s | 8,2 s | 11,6 s |

Misure del 25/12/2026, piano di confronto, 6 mazzi, LK 1–2 (da qui la stima dell'avviso: 3 volte, 4 in Firefox):

| | Applicazione | Chromium | Firefox 162 |
|---|---|---|---|
| Golf e TriPeaks, Monte Carlo | 6,2 s | 16,7 s | 21,2 s |
| Klondike, motore standard | 0,7 s | 1,8 s | 2,4 s |
| FreeCell, motore standard | 2,8 s | 8,9 s | 11,5 s |
| Yukon, motore standard | 2,0 s | 6,2 s | 8,3 s |

Restano solo nell'applicazione: correzioni, installazione dei giochi, analisi automatiche delle regole. Le opzioni scelte nell'applicazione valgono anche qui, finché la pagina non le cambia.
