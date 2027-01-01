"""
ui/finestra_percorsi.py
=======================
Finestra «Opzioni → Percorsi…»: sceglie la cartella di ogni tipo di file che
l'applicazione salva (vedi core/percorsi.py).

Se cambia la cartella di un backup, propone di spostarci i backup già
presenti: altrimenti annullamenti e ripristini non li troverebbero più.
"""
import os
import shutil

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QDialogButtonBox, QFileDialog, QMessageBox, QScrollArea, QWidget,
)

from core import percorsi
from core.lingua import tr

#: voci i cui contenuti servono ad annullare o ripristinare: vanno spostati
_DA_SPOSTARE = ("backup_giochi", "backup_correzioni", "backup_docstring")


class FinestraPercorsi(QDialog):
    """Elenco delle cartelle configurabili, con Sfoglia e Predefinita."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Percorsi"))
        self.setMinimumWidth(780)
        self.resize(820, 640)
        self._campi: dict[str, QLineEdit] = {}

        lay = QVBoxLayout(self)
        intro = QLabel(tr("Cartelle in cui l'Analizzatore salva i suoi file, una per tipo (si "
                          "sfogliano da File → File salvati…). Valgono anche per i "
                          "comandi da terminale (tools.*). Le scelte sono salvate in percorsi.json "
                          "fra i dati dell'utente: ")
                       + percorsi.DATI)
        intro.setWordWrap(True)
        lay.addWidget(intro)

        griglia = QGridLayout()
        for riga, chiave in enumerate(percorsi.PERCORSI):
            etichetta, descrizione = percorsi.etichetta(chiave), percorsi.descrizione(chiave)
            lbl = QLabel(f"<b>{etichetta}</b>")
            lbl.setToolTip(descrizione)
            campo = QLineEdit(percorsi.cartella(chiave))
            campo.setToolTip(descrizione)
            campo.setPlaceholderText(percorsi.predefinito(chiave))
            sfoglia = QPushButton(tr("Sfoglia…"))
            sfoglia.clicked.connect(lambda _=False, c=campo, e=etichetta: self._sfoglia(c, e))
            predef = QPushButton(tr("Predefinita"))
            predef.setToolTip(percorsi.predefinito(chiave))
            predef.clicked.connect(lambda _=False, c=campo, k=chiave: c.setText(percorsi.predefinito(k)))
            nota = QLabel(descrizione)
            nota.setWordWrap(True)
            nota.setStyleSheet("color: gray; font-size: 11px;")
            griglia.addWidget(lbl, 2 * riga, 0)
            griglia.addWidget(campo, 2 * riga, 1)
            griglia.addWidget(sfoglia, 2 * riga, 2)
            griglia.addWidget(predef, 2 * riga, 3)
            griglia.addWidget(nota, 2 * riga + 1, 1, 1, 3)
            self._campi[chiave] = campo
        griglia.setColumnStretch(1, 1)
        contenuto = QWidget()
        contenuto.setLayout(griglia)
        scorri = QScrollArea()
        scorri.setWidgetResizable(True)
        scorri.setWidget(contenuto)
        lay.addWidget(scorri, 1)

        bottoni = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        bottoni.accepted.connect(self._conferma)
        bottoni.rejected.connect(self.reject)
        lay.addWidget(bottoni)

    def _sfoglia(self, campo: QLineEdit, etichetta: str):
        scelta = QFileDialog.getExistingDirectory(self, etichetta, campo.text() or percorsi.DATI)
        if scelta:
            campo.setText(scelta)

    def _conferma(self):
        scelte, spostamenti = {}, []
        for chiave, campo in self._campi.items():
            testo = campo.text().strip() or percorsi.predefinito(chiave)
            nuova = os.path.normpath(os.path.abspath(
                testo if os.path.isabs(testo) else os.path.join(percorsi.DATI, testo)))
            vecchia = percorsi.cartella(chiave)
            if os.path.exists(nuova) and not os.path.isdir(nuova):
                QMessageBox.warning(self, tr("Percorsi"), tr("{nuova} esiste ma non è una cartella.", nuova=nuova))
                return
            scelte[chiave] = nuova
            if chiave in _DA_SPOSTARE and nuova.startswith(vecchia + os.sep):
                QMessageBox.warning(self, tr("Percorsi"),
                                    tr("{percorsi}: la nuova cartella non può "
                                       "stare dentro quella attuale ({mostra}).",
                                       percorsi=percorsi.etichetta(chiave), mostra=percorsi.mostra(vecchia)))
                return
            if (chiave in _DA_SPOSTARE and nuova != vecchia
                    and os.path.isdir(vecchia) and os.listdir(vecchia)):
                spostamenti.append((chiave, vecchia, nuova))

        for chiave, vecchia, nuova in spostamenti:
            etichetta = percorsi.etichetta(chiave)
            risposta = QMessageBox.question(
                self, tr("Percorsi"),
                tr("{etichetta}: in {mostra} ci sono dei backup.\n\n"
                   "Li sposto in {mostra2}? Se restano dove sono, annullamenti e "
                   "ripristini non li troveranno finché la cartella non torna quella di prima.",
                   etichetta=etichetta, mostra=percorsi.mostra(vecchia), mostra2=percorsi.mostra(nuova)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Yes)
            if risposta == QMessageBox.StandardButton.Cancel:
                return
            if risposta == QMessageBox.StandardButton.Yes:
                rimasti = _sposta_contenuto(vecchia, nuova)
                if rimasti:
                    QMessageBox.warning(
                        self, tr("Percorsi"),
                        tr("Non ho spostato, perché esistono già in {mostra}:\n\n", mostra=percorsi.mostra(nuova))
                        + "\n".join(rimasti))

        try:
            percorsi.salva(scelte)
        except OSError as e:
            QMessageBox.critical(self, tr("Percorsi"), tr("Non riesco a salvare percorsi.json:\n{errore}", errore=e))
            return
        self.accept()


def _sposta_contenuto(vecchia: str, nuova: str) -> list[str]:
    """Sposta ogni voce di `vecchia` in `nuova`; restituisce quelle già presenti, non spostate."""
    os.makedirs(nuova, exist_ok=True)
    rimasti = []
    for voce in sorted(os.listdir(vecchia)):
        origine, destinazione = os.path.join(vecchia, voce), os.path.join(nuova, voce)
        if os.path.exists(destinazione):
            rimasti.append(voce)
            continue
        shutil.move(origine, destinazione)
    if not os.listdir(vecchia):
        os.rmdir(vecchia)
    return rimasti
