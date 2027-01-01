.. _wizard-motori:

Confrontare i motori di ricerca
===============================

Un **motore** è il modo in cui il computer sceglie la mossa. Le regole del gioco non cambiano:
cambia chi gioca. Lo stesso solitario, sugli stessi mazzi, può passare da nessuna vittoria a una
su dieci solo cambiando motore, quindi la percentuale di un gioco strategico va sempre letta
insieme al motore che l'ha prodotta.

I giochi forniti usano il **motore standard** (GIO), tranne ``S_Aces_up_wiz`` (TUR) e
``S_Accordion_wiz`` (BEF): lo dice il campo **Motore** nei parametri. Cercare quello migliore per un solitario è una delle cose che il programma permette
di fare a te.

Si confrontano i giochi ``S_…_wiz``, cioè strategici e costruiti con il wizard.

Come si fa
----------

#. Scegli il gioco nell'elenco e apri **Strumenti → Confronta motori BT…** (``Ctrl+B``).
#. Spunta i motori. In partenza ce ne sono alcuni di tipo diverso; si cambiano in **Opzioni →
   Motori del confronto…**. Il tasto destro sull'elenco li spunta o li toglie tutti. Tieni sempre
   **GIO**, che è il metro di paragone.
#. Scegli i **mazzi** (20 in partenza), il **primo seme** e la **profondità**, cioè quante mosse
   avanti guardare.
#. Premi **Avvia**. Ogni motore, a ogni profondità, gioca **gli stessi mazzi**: le differenze
   vengono solo dal modo di scegliere la mossa.
#. Leggi la tabella e la frase sotto (:ref:`leggere-confronto`).
#. Se il risultato è convincente, **Installa nel gioco** rende quel motore il predefinito delle
   analisi di quel gioco.

Un esempio vero: Golf
---------------------

**Prima prova, 30 mazzi**, profondità 1, primo seme 0. Serve a scartare.

.. list-table::
   :header-rows: 1
   :widths: 16 14 20 25 25

   * - Motore
     - Vinte
     - Carte rimaste
     - Secondi a partita
     - Meglio / pari / peggio
   * - GIO
     - 0
     - 9,47
     - meno di 0,01
     - riferimento
   * - BTR
     - 0
     - 7,83
     - 0,01
     - 14 / 11 / 5
   * - TUR
     - 0
     - 7,47
     - 0,02
     - 14 / 11 / 5
   * - MCA
     - 2
     - 4,30
     - 0,23
     - 25 / 4 / 1
   * - PRI
     - 0
     - 9,47
     - meno di 0,01
     - 0 / 30 / 0

Che cosa se ne ricava:

* **PRI**, che non ragiona affatto, fa esattamente come **GIO**. In Golf guardare una sola mossa
  avanti non serve a niente.
* **MCA** lascia meno della metà delle carte ed è l'unico che vince. Con 30 mazzi, però, 2
  vittorie contro 0 possono essere un caso.
* **BTR** e **TUR** migliorano un po'.

**Verifica, 200 mazzi nuovi**: primo seme 1000, con GIO e i candidati rimasti.

.. image:: _static/schermate/confronto_motori.png
   :alt: Il confronto su Golf con 200 mazzi: GIO 0 vinte, BTR 2, MCA 19

MCA vince 19 mazzi su 200 (9,5%), GIO nessuno. Tutte e 19 le differenze vanno nella stessa
direzione, e il programma conclude che la differenza è **significativa**.

La frase avverte anche del prezzo: MCA è decine di volte più lento. Qui vuol dire due decimi di
secondo a partita, cioè tre minuti e mezzo per 1 000 partite: accettabile. In un gioco lungo lo
stesso rapporto può voler dire ore.

.. _leggere-confronto:

Leggere i risultati
-------------------

.. list-table::
   :header-rows: 1
   :widths: 28 72

   * - Colonna
     - Come leggerla
   * - Vinte, % vinte
     - Il risultato più importante, se il gioco si vince almeno qualche volta.
   * - Carte rimaste medie
     - 0 è la vittoria, più basso è meglio. Conta soprattutto nei giochi che non si vincono quasi
       mai, dove le vittorie non distinguono i motori.
   * - Carte rimaste nelle perse
     - Quanto lontano si ferma quando perde.
   * - Posizioni per mossa
     - Quanto lavoro fa il motore. Non dice se gioca bene.
   * - Secondi per partita
     - Moltiplicali per le partite che vuoi giocare.
   * - Memoria MB
     - Una stima. **Misura il picco di memoria** dà il valore vero, ma rallenta 2–3 volte.
   * - Meglio / pari / peggio
     - Mazzo per mazzo rispetto alla **prima riga**: su quanti mazzi lascia meno, tante o più
       carte. «178 / 17 / 5» è un vantaggio netto; «60 / 80 / 60» è un pareggio.

La riga **★** è la scelta migliore: più vittorie, a parità meno carte rimaste, a parità meno tempo.
Da sola non basta: qualcuno arriva sempre primo, anche per caso. Per questo sotto c'è la frase
che la confronta con GIO:

* **differenza significativa**: è molto improbabile che dipenda dalla fortuna. Si può installare.
* **può essere dovuta al caso**: servono più mazzi, oppure si tiene il motore che c'è.

La frase conta i mazzi vinti da uno solo dei due motori (test di McNemar): i mazzi vinti da
entrambi, o da nessuno, non dicono chi è più bravo.

La scheda **Mazzo per mazzo** mostra ogni singolo risultato. Un doppio clic apre quel mazzo in
:doc:`partita_a_mano` con quel motore, per vedere dove le due partite si separano.

Quanti mazzi usare
------------------

.. list-table::
   :header-rows: 1
   :widths: 15 45 40

   * - Mazzi
     - A cosa servono
     - Differenza di vittorie che di solito si distingue dal caso
   * - 20–30
     - Scartare i motori scarsi o troppo lenti
     - Solo enormi, circa 25–30 punti
   * - 100–200
     - Scegliere il motore
     - Circa 10 punti
   * - 500–1 000
     - Decidere tra due motori molto vicini
     - Circa 4–6 punti

Sono stime: dipendono da quanto spesso i due motori danno esiti diversi. Conviene procedere come
nell'esempio:

#. **30 mazzi** con tutti i motori che interessano;
#. **200 mazzi** con i 2 o 3 migliori e GIO, **cambiando il primo seme**. Su mazzi nuovi non si
   premia chi è stato solo fortunato nella prima prova.

Tempo e profondità
------------------

.. list-table::
   :header-rows: 1
   :widths: 25 45 30

   * - Se raddoppiano…
     - Tempo
     - Memoria
   * - i mazzi
     - Circa il doppio
     - Quasi uguale
   * - i motori
     - Dipende da quali si aggiungono: alcuni sono molto più lenti
     - Conta il più pesante
   * - la profondità
     - Spesso molto più del doppio
     - Spesso molto di più

Per stimare la durata si fa una prova con 20 mazzi e si moltiplica. Una profondità maggiore non
gioca sempre meglio: se da 1 a 2 non cambia nulla, è inutile provare 4.

I motori
--------

Per quasi tutti la profondità conta le mosse; per TUR conta le pescate.

.. list-table::
   :header-rows: 1
   :widths: 9 41 50

   * - Sigla
     - Come sceglie la mossa
     - Quando usarlo
   * - **GIO**
     - Guarda avanti N mosse e prende il punteggio migliore.
     - Il riferimento, veloce. Non vede il vantaggio delle mosse di preparazione.
   * - **BTO**
     - Come GIO, ma prova prima le mosse migliori e si ferma alla vittoria.
     - Quasi sempre gli stessi risultati di GIO.
   * - **BTR**
     - Come BTO, e in fondo gioca una continuazione veloce.
     - Quando servono mosse di preparazione. Costa poco.
   * - **BTN**
     - Come BTO, ma non guarda mai le carte coperte del tallone.
     - Per percentuali da giocatore vero, se **Sbircia il tallone** è acceso.
   * - **BTS**
     - Come BTO, senza ricordare le posizioni già viste.
     - Solo per misurare quanto fa risparmiare la memoria.
   * - **TUR**
     - Esplora tutto quello che si può fare prima di pescare.
     - Giochi a turni, come Aces up. Lento se i turni sono lunghi.
   * - **IDD**
     - Profondità 1, 2, 3… finché ha tempo.
     - Giochi con poche mosse alla volta: guarda molto lontano.
   * - **BEA**
     - A ogni livello tiene solo le 5 posizioni migliori.
     - Per vedere lontano a costo fisso. Può scartare la strada giusta.
   * - **BEF**
     - Segue sempre la posizione più promettente.
     - Soluzioni lunghe, se il punteggio non inganna.
   * - **RIS**
     - Cerca fino alla fine della partita, entro un limite di posizioni.
     - Per farsi un'idea del massimo raggiungibile. Lento e pesante.
   * - **MCA**
     - Per ogni mossa gioca a caso alcune partite e conta come finiscono.
     - Quando il punteggio dice poco, come in Golf. Lento.
   * - **UCT**
     - Come MCA, ma insiste sulle mosse promettenti.
     - Alternativa a MCA. Lento.
   * - **NMC**
     - Partite a caso dentro partite a caso.
     - Tra i più forti nei solitari, e tra i più lenti.
   * - **ROL**
     - Per ogni mossa gioca il resto della partita prendendo sempre la mossa più redditizia.
     - Semplice e solido, per esempio in Klondike.
   * - **PIM**
     - Immagina 4 talloni possibili e fa la media.
     - Per guardare oltre la pescata senza sbirciare.
   * - **PRI**
     - Nessun ragionamento: la prima mossa nuova, nell'ordine delle regole.
     - Riferimento. Se un motore non lo batte, la ricerca non serve.
   * - **CAS**
     - Una mossa a caso.
     - Riferimento minimo.

Sbirciare o no
--------------

**Sbircia il tallone** e **Sbircia gli scarti** (nella finestra e nel menu Opzioni) fanno
conoscere al computer carte che un giocatore non vede o non ricorda. Le percentuali salgono, ma
rispondono a un'altra domanda: *quanto si potrebbe vincere sapendo le carte*. Confronta fra loro
solo prove fatte con le stesse opzioni.

Installare un motore
--------------------

**Installa nel gioco** (``Ctrl+I``) usa la riga selezionata, o la ★ se non ce n'è una. Da quel
momento le analisi del gioco usano quel motore, e se è il migliore del confronto il nome prende la
stella ★ nell'elenco. La profondità non si fissa: l'analisi prova come sempre i livelli da 1 a
**Look-ahead Max**.

Si torna indietro installando **GIO**, oppure da **File → File salvati…**, tra i backup dei
giochi. Per provare un motore una volta sola senza installarlo c'è il campo **Motore** nei
parametri.

Più giochi insieme
------------------

**Strumenti → Piano confronto motori BT** fa giocare i motori scelti a tutti i solitari spuntati, uno
dopo l'altro, in background. Alla fine produce un unico report con la scelta migliore di ogni
gioco e la classifica generale.

Dal report, **Installa i motori migliori…** elenca i giochi in cui un motore ha battuto GIO. Sono
già spuntati quelli in cui la differenza è **sicura** e il motore è al massimo 10 volte più lento.
Il criterio è più severo di quello della singola finestra, perché tiene conto di quanti motori si
sono provati: più se ne provano, più è facile che uno vada bene per caso. Un motore come MCA in
Golf, più lento di così, si trova nell'elenco ma va spuntato a mano.

Sui mazzi di un'analisi
-----------------------

Dopo un'analisi, **Motori sul mazzo…** rigioca con più motori i mazzi notevoli (vinta, migliore,
peggiore). Risponde a una domanda precisa: *questo mazzo era perso o l'ha giocato male il
computer?*

Da terminale
------------

Dalla cartella di sviluppo::

    .venv/bin/python -m tools.confronta_bt S_Golf_wiz --profondita 1 --partite 200 --seme 1000

``--motori gioco,montecarlo`` sceglie i motori e ``--elenco`` ne mostra i nomi. Come funzionano nel
dettaglio è scritto in ``docs/meccanismi_BT.md``.
