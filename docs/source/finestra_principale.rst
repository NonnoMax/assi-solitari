La finestra principale
======================

Da sinistra a destra: l'elenco dei giochi, le regole con i parametri, le schede dei risultati. In
fondo, la riga di stato.

L'elenco dei giochi
-------------------

I nomi dicono di che gioco si tratta:

* ``D_…`` deterministico: il giocatore non ha scelte, decide tutto il mazzo;
* ``S_…`` strategico: a ogni passo si sceglie una mossa;
* ``…_wiz`` costruito con il wizard. Solo i giochi ``S_…_wiz`` si possono giocare con motori
  diversi.

Accanto al nome può esserci un segno:

.. list-table::
   :header-rows: 1
   :widths: 12 88

   * - Segno
     - Significato
   * - ★
     - Le simulazioni usano il motore risultato migliore in un confronto (:doc:`confronto_motori`).
   * - ✎
     - Hai modificato un gioco fornito con il programma: si usa la tua copia.
   * - ✎⚠
     - Come sopra, ma nel frattempo l'originale è stato aggiornato.

**Cercare.** La lente apre un campo di ricerca: si scrivono una o più parole del nome. Finché c'è
una ricerca, i filtri non contano.

**Filtrare.** L'imbuto (o **Opzioni → Filtri giochi…**) mostra solo i giochi che interessano:
origine, tipo, genere (solitari o avventure con le carte), numero di mazzi, ribaltamenti, struttura del tavolo, con o senza note, già giocati
a mano, già analizzati. Dentro un gruppo basta una delle voci spuntate; un gruppo senza spunte non
esclude nulla.

**A caso.** Il dado è il **Solitario del giorno**: sceglie un gioco a caso dall'elenco.

**Doppio clic** apre una partita a mano. Il **tasto destro** offre:

.. list-table::
   :header-rows: 1
   :widths: 34 66

   * - Voce
     - Che cosa fa
   * - Gioca una partita…
     - Apre il tavolo per giocare a mano. Funziona anche durante un'analisi.
   * - Scrivi nota…
     - Un appunto sul gioco. **Strumenti → Esporta note…** le raccoglie tutte in un file.
   * - Duplica gioco
     - Ne fa una copia con il nome rinumerato, da modificare liberamente.
   * - Esporta in Wizard…
     - Apre il gioco nel wizard, per vederne le regole o cambiarle (``Ctrl+E``).
   * - Come costruirlo nel Wizard…
     - La guida, scheda per scheda, per rifare proprio quel gioco.
   * - Torna all'originale…
     - Solo sui giochi ✎: rimette quello fornito. La tua copia va in un backup.
   * - Disinstalla…
     - Toglie il gioco dall'elenco. Si rimette con **Strumenti → Ripristina gioco disinstallato…**.

Regole e parametri
------------------

In alto c'è la descrizione, uguale per tutti i giochi: mazzo, preparazione, mosse, vittoria e
assunzioni, cioè le scelte fatte dove le regole non erano chiare.

Le voci che per il gioco non hanno senso («non applicabile») sono nascoste, e con loro le sezioni
che non avrebbero altro. Per vederle si spunta **Mostra voci inapplicabili**, a destra del titolo.
La casella c'è anche sotto le regole della partita a mano, degli **Esempi** e del **Database
Solitari**: la scelta è una sola e il programma la ricorda.

Sotto ci sono i parametri. Cambiano secondo il gioco; i più comuni sono:

.. list-table::
   :header-rows: 1
   :widths: 34 66

   * - Parametro
     - Significato
   * - Partite
     - Quanti mazzi giocare: 100 in partenza per tutti i giochi.
   * - Look-ahead Max
     - Giochi ``S_``: quante mosse avanti guarda al massimo il computer. L'analisi si ripete per
       ogni livello da 1 a questo.
   * - Max ribaltamenti
     - Quante volte il pozzo torna tallone. La casella **fino a** ripete l'analisi per ogni valore.
   * - Seme dei mazzi
     - 0 = mazzi a caso. Con lo stesso seme si rigiocano gli stessi mazzi.
   * - Motore
     - Giochi ``S_…_wiz``: l'algoritmo che sceglie le mosse in questa analisi.
   * - Quando fermare la partita
     - Giochi ``S_…_wiz``: dopo quante mosse senza progressi pescare o arrendersi. Di solito non
       serve toccarlo.

**Avvia analisi** comincia, **Stop** ferma dopo la partita in corso e tiene i risultati già
calcolati.

Le schede dei risultati
-----------------------

**Log**
   Il riassunto a parole. In alto, **Correggi struttura…** serve solo a chi scrive giochi a mano.

**Statistiche**
   Una riga per livello di look-ahead, con la legenda sotto. Vedi :doc:`statistiche`.

**Frequenze**
   Quante partite sono finite con 0, 1, 2… carte rimaste.

   .. image:: _static/schermate/frequenze.png
      :alt: La scheda Frequenze: istogramma delle carte rimaste per due livelli di look-ahead, con le curve adattate

**Partita**
   La partita rigiocata. Si riempie premendo **Vinta**, **Migliore** o **Peggiore** sotto i
   parametri: sono i mazzi notevoli dell'ultima analisi.

   .. image:: _static/schermate/partita.png
      :alt: La scheda Partita: il tavolo di Golf durante una rigiocata, con i comandi in basso

Nella scheda Partita i pulsanti ``|◀ ◀ ▶ ▶|`` scorrono le mosse e **Auto** le fa passare da sole.
**Mazzo** mostra l'ordine delle carte, da copiare o salvare; **Gioca a mano** ti fa giocare lo
stesso mazzo; la tendina del motore lo rigioca con un altro algoritmo; **Realistiche** usa le
immagini delle carte.

**Allarga**, in alto a destra, dà alle schede tutta la larghezza.

La riga di stato
----------------

Dice che cosa sta succedendo in background: un piano di analisi, un piano di confronto, le analisi
del database. Da lì si ferma un lavoro o se ne apre il risultato. Passandoci sopra il mouse si
leggono le ultime notizie con l'ora.
