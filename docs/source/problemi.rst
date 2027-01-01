Problemi e domande frequenti
============================

Il programma non si apre
------------------------

* **Windows**: usa **Avvia con messaggi.bat**, che mostra l'errore. Controlla di aver estratto tutto
  il file zip, non solo il file di avvio.
* **Linux, «xcb-cursor» nel terminale**: manca una libreria di sistema. Su Ubuntu e Debian::

      sudo apt install libxcb-cursor0

* **AppImage, errore su FUSE**: avviala con ``--appimage-extract-and-run``.

Le percentuali cambiano a ogni analisi
--------------------------------------

È normale: i mazzi sono diversi. Con 100 partite due analisi dello stesso gioco possono distare
anche dieci punti. Per risultati stabili aumenta le partite; per rifare esattamente la stessa
analisi scrivi lo stesso **Seme dei mazzi**.

L'analisi è lentissima
----------------------

Riduci **Look-ahead Max**: ogni livello può costare molte volte il precedente. Poi controlla il
**Motore**: alcuni sono decine di volte più lenti di quello standard. **Stop** tiene i risultati
già calcolati.

Il gioco vince sempre 0% o 100%
-------------------------------

Per un gioco costruito da te, quasi sempre c'è una regola sbagliata: gioca qualche partita a mano.
Per un gioco fornito può essere solo difficile. Guarda quante carte restano e prova un altro
motore.

Un amico vince più del computer
-------------------------------

Può succedere. La percentuale è quella di quel motore a quel look-ahead, non il massimo possibile.
Vedi :doc:`confronto_motori`.

Ho modificato un gioco e voglio tornare indietro
------------------------------------------------

Tasto destro sul gioco → **Torna all'originale…**, se ha il segno ✎. Altrimenti **File → File
salvati… → Backup dei giochi**: ogni installazione, disinstallazione e cambio di motore ne lascia
uno.

Non trovo più un gioco nell'elenco
----------------------------------

Guarda se l'imbuto dei filtri è pieno (filtri attivi), poi **Strumenti → Ripristina gioco disinstallato…**.

I backup occupano troppo spazio
-------------------------------

In **File → File salvati…** seleziona quelli vecchi e premi **Cestina…**: finiscono nel cestino del
sistema. Senza un backup non si può più tornare a quella versione del gioco.

.. _scrivi-autore:

Ho trovato un errore, o ho un'idea
----------------------------------

**Aiuto → Scrivi all'autore…**, uguale nell'applicazione e nelle pagine web. Scegli di che cosa si
tratta, scrivi il messaggio e poi:

* **Prepara l'email** apre il tuo programma di posta con il messaggio già scritto;
* **Copia il testo** serve se leggi la posta nel browser, o se il programma di posta non invia: incollalo in un'email all'indirizzo
  indicato nella finestra;
* **Segnala su GitHub** apre la pagina già compilata. Serve un account e la segnalazione è pubblica;
  il pulsante compare quando la pagina delle segnalazioni è aperta.

Con **Un voto al programma** dai da una a cinque stelle. Il commento è facoltativo e fra i dati
tecnici ci sono solo la versione e il sistema. Il voto si manda come ogni altro messaggio.

Il programma non manda niente da solo: il messaggio parte solo quando lo invii tu.

Sotto il messaggio ci sono i **dati tecnici**: versione, sistema, gioco aperto, parametri e seme
dei mazzi, che permette di rifare la stessa partita. Puoi correggerli, o togliere la spunta per non
mandarli. Per averci anche il seme, fai prima l'analisi del gioco e poi apri la finestra.
