.. _wizard:

Wizard Nuovo Gioco
==================

Il wizard (**Strumenti → Wizard Nuovo Gioco…**, Ctrl+N) descrive un solitario senza
programmare e ne genera il codice: la classe del gioco, ``GIOCO_INFO``, il tavolo grafico
(*builder*) e tutto ciò che serve perché compaia nell'Analizzatore. Questa pagina è la guida
dettagliata; il vocabolario completo (tipi di zona, sorgenti, condizioni, effetti, schemi di
distribuzione) è in :doc:`wizard_formato`, le note per chi sviluppa il wizard in
:doc:`wizard_sviluppo`.

.. contents:: Contenuto
   :local:
   :depth: 2

----

1. Come è fatta la finestra
---------------------------

.. image:: _static/schermate/wizard.png
   :alt: Il wizard con le regole di Klondike a sinistra e il Designer del tavolo a destra

La finestra ha due pannelli affiancati.

**A sinistra** ci sono i sette passi della costruzione del gioco, da percorrere in ordine
con i pulsanti *Avanti* / *Indietro* (o scegliendo la scheda): **1 Gioco, 2 Tavolo,
3 Distribuzione, 4 Mosse, 5 Fine partita, 6 Strategia, 7 Installa**.

**A destra** ci sono le schede che mostrano il risultato, aggiornato a ogni modifica:

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Scheda
     - Contenuto
   * - Codice
     - Il codice del gioco generato, in sola lettura, con il **numero di ogni riga**
       (serve a ritrovare le righe citate dagli errori e da «Cosa resta da fare»).
   * - Builder
     - La funzione che disegna il tavolo nella scheda Partita (rigiocata), anch'essa con i
       numeri di riga.
   * - Designer tavolo
     - Editor grafico: si trascinano e ridimensionano le zone dove si vogliono vedere sul
       tavolo. Si apre da solo al passo 2.
   * - Cosa resta da fare
     - I limiti della configurazione e i punti ``# DA COMPLETARE`` del codice; un clic su una
       voce porta alla riga. Si apre da solo al passo 7.
   * - Assunzioni
     - Le note di un'analisi importata (fonte, scelte fatte dove le regole non erano chiare,
       regole non esprimibili). A ogni assunzione si risponde «Sì» o «No»: vedi
       :ref:`assunzioni`.
   * - Guida
     - La guida breve del wizard (anche da **Esempi → Guida del Wizard**, F1).

.. note::
   Codice e Builder **non sono modificabili**: il wizard li rigenera da zero a ogni modifica
   di un campo, quindi il testo scritto a mano andrebbe perso. Le correzioni a mano si fanno
   nel file del gioco (cartella ``giochi`` dei dati) dopo l'installazione (il wizard segna con
   ``# DA COMPLETARE`` i punti che non sa generare).

1.1 Barra della vista
~~~~~~~~~~~~~~~~~~~~~

Sopra i pannelli c'è una barra con:

* **Guida attiva**: la Guida si mette sul lato *opposto* a quello su cui lavori, già sulla
  sezione giusta. Lavorando a sinistra (passi 1-7) la Guida è a destra, sulla sezione del
  passo; lavorando a destra (Designer, Codice, Builder…) la Guida occupa il pannello sinistro,
  sulla sezione della scheda attiva. Il lato si capisce da dove sta il cursore e da quale
  scheda scegli; la Guida stessa non conta come «lavoro», così si può leggere senza che si
  sposti.
* **Dividi: passi + Guida** (compare solo con la Guida attiva e il lavoro a destra): spezza il
  pannello sinistro a metà, con i passi in alto e la Guida in basso.
* **Simulazione tavolo** (F6, sempre presente): distribuisce le carte come in «Gioca una
  partita…» con il tavolo, la distribuzione e le mosse scritti fin qui, senza installare il
  gioco, per controllare a vista il disegno (utile ai passi 2, 3 e 4). Premendolo di nuovo dopo
  una modifica la finestra si aggiorna e il mazzo resta lo stesso. Mostra il tavolo disegnato
  dalle zone e dal Designer, non il builder della rigiocata (che si vede dopo l'installazione,
  anche quando è quello copiato dal gioco esportato).
* **Sinistra / Normale / Destra**: allargano un pannello a
  tutta la finestra o riportano la proporzione iniziale, senza trascinare il bordo.

1.2 Menu e scorciatoie
~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Comando
     - Azione
   * - Ctrl+N
     - Apre il wizard (dall'Analizzatore).
   * - Ctrl+E
     - Esporta in Wizard il gioco selezionato.
   * - F6
     - *Simulazione tavolo*: distribuisce le carte sul tavolo che si sta disegnando.
   * - F5
     - *Controlla compatibilità*: esegue il codice con gli stessi controlli di
       ``tools.verifica_struttura``.
   * - Ctrl+S
     - *Salva e installa*.
   * - Ctrl+Z
     - Annulla l'ultima modifica (fino a 50 passi).
   * - Ctrl+Maiusc+C
     - Copia il codice negli appunti.
   * - Ctrl+Maiusc+E
     - Esempi → Esempi… (finestra degli esempi).
   * - Ctrl+I
     - Esempi → Importa da database…: cerca un gioco per nome e ne importa l'analisi.
   * - F1
     - Esempi → Guida del Wizard.

----

2. I sette passi
----------------

Nei passi dal 2 al 6 ogni elenco (zone, distribuzione, mosse, condizioni di fine partita,
parametri) ha su ciascuna riga, accanto a ✕, i pulsanti **▲** e **▼** per spostarla e **⧉**
per aggiungerne sotto una copia. Nomi di zone e mosse e chiavi dei parametri, nella copia,
ricevono il suffisso ``_2``, ``_3``…, e l'etichetta di zone e parametri lo stesso numero
(«Basi» → «Basi 2»). Una mossa duplicata passa da sola alla zona gemella, se esiste: copiando
``base_colonna`` quando c'è ``basi_2``, la copia ``base_colonna_2`` usa ``basi_2`` (perciò
conviene duplicare prima la zona e poi le mosse); duplicando una zona disegnata nel Designer si copia anche
il suo rettangolo, accanto all'originale. Ctrl+Z annulla.

2.1 Gioco
~~~~~~~~~

Leggi le regole e prova a giocare a mano qualche partita. Poi compila:

* **Nome**: il wizard lo corregge da solo (vedi :ref:`wizard-nomi`).
* **Mazzo**: 40 carte, 52 carte o entrambi (aggiunge il parametro di scelta); **Semi** (lettere
  ``c q f p``), **Mazzi** (copie mescolate insieme) e la casella **×2 senza assi** (due mazzi, tolti gli assi).
* **Giocatori**: 1 per un solitario; 2-4 per giochi come Strappacamicia.
* **Descrizione del gioco**, con parole tue: cinque sezioni (Mazzo, Preparazione, Mosse, Vittoria,
  Assunzioni) e 21 voci, le stesse per tutti i giochi. Ogni voce dice che cosa scriverci e fa un
  esempio; se non riguarda il gioco si spunta **non applicabile**.

*Avanti* passa da una sezione all'altra e, finite le sezioni, al passo 2. Il numero sul pulsante di
ogni sezione dice quante voci mancano; se ne lasci qualcuna vuota il wizard lo ricorda, ma si può
proseguire e tornarci dopo: restano segnate in «Cosa resta da fare», che controlla anche se la
descrizione cita tutti i parametri e il numero giusto di carte.

Un gioco con la descrizione di prima, a testo libero, la conserva. **Compila il formato** apre le
voci e tiene sotto il testo vecchio, che vale finché non se ne scrive una.

.. _wizard-nomi:

Nomi dei giochi
^^^^^^^^^^^^^^^

Ogni gioco del wizard è chiamato con ``vocabolario_wizard.nome_wizard``: prefisso ``S_`` se il
modello BT ha look-ahead (il giocatore ha scelte), ``D_`` se il gioco è deterministico, suffisso
``_wiz``. Un prefisso sbagliato o un suffisso ``_wizard`` vengono corretti; sotto il campo un
suggerimento mostra il nome finale. Esempio: ``Klondike`` → ``S_Klondike_wiz``.

2.2 Tavolo
~~~~~~~~~~

Ogni **zona** (tallone, scarti, colonne, basi…) diventa un attributo ``self.<nome>`` del gioco.
Per ogni riga si scelgono nome, tipo, etichetta e, per le zone a più pile, il numero di pile
(*Pile*). I tipi principali:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Tipo
     - Uso
   * - ``pila`` / ``pila_coperta`` / ``scarti``
     - Una pila sola (pozzo, tallone coperto, carte uscite dal gioco).
   * - ``colonne`` / ``righe`` / ``griglia``
     - Più pile in colonna, in riga o a celle.
   * - ``basi_seme``
     - Una base per seme (fondamenta).
   * - ``piramide``
     - File di posti che si coprono a vicenda (Piramide).
   * - ``tripeaks``
     - Tre picchi con la base condivisa (TriPeaks): con 4 file sono 3, 6, 9 e 10 carte.
   * - ``circolare``, ``cornice``, ``file_aperte``, ``flauto_di_pan``, ``griglia_righe``
     - Disposizioni particolari (Orologio, Crescent, Serpentone…).
   * - ``contatore``, ``carta_pensata``, ``slot_singolo``
     - Un numero mostrato sul tavolo, una carta pensata dal giocatore, una carta isolata.

L'elenco completo, con la struttura dei dati, è in :doc:`wizard_formato`. Il campo
*Disposizione* dispone le pile in modo particolare (:ref:`disposizioni-pile`).

.. _disposizioni-pile:

Disposizioni delle pile
^^^^^^^^^^^^^^^^^^^^^^^

La tendina *Disposizione* della riga di una zona decide come si vedono le sue pile sul tavolo;
le regole del gioco non cambiano. Passando il mouse sulla tendina (o su una sua voce) compaiono
la spiegazione e il disegno. Nei disegni i numeri sono l'ordine delle pile e i riquadri
tratteggiati sono posti per altre zone.

.. include:: disposizioni.inc

**Designer tavolo.** A destra si apre l'editor grafico: ogni zona è un rettangolo che si
trascina e si ridimensiona; per una ``griglia`` si impostano colonne e righe nelle proprietà.
Gli elementi di tipo ``pulsante`` non sono zone: servono solo a mettere un pulsante di una
mossa nella partita a mano. La posizione delle zone nel Designer decide il builder generato.

.. note::
   Cambiare nella riga di una zona il numero di pile o l'etichetta aggiorna anche il suo
   elemento del Designer.

Più di quattro basi
^^^^^^^^^^^^^^^^^^^

Una zona ``basi_seme`` ha una base per seme, quindi quattro. Per **otto basi** (CQFP CQFP, con
due mazzi) servono due zone:

#. Passo **1 Gioco**: 52 carte e **Mazzi = 2** (104 carte). Non spuntare «×2 senza assi», che toglie
   gli assi: le basi che partono dall'asso non potrebbero iniziare.
#. Passo **2 Tavolo**: due zone ``basi_seme``, per esempio ``basi`` e ``basi2``.
#. Passo **4 Mosse**: duplica con ⧉ ogni regola che usa ``basi`` e nella copia scrivi
   ``basi2``.
#. Passo **5 Fine partita**: vittoria ``n_carte_rimaste`` con valore ``0``
   (``basi_complete`` controlla una zona sola).

2.3 Distribuzione
~~~~~~~~~~~~~~~~~

I passi si eseguono dall'alto in basso e prendono le carte dal mazzo mescolato. Ogni passo ha
zona, **schema**, numero di carte e quali sono coperte:

.. list-table::
   :header-rows: 1
   :widths: 18 82

   * - Schema
     - Significato
   * - ``resto``
     - Tutte le carte non ancora distribuite (di solito il tallone). Il campo *carte* è
       **calcolato** dal wizard (mazzo meno le carte già date) e non si modifica; per fissare
       un numero usa ``n_carte``.
   * - ``n_carte``
     - N carte in una pila singola.
   * - ``per_pila``
     - N carte in ciascuna pila di una zona a più pile.
   * - ``scala``
     - 1, 2, 3… carte per pila (Klondike).
   * - ``a_giro``
     - N carte in tutto, una per pila a giro (Spider).
   * - ``piramide`` / ``tripeaks``
     - N file di una piramide, o di un TriPeaks (4 file: 28 carte).
   * - ``assi``, ``re``, ``prima_carta``, ``in_fila``
     - Casi particolari per basi e serpentoni.

Il campo *Coperte* dice quali carte di una zona a più pile sono girate (``nessuna``,
``tutte``, ``tranne_ultima``…).

Suggerimenti sulle tendine: fermando il puntatore su una voce di un elenco aperto (tipo di
zona, sorgente, condizione, effetto, schema di distribuzione, fine partita, modello di
ricerca…) compare che cosa significa; sulla tendina chiusa si legge la spiegazione della voce
scelta. Gli elenchi lunghi si scorrono.

2.4 Mosse
~~~~~~~~~

Una regola per riga: **da dove** parte la carta, **dove** arriva, a quale **condizione**, con
quale **effetto**. L'ordine conta: è
l'ordine di priorità. Un gioco ``D_`` esegue la prima mossa possibile (che porti a una posizione
mai vista); un gioco ``S_`` valuta le mosse col look-ahead e, a parità di valutazione, sceglie
la regola più in alto. Alcuni esempi di sorgente: ``cima(zona)`` (cima di una pila),
``ogni_pila(zona)`` (cima di ogni pila di una zona), ``esposta(zona)`` (carta libera di una
piramide o di un TriPeaks), ``coppia(zona)`` e ``gruppo(zona)`` (carte da togliere insieme),
``sequenza(zona)``. Tra le condizioni: ``adiacente_rango``, ``adiacente_rango_circolare``
(l'Asso accanto al Re), ``stesso_valore``, ``somma_target``, ``scende``,
``colore_alterno_scende``, ``zona_vuota``, ``nessuna_altra_mossa``… Gli effetti più usati:
``nessuno``, ``scopri_sotto``, ``libera_sopra``, ``elimina_coppia``, ``rimuovi_sequenza``,
``ricicla_tallone``, ``automatica``.

* **Effetto automatica**: nella partita a mano la mossa si fa da sola quando è la prima
  permessa nell'ordine delle regole (il riempimento dei posti vuoti di Otto/Quadrato, il Re di
  Strigoli). Poiché conta l'ordine, una regola *prima* di una «automatica» la blocca finché ha
  mosse: per riempire tutti i posti vuoti prima di cercare le coppie la regola di
  riempimento va **sopra** quella delle coppie.
* **Sorgente carta_e_sopra**: si muove una carta scoperta qualsiasi insieme a tutte quelle che
  la coprono, anche se non sono in ordine; la condizione riguarda solo la carta più bassa del
  gruppo (Yukon, Scorpion).
* **Condizione costruzione**: una regola sola per i modi di costruire meno comuni, descritti
  nel parametro. Prima il verso (``scende``, ``sale`` o ``su_o_giu``), poi quello che serve:
  ``stesso_seme``, ``stesso_colore``, ``colori_alterni``, ``seme_diverso``, ``rotazione:cfqp``
  (i semi si susseguono in quell'ordine), ``passo:3`` (di tre in tre), ``giro`` (dopo il Re
  torna l'Asso), ``massimo:13``, ``base:2``, ``non_su:K``. Per esempio ``scende,stesso_colore``
  (Whitehead). Su una pila vuota è falsa: si unisce con ``o`` a ``zona_vuota``.
* **Apertura delle basi**: ``valore_delle_basi`` e ``seme_delle_basi`` (il valore o il seme lo
  sceglie la prima carta; ``valore_basi_avviate`` vale solo se una base c'è già),
  ``base_unica`` (due basi per seme), ``base_in_sequenza`` (Precedence), ``apre_a_colori``
  (Colours), ``apre_colonna_basi`` (Moojub), ``osmosi``. ``colore_diverso`` alterna i colori
  sopra la carta di arrivo. La distribuzione ``re_sulle_prime`` posa un Re sulle prime pile
  di una zona a più pile.
* **Carte scelte e distribuzioni particolari**: lo schema ``scelte`` mette sul tavolo carte
  precise (``5`` tutte quelle di quel valore, ``A:*`` una di seme qualsiasi, ``K:p`` proprio
  quella); ``in_fondo`` porta i valori indicati in fondo alle pile; ``per_pila_distinte`` non
  ripete un valore nella stessa pila; ``fino_a`` e ``becco`` servono a Penguin; con
  ``n_carte`` la scritta ``1>basi`` manda quei valori in un'altra zona.
* **Mazzo ridotto**: nel campo «Senza» si scrivono i valori da togliere (``Q,K``), o solo alcune
  carte, con i semi dopo i due punti (``J:cq,A:cq``: niente Fanti e Assi rossi).
* **Avventure con le carte**: un contatore ``punti(20:20)`` tiene i punti vita (partenza e massimo)
  e la fine ``punti_a_zero`` fa perdere quando arrivano a 0. Le regole li cambiano con il vincolo
  ``punti``: ``punti:vita=-valore`` toglie il valore della carta, ``+valore`` lo dà, ``-differenza``
  toglie solo quanto supera la prima carta della pila di arrivo (un mostro contro l'arma).
  ``punti_volte:1`` vale una volta sola, finché un'altra regola non «azzera» il conto. ``deboli``
  limita l'arma già usata, l'effetto ``sostituisce`` mette l'arma nuova al posto della vecchia e
  ``nei_vuoti:3`` apre la stanza dopo. «Valori in punti» (``A=14``) dice quanto vale una carta
  quando non è il suo rango, «Genere» mette il gioco nel filtro giusto dell'elenco.
* **Jolly**: il campo «Jolly» ne aggiunge al mazzo il numero scritto. Un jolly non ha seme, colore
  né valore: dove può andare lo dice la condizione ``jolly``, di solito unita con «o» a quella
  normale (``adiacente_rango`` o ``jolly``: Thieves). Nelle regole si scrive ``JO``.
* **Una scelta comune a tutte le basi**: con ``ordine_comune`` le basi accettano i valori in
  qualsiasi ordine, ma lo stesso per tutte (Genesis); con il vincolo ``verso_comune`` salgono o
  scendono tutte nello stesso verso (The Little Corporal).
* **Coperte e scoperte alternate**: ``alternate`` nella colonna «Coperte» della distribuzione
  (Trillium).
* **Pile che agiscono su altre**: con ``riempi_da_destra`` una colonna vuota prende le carte
  scoperte di quella accanto (Moving Left); con ``bloccata_da:celle`` una cella occupata blocca
  la colonna con lo stesso numero (Flipper).
* **Pile sovrapposte**: con ``sovrapposte:3+4+5`` le pile sono in file una sopra l'altra, e ognuna
  si scopre quando le due che la coprono sono vuote; ``posti_arrivo:1+2+3`` dice quali posti vuoti
  si riempiono (Guardian).
* **Basi con passi diversi**: nella condizione costruzione ``passo:posto``,
  ``passo:zona=marcatori``, ``fino:K``, ``fino_posto``, ``stessa_posizione``.
* **Distribuzione giocata**: con ``apre_o_continua`` le carte si danno una alla volta come
  mossa e intanto si può giocare (Salic Law, Intrigue).
* **Ridistribuzioni**: nel parametro di una mossa ``tutta(zona)`` si scrivono ``giri:2``
  (quante volte), ``inverso`` (pile dall'ultima alla prima), ``ordine`` (senza mescolare),
  ``per:3`` (mazzetti da 3). Sulla mossa dal tallone ``mescola`` rimescola il nuovo tallone
  ed ``extra:2>riserva`` mette carte anche in un'altra pila. Le condizioni
  ``tallone_vuoto`` e ``a_turno`` servono alle riserve che si scoprono alla fine e alla
  distribuzione giocata a giro; nella costruzione ``sequenza:K.1.J`` dà un ordine qualsiasi.
* **Vincoli delle regole**: dopo una barra, in fondo al parametro, si scrive quando o dove
  la regola vale, per esempio ``tutte | vuote:tallone+riserva``. Le voci sono:
  ``vuote:``, ``restano:``, ``volte:N``, ``mai:``, ``dopo:regola=N``, ``restano_giri:regola``,
  ``turno:N``,
  ``fine_turno:``, ``mai_di_fila``, ``max:N``, ``min:N``, ``da_max:N``, ``carte:N``,
  ``a_sinistra``, ``semi:``, ``posti:``, ``finche:``, ``riserva_vicina:``, ``verso_fisso``,
  ``dopo_completa:``, ``dopo_prima_completa``, ``sotto_le_basi:``,
  ``valore_basi_o_completa:``, ``prima_se_vuota:``, ``porta:N``.
* **Griglie e adiacenze**: i vincoli ``trapunta:8``, ``rovesciata:``, ``estremi``, ``corta``
  dicono quali carte sono libere; ``adiacenti:5``, ``di:3``, ``birilli:`` quali gruppi valgono;
  ``accanto:13`` e ``labirinto`` che cosa entra in un vuoto (risultati ``fuori_fila`` e
  ``fuori_labirinto``). La condizione ``blocco_somma`` scarta carte vicine con una data somma.
* **Punteggi**: i risultati ``somma_cime``, ``fuori_torre``, ``punti_poker`` e ``punti_cribbage``
  misurano quanto manca alla vittoria. I vincoli ``solo:``, ``in_serie:``, ``contato:``,
  ``vicina:`` e ``a_vuoto:`` e la condizione ``tra_uguali`` servono alle regole che li accompagnano.
* **Gruppi e sequenze particolari**: i vincoli ``ordine:``, ``figura_e_somma:``, ``diversi`` e
  ``per_colore:``; le distribuzioni ``quante`` (lunghezze date) e ``di_mezzo`` (scambio della
  carta di mezzo).
* **Distribuzioni particolari**: i vincoli ``sotto_libera:`` e ``catena:``; gli effetti ``nuova_riga``,
  ``semina`` ed ``esilio``; le distribuzioni ``in_base``, ``con_basi`` ed ``esilio``.
* **Giochi particolari**: i vincoli ``indicata:``, ``in_linea:``, ``buchi:``, ``non_a_posto:``,
  ``scambio:`` e ``sostituibile:``; gli effetti ``cribbage``, ``cerca_reale`` e ``scambia_re``; la
  distribuzione ``doppio``; i risultati ``punti_mancanti`` e ``coperte_o_fuori_posto``; la coppia
  che apre insieme una base.
* **Risultato fuori_base**: ``fuori_base(riga_due:2,riga_tre:3)`` conta le carte che non sono
  in una pila partita dal valore della sua zona (Devil's Grip).
* **Zona «sistemate»** (casella nella scheda Tavolo): le carte della zona non contano più tra
  le carte rimaste. Serve per le basi che non sono una per seme (due per seme, o senza
  distinzione di seme) e per il Buco nero.
* **Serie lasciate sul tavolo**: risultato ``fuori_serie(colonne)`` (carte fuori da una serie
  completa Re→Asso dello stesso seme) con la condizione di vittoria ``risultato_zero``.
  Con ``fuori_serie(colonne:colori_alterni)`` le serie sono a colori alterni, con
  ``fuori_serie(colonne:qualsiasi_seme)`` il seme non conta.
* **Condizione stessa_riga_o_colonna**: per coppie (o gruppi) presi da una zona ``griglia``;
  le carte devono stare nella stessa riga o colonna. Il parametro ``colonne:5`` dice quanto è
  larga la griglia.
* **Condizione stesso_seme_senza_assi**: come ``stesso_seme``, ma gli Assi non si possono
  eliminare (Aces Square: alla fine devono restare i quattro Assi).
* **Effetto compatta**: dal tallone a una ``griglia``, le carte scorrono in alto a sinistra e
  i posti in fondo si riempiono. È una mossa a scelta; nella partita a mano ha il pulsante
  *Compatta* (tasto M).
* **Effetto porta_al_posto**: per le file di carte (zona ``file_aperte``, sorgente
  ``ogni_carta(zona)``, destinazione ``fuori_gioco``, parametro ``+N``). La carta scelta esce
  e quella che sta N posti più a destra prende il suo posto (Accordion: una pila va sulla
  vicina di sinistra, ``+1``, o sulla terza a sinistra, ``+3``). Nella partita a mano si
  indica la carta da coprire.
* **Condizione nessuna_altra_mossa**: la regola vale solo se le precedenti non hanno mosse
  (per esempio *pescare dal tallone solo quando nessuna carta del tavolo è giocabile*, Golf e
  TriPeaks).
* Due condizioni si possono unire con ``e`` / ``o``.

L'elenco completo con le definizioni è in :doc:`wizard_formato`.

2.5 Fine partita
~~~~~~~~~~~~~~~~

Le condizioni di **vittoria** e di **sconfitta**: per esempio ``zona_vuota`` (una zona
svuotata), ``basi_complete``, ``n_carte_rimaste``, ``nessuna_mossa``. Se non scrivi nulla la
partita finisce quando non ci sono più mosse ed è vinta se il risultato è 0. Il **risultato**
(sezione Output della scheda 6) dice quanto vale una partita, con 0 = vittoria: ``carte_rimaste``
oppure ``carte_in(zona)`` (carte rimaste nelle zone indicate, per esempio ``carte_in(picchi)``).

2.6 Strategia
~~~~~~~~~~~~~

Il **modello BT** decide come il gioco sceglie la mossa:

* *Nessun BT*: gioco deterministico (``D_``), sceglie la prima mossa che porta a una posizione
  mai vista.
* *Look-ahead sulle regole del wizard (generico)*: gioco ``S_``, ricerca in avanti a profondità
  1…*Look-ahead Max*. È quello usato da tutti i giochi generati e confrontabile con altri
  motori (vedi :ref:`wizard-motori`).
* I modelli «hand-written» (Aces-up, Canfield, Cavadenti, Coppie/Piramide, Stella) riproducono
  i solutori dei giochi scritti a mano.

In questa scheda si impostano anche i **parametri** (modificabili nell'Analizzatore:
numero di partite (100 in partenza), look-ahead massimo, scelte di mazzo…) e le **statistiche** da mostrare
(vittorie, percentuale, media, deviazione standard, minimo, massimo).

2.7 Installa
~~~~~~~~~~~~

* **Controlla compatibilità** (F5): compila ed esegue il codice con gli stessi controlli di
  ``tools.verifica_struttura``; in caso di errore seleziona la riga nella scheda Codice.
* **Salva e installa** (Ctrl+S): scrive il file del gioco, con dentro il disegno del tavolo
  (``disegna_tavolo``), mette il file di prima in ``backup_giochi/`` ed esegue le verifiche. Il
  gioco compare subito nella lista, e la rigiocata usa subito il tavolo nuovo. Se il gioco è
  uno di quelli forniti con il programma nasce una tua copia, segnata ✎ nella lista:
  l'originale resta e si rimette con **Torna all'originale…** (clic destro).
* **Annulla ultima installazione** (menu Modifica): rimette il gioco com'era.
* **Copia il codice** (Ctrl+Maiusc+C).

----

3. Esempi svolti
----------------

Tutti gli esempi sono analisi in ``analisi/`` (finestra **Esempi → Esempi…**: carica nel wizard,
importa, esporta, salva il wizard come esempio, togli dall'elenco).

3.1 Klondike
~~~~~~~~~~~~

L'esempio completo, descritto passo per passo nella Guida del Wizard: colonne ``scala``,
basi per seme, tallone che ricicla. File ``analisi/S_Klondike_wiz.json``.

3.2 Golf e Golf a giro
~~~~~~~~~~~~~~~~~~~~~~

7 colonne da 5 carte scoperte, tallone e scarti. Zone: ``colonne`` (7 pile),
``tallone`` (``pila_coperta``), ``scarti`` (tipo ``scarti``). Distribuzione: ``per_pila`` 5 su
colonne, ``n_carte`` 1 su scarti, ``resto`` coperto sul tallone (16 carte). Mosse:

#. ``gioca_su_scarti``: da ``ogni_pila(zona)`` colonne a ``cima(zona)`` scarti, condizione
   ``adiacente_rango``;
#. ``pesca``: da ``cima(zona)`` tallone a ``cima(zona)`` scarti, condizione
   ``nessuna_altra_mossa``.

Fine: vittoria ``zona_vuota`` su colonne, sconfitta ``nessuna_mossa``; risultato
``carte_in(colonne)``. La variante «a giro» usa ``adiacente_rango_circolare``. File
``analisi/S_Golf_wiz.json`` e ``analisi/S_Golf_a_giro_wiz.json``.

3.3 TriPeaks e TriPeaks a giro
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Come Golf, ma le carte stanno in una zona ``tripeaks`` (distribuzione ``tripeaks`` con 4 file:
3, 6, 9 e 10 carte) e la sorgente della prima mossa è ``esposta(zona)``. Una carta si libera
quando le due che la coprono sono state tolte; le carte ancora coperte sono disegnate girate,
sia nella rigiocata sia in «Gioca una partita…». File ``analisi/S_TriPeaks_wiz.json`` e
``analisi/S_TriPeaks_a_giro_wiz.json``.

3.4 Scoundrel
~~~~~~~~~~~~~

Un'avventura con le carte: mostri, armi e pozioni in un sotterraneo. Mostra i punti vita, l'arma
che si consuma e il pulsante per fuggire. File ``analisi/S_Scoundrel_wiz.json``.

----

4. Esporta in Wizard: partire da un gioco esistente
----------------------------------------------------

Con il tasto destro su un gioco della lista → **Esporta in Wizard…** (Ctrl+E) il wizard si
riempie con le regole del gioco: i giochi generati dal wizard tornano interi (la riga
``# WIZARD-CONFIG`` in fondo al file), quelli scritti a mano danno solo parametri, zone, output
e mazzo.

Mentre il gioco si carica (mezzo secondo o poco più) la **riga di stato** in fondo alla finestra
principale mostra la fase in corso con una barra di avanzamento; a fine caricamento resta
«gioco caricato nel wizard» (✕ per toglierla).

L'esportazione copia anche il **builder del gioco originale**: finché la spunta
*Disegna il tavolo come il gioco esportato* (scheda 2 Tavolo) è attiva, il tavolo generato è
identico a quello dell'originale e il Designer fa solo da riferimento. Per cambiare il tavolo
bisogna togliere la spunta (si toglie da sola se modifichi il Designer o il tipo/numero di pile
di una zona).

4.1 Procedura: fare un gioco nuovo da uno esistente
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Esempio: Quadrato ricavato da Otto.

#. Tasto destro sul gioco → **Esporta in Wizard…**.
#. Scheda **2 Tavolo**: togli la spunta «Disegna il tavolo come il gioco esportato».
#. Sistema le zone: numero di pile (una griglia 3×3 ha 9) e, nel **Designer tavolo**,
   posizione e dimensione di ogni zona; per la griglia colonne e righe nelle proprietà.
#. Scheda **3 Distribuzione**: il passo «resto» mostra quante carte restano.
#. Scheda **4 Mosse**: controlla l'ordine delle regole (vedi *Effetto automatica*).
#. Scheda **7 Installa**: **Salva e installa**. Il gioco è subito nella lista.

.. tip::
   La partita a mano disegna il tavolo dalle zone del gioco e non dal builder: se quella è
   giusta e la rigiocata no, il builder è ancora quello vecchio.

----

5. Analisi del gioco (file JSON) e Claude
-----------------------------------------

Un gioco si può descrivere con un file **analisi del gioco** (formato ``analisi-solitario`` v1):
mazzo, zone, distribuzione, mosse, fine partita e strategia, più le **assunzioni** (ciò che le
regole non dicono) e le **regole non esprimibili**. Il formato è in :doc:`wizard_formato`
(``docs/formato_analisi_gioco.md``, generato dal wizard: si rigenera con
``.venv/bin/python -m ui.analisi_gioco --doc``).

L'IA è facoltativa, e non deve essere Claude: :ref:`ia-facoltativa`.

Per far scrivere un'analisi a Claude: **Aiuto → Analizza un nuovo gioco con l'IA** spiega
la procedura (allegare il documento del formato, copiare la richiesta, mettere il link o il
testo delle regole). Con Claude Code aperto nel progetto basta chiedere «analizza <LINK> e
aggiungilo agli esempi». Poi:

#. controllare con ``.venv/bin/python -m ui.analisi_gioco analisi/<nome>.json``;
#. caricarla (**Esempi → Esempi…** → *Carica nel wizard*): «Cosa resta da fare» deve essere
   vuoto o contenere solo le regole non esprimibili;
#. *Controlla compatibilità*, *Salva e installa* e giocare qualche partita: una percentuale di
   vittorie 0 o 100 di solito indica una regola sbagliata.

Per riprendere un gioco già analizzato ci sono **Esempi → Importa da database…** (``Ctrl+I``,
le analisi di tutti i giochi) e **Importa da esempio…** (gli esempi). Si apre un elenco: nella
casella in alto si scrive il nome, anche solo in parte, e l'elenco si restringe; Invio
importa il gioco scelto. **Altro file…** apre un file che non è nell'elenco. In alto, al centro
della barra dei menu, restano in evidenza il nome del gioco e il file aperto.

.. _assunzioni:

Le assunzioni
~~~~~~~~~~~~~

Nella scheda *Assunzioni* ogni voce ha un numero e può essere di tre tipi:

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - Che cosa si vede
     - Che cosa succede
   * - casella **Sì**
     - Togliendo la spunta si risponde «No» e il gioco **cambia da solo**: mosse,
       distribuzione, parametri o tavolo. Sotto la voce è scritto che cosa cambia.
       Rimettendo la spunta si torna com'era.
   * - casella **Accettata**
     - Non si sa da soli quale sia il contrario. Togliendo la spunta si scrive che cosa succede
       nel gioco vero: diventa un avviso in «Cosa resta da fare» e alimenta la richiesta di
       correzione.
   * - **Nota**
     - È solo un'informazione (per esempio «la pagina non dice quando si perde»): non c'è niente
       da accettare.

Il numero è **verde** con «Sì» o «Accettata», **rosso** con «No»; per le note resta senza colore.
Se il «No» cambia il numero di colonne o di pile, il tavolo si ridisegna restando sulle stesse
file; quando le colonne verticali diventano file orizzontali in due gruppi, quello di sinistra è
a specchio.

Un «No» rifà le mosse a partire dal gioco com'era: le ritoccature a mano fatte dopo un altro
«No» vanno perse. Per giocare a mano la variante si usa *Simulazione tavolo*, oppure *Salva e
installa*, che **sostituisce il gioco installato** con la variante.

Per correggere una voce «Accettata»: togli la spunta, scrivi cosa succede nel gioco vero e premi
«Correggi l'analisi con l'IA…». **Solo questo passo richiede una IA** (la chat scelta in
Opzioni, o Ollama): trascini nella chat l'unico file proposto, incolli la frase, copi la
risposta nella finestra e premi «Importa la risposta». Il resto è automatico: la risposta
viene verificata e caricata nel wizard e, in sfondo, ``tools.regressione_wizard`` controlla
che le altre analisi generino gli stessi giochi (l'esito arriva in una finestra). «Salva e
installa» resta un tuo passo.

----

6. Problemi frequenti
---------------------

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Sintomo
     - Causa e rimedio
   * - Il tavolo della rigiocata è quello del gioco da cui ho esportato
     - La spunta «Disegna il tavolo come il gioco esportato» era attiva: toglila, ridisegna e
       reinstalla.
   * - Alla fine della rigiocata il tavolo è vuoto
     - Al termine della rigiocata di una partita vinta la scheda mostra anche la posizione
       finale (colonne vuote): il pulsante ``|◀`` riporta all'inizio.
   * - Nella rigiocata le zone si sovrappongono quando la finestra è piccola
     - Il builder è stato generato prima della correzione: ricarica il gioco con «Esporta in
       Wizard…», «Salva e installa». I builder nuovi non stringono le distanze oltre
       il punto in cui le zone si toccherebbero (il tavolo si scorre).
   * - Gli slot vuoti si riempiono solo in parte
     - Una regola sopra quella di riempimento («automatica») ha ancora mosse e la blocca:
       sposta il riempimento in cima all'elenco delle mosse.
   * - Il passo «resto» mostra un numero strano
     - È calcolato con il mazzo predefinito; con il mazzo a scelta 40/52 cambia a seconda del
       mazzo. Per fissarlo usa ``n_carte``.
   * - Una condizione o un effetto è segnato ``# DA COMPLETARE``
     - Il wizard non sa generarlo: lo trovi in «Cosa resta da fare»; si completa a mano nel
       file del gioco dopo l'installazione (il wizard rigenera da zero, quindi non
       reinstallare dopo le modifiche a mano).
   * - Percentuale di vittorie 0 o 100
     - Quasi sempre una regola o un'assunzione sbagliata: gioca a mano qualche partita.
