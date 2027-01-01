Giocare a mano
==============

Doppio clic su un gioco dell'elenco, oppure tasto destro → **Gioca una partita…**. Serve a
divertirsi e, dopo aver costruito un gioco con il wizard, a controllare che le regole siano
quelle volute.

.. image:: _static/schermate/partita_a_mano.png
   :alt: Una partita a Klondike: il tavolo a sinistra, i pulsanti, i contatori e i riquadri a destra

Chiudendo la finestra (``Esc`` o la X) con una partita in corso il programma chiede conferma,
perché le mosse fatte andrebbero perse.

Muovere le carte
----------------

* **Trascina** una carta, o una sequenza prendendola dalla carta più in alto che vuoi spostare.
* **Doppio clic** manda la carta dove può andare.
* **Clic sul tallone** per pescare, e per ribaltare il pozzo quando il tallone è finito. Se la
  carta può andare su più pile, il clic la scopre e poi la si trascina su quella che si vuole.
  Dove il tallone dà una carta a ogni pila (Volpe Astuta), un clic le distribuisce tutte;
  trascinandole una alla volta si sceglie la pila.
* Le mosse che cambiano tutto il tavolo (mescolare, ridistribuire) hanno un pulsante sul tavolo e
  il tasto ``M``.

Se una mossa è vietata le carte tornano al loro posto e in basso si legge quale regola lo
impedisce. **Tasto destro → Mosse possibili** elenca le mosse permesse:
scegliendone una la si vede sul tavolo, con il perché. In Scoundrel dice anche con quanti punti vita
si resta. Nella versione web c'è anche il pulsante **Mosse possibili**.

I comandi
---------

.. list-table::
   :header-rows: 1
   :widths: 36 14 50

   * - Comando
     - Tasto
     - Che cosa fa
   * - Nuova partita
     - ``Ctrl+N``
     - Mescola un mazzo nuovo.
   * - Rigioca questo mazzo
     - ``Ctrl+R``
     - Ricomincia con le stesse carte.
   * - Salva partita
     - ``Ctrl+S``
     - Conserva il mazzo e i parametri, per rigiocarlo quando vuoi. Si riparte dall'inizio, non
       dal punto in cui eri.
   * - Partite salvate…
     - ``Ctrl+O``
     - Le partite salvate di questo gioco.
   * - Annulla mossa
     - ``Ctrl+Z``
     - Torna indietro di una mossa.
   * - Suggerisci
     - ``H``
     - Mostra la mossa che farebbe il computer.
   * - Finisci la partita
     - ``F``
     - Si accende quando la vittoria è sicura: fa da solo le mosse che restano. Si accende
       anche quando da un po' non si progredisce: cerca allora (fino a qualche secondo) se si
       può ancora migliorare. Se no, la partita è persa; se sì, evidenzia la prima mossa. Con
       troppe posizioni possibili, o con mosse a caso, non dà un verdetto.
   * - Aiuto: come si gioca
     - ``F1``
     - Le regole del gioco e i comandi della partita. In basso, accanto a **Chiudi**, la casella
       **Mostra voci inapplicabili** fa vedere anche le voci «non applicabile».

I pulsanti stanno in alto a destra: quelli senza testo dicono nome e tasto quando ci si passa
sopra con il mouse. Sotto ci sono i contatori.

Le opzioni
----------

Si aprono e si chiudono premendo **Opzioni**; il programma ricorda come le hai lasciate.

Compaiono solo quelle che riguardano il gioco.

* **Mazzo**: le immagini delle carte. **Carte**: 40 o 52, nei giochi che lo permettono.
* **Ribaltamenti** e **Con rimescolamento**: quante volte il pozzo torna tallone e se si mescola.
  Cambiandoli la partita ricomincia.
* **Auto: riempi i vuoti**: riempie i posti che per regola vanno riempiti subito.
* **Auto: mosse obbligate**: fa le mosse imposte dalle regole, quando non c'è da scegliere.

**Opzioni → Effetti speciali nella partita a mano** accende o spegne le animazioni.

Far giocare il computer
-----------------------

**Avvia** (``A``), accanto a **Gioco automatico**, continua la partita al posto tuo, scegliendo le mosse come nelle
simulazioni. Il riquadro **Gioco automatico** è chiuso: all'avvio si apre e **Avvia** diventa **Ferma**: nel
riquadro ci sono pausa, indietro, avanti, la velocità e le altre scelte. Intanto Suggerisci,
Annulla e Finisci sono spenti. Alla fine della partita, o premendo
**Ferma**, il riquadro si richiude.

Mentre gioca:

.. list-table::
   :header-rows: 1
   :widths: 14 86

   * - Tasto
     - Che cosa fa
   * - ``A``
     - Ferma: si torna a giocare a mano.
   * - ``P``
     - Pausa e ripresa.
   * - ``←``
     - Torna alla decisione precedente, con le mosse possibili e quella scelta.
   * - ``→``
     - Fa la mossa selezionata nella lista e si ferma alla decisione successiva.

**Passo passo** si ferma prima di ogni mossa e mostra le alternative con la loro valutazione.
**Esplorazione** fa vedere le posizioni che il computer prova. **Look-ahead** e **Motore**
si cambiano anche a partita in corso.

È il modo più diretto di capire perché un motore perde: dalla finestra dei confronti, il doppio
clic su un mazzo in *Mazzo per mazzo* lo apre qui con quel motore.

Che cosa resta registrato
-------------------------

Ogni partita conta dalla prima mossa e finisce nel :doc:`database_partite`, anche se la
lasci a metà. Se il computer ha fatto delle mosse, la partita non può più risultare vinta da te.

Altri solitari
--------------

Moltissimi altri solitari e varianti, che l'Analizzatore non conosce ancora, si possono trovare
e giocare con `PySolFC <https://pysolfc.sourceforge.io/>`__, un programma libero da installare,
o in rete: in italiano su `Solitalian <https://www.solitalian.it/>`__ e `Solitari con le carte
<https://solitariconlecarteit.com/>`__, in inglese su `Green Felt <https://greenfelt.net/>`__ e
`World of Solitaire <https://worldofsolitaire.com/>`__.

Chi ne scopre uno che manca può aggiungerlo come contributo: lo descrive nel :doc:`wizard` con
parole proprie, lo prova, salva la sua analisi (**Esempi → Esporta analisi gioco…**) e la manda
all'autore indicando la fonte delle regole (:ref:`scrivi-autore`).
