"""
ui/finestra_esempi.py
=====================
Finestra «Esempi» del Wizard Nuovo Gioco: elenco degli esempi, cioè delle
analisi del gioco salvate nella cartella analisi/ (formato
docs/formato_analisi_gioco.md), con la loro descrizione e i pulsanti per:

  • caricare l'esempio nel wizard;
  • importare un file di analisi tra gli esempi (lo copia in analisi/);
  • esportare l'esempio in un file, da ricaricare poi nel wizard o da dare a
    qualcun altro;
  • salvare la configurazione attuale del wizard come nuovo esempio;
  • togliere un esempio dall'elenco.

La finestra non tocca il wizard: chi la apre riceve il percorso scelto con
il segnale ``carica`` e lo importa come «Importa da esempio…».
"""
import os
import shutil

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem, QTextBrowser,
    QPushButton, QLabel, QFileDialog, QMessageBox, QSplitter,
)

from core import percorsi
from core.lingua import tr
from ui.casella_non_applicabili import CasellaNonApplicabili, mostra as mostra_na
from ui import analisi_gioco as ag


def _html(testo: str) -> str:
    """Testo semplice in HTML: caratteri speciali e a capo."""
    return (testo.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace("\n", "<br>"))


def descrizione_html(analisi: dict, percorso: str) -> str:
    """Scheda di un esempio: titolo, fonte, descrizione, mazzo, assunzioni e limiti."""
    g, m = analisi.get("gioco", {}), analisi.get("mazzo", {})
    righe = [f"<h3>{_html(g.get('titolo') or g.get('nome', ''))}</h3>",
             tr("<p><b>Nome del gioco:</b> {html}<br>"
                "<b>File:</b> {html2}", html=_html(g.get('nome', '')), html2=_html(percorsi.mostra(percorso)))]
    fonte = g.get("fonte", "")
    if fonte.startswith(("http://", "https://")):
        righe.append(tr("<br><b>Fonte:</b> <a href='{fonte}'>{html}</a>", fonte=fonte, html=_html(fonte)))
    elif fonte:
        righe.append(tr("<br><b>Fonte:</b> {html}", html=_html(fonte)))
    copie = m.get("copie", 1)
    righe.append(tr("<br><b>Mazzo:</b> {valori} carte, semi {html}",
                    valori=m.get('valori', '52'), html=_html(m.get('semi', 'cqfp')))
                 + (tr(", {copie} copie", copie=copie) if copie and copie != 1 else "") + "</p>")
    if g.get("descrizione"):
        righe.append(ag.descrizione_html(g["descrizione"], mostra_na()))
    strategia = analisi.get("strategia", {})
    if strategia:
        righe.append(tr("<p><b>Strategia:</b> {html}", html=_html(strategia.get('modello', '')))
                     + (tr(", look-ahead fino a {lookahead_max}", lookahead_max=strategia['lookahead_max'])
                        if strategia.get("lookahead_max") else "") + "</p>")
    for titolo, chiave in ((tr("Assunzioni"), "assunzioni"),
                           (tr("Regole non esprimibili nel wizard"), "regole_non_esprimibili")):
        voci = analisi.get(chiave) or []
        if voci:
            righe.append(tr("<p><b>{titolo}:</b></p><ul>", titolo=titolo)
                         + "".join(f"<li>{_html(str(v))}</li>" for v in voci) + "</ul>")
    errori = ag.verifica(analisi)
    if errori:
        righe.append(tr("<p><b>Errori (l'esempio non si può caricare così):</b></p><ul>")
                     + "".join(f"<li>{_html(e)}</li>" for e in errori) + "</ul>")
    return "".join(righe)


class FinestraEsempi(QDialog):
    """Elenco degli esempi (analisi in analisi/) con descrizione e pulsanti."""

    #: percorso dell'analisi da caricare nel wizard
    carica = pyqtSignal(str)

    def __init__(self, analisi_wizard=None, parent=None):
        """
        analisi_wizard: funzione senza argomenti che restituisce la configurazione
        attuale del wizard come analisi (per «Salva il wizard come esempio»).
        """
        super().__init__(parent)
        self.setWindowTitle(tr("Esempi"))
        self.resize(900, 560)
        self._analisi_wizard = analisi_wizard

        lay = QVBoxLayout(self)
        intro = QLabel(tr("Gli esempi sono analisi di giochi (file JSON nella cartella "
                          "<code>analisi/</code>, formato <code>docs/formato_analisi_gioco.md</code>). "
                          "Scegline uno e caricalo nel wizard; puoi anche importarne uno da un file, "
                          "esportarlo per ricaricarlo più tardi, o salvare come esempio il gioco "
                          "che stai costruendo."))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        divisore = QSplitter(Qt.Orientation.Horizontal)
        self._lista = QListWidget()
        self._lista.currentItemChanged.connect(self._mostra)
        self._lista.itemDoubleClicked.connect(lambda _: self._carica())
        self._scheda = QTextBrowser()
        self._scheda.setOpenExternalLinks(True)
        divisore.addWidget(self._lista)
        divisore.addWidget(self._scheda)
        divisore.setStretchFactor(0, 1)
        divisore.setStretchFactor(1, 2)
        lay.addWidget(divisore, 1)
        lay.addWidget(CasellaNonApplicabili(self._mostra))

        pulsanti = QHBoxLayout()
        self._btn_carica = QPushButton(tr("Carica nel wizard"))
        self._btn_carica.setDefault(True)
        self._btn_carica.setToolTip(tr("Riempie il wizard con l'esempio scelto (anche con doppio clic)"))
        self._btn_carica.clicked.connect(self._carica)
        btn_importa = QPushButton(tr("Importa…"))
        btn_importa.setToolTip(tr("Aggiunge agli esempi un file di analisi (lo copia in analisi/)"))
        btn_importa.clicked.connect(self._importa)
        self._btn_esporta = QPushButton(tr("Esporta…"))
        self._btn_esporta.setToolTip(tr("Salva l'esempio scelto in un file, da reimportare nel wizard"))
        self._btn_esporta.clicked.connect(self._esporta)
        btn_salva = QPushButton(tr("Salva il wizard come esempio…"))
        btn_salva.setToolTip(tr("Aggiunge agli esempi la configurazione attuale del wizard"))
        btn_salva.clicked.connect(self._salva_wizard)
        btn_salva.setEnabled(analisi_wizard is not None)
        self._btn_togli = QPushButton(tr("Togli dall'elenco…"))
        self._btn_togli.setToolTip(tr("Cancella il file dell'esempio dalla cartella analisi/"))
        self._btn_togli.clicked.connect(self._togli)
        btn_chiudi = QPushButton(tr("Chiudi"))
        btn_chiudi.clicked.connect(self.reject)
        for b in (self._btn_carica, btn_importa, self._btn_esporta, btn_salva, self._btn_togli):
            pulsanti.addWidget(b)
        pulsanti.addStretch()
        pulsanti.addWidget(btn_chiudi)
        lay.addLayout(pulsanti)

        self.aggiorna()

    # ------------------------------------------------------------------
    def aggiorna(self, scegli: str | None = None):
        """Rilegge la cartella analisi/; scegli = percorso da selezionare."""
        self._lista.clear()
        for titolo, percorso in ag.analisi_disponibili():
            voce = QListWidgetItem(f"{titolo}  ({os.path.basename(percorso)})")
            voce.setData(Qt.ItemDataRole.UserRole, percorso)
            self._lista.addItem(voce)
            if scegli and os.path.samefile(percorso, scegli):
                self._lista.setCurrentItem(voce)
        if self._lista.currentItem() is None and self._lista.count():
            self._lista.setCurrentRow(0)
        self._mostra()

    def percorso_scelto(self) -> str | None:
        voce = self._lista.currentItem()
        return voce.data(Qt.ItemDataRole.UserRole) if voce else None

    def _mostra(self, *_):
        percorso = self.percorso_scelto()
        for b in (self._btn_carica, self._btn_esporta, self._btn_togli):
            b.setEnabled(percorso is not None)
        if percorso is None:
            self._scheda.setHtml(tr("<p>Nessun esempio nella cartella analisi/.</p>"))
            return
        try:
            self._scheda.setHtml(descrizione_html(ag.leggi(percorso), percorso))
        except (OSError, ValueError) as e:
            self._scheda.setHtml(tr("<p>Il file non si legge: {html}</p>", html=_html(str(e))))

    # ------------------------------------------------------------------
    def _carica(self):
        percorso = self.percorso_scelto()
        if percorso:
            self.carica.emit(percorso)
            self.accept()

    def _importa(self):
        sorgente, _ = QFileDialog.getOpenFileName(self, tr("Importa esempio"), os.path.expanduser("~"),
                                                  tr("Analisi gioco (*.json)"))
        if not sorgente:
            return
        try:
            analisi = ag.leggi(sorgente)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, tr("Importa esempio"), tr("Il file non si legge:\n\n{errore}", errore=e))
            return
        errori = ag.verifica(analisi)
        if errori:
            QMessageBox.warning(self, tr("Importa esempio"),
                                tr("Il file non è un'analisi valida:\n\n") + "\n".join(f"• {e}" for e in errori))
            return
        destinazione = os.path.join(ag.CARTELLA_ANALISI, os.path.basename(sorgente))
        if os.path.abspath(sorgente) != os.path.abspath(destinazione):
            if os.path.exists(destinazione) and QMessageBox.question(
                    self, tr("Importa esempio"),
                    tr("C'è già un esempio {basename}: lo sostituisco?", basename=os.path.basename(destinazione))
            ) != QMessageBox.StandardButton.Yes:
                return
            os.makedirs(ag.CARTELLA_ANALISI, exist_ok=True)
            shutil.copyfile(sorgente, destinazione)
        self.aggiorna(destinazione)

    def _esporta(self):
        percorso = self.percorso_scelto()
        if not percorso:
            return
        destinazione, _ = QFileDialog.getSaveFileName(
            self, tr("Esporta esempio"),
            percorsi.proposta("analisi_esportate", os.path.basename(percorso)),
            tr("Analisi gioco (*.json)"))
        if destinazione and os.path.abspath(destinazione) != os.path.abspath(percorso):
            shutil.copyfile(percorso, destinazione)
            QMessageBox.information(self, tr("Esporta esempio"),
                                    tr("Esempio salvato in {destinazione}.\n\nPer ricaricarlo: "
                                       "Esempi → Importa…, oppure Esempi → Importa da esempio….",
                                       destinazione=destinazione))

    def _salva_wizard(self):
        analisi = self._analisi_wizard()
        nome = analisi.get("gioco", {}).get("nome", "S_Gioco")
        destinazione = os.path.join(ag.CARTELLA_ANALISI, f"{nome}.json")
        if os.path.exists(destinazione) and QMessageBox.question(
                self, tr("Salva il wizard come esempio"),
                tr("C'è già un esempio {nome}.json: lo sostituisco con la configurazione del wizard?", nome=nome)
        ) != QMessageBox.StandardButton.Yes:
            return
        ag.scrivi(analisi, destinazione)
        self.aggiorna(destinazione)

    def _togli(self):
        percorso = self.percorso_scelto()
        if not percorso:
            return
        if not ag.si_puo_togliere(percorso):
            QMessageBox.information(self, tr("Togli dall'elenco"),
                                    tr("Questo esempio è fornito con il programma: non si può togliere."))
            return
        if QMessageBox.question(
                self, tr("Togli dall'elenco"),
                tr("Cancello {mostra}? Il file non si può recuperare "
                   "(se ti serve ancora, prima esportalo).", mostra=percorsi.mostra(percorso))
        ) != QMessageBox.StandardButton.Yes:
            return
        os.remove(percorso)
        self.aggiorna()
