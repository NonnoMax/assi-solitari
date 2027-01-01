Menu, opzioni e scorciatoie
===========================

File
----

.. list-table::
   :header-rows: 1
   :widths: 36 12 52

   * - Voce
     - Tasto
     - Che cosa fa
   * - File salvati…
     - ``Ctrl+O``
     - Tutto quello che il programma ha scritto: :doc:`file_salvati`.
   * - Importa dati da un'altra cartella…
     -
     - Copia qui i dati di un'altra copia del programma.
   * - Esci
     - ``Ctrl+Q``
     -

Strumenti
---------

.. list-table::
   :header-rows: 1
   :widths: 36 12 52

   * - Voce
     - Tasto
     - Che cosa fa
   * - Wizard Nuovo Gioco…
     - ``Ctrl+N``
     - Costruisce un solitario nuovo: :doc:`wizard`.
   * - Wizard gioco selezionato
     - ``Ctrl+E``
     - Apre nel wizard il gioco scelto.
   * - Confronta motori BT…
     - ``Ctrl+B``
     - :doc:`confronto_motori`.
   * - Piano confronto motori BT
     -
     - Lo stesso confronto su più giochi, in background.
   * - Piano analisi partite…
     -
     - Analizza più giochi con le stesse scelte, in background: :ref:`piano-analisi`.
   * - Database Solitari
     -
     - L'elenco dei solitari di Wikipedia, da analizzare e installare: :doc:`database`.
   * - Database Partite
     - ``Ctrl+P``
     - Le partite giocate a mano, quelle salvate e le analisi fatte: :doc:`database_partite`.
   * - Log operazioni…
     - ``Ctrl+L``
     - Le operazioni ordinate in ogni finestra. Serve a collaudare il programma.
   * - Esporta note…
     -
     - Raccoglie in un file le note scritte sui giochi.
   * - Disinstalla gioco selezionato…, Ripristina gioco disinstallato…
     -
     - Toglie un gioco dall'elenco, o lo rimette.

Opzioni
-------

.. list-table::
   :header-rows: 1
   :widths: 36 64

   * - Voce
     - Che cosa fa
   * - Lingua
     - Italiano o English; vale dal riavvio. Finché non la scegli è quella del computer: inglese se
       il computer non è in italiano.
   * - Percorsi…
     - La cartella di ogni tipo di file.
   * - Tema e colori…
     - Cinque temi pronti, con i singoli colori modificabili e un controllo della leggibilità.
   * - Filtri giochi…
     - Quali giochi mostrare nell'elenco.
   * - Motori del confronto…
     - Quali motori sono spuntati all'apertura del confronto.
   * - Fonte dei giochi…, Analisi automatica con, IA per la chat
     - Riguardano il :doc:`database`.
   * - Semi dei giochi a 1, 2 o 3 semi
     - Con quali semi si disegnano i giochi che non li usano tutti e quattro. Le regole non
       cambiano.
   * - Numero di carte su tutte le pile
     - Scrive su ogni pila quante carte ha. Spento, solo dove si vede la sola carta in cima.
   * - Autore dei tuoi giochi…
     - Il nome scritto nei giochi che crei o modifichi.
   * - Effetti speciali nella partita a mano
     - Le animazioni delle carte.
   * - Sbircia il tallone
     - Acceso, il computer conosce l'ordine delle carte coperte del tallone. Le percentuali
       diventano ottimistiche.
   * - Sbircia gli scarti
     - Acceso, il computer ricorda le carte del pozzo sotto quella in cima.

Le due opzioni «Sbircia» riguardano i giochi ``S_…_wiz`` e valgono ovunque: simulazioni,
suggerimenti, gioco automatico e confronti. Sono spente in partenza.

Aiuto
-----

.. list-table::
   :header-rows: 1
   :widths: 36 64

   * - Voce
     - Che cosa fa
   * - Scopo… (``F1``)
     - A cosa serve il programma, in una pagina.
   * - Analizza un nuovo gioco con l'IA
     - Come far scrivere a un'IA le regole di un solitario, da importare nel wizard. Va bene
       qualsiasi IA, e si può farne a meno: :ref:`ia-facoltativa`.
   * - Database Solitari
     - Come si analizzano i giochi del database, e quanto costa.
   * - Documentazione (Sphinx)…
     - Questa guida.
   * - Scrivi all'autore…
     - Prepara un messaggio con un errore, una regola sbagliata o un'idea: :ref:`scrivi-autore`.
   * - Autore e versione…
     - La versione e la cartella dei dati in uso.

Il **Solitario del giorno**, che sceglie un gioco a caso, è il dado in cima all'elenco dei giochi; nella
pagina web è **🎲 Solitario del giorno**, in fondo alla barra.

Le scorciatoie della partita a mano sono in :doc:`partita_a_mano`, quelle del wizard in
:doc:`wizard`.
