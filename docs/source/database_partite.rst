.. _database-partite:

Database Partite
================

**Strumenti → Database Partite** (``Ctrl+P``) è la memoria del programma: conserva le partite
che giochi a mano, quelle che salvi per rigiocarle e tutte le analisi. Serve a ritrovare un
risultato senza rifarlo e a mettere a confronto più solitari.

Da non confondere con il :doc:`database`, che è l'elenco dei solitari di Wikipedia.

Che cosa si registra
--------------------

Si registra tutto da solo, tranne le partite salvate.

.. list-table::
   :header-rows: 1
   :widths: 24 38 38

   * - Tipo
     - Quando
     - Che cosa resta
   * - Giocate a mano
     - Dalla prima mossa, anche se lasci la partita a metà.
     - Data, mazzo, esito, mosse e risultato (di solito le carte rimaste).
   * - Salvate
     - Quando premi **Salva partita** (``Ctrl+S``) mentre giochi.
     - L'ordine di tutte le carte e i parametri, per rigiocarla dall'inizio.
   * - Analisi automatiche
     - Alla fine di ogni **Avvia analisi** e di ogni gioco di un piano di analisi. Un'analisi
       fermata conserva i livelli già calcolati ed è segnata «interrotta».
     - Le statistiche di ogni livello di look-ahead, i parametri, il seme e il grafico delle
       frequenze.

Una partita salvata che rigiochi a mano conta come una partita nuova. Non si registrano invece le
partite riviste nella scheda *Partita*, i confronti fra motori e i comandi da terminale. Le partite e
le analisi fatte con la versione web sul tuo computer entrano nello stesso database.

Nella versione web senza programma ogni visitatore ha un database suo: vedi
:ref:`database-partite-web`.

Una partita a mano in cui il computer ha fatto delle mosse, con **Gioca automaticamente**, da quel
momento non può più risultare vinta da te.

La finestra
-----------

In alto c'è una riga per ogni gioco che ha almeno un record: quante partite hai giocato e vinto,
quante ne hai salvate, quante analisi hai fatto e quando è stata l'ultima attività. Un clic
sull'intestazione **Gioco** o **% vinte** ordina la tabella, un secondo clic inverte il verso.

Scegliendo un gioco, le quattro schede in basso mostrano i suoi record:

* **Giocate a mano**: le tue partite, dalla più recente.
* **Analisi automatiche**: una riga per livello di look-ahead. Se l'analisi ciclava sui
  ribaltamenti, accanto al livello c'è ``R`` con il loro numero.
* **Frequenze**: il grafico dei risultati di un'analisi, ridisegnato senza rigiocare le partite. Si
  sceglie dalla tendina, oppure con un doppio clic sulla riga dell'analisi. Il tasto destro sul
  grafico lo esporta.
* **Salvate**: un doppio clic, o **Rigioca la partita salvata**, la riapre sul tavolo.

.. tip::
   Per rifare un'analisi identica, clic destro sulla casella **Seme** → *Copia cella*
   (``Ctrl+C``), poi incolla il numero in **Seme dei mazzi**, con gli stessi parametri.

Nell'elenco della finestra principale, i filtri **Eseguite** mostrano solo i giochi già giocati a
mano o già analizzati, o quelli che mancano.

.. _piano-analisi:

Confrontare più solitari: il piano di analisi
---------------------------------------------

*Fra questi solitari, quale riesce di più?* Per rispondere bisogna analizzarli tutti allo stesso
modo. Lo fa **Strumenti → Piano analisi partite…**, che li gioca uno dopo l'altro in background:

#. dai un'**etichetta** al piano: è il nome con cui lo ritroverai;
#. scegli **partite per gioco** (100), **motore** (GIO) e **look-ahead massimo** (2). Se fra i
   giochi ce n'è qualcuno con i ribaltamenti, si può ciclare anche su quelli;
#. spunta i giochi. L'elenco contiene quelli che passano i filtri; c'è anche la ricerca per nome;
#. premi **Avvia in background**. Se serve, un riquadro segnala i giochi con altri parametri
   (restano quelli predefiniti) e quelli che non usano motore o look-ahead: conferma per partire.

L'avanzamento è nella riga di stato in basso, da cui si può fermare. Alla fine, da lì si apre il
database già filtrato sul piano.

Tutti i giochi del piano usano lo stesso seme, quindi quelli con lo stesso numero di carte giocano
gli stessi mazzi. Con un'etichetta già usata, le nuove analisi si aggiungono a quel piano.

Leggere un piano
~~~~~~~~~~~~~~~~

Scegliendo un piano nel filtro in alto, la tabella cambia: per ogni gioco compare la sua ultima
analisi, con il livello di look-ahead che ha vinto di più.

.. image:: _static/schermate/database_partite.png
   :alt: Il Database Partite filtrato su un piano di sei giochi, ordinati per percentuale di vittorie, con il grafico delle frequenze di quello scelto

Nell'esempio sei giochi hanno giocato 100 partite ciascuno, con il motore standard a look-ahead 1.
Tre avvertenze per leggerlo bene:

* **Guarda l'intervallo, non solo la percentuale.** FreeCell è al 13% (7,8–21,0) e TriPeaks al 12%
  (7,0–19,8): con 100 partite sono pari. TriPeaks e Golf (0,6–7,0), i cui intervalli si toccano appena,
  sono invece quasi certamente diversi.
* **È la bravura del computer, non la difficoltà del gioco.** FreeCell, per un buon giocatore,
  riesce quasi sempre: qui il motore standard guarda una sola mossa avanti. Vedi
  :doc:`confronto_motori`.
* **La media** è il risultato medio, spesso le carte rimaste. Si confronta solo fra giochi che
  misurano la stessa cosa con lo stesso mazzo.

**Fuori da ogni piano**, nello stesso filtro, mostra solo le analisi lanciate una per una.

Ripetere un piano
~~~~~~~~~~~~~~~~~

Con un piano scelto nel filtro, **Ripeti con altri parametri** riapre la finestra del
piano con gli stessi giochi già spuntati, le stesse scelte e un'etichetta nuova. Si cambia quello
che interessa, per esempio il motore, e poi si confrontano i due piani. I giochi non più
installati restano fuori.

Cancellare
----------

* **Elimina i record selezionati** (``Canc``) toglie le righe scelte nella scheda aperta. Di
  un'analisi si eliminano insieme tutti i livelli.
* **Elimina i record del gioco…** toglie tutto quello che riguarda il gioco scelto.
* **Elimina tutto…** svuota il database.

Chiedono sempre conferma e **non si possono annullare**. Gli ultimi due non tengono conto del
filtro: anche guardando un piano solo, cancellano pure le partite a mano, quelle salvate e le
analisi degli altri piani.

Dove sta il file
----------------

È un file solo, ``partite.db``, nella cartella ``database_partite`` dei tuoi dati
(:ref:`dove-stanno-i-dati`); il percorso è scritto in alto nella finestra. Copiarlo, a programma
chiuso, basta per averne una copia di sicurezza. La cartella si cambia in **Opzioni → Percorsi…**, e
**File → Importa dati da un'altra cartella…** lo porta da un'altra copia del programma.
