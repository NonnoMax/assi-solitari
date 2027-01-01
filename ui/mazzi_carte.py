"""
ui/mazzi_carte.py
=================
Libreria dei mazzi di carte usati dalla finestra «Gioca una partita…»
(``ui/gioca_partita.py``).

Ogni mazzo è una cartella ``ui/carte/<id>/`` (mazzi forniti) o ``carte/<id>/`` nei dati
dell'utente (mazzi suoi), con:

* ``<valore><seme>.png`` per le 52 carte (valore 1–10, J, Q, K; seme c, q, f, p
  = cuori, quadri, fiori, picche);
* ``dorso.png`` facoltativo (se manca il dorso lo disegna il programma);
* ``mazzo.json``: ``nome``, ``autore``, ``fonte``, ``licenza``, ``proporzione``
  (altezza / larghezza delle carte), ``dorso`` (nome del file o null), ``note``.

I PNG si ottengono dalle SVG originali con ``tools/converti_carte.py``.
Il mazzo scelto (combo «Mazzo» della finestra di gioco) sta in
``mazzo_carte.json``, fra i dati dell'utente: impostazione personale, come
``tema.json``. Se manca si usa :data:`MAZZO_PREDEFINITO`.
"""
import json
import os
from dataclasses import dataclass

from core import percorsi

CARTELLA_MAZZI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "carte")
#: mazzi aggiunti dall'utente (tools/converti_carte.py nelle versioni installate)
CARTELLA_MAZZI_UTENTE = CARTELLA_MAZZI if percorsi.in_sviluppo() else os.path.join(percorsi.DATI, "carte")
FILE_SCELTA = percorsi.file_dati("mazzo_carte.json")

#: mazzo usato quando mazzo_carte.json manca o nomina un mazzo che non c'è
MAZZO_PREDEFINITO = "inglese"


@dataclass
class Mazzo:
    """Un mazzo della libreria."""
    id: str
    cartella: str
    nome: str
    autore: str = ""
    fonte: str = ""
    licenza: str = ""
    proporzione: float = 1.4
    dorso: str | None = None
    note: str = ""

    def file_carta(self, valore, seme) -> str:
        return os.path.join(self.cartella, f"{valore}{seme}.png")

    def file_dorso(self) -> str | None:
        return os.path.join(self.cartella, self.dorso) if self.dorso else None


def leggi_mazzo(cartella: str) -> Mazzo | None:
    """Il mazzo descritto da <cartella>/mazzo.json, o None se non c'è o è rotto."""
    try:
        with open(os.path.join(cartella, "mazzo.json"), encoding="utf-8") as f:
            dati = json.load(f)
        return Mazzo(id=os.path.basename(cartella), cartella=cartella,
                     nome=dati.get("nome") or os.path.basename(cartella),
                     autore=dati.get("autore", ""), fonte=dati.get("fonte", ""),
                     licenza=dati.get("licenza", ""),
                     proporzione=float(dati.get("proporzione") or 1.4),
                     dorso=dati.get("dorso") or None, note=dati.get("note", ""))
    except (OSError, ValueError, TypeError):
        return None


def elenco_mazzi() -> list[Mazzo]:
    """Tutti i mazzi, il predefinito per primo, poi per nome. A parità di id quello
    dell'utente prende il posto di quello fornito."""
    mazzi = {}
    for cartella in dict.fromkeys((CARTELLA_MAZZI, CARTELLA_MAZZI_UTENTE)):
        if not os.path.isdir(cartella):
            continue
        for nome in os.listdir(cartella):
            c = os.path.join(cartella, nome)
            if os.path.isdir(c):
                m = leggi_mazzo(c)
                if m is not None:
                    mazzi[m.id] = m
    return sorted(mazzi.values(), key=lambda m: (m.id != MAZZO_PREDEFINITO, m.nome.lower()))


def mazzo_scelto() -> Mazzo | None:
    """Il mazzo scelto in mazzo_carte.json, altrimenti il predefinito, altrimenti
    il primo della libreria; None se la libreria è vuota o se è stato scelto
    ``""`` (carte disegnate dal programma)."""
    scelta = MAZZO_PREDEFINITO
    try:
        with open(FILE_SCELTA, encoding="utf-8") as f:
            scelta = json.load(f).get("mazzo", scelta)
    except (OSError, ValueError, AttributeError):
        pass
    if scelta == "":
        return None
    mazzi = elenco_mazzi()
    for m in mazzi:
        if m.id == scelta:
            return m
    for m in mazzi:
        if m.id == MAZZO_PREDEFINITO:
            return m
    return mazzi[0] if mazzi else None


def salva_scelta(id_mazzo: str):
    """Scrive mazzo_carte.json ("" = carte disegnate)."""
    with open(FILE_SCELTA, "w", encoding="utf-8") as f:
        json.dump({"mazzo": id_mazzo}, f, ensure_ascii=False, indent=2)
