"""
core/note_giochi.py
===================
Appunti dell'utente su ogni gioco (menu del gioco → «Scrivi nota…»), presi per
esempio durante la partita a mano, ed esportazione di tutti in un file di testo
(Strumenti → «Esporta note…»).

Le note stanno in ``note.json`` nella cartella «Note dei giochi»
(``core/percorsi.py``, chiave ``note``): {nome del file del gioco: testo}.
Qui non c'è nulla di Qt.
"""
import json
import os
from datetime import datetime

from core import percorsi

NOME_FILE = "note.json"


def _file() -> str:
    return os.path.join(percorsi.cartella("note"), NOME_FILE)


def tutte() -> dict:
    """{gioco: testo} per i giochi che hanno una nota."""
    try:
        with open(_file(), encoding="utf-8") as f:
            dati = json.load(f)
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in dati.items() if isinstance(v, str) and v.strip()} \
        if isinstance(dati, dict) else {}


def leggi(gioco: str) -> str:
    return tutte().get(gioco, "")


def salva(gioco: str, testo: str):
    """Salva la nota del gioco; un testo vuoto la cancella."""
    dati = tutte()
    if testo.strip():
        dati[gioco] = testo.rstrip()
    else:
        dati.pop(gioco, None)
    os.makedirs(percorsi.cartella("note"), exist_ok=True)
    with open(_file(), "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=2)


def testo_esportazione(nomi: dict | None = None) -> str:
    """Tutte le note gioco per gioco, in ordine alfabetico, come testo.
    `nomi`: {file del gioco: nome mostrato nella lista}."""
    nomi = nomi or {}
    note = tutte()
    righe = [f"Note sui giochi — {datetime.now():%d/%m/%Y %H:%M}", ""]
    for gioco in sorted(note, key=lambda g: nomi.get(g, g).lower()):
        titolo = nomi.get(gioco, gioco)
        righe += [titolo, "=" * len(titolo), note[gioco], ""]
    return "\n".join(righe)
