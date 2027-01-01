"""
ui/finestra_motori.py
=====================
Opzioni → «Motori del confronto…»: quali motori BT sono spuntati all'apertura di
«Confronta motori BT» e del «Piano confronto motori BT».

Un riquadro per motore con la casella, cosa fa, pro e contro (testi in
``core/motori_bt.py``) e, per quelli di partenza, perché sono stati scelti.
"""
from __future__ import annotations

from html import escape

from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from core import impostazioni
from core.motori_bt import MOTIVI_PREDEFINITI, MOTORI, PRO_CONTRO, motori_confronto
from core.lingua import tr
from ui.menu_spunte import menu_spunte
from ui.palette import ACCENT2, MUTED, PANEL, WARN, stile_pannello


class FinestraMotori(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Motori del confronto"))
        self.resize(760, 720)
        lay = QVBoxLayout(self)
        spiega = QLabel(
            tr("I motori spuntati qui sono quelli già scelti quando apri <b>Confronta motori BT</b> "
               "o il <b>Piano confronto motori BT</b>; puoi comunque cambiarli per quella volta.<br>"
               "In partenza ce n'è uno per ciascun modo di scegliere la mossa, così il confronto "
               "resta breve: più motori spunti, più dura."))
        spiega.setWordWrap(True)
        lay.addWidget(spiega)

        contenuto = QWidget()
        elenco = QVBoxLayout(contenuto)
        scelti = motori_confronto()
        self._caselle: dict[str, QCheckBox] = {}
        for m in MOTORI.values():
            riquadro = QFrame()
            riquadro.setObjectName("motore")
            riquadro.setStyleSheet(stile_pannello("motore", PANEL, "border"))
            dentro = QVBoxLayout(riquadro)
            casella = QCheckBox(f"{m.sigla}  {tr(m.nome)}")
            f = casella.font()
            f.setBold(True)
            casella.setFont(f)
            casella.setChecked(m.id in scelti)
            casella.toggled.connect(self._aggiorna)
            self._caselle[m.id] = casella
            dentro.addWidget(casella)
            pro, contro = PRO_CONTRO[m.id]
            righe = [escape(tr(m.breve)[:1].upper() + tr(m.breve)[1:]) + ".",
                     f"<b style='color:{ACCENT2}'>{tr('Pro')}:</b> {escape(tr(pro))}",
                     f"<b style='color:{WARN}'>{tr('Contro')}:</b> {escape(tr(contro))}"]
            if m.id in MOTIVI_PREDEFINITI:
                righe.append(tr("<span style='color:{muted}'><i>Spuntato in partenza perché "
                                "{motivi_predefiniti}</i></span>",
                                muted=MUTED, motivi_predefiniti=escape(tr(MOTIVI_PREDEFINITI[m.id]))))
            testo = QLabel("<br>".join(righe))
            testo.setWordWrap(True)
            dentro.addWidget(testo)
            elenco.addWidget(riquadro)
        elenco.addStretch()
        menu_spunte(contenuto, self._spunta_tutti)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(contenuto)
        lay.addWidget(area, 1)

        bottoni = QDialogButtonBox()
        iniziali = bottoni.addButton(tr("Scelta di partenza"), QDialogButtonBox.ButtonRole.ResetRole)
        iniziali.setAutoDefault(False)
        iniziali.setToolTip(tr("Rimette le spunte com'erano in partenza"))
        iniziali.clicked.connect(self._scelta_di_partenza)
        self._btn_salva = bottoni.addButton(tr("Salva"), QDialogButtonBox.ButtonRole.AcceptRole)
        bottoni.addButton(tr("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bottoni.accepted.connect(self.accept)
        bottoni.rejected.connect(self.reject)
        lay.addWidget(bottoni)
        self._aggiorna()

    def _scelti(self) -> list[str]:
        return [m for m, c in self._caselle.items() if c.isChecked()]

    def _spunta_tutti(self, acceso: bool):
        for casella in self._caselle.values():
            casella.setChecked(acceso)

    def _scelta_di_partenza(self):
        for m, casella in self._caselle.items():
            casella.setChecked(m in MOTIVI_PREDEFINITI)

    def _aggiorna(self, *_):
        if hasattr(self, "_btn_salva"):
            self._btn_salva.setEnabled(bool(self._scelti()))

    def accept(self):
        scelti = self._scelti()
        # la scelta di partenza non si scrive: resta «nessuna preferenza»
        impostazioni.imposta("motori_confronto",
                             None if set(scelti) == set(MOTIVI_PREDEFINITI) else scelti)
        super().accept()
