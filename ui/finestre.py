"""
ui/finestre.py
================================
Finestre indipendenti dalla principale: senza genitore, così non restano sopra
di lei, non si riducono a icona con lei e hanno una voce propria nella barra
delle applicazioni.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget

#: finestre aperte: senza un genitore Qt, è questo elenco a tenerle in vita
_aperte: list[QWidget] = []


def mostra_indipendente(finestra: QWidget) -> None:
    """Mostra `finestra` (creata senza genitore) come finestra a sé."""
    finestra.setWindowFlags(Qt.WindowType.Window)
    _aperte[:] = [f for f in _aperte if f.isVisible()] + [finestra]
    finestra.show()


def chiudi_tutte() -> None:
    """Alla chiusura della principale: altrimenti l'applicazione resterebbe aperta."""
    for finestra in _aperte:
        finestra.close()
    _aperte.clear()
