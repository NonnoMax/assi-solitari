"""
ui/menu_spunte.py
=================
Il menu del tasto destro «Seleziona tutti» / «Deseleziona tutti» per gli elenchi
di voci con la casella (la scelta dei motori BT).
"""
from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QAbstractScrollArea, QListWidget, QMenu, QWidget
from core.lingua import tr


def crea_menu(parent: QWidget, spunta) -> QMenu:
    """Il menu con le due voci; `spunta(acceso)` mette o toglie tutte le spunte."""
    menu = QMenu(parent)
    menu.addAction(tr("Seleziona tutti")).triggered.connect(lambda: spunta(True))
    menu.addAction(tr("Deseleziona tutti")).triggered.connect(lambda: spunta(False))
    return menu


def menu_spunte(widget: QWidget, spunta):
    """Attiva il menu su `widget` (e sui figli che non ne hanno uno proprio)."""
    # negli elenchi la posizione del clic è riferita all'area che scorre
    area = widget.viewport() if isinstance(widget, QAbstractScrollArea) else widget
    widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    widget.customContextMenuRequested.connect(
        lambda pos: crea_menu(widget, spunta).exec(area.mapToGlobal(QPoint(pos))))


def spunta_lista(lista: QListWidget, acceso: bool):
    """Mette o toglie la spunta a tutte le voci dell'elenco."""
    stato = Qt.CheckState.Checked if acceso else Qt.CheckState.Unchecked
    for i in range(lista.count()):
        lista.item(i).setCheckState(stato)
