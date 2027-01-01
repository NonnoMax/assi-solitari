Usare la versione web
=====================

La stessa applicazione in una pagina del browser. Ne esistono due forme:

* **il sito locale**, servito dal programma che hai sul computer. Usa gli stessi dati
  dell'applicazione: note, giochi modificati e Database Partite;
* **il sito**, una pagina pubblica in cui i giochi girano dentro il browser. Non c'è un server che
  riceve i tuoi dati: quello che crei resta nel tuo browser.

Come si aprono e che cosa manca rispetto all'applicazione è in :doc:`versioni`.

.. _database-partite-web:

Database Partite e piani sul web
--------------------------------

**Strumenti → Database Partite** e **Strumenti → Piano analisi partite…** funzionano come
nell'applicazione (:doc:`database_partite`). Per salvare una partita, mentre giochi a mano, c'è il
pulsante **Salva partita**.

**Nel sito locale** il database è quello dell'applicazione. Un piano avviato dalla pagina continua
anche se la chiudi, finché il programma resta acceso.

**Nel sito** il database sta nel tuo browser, solo in quello:

* se cancelli i dati del sito lo perdi. **Scarica il database** ne fa un file, ``partite.db``;
* **Aggiungi da un file…** vi aggiunge i record di un ``partite.db``, scaricato da qui o preso
  dall'applicazione, saltando quelli che ci sono già. Il formato è lo stesso;
* durante un piano la scheda deve restare aperta e non si possono avviare altre analisi: conviene
  cominciare con pochi giochi. Si può però giocare a mano.

Le analisi dei giochi in prova dal wizard e di quelli conservati nel browser non si registrano.

.. _tempi-web:

Quanto dura un piano
--------------------

Un piano di analisi o di confronto con molti giochi può durare ore, anche nell'applicazione.
Prima di partire la pagina lo ricorda, e durante il piano stima quanto manca.

* **Nel sito locale** i giochi vanno alla velocità dell'applicazione.
* **Nel sito** vanno circa 3 volte più piano in Chrome, Brave ed Edge e 4 volte in Firefox:
  10 minuti diventano 30 o 40. Per un piano lungo conviene scaricare l'applicazione, per Linux o
  per Windows (:doc:`versioni`).

Confronto dei motori sul web
----------------------------

**Strumenti → Piano confronto motori BT** fa giocare gli stessi mazzi a più motori, come
nell'applicazione (:doc:`confronto_motori`). Per un gioco solo basta spuntare quello. Alla fine si
apre il report, che si può scaricare insieme alle partite in CSV. Se fermi il piano, il report
contiene i mazzi già completi.

Nel sito il report non si conserva: scaricalo prima di chiudere la pagina.

Database Solitari sul web
-----------------------------

**Strumenti → Database Solitari** mostra l'elenco con stato, fonte e descrizione
(:doc:`database`). Di ogni solitario si può aprire il gioco, aprire l'analisi nel wizard o
scaricarla. Si possono anche aggiungere, modificare, archiviare ed eliminare voci.

Nelle regole di un gioco e nella scheda del database la casella **Mostra voci inapplicabili** fa
vedere anche le voci «non applicabile», all'inizio nascoste. La scelta vale in quel browser.

Per analizzare un solitario nuovo si usa la chat: la pagina prepara la richiesta e controlla la
risposta. Quando l'analisi è a posto, **Aggiungi ai tuoi giochi** la trasforma in un gioco.

**Nel sito** le modifiche restano nel tuo browser e **Torna a quello fornito…** le toglie
tutte. Le regole si leggono da sole solo da Wikipedia: per le altre fonti si incollano a mano. Le
regole prese dai libri non sono comprese: c'è solo la fonte.

I giochi costruiti sul web
--------------------------

Nel wizard, **Prova il gioco** lo apre come tutti gli altri e **Salva** lo mette fra i tuoi, in
quel browser. Se cancelli i dati del sito li perdi: **Scarica** ne fa un file, che si riapre con
**File → Apri un gioco da file…** oppure nell'applicazione, dal wizard, con **Esempi → Importa
analisi gioco…**.

Per uscire dal wizard si usa **Abbandona wizard**. La bozza resta nel browser e si ritrova
riaprendolo.
