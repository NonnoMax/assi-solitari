"""
ui/log_comandi.py
=================
Osserva tutta l'interfaccia e scrive nel log delle operazioni (core/log_operazioni.py)
ogni comando dato dall'utente, in qualunque finestra:

* voci di menu (barra dei menu, menu contestuali) → ``QAction.triggered``;
* pulsanti e caselle → ``clicked`` (per le caselle anche «acceso»/«spento»);
* tasti rapidi (``QShortcut``) → come il pulsante della finestra che ha quel tasto
  tra parentesi nel testo («Salva partita  (Ctrl+S)»), altrimenti «Tasto Ctrl+S»;
* scelte negli elenchi a tendina → ``QComboBox.activated`` (solo nel log, non nel
  catalogo dei comandi da collaudare).

I comandi presenti nelle finestre aperte entrano anche nel catalogo dei comandi visti,
per «Comandi mai eseguiti». Un filtro di eventi installato sull'applicazione aggancia
i widget quando vengono preparati (Polish) e le azioni quando si mostra la loro finestra
o il loro menu. Un errore del log non ferma mai l'applicazione.
"""
import sys

from PyQt6.QtCore import QEvent, QObject, QTimer
from PyQt6.QtGui import QAction, QShortcut
from PyQt6.QtWidgets import (QAbstractButton, QCheckBox, QColorDialog, QComboBox, QFileDialog,
                             QInputDialog, QMenu, QMessageBox, QRadioButton, QWidget)

from core import lingua
from core import log_operazioni as log
from core.lingua import tr

#: dialoghi standard di Qt: i loro pulsanti (Sì, No, Apri…) sono risposte, non comandi
_DIALOGHI_QT = (QMessageBox, QFileDialog, QInputDialog, QColorDialog)

#: nome del tasto in QKeySequence → come compare nel testo dei pulsanti
_TASTI = {"Left": "←", "Right": "→", "Up": "↑", "Down": "↓", "Del": "Canc"}

_PROPRIETA = "_log_operazioni"


def _modulo(oggetto) -> str:
    """Il modulo del primo oggetto, risalendo i genitori, definito dall'applicazione
    (non da PyQt): la finestra o il pannello che ha costruito il comando."""
    o = oggetto
    while o is not None:
        m = type(o).__module__
        if not m.startswith(("PyQt6", "sip", "builtins")):
            return m
        o = o.parent()
    return ""


def _finestra(oggetto) -> QWidget | None:
    """La finestra del comando (per un'azione: quella del widget che la contiene)."""
    o = oggetto
    while o is not None and not isinstance(o, QWidget):
        o = o.parent()
    if o is None:
        return None
    w = o.window()
    # un menu è una finestra a sé: conta la finestra da cui si apre
    while isinstance(w, QMenu) and w.parentWidget() is not None:
        w = w.parentWidget().window()
    return w


def _titolo(oggetto) -> str:
    w = _finestra(oggetto)
    return w.windowTitle() if w is not None else ""


def _in_dialogo_qt(oggetto) -> bool:
    w = _finestra(oggetto)
    return isinstance(w, _DIALOGHI_QT)


def _testo(oggetto) -> str:
    # i pulsanti abbreviati o a icona dicono il nome per esteso nella proprietà «comando»
    if oggetto.property("comando"):
        return lingua.originale(oggetto.property("comando")).strip()
    testo = oggetto.text() if hasattr(oggetto, "text") else ""
    return (lingua.originale(testo or "").strip()
            or lingua.originale(oggetto.toolTip() or "").strip().split("\n")[0][:60])


def _tipo(oggetto) -> str:
    if isinstance(oggetto, QAction):
        return log.MENU
    if isinstance(oggetto, (QCheckBox, QRadioButton)):
        return log.CASELLA
    return log.PULSANTE


class _Osservatore(QObject):
    """Filtro di eventi dell'applicazione: aggancia i comandi e li scrive nel log."""

    def __init__(self, app):
        super().__init__(app)
        self._visti_noti = set(log.leggi_visti())
        self._visti_nuovi = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(800)
        self._timer.timeout.connect(self._salva_visti)

    # ── eventi ────────────────────────────────────────────────────────
    def eventFilter(self, oggetto, evento):
        try:
            t = evento.type()
            if t == QEvent.Type.Polish and isinstance(oggetto, (QAbstractButton, QComboBox)):
                self._aggancia(oggetto)
            elif t == QEvent.Type.Show and isinstance(oggetto, QWidget) and oggetto.isWindow():
                self.aggancia_finestra(oggetto)
        except Exception as e:                  # il log non ferma mai l'applicazione
            print(f"Log operazioni: {e}", file=sys.stderr)
        return False

    def aggancia_finestra(self, finestra):
        """Aggancia azioni, pulsanti e tasti rapidi di una finestra (o di un menu)."""
        for azione in ([*finestra.actions()] if isinstance(finestra, QMenu)
                       else finestra.findChildren(QAction)):
            self._aggancia(azione)
        for pulsante in finestra.findChildren(QAbstractButton):
            self._aggancia(pulsante)
        for scorciatoia in finestra.findChildren(QShortcut):
            # i tasti rapidi con il loro segnale: così non serve il filtro di eventi
            if not scorciatoia.property(_PROPRIETA):
                scorciatoia.setProperty(_PROPRIETA, True)
                scorciatoia.activated.connect(lambda s=scorciatoia: self._tasto(s))

    # ── aggancio ──────────────────────────────────────────────────────
    def _aggancia(self, oggetto):
        if oggetto.property(_PROPRIETA):
            if not isinstance(oggetto, QComboBox):
                self._vedi(oggetto)             # il testo può essere cambiato
            return
        if isinstance(oggetto, QAction):
            if oggetto.isSeparator() or oggetto.menu() is not None:
                return
            oggetto.setProperty(_PROPRIETA, True)
            oggetto.triggered.connect(lambda acceso=False, a=oggetto: self._comando(a, acceso))
        elif isinstance(oggetto, QComboBox):
            oggetto.setProperty(_PROPRIETA, True)
            oggetto.activated.connect(lambda i, c=oggetto: self._scelta(c, i))
            return
        else:
            oggetto.setProperty(_PROPRIETA, True)
            oggetto.clicked.connect(lambda acceso=False, b=oggetto: self._comando(b, acceso))
        self._vedi(oggetto)

    def _vedi(self, oggetto):
        """Il comando entra nel catalogo dei comandi visti (salvato poco dopo, a gruppi)."""
        testo = _testo(oggetto)
        modulo = _modulo(oggetto)
        if not testo or not modulo or _in_dialogo_qt(oggetto):
            return
        chiave = log.normalizza(testo)
        if len(chiave) <= 1 or (modulo, chiave) in self._visti_noti:
            return
        self._visti_noti.add((modulo, chiave))
        self._visti_nuovi[(modulo, chiave)] = {"tipo": _tipo(oggetto), "testo": testo,
                                               "titolo": _titolo(oggetto)}
        self._timer.start()

    def _salva_visti(self):
        nuovi, self._visti_nuovi = self._visti_nuovi, {}
        try:
            log.aggiungi_visti(nuovi)
        except OSError as e:
            print(f"Log operazioni: {e}", file=sys.stderr)

    # ── registrazione ─────────────────────────────────────────────────
    def _scrivi(self, oggetto, comando, tipo, dettaglio=""):
        try:
            log.registra(_modulo(oggetto), comando, tipo, _titolo(oggetto), dettaglio)
        except OSError as e:
            print(f"Log operazioni: {e}", file=sys.stderr)

    def _comando(self, oggetto, acceso):
        testo = _testo(oggetto)
        if not testo:
            return
        tipo = "risposta" if _in_dialogo_qt(oggetto) else _tipo(oggetto)
        dettaglio = ("acceso" if acceso else "spento") if oggetto.isCheckable() else ""
        self._scrivi(oggetto, testo, tipo, dettaglio)

    def _scelta(self, combo, indice):
        nome = (combo.toolTip() or combo.accessibleName() or "elenco").split("\n")[0].split(".")[0][:50]
        self._scrivi(combo, f"{nome} → {combo.itemText(indice)}", log.SCELTA)

    def _tasto(self, scorciatoia):
        tasto = scorciatoia.key().toString()
        if not tasto:
            return
        finestra = _finestra(scorciatoia)
        nel_testo = f"({_TASTI.get(tasto, tasto)})"
        if finestra is not None:
            for b in finestra.findChildren(QAbstractButton):
                if nel_testo in b.text() or b.property("tasto") == _TASTI.get(tasto, tasto):
                    # il tasto fa quello che fa il pulsante: conta come quel comando
                    self._scrivi(b, _testo(b), log.TASTO, tr("tasto {tasto}", tasto=tasto))
                    return
        self._scrivi(scorciatoia, tr("Tasto {tasto}", tasto=tasto), log.TASTO)


#: analisi in corso: finché ce n'è una il filtro di eventi è tolto (vedi durante_analisi)
_sospeso = 0


def installa(app):
    """Attiva il log delle operazioni per tutta l'applicazione."""
    app._log_operazioni = _Osservatore(app)       # riferimento: evita che venga distrutto
    app.installEventFilter(app._log_operazioni)


def durante_analisi(thread):
    """Toglie il filtro di eventi finché il thread di un'analisi lavora (va chiamata prima
    di ``thread.start()``). Il filtro, in Python, è chiamato per ogni evento della finestra e
    ogni volta deve riprendere l'interprete al thread dell'analisi: con il log attivo la
    finestra rispondeva con secondi di ritardo e il clic su Stop arrivava troppo tardi.
    I comandi già agganciati si registrano lo stesso (con i loro segnali); a fine analisi
    il filtro torna e si agganciano i comandi delle finestre aperte nel frattempo."""
    from PyQt6.QtWidgets import QApplication
    global _sospeso
    app = QApplication.instance()
    osservatore = getattr(app, "_log_operazioni", None)
    if osservatore is None:
        return
    if _sospeso == 0:
        app.removeEventFilter(osservatore)
    _sospeso += 1

    def riprendi():
        global _sospeso
        _sospeso -= 1
        if _sospeso == 0:
            app.installEventFilter(osservatore)
            for finestra in app.topLevelWidgets():
                if finestra.isVisible():
                    try:
                        osservatore.aggancia_finestra(finestra)
                    except Exception as e:      # il log non ferma mai l'applicazione
                        print(f"Log operazioni: {e}", file=sys.stderr)

    thread.finished.connect(riprendi)
