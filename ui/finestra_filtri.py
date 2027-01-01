"""
ui/finestra_filtri.py
=====================

Opzioni → Filtri giochi…: pannello con una casella di spunta per ogni filtro della
lista dei solitari (``ui/game_list.py::FILTRI``). Ogni clic aggiorna subito la lista.
"""
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox, QCheckBox, QLabel,
                             QDialogButtonBox)

from core.catalogo_giochi import SEZIONI_FILTRI, filtri_da_mostrare
from core.lingua import tr, traduci


class FinestraFiltri(QDialog):
    """Caselle di spunta raggruppate; `lista` è il GameListPanel da filtrare."""

    def __init__(self, lista, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Filtri giochi"))
        self.setMinimumWidth(300)
        self._lista = lista
        self._caselle: list[QCheckBox] = []

        lay = QVBoxLayout(self)
        guida = QLabel(tr("Senza spunte in un gruppo, quel gruppo non esclude nulla."))
        guida.setWordWrap(True)
        lay.addWidget(guida)

        # Spuntata quando non c'è nessun filtro; spuntarla toglie tutti gli altri
        self._nessuno = QCheckBox(tr("Nessun filtro (tutti i giochi)"))
        self._nessuno.setEnabled(not lista.bloccata)
        self._nessuno.clicked.connect(lambda _: self._azzera())
        lay.addWidget(self._nessuno)

        attivi = lista.filtri()
        sezioni: dict[str, QVBoxLayout] = {}     # titolo di sezione → suo layout
        for chiave, titolo, voci in filtri_da_mostrare():
            # le scelte di un gruppo stanno in fila; se sono più di due, su due colonne
            riga = QHBoxLayout() if len(voci) <= 2 else QGridLayout()
            sezione = traduci(SEZIONI_FILTRI.get(chiave))
            if sezione is None:
                gruppo = QGroupBox(titolo)
                gruppo.setEnabled(not lista.bloccata)
                gruppo.setLayout(QVBoxLayout())
                lay.addWidget(gruppo)
                contenitore = gruppo.layout()
            else:
                if sezione not in sezioni:
                    gruppo = QGroupBox(sezione)
                    gruppo.setEnabled(not lista.bloccata)
                    gruppo.setLayout(QVBoxLayout())
                    lay.addWidget(gruppo)
                    sezioni[sezione] = gruppo.layout()
                contenitore = sezioni[sezione]
                etichetta = QLabel(titolo + ":")
                etichetta.setMinimumWidth(60)
                riga.addWidget(etichetta)
            for n, (testo, valore) in enumerate(voci):
                casella = QCheckBox(testo)
                casella.setChecked(valore in attivi[chiave])
                casella.toggled.connect(
                    lambda si, c=chiave, v=valore: self._cambia(c, v, si))
                if isinstance(riga, QGridLayout):
                    riga.addWidget(casella, n // 2, n % 2)
                else:
                    riga.addWidget(casella)
                self._caselle.append(casella)
            if isinstance(riga, QHBoxLayout):
                riga.addStretch(1)
            contenitore.addLayout(riga)

        self._conteggio = QLabel()
        self._conteggio.setWordWrap(True)
        lay.addWidget(self._conteggio)

        pulsanti = QDialogButtonBox()
        chiudi = pulsanti.addButton(tr("Chiudi"), QDialogButtonBox.ButtonRole.RejectRole)
        chiudi.setDefault(True)
        pulsanti.rejected.connect(self.reject)
        lay.addWidget(pulsanti)

        self._aggiorna_stato()

    def _cambia(self, chiave, valore, attivo: bool):
        self._lista.imposta_filtro(chiave, valore, attivo)
        self._aggiorna_stato()

    def _azzera(self):
        for casella in self._caselle:
            casella.blockSignals(True)
            casella.setChecked(False)
            casella.blockSignals(False)
        self._lista.azzera_filtri()
        self._aggiorna_stato()

    def _aggiorna_stato(self):
        """Allinea «Nessun filtro» e il conteggio dei giochi alle spunte."""
        self._nessuno.setChecked(not any(self._lista.filtri().values()))
        if self._lista.bloccata:
            self._conteggio.setText(tr("Analisi in corso: i filtri si cambiano quando è finita."))
            return
        mostrati, totale = self._lista.conteggio_filtri()
        self._conteggio.setText(tr("Giochi mostrati: {mostrati} di {totale}", mostrati=mostrati, totale=totale))
