.. _per-approfondire:

Per approfondire
================

Siti, libri e studi sui solitari con le carte, quasi tutti in inglese e leggibili gratis. Gli
indirizzi sono stati controllati a dicembre 2026.

Le parole dei solitari, in italiano e in inglese, sono nel :doc:`glossario`. Per i termini inglesi il punto di partenza è il `Glossary of solitaire terms
<https://en.wikipedia.org/wiki/Glossary_of_solitaire_terms>`__ di Wikipedia, che ha in fondo i
libri classici da cui è ricavato: qui non sono ripetuti.

Regole dei giochi
-----------------

* `PySolFC <https://pysolfc.sourceforge.io/doc/rules.html>`__: le regole di tutti i giochi di un
  programma libero, con un `glossario <https://pysolfc.sourceforge.io/doc/glossary.html>`__.
* `BVS Solitaire <https://www.bvssolitaire.com/rules/>`__: oltre 570 giochi, in ordine alfabetico e
  per numero di mazzi.
* `Goodsol <https://goodsol.com/games/>`__: regole e consigli per centinaia di giochi, dagli autori di
  Pretty Good Solitaire.
* `Politaire <https://politaire.com/help/>`__: 535 giochi. Come nel nostro wizard, le regole si
  possono cambiare per inventarne altri.

Storia
------

* `Patience <https://parlettgames.uk/histocs/patience.html>`__, di David Parlett, lo studioso che ha
  scritto uno dei libri più citati sull'argomento.
* `Solitaire Card Games <https://www.pagat.com/solitaire/card.html>`__, su Pagat: le origini in
  Germania e in Scandinavia, e altri collegamenti.
* `The Origin of Patience Games in English
  <https://www.wopc.co.uk/games/the-origin-of-patience-games-in-english>`__, di Tony Hall: alla ricerca
  del primo libro inglese di solitari.

Libri
-----

La guida migliore è `An Annotated Bibliography of Card Solitaire
<https://solitairelaboratory.com/biblio/SolitaireBibliography.html>`__ di Michael Keller: un lungo elenco
di libri, anche non inglesi, con un giudizio su molti di essi.

Questi, d'epoca, si leggono per intero:

* Ernest Bergholt, `A New Book of Patience Games
  <https://kellscraft.com/PatienceGames/PatienceGamesContentPage.html>`__ (edizione del 1917) e
  `A Second New Book of Patience Games <https://archive.org/details/asecondnewbookp00berggoog>`__ (1917).
* William Timothy Call, `Scientific Solitaire
  <https://archive.org/details/scientific-solitaire-wt-call-1910>`__ (1910).
* George Hapgood, `Solitaire and Patience
  <https://archive.org/details/solitaireandpat00hapggoog>`__ (1908).
* Frederic Jessel, `A Bibliography of Works in English on Playing Cards and Gaming
  <https://archive.org/details/abibliographywo00jessgoog>`__ (1905): i libri sulle carte da gioco usciti
  fino ad allora.

In italiano: Giampaolo Dossena, *Solitari con le carte e altri solitari*, Mondadori, 1976.

Quante partite si possono vincere
---------------------------------

* `Solitaire Win Rates <https://solitairewinrates.com/>`__, di Mark Masten: le percentuali di oltre
  cento giochi, calcolate al computer.
* `Experimental Analysis of Various Solitaire Games <https://politaire.com/article/intro.html>`__, di Jan
  Wolter: le prove su molti giochi, e che cosa cambia se le carte sono mescolate male.
* `FreeCell FAQ <https://solitairelaboratory.com/fcfaq.html>`__, di Michael Keller: tutto su FreeCell,
  comprese le partite numerate di Windows.
* `The Winnability of Klondike Solitaire and Many Other Patience Games
  <https://arxiv.org/abs/1906.12314>`__, di Charlie Blake e Ian Gent (2026): il Klondike si può vincere
  in circa l'82% dei casi, se si conoscono tutte le carte.

.. note::

   Di solito questi studi contano le partite che **si possono** vincere, spesso conoscendo anche le
   carte coperte. L'Analizzatore conta quelle che un motore **vince** davvero, di solito senza
   sbirciare: le sue percentuali sono quindi più basse, e le due cose non vanno confrontate.

Come gioca il computer
----------------------

* `Solitaire: Man Versus Machine
  <https://papers.nips.cc/paper_files/paper/2004/hash/48c3ec5c3a93a9e294a8a6392ccedeb4-Abstract.html>`__,
  di Yan, Diaconis, Rusmevichientong e Van Roy (2004): il metodo del nostro motore ``ROL``, provato sul
  Klondike a carte scoperte.
* `Lower Bounding Klondike Solitaire with Monte-Carlo Planning
  <https://aaai.org/papers/00026-13363-lower-bounding-klondike-solitaire-with-monte-carlo-planning/>`__,
  di Bjarnason, Fern e Tadepalli (2009): il Klondike giocato con le partite a caso, anche con il metodo
  ``UCT``.
* `Nested Monte-Carlo Search <https://ijcai.org/proceedings/2009/83>`__, di Tristan Cazenave (2009): il
  metodo del nostro motore ``NMC``.
* `GA-FreeCell <https://moshesipper.com/pubs/ga_freecell.pdf>`__, di Elyasaf, Hauptman e Sipper: un
  programma che impara a risolvere FreeCell.
* `The Complexity of Solitaire <https://doi.org/10.1007/978-3-540-74456-6_18>`__, di Longpré e McKenzie
  (2007): perché il Klondike è difficile anche per un computer (sul sito dell'editore).
* `Freecell Solver <https://fc-solve.shlomifish.org/>`__ e `Solvitaire
  <https://github.com/thecharlieblake/Solvitaire>`__: due programmi liberi che cercano la soluzione di una
  partita.

Quali motori ha il programma e come sceglierli: :doc:`confronto_motori`.
