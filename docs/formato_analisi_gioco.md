# Formato «analisi del gioco» (versione 1)

Questo documento descrive un file JSON che riassume l'analisi di un solitario
di carte: mazzo, zone del tavolo, distribuzione iniziale, mosse, fine partita e
strategia. Il wizard dell'Analizzatore Solitari lo importa (*Esempi → Esempi…*,
pulsante *Importa…*, oppure *Esempi → Importa da esempio…* / *Importa da database…*) e ne genera il
gioco; il pulsante *Esporta…* della finestra Esempi e *Esporta analisi gioco…* fanno il contrario.

Il documento basta da solo: si può dare a Claude (o a chi analizza il gioco)
insieme al link delle regole, senza altro contesto. **Generato da
`ui/analisi_gioco.py`** (`.venv/bin/python -m ui.analisi_gioco --doc`): i valori
ammessi sono quelli del wizard.

## Ricavare l'analisi da una pagina web

### La richiesta da fare a Claude

> Leggi la pagina <LINK> con le regole di un solitario e scrivi la sua analisi
> nel formato descritto nel documento allegato (formato_analisi_gioco.md),
> seguendo la sezione «Ricavare l'analisi da una pagina web». Rispondi con un
> solo blocco JSON valido. Usa solo i valori ammessi dalle tabelle; ciò che le
> regole chiedono e il formato non sa dire va in «regole_non_esprimibili»; ciò
> che la pagina non dice, o dice in modi diversi, e hai dovuto decidere va in
> «assunzioni».

Con Claude Code nella cartella del progetto basta chiedere «analizza <LINK> e
aggiungilo agli esempi»: legge questo documento, scrive il file in `analisi/`,
lo verifica e lo prova (passi 6–7 qui sotto).

### Procedura

1. **Leggi tutta la pagina**: il testo principale, gli esempi, le «istruzioni
   rapide» o FAQ in fondo. Le pagine spesso ripetono le regole in più punti e
   non sempre in modo uguale.
2. **Raccogli i fatti**, uno per riga del modello qui sotto. Per ognuno annota
   se la pagina lo dice, lo mostra solo in un esempio, o non lo dice.
   - *Mazzo*: quante carte, quali semi (`c q f p`), quante copie. Se la pagina
     dà solo i totali (es. 54 sul tavolo + 50 nel tallone = 104), ricavali.
   - *Zone*: ogni pila o gruppo di pile del tavolo, con nome, tipo e numero di
     pile: colonne, celle libere (`griglia` con una pila per cella), basi per
     seme (`basi_seme`), basi che raccolgono sequenze complete (`scarti`),
     tallone (`pila_coperta`), pozzo (`pila`).
   - *Distribuzione*: quante carte in ogni zona, in che ordine, quali coperte.
     Ricorda che il mazzo si distribuisce dalla carta di sopra e che `resto`
     posa il resto del mazzo come tallone.
   - *Mosse*: per ogni movimento consentito, da dove a dove, a quale condizione
     (seme, colore, ordine crescente o decrescente, cosa accetta una pila
     vuota), quante carte insieme, cosa succede dopo (carta scoperta, sequenza
     completa che esce).
   - *Fine*: quando si vince; quando si perde (spesso la pagina non lo dice:
     di solito `nessuna_mossa`).
   - *Strategia*: `nessuno` (gioco `D_`, senza scelte) o `lookahead_regole`
     (gioco `S_`, con scelte).
3. **Traduci ogni regola** con la tabella «Come rendere le regole più comuni»
   e i valori ammessi. Le mosse sono in ordine di priorità: prima quelle verso
   le basi, poi gli spostamenti sul tavolo, per ultime le pescate dal tallone.
4. **Risolvi le ambiguità** con la regola più specifica e coerente con il
   resto della pagina (o con la versione classica del gioco) e scrivi la scelta
   in `assunzioni`, con le due versioni della pagina. Esempi reali: FreeCell
   conta le carte spostabili insieme dalle sole celle libere nel testo e anche
   dalle colonne vuote nelle istruzioni rapide; Eight Off ammette su una
   colonna vuota un Re nelle istruzioni rapide e anche una sequenza che inizia
   con un Re nel testo; Spider a 2 semi accetta su una colonna vuota «qualsiasi
   sequenza» o solo «sequenze dello stesso seme».
5. **Ciò che il formato non sa dire** (es. punteggio, limite di tempo, regole
   di un secondo giocatore) va in `regole_non_esprimibili`; non serve per
   giocare se non cambia le mosse possibili. Se cambia le mosse, scegli
   l'approssimazione più vicina e spiegala in `assunzioni`.
6. **Salva e verifica**: scrivi il file come `analisi/<nome>.json` (il nome è
   quello del gioco, `D_…` o `S_…`) e controllalo con
   `.venv/bin/python -m ui.analisi_gioco analisi/<nome>.json`.
7. **Prova nel wizard**: *Esempi → Esempi…*, scegli il gioco, *Carica nel
   wizard*. «Cosa resta da fare» deve essere vuoto o contenere solo ciò che è in
   `regole_non_esprimibili`; *Controlla compatibilità* deve passare. Infine
   *Salva e installa* e gioca qualche partita nell'Analizzatore: una
   percentuale di vittorie 0 o 100 di solito indica una regola sbagliata.

Il file in `analisi/` compare nella finestra *Esempi* del wizard, da cui si
carica, si esporta in un altro file o si reimporta.

## Come ragiona il gioco generato

- Le carte sono coppie `(valore, seme)`: valori `1 2 … 10 J Q K` (52 carte) o
  `1 … 7 J Q K` (40 carte); semi `c` cuori, `q` quadri, `f` fiori, `p` picche.
  Il rango va da 1 (Asso) al numero di valori (Re).
- Ogni zona diventa un attributo `self.<nome>` del gioco. Le zone a più pile
  (colonne, righe, griglia, circolare, cornice, flauto_di_pan) sono liste di pile; la cima di una
  pila è l'ultima carta.
- A ogni passo il gioco elenca le mosse legali di tutte le regole, **nell'ordine
  delle regole**. Un gioco D_ (deterministico) esegue la prima mossa legale che
  non riporta a una posizione già vista; un gioco S_ (strategico) sceglie con la
  strategia (look-ahead sulle regole). L'ordine delle regole è quindi la
  priorità: mettete prima le mosse da fare per prime.
- Il nome del gioco (`gioco.nome`) ha il prefisso D_ se non c'è scelta, S_ se
  le regole lasciano scegliere tra più mosse, e il suffisso `_wiz`: il wizard lo
  corregge da solo se non corrisponde alla strategia (`strategia.modello`).
- Il look-ahead valuta le posizioni così: carte sistemate (molto), carte
  coperte (meno), carte già in ordine secondo la regola di costruzione
  (`scende`, `scende_stesso_seme`, `colore_alterno_scende` tra pile della
  stessa zona). Se per qualche mossa nulla migliora, pesca dal tallone; se per
  pescare non devono esserci pile vuote (`nessuna_pila_vuota`), prima le
  riempie. Dopo 300 mosse senza migliorare si arrende.
- La partita finisce quando vale una condizione di vittoria o di sconfitta, o
  quando non c'è una mossa che porti a una posizione nuova.
- Risultato = carte rimaste: il mazzo meno le carte nelle basi (`basi_seme`) e
  quelle uscite dal gioco (zona `scarti`, destinazione `fuori_gioco`, gruppi
  `coppia`/`terna`/`gruppo`, effetti `elimina_coppia` / `rimuovi_sequenza`).
  0 = vittoria.
- Carte libere: la carta in cima a ogni pila scoperta (pile singole non coperte
  e zone a più pile). Con `coppia(zona)`, `terna(zona)` e `gruppo(zona)` le
  condizioni valgono per **tutto il gruppo**: `stesso_valore`, `stesso_seme`,
  `seme_o_valore`, `somma_target` (somma dei ranghi, Asso = 1, J = 11, Q = 12,
  K = 13 nel mazzo da 52), `somma_target_variabile`, `valori_elenco`, `sempre`.
  Un solo `parametro` per regola: non si combinano `somma_target` e
  `valori_elenco`. Con più di 12 carte libere `gruppo` cerca solo gruppi di 2 o
  3 carte (salvo con sole condizioni di valore o seme).
- Le carte coperte si tengono solo per le zone a più pile: la distribuzione
  dice quante sono coperte, e la carta che resta in cima si scopre da sola.
- Mazzo e tallone si trattano come a mano. Il mazzo mescolato è in mano coperto
  e si distribuisce dalla carta di sopra; le carte date una alla volta su una
  pila finiscono una sopra l'altra. Lo schema `resto` posa le carte rimaste
  così come sono: la prossima carta del mazzo è la cima del tallone, e si pesca
  sempre da sopra. Gli scarti (pozzo) si impilano scoperti; quando si riusano
  come tallone (`ricicla_*`) si capovolgono, così la prima carta scartata torna
  in cima. La destinazione `sotto(zona)` mette le carte sotto la pila, coperte,
  nell'ordine in cui sono (es. le carte vinte sotto il tallone).

## Struttura

```json
{
  "formato": "analisi-solitario",
  "versione": 1,
  "gioco": {
    "nome": "S_NomeGioco_wiz",
    "titolo": "Nome leggibile",
    "fonte": "https://… (pagina delle regole)",
    "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: …\n- Opzioni: …\n\n2. Preparazione del tavolo\n- Tavolo: …",
    "giocatori": 1
  },
  "mazzo": {"valori": "52", "semi": "cqfp", "copie": 1, "senza_assi_doppio": false},
  "parametri": [{"chiave": "n_round", "etichetta": "Giri", "tipo": "intero", "default": 3}],
  "zone": [
    {"nome": "tallone", "tipo": "pila_coperta", "etichetta": "Tallone",
      "posizione": {"x": 0.0, "y": 0.0, "larghezza": 0.1, "altezza": 0.2}},
    {"nome": "colonne", "tipo": "colonne", "etichetta": "Colonne", "pile": 7,
      "posizione": {"x": 0.0, "y": 0.3, "larghezza": 1.0, "altezza": 0.7},
      "forma": {"colonne": 7, "righe": 1}}
  ],
  "distribuzione": [{"zona": "colonne", "schema": "scala", "carte": 1, "coperte": "tranne_ultima"}],
  "mosse": [
    {"nome": "colonna_base", "da": "ogni_pila(zona)", "da_zona": "colonne",
      "a": "base_del_seme(zona)", "a_zona": "basi",
      "condizione": "stesso_seme_sale", "operatore": "o", "condizione2": "asso_su_vuota",
      "parametro": "", "effetto": "nessuno"}
  ],
  "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"},
           {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}],
  "strategia": {"modello": "lookahead_regole", "lookahead_max": 3, "partite": 100},
  "output": {"vittoria_valore": 0, "vittoria_etichetta": "Vittoria",
             "asse_x": "Carte rimaste", "asse_y": "Frequenza",
             "metriche": ["lookahead", "n", "vinte", "pct_vinte", "media", "std", "vmin", "vmax"]},
  "assunzioni": ["…cosa la fonte non dice e come lo si è deciso…"],
  "regole_non_esprimibili": ["…regole che il formato non sa dire…"]
}
```

### Descrizione del gioco

Sempre queste cinque sezioni e queste 21 voci, nell'ordine; una riga per voce, frasi brevi
e schematiche. Se una voce non ha senso per il gioco si scrive «non applicabile».

```text
1. Tipo mazzo
- Carte: quante carte, quanti mazzi, quali semi se non sono tutti.
- Ordine dei valori: Asso basso o alto, se dopo il Re si riparte dall'Asso.
- Opzioni: i parametri che cambiano le regole, con il valore predefinito fra parentesi.

2. Preparazione del tavolo
- Tavolo: pile, colonne o griglia e quante carte.
- Carte coperte: quali carte del tavolo sono coperte all'inizio.
- Tallone: quante carte restano da pescare.
- Altre zone: basi, celle, riserva, scarti.

3. Mosse ammesse
- Carte giocabili: quali carte si possono prendere.
- Eliminazioni: quali carte o combinazioni si tolgono dal gioco.
- Basi: da che carta partono e come crescono.
- Spostamenti: dove si può posare una carta.
- Gruppi di carte: se si muovono più carte insieme, e quali.
- Posti vuoti: che cosa va in un posto o in una colonna vuota.
- Uso del tallone: quante carte si girano, quando e dove vanno.
- Giri del tallone: quante volte si ricomincia.
- Regole particolari: tutto ciò che è solo di questo gioco.

4. Condizione di vittoria
- Vittoria: quando si vince.
- Sconfitta: quando si perde.
- Risultato: che cosa misura il numero della partita (0 = vittoria).

5. Assunzioni
- Scelte fatte: come il programma risolve i punti che le regole lasciano dubbi.
- Regole non applicate: regole del solitario che il programma salta.
```

- Descrive **il gioco come lo gioca il programma** (zone, distribuzione, mosse e fine di
  questa analisi), non come lo racconta la fonte: se i due differiscono, la differenza va in
  «Scelte fatte» o in «Regole non applicate».
- Parole proprie: niente frasi prese o tradotte dalla fonte, né rimandi («la pagina dice…»),
  né termini interni del programma.
- «Opzioni» elenca con la loro etichetta i parametri che cambiano le regole, compresi quelli
  che si aggiungono da soli («Tipo mazzo», «Carte per pescata», «Con rimescolamento»,
  «Max ribaltamenti»); non «Partite» e «Look-ahead Max».

### Campi

| Campo | Significato |
|---|---|
| `gioco.nome` | Nome del file del gioco: `D_` se il giocatore non ha scelte, `S_` se le ha (allora serve una strategia). Lettere, cifre, `_`. |
| `gioco.descrizione` | Le regole in italiano nel formato standard: le cinque sezioni e le 21 voci di «Descrizione del gioco», tutte e nell'ordine. Finisce nel gioco e nella documentazione; la fonte resta in `gioco.fonte`. |
| `mazzo.valori` | `"52"`, `"40"`, oppure `"40\|52"` / `"52\|40"`: il gioco chiede quale mazzo usare, il primo è il predefinito. |
| `mazzo.semi` | Semi delle carte: lettere tra `c q f p` (es. `"c"` per un solo seme). |
| `mazzo.copie` | Quante copie del mazzo, con quei semi, si mescolano insieme (es. Spider 1 seme: semi `"c"`, copie 8 = 104 carte). |
| `gioco.genere` | Facoltativo: `"avventura"` per le avventure con le carte (Scoundrel); senza, è un solitario. |
| `mazzo.senza` | Facoltativo: valori tolti dal mazzo (`"Q,K"`) o solo alcune carte, col seme dopo i due punti (`"J:cq,A:cq"` = niente Fanti e Assi rossi). |
| `mazzo.forza` | Facoltativo: valori in punti diversi dal rango, per i vincoli `punti` e `deboli` (`"A=14"`; senza, Asso 1, Fante 11, Donna 12, Re 13). |
| `mazzo.jolly` | Quanti jolly si aggiungono al mazzo, in tutto (facoltativo, da 0 a 8). |
| `mazzo.senza_assi_doppio` | Caso speciale: due mazzi da 52 senza assi (Stella). |
| `parametri` | Parametri in più chiesti all'utente (`intero`, `booleano`, `scelta`). Partite, look-ahead e log li aggiunge il wizard. `n_round` dà il numero di ribaltamenti a `ricicla_tallone_n`; `carte_pescate` le carte per pescata; `rimescola` (booleano) il predefinito di «Con rimescolamento» dei giochi con `ricicla_*`. Gli interi possono avere `min` e `max` (es. giri da 2 a 9). |
| `zone[].nome` | Nome dell'attributo `self.<nome>`: minuscole, cifre, `_`. |
| `zone[].tipo` | Vedi tabella «zone.tipo». |
| `zone[].pile` | Numero di pile, per le zone a più pile. |
| `zone[].conta` | Solo per i `contatore`: cosa mostra (tabella «zone.conta»). Facoltativo, predefinito `a_mano`. |
| `zone[].lati` | Solo per le `cornice`: i lati del rettangolo con le pile, nell'ordine delle pile (alto da sinistra a destra, destra dall'alto in basso, basso da destra a sinistra, sinistra dal basso in alto), ognuno con `:pile` facoltativo; esempi nella tabella «zone.lati». Le file (alto, basso) prendono gli angoli. Senza numeri le pile si ripartiscono secondo la forma della `posizione`. Predefinito: tutti e quattro i lati. |
| `zone[].disposizione` | Facoltativa, solo per `pila`, `colonne`, `righe`, `griglia`, `file_aperte`: come si disegnano le pile, senza cambiare le regole (tabella «zone.disposizione»). `stella:N`: le pile sull'anello N attorno al centro di una stella (angoli e metà dei lati; 9 pile sull'anello 1 = griglia 3×3); più zone `stella` sono anelli concentrici con lo stesso centro, nel rettangolo che le contiene tutte (Stella: basi `stella:3`, cornice `stella:2`, mazzetti `stella:1`); `stella:0` è il centro, una pila sola (il centro delle figure della Stella). `serpente`: carte affiancate da sinistra a destra senza sovrapporsi, al bordo si scende sotto l'ultima e si torna indietro, piccole quanto serve perché stia tutto il mazzo (Serpentone). |
| `zone[].sistemate` | Facoltativa (`true`), solo per `pila`, `colonne`, `righe`, `griglia`, `circolare`, `file_aperte`: le carte della zona contano come sistemate, non più «carte rimaste» (basi senza distinzione di seme o due per seme, Buco nero). Serve quando la zona non è `basi_seme` né `scarti`; con `basi_complete` su una zona così la vittoria è «nessuna carta rimasta». |
| `zone[].posizione` | Dove sta la zona sul tavolo, in frazioni (0–1) di larghezza e altezza del tavolo: angolo in alto a sinistra (`x`, `y`) e dimensioni. Facoltativa. |
| `zone[].forma` | Come sono disposte le pile della zona: `colonne` × `righe` (es. 8 posti su 2 righe: 4 × 2). Facoltativa. |
| `pulsanti[]` | Facoltativo: pulsanti sul tavolo della partita a mano, per le mosse che non si fanno trascinando una carta (ridistribuire, rimescolare). `azione` = nome di una regola di `mosse[]`, `etichetta` = testo del pulsante, `posizione` come per le zone; con `libero: true` (messo da sé quando lo si sposta nel Designer) sta esattamente lì, anche sopra le carte. Il pulsante si accende quando la mossa è permessa e mostra i rimescolamenti rimasti; senza pulsanti la partita a mano ne mette uno da sola per le mosse `tutta(zona)` → `ogni_pila(zona)`. |
| `distribuzione[]` | Passi della distribuzione iniziale, nell'ordine: ognuno prende le carte dal mazzo mescolato, dall'inizio. `carte` = quante carte (per pila con `per_pila`, la prima pila con `scala`). Il passo `resto` va per ultimo. |
| `mosse[]` | Regole delle mosse, in ordine di priorità. `da`/`a` dicono quali carte si muovono e dove, `da_zona`/`a_zona` in quale zona; `condizione` (con `operatore` `e`/`o` e `condizione2`) quando è legale; `parametro` un numero per la condizione o la pesca (`somma_target`: la somma, `"8\|11"` = 8 con il mazzo da 40 carte e 11 con quello da 52; pesca: carte per volta); `effetto` cosa succede dopo. |
| `fine[]` | Condizioni di vittoria e sconfitta. `zona` è la zona controllata; per `n_carte_rimaste` è il numero di carte. |
| `strategia.modello` | Come si sceglie la mossa: `nessuno` per i D_, `lookahead_regole` per gli S_. |
| `strategia.motore` | Motore di ricerca delle simulazioni (`core/motori_bt.py`), solo con `lookahead_regole`. Facoltativo: di solito si omette (il motore standard) e si sceglie dopo un confronto dei motori. |
| `strategia.lookahead_max`, `strategia.lookahead_min_max` | Look-ahead predefinito e i limiti del parametro, `[min, max]` (predefinito `[1, 8]`). |
| `output` | Grafico delle statistiche: valore che vale vittoria (0 carte rimaste), etichette degli assi, metriche mostrate. |
| `output.risultato` | Il valore di una partita (0 = vittoria), tabella «output.risultato». Facoltativo, predefinito `carte_rimaste`. Si può togliere un numero fisso: `"carte_rimaste - 4"` (Aces up: i 4 assi restano). |
| `assunzioni` | Ciò che la fonte non specifica e l'analisi ha deciso (es. «distribuzione solo se nessuna colonna è vuota, regola classica»). Nella descrizione, voce «Scelte fatte», solo quelle che cambiano il gioco. |
| `regole_non_esprimibili` | Regole che il formato non sa dire, da scrivere a mano nel codice. Vanno riassunte anche nella voce «Regole non applicate» della descrizione. |
| `assunzioni_non_accettate` | Facoltativo, lo scrive il wizard: le assunzioni che chi ha controllato l'analisi giocando una partita vera non ha accettato, come `{"assunzione": <testo identico a una voce di assunzioni>, "nota": <cosa fa il gioco vero>}`. Chi corregge l'analisi cambia zone, distribuzione o mosse secondo la nota e toglie la voce. |
| `alternative` | Facoltativo: che cosa cambia nel gioco se a un'assunzione si risponde «No», come `{"assunzione": <testo identico>, "modifiche": [[operazione, …]], "frasi": [[prima, dopo]]}`; le operazioni sono descritte in `core/alternative.py`. Chi scrive o corregge un'analisi conserva quelle già presenti. |
| `note` | Facoltativo: le voci di `assunzioni` (testo identico) che sono solo informazioni, senza un contrario da accettare. |

### Come rendere le regole più comuni

| Regola | Come si scrive |
|---|---|
| Carta dalla cima di una pila singola (scarto, riserva) | `da: "cima(zona)"` o `"pozzo"`, `da_zona: "<pila>"` |
| Carta libera in fondo a ogni colonna | `da: "ogni_pila(zona)"` |
| Spostare una sequenza ordinata | `da: "sequenza(zona)"`: la condizione dice anche come le carte devono seguirsi. Senza parametro si sposta la sequenza più lunga; `parametro: "tutte"` anche solo una parte |
| Spostare una carta scoperta con tutte quelle che la coprono, anche in disordine (Yukon, Scorpion) | `da: "carta_e_sopra(zona)"`: la condizione vale solo tra la carta più bassa e la destinazione |
| Vincere con le serie Re→Asso lasciate sul tavolo (Scorpion, Wasp) | `output.risultato: "fuori_serie(colonne)"` e `fine` di vittoria `risultato_zero`; niente effetto `rimuovi_sequenza` |
| Basi senza distinzione di seme | zona `griglia` con `sistemate: true`; per farle partire dagli Assi, passo di distribuzione `assi` |
| Spostare al massimo celle libere + 1 carte (FreeCell, Eight Off) | `da: "sequenza(zona)"`, `parametro: "libere(celle)"`; `"libere(celle,colonne)"` conta anche le colonne vuote |
| Il valore o il seme di partenza delle basi lo sceglie la prima carta che ci va | condizione `valore_delle_basi` (o `seme_delle_basi`) per aprire una base vuota, unita con `o` alla regola di salita; `valore_basi_avviate` se da quella sorgente si può solo dopo che una base è iniziata |
| Basi che si aprono con vincoli sulle altre basi | `base_unica` (nessuna comincia con la stessa carta: due basi per seme), `base_in_sequenza` (un valore sotto la base a sinistra), `apre_a_colori` con `parametro` `"base2:2,base3:3"` (colori alternati tra le basi), `apre_colonna_basi` con `parametro` = basi per colonna (Moojub), `osmosi`; `colore_diverso` per alternare i colori sopra la carta di arrivo. Le basi a più pile vanno in una zona `griglia` con `sistemate: true` |
| Raccogliere o ridistribuire solo N volte, senza mescolare, in mazzetti da N | `da: "tutta(zona)"` con `parametro`: `giri:2` (limite, anche per `capovolgi` e `mescola`), `inverso` (pile dall'ultima alla prima), `ordine` (con `ridistribuisci`: senza mescolare), `per:3` (mazzetti da 3, gli altri restano vuoti) |
| Il pozzo si rimescola prima di ogni giro | `parametro: "mescola"` sulla mossa dal tallone con `ricicla_*`: accende di partenza il parametro «Con rimescolamento», che ogni gioco con `ricicla_*` ha comunque (spento) |
| La stessa distribuzione mette carte anche nella riserva | `parametro: "extra:2>riserva"` (`salvo_ultimo` = non nell'ultimo giro); riserva giocabile a tallone finito con `tallone_vuoto` |
| Durante la distribuzione le carte giocabili vanno subito sulle basi e il mazzetto non si salta | distribuzione come mossa obbligatoria `cima(zona)` del tallone → `ogni_pila(zona)` con `a_turno`, dopo le regole obbligatorie delle basi; le altre mosse con `tallone_vuoto` |
| Basi con un ordine di valori qualsiasi | `costruzione` con `sequenza:K.1.J.2.10` al posto del verso |
| Basi in un ordine qualsiasi di valori, uguale per tutte; basi che salgono o scendono, ma tutte nello stesso verso | condizione `ordine_comune` (Genesis); vincolo `verso_comune` con `costruzione` `su_o_giu,stesso_seme,giro` (The Little Corporal). Se all'inizio ci vanno le quattro carte di un valore scelto a caso: distribuzione `prima_carta` con `scelte: "tutte"` |
| Carte date a una scoperta e una coperta (Trillium) | `coperte: "alternate"` nella distribuzione: l'ultima di ogni pila è scoperta, quella sotto coperta, e così via |
| Una colonna vuota prende le carte di quella accanto (Moving Left) | vincolo `riempi_da_destra` in tutte le regole che tolgono carte dalle colonne |
| Una cella occupata blocca la colonna vicina (Flipper) | vincolo `bloccata_da:celle` nelle regole che prendono o posano sulle colonne; le due zone hanno le stesse pile |
| Pile in file sovrapposte, che si scoprono quando le due sopra sono vuote e su cui si costruisce (Guardian) | una zona sola `colonne` con le pile contate dalla fila più bassa, vincolo `sovrapposte:3+4+5` nelle regole che la usano, `posti_arrivo:1+2+3` per le pile che si riempiono da vuote, `disposizione: "figura:…"` per il disegno. Se sulle carte non si costruisce, basta una `piramide` |
| Quando o dove una regola vale (fasi, limiti) | vincoli dopo una barra in fondo a `parametro`, es. `"tutte \| vuote:tallone+riserva"`. Partita: `vuote:z1+z2`, `restano:z1+z2`, `volte:N`, `mai:<regola>`, `dopo:<regola>=N`, `restano_giri:<regola>` (non più dopo l'ultima ridistribuzione), `turno:N` e `fine_turno:<regola>`, `mai_di_fila`. Mossa: `max:N`, `min:N`, `da_max:N`, `carte:N`, `a_sinistra`, `semi:cq`, `posti:1+2` (con `finche:<regola>`), `riserva_vicina:<zona>`, `verso_fisso`, `dopo_completa:<basi>`, `dopo_prima_completa`, `sotto_le_basi:<zona>`, `valore_basi_o_completa:<zona>`, `prima_se_vuota:<zona>`. Dopo la mossa: `porta:N` (riempie la pila dal tallone fino a N) |
| Trapunte, piramide rovesciata, capi delle colonne | vincoli `trapunta:8` (griglia a carte alternate), `rovesciata:<griglia>` (file 7…1), `estremi` (con `ogni_carta`), `corta` (solo sulla colonna più corta). Griglie fino a 104 posti |
| Gruppi vicini, blocchi, birilli | `adiacenti:N`, `di:N`, `birilli:<zona>` con `primo_tiro`, `tutte_le_pile`; blocco di carte vicine: `da: "ogni_carta(zona)"` con condizione `blocco_somma` e `parametro: "10,20,30"` |
| Vuoti che accettano solo certe carte (Gaps, Maze) | `zona_vuota` con `accanto:13` o `labirinto`; risultato `fuori_fila(griglia:13)` o `fuori_labirinto(griglia)`; ridistribuzione che lascia le sequenze: `ridistribuisci` con `parametro: "righe:13,giri:2"` |
| Punteggi e vittorie speciali | risultato `somma_cime(zona:91)`, `fuori_torre(zona)`, `punti_poker(griglia:200)`, `punti_cribbage(griglia:61,starter:1)` (lo starter è la seconda zona); il valore è quanto manca (0 = vittoria) |
| Gruppi di soli certi valori, eliminazioni a griglia piena, carta «detta» | vincoli `solo:1+2+3`, `di:2+3+4`, `in_serie:z1+z2`, `contato:<contatore>`, `vicina:N`, `azzera:<regola>`, `a_vuoto:<regola>`; con `ogni_carta(zona)` la condizione `tra_uguali` (parametro: la pila che fa da prima carta) |
| Sequenze con una regola d'ordine diversa da quella di posa; gruppi e coppie composte; basi per colore | vincoli `ordine:<condizione>`, `figura_e_somma:18`, `diversi`, `per_colore:2` (con `costruzione` `sale,stesso_colore`); per scartare a scelta una serie completa: `sequenza` → `fuori_gioco` con `carte:13` e `ordine:` |
| Pile di lunghezze date, o scambio nella pila con tre carte di un valore | distribuzione `quante` con `scelte: "8,7,6,5"`; `di_mezzo` con `carte: 3`, `scelte: "J>riserva"` |
| Colonne coi buchi che restano (Babette) | colonne in una `griglia` di 104 posti, vincolo `sotto_libera:8`, effetto `nuova_riga` con `parametro: "colonne:8"`; per raccoglierle per colonna `capovolgi` con `colonne:8` |
| Intreccio che può girare in tondo (Leoni's Own) | effetto `scambia_cima` col vincolo `catena:basi_su+basi_giu`: legale solo se arriva a una carta da giocare |
| Carte che vanno sulle basi mentre si distribuisce; esilio | distribuzioni `con_basi` (`scelte: "basi_asso,basi_re"`), `in_base` (`scelte: "J:c,10:f>basi"`, dopo `per_pila`), `esilio` (`scelte: "tredicesima>esiliate"`) |
| Ridistribuzioni particolari | effetto `semina` (un mazzetto alla volta dall'ultimo, con `vuote:tallone`) ed `esilio` (raccoglie e ridistribuisce con l'esilio, `n_round` volte) |
| Scarto nel crib e punti del cribbage | `ogni_carta` di una pila verso il crib con `max:2` / `min:2,max:4`; effetto `cribbage` (`tutta(crib,mano1,mano2)`, `parametro: "punti:4"`) e risultato `punti_mancanti(punti:101)` |
| Scambio con la carta indicata (Pas de Deux) | distribuzione `doppio`; `scambia_cima` tra i posti della griglia con `indicata:pozzo,in_linea:13,volte:1` e `azzera:scambia` sulla pesca |
| Coppie che aprono insieme una base | `coppia(zona)` con destinazione `base_del_seme(zona)` |
| Vuoti che accettano solo un seme o un valore, una sola sequenza per seme | vincoli `su_vuota:c` (seme), `apre_con:6` (valore), `seme_unico` (nella zona di arrivo un seme solo in una pila), `da_min:N` (pila di partenza di almeno N carte) |
| Re scoperto che va in fondo alla sua pila | vincolo `re_in_fondo:<zona>` sulle regole che scoprono carte (vale anche alla distribuzione) |
| Gruppo di carte uguali di cui una resta sul tavolo | `gruppo(zona)` con `stesso_valore` e vincolo `tiene_una` |
| Posti di due zone legati uno all'altro (la base sopra la sua Donna, Donna e Re accanto all'Asso) | vincoli `legata:<zona>`, `legata:<zona>=seme`; attorno a una carta estratta a caso `apre_prima:<zona>` e `apre_dopo:<zona>` |
| Pozzi riempiti a turno; pile ricaricate una volta ciascuna nell'ordine che si vuole | vincoli `a_rotazione` (con `azzera:<regola>` si riparte dalla prima) e `una_per_giro` (con `turno:N`), da `cima(zona)` del tallone |
| Regole che valgono da un certo momento | vincoli `dopo_carta:7` (uscita una carta di quel valore), `progresso:N` (sistemate almeno N carte dall'ultima volta) |
| Limiti su che cosa si muove e su che cosa si posa | vincoli `intera`, `valori:2+3`, `mai_su:J+Q+K`, `al_massimo:A=1` |
| Griglie dove conta il posto vicino | vincoli `contigua:N`, `sul_bordo:N`, `arrivo_libero:N`; effetto `scivola` con `righe:N,alterna` (Sterzate Brusche) |
| Un valore per colonna e un seme per riga, scelto giocando (Sofia) | vincoli `riga_del_seme:7.8.9.10.J.Q.K.A` e `doppia_a_posto:<zona>`; risultato `fuori_riga(griglia)` |
| Due carte che vanno a posto insieme (Quattro Dame) | `costruzione` con `sale,stesso_seme,passo:2` e vincolo `ponte:<zona>` |
| Serie Re→Asso lasciate sul tavolo a colori alterni (Four Stacks, Yukon Kings) o di qualsiasi seme | risultato `fuori_serie(colonne:colori_alterni)` o `fuori_serie(colonne:qualsiasi_seme)` (contano anche le carte ancora nel tallone) e fine `risultato_zero` |
| Serie Asso→Re lasciate sul tavolo (Secondo K) | risultato `fuori_serie(colonne:sale)` e fine `risultato_zero` |
| Raccolte e ridistribuzioni con scelte | `ordine_libero:N` su `capovolgi` (dalla raccolta N, ordine delle pile a scelta), `vuoti_a_caso` con `righe:N`, `vuoti_prima` con `semina`, `salta:<zona>=N` sulla distribuzione dal tallone |
| Limite di figure sul tavolo; mazzi usati uno dopo l'altro | distribuzioni `al_massimo` (`carte: 3`, `scelte: "J,Q,K"`, dopo `per_pila`) e `mazzi_in_fila` (prima di `resto`) |
| Conteggio detto a voce che ricomincia (Uno, Due, Tre) | fine `coincidenza` con zona `banco:3` |
| Si toglie la carta di mezzo tra due vicine (Biscione) | `ogni_carta(zona)` con parametro `+2m` e condizione `seme_o_valore`; vittoria con al più N carte: fine `n_carte_rimaste` o risultato `carte_rimaste - N`; `punti_poker(griglia:200d)` conta anche le diagonali |
| Posti da riempire subito, scambi tra righe | vincoli `buchi:z1+z2`, `non_a_posto:V`, `scambio:V`, `sostituibile:riserva=R+z1=2` |
| Poker reale cercato nelle pile; Re scambiato con una coperta | effetti `cerca_reale` e `scambia_re`; risultato `coperte_o_fuori_posto(zona)` |
| Carte precise messe sul tavolo prima di distribuire (quattro 2 sulle basi, il K♠ al vertice) | distribuzione `scelte` con il campo `scelte`: `"5"` = tutte le carte di quel valore, `"A:*"` = una di seme qualsiasi, `"K:p"` = quella carta, `"a_caso:c"` = una carta a caso di quel seme (qualunque sia il mazzo), `"2-10:c"` = una a caso di quel seme con rango (posto del valore nel mazzo, Asso = 1) da 2 a 10. Vanno una per pila, per seme nelle `basi_seme`, in cima al mazzo per la `piramide`. Mettere questi passi per primi |
| I Re vanno in fondo al loro mazzetto | passo `in_fondo` con `scelte: "K"`, dopo la distribuzione della zona |
| Mai due carte dello stesso valore nella stessa colonna | distribuzione `per_pila_distinte` |
| Le carte di un valore che escono mentre si forma la riserva vanno sulle basi | passo `n_carte` con `scelte: "1>basi"` |
| Il «becco» di Penguin | passo `becco` sulle colonne con `scelte` = nome della zona basi_seme, poi `fino_a`; colonne vuote con `vuota_sotto_base` |
| Mazzo ridotto (senza Donne e Re, picchetto) | `mazzo.senza`: `"Q,K"` |
| Punti vita, mostri, armi e pozioni (Scoundrel) | contatore con `conta: "punti(20:20)"`, fine di sconfitta `punti_a_zero`; le regole cambiano i punti col vincolo `punti:vita=-valore` (o `+valore`, `-differenza` rispetto alla prima carta della pila di arrivo), `punti_volte:1` se vale una volta sola per stanza |
| Un'arma che, dopo un mostro, vale solo contro mostri più deboli | vincolo `deboli:pari`, `deboli:meno` o `deboli:scelta` (parametro booleano `pari`), con `min:1`; l'arma nuova prende il posto della vecchia con l'effetto `sostituisce`; la zona dell'arma è `sistemate` |
| Una stanza nuova quando restano pochi posti pieni | dal tallone a `ogni_pila(zona)` con parametro `nei_vuoti:3 \| unica, azzera:<regola>` ed effetto `automatica` |
| Rimettere le carte del tavolo in fondo al tallone (fuggire) | `tutta(zona)` → `sotto(zona)` con `inverso`, vincoli `buchi:<zona>`, `volte:1`; le altre regole la riabilitano con `azzera:<regola>`; un `pulsanti[]` per farla nella partita a mano |
| Jolly: va su ogni carta e riceve ogni carta | `mazzo.jolly`: `2`, e nella regola la condizione `jolly` unita con `o` a quella normale (es. `adiacente_rango` `o` `jolly`). Senza quella condizione il jolly non si posa su nessuna carta e nessuna si posa su di lui; per dire «solo il jolly» c'è `valori_elenco` con `JO`, per «tutte tranne il jolly» `valori_elenco` con i valori normali. Se alla fine i jolly restano sul tavolo il risultato è `carte_rimaste - 2` (Thieves, Wildcards) |
| Basi che salgono ognuna con un passo diverso | `costruzione` con `passo:posto` (la prima pila di 1, la seconda di 2…) o `passo:zona=marcatori`; `fino:K` o `fino_posto` per le basi che si chiudono |
| Si distribuisce una carta alla volta e intanto si può giocare; un Re (o Donna) apre una nuova colonna | niente distribuzione delle colonne: mossa `cima(zona)` del tallone → `ogni_pila(zona)` con `apre_o_continua` e `parametro: "K"`; il primo Re con `scelte: "K:*"`; la colonna col solo Re vale vuota: `solo_carta_di_partenza` |
| Un Re già posato sulla prima base di una zona a più pile | distribuzione `re_sulle_prime` con `carte` = quante pile |
| Costruzione con verso, passo, giro o seme particolari (stesso colore, seme diverso, rotazione dei semi, salti di 2 o 3) | condizione `costruzione` con `parametro`: verso `scende`, `sale` o `su_o_giu`, poi le voci facoltative `stesso_seme`, `stesso_colore`, `colori_alterni`, `seme_diverso`, `rotazione:cfqp` (la carta mossa ha il seme che segue quello che la riceve), `passo:N` (`passo:scelta` = parametro del gioco), `giro` (dopo il Re l'Asso), `giro_salvo_base_asso`, `massimo:13` (basi che fanno il giro), `base:2` (la pila di arrivo parte da quel valore), `non_su:K`, `blocco:stesso_seme` (vincolo delle sequenze spostate insieme). Es. `"scende,stesso_seme,giro"`. Su una pila vuota è falsa: unirla con `o` a `zona_vuota` |
| Costruire su qualsiasi seme, spostare insieme solo carte dello stesso seme (Spider 2 e 4 semi) | condizione `scende_seq_stesso_seme` |
| Celle libere (una carta per cella) | zona `griglia` con `pile` = numero di celle; verso le celle `a: "ogni_pila(zona)"` con `zona_vuota`, dalle celle `da: "ogni_pila(zona)"` |
| Carte che partono nelle celle (Eight Off: 4 carte in 8 celle) | passo `a_giro` con `carte: 4` sulla zona delle celle: una carta in ciascuna delle prime 4 |
| Su una base per seme | `a: "base_del_seme(zona)"`, `stesso_seme_sale` o `asso_su_vuota` |
| Su una colonna vuota | `operatore: "o"`, `condizione2: "zona_vuota"` (qualsiasi carta) o `"re_su_vuota"` |
| Pescare dal tallone al pozzo | `da: "tallone"`, `a: "pozzo"`, `parametro`: carte per volta, effetto `ricicla_*` per i giri |
| Distribuire una carta su ogni colonna | `da: "tallone"`, `a: "ogni_pila(zona)"`, `a_zona: "<colonne>"`; `nessuna_pila_vuota` se vietato con colonne vuote |
| Distribuire più carte per pila, e le ultime altrove (Algerian) | stessa mossa con `parametro: "per_pila:2,lascia:8"` (2 carte per pila a giro, le ultime 8 restano nel tallone) e una seconda mossa verso l'altra zona con `parametro: "ultime:8"` (solo quando ne restano al massimo 8) |
| Riempire un posto vuoto dal tallone | `da: "cima(zona)"`, `da_zona: "tallone"`, `a: "ogni_pila(zona)"`, `zona_vuota` |
| Eliminare due carte libere che formano una coppia | `da: "coppia(zona)"`, `a: "fuori_gioco"`, condizione sul gruppo (`somma_target` con la somma nel parametro, `stesso_valore`…) |
| Eliminare tre carte (es. J+Q+K dello stesso seme) | `da: "terna(zona)"`, `a: "fuori_gioco"`, `valori_elenco` con parametro `"J,Q,K"`, `operatore: "e"`, `condizione2: "stesso_seme"` |
| Eliminare tutte le carte libere dello stesso valore (o seme) | `da: "gruppo(zona)"`, `a: "fuori_gioco"`, `stesso_valore` (o `stesso_seme`): il gruppo è formato da tutte le carte libere uguali, almeno due |
| Eliminare carte libere che sommano un valore | `da: "gruppo(zona)"`, `somma_target` con la somma nel parametro: si provano prima i gruppi più numerosi |
| Carte libere prese da più zone | `da_zona` con le zone separate da virgola, es. `"tavolo,pescata"` (solo per coppia, terna, gruppo) |
| Eliminare una carta da sola (es. i Re) | `da: "ogni_pila(zona)"` o `"cima(zona)"`, `a: "fuori_gioco"`, `valori_elenco` con parametro `"K"` |
| Togliere una sequenza completa Re→Asso | effetto `rimuovi_sequenza` sulle mosse che portano carte in colonna |
| Vittoria quando non restano carte | `tutte_zone_vuote`, o `n_carte_rimaste` con `zona: "0"` |
| Vittoria con le basi complete | `basi_complete` con `zona: "<basi>"` |
| Mostrare quante carte restano | zona `contatore` con `conta: "carte_rimaste"` |
| Contare le volte che si fa una mossa (il numero detto a voce) | zona `contatore` con `conta: "mosse(<nome della mossa>)"`; fine `coincidenza` con `zona: "<pila>"` perde quando la carta in cima alla pila ha il valore del contatore |
| Indovinare una carta pensata (Ferroviere) | zona `carta_pensata`: il gioco pensa a caso una carta non ancora indovinata; condizione `uguale_pensata` |
| Carte che vanno al loro posto (pila i per il valore i) | `a: "posto_della_carta(zona)"`, effetto `scambia_cima` per prendere in mano la carta che c'era; risultato `fuori_posto(zona)` |
| Eliminare una carta qualsiasi di una fila (non solo la cima) | `da: "ogni_carta(zona)"`; con zona `file_aperte` il `parametro` `"+2"` confronta la carta con quella due posti più avanti (Serpentone) |
| Eliminare coppie solo se allineate in una griglia (Aces Square; gli Assi non si eliminano) | `da: "coppia(zona)"` sulla zona `griglia`, `condizione: "stesso_seme_senza_assi"` (`"stesso_seme"` se anche gli Assi si eliminano), `operatore: "e"`, `condizione2: "stessa_riga_o_colonna"`, `parametro: "colonne:5"` |
| Compattare la griglia verso l'alto a sinistra e riempirla dal tallone | `da: "tallone"`, `a: "ogni_pila(zona)"` sulla zona `griglia`, `condizione: "sempre"`, `effetto: "compatta"`. È una mossa facoltativa (si possono eliminare altre coppie prima): va dopo le regole che eliminano |
| Spostare una carta (o la sua pila) su quella N posti prima in una fila, prendendone il posto (Accordion) | `da: "ogni_carta(zona)"` su zona `file_aperte`, `a: "fuori_gioco"`, `parametro` `"+N"`, `effetto: "porta_al_posto"`: la carta scelta è quella coperta ed esce, quella N posti più a destra viene al suo posto e le successive scorrono. Di ogni pila basta la carta in cima |
| Prendere tutta una pila (rimettere il pozzo nel tallone, rimescolare) | `da: "tutta(zona)"` con effetto `capovolgi`, `mescola` o `ridistribuisci` |
| Mossa obbligatoria appena possibile (riempire la colonna vuota dalla riserva) | effetto `obbligatoria`: se è legale si fa solo lei |
| Mossa solo quando non ce ne sono altre (ridistribuire) | condizione `nessuna_altra_mossa` |
| TriPeaks | zona `tripeaks`, distribuzione `tripeaks` con `carte` = file (4: 3, 6, 9, 10 carte); mossa `esposta(zona)` → `cima(zona)` con `adiacente_rango` |
| Piramide | zona `piramide`, distribuzione `piramide` con `carte` = file; carte libere con `da: "esposta(zona)"` o con i gruppi |

## Valori ammessi

La colonna **generato** dice se il wizard scrive il codice di quella voce. Le
voci con «no» si possono usare, ma il gioco generato le segna `# DA
COMPLETARE`: se possibile si preferiscono le altre, altrimenti la regola va
anche in `regole_non_esprimibili`.


### zone.tipo

| Valore | Descrizione | Generato |
|---|---|---|
| `pila` | pila di carte (lista); la cima è l'ultima | sì |
| `pila_coperta` | pila di carte coperte (tallone) | sì |
| `colonne` | zona a più pile (lista di liste), disegnate a ventaglio | sì |
| `righe` | zona a più pile disegnate in verticale | sì |
| `griglia` | zona a più pile (o posti da una carta) disposte a griglia | sì |
| `circolare` | pile disposte in cerchio (Orologio): una lista di pile | sì |
| `cornice` | pile lungo i lati di un rettangolo (`lati`: con un lato aperto, a «C» o a «U», o tutti e quattro); le zone che stanno dentro il suo rettangolo (le basi del Crescent) restano al centro; una lista di pile, di ognuna si vede solo la carta in cima con il numero di carte | sì |
| `basi_seme` | una base per seme (dizionario seme → pila) | sì |
| `contatore` | numero mostrato sul tavolo: con `conta` lo calcola il wizard | sì |
| `piramide` | file di posti che si coprono a vicenda; carte libere con `esposta(zona)` | sì |
| `tripeaks` | tre picchi con la base condivisa (28 carte con 4 file: 3, 6, 9, 10); le carte coperte da altre sono girate e si liberano togliendo le due che le coprono; carte libere con `esposta(zona)` | sì |
| `flauto_di_pan` | zona a più pile di altezza crescente | sì |
| `griglia_righe` | solo disegno: distribuzione e mosse da scrivere | no |
| `slot_singolo` | solo disegno: distribuzione e mosse da scrivere | no |
| `scarti` | pila delle carte uscite dal gioco: contano come sistemate | sì |
| `file_aperte` | file di carte tutte scoperte (`pile` = numero di file): si prendono con `ogni_carta(zona)` o con i gruppi, libere le carte ai due capi | sì |
| `carta_pensata` | carta pensata dal giocatore, non sta sul tavolo: la sceglie il gioco a caso tra quelle non ancora indovinate | sì |

### mosse.da

| Valore | Descrizione | Generato |
|---|---|---|
| `cima(zona)` | carta in cima a una pila singola | sì |
| `ogni_pila(zona)` | cima di ciascuna pila di una zona a più pile (colonne) | sì |
| `sequenza(zona)` | sequenza ordinata di carte scoperte in fondo a una pila | sì |
| `carta_e_sopra(zona)` | una carta scoperta qualsiasi con tutte quelle che la coprono, anche non in ordine: la condizione vale per la più bassa (Yukon) | sì |
| `base_del_seme(zona)` | base (basi_seme) del seme della carta | sì |
| `esposta(zona)` | carta libera della piramide (non coperta da carte della riga sotto) | sì |
| `qualsiasi_libera` | qualsiasi carta libera nel tableau | no |
| `estremo_riga` | prima o ultima carta di una riga (Coppie) | no |
| `slot_singolo` | slot singolo isolato (carta in mano / carta pescata) | no |
| `pozzo` | cima del pozzo/scarti | sì |
| `tallone` | pesca dal tallone (non specifica carta) | sì |
| `mazzo_avversario` | carta dalla mano dell'avversario (Strappacamicia) | no |
| `coppia(zona)` | due carte libere (in cima alle pile) delle zone, anche più d'una separate da virgola: escono insieme | sì |
| `terna(zona)` | tre carte libere delle zone (es. J+Q+K dello stesso seme in Otto): escono insieme | sì |
| `gruppo(zona)` | due o più carte libere delle zone, prima i gruppi più numerosi: escono insieme | sì |
| `fuori_gioco` | destinazione: le carte escono dal gioco (nella zona scarti, se c'è) | no |
| `sotto(zona)` | destinazione: le carte vanno sotto la pila, coperte (carte vinte sotto il tallone) | no |
| `ogni_carta(zona)` | sorgente: qualsiasi carta di una pila, non solo la cima (carte pescate insieme, una fila) | sì |
| `tutta(zona)` | sorgente: tutte le carte della pila (o delle zone separate da virgola) insieme | sì |
| `posto_della_carta(zona)` | destinazione: la pila che spetta alla carta, pila i = valore i (Edvige); con una pila per seme e valore, i semi in fila (Strigoli) | no |

### mosse.a

| Valore | Descrizione | Generato |
|---|---|---|
| `cima(zona)` | carta in cima a una pila singola | sì |
| `ogni_pila(zona)` | cima di ciascuna pila di una zona a più pile (colonne) | sì |
| `sequenza(zona)` | sequenza ordinata di carte scoperte in fondo a una pila | no |
| `carta_e_sopra(zona)` | una carta scoperta qualsiasi con tutte quelle che la coprono, anche non in ordine: la condizione vale per la più bassa (Yukon) | no |
| `base_del_seme(zona)` | base (basi_seme) del seme della carta | sì |
| `esposta(zona)` | carta libera della piramide (non coperta da carte della riga sotto) | no |
| `qualsiasi_libera` | qualsiasi carta libera nel tableau | no |
| `estremo_riga` | prima o ultima carta di una riga (Coppie) | no |
| `slot_singolo` | slot singolo isolato (carta in mano / carta pescata) | no |
| `pozzo` | cima del pozzo/scarti | sì |
| `tallone` | pesca dal tallone (non specifica carta) | no |
| `mazzo_avversario` | carta dalla mano dell'avversario (Strappacamicia) | no |
| `coppia(zona)` | due carte libere (in cima alle pile) delle zone, anche più d'una separate da virgola: escono insieme | no |
| `terna(zona)` | tre carte libere delle zone (es. J+Q+K dello stesso seme in Otto): escono insieme | no |
| `gruppo(zona)` | due o più carte libere delle zone, prima i gruppi più numerosi: escono insieme | no |
| `fuori_gioco` | destinazione: le carte escono dal gioco (nella zona scarti, se c'è) | sì |
| `sotto(zona)` | destinazione: le carte vanno sotto la pila, coperte (carte vinte sotto il tallone) | sì |
| `ogni_carta(zona)` | sorgente: qualsiasi carta di una pila, non solo la cima (carte pescate insieme, una fila) | no |
| `tutta(zona)` | sorgente: tutte le carte della pila (o delle zone separate da virgola) insieme | no |
| `posto_della_carta(zona)` | destinazione: la pila che spetta alla carta, pila i = valore i (Edvige); con una pila per seme e valore, i semi in fila (Strigoli) | sì |

### mosse.condizione

| Valore | Descrizione | Generato |
|---|---|---|
| `sempre` | mossa sempre legale | sì |
| `valore_delle_basi` | apre una base: vuota, col valore delle basi già avviate (la prima lo sceglie) | sì |
| `valore_basi_avviate` | come valore_delle_basi, ma solo se una base è già avviata (Duchess) | sì |
| `seme_delle_basi` | apre una base: vuota, col seme delle basi già avviate (la prima lo sceglie) | sì |
| `base_unica` | apre una base: vuota, e nessun'altra comincia con la stessa carta | sì |
| `base_in_sequenza` | apre una base: un valore sotto quello con cui comincia la base a sinistra (Precedence) | sì |
| `apre_colonna_basi` | parametro = basi per colonna: apre in ordine, colonne con lo stesso ordine di semi, carta più bassa (Moojub) | no |
| `apre_a_colori` | parametro «zona:valore,…»: apre la base di quel valore, con i colori alternati tra le basi (Colours) | sì |
| `osmosi` | pile di un solo seme in cui si posa solo un valore già presente nella pila sopra (Osmosis) | sì |
| `ordine_comune` | ogni base accetta i valori nell'ordine, qualsiasi, scelto dalla base più avanti: tutte hanno lo stesso valore allo stesso posto (Genesis) | sì |
| `colore_diverso` | la carta è di colore diverso da quella su cui va | sì |
| `prima_pila_vuota` | la destinazione è la prima pila vuota da sinistra | sì |
| `solo_carta_di_partenza` | la pila di arrivo ha solo la carta che l'ha aperta: vale come vuota (Salic Law) | sì |
| `apre_o_continua` | parametro = valore che apre una pila nuova: le altre carte vanno sull'ultima aperta (distribuzione carta per carta) | no |
| `vuota_sotto_base` | pila vuota che accetta solo il valore sotto quello delle basi (Penguin) | sì |
| `tallone_vuoto` | la regola vale solo a tallone finito (riserva che si scopre alla fine) | sì |
| `a_turno` | la pila di arrivo è la prima tra quelle con meno carte (distribuzione giocata a giro) | sì |
| `blocco_somma` | con ogni_carta(zona): carte vicine della stessa pila la cui somma è tra quelle del parametro (es. 10,20,30; J, Q, K valgono 10) | no |
| `tra_uguali` | con ogni_carta(zona): una o due carte vicine tra due dello stesso valore o seme; il parametro è la pila che fa da prima carta (Royal Marriage) | no |
| `costruzione` | regola a parametri: verso (scende\|sale\|su_o_giu), vincolo di seme (stesso_seme\|stesso_colore\|colori_alterni\|seme_diverso\|rotazione:cfqp), passo:N, giro, ecc.; su una destinazione vuota è falsa | no |
| `adiacente_rango` | la carta e quella di arrivo differiscono di un valore (TriPeaks, Aces-up) | sì |
| `adiacente_rango_circolare` | come adiacente_rango, ma l'Asso sta accanto al Re (Golf «a giro») | sì |
| `stesso_seme` | la carta ha lo stesso seme di quella di arrivo | sì |
| `stesso_valore` | la carta ha lo stesso valore di quella di arrivo | sì |
| `seme_o_valore` | stesso seme oppure stesso valore (Coppie) | sì |
| `somma_target` | i valori delle due carte sommano il numero del parametro (Piramide: 13 con 52 carte, 10 con 40; «8\|11» = 8 con 40 carte, 11 con 52, come in Otto) | sì |
| `somma_target_variabile` | somma = carte per seme: 13 con 52 carte, 10 con 40 (Piramide con mazzo a scelta) | sì |
| `re_singolo` | la carta è un Re: si scarta da solo | sì |
| `re_singolo_piramide` | la carta è un Re scoperto della piramide: si scarta da solo | no |
| `colore_alterno_scende` | colori alternati e un valore in meno (colonne del Canfield) | sì |
| `stesso_seme_sale` | stesso seme e un valore in più (basi del Canfield) | sì |
| `zona_vuota` | la destinazione è vuota | sì |
| `re_su_vuota` | destinazione vuota e la carta è un Re (ultimo valore) | sì |
| `asso_su_vuota` | destinazione vuota e la carta è un Asso (primo valore) | sì |
| `esposta_libera` | la sorgente non è coperta da altre carte | sì |
| `carta_sfida` | la carta è un Asso, un 2 o un 3 (Strappacamicia) | no |
| `risposta_a_sfida` | l'avversario deve rispondere alla sfida corrente | no |
| `valore_match_posizione` | il valore della carta corrisponde al numero del posto (Orologio) | no |
| `scende` | un valore in meno, qualsiasi seme (Spider) | sì |
| `scende_stesso_seme` | stesso seme e rango che scende di 1 (Spider, sequenze) | sì |
| `scende_seq_stesso_seme` | scende di 1 su qualsiasi seme, ma si spostano insieme solo carte dello stesso seme (Spider 2 e 4 semi) | sì |
| `nessuna_pila_vuota` | distribuzione dal tallone: solo se nessuna pila è vuota (Spider) | sì |
| `valori_elenco` | i valori sono quelli del parametro (es. J,Q,K); una carta sola: il suo valore è tra quelli | sì |
| `uguale_pensata` | la carta è quella pensata (zona carta_pensata) (Ferroviere) | sì |
| `pescata_intera` | la pila contiene ancora tutte le carte dell'ultima pescata: nessuna è stata usata (Orologio) | sì |
| `superata_stesso_seme` | un'altra carta libera della stessa zona ha lo stesso seme e valore più alto, Asso alto (Aces up) | sì |
| `minore` | la carta vale meno di quella di arrivo, qualsiasi seme (cornice della Stella) | sì |
| `non_maggiore` | destinazione vuota, o rango(da) <= rango(a), qualsiasi seme (centro della Stella: figure uguali o più basse) | sì |
| `colore_alterno_scende_circolare` | colori alterni e rango che scende di 1, l'Asso va sul Re (Canfield) | sì |
| `sale_dalla_base` | base per seme che parte dal valore della prima carta (distribuzione prima_carta) e sale, dopo il Re l'Asso (Canfield) | sì |
| `nessuna_altra_mossa` | la regola vale solo se le regole precedenti non hanno mosse (ridistribuzione del Cavadenti) | sì |
| `stesso_seme_adiacente_circolare` | stesso seme e rango +1 o -1, con l'Asso accanto al Re (tableau del Crescent) | sì |
| `non_carta_di_partenza` | la carta non è l'ultima rimasta nella sua pila: la carta di partenza di una base resta ferma (Crescent) | sì |
| `stessa_riga_o_colonna` | solo per coppia, terna o gruppo da una zona griglia: le carte stanno nella stessa riga o nella stessa colonna; parametro «colonne:N» = larghezza della griglia (Aces Square) | no |
| `jolly` | la carta mossa o quella su cui va è un jolly (coppia, terna, gruppo: ce n'è almeno uno); per gli altri confronti di valore e colore il jolly non vale nessuna carta (Thieves) | sì |
| `stesso_seme_senza_assi` | solo per coppia, terna o gruppo: stesso seme e nessun Asso, gli Assi restano sul tavolo (Aces Square) | no |

### mosse.effetto

| Valore | Descrizione | Generato |
|---|---|---|
| `nessuno` | nessun effetto: le carte vanno nella destinazione | sì |
| `scopri_sotto` | gira la carta rimasta in cima (automatico se la zona ha carte coperte) | sì |
| `libera_sopra` | scopre le carte della piramide che erano coperte | no |
| `ricicla_tallone` | quando tallone finisce, ribalta il pozzo (una volta); tutti i ricicla_*: parametro «Con rimescolamento» (rimescola) che mescola il nuovo tallone, acceso con l'opzione «mescola» | sì |
| `ricicla_tallone_n` | ribalta il pozzo al massimo N volte (parametro del gioco n_round) | sì |
| `ricicla_illimitato` | pagina senza limite di giri: come ricicla_tallone_n, parametro n_round «Max ribaltamenti» (predefinito 3) | sì |
| `scarta_in_pozzo` | la carta va nel pozzo/scarti | sì |
| `segna_vuoto` | la cella sorgente diventa vuota (piramide/griglia) | sì |
| `ridistribuisci` | con sorgente tutta(zone): mescola le carte e le ridistribuisce una per pila a giro nella destinazione, al massimo n_round volte (Cavadenti) | sì |
| `passa_turno` | passa il controllo all'avversario | no |
| `prendi_pozzo` | il giocatore corrente acquisisce il pozzo (Strappacamicia) | no |
| `doppio_mazzo` | due mazzi senza gli Assi (Stella) | no |
| `elimina_coppia` | la carta mossa e quella su cui va escono dal gioco (Otto, Coppie) | sì |
| `rimuovi_sequenza` | una sequenza completa Re→Asso dello stesso seme esce dal gioco (Spider) | sì |
| `gira_sotto` | ogni_pila(zona) -> posto_della_carta(zona) sulla stessa zona: la carta scoperta in cima alla pila corrente va sotto la pila del suo posto, e si scopre la carta in cima a quella (The Clock) | sì |
| `scambia_cima` | la carta va scoperta sotto la pila di destinazione e la carta che era in cima torna da dove veniva (Edvige, Strigoli) | sì |
| `mescola` | le carte spostate si mescolano prima di posarle (Ferroviere) | sì |
| `capovolgi` | le carte spostate si capovolgono: il pozzo girato torna tallone (Orologio) | sì |
| `obbligatoria` | se la mossa è possibile è l'unica permessa (colonna vuota dalla riserva in Canfield) | sì |
| `automatica` | come «nessuno», ma nella partita a mano la mossa si fa da sola quando è la prima permessa (Re di Strigoli, buchi del Tappeto) | sì |
| `sostituisce` | la pila di arrivo esce dal gioco (va negli scarti) e la carta mossa prende il suo posto (l'arma nuova di Scoundrel) | sì |
| `ruota` | con sorgente tutta(zona): in ogni pila della destinazione la carta in fondo va in cima, al massimo n_round volte («Mescola» del Crescent) | sì |
| `porta_al_posto` | con ogni_carta(zona) in file_aperte, parametro +N/-N: la carta N posti più in là prende il posto di quella scelta, che esce dal gioco (Accordion) | sì |
| `nuova_riga` | con tallone -> ogni_pila(zona) su una griglia: una carta nella riga successiva, parametro «colonne:N»; i buchi restano (Babette) | sì |
| `semina` | con tutta(zona) -> ogni_pila: a ogni mossa si raccoglie un mazzetto, dall'ultimo al primo, e se ne danno le carte una per mazzetto dal suo posto (Matrimony) | sì |
| `esilio` | con tutta(zone) -> ogni_pila(zona): raccoglie e ridistribuisce con la regola del passo «esilio», al massimo n_round volte (Leoni's Own) | sì |
| `cribbage` | con tutta(crib,mani) -> fuori_gioco: si gira lo starter, si contano i punti e si dà la mano dopo, parametro «punti:4» (contatore e numero di mani) | sì |
| `cerca_reale` | con tutta(zona) -> fuori_gioco: un giro di ricerca del poker reale in tutte le pile, che poi si ridistribuiscono in una di meno; parametro i valori (Royal Flush) | sì |
| `scambia_re` | con cima(zona) -> fuori_gioco: il quarto Re si scambia con una carta coperta di «a zona» (parametro «K \| ore») (Watch) | sì |
| `scivola` | con tutta(zona) -> ogni_pila(zona) sulla stessa griglia: in ogni riga le pile scivolano da un lato, senza cambiare riga; parametro «righe:N» (la larghezza) con destra, sinistra o alterna (Sterzate Brusche) | no |
| `compatta` | con tallone -> ogni_pila(zona) su una griglia: le carte scorrono ai primi posti, in ordine di lettura, e i posti in fondo si riempiono dal tallone (Aces Square, Monte Carlo) | sì |

### distribuzione.schema

| Valore | Descrizione | Generato |
|---|---|---|
| `resto` | tutte le carte non ancora distribuite (tallone) | sì |
| `n_carte` | N carte in una pila singola | sì |
| `per_pila` | N carte in ciascuna pila di una zona a più pile | sì |
| `scala` | pila i-esima con i carte (1, 2, 3, ...), come Klondike | sì |
| `assi` | un asso per base, tolto dal mazzo: basi_seme, o una zona a più pile con i semi a giro (Stella: creati se il mazzo è senza assi) | sì |
| `a_giro` | N carte in tutto, una per pila a giro (Spider: 54 su 10 → 6,6,6,6,5…) | sì |
| `in_fila` | tutte le carte rimaste in fila, nell'ordine del mazzo: la prima in fondo alla pila (Serpentone) | sì |
| `prima_carta` | basi_seme: una carta sulla base del suo seme; il suo valore è quello da cui partono le basi (Canfield); con «tutte» in «scelte» vanno sulle basi anche le altre carte di quel valore (The Little Corporal) | sì |
| `piramide` | piramide: N righe, la riga i con i carte (7 righe = 28 carte) | sì |
| `tripeaks` | tripeaks: N file (4 = 3, 6, 9 e 10 carte: 28 carte), tre picchi con la base condivisa | sì |
| `re` | come «assi», ma con un Re per base: basi che scendono dal Re (Crescent) | sì |
| `scelte` | carte precise tolte dal mazzo, campo «scelte»: «5» (tutte), «A:*» (una), «K:p» (quella), «a_caso:c» (una carta a caso di quel seme, qualunque mazzo), «2-10:c» (a caso tra i ranghi da 2 a 10): una per pila, per seme, o in cima al mazzo per la piramide | sì |
| `in_base` | dopo per_pila, «J:c,10:f>basi»: la carta di partenza esce dal mazzetto, va al primo posto vuoto della zona e il mazzetto riceve la carta successiva (Matrimony) | sì |
| `con_basi` | griglia 2×6, tutto il mazzo a giro; le carte che aprono o continuano le basi («basi_asso,basi_re») ci vanno subito, i mazzetti laterali solo sulla base della loro riga (Four Corners) | sì |
| `doppio` | due mazzi: la zona riceve una copia di ogni carta, le altre si rimescolano tra loro (Pas de Deux) | sì |
| `esilio` | tutto il mazzo a giro su 13 mazzetti (i 12 della zona più quello in «scelte», «tredicesima>esiliate»): la carta col valore del mazzetto va tra le esiliate (Leoni's Own) | sì |
| `in_fondo` | nelle pile già date, le carte dei valori in «scelte» vanno in fondo (Baker's Dozen) | sì |
| `per_pila_distinte` | come per_pila, senza due carte dello stesso valore nella pila: quella ripetuta torna in fondo al mazzo | sì |
| `fino_a` | a giro, finché ogni pila ha N carte | sì |
| `becco` | la prima carta va sulla prima pila e fissa il valore delle basi; le altre dello stesso valore vanno sulla zona basi_seme scritta in «scelte» (Penguin) | sì |
| `re_sulle_prime` | zona a più pile: un Re, tolto dal mazzo, su ciascuna delle prime N pile (Precedence) | sì |
| `quante` | zona a più pile: le carte di ogni pila sono scritte in «scelte» (8,7,6,…) | sì |
| `al_posto` | zona a più pile: tutte le carte rimaste vanno ciascuna nella pila del proprio valore (posto_della_carta), come Archway | sì |
| `al_massimo` | nelle pile già date restano al massimo N carte dei valori in «scelte» («J,Q,K»): quelle in più vanno in fondo al mazzo e si sostituiscono (Coprisette) | no |
| `mazzi_in_fila` | più mazzi usati uno dopo l'altro e non mescolati insieme: prima tutte le carte rimaste del primo, poi quelle del secondo; si mette prima di «resto» (Cresci e Cala) | no |
| `di_mezzo` | nelle pile già date con N carte del valore in «scelte» («J>riserva»), quella di mezzo si scambia con la cima della zona | sì |

### distribuzione.coperte

| Valore | Descrizione | Generato |
|---|---|---|
| `nessuna` | tutte scoperte | sì |
| `tranne_ultima` | coperte tutte tranne l'ultima di ogni pila | sì |
| `tutte` | tutte coperte | sì |
| `alternate` | una scoperta e una coperta: scoperta l'ultima di ogni pila, coperta quella sotto, e così via (Trillium) | sì |

### zone.conta

| Valore | Descrizione | Generato |
|---|---|---|
| `a_mano` | il wizard non lo aggiorna: lo cambia il codice scritto a mano | sì |
| `carte_rimaste` | carte non ancora sistemate (il risultato della partita: 0 = vittoria) | sì |
| `carte_uscite` | carte sistemate: nelle basi, negli scarti o uscite dal gioco | sì |
| `mosse(regola)` | quante volte si è applicata la regola con quel nome, es. mosse(gira) (il numero detto a voce del Carcerato) | sì |
| `punti(partenza:massimo)` | punti che le regole tolgono e danno col vincolo «punti», es. punti(20:20): si parte da 20 e non si va oltre 20 (i punti vita di Scoundrel); senza «:massimo» non c'è un massimo | sì |
| `ribaltamenti(regola)` | quante volte la regola dal tallone ha ribaltato il pozzo (ricicla_tallone…), es. ribaltamenti(pesca) | sì |

### zone.lati

| Valore | Descrizione | Generato |
|---|---|---|
| `sinistra,alto,destra` | aperta in basso: una fila in alto e due colonne che scendono ai lati (Crescent: sinistra:3,alto:10,destra:3) | sì |
| `alto,destra,basso` | aperta a sinistra: la «C» rovesciata | sì |
| `destra,basso,sinistra` | aperta in alto: una «U» | sì |
| `basso,sinistra,alto` | aperta a destra: una «C» | sì |
| `alto,destra,basso,sinistra` | tutti e quattro i lati: un rettangolo chiuso | sì |

### zone.disposizione

| Valore | Descrizione | Generato |
|---|---|---|
| `normale` | come vuole il tipo di zona | sì |
| `croce` | 4 pile nelle braccia di una croce (alto, destra, basso, sinistra), attorno a una zona «stella:0» | sì |
| `angoli` | 4 pile (le basi) agli angoli dello stesso quadrato della croce | sì |
| `stella:0` | il centro della stella, con gli anelli attorno (Stella: il centro delle figure) | sì |
| `stella:1` | pile sull'anello attorno al centro di una stella: angoli e metà dei lati (Stella: i mazzetti; 9 pile = griglia 3×3) | sì |
| `stella:2` | anello successivo, con lo stesso centro (Stella: la cornice) | sì |
| `stella:3` | anello ancora più esterno (Stella: le basi, le punte della stella) | sì |
| `serpente` | carte una alla volta da sinistra a destra senza sovrapporsi, al bordo si scende e si torna indietro (Serpentone) | sì |
| `due_colonne` | solo per «griglia»: la prima metà delle pile in una colonna a destra, l'altra a sinistra, con le basi in mezzo (Four Corners) | sì |
| `specchio` | solo per «righe»: a coppie ai due lati del centro, le pari aperte verso sinistra e le dispari verso destra (Fortress) | sì |
| `triangolo` | solo per «griglia»: file sempre più corte e centrate, la più lunga in alto (i 10 birilli di Bowling: 4, 3, 2, 1) | sì |
| `celle:0,0;1,0;0,1;1,1` | un posto (colonna,riga, anche a metà) per ogni pila: piramidi, croci, quadrati; una zona «celle» disegnata dentro un'altra ne usa la stessa griglia (Sultan, Windmill) | sì |
| `figura:0,0,0;1.5,0,45` | figura libera: per ogni pila centro della carta (x,y in larghezze di carta) e gradi in senso orario; le zone «figura» stanno insieme (Udienze reali) | sì |
| `figura:0,0,0,destra;2,0,0,basso` | come sopra, con le pile aperte a ventaglio: «destra» o «basso» dopo l'angolo mostra tutte le carte in quel verso (Sette-campana) | sì |
| `trapunta` | solo per «griglia»: carte alternate verticali e orizzontali a scacchiera, incastrate tra loro (Indian Carpet) | sì |
| `orologio` | solo per «circolare»: le pile sono le ore (la prima è l'ora 1) e l'ultima sta al centro (The Clock) | sì |
| `ore` | solo per «circolare»: tutte le pile sono le ore, la prima è l'ora 1 e l'ultima è in alto (Watch) | sì |
| `cerchio` | solo per «circolare»: pile su un cerchio dal diametro disegnato nel Designer (la prima in alto, in senso orario); le carte restano della misura normale e possono sovrapporsi; un cerchio disegnato dentro un altro gli è concentrico (Aldebaran) | sì |
| `arco` | solo per «cornice»: le pile su un arco, dal basso a sinistra su e giù fino in basso a destra; dentro restano le altre zone (Archway, La Chatelaine) | sì |

### fine.tipo

| Valore | Descrizione | Generato |
|---|---|---|
| `zona_vuota` | una zona specifica è vuota | sì |
| `tutte_zone_vuote` | tutte le zone del tableau sono vuote | sì |
| `n_carte_rimaste` | restano al massimo N carte (0 = tutte tolte) | sì |
| `basi_complete` | tutte le basi hanno 13 carte (o target seme) | sì |
| `nessuna_mossa` | non esistono mosse legali | sì |
| `risultato_zero` | il risultato della partita è 0, anche se restano mosse (es. fuori_serie: Scorpion, Wasp) | sì |
| `punti_a_zero` | il contatore «punti(…)» indicato è arrivato a 0: la partita si ferma lì, e nel risultato conta anche la carta che l'ha chiusa (i punti vita di Scoundrel) | sì |
| `tallone_esaurito` | tallone vuoto e nessuna mossa | sì |
| `avversario_senza_carte` | l'avversario ha esaurito le carte (Strappacamicia) | no |
| `n_round_esauriti` | raggiunto il numero massimo di re-deal (Cavadenti) | no |
| `max_passi` | raggiunto il limite di passi senza progressi (Stella) | no |
| `orologio_bloccato` | un riciclo non produce eliminazioni (Orologio) | no |
| `coincidenza` | la carta in cima alla zona ha il valore detto dal contatore mosse(…) quando è stata girata (Carcerato); «zona:N» fa ripartire il conteggio dopo N numeri (Un Due Tre: «banco:3») | sì |
| `quarto_re` | esce scoperto il quarto Re: gli altri tre sono già sotto l'ultima pila della zona (con l'effetto gira_sotto: The Clock) | sì |

### output.risultato

| Valore | Descrizione | Generato |
|---|---|---|
| `carte_rimaste` | carte non sistemate: fuori dalle basi, dagli scarti e da quelle uscite dal gioco | sì |
| `carte_in(zona)` | carte nelle zone indicate, separate da virgola (es. carte_in(piramide)) | sì |
| `contatore(zona)` | il valore del contatore (es. i giri in più del Ferroviere) | sì |
| `fuori_posto(zona)` | pile della zona con almeno una carta che non è al suo posto (posto_della_carta) | sì |
| `fuori_base(zona:valore)` | carte del mazzo fuori dalle pile che partono dal valore della loro zona, es. fuori_base(riga_due:2,riga_tre:3) | sì |
| `fuori_fila(zona:colonne)` | griglia: carte non ancora in fila (stesso seme dal 2) all'inizio della loro riga (Gaps) | sì |
| `fuori_labirinto(zona)` | griglia: carte non in serie Asso→Donna nell'ordine di lettura (Maze) | sì |
| `somma_cime(zona:N)` | distanza dalla somma N delle carte in cima alle pile (Ninety-One) | sì |
| `fuori_torre(zona)` | carte non ancora nella torre: una pila decrescente dal valore più alto (Tower of Hanoy) | sì |
| `punti_poker(zona:N)` | punti che mancano a N con le mani di poker di righe e colonne della griglia; «zona:Nd» conta anche le due diagonali | sì |
| `punti_mancanti(contatore:N)` | punti che mancano a N al contatore (Cribbage Solitaire) | sì |
| `coperte_o_fuori_posto(zona)` | come fuori_posto, e conta anche le pile con carte mai scoperte (Watch) | sì |
| `punti_cribbage(zona:N)` | punti che mancano a N col cribbage di righe e colonne; si aggiunge «,starter», la pila della carta che vale per tutte | sì |
| `coperte(zona)` | carte ancora coperte nelle zone indicate: nelle zone a più pile quelle non ancora scoperte, nelle altre tutte le carte (The Clock) | sì |
| `fuori_serie(zona)` | carte delle zone indicate fuori da una serie completa Re→Asso dello stesso seme, che resta sul tavolo; «zona:sale» = carte di tutto il mazzo fuori dalle serie dello stesso seme che salgono dall'Asso in fondo alla pila (Secondo K); «zona:colori_alterni» e «zona:qualsiasi_seme» = carte di tutto il mazzo fuori dalle serie Re→Asso a colori alterni o senza vincolo di seme (Four Stacks) | sì |
| `fuori_riga(zona)` | griglia col vincolo riga_del_seme: posti senza la loro carta, un valore per colonna e un seme per riga (Sofia) | sì |

### strategia.modello

| Valore | Descrizione | Generato |
|---|---|---|
| `nessuno` | - Nessun BT (gioco deterministico) - | sì |
| `lookahead_regole` | Look-ahead sulle regole del wizard (generico) — richiede lookahead_max | sì |
| `dfs_turno` | DFS per-turno + look-ahead inter-turno (Aces-up) — richiede lookahead_max | no |
| `bt_ab_memo_rollout` | BT ricorsivo + alpha-beta + memoization + rollout (Canfield) — richiede lookahead_max | no |
| `bt_ab_memo_no_redeal` | BT ricorsivo + alpha-beta + memo, stop pre-re-deal (Cavadenti) — richiede lookahead_max | no |
| `bt_puro_cache_persistente` | BT puro + cache persistente per partita (Coppie / Piramide) — richiede lookahead_max | no |
| `bt_move_ordering_no_cache` | BT puro senza cache + move ordering (Stella) — richiede lookahead_max | no |

## Esempio completo

`analisi/S_Spider1seme_wiz.json` (Spider a 1 seme, da https://www.solitalian.it/spider-1seme):

```json
{
  "formato": "analisi-solitario",
  "versione": 1,
  "gioco": {
    "nome": "S_Spider1seme_wiz",
    "titolo": "Spider a 1 seme",
    "fonte": "https://www.solitalian.it/spider-1seme",
    "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 colonne, quattro da 6 carte e sei da 5 (54 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni colonna.\n- Tallone: 50 carte coperte.\n- Altre zone: pila delle sequenze complete, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: una sequenza completa dal Re all'Asso esce dal gioco.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si dà una carta scoperta a ogni colonna, solo se nessuna è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 8 sequenze complete sono uscite.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il mazzo ha un seme solo, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.",
    "giocatori": 1
  },
  "mazzo": {
    "valori": "52",
    "semi": "c",
    "copie": 8,
    "senza_assi_doppio": false
  },
  "parametri": [],
  "zone": [
    {
      "nome": "tallone",
      "tipo": "pila_coperta",
      "etichetta": "Tallone",
      "posizione": {
        "x": 0.0,
        "y": 0.0,
        "larghezza": 0.1,
        "altezza": 0.18
      }
    },
    {
      "nome": "completate",
      "tipo": "scarti",
      "etichetta": "Basi (serie completate)",
      "posizione": {
        "x": 0.87,
        "y": 0.0,
        "larghezza": 0.13,
        "altezza": 0.18
      }
    },
    {
      "nome": "colonne",
      "tipo": "colonne",
      "etichetta": "Colonne",
      "pile": 10,
      "posizione": {
        "x": 0.0,
        "y": 0.25,
        "larghezza": 1.0,
        "altezza": 0.75
      },
      "forma": {
        "colonne": 10,
        "righe": 1
      }
    },
    {
      "nome": "rimaste",
      "tipo": "contatore",
      "etichetta": "Carte rimaste",
      "conta": "carte_rimaste",
      "posizione": {
        "x": 0.45,
        "y": 0.0,
        "larghezza": 0.12,
        "altezza": 0.12
      }
    }
  ],
  "distribuzione": [
    {
      "zona": "colonne",
      "schema": "a_giro",
      "carte": 54,
      "coperte": "tranne_ultima"
    },
    {
      "zona": "tallone",
      "schema": "resto",
      "carte": 50,
      "coperte": "tutte"
    }
  ],
  "mosse": [
    {
      "nome": "sequenza",
      "da": "sequenza(zona)",
      "da_zona": "colonne",
      "a": "ogni_pila(zona)",
      "a_zona": "colonne",
      "condizione": "scende_stesso_seme",
      "operatore": "o",
      "condizione2": "zona_vuota",
      "parametro": "tutte",
      "effetto": "rimuovi_sequenza"
    },
    {
      "nome": "distribuisci",
      "da": "tallone",
      "da_zona": "tallone",
      "a": "ogni_pila(zona)",
      "a_zona": "colonne",
      "condizione": "nessuna_pila_vuota",
      "parametro": "",
      "effetto": "rimuovi_sequenza"
    }
  ],
  "fine": [
    {
      "esito": "vittoria",
      "tipo": "n_carte_rimaste",
      "zona": "0"
    },
    {
      "esito": "sconfitta",
      "tipo": "nessuna_mossa",
      "zona": ""
    }
  ],
  "strategia": {
    "modello": "lookahead_regole",
    "lookahead_max": 2,
    "partite": 100
  },
  "output": {
    "vittoria_valore": 0,
    "vittoria_etichetta": "Vittoria",
    "asse_x": "Carte rimaste",
    "asse_y": "Frequenza",
    "metriche": [
      "lookahead",
      "n",
      "vinte",
      "pct_vinte",
      "media",
      "std",
      "vmin",
      "vmax"
    ]
  },
  "assunzioni": [
    "Colonne da 6, 6, 6, 6, 5, 5, 5, 5, 5, 5 carte: la pagina dice solo 54 carte in 10 colonne; è la distribuzione classica, una carta per colonna a giro.",
    "Dal tallone si distribuisce solo se nessuna colonna è vuota (regola classica dello Spider; la pagina dice solo di usarlo quando non ci sono altre mosse). Con la priorità delle regole la distribuzione viene comunque dopo gli spostamenti.",
    "Sconfitta: nessuna mossa possibile e tallone non distribuibile (la pagina non la definisce).",
    "Nessun limite al numero di carte spostate insieme (la pagina non ne indica).",
    "Le serie completate escono dal gioco in una zona «completate» (le 8 basi): la pagina non dice dove stanno tallone e basi sul tavolo; qui tallone in alto a sinistra e basi in alto a destra."
  ],
  "regole_non_esprimibili": []
}
```

