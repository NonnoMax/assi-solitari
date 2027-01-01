"""
Riquadro «Configura il pulsante» del Designer tavolo.

Elenca le azioni che un pulsante può fare (quelle che il wizard sa generare senza
una carta da trascinare), dice che cosa serve a ognuna e fa scegliere su quali
zone agisce. Zone e regola mancanti le crea poi il wizard.
"""
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                             QLabel, QLineEdit, QVBoxLayout)

from core.azioni_pulsante import AZIONI, Azione, proposta, zone_doppie
from core.lingua import tr
from ui.palette import ACCENT, BG, BORDER, PANEL2, TEXT


class DialogoPulsante(QDialog):
    """
    zone: [(nome, tipo)] della scheda Tavolo. regola: la regola attuale del pulsante
    (dict di _MossaRow) o None, per ripartire dalle sue scelte.
    """

    def __init__(self, zone: list, regola: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Configura il pulsante"))
        self.setMinimumWidth(520)
        self._zone = zone
        self._regola = regola
        self._scelte: dict[str, QComboBox] = {}

        lay = QVBoxLayout(self)
        self.cb_azione = QComboBox()
        for a in AZIONI:
            self.cb_azione.addItem(tr(a.etichetta), a.chiave)
        lay.addWidget(QLabel(tr("Che cosa deve fare il pulsante?")))
        lay.addWidget(self.cb_azione)

        self.riquadro = QLabel()
        self.riquadro.setWordWrap(True)
        self.riquadro.setStyleSheet(f"background: {PANEL2}; color: {TEXT}; padding: 10px; "
                                    f"border: 1px solid {BORDER}; border-radius: 6px;")
        lay.addWidget(self.riquadro)

        self._form = QFormLayout()
        lay.addLayout(self._form)
        self.chk_attesa = QCheckBox(tr("Solo quando non ci sono altre mosse"))
        self.ed_param = QLineEdit()
        lay.addWidget(self.chk_attesa)
        lay.addWidget(self.ed_param)

        tasti = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                 | QDialogButtonBox.StandardButton.Cancel)
        tasti.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Crea"))
        tasti.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Annulla"))
        tasti.accepted.connect(self.accept)
        tasti.rejected.connect(self.reject)
        self._ok = tasti.button(QDialogButtonBox.StandardButton.Ok)
        lay.addWidget(tasti)
        self.setStyleSheet(f"QDialog {{ background: {BG}; }} QLabel, QCheckBox {{ color: {TEXT}; }}")

        if regola:
            self.cb_azione.setCurrentIndex(max(0, self.cb_azione.findData(regola["effetto"])))
        self.cb_azione.currentIndexChanged.connect(self._mostra)
        self._mostra()

    def azione(self) -> Azione:
        return AZIONI[self.cb_azione.currentIndex()]

    def _mostra(self):
        """Ricrea le scelte delle zone per l'azione selezionata."""
        a = self.azione()
        while self._form.rowCount():
            self._form.removeRow(0)
        self._scelte = {}
        scelte = proposta(a, self._zone, self._regola)
        for ruolo in a.ruoli:
            cb = QComboBox()
            if ruolo.facoltativo:
                cb.addItem(tr("(nessuna)"), "")
            for nome in scelte["ruoli"][ruolo.chiave]["adatte"]:
                cb.addItem(nome, nome)
            cb.addItem(f"➕ {tr('nuova zona')} ({ruolo.tipi[0]})", None)
            scelta = scelte["ruoli"][ruolo.chiave]["scelta"]
            cb.setCurrentIndex(cb.findData(scelta) if scelta is not None else cb.count() - 1)
            cb.currentIndexChanged.connect(self._aggiorna_riquadro)
            self._form.addRow(tr(ruolo.etichetta) + ":", cb)
            self._scelte[ruolo.chiave] = cb
        self.chk_attesa.setVisible(a.attesa is not None)
        self.chk_attesa.setChecked(scelte["attesa"])
        self.ed_param.setVisible(bool(a.aiuto_param))
        self.ed_param.setPlaceholderText(tr(a.aiuto_param))
        self.ed_param.setToolTip(tr(a.aiuto_param))
        self.ed_param.setText(scelte["param"])
        self._aggiorna_riquadro()

    def _aggiorna_riquadro(self):
        """Che cosa serve, che cosa si crea adesso e che cosa resta da fare."""
        a = self.azione()
        nomi = {r.chiave: (self._scelte[r.chiave].currentData() or f"<{r.chiave}>")
                for r in a.ruoli}
        righe = []
        for r in a.ruoli:
            scelta = self._scelte[r.chiave].currentData()
            if scelta == "":
                continue
            righe.append(f"• {tr(r.etichetta)}: " + (
                tr("<b>{scelta}</b>, già nel passo 2", scelta=scelta) if scelta else
                tr("<b>nuova zona</b> di tipo {tipi}, creata nel passo 2", tipi=r.tipi[0])))
        doppie = zone_doppie(c.currentData() for c in self._scelte.values())
        self._ok.setEnabled(not doppie)
        errore = (f"<p style='color:{ACCENT}'><b>{tr('La stessa zona è scelta due volte.')}</b></p>"
                  if doppie else "")
        self.riquadro.setText(
            tr("<p>{spiegazione}</p><p><b>Serve</b><br>{elenco}<br>"
               "• la regola «{regola}» nel passo 4, creata insieme</p>"
               "<p><b>Resta da fare a mano</b><br>",
               spiegazione=tr(a.spiegazione), elenco='<br>'.join(righe), regola=a.regola)
            + "<br>".join("• " + tr(t, **nomi) for t in a.a_mano) + "</p>" + errore)
        # un'etichetta che va a capo non chiede da sé l'altezza che le serve
        self.riquadro.setMinimumHeight(0)
        margini = self.layout().contentsMargins()
        larghezza = max(self.width(), self.minimumWidth()) - margini.left() - margini.right()
        self.riquadro.setMinimumHeight(self.riquadro.heightForWidth(larghezza))
        self.adjustSize()

    def scelta(self) -> dict:
        """{"azione": Azione, "zone": {ruolo: nome | None (da creare) | "" (nessuna)},
        "attesa": bool, "param": str}."""
        a = self.azione()
        return {"azione": a,
                "zone": {chiave: cb.currentData() for chiave, cb in self._scelte.items()},
                "attesa": a.attesa is not None and self.chk_attesa.isChecked(),
                "param": self.ed_param.text().strip()}
