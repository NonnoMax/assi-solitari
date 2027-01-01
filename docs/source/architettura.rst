.. _architettura:

Architettura e guida allo sviluppo
====================================

Come è fatto il programma: gli strati, il percorso di un'analisi, la ricerca della mossa e la
rigiocata. Il contratto di un gioco e come aggiungerne uno sono in :doc:`nuovo_gioco`; i modelli
di ricerca in :doc:`meccanismi_bt` e in :doc:`algoritmi/index`. L'esempio usato qui è :mod:`giochi.S_Stella`.

.. contents:: Contenuto
   :local:
   :depth: 2

----

1. Architettura complessiva
-----------------------------

1.1 Vista d'insieme
~~~~~~~~~~~~~~~~~~~~

L'applicazione è organizzata in tre strati che comunicano in **una sola direzione**::

    ┌──────────────────────────────────────────────────┐
    │                    UI (PyQt6)                    │
    │  GameListPanel ──► ParamPanel ──► OutputPanel    │
    │                        │                         │
    │                   MainWindow (orchestratore)     │
    └───────────────────────┬──────────────────────────┘
                            │ segnali Qt (thread-safe)
                            ▼
    ┌──────────────────────────────────────────────────┐
    │              core/runner.py                      │
    │              RunnerThread (QThread)              │
    │    esegue gioca_n_partite_gui() in background    │
    └───────────────────────┬──────────────────────────┘
                            │ callback Python
                            ▼
    ┌──────────────────────────────────────────────────┐
    │          giochi/<NomeGioco>.py                   │
    │  GIOCO_INFO + classe Gioco + gioca_n_partite_gui │
    └──────────────────────────────────────────────────┘

.. note::
   I moduli in ``giochi/`` non importano nulla da ``ui/`` né da
   ``core/runner.py``. Tutta la comunicazione avviene via callback
   passate dall'esterno. La separazione è totale e intenzionale.

1.2 Flusso di una sessione di analisi
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Quando l'utente preme **Avvia**:

1. :class:`~ui.param_panel.ParamPanel` emette il segnale ``avvia_richiesto``.
2. :class:`~ui.main_window.MainWindow` crea un :class:`~core.runner.RunnerThread`
   con le callback collegate ai segnali Qt.
3. Il thread chiama :func:`~giochi.S_Stella.gioca_n_partite_gui` in background.
4. Le callback alimentano :class:`~ui.output_panel.OutputPanel` in tempo reale.
5. Al termine, ``_on_fine()`` porta in primo piano il tab Statistiche.

1.3 Le quattro tab di OutputPanel
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

:class:`~ui.output_panel.OutputPanel` gestisce quattro tab:

+----------------+----------------------------------+---------------------------+
| Tab            | Contenuto                        | Alimentata da             |
+================+==================================+===========================+
| **Log**        | Testo libero riga per riga       | ``callback_riga``         |
+----------------+----------------------------------+---------------------------+
| **Statistiche**| Tabella, una riga per lookahead  | ``callback_stat``         |
+----------------+----------------------------------+---------------------------+
| **Frequenze**  | Istogramma a barre               | ``callback_distribuzione``|
+----------------+----------------------------------+---------------------------+
| **Partita**    | Renderer grafico animato         | ``callback_partita``      |
+----------------+----------------------------------+---------------------------+

1.4 Il sistema layout: snapshot → nodi UI
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Ogni mossa produce uno **snapshot**: un dizionario con struttura standard
che :class:`~core.layout_manager.LayoutManager` traduce in nodi grafici.

Formato snapshot (esempio da ``S_Stella``):

.. code-block:: python

   snapshot = {
       "zones": {
           "tableau": {
               "type": "stella",       # chiave nel LAYOUT_REGISTRY
               "data": {
                   "assi":     self.assi,
                   "centro":   self.centro,
                   "mazzetti": self.mazzetti,
                   "cornice":  self.cornice,
               }
           },
           "stock": {"data": []},
           "waste": {"data": []},
       },
       "mossa": "M_TO_A (2->1)"
   }

Il campo ``"type"`` è la chiave nel :data:`~core.layout_manager.LAYOUT_REGISTRY`.
Il builder corrispondente riceve la zona e le dimensioni del canvas
e restituisce una lista di nodi ``{"carta", "x", "y", "visibile", ...}``.

.. warning::
   Ogni slot deve essere aggiunto **sempre**, anche se vuoto (``carta=None``).
   Se uno slot manca, il renderer non può disegnare il placeholder e il layout
   si rompe durante il replay.

----

2. Il meccanismo di backtracking
-----------------------------------

2.1 Principio
~~~~~~~~~~~~~~

Il backtracking è una ricerca ad albero a profondità limitata (**bounded lookahead**).
Invece di scegliere la prima mossa disponibile, il motore:

1. Genera tutte le mosse legali dallo stato corrente (``_genera_mosse``).
2. Per ogni mossa, simula lo stato risultante su una **copia** dello stato (``_esegui_mossa``).
3. Valuta ricorsivamente quel ramo fino a ``depth == 0`` (``_backtrack``).
4. Sceglie la mossa che porta al punteggio massimo (``_valuta_stato``).

.. code-block:: python

   # Da S_Stella.gioca()
   for m in mosse:
       na, nce, nm, nco = self._esegui_mossa(
           self.assi, self.centro, self.mazzetti, self.cornice, m
       )
       score = self._backtrack(na, nce, nm, nco, self.LOOKAHEAD - 1, stop_check)
       if score > best_score:
           best_score = score
           best = m

2.2 Esplosione combinatoria e come contenerla
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Il numero di chiamate cresce come ``N_mosse ^ LOOKAHEAD``.
Per contenere l'esplosione, ``_genera_mosse`` deve essere **selettiva**:
non offrire al backtracking scelte che sono sempre peggiori di un'alternativa
disponibile.

**Regola 1 — non offrire alternative a una mossa dominante.**
Se una carta può andare direttamente a base, non proporre anche
"mettila in cornice": andare a base è sempre meglio.

.. code-block:: python

   # Da S_Stella._genera_mosse()
   va_a_base = set()
   for i, maz in enumerate(m):
       if maz:
           c = maz[-1]
           for j, ass in enumerate(a):
               if c[1] == ass[-1][1] and \
                       self._get_val(c) == self._get_val(ass[-1]) + 1:
                   mosse.append(('M_TO_A', i, j))
                   va_a_base.add(i)          # ← segna il mazzetto

   # M_TO_CO solo per mazzetti che NON vanno già a base
   for i, maz in enumerate(m):
       if maz and i not in va_a_base:        # ← filtro
           ...

**Regola 2 — eliminare le mosse reversibili.**
``CO_TO_CO`` (cornice A → cornice B) ha sempre la sua inversa legale.
Il backtracking esplorerebbe entrambe le direzioni generando un albero
ciclico di dimensioni esplosive. La soluzione è eliminarle completamente.

2.3 Il controllo dello stop
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``stop_check()`` deve essere la **prima istruzione** di ogni frame ricorsivo.
Se il controllo è solo nel loop esterno, il thread resta bloccato nella
ricorsione per secondi dopo che l'utente ha premuto STOP.

.. code-block:: python

   def _backtrack(self, a, ce, m, co, depth, stop_check):
       # ← PRIMO controllo: risposta immediata a STOP a qualsiasi profondità
       if stop_check and stop_check():
           return self._valuta_stato(a, co)
       if depth == 0:
           return self._valuta_stato(a, co)
       ...

3. Il meccanismo di replay
----------------------------

3.1 Flusso completo
~~~~~~~~~~~~~~~~~~~~

.. code-block:: text

   Utente preme "Migliore"
       │
       ▼
   MainWindow._avvia_notevole()
       ├─ output.mostra_partita()      ← focus tab Partita PRIMA del runner
       └─ _avvia_replay(mazzo, params)
               │  params["_mazzo_fisso"] = mazzo
               │  params["n_partite"]   = 1
               └─ RunnerThread.start()
                       │
                       ▼
                   gioca_n_partite_gui()  (thread)
                       └─ gioca(stop_check, callback_snapshot=callback_partita)
                               │  per ogni mossa:
                               │    callback_snapshot(snapshot)
                               │        → runner.partita.emit()   [signal]
                               │            → output.aggiorna_partita()
                               │                → buffer.append(snapshot)
                               │                → display aggiornato live
                               ▼
                   fine RunnerThread
                       │
                       ▼
               _on_fine_replay()
                   ├─ output.replay_completato()
                   │       ├─ snap_pos = 0   (torna alla prima mossa)
                   │       └─ mostra controlli ◄ ▶ Auto
                   └─ output.mostra_partita()

3.2 Perché mostra_partita() appare due volte
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- **Prima** (in ``_avvia_notevole``): porta il tab in primo piano
  prima che il runner parta — l'utente vede le mosse scorrere live.
- **Dopo** (in ``_on_fine_replay``): assicura il focus anche per giochi
  che completano tutta l'elaborazione prima di emettere snapshot.
