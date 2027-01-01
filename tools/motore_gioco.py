"""
tools/motore_gioco.py
=====================
Sceglie il motore di ricerca (``core/motori_bt.py``) con cui un gioco S_ del
wizard gioca le simulazioni dell'Analizzatore.

Un gioco del wizard sceglie le mosse con il suo look-ahead (``_valuta``, il motore
«Motore BT standard»). «Confronta motori BT» mostra quale motore va meglio su quel
gioco e lo può **installare**: in fondo al file del gioco scrive un blocco

    # >>> MOTORE-BT ...
    from core.motori_bt import usa_motore  # noqa: E402
    usa_motore(GolfWiz, "bt_rollout", regole_casuali=[])
    # <<< MOTORE-BT

che sostituisce ``gioca()`` con una partita giocata da quel motore (vedi
:func:`core.motori_bt.usa_motore`). Installare «Motore BT standard» toglie il
blocco. Il gioco si salva come ogni altra modifica (nelle versioni installate nasce una
copia dell'utente, l'originale resta) e il file di prima va in
``backup_giochi/<Nome>/<data>/`` (manifest di tipo «motore»), come per le
installazioni.

Il motore si sceglie anche nel wizard (passo «Strategia», «Motore di ricerca»),
che scrive lo stesso blocco; installandolo da qui si aggiorna anche la
configurazione del wizard in fondo al file (``meta["motore"]``), così «Esporta in
Wizard» e una nuova generazione lo mantengono.

Se il motore installato è quello che il confronto ha segnalato come migliore (★),
il blocco ha in più la riga ``GolfWiz.MOTORE_MIGLIORE = True`` e l'elenco dei giochi
mette una stella accanto al nome (anche quando il migliore è il «Modello del
gioco»: allora il blocco ha solo quella riga). Installare un altro motore o
rigenerare il gioco la toglie.

Uso:
    .venv/bin/python -m tools.motore_gioco S_Golf_wiz              # motore in uso
    .venv/bin/python -m tools.motore_gioco S_Golf_wiz bt_rollout   # installa
    .venv/bin/python -m tools.motore_gioco S_Golf_wiz gioco        # torna al modello
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import giochi_installati                    # noqa: E402
from core.motori_bt import FINE, INIZIO, MOTORI, blocco, regole_casuali     # noqa: E402
from core.lingua import tr
from tools import installa_gioco as ig                # noqa: E402

#: tipo del manifest dei backup fatti prima di cambiare motore
TIPO_BACKUP = "motore"
_RE_BLOCCO = re.compile(r"\n*" + re.escape(INIZIO) + r".*?" + re.escape(FINE) + r"[^\n]*\n?", re.S)


def motore_installato(modulo) -> str:
    """Id del motore con cui il gioco gioca le simulazioni («gioco» = il suo modello)."""
    from ui.gioca_partita import classe_del_gioco
    classe = classe_del_gioco(modulo)
    return getattr(classe, "MOTORE_BT", "gioco") if classe is not None else "gioco"


def motore_migliore(modulo) -> bool:
    """Il gioco è stato installato col motore segnalato come migliore dal confronto."""
    from ui.gioca_partita import classe_del_gioco
    return bool(getattr(classe_del_gioco(modulo), "MOTORE_MIGLIORE", False))


def togli_blocco(sorgente: str) -> str:
    """Il sorgente senza il blocco MOTORE-BT (se c'è)."""
    return _RE_BLOCCO.sub("\n", sorgente).rstrip("\n") + "\n"


def _con_meta_motore(testo: str, motore: str) -> str:
    """La riga WIZARD-CONFIG con ``meta["motore"]`` aggiornato (se c'è)."""
    import json
    from ui.esporta_wizard import MARCATORE, riga_configurazione
    righe = testo.split("\n")
    for i, riga in enumerate(righe):
        if riga.startswith(MARCATORE):
            try:
                config = json.loads(riga[len(MARCATORE):])
            except ValueError:
                return testo
            meta = config.setdefault("meta", {})
            if motore == "gioco":
                meta.pop("motore", None)     # il predefinito: la riga resta com'era
            else:
                meta["motore"] = motore
            righe[i] = riga_configurazione(config)
            break
    return "\n".join(righe)


def con_motore(sorgente: str, nome_classe: str, motore: str, casuali,
               migliore: bool = False) -> str:
    """Il sorgente con il blocco del motore al posto di quello vecchio. Il blocco va
    prima del commento della configurazione del wizard (o in fondo)."""
    testo = _con_meta_motore(togli_blocco(sorgente), motore)
    if motore == "gioco" and not migliore:
        return testo
    nuovo = blocco(nome_classe, motore, casuali, migliore)
    for ancora in ("# Configurazione del wizard", "# WIZARD-CONFIG: "):
        i = testo.find("\n" + ancora)
        if i >= 0:
            return testo[:i].rstrip("\n") + "\n\n\n" + nuovo + "\n\n" + testo[i + 1:]
    return testo + "\n\n" + nuovo


def installa_motore(modulo, motore: str, migliore: bool = False) -> str:
    """Scrive (o toglie, con «gioco») il blocco del motore nel gioco.
    `migliore`: è il motore segnalato dal confronto, il gioco prende la stella.
    Restituisce la cartella del backup. Non scrive nulla se il risultato non compila."""
    from ui.gioca_partita import classe_del_gioco, config_wizard
    if motore not in MOTORI:
        raise ig.InstallazioneNonRiuscita(tr("motore sconosciuto: {motore}", motore=motore))
    classe = classe_del_gioco(modulo)
    if classe is None or not hasattr(classe, "_valuta"):
        raise ig.InstallazioneNonRiuscita(tr("non è un gioco S_ del wizard"))
    nome = giochi_installati.nome_file(modulo)
    nuovo = con_motore(giochi_installati.sorgente(nome), classe.__name__, motore,
                       regole_casuali(config_wizard(modulo)), migliore)
    return ig.salva_con_backup(nome, nuovo, TIPO_BACKUP, motore=motore,
                               motore_prima=getattr(classe, "MOTORE_BT", "gioco"))


def ripristina_motore(cartella: str) -> str:
    """
    Rimette il gioco com'era prima del cambio di motore salvato in `cartella`. Lo fa solo se
    il file non è cambiato dopo. Restituisce che cosa ha fatto.
    """
    if ig.leggi_manifest(cartella)["tipo"] != TIPO_BACKUP:
        raise ig.InstallazioneNonRiuscita(tr("questo backup non è di un cambio di motore"))
    try:
        fatto = ig.rimetti_come_prima(cartella)
    except ig.InstallazioneNonRiuscita as e:
        raise ig.InstallazioneNonRiuscita(tr("{errore} Scegli il motore da «Confronta motori BT».", errore=e)) from e
    os.rename(cartella, cartella + ig.RIPRISTINATA)
    return fatto


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Motore BT delle simulazioni di un gioco S_ del wizard.")
    ap.add_argument("gioco", help="nome del gioco (es. S_Golf_wiz)")
    ap.add_argument("motore", nargs="?", help="id del motore (vedi tools.confronta_bt --elenco); "
                                               "«gioco» torna al motore standard")
    a = ap.parse_args(argv)
    from ui.game_list import scopri_giochi
    giochi, _ = scopri_giochi()
    if a.gioco not in giochi:
        print(f"{a.gioco}: gioco non trovato")
        return 1
    modulo = giochi[a.gioco]
    if not a.motore:
        m = MOTORI[motore_installato(modulo)]
        print(f"{a.gioco}: {m.sigla} {m.nome}")
        return 0
    try:
        cartella = installa_motore(modulo, a.motore)
    except ig.InstallazioneNonRiuscita as e:
        print(f"Non fatto: {e}")
        return 1
    print(f"{a.gioco}: motore {MOTORI[a.motore].nome}. Backup in {cartella}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
