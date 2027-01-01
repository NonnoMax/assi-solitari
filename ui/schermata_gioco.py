"""
ui/schermata_gioco.py
=====================
Screenshot della distribuzione iniziale di un gioco, mostrato nella scheda Log («Screenshot»
nel menu di un gioco, o passando il mouse sul suo nome).

Ogni gioco ha il suo JSON nella cartella «schermate» (core/percorsi.py): l'immagine è
memorizzata lì e non si rifà. Si rigenera quando il gioco viene installato e con la voce del
menu. Il mazzo ha sempre lo stesso seme: rifacendolo senza cambiare il gioco si ottiene la
stessa immagine.
"""
import base64
import json
import os
import random

from PyQt6.QtCore import QBuffer, QIODevice, QSize, Qt
from PyQt6.QtGui import QImage

from core import percorsi

#: seme del mazzo fotografato
SEME = 1
#: misure del tavolo fotografato
LARGHEZZA, ALTEZZA = 900, 640


class _Fotografata(Exception):
    """Ferma la simulazione appena ha dato la distribuzione."""


def _dal_tavolo_a_mano(modulo) -> QImage:
    from ui.gioca_partita import FinestraGioca
    finestra = FinestraGioca(modulo)
    try:
        finestra.tavolo.effetti.effetti.clear()      # le carte sono ancora in volo
        finestra.tavolo.resize(LARGHEZZA, ALTEZZA)
        return finestra.tavolo.grab().toImage()
    finally:
        finestra.deleteLater()


def _carte_in_vista(valore) -> int:
    """Quante carte ci sono nei dati di uno snapshot (tuple (valore, seme) o testi brevi)."""
    if isinstance(valore, tuple) and len(valore) == 2 and isinstance(valore[1], str):
        return 1
    if isinstance(valore, str):
        return int(0 < len(valore) <= 3)
    if isinstance(valore, dict):
        return sum(map(_carte_in_vista, valore.values()))
    if isinstance(valore, list):
        return sum(map(_carte_in_vista, valore))
    return 0


def _prima_posizione(modulo) -> dict:
    """La prima posizione di una partita simulata che abbia delle carte sul tavolo (certi
    giochi cominciano col tavolo vuoto e le distribuiscono al primo turno)."""
    from core.partita_mano import nuova_partita
    viste = []

    def raccogli(snap):
        viste.append(snap)
        if _carte_in_vista(snap.get("zones", snap)) or len(viste) == 5:
            raise _Fotografata

    try:
        nuova_partita(modulo).gioca(callback_snapshot=raccogli)
    except _Fotografata:
        pass
    if not viste:
        raise ValueError("il gioco non ha dato la distribuzione")
    return viste[-1]


def _dalla_scheda_partita(modulo) -> QImage:
    """Per i giochi che non si giocano a mano: la distribuzione di una partita simulata,
    disegnata come nella scheda Partita, con le carte realistiche."""
    from ui.output_panel import _CartaWidget, _TavoloNodi, _TavoloOrologio
    snap = {**_prima_posizione(modulo), "mossa": ""}
    prima, _CartaWidget.realistiche = _CartaWidget.realistiche, True
    tavolo = _TavoloOrologio() if snap.get("tipo") == "orologio" else _TavoloNodi()
    try:
        tavolo.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        tavolo.resize(LARGHEZZA, ALTEZZA)
        tavolo.show()
        tavolo.aggiorna(snap)
        tavolo.resize(tavolo.sizeHint().expandedTo(QSize(LARGHEZZA, ALTEZZA)))
        return tavolo.grab().toImage()
    finally:
        _CartaWidget.realistiche = prima
        tavolo.hide()
        tavolo.deleteLater()


def fotografa(modulo) -> QImage:
    """L'immagine della distribuzione iniziale. Il gioco deve essere già caricato con
    ``giochi_installati.carica`` (registra il disegno del suo tavolo).

    Usa ``random``: non va chiamata mentre è in corso un'analisi."""
    from core.partita_mano import motivo_non_giocabile
    stato = random.getstate()
    random.seed(SEME)
    try:
        if motivo_non_giocabile(modulo) is None:
            return _dal_tavolo_a_mano(modulo)
        return _dalla_scheda_partita(modulo)
    finally:
        random.setstate(stato)


def _file(nome: str) -> str:
    return os.path.join(percorsi.cartella("schermate"), f"{nome}.json")


def salva(nome: str, immagine: QImage):
    """Scrive il JSON del gioco (solleva OSError se non si può)."""
    dati = QBuffer()
    dati.open(QIODevice.OpenModeFlag.WriteOnly)
    immagine.save(dati, "JPG", 85)
    percorso = _file(nome)
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    with open(percorso, "w", encoding="utf-8") as f:
        json.dump({"formato": "schermata-gioco", "versione": 1, "gioco": nome,
                   "immagine": base64.b64encode(bytes(dati.data())).decode("ascii")}, f)
        f.write("\n")


def leggi(nome: str) -> QImage | None:
    """L'immagine memorizzata (quella dell'utente, altrimenti quella fornita), o None."""
    for percorso in (_file(nome), os.path.join(percorsi.PROGRAMMA, "schermate", f"{nome}.json")):
        try:
            with open(percorso, encoding="utf-8") as f:
                immagine = QImage.fromData(base64.b64decode(json.load(f)["immagine"]))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not immagine.isNull():
            return immagine
    return None


def elimina(nome: str):
    """Toglie la schermata dell'utente, se c'è (il gioco è cambiato o non c'è più)."""
    try:
        os.remove(_file(nome))
    except OSError:
        pass


def crea(modulo) -> QImage:
    """Fotografa il gioco, memorizza l'immagine e la restituisce."""
    from core.giochi_installati import nome_file
    immagine = fotografa(modulo)
    salva(nome_file(modulo), immagine)
    return immagine
