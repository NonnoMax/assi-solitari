.. _statistiche:

Statistiche e confronti
=======================

L'Analizzatore Solitari serve a **misurare** i solitari: si sceglie un gioco, il programma
gioca da solo migliaia di partite con mazzi mescolati a caso e dice quanto spesso il
solitario riesce, come finiscono le partite che non riescono e quanto conta saper giocare
rispetto alla fortuna del mazzo.

Si può anche giocare a mano, come spiega :doc:`partita_a_mano` (**tasto destro sul gioco → Gioca una
partita…**): serve a collaudare un gioco appena costruito con il wizard, a rigiocare i mazzi
trovati dall'analisi e a vedere come i diversi motori scelgono le mosse, o anche solo a passare
il tempo mentre un'analisi lunga è al lavoro.

Le domande a cui risponde
-------------------------

.. list-table::
   :header-rows: 1
   :widths: 55 45

   * - Domanda
     - Dove si trova la risposta
   * - Quanto spesso riesce questo solitario?
     - Scheda **Statistiche**: % vinte e intervallo di confidenza
   * - Quando non riesce, quante carte restano?
     - Schede **Statistiche** e **Frequenze**
   * - Quanto conta giocare bene?
     - Confronto fra i livelli di look-ahead
   * - Quanto cambia con un ribaltamento in più, o con un'altra regola?
     - Ciclo sui ribaltamenti; analisi ripetute con lo stesso seme
   * - Nei giochi a punti, quale soglia è ragionevole?
     - Ciclo sulle soglie
   * - Qual è il modo migliore di far giocare il computer?
     - **Confronta motori BT…** e **Piano confronto motori BT**
   * - Fra più solitari, quali riescono di più?
     - **Piano analisi partite…** e **Database Partite**

Un'analisi
----------

Si sceglie un gioco nell'elenco, si impostano i parametri e si preme **Avvia analisi**.
I giochi sono di due famiglie:

* **D_** (deterministici): il giocatore non ha scelte, il risultato dipende solo dal mazzo.
  La percentuale misurata è quella del solitario.
* **S_** (strategici): a ogni passo si sceglie una mossa. Il computer guarda avanti di un
  certo numero di mosse (*look-ahead*) e l'analisi si ripete per ogni livello, da 1 a
  **Look-ahead max**, sugli stessi mazzi. La percentuale misurata è quella di *quel modo di
  giocare*.

Oltre ai parametri propri del gioco (per esempio il numero di ribaltamenti del pozzo) ci sono:

* **Partite**: quanti mazzi giocare, 100 in partenza. Da questo dipende la precisione (vedi
  :ref:`quanto-fidarsi`).
* **Seme dei mazzi**: 0 sceglie a caso. Con lo stesso seme e gli stessi parametri si
  rigiocano gli stessi mazzi e si riottengono gli stessi risultati. Il seme usato è scritto
  nel Log e nella colonna **Seme**.
* **Motore** (giochi strategici del wizard): l'algoritmo di ricerca con cui giocare.
* **Quando fermare la partita** (giochi strategici del wizard): dopo quante mosse senza
  miglioramenti pescare o arrendersi.

Le statistiche
--------------

La scheda **Statistiche** ha una riga per ogni livello di look-ahead. Il suggerimento sul
titolo di ogni colonna ne spiega il significato; le colonne cambiano secondo il gioco.

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Colonne
     - Che cosa dicono
   * - Partite, Vinte, % Vinte
     - La stima della probabilità che il solitario riesca
   * - IC95 min, IC95 max
     - L'intervallo in cui sta, al 95%, la percentuale vera
   * - Partite ±2pt
     - Quante partite servirebbero per conoscerla entro ±2 punti
   * - Media, Std, Min, Max
     - Il risultato (di solito le carte rimaste) nelle **sole partite perse**
   * - Media tutte, Mediana tutte
     - Lo stesso su tutte le partite, con le vinte che contano 0
   * - Solo qui, Solo prec., Entrambi, p McNemar
     - Il confronto mazzo per mazzo con il livello precedente
   * - Tempo, Memoria MB, Motore, Seme
     - Quanto è costata l'analisi e come ripeterla

La scheda **Log** riassume le stesse cose a parole.

La distribuzione dei risultati
------------------------------

La scheda **Frequenze** mostra l'istogramma dei risultati: quante partite sono state vinte,
quante si sono fermate con 1 carta, con 2, e così via. Due solitari con la stessa percentuale
di vittorie possono essere molto diversi: in uno le partite perse si fermano a poche carte
dalla fine, nell'altro si bloccano quasi subito.

Nei giochi strategici c'è una serie per ogni livello di look-ahead (e per ogni numero di
ribaltamenti, nel ciclo), che si può mostrare o nascondere. La **curva della distribuzione
adattata** sovrappone a ogni serie la distribuzione che meglio approssima le partite perse
(Normale, Log-normale, Gamma, Weibull o Uniforme), con la sua equazione; il pulsante **Che
cosa vuol dire?** spiega parametri, R² e ΔAIC.

Per portare il grafico fuori dall'applicazione: spunta le serie da mostrare (per esempio un
solo look-ahead), trascina il riquadro delle equazioni dove non copre nulla e premi il
**tasto destro**. Si può copiare o salvare la pagina intera (titolo, legenda, grafico e
descrizione delle curve) o il solo grafico, in PNG, SVG o PDF, com'è sullo schermo; e i dati
delle barre con le partite attese dalla curva, negli appunti o in CSV. Lo stesso menu c'è
nella scheda Frequenze di **Strumenti → Database Partite**.

.. _quanto-fidarsi:

Quanto fidarsi di una percentuale
---------------------------------

Una percentuale ricavata da un campione ha un margine di errore, che l'applicazione calcola
(intervallo di Wilson al 95%). Con una percentuale vicina al 50% il margine è circa:

.. list-table::
   :header-rows: 1
   :widths: 30 30

   * - Partite
     - Margine
   * - 100
     - ±10 punti
   * - 1 000
     - ±3 punti
   * - 10 000
     - ±1 punto

Il margine dimezza quando le partite quadruplicano.

Per dire se due livelli di look-ahead sono davvero diversi non basta guardare le due
percentuali: siccome giocano gli stessi mazzi, si contano i mazzi vinti da uno solo dei due
(test di McNemar). Se **p** è sotto 0,05 la riga si colora, verde se il livello migliora e
rossa se peggiora; altrimenti la differenza può essere dovuta al caso e conviene aumentare le
partite.

I confronti
-----------

Quanto conta giocare bene
~~~~~~~~~~~~~~~~~~~~~~~~~

Con **Look-ahead max** maggiore di 1 si vede come cresce la percentuale quando il computer
guarda più avanti. Se cresce molto, nel solitario le scelte pesano; se resta ferma, decide
quasi tutto il mazzo (o il computer avrebbe bisogno di un modo diverso di ragionare: vedi i
motori). Quando un livello vince tutte le partite, i successivi non si giocano.

Ribaltamenti
~~~~~~~~~~~~

Nei giochi che hanno i ribaltamenti del pozzo (o le ridistribuzioni), la casella **fino a** ripete
l'analisi per ogni numero di ribaltamenti, sugli stessi mazzi: si vede quanto vale ciascun
giro in più, con il test di McNemar fra un valore e il precedente.

Soglie
~~~~~~

Nei giochi a punti, **Soglia → Cicla da… a…** valuta le stesse partite a soglie diverse. Il
Log dà per ognuna la percentuale di vittorie e avvisa se i casi sono troppo pochi: servono
almeno 30 partite vinte e 30 perse, altrimenti indica quante partite giocare.

Regole diverse
~~~~~~~~~~~~~~

Per confrontare due impostazioni dello stesso gioco, o due varianti che usano lo stesso
mazzo, si fanno due analisi con **lo stesso seme**. Ogni variante si può creare partendo da un
gioco esistente con **Esporta in Wizard…**. In questo caso il confronto si fa sulle due righe
e sui loro intervalli: il test di McNemar è automatico solo fra le righe di una stessa
analisi.

Motori di ricerca
~~~~~~~~~~~~~~~~~

Per i giochi strategici creati dal wizard si può cambiare l'algoritmo che sceglie le mosse e
misurare quale gioca meglio, sugli stessi mazzi: vedi :doc:`confronto_motori`.

Più giochi insieme
~~~~~~~~~~~~~~~~~~

**Strumenti → Piano analisi partite…** analizza in background i giochi scelti, con lo stesso numero
di partite e lo stesso seme. **Strumenti → Database Partite** (``Ctrl+P``) conserva le analisi,
con le statistiche di ogni livello e il grafico delle frequenze; il filtro **Piano** mette
fianco a fianco quelle di uno stesso piano. Vedi :doc:`database_partite`.

Guardare le partite
-------------------

I numeri si controllano guardando le partite. Dopo un'analisi i pulsanti **Vinta**,
**Migliore** (quasi vinta) e **Peggiore** rigiocano i mazzi notevoli nella scheda
**Partita**, mossa per mossa. È il modo di capire perché il computer perde, e di scoprire una
regola descritta male. Nei giochi che usano i motori, **Motori sul mazzo…** dice se con un
altro motore lo stesso mazzo finirebbe diversamente.

Portare fuori i risultati
-------------------------

Il tasto destro sulla tabella delle statistiche copia una cella o la tabella, oppure la
esporta in TXT o CSV. I mazzi si possono salvare dalla scheda Partita e rigiocare in
seguito. Tutti i file si ritrovano in **File → File salvati…** (vedi :doc:`file_salvati`).

Come leggere i risultati
------------------------

* Nei giochi strategici la percentuale è quella **del computer con quel motore e quel
  look-ahead**, non il massimo teorico: un motore migliore o un giocatore esperto potrebbero
  fare di più.
* Nei giochi strategici del wizard, di norma il computer **non sbircia**: non conosce
  l'ordine delle carte coperte del tallone né ricorda quelle sotto la cima del pozzo. Le
  opzioni **Sbircia il tallone** e **Sbircia gli scarti** cambiano la regola e danno
  percentuali più alte. Le carte coperte nelle colonne, invece, la ricerca le vede quando una
  mossa le scopre.
* Le soglie di **Quando fermare la partita** possono chiudere una partita che, insistendo, si
  sarebbe risolta.
* Si confrontano fra loro solo analisi con le stesse regole, lo stesso mazzo e le stesse
  opzioni.
* Una percentuale vale quanto la descrizione del gioco: per un gioco appena creato col wizard
  si gioca prima qualche partita a mano e si guardano i mazzi notevoli.
