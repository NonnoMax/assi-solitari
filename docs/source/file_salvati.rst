File salvati
============

**File → File salvati…** (``Ctrl+O``) raccoglie tutti i file scritti
dall'Analizzatore e dai suoi strumenti, sia quelli che salvi tu (statistiche,
mazzi, esportazioni) sia quelli creati da soli (report e backup).

A sinistra ci sono i tipi di file con il loro numero; a destra l'elenco, dal più
recente, con la ricerca per nome. Sotto l'elenco c'è l'anteprima: le tabelle per
i CSV, il testo formattato per i report Markdown, il testo semplice per il resto;
per un backup, i file che contiene e le differenze rispetto a quelli di oggi.

Dove stanno
-----------

I file non stanno nella cartella del programma ma in quella dei dati:
``~/.local/share/AnalizzatoreSolitari`` (su Windows ``%APPDATA%\AnalizzatoreSolitari``), o
``dati`` accanto al programma nella versione portatile, cioè quando accanto a ``main.py`` c'è
un file ``portatile.txt``. Lavorando dalla cartella di sviluppo (quella con ``.git``) restano
nella cartella del progetto.

**File → Importa dati da un'altra cartella…** copia qui preferenze, partite, note, database,
backup, esportazioni e giochi modificati di un'altra copia dell'applicazione. Gli originali
non cambiano; se un dato c'è già ed è diverso chiede prima di sostituirlo e ne conserva una
copia. Al primo avvio la finestra è proposta da sola.

Tipi di file
------------

Ogni tipo ha una cartella propria, che si cambia in **Opzioni → Percorsi…**.

.. list-table::
   :header-rows: 1
   :widths: 20 27 28 25

   * - Tipo
     - Cartella predefinita
     - Chi lo scrive
     - Che cosa puoi farne
   * - Statistiche esportate
     - ``esportazioni/statistiche``
     - Scheda Statistiche, menu del tasto destro
     - Vederle in tabella, copiarle in un foglio di calcolo
   * - Grafici delle frequenze
     - ``esportazioni/grafici``
     - Scheda Frequenze, menu del tasto destro
     - Vedere le immagini, i dati in tabella; copiarli o aprirli con un altro programma
   * - Mazzi salvati
     - ``esportazioni/mazzi``
     - Scheda Partita, finestra del mazzo → «Salva su file»
     - **Gioca a mano**, **Rivedi nella scheda Partita**
   * - Confronti dei motori BT
     - ``esportazioni/confronti_bt``
     - «Confronta motori BT» → salva; ``tools.confronta_bt``
     - Vederli in tabella, copiarli
   * - Piani di confronto
     - ``esportazioni/piani_confronto``
     - Fine di un «Piano confronto motori BT» (report e CSV)
     - Leggere il report, aprire il CSV in tabella
   * - Database delle partite
     - ``database_partite``
     - Partite a mano e analisi avviate dalla finestra principale
     - Consultarlo e cancellarne i record: :doc:`database_partite`
   * - Analisi esportate
     - ``esportazioni/analisi``
     - Wizard ed Esempi → Esporta
     - **Apri nel Wizard**, **Aggiungi agli Esempi**
   * - Richieste per l'IA
     - ``esportazioni/richieste_ia``
     - Database Solitari → Salva
     - **Copia e apri la chat**
   * - Report degli strumenti
     - ``giochi_new``
     - ``tools.migra_giochi``
     - Leggerli, copiarli
   * - Bozze dei tavoli
     - ``giochi_new/tableau``
     - ``tools.builder_tableau``
     - Leggerle, copiare il codice
   * - Backup dei giochi
     - ``backup_giochi``
     - Installazione, disinstallazione, cambio di motore
     - **Annulla l'installazione**, **Ripristina il gioco**,
       **Ripristina il motore di prima**
   * - Backup delle correzioni
     - ``backup_correzioni``
     - «Correggi struttura…»
     - **Annulla le correzioni**
   * - Dati sostituiti importando
     - ``backup_importazione``
     - File → «Importa dati da un'altra cartella…», per i file che c'erano già
     - Rivederli; per rimetterli si copiano a mano al loro posto
   * - Backup delle docstring
     - ``giochi_bak``
     - ``tools.genera_docstrings``
     - **Ripristina il file**
   * - Database Solitari
     - ``database_giochi``
     - Strumenti → Database Solitari
     - Aprire il database, aprire un'analisi nel wizard,
       copiare una richiesta

Azioni comuni
-------------

* **Copia**: quello che si vede nell'anteprima; le tabelle si incollano in un
  foglio di calcolo.
* **Apri con…**: apre il file con il programma del sistema.
* **Salva una copia…**: copia il file dove vuoi.
* **Apri cartella**: nel gestore dei file.
* **Cestina…**: sposta nel cestino del sistema, dopo conferma. Il database dei
  solitari non si può cestinare da qui.

Ripristinare da un backup
-------------------------

Ogni ripristino chiede conferma, ed è disponibile solo quando non rischia di
cancellare altro lavoro; il pulsante spento dice perché nel suggerimento.

* Un backup già usato (annullato, ripristinato o confermato) si può solo
  consultare.
* L'**installazione** si annulla solo se i file non sono cambiati dopo.
* La **tua copia** di un gioco fornito, tolta con «Torna all'originale…», si rimette con
  «Ripristina il gioco».
* Un gioco disinstallato si ripristina solo se non è già di nuovo installato.
* Il **motore** di prima si rimette solo se il file del gioco non è cambiato dopo.
* Delle **correzioni** si annullano per prime le più recenti di ogni gioco.
* Ripristinando un backup delle **docstring**, il file di oggi viene prima
  salvato accanto al backup.

Mazzi salvati
-------------

Il file di un mazzo è un testo leggibile; l'ultima riga (``# MAZZO-JSON: …``)
dice di quale gioco è e con quali parametri, e serve a rigiocarlo. I file
salvati con versioni precedenti non l'hanno: si possono leggere ma non rigiocare.

File salvati prima
------------------

Statistiche, confronti, piani e bozze scritti quando non c'erano le cartelle
separate (nella cartella del progetto o in ``giochi_new``) restano dove sono e
compaiono nell'elenco con «vecchia posizione».

Cambiare una cartella
---------------------

In **Opzioni → Percorsi…** ogni tipo ha la sua riga, con «Sfoglia…» e
«Predefinita». Cambiando la cartella di un backup l'applicazione propone di
spostarci i backup che ci sono già. Per gli altri tipi i file restano dove
sono. Le scelte valgono anche per i comandi da terminale.
