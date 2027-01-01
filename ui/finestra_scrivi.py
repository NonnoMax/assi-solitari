"""
ui/finestra_scrivi.py
=====================
«Aiuto → Scrivi all'autore…»: il messaggio, i dati tecnici da mandare o no, e i modi per
inviarlo. Non è modale, così si può tornare al gioco mentre si scrive. Testi e indirizzi stanno
in ``core/commenti.py``, comune con la pagina web.
"""
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel,
                             QPlainTextEdit, QPushButton, QVBoxLayout,
                             QWidget)

from core import commenti, info_app
from core.lingua import tr


class FinestraScrivi(QDialog):
    #: quello che si stava scrivendo: riaprendo la finestra c'è ancora
    _bozza = ""
    #: stelle scelte, 0 = nessuna; restano come la bozza
    _voto = 0

    def __init__(self, gioco: str = "", parametri: str = "", seme=None, parent=None):
        super().__init__(parent)
        self._gioco = gioco
        self.setWindowTitle(tr("Scrivi all'autore — {nome}", nome=tr(info_app.NOME)))
        self.resize(600, 560)
        lay = QVBoxLayout(self)
        nota = QLabel(tr(commenti.NOTA))
        nota.setWordWrap(True)
        lay.addWidget(nota)
        self._tipo = QComboBox()
        for chiave, voce, _ in commenti.TIPI:
            self._tipo.addItem(tr(voce), chiave)
        lay.addWidget(self._tipo)
        self._riga_voto = QWidget()
        stelle = QHBoxLayout(self._riga_voto)
        stelle.setContentsMargins(0, 0, 0, 0)
        stelle.addWidget(QLabel(tr("Il tuo voto:")))
        self._stelle = []
        for n in range(1, commenti.VOTO_MASSIMO + 1):
            b = QPushButton()
            b.setFlat(True)
            b.setAutoDefault(False)
            b.setFixedWidth(34)
            b.setStyleSheet("font-size: 20px")
            b.setAccessibleName(tr("{n} su {massimo}", n=n, massimo=commenti.VOTO_MASSIMO))
            b.clicked.connect(lambda _=False, n=n: self._vota(n))
            self._stelle.append(b)
            stelle.addWidget(b)
        self._voto_detto = QLabel()
        stelle.addWidget(self._voto_detto)
        stelle.addStretch()
        lay.addWidget(self._riga_voto)
        self._testo = QPlainTextEdit(FinestraScrivi._bozza)
        self._testo.setTabChangesFocus(True)
        lay.addWidget(self._testo, stretch=3)
        self._con_dati = QCheckBox(tr("Aggiungi i dati tecnici (li puoi correggere)"))
        self._con_dati.setChecked(True)
        lay.addWidget(self._con_dati)
        # per il voto bastano versione e sistema: i due testi si tengono da parte, con le correzioni
        completi = commenti.dati_tecnici(commenti.sistema(), gioco, parametri, seme)
        self._dati_per_voto = {False: completi, True: commenti.dati_tecnici(commenti.sistema())}
        self._per_voto = False
        self._dati = QPlainTextEdit(completi)
        self._dati.setAccessibleName(tr("Dati tecnici"))
        self._dati.setTabChangesFocus(True)
        self._con_dati.toggled.connect(self._dati.setEnabled)
        lay.addWidget(self._dati, stretch=2)
        self._esito = QLabel()
        self._esito.setWordWrap(True)
        self._esito.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)   # l'indirizzo si copia
        self._esito.hide()
        lay.addWidget(self._esito)

        riga = QHBoxLayout()
        b_email = QPushButton(tr("Prepara l'email"))
        b_email.setToolTip(tr("Apre il tuo programma di posta con il messaggio per {contatto}",
                              contatto=info_app.CONTATTO))
        b_email.clicked.connect(self._email)
        b_github = QPushButton(tr("Segnala su GitHub"))
        b_github.setToolTip(tr("Apre la pagina già compilata: serve un account, e la segnalazione è pubblica"))
        b_github.clicked.connect(self._github)
        b_github.setVisible(bool(info_app.SEGNALAZIONI))
        b_copia = QPushButton(tr("Copia il testo"))
        b_copia.setToolTip(tr("Da incollare nella posta aperta nel browser"))
        b_copia.clicked.connect(self._copia)
        b_chiudi = QPushButton(tr("Chiudi"))
        b_chiudi.clicked.connect(self.close)
        self._invii = (b_email, b_github, b_copia)
        for b in self._invii:
            b.setAutoDefault(False)
            riga.addWidget(b)
        riga.addStretch()
        riga.addWidget(b_chiudi)
        lay.addLayout(riga)
        self._testo.textChanged.connect(self._cambiato)
        self._tipo.currentIndexChanged.connect(self._tipo_cambiato)
        self._vota(FinestraScrivi._voto)
        self._tipo_cambiato()
        self._testo.setFocus()

    def _cambiato(self):
        FinestraScrivi._bozza = self._testo.toPlainText()
        pronto = FinestraScrivi._voto > 0 if self._per_voto else bool(FinestraScrivi._bozza.strip())
        for b in self._invii:
            b.setEnabled(pronto)

    def _tipo_cambiato(self):
        per_voto = self._tipo.currentData() == "voto"
        if per_voto != self._per_voto:
            self._dati_per_voto[self._per_voto] = self._dati.toPlainText()
            self._dati.setPlainText(self._dati_per_voto[per_voto])
            self._per_voto = per_voto
        self._riga_voto.setVisible(per_voto)
        self._testo.setPlaceholderText(tr(commenti.SUGGERIMENTO_VOTO if per_voto else commenti.SUGGERIMENTO))
        self._cambiato()

    def _vota(self, voto: int):
        FinestraScrivi._voto = voto
        for n, b in enumerate(self._stelle, 1):
            b.setText("★" if n <= voto else "☆")
        self._voto_detto.setText(tr("{n} su {massimo}", n=voto, massimo=commenti.VOTO_MASSIMO) if voto else "")
        self._cambiato()

    def _messaggio(self) -> tuple[str, str]:
        dati = self._dati.toPlainText().strip() if self._con_dati.isChecked() else ""
        return commenti.componi(self._tipo.currentData(), self._testo.toPlainText(), self._gioco, dati,
                                FinestraScrivi._voto)

    def _di(self, testo: str):
        self._esito.setText(testo)
        self._esito.show()

    def _apri(self, indirizzo: str, lungo: bool, testo: str) -> bool:
        if lungo:
            QApplication.clipboard().setText(testo)
        return QDesktopServices.openUrl(QUrl.fromEncoded(indirizzo.encode("ascii")))

    def _email(self):
        oggetto, testo = self._messaggio()
        indirizzo, lungo = commenti.indirizzo_email(oggetto, testo)
        aperta = self._apri(indirizzo, lungo, testo)
        inizio = (tr("Il messaggio è lungo: l'ho copiato, incollalo nell'email. ") if lungo else "") if aperta else ""
        self._di(tr("{inizio}Se il programma di posta non si apre o non invia, premi «Copia il testo» e scrivi "
                    "a {contatto}.", inizio=inizio, contatto=info_app.CONTATTO))

    def _github(self):
        oggetto, testo = self._messaggio()
        indirizzo, lungo = commenti.indirizzo_github(oggetto, testo)
        if not self._apri(indirizzo, lungo, testo):
            self._di(tr("Non riesco ad aprire il browser: la pagina è {segnalazioni}",
                        segnalazioni=info_app.SEGNALAZIONI))
        elif lungo:
            self._di(tr("Il messaggio è lungo: l'ho copiato, incollalo nella pagina."))

    def _copia(self):
        oggetto, testo = self._messaggio()
        QApplication.clipboard().setText(f"{oggetto}\n\n{testo}")
        self._di(tr("Copiato: la prima riga è l'oggetto. Incollalo in un'email a {contatto}.",
                    contatto=info_app.CONTATTO))
