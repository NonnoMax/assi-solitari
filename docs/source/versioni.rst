.. _versioni:

Le versioni: quale scegliere e come installarla
===============================================

Il programma si usa in tre modi. I giochi, le regole e i risultati sono gli stessi: a parità di
seme si giocano le stesse partite.

* **L'applicazione** è il programma completo, con le sue finestre, per Linux, Windows e Mac.
* **Il sito** è una pagina web pubblica: si apre e si usa, senza scaricare un programma. I giochi
  girano dentro il browser.
* **Il sito locale** è la stessa pagina, servita dal programma che hai sul computer.

.. list-table::
   :header-rows: 1
   :widths: 60 40

   * - Se vuoi…
     - Scegli
   * - provare, giocare a mano, costruire un solitario
     - il sito
   * - analisi con molte partite, piani lunghi, tutte le funzioni
     - l'applicazione
   * - usare il browser con la velocità e i dati dell'applicazione
     - il sito locale

Scaricare e installare
----------------------

* Il sito: https://nonnomax.github.io/assi-solitari/
* I file da scaricare: https://github.com/NonnoMax/assi-solitari/releases

Non c'è un vero programma di installazione: Python e le librerie sono già dentro i file da
scaricare, e per togliere tutto basta cancellarli.

**I file da scaricare non sono firmati digitalmente.** Il sistema può avvisare o bloccare il primo avvio: sei tu ad autorizzarli, e conviene scaricarli solo dall'indirizzo qui sopra.

.. list-table::
   :header-rows: 1
   :widths: 24 40 18 18

   * - Versione
     - File
     - Da scaricare
     - Serve
   * - Portatile per Windows
     - ``AnalizzatoreSolitari-<versione>-windows.zip``
     - circa 135 MB
     - Windows 10 (1809 o successivo) o 11, a 64 bit
   * - Portatile per Linux
     - ``AnalizzatoreSolitari-<versione>-linux.tar.xz``
     - circa 135 MB
     - Linux a 64 bit (x86_64)
   * - AppImage per Linux
     - ``AnalizzatoreSolitari-<versione>-x86_64.AppImage``
     - circa 145 MB
     - Linux a 64 bit (x86_64)
   * - Portatile per Mac con processore Apple
     - ``AnalizzatoreSolitari-<versione>-mac-arm64.tar.gz``
     - circa 130 MB
     - macOS 14.4 o successivo
   * - Portatile per Mac con processore Intel
     - ``AnalizzatoreSolitari-<versione>-mac-intel.tar.gz``
     - circa 135 MB
     - macOS 14.4 o successivo
   * - Sito
     - nessuno
     - circa 10 MB alla prima visita
     - un browser aggiornato e la connessione

**Portatile per Windows**

#. Fai clic destro sul file ``.zip`` → **Estrai tutto…**, in una cartella in cui puoi scrivere
   (per esempio Documenti). Aprire il programma dall'interno dello zip non funziona.
#. Nella cartella estratta fai doppio clic su **Avvia Analizzatore.bat**.
#. Se Windows avvisa che il programma non è riconosciuto, è perché non è firmato: *Ulteriori
   informazioni* → *Esegui comunque*.

**Portatile per Linux**

#. Estrai il file ``.tar.xz`` in una cartella in cui puoi scrivere.
#. Clic destro su **Avvia Analizzatore.sh** → *Esegui come programma*.

**AppImage per Linux**

#. Clic destro sul file → *Proprietà* → permetti l'esecuzione.
#. Doppio clic. Il file si può tenere dove si vuole.

**Portatile per Mac**

Il programma non è firmato, e il Mac di solito blocca quel che arriva da internet: se succede, va
autorizzato una volta sola. Una copia portata con una chiavetta è partita senza autorizzazioni.

#. Con un doppio clic sul file ``.tar.gz`` si estrae la cartella **AnalizzatoreSolitari**.
#. Apri **Terminale**, scrivi ``xattr -dr com.apple.quarantine`` seguito da uno spazio, trascina
   nella finestra la cartella e premi Invio.
#. Doppio clic su **Avvia Analizzatore.command**.

La versione per processore Intel non è ancora stata provata su un Mac.

**Sito**

Si apre l'indirizzo e basta. La prima visita prepara Python nel browser e richiede qualche secondo;
le successive sono più veloci.

**Sito locale**

Si avvia la stessa applicazione aggiungendo ``--web``, da un terminale aperto nella sua cartella:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Versione
     - Comando
   * - Portatile per Linux
     - ``"./Avvia Analizzatore.sh" --web``
   * - AppImage
     - ``./AnalizzatoreSolitari-<versione>-x86_64.AppImage --web``
   * - Portatile per Windows
     - ``python\python.exe programma\main.py --web``
   * - Portatile per Mac
     - ``"./Avvia Analizzatore.command" --web``
   * - Dal codice sorgente
     - ``.venv/bin/python main.py --web``

Il browser si apre su ``http://127.0.0.1:8421/``. La pagina risponde solo a questo computer e si
spegne con **File → Spegni**, oppure con ``Ctrl+C`` nel terminale.

Se qualcosa non parte, vedi :doc:`problemi`. Per passare a una versione nuova tenendo i propri dati,
vedi :ref:`dove-stanno-i-dati`.

.. _differenze-versioni:

Che cosa cambia
---------------

.. list-table::
   :header-rows: 1
   :widths: 37 21 21 21

   * -
     - Applicazione
     - Sito locale
     - Sito
   * - **Analizzare**
     -
     -
     -
   * - Analisi, statistiche, frequenze, rigiocata
     - sì
     - sì
     - sì
   * - Velocità
     - piena
     - piena
     - 3 volte più lento, 4 in Firefox
   * - Curve adattate, grafici da esportare
     - sì
     - no
     - no
   * - Piani di analisi
     - sì
     - sì, anche a pagina chiusa
     - sì, con la scheda aperta
   * - Confronto dei motori
     - sì
     - sì, dal piano di confronto
     - sì, dal piano di confronto
   * - Motori sul mazzo di un'analisi
     - sì
     - no
     - no
   * - **Giocare**
     -
     -
     -
   * - Partita a mano, suggerimenti, partite salvate
     - sì
     - sì
     - sì
   * - Effetti speciali
     - sì
     - sì
     - sì
   * - Gioco automatico
     - sì
     - no
     - no
   * - **Costruire**
     -
     -
     -
   * - Wizard, con Designer del tavolo
     - sì
     - sì
     - sì
   * - Dove finisce un gioco costruito
     - nell'elenco dei giochi
     - nel browser
     - nel browser
   * - Duplicare e disinstallare giochi, tornare all'originale
     - sì
     - no
     - no
   * - **Database Solitari**
     -
     -
     -
   * - Consultare, modificare, aprire nel wizard
     - sì
     - sì
     - sì
   * - Analisi delle regole con la chat di un'IA
     - sì
     - sì
     - sì; da soli si leggono solo i testi di Wikipedia
   * - Analisi automatica delle regole
     - sì, facoltativa: :ref:`ia-facoltativa`
     - no
     - no
   * - Backup e recupero
     - sì
     - no
     - no: «Torna a quello fornito…»
   * - **Dati e preferenze**
     -
     -
     -
   * - Dove stanno i dati
     - in una cartella
     - nella stessa cartella
     - nel browser
   * - Database Partite
     - sì
     - sì, lo stesso dell'applicazione
     - sì, da scaricare in un file
   * - Note sui giochi
     - sì
     - si leggono
     - no
   * - Tema, mazzo di carte, opzioni di gioco
     - sì
     - sì, valgono in quel browser
     - sì, valgono in quel browser
   * - File salvati, percorsi, importazione dei dati, log operazioni
     - sì
     - no
     - no
   * - Funziona senza connessione
     - sì
     - sì
     - no

Perché queste differenze
------------------------

**Il sito** non può avviare programmi né scrivere cartelle sul tuo computer. Mancano perciò
l'analisi automatica, i backup e i file salvati: al loro posto si scaricano file. Un visitatore non
può nemmeno cambiare il sito, quindi i giochi che costruisce restano nel suo browser.

**Il sito locale** potrebbe averle, ma usa gli stessi dati dell'applicazione, che è già sullo stesso
computer: per queste funzioni si apre quella.

Portare i propri dati da una versione all'altra
-----------------------------------------------

* **Dal sito all'applicazione, un gioco**: **Scarica** nel wizard, poi nell'applicazione **Esempi →
  Importa analisi gioco…**, sempre nel wizard.
* **Dall'applicazione al sito, un gioco**: si esporta l'analisi dal wizard e si apre con **File →
  Apri un gioco da file…**.
* **Dall'applicazione al sito, le partite**: nel Database Partite del sito, **Aggiungi da un file…**
  e si sceglie ``partite.db``.
* **Da una copia dell'applicazione a un'altra**: **File → Importa dati da un'altra cartella…**.
