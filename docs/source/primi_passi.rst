.. _primi-passi:

Primi passi
===========

Avviare il programma
--------------------

Non c'è niente da installare: Python e le librerie sono già dentro. Si può provare tutto dal
sito, oppure scaricare l'applicazione:

* **Windows**: si estrae tutto il file ``.zip``, poi doppio clic su **Avvia Analizzatore.bat**;
* **Linux**: si estrae il file ``.tar.xz`` e si avvia **Avvia Analizzatore.sh**, oppure si usa
  l'AppImage, un file solo.

Istruzioni complete, requisiti e differenze fra le versioni: :doc:`versioni`.

Se non si apre nulla, vedi :doc:`problemi`.

La prima analisi
----------------

.. image:: _static/schermate/finestra_principale.png
   :alt: La finestra principale dopo un'analisi: elenco dei giochi, parametri, tabella delle statistiche

#. Nell'elenco a sinistra scegli un gioco, per esempio ``S_Golf_wiz``. Al centro compaiono le
   regole e i parametri.
#. Lascia i valori proposti: 100 partite, look-ahead massimo 2.
#. Premi **Avvia analisi**. Per Golf basta meno di un secondo; altri giochi richiedono di più.
#. Leggi la scheda **Statistiche**. Nell'esempio il computer ha vinto 2 partite su 100 guardando
   una mossa avanti, e 1 su 100 guardandone due.
#. Guarda le colonne **IC95 min** e **IC95 max**: con 100 partite la percentuale vera può stare
   fra 0,6% e 7%. È una misura grossolana, che si affina aumentando le partite
   (:ref:`quanto-fidarsi`).
#. Premi **Migliore**: la scheda **Partita** rigioca, mossa per mossa, la partita persa che è
   andata più vicina alla vittoria.

.. note::
   100 partite sono il valore di partenza di tutti i giochi: danno subito un'idea. Per una
   percentuale da citare ne servono almeno 1 000.

La prima partita a mano
-----------------------

Doppio clic su un gioco dell'elenco, per esempio ``S_Klondike_wiz``. Si trascinano le carte; una
mossa vietata torna indietro e in basso si legge perché. ``F1`` mostra le regole, ``H`` suggerisce
una mossa. Il resto è in :doc:`partita_a_mano`.

Che cosa fare dopo
------------------

* Capire i numeri: :doc:`statistiche`.
* Cercare il modo migliore di far giocare il computer: :doc:`confronto_motori`.
* Descrivere un solitario che non c'è: :doc:`wizard`.

.. _dove-stanno-i-dati:

Dove stanno i tuoi dati
-----------------------

Partite, preferenze, note e giochi creati o modificati stanno in una cartella a parte, mai fra i
file del programma.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Versione
     - Cartella dei dati
   * - Portatile
     - ``programma/dati``, dentro la cartella del programma
   * - AppImage
     - ``~/.local/share/AnalizzatoreSolitari``; se accanto al file c'è una cartella ``dati``, usa
       quella
   * - Installata su Windows
     - ``%APPDATA%\AnalizzatoreSolitari``
   * - Cartella di sviluppo
     - la cartella del progetto

**Aiuto → Autore e versione…** mostra la cartella in uso. Per una copia di sicurezza basta copiarla.

**Passare a una versione nuova (portatile).** Estrai la versione nuova in un'altra cartella senza
avviarla, copia ``programma/dati`` dalla vecchia dentro ``programma`` della nuova, poi avviala.
Togli la vecchia solo quando hai controllato che ci sia tutto. In alternativa, dalla nuova usa
**File → Importa dati da un'altra cartella…**.
