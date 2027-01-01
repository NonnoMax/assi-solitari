.. Generato da «python -m ui.immagini_disposizioni»: non modificare a mano.

.. list-table::
   :header-rows: 1
   :widths: 18 42 40

   * - Voce
     - Significato
     - Disposizione
   * - ``normale``
     - La disposizione prevista dal tipo di zona: per esempio le colonne affiancate con le carte a ventaglio verso il basso, o la griglia a file e colonne.
     - .. image:: /_static/disposizioni/normale.png
          :alt: disposizione normale
   * - ``croce``
     - Quattro pile nelle braccia di una croce, nell'ordine alto, destra, basso, sinistra, attorno al centro di una stella (una zona «stella:0»).
     - .. image:: /_static/disposizioni/croce.png
          :alt: disposizione croce
   * - ``angoli``
     - Quattro pile agli angoli dello stesso quadrato della croce (di solito le basi).
     - .. image:: /_static/disposizioni/angoli.png
          :alt: disposizione angoli
   * - ``stella:0``
     - Il centro della stella: una pila sola, con gli anelli attorno.
     - .. image:: /_static/disposizioni/stella_0.png
          :alt: disposizione stella:0
   * - ``stella:N``
     - Le pile sull'anello N attorno al centro di una stella: angoli e metà dei lati di un quadrato. Più zone «stella» sono anelli concentrici con lo stesso centro; sull'anello 1, nove pile formano una griglia 3×3. Nel disegno: ``stella:2``.
     - .. image:: /_static/disposizioni/stella.png
          :alt: disposizione stella:N
   * - ``serpente``
     - Le carte una alla volta da sinistra a destra senza sovrapporsi; al bordo si scende sotto l'ultima e si torna indietro.
     - .. image:: /_static/disposizioni/serpente.png
          :alt: disposizione serpente
   * - ``due_colonne``
     - Solo per «griglia»: la prima metà delle pile in una colonna a destra, l'altra in una colonna a sinistra; in mezzo restano le basi.
     - .. image:: /_static/disposizioni/due_colonne.png
          :alt: disposizione due_colonne
   * - ``specchio``
     - Solo per «righe»: le file a coppie ai due lati del centro; le dispari (1ª, 3ª…) si aprono verso sinistra, le pari verso destra.
     - .. image:: /_static/disposizioni/specchio.png
          :alt: disposizione specchio
   * - ``triangolo``
     - Solo per «griglia»: file sempre più corte e centrate, la più lunga in alto (i 10 birilli del bowling: 4, 3, 2, 1).
     - .. image:: /_static/disposizioni/triangolo.png
          :alt: disposizione triangolo
   * - ``celle:x,y;x,y;…``
     - Ogni pila al posto scritto, come colonna,riga (anche a metà): piramidi, croci, quadrati. Di ogni pila si vede la cima. Una zona «celle» disegnata dentro un'altra usa la stessa griglia di posti. Nel disegno: ``celle:1,0;0,1;2,1;0,2;2,2;1,3``.
     - .. image:: /_static/disposizioni/celle.png
          :alt: disposizione celle:x,y;x,y;…
   * - ``trapunta``
     - Solo per «griglia»: carte alternate in piedi e coricate a scacchiera, incastrate tra loro; la prima in alto a sinistra è in piedi.
     - .. image:: /_static/disposizioni/trapunta.png
          :alt: disposizione trapunta
   * - ``orologio``
     - Solo per «circolare»: le pile sono le ore (la prima è l'ora 1) e l'ultima sta al centro.
     - .. image:: /_static/disposizioni/orologio.png
          :alt: disposizione orologio
   * - ``ore``
     - Solo per «circolare»: tutte le pile sono le ore, la prima è l'ora 1 e l'ultima è in alto; il centro è libero per un'altra zona.
     - .. image:: /_static/disposizioni/ore.png
          :alt: disposizione ore
   * - ``cerchio``
     - Solo per «circolare»: le pile su un cerchio dal diametro che si disegna nel Designer, la prima in alto e poi in senso orario. Le carte restano della misura normale e possono sovrapporsi; due cerchi concentrici (Aldebaran) hanno le carte sugli stessi raggi.
     - .. image:: /_static/disposizioni/cerchio.png
          :alt: disposizione cerchio
   * - ``arco``
     - Solo per «cornice»: le pile su un arco, dalla prima in basso a sinistra, su per la curva e giù fino all'ultima in basso a destra; sotto l'arco restano le zone disegnate dentro (Archway, La Chatelaine).
     - .. image:: /_static/disposizioni/arco.png
          :alt: disposizione arco
