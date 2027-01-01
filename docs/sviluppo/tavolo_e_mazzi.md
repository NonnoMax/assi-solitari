# Tavolo grafico (scheda Partita), tavolo della partita a mano e mazzi di carte

Documentazione per sviluppatori (estratta da `CLAUDE.md`).

## Scheda Partita: builder dei layout

Each game file draws its own table: `disegna_tavolo(zona, width, height)` returns the positioned nodes. Loading the game (`core/giochi_installati.py::carica`) registers it in `layout_manager.LAYOUT_REGISTRY` under the lowercase file name, which must be the snapshot's `"type"` key; `LayoutManager.build` dispatches on it. Adding a table view means writing that function in the game file, nothing else. It sits before the final blocks of the file (`# >>> MOTORE-BT`, `# WIZARD-CONFIG`); `core/scheda_gioco.py` reads and replaces it as text (`disegno`, `con_disegno`). `tools/sposta_builder.py` moved there the old central `build_<nome>` functions: while `master` still has them, after a merge run `tools.sposta_builder --da master`.

A node's optional `"conta"` key makes the Partita tab always show a pile's card count (piles where only the top card is visible: cornice, stella); the `"carte"` key (on the top or last card of every pile, written by the wizard's generated builders) shows it only with Opzioni → «Numero di carte su tutte le pile» (`core.impostazioni.conta_carte()`). The hand-play table follows the same option: off, counts only on top-only piles (single piles, grids, bases, circles, frames, stella zones); on, on the last card of every pile with more than one card. D_Orologio has its own Partita widget and no zone builder.

## Misura delle carte nella scheda Partita

I builder lavorano con carte di 48×64 pixel. `ui/scala_tavolo.py::calcola` prova più misure di tela per il builder, scarta quelle in cui le carte si coprono più di prima e sceglie quella che permette l'ingrandimento maggiore (fino a `SCALA_MAX`); `_TavoloNodi` moltiplica posizioni, carte, contatori e numeri per quel fattore. La scala si calcola sull'intero replay (`_TavoloNodi.prepara`) e si ricalcola se cambia la misura della finestra. Il tavolo sta tutto nello spazio visibile, in larghezza e in altezza, e scorre solo se servirebbe scendere sotto `SCALA_MIN`; un filtro eventi sull'area di scorrimento lo ridisegna anche quando la finestra si rimpicciolisce. I comandi del replay sono una riga sola sotto il tavolo (`barraReplay`), col colore dei pannelli.

## Builder generati dal wizard

A grid with one row per suit filled by `posto_della_carta` gets a suit-label column, tall `basi_seme` zones stack vertically aligned with those rows (Strigoli's Kings), and face-down counts (`<zona>_coperte`) are drawn for grids too. How the installed builder follows the Designer (`_genera_builder_layout`, `builder_originale`) is in [wizard.md](wizard.md); the `cornice` geometry and the zone field `disposizione` (`stella:N` rings, `serpente`; `core/geometria.py`) in [vocabolario_dsl.md](vocabolario_dsl.md).

## Tavolo della partita a mano

The table follows the config's Designer rectangles (`# WIZARD-CONFIG`) horizontally; vertically each zone takes only the height its cards need and the zones below move up (`_disponi`: `larghezza_max`, `serve`, `impila`), so cards are as large as the window allows (max 140 px wide) and columns' fans stretch to the zone below. The card size comes from that compact stacking; then each zone moves back down towards its Designer height (proportional to the table), as far as the zones under it still fit, so the table looks like the drawing without smaller cards (zones at the same Designer height stay aligned). Zones with a `disposizione` are measured apart: the `stella` zones share the rectangle of the outer ring (`self._stella` = (outer zone, {zone: ring}, max ring); one label, above the outer ring's first pile), `serpente` zones take the height of the whole deck laid in rows (`altezza_serpente`) and place each card on its own (`_calcola`). Two-wing tables (two `righe`/`file_aperte` zones side by side, Chessboard and Streets and Alleys): the left wing starts at the right edge of its zone and fans leftwards, the first card dealt nearest the centre (`_ala_sinistra`, decided from the zone rectangles alone). Cards covered in any leftward fan also get an upright index at the top right (`_indici_destra`; `disegna_indice_destra`, web `indiceDestra`), since deck images only show it upside down there.

## Mazzi di carte

Card faces come from a deck library (`ui/mazzi_carte.py`): one folder per deck `ui/carte/<id>/` with `<valore><seme>.png`, optional `dorso.png` and `mazzo.json` (nome, autore, fonte, licenza, proporzione, dorso); sources and licences in `ui/carte/LEGGIMI.txt`. `tools.converti_carte` builds a deck from SVGs, recognising the file names of the notpeter/Knoll, Wikimedia English pattern and AustinGabriel decks (`SCHEMI`).

The play window's «Mazzo» combo switches deck (`gioca_partita.imposta_mazzo`, card height from the deck's `proporzione`) and saves the choice in the gitignored `mazzo_carte.json` (`""` = cards drawn in code); default `mazzi_carte.MAZZO_PREDEFINITO`. Cards are drawn in code when a file is missing, and so is the back of decks without one.
