.. _database:

Database Solitari
=====================

Il database raccoglie i solitari elencati nella pagina di Wikipedia
`List of solitaire games <https://en.wikipedia.org/wiki/List_of_solitaire_games>`_.
Per ogni gioco conserva il nome, la descrizione nel formato del wizard, il file JSON
dell'analisi e se è codificabile col wizard. I giochi che coincidono con uno già presente
sono indicati e non si analizzano. Nessun gioco si installa da solo.

Si usa da **Strumenti → Database Solitari** (la stessa spiegazione è in
**Aiuto → Database Solitari**) oppure da terminale. I dati stanno in
``database_giochi/`` (si cambia in **Opzioni → Percorsi…**).

.. _ia-facoltativa:

L'intelligenza artificiale è facoltativa
----------------------------------------

**Claude non è obbligatorio e non è nemmeno consigliato.** Nella finestra compare per primo perché
chi ha scritto il programma ha già un abbonamento, ma non c'è motivo di farne uno per questo.

Analisi, statistiche, gioco a mano, confronto dei motori, wizard e tutti i giochi forniti
funzionano senza nessuna IA. Un'IA serve solo a leggere le regole di un solitario nuovo e a
scriverle nel formato del wizard. Si può fare in cinque modi:

.. list-table::
   :header-rows: 1
   :widths: 30 34 36

   * - Modo
     - Costo
     - Che cosa serve
   * - A mano, nel :doc:`wizard`
     - nessuno
     - niente: è la strada normale
   * - Con la chat di un'IA qualsiasi
     - di solito basta un account gratuito
     - copiare la richiesta e la risposta
   * - Ollama, sul proprio computer
     - nessuno
     - un computer adatto
   * - Gemini, in automatico
     - gratuito entro un limite giornaliero
     - una chiave di Google
   * - Claude Code, in automatico
     - compreso in un abbonamento a pagamento, di cui consuma i limiti
     - Claude Code installato, con l'accesso fatto

Chi non usa Claude può ignorare **Analizza selezionati**, **Analizza i prossimi** e la colonna
**%C**, oppure scegliere Gemini in **Opzioni → Analisi automatica con**. Senza Claude Code questi
comandi mostrano solo un messaggio. L'unica funzione legata a Claude Code è **Modifica Wizard**,
che cambia il codice del programma: riguarda chi lo sviluppa.

Qualunque IA si usi, tranne Ollama, il testo delle regole viene inviato a quel servizio. E può
sbagliare: il gioco va sempre provato a mano.

Fonte dei giochi
----------------

L'elenco dei nomi si prende di norma da Wikipedia. In **Opzioni → Fonte dei giochi…** si può
indicare un'altra pagina web: ogni sito è fatto a modo suo, perciò in questo caso è Claude a
riconoscere i nomi dei solitari fra i link della pagina (consuma un po' del piano). Si
aggiungono solo i nomi che mancano; quelli già nel database restano come sono. Lasciando il
campo vuoto si torna a Wikipedia.

Nuovo gioco
-----------

**Nuovo gioco con IA** analizza un solitario qualsiasi: si scrivono il nome e il link
delle regole, oppure si incolla il testo se il sito non si apre. È la procedura di *Aiuto →
Analizzare un nuovo gioco con Claude* fatta in automatico: analisi, controllo del formato e
prova del gioco. L'installazione si fa poi con **Installa…**.

Con **più giochi selezionati** (per esempio tutti quelli del filtro «installabili», con
``Ctrl+A``) **Installa…** li installa di seguito. Dopo ogni installazione fa i controlli del
gioco: quello che non li supera viene tolto e **resta installabile**, e finisce nel rapporto
con il motivo. I giochi non codificabili non si installano in blocco: si scelgono da soli e si
forza l'installazione. Da riga di comando: ``installa "Yukon" "Scorpion"`` o ``installa --tutti``.

I comandi della finestra stanno in un pannello a lato, che **Sposta a destra** / **Sposta a
sinistra** (in fondo) cambia di posto, scelta ricordata. Sono nei riquadri **Elenco** (ricerca
e filtro), **Gioco selezionato**, **Analisi** e **Wizard**. In alto, nella riga dei menu, il
menu **File** ha **Aggiorna elenco**, **Archivio…**, **Backup ora** e **Recupera…**, poi c'è
**Aiuto**; a destra si vede quale IA fa le analisi automatiche e quale quella della chat, e
**Cambia IA…** apre le stesse scelte del menu Opzioni. La finestra si apre abbastanza alta da
mostrare tutto il pannello senza barra di scorrimento. In basso la riga di stato mostra l'operazione in corso e, se i giochi sono più d'uno, l'avanzamento.

Modifica a mano
---------------

**Modifica…** (o il doppio clic sulla riga) cambia i campi del gioco scelto: fonte,
codificabile, coincidenza con un gioco presente, nota della colonna «Vedi» (per esempio
«No regole», tolta da una nuova analisi o da una nuova fonte), «Analizzato da», ``%C``, note, errore e
descrizione. Il nome non si cambia. La **Fonte** è un collegamento (indirizzo web o titolo di
un articolo di Wikipedia) oppure un **testo scritto a mano**, salvato in
``database_giochi/pagine/``: la prossima analisi legge quello. Una fonte scelta a mano non
viene sovrascritta da **Aggiorna elenco**. Cambiare la descrizione non tocca il file di analisi.

Per i giochi presi da un libro il programma indica solo la fonte, non il testo delle regole. La
descrizione e l'analisi ci sono; per rifare l'analisi le regole vanno prima incollate con
**Modifica…**.

**Elimina…** toglie dal database i giochi selezionati, dopo conferma. I file di analisi e i
giochi installati restano, e **Aggiorna elenco** non rimette i nomi eliminati. Prima di
eliminare si salva un backup del database.

**Archivia…** accantona i giochi selezionati (anche più di uno) senza eliminarli: escono
dall'elenco, **Aggiorna elenco** non li rimette e **Archivio…** li mostra, da riportare nel
database scegliendone uno o più.

**Backup ora** salva una copia del database nella cartella «Backup del database dei solitari»
(Opzioni → Percorsi…; si vede anche in File → File salvati…). **Recupera…** riporta nel
database uno o più giochi, a scelta multipla, di un backup oppure dell'elenco dei giochi già
eliminati. Un gioco che c'è già si sostituisce con la scheda del backup solo dopo conferma, e
prima se ne fa un altro backup. Le copie non si cancellano da sole.

Comandi
-------

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Comando (``.venv/bin/python -m tools.database_giochi …``)
     - Cosa fa
   * - ``estrai``
     - Scarica l'elenco dei nomi, senza perdere le analisi fatte.
   * - ``elenco [--filtro codificabili]``
     - Mostra i giochi del database.
   * - ``mostra "Yukon"``
     - Tutti i dati di un gioco, con la descrizione.
   * - ``nuovo "Nome" --link https://…``
     - Aggiunge un gioco da un link (o ``--file regole.txt``) e lo analizza.
   * - ``analizza "Yukon"``
     - Analizza uno o più giochi; ``--prossimi 5`` o ``--tutti`` per quelli mancanti.
   * - ``modifica-wizard "Aces Square"``
     - Scrive in un file il prompt per estendere il wizard a un gioco non codificabile.
   * - ``analizza-wizard "Aces Square"``
     - Fa valutare la modifica del wizard e salva l'analisi nel database.
   * - ``installa "Yukon"``
     - Aggiunge all'Analizzatore un gioco analizzato.

L'analisi si può interrompere: ogni gioco è salvato appena finito e si riparte da lì.
I giochi che portano alla pagina di Wikipedia di un altro gioco si analizzano solo se
chiesti per nome.

Consumo del piano
-----------------

Durante l'analisi la riga del gioco in lavorazione è evidenziata (la tabella la segue) e il
pannello a destra mostra i messaggi; alla fine, nello stesso pannello, compare il risultato.

Il campo **Analizzato da** (colonna della tabella) dice quale IA ha fatto l'analisi: Claude
Code con il modello, Gemini con il suo modello, oppure la chat usata (per esempio
«DeepSeek (chat)»). Per un'analisi importata da terminale si indica con ``--ia``.

Prima e dopo ogni analisi il pannello mostra la percentuale già usata del limite
di 5 ore (e di quello settimanale). La differenza si salva nel database, nel campo ``%C``,
ed è la colonna **%C** della tabella. Si riferisce sempre all'analisi salvata: resta vuota
se l'ha fatta un'altra IA, e un tentativo non riuscito non la cambia.

È un numero intero: un'analisi leggera può risultare ``0``. Se mentre l'analisi gira usi
Claude per altro, anche quel consumo finisce nel conto. Il campo resta vuoto per le analisi
vecchie, se il consumo non si può leggere o se il limite si azzera durante l'analisi.
Leggere la percentuale non consuma nulla.

Giochi non codificabili
-----------------------

Il pulsante **Modifica Wizard** fa due cose, in due momenti:

1. la prima volta l'assistente IA legge il progetto, senza cambiare nulla, e valuta se e come
   estendere il wizard. Prompt e analisi restano salvati nel database;
2. dalla volta dopo l'analisi non si ripete: si esegue la modifica in un terminale, dove ogni
   cambiamento ai file va confermato.

Prima di partire dice quale assistente userà, o avvisa se non è disponibile.

**Analisi Wizard** rilegge, copia e salva prompt e analisi in ogni momento, anche se il gioco
non è installato. Non serve Claude: un'analisi ottenuta da un altro assistente si salva con
``importa-analisi-wizard "Aces Square" analisi.md``.

La modifica vera è scrittura di codice: la può fare Claude, un altro assistente o un
programmatore, ma non il programma da solo.

Accesso a Claude
----------------

L'analisi usa il comando ``claude`` (Claude Code). Se compare il messaggio
``Not logged in · Please run /login``, l'analisi non è partita perché il comando non è
ancora collegato al tuo account: non si è rotto niente e non è stato consumato nulla.
L'accesso si fa una volta sola:

1. apri un terminale ed esegui il comando ``claude``, con il percorso scritto nel messaggio;
2. scrivi ``/login`` e premi Invio;
3. scegli l'accesso con **l'abbonamento Claude** (non «Console» o «API») e conferma nel
   browser;
4. chiudi con ``/exit`` e rilancia l'analisi.

Quanto costa
------------

Con l'abbonamento **non si paga niente in più**: le analisi
`consumano i limiti d'uso del piano
<https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan>`_.
Si paga a consumo se si accede con l'account Console (API), se è impostata la variabile
``ANTHROPIC_API_KEY`` o se è attivo l'uso extra oltre i limiti del piano.

Analizzare tutti i giochi consuma parecchio: conviene procedere a gruppi di 5. Se si
raggiunge il limite l'analisi si ferma e si rilancia più tardi.

Analisi automatiche gratuite con Gemini
---------------------------------------

Al posto di Claude Code si può usare l'API di Google, che ha un piano gratuito:

1. crea una chiave su `aistudio.google.com/apikey <https://aistudio.google.com/apikey>`_;
2. scegli **Opzioni → Analisi automatica con → Gemini (API gratuita)** e incolla la chiave
   (si cambia poi con **Chiave Gemini…**);
3. usa **Analizza selezionati** o **Analizza i prossimi** come sempre.

Il piano gratuito ha un limite di richieste al giorno: quando è raggiunto l'analisi si ferma
e si rilancia più tardi. Un modello «flash-lite» permette più richieste ma sbaglia di più.
La colonna %C resta vuota. Nel piano gratuito Google può usare ciò che invii per migliorare i
suoi modelli. La chiave è salvata in chiaro in ``impostazioni.json``, solo su questo
computer.

Con un account gratuito
-----------------------

L'analisi automatica non funziona, perché il piano gratuito non comprende Claude Code.
Si fa con la chat di claude.ai, pochi giochi al giorno. La chat può essere anche di
un'altra IA (Gemini, ChatGPT, Le Chat, DeepSeek): si sceglie in **Opzioni → IA per la
chat** e il pulsante **Apri…** prende il suo nome. Per un'IA che non c'è, **Aggiungi
un'IA…** chiede nome e indirizzo della chat (e **Togli un'IA aggiunta** la leva).

Scegliendo **Ollama (locale)** il modello gira sul tuo computer, gratis e senza limiti: serve
`Ollama <https://ollama.com>`_ con almeno un modello scaricato. Nella finestra si sceglie il
modello e si preme **Chiedi a Ollama**, senza copiare niente. La richiesta è lunga: un modello
piccolo, o un computer senza scheda grafica adatta, può metterci molto e sbagliare.

1. seleziona un gioco e premi **Analizza via chat IA** (per un gioco nuovo: **Nuovo gioco
   con IA** → **Con la chat…**);
2. premi **Apri claude.ai** e trascina nella chat il riquadro col nome del file: la
   richiesta si allega (se non va, **Apri la cartella** e allegala da lì). Poi **Copia la
   frase**, incollala accanto al file e invia;
3. copia tutta la risposta di Claude, incollala nella finestra e premi
   **Importa la risposta**.

I controlli sono gli stessi dell'analisi automatica: se la risposta non va bene compare il
motivo, da copiare nella chat perché la corregga. Anche l'elenco preso da un sito diverso da
Wikipedia si può leggere con la chat (**File → Aggiorna elenco** → **Chat**). La modifica del
wizard invece richiede Claude Code o un programmatore.

**Cerca regole via chat IA** serve quando la pagina del gioco non dà le regole. Si usa come
sopra: la richiesta contiene il formato dell'analisi e chiede all'IA per la chat di cercare le
regole in rete (nella chat deve essere attiva la ricerca; con Ollama non si può). La risposta
è il solito oggetto JSON con in più ``fonte``, l'indirizzo della pagina letta, che diventa la
**Fonte** del gioco: conviene aprirla e controllare che parli davvero di quel gioco. Se l'IA
risponde ``{"regole_trovate": false}`` il database non cambia.

Da terminale gli stessi passi sono ``richiesta "Accordion"`` e
``importa "Accordion" risposta.json``.

*Informazioni su costi e piani verificate il 10 dicembre 2026: possono cambiare.*
