"""
ui/game_list.py
===============

Pannello sinistro: lista dei solitari installati (core/giochi_installati.py).
Ordinamento alfabetico basato sul nome visualizzato (GIOCO_INFO).
"""
import json
import os
import sqlite3

from PyQt6.QtWidgets import (QAbstractItemView, QStyledItemDelegate, QWidget, QVBoxLayout, QListWidget, QListWidgetItem, QLabel,
                             QMenu, QHBoxLayout, QToolButton, QLineEdit)
from PyQt6.QtCore import pyqtSignal, Qt, QTimer, QEvent, QPointF, QRectF, QSize
from PyQt6.QtGui import QCursor, QGuiApplication, QBrush, QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF

from core import db_partite, giochi_installati, note_giochi, percorsi
from core.catalogo_giochi import (FILTRI, SEZIONI_FILTRI, caratteristiche_gioco, e_gioco_wizard,  # noqa: F401
                                  numero_mazzi, scopri_giochi, struttura_tavolo)
from core.giochi_installati import nome_file
from core.lingua import testi, tr
from ui import palette


#: quanto si aspetta, dopo una freccia, prima di aprire il gioco
ATTESA_FRECCE_MS = 120


#: file delle preferenze dell'interfaccia (nella cartella dei dati)
FILE_PREFERENZE = percorsi.file_dati("preferenze.json")


def _leggi_preferenze() -> dict:
    try:
        with open(FILE_PREFERENZE, encoding="utf-8") as f:
            dati = json.load(f)
        return dati if isinstance(dati, dict) else {}
    except (OSError, ValueError):
        return {}


def _salva_preferenza(chiave: str, valore):
    """Aggiorna una voce di preferenze.json lasciando le altre."""
    dati = _leggi_preferenze()
    dati[chiave] = valore
    try:
        with open(FILE_PREFERENZE, "w", encoding="utf-8") as f:
            json.dump(dati, f, ensure_ascii=False, indent=2)
    except OSError:
        pass    # la preferenza non si salva, l'uso dell'applicazione non ne risente


def _tela(colore: str):
    """Tela trasparente per un'icona disegnata su una griglia 24×24, con la penna e il
    riempimento leggero dello stile a due toni (le icone di sistema non seguono il tema)."""
    immagine = QPixmap(48, 48)
    immagine.fill(Qt.GlobalColor.transparent)
    p = QPainter(immagine)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2, 2)
    penna = QPen(QColor(colore), 1.7)
    penna.setCapStyle(Qt.PenCapStyle.RoundCap)
    penna.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(penna)
    velo = QColor(colore)
    velo.setAlphaF(0.28)
    p.setBrush(velo)
    return immagine, p


def _icona_filtro(colore: str, pieno: bool = False) -> QIcon:
    """Un imbuto: pieno quando ci sono filtri attivi, altrimenti velato."""
    immagine, p = _tela(colore)
    if pieno:
        p.setBrush(QColor(colore))
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                             ((4, 5), (20, 5), (14, 12.2), (14, 19), (10, 17), (10, 12.2))]))
    p.end()
    return QIcon(immagine)


def _icona_cerca(colore: str) -> QIcon:
    """Una lente d'ingrandimento, con il manico spesso e un riflesso."""
    immagine, p = _tela(colore)
    p.drawEllipse(QPointF(10.5, 10.5), 6.5, 6.5)
    penna = p.pen()
    penna.setWidthF(2.9)
    p.setPen(penna)
    p.drawLine(QPointF(15.5, 15.5), QPointF(20.5, 20.5))
    penna.setColor(QColor(palette.ACCENT_TEXT))
    penna.setWidthF(1.3)
    p.setPen(penna)
    p.drawArc(QRectF(7, 7, 7, 7), 100 * 16, 70 * 16)
    p.end()
    return QIcon(immagine)


def _icona_dado(colore: str) -> QIcon:
    """Un dado (faccia del cinque)."""
    immagine, p = _tela(colore)
    p.drawRoundedRect(QRectF(4, 4, 16, 16), 4.5, 4.5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(colore))
    for x, y in ((8, 8), (16, 8), (12, 12), (8, 16), (16, 16)):
        p.drawEllipse(QPointF(x, y), 1.6, 1.6)
    p.end()
    return QIcon(immagine)


class _NomeConStella(QStyledItemDelegate):
    """Disegna «nome ★» per i giochi installati col motore migliore del confronto, e il
    nome in colore diverso per quelli con una nota. Il testo della voce resta il nome
    del gioco, che serve a cercarlo."""

    def initStyleOption(self, opzione, indice):
        super().initStyleOption(opzione, indice)
        caratteristiche = indice.data(GameListPanel._RUOLO_CARATTERISTICHE)
        # il foglio di stile dell'applicazione ignora il colore della voce: serve la palette
        if isinstance(caratteristiche, dict) and caratteristiche.get("note"):
            colore = QColor(palette.AMBER)
            opzione.palette.setColor(QPalette.ColorRole.Text, colore)
            opzione.palette.setColor(QPalette.ColorRole.HighlightedText, colore)
        if indice.data(GameListPanel._RUOLO_STELLA):
            opzione.text += "  ★"
        opzione.text += {"modificato": "  ✎", "aggiornato": "  ✎⚠"}.get(
            indice.data(GameListPanel._RUOLO_MODIFICATO), "")


#: stato di una copia dell'utente → suggerimento della voce
_SPIEGA_MODIFICATO = testi({
    "": "",
    "modificato": "✎ Modificato da te: si usa la tua copia al posto del gioco fornito con il "
                  "programma. Clic destro → «Torna all'originale…» per rimetterlo.",
    "aggiornato": "✎⚠ Modificato da te, ma l'originale è cambiato con l'aggiornamento del "
                  "programma. Si usa ancora la tua copia: clic destro → «Torna all'originale…» "
                  "per avere la versione nuova (la copia va in un backup).",
})


def _segna_stato(item: QListWidgetItem, modulo):
    """La stella del motore, il segno dei giochi modificati e le loro spiegazioni."""
    from core.motori_bt import MOTORI
    from tools import motore_gioco as mg
    stella = mg.motore_migliore(modulo)
    item.setData(GameListPanel._RUOLO_STELLA, stella)
    m = MOTORI[mg.motore_installato(modulo)]
    nome = nome_file(modulo)
    stato = ("" if not giochi_installati.modificato(nome) else
             "aggiornato" if giochi_installati.originale_aggiornato(nome) else "modificato")
    item.setData(GameListPanel._RUOLO_MODIFICATO, stato)
    motore = (tr("★ Le simulazioni usano il motore risultato migliore nel confronto: "
                 "{sigla} «{nome}»", sigla=m.sigla, nome=tr(m.nome)) if stella else "")
    item.setToolTip("\n\n".join(t for t in (motore, tr(_SPIEGA_MODIFICATO[stato])) if t))
    item.setData(GameListPanel._RUOLO_SUGGERIMENTO, item.toolTip())


class GameListPanel(QWidget):
    gioco_selezionato = pyqtSignal(object)
    """Segnale emesso quando viene selezionato un modulo."""
    disinstalla_richiesto = pyqtSignal(object)
    """Menu contestuale «Disinstalla»: il modulo del gioco cliccato."""
    esporta_wizard_richiesto = pyqtSignal(object)
    #: emesso con il modulo del gioco da giocare a mano (ui/gioca_partita.py)
    gioca_richiesto = pyqtSignal(object)
    nota_richiesta = pyqtSignal(object)
    guida_richiesta = pyqtSignal(object)
    duplica_richiesto = pyqtSignal(object)
    #: «Torna all'originale…» su un gioco fornito e modificato dall'utente
    originale_richiesto = pyqtSignal(object)
    #: il dado in cima all'elenco: un solitario a caso
    giorno_richiesto = pyqtSignal()
    #: «Screenshot» nel menu di un gioco
    schermata_richiesta = pyqtSignal(object)
    #: il mouse è sul nome di un gioco (il modulo) o non è più su nessuno (None)
    gioco_sorvolato = pyqtSignal(object)
    """Menu contestuale «Esporta in Wizard»: il modulo del gioco cliccato."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._giochi, self.errori_caricamento = scopri_giochi()
        self._note = note_giochi.tutte()        # {file del gioco: testo}, per colori e filtro
        self._giocati: dict[str, dict] = {}     # {file del gioco: voce di db_partite.riepilogo()}
        self._leggi_giocati()
        self._build()
        # tornando alla finestra principale si vedono le partite fatte nel frattempo
        QGuiApplication.instance().focusWindowChanged.connect(lambda _w: self.aggiorna_giocati())

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Il titolo dice anche quanti giochi restano quando c'è un filtro attivo
        self._titolo = QLabel(tr("SOLITARI"))
        self._titolo.setObjectName("section")
        testata = QWidget()
        testata.setObjectName("testata_lista")
        testata.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        riga = QHBoxLayout(testata)
        riga.setContentsMargins(0, 0, 8, 0)
        riga.setSpacing(0)
        riga.addWidget(self._titolo)
        riga.addStretch()  # l'imbuto resta ancorato al bordo destro
        self._btn_filtri = QToolButton()
        self._btn_filtri.setIcon(_icona_filtro(palette.AMBER))
        self._btn_filtri.setIconSize(QSize(16, 16))
        self._btn_filtri.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_filtri.setToolTip(tr("Filtri giochi…"))
        self._btn_filtri.clicked.connect(self._apri_filtri)
        riga.addWidget(self._btn_filtri)
        # la lente accanto all'imbuto apre il campo di ricerca
        self._btn_cerca = QToolButton()
        self._btn_cerca.setIcon(_icona_cerca(palette.ACCENT))
        self._btn_cerca.setIconSize(QSize(16, 16))
        self._btn_cerca.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_cerca.setToolTip(tr("Cerca un gioco…"))
        self._btn_cerca.setCheckable(True)
        self._btn_cerca.toggled.connect(self._mostra_ricerca)
        riga.addWidget(self._btn_cerca)
        # il dado accanto alla lente: il solitario del giorno
        self._btn_giorno = QToolButton()
        self._btn_giorno.setIcon(_icona_dado(palette.ACCENT2))
        self._btn_giorno.setIconSize(QSize(16, 16))
        self._btn_giorno.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_giorno.setToolTip(tr("Solitario del giorno"))
        self._btn_giorno.clicked.connect(self.giorno_richiesto)
        riga.addWidget(self._btn_giorno)
        lay.addWidget(testata)

        self._campo_cerca = QLineEdit()
        self._campo_cerca.setPlaceholderText(tr("Cerca un gioco…"))
        self._campo_cerca.setClearButtonEnabled(True)
        self._campo_cerca.textChanged.connect(lambda _t: self._applica_filtro())
        self._campo_cerca.installEventFilter(self)
        self._campo_cerca.hide()
        lay.addWidget(self._campo_cerca)

        self._list = QListWidget()
        self._list.setObjectName("lista_giochi")
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setItemDelegate(_NomeConStella(self._list))
        # a pixel: scorrendo per righe, con dei nomi nascosti dai filtri Qt sbaglia il conto e
        # salendo con le frecce la lista salta
        self._list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._list.verticalScrollBar().setSingleStep(20)
        lay.addWidget(self._list)
        # Ad analisi avviata la selezione è bloccata (vedi setEnabled)
        self._bloccata = False
        self._list.installEventFilter(self)
        self._list.viewport().installEventFilter(self)

        # Aggiunge gli elementi nell'ordine alfabetico calcolato
        for nome in self._giochi:
            self._list.addItem(self._nuovo_item(nome, self._giochi[nome]))

        self._list.currentItemChanged.connect(
            lambda cur, _: self._timer_scelta.start() if self._da_tastiera else self._on_change(cur)
        )
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._menu_contestuale)
        # doppio clic = «Gioca una partita…» (a lista bloccata ci pensa eventFilter)
        self._list.itemDoubleClicked.connect(self._doppio_clic)
        self._list.setMouseTracking(True)
        self._list.itemEntered.connect(self._sorvolo)
        #: dov'era il mouse l'ultima volta: un nome che gli scorre sotto non è un sorvolo
        self._pos_mouse = None
        # Scorrendo con le frecce il gioco si apre quando ci si ferma: aprirne uno (validazione
        # compresa) dura più della ripetizione del tasto, e i tasti in coda farebbero salti
        self._da_tastiera = False
        self._timer_scelta = QTimer(self)
        self._timer_scelta.setSingleShot(True)
        self._timer_scelta.setInterval(ATTESA_FRECCE_MS)
        self._timer_scelta.timeout.connect(lambda: self._on_change(self._list.currentItem()))

        # Filtri usati l'ultima volta (applicati più sotto, che scelgono il primo gioco visibile)
        salvati = _leggi_preferenze().get("filtri")
        salvati = salvati if isinstance(salvati, dict) else {}
        self._filtri = {chiave: {v for _, v in voci if v in salvati.get(chiave, [])}
                        for chiave, _, voci in FILTRI}

        # Seleziona il primo gioco visibile della lista ordinata
        if self._list.count():
            QTimer.singleShot(0, self._applica_filtro)
        # all'avvio le frecce scorrono subito la lista
        QTimer.singleShot(0, self._list.setFocus)

    # ── filtro ─────────────────────────────────────────────────────────
    _RUOLO_CARATTERISTICHE = Qt.ItemDataRole.UserRole + 1
    _RUOLO_STELLA = Qt.ItemDataRole.UserRole + 2
    _RUOLO_SUGGERIMENTO = Qt.ItemDataRole.UserRole + 3     # suggerimento senza la nota
    _RUOLO_MODIFICATO = Qt.ItemDataRole.UserRole + 4       # chiave di _SPIEGA_MODIFICATO

    def _segna_nota(self, item):
        """Nome in colore d'accento e inizio della nota nel suggerimento, se il gioco ha una nota."""
        nota = self._note.get(nome_file(item.data(Qt.ItemDataRole.UserRole)), "")
        caratteristiche = item.data(self._RUOLO_CARATTERISTICHE)
        caratteristiche["note"] = bool(nota)
        item.setData(self._RUOLO_CARATTERISTICHE, caratteristiche)
        item.setForeground(QBrush(QColor(palette.AMBER)) if nota else QBrush())
        base = item.data(self._RUOLO_SUGGERIMENTO) or ""
        anteprima = nota if len(nota) <= 300 else nota[:300].rstrip() + "…"
        item.setToolTip("\n\n".join(t for t in (base, tr("Nota:\n{anteprima}", anteprima=anteprima) if nota else "") if t))

    def aggiorna_note(self):
        """Rilegge le note: colori e suggerimenti cambiano, e il filtro «Note» si
        riapplica senza spostare la selezione (si sta forse scrivendo la nota di
        questo gioco)."""
        self._note = note_giochi.tutte()
        for r in range(self._list.count()):
            item = self._list.item(r)
            self._segna_nota(item)
            item.setHidden(not self._visibile(item))
        self._aggiorna_titolo()

    def _leggi_giocati(self):
        """Chi ha partite a mano o analisi nel database; se il database non si legge,
        nessun gioco risulta «mai» giocato o analizzato per sbaglio: le voci restano
        quelle di prima."""
        try:
            self._giocati = {v["gioco"]: v for v in db_partite.riepilogo()}
        except (sqlite3.Error, OSError):
            pass

    def _segna_giocato(self, item):
        voce = self._giocati.get(nome_file(item.data(Qt.ItemDataRole.UserRole)), {})
        caratteristiche = item.data(self._RUOLO_CARATTERISTICHE)
        caratteristiche["mano"] = bool(voce.get("giocate"))
        caratteristiche["analisi"] = bool(voce.get("analisi"))
        item.setData(self._RUOLO_CARATTERISTICHE, caratteristiche)

    def aggiorna_giocati(self):
        """Rilegge il database delle partite e riapplica i filtri «Eseguite», senza spostare la selezione."""
        self._leggi_giocati()
        for r in range(self._list.count()):
            item = self._list.item(r)
            self._segna_giocato(item)
            item.setHidden(not self._visibile(item))
        self._aggiorna_titolo()

    def _nuovo_item(self, nome, modulo) -> QListWidgetItem:
        item = QListWidgetItem(nome)
        item.setData(Qt.ItemDataRole.UserRole, modulo)
        item.setData(self._RUOLO_CARATTERISTICHE, caratteristiche_gioco(modulo))
        _segna_stato(item, modulo)
        self._segna_nota(item)
        self._segna_giocato(item)
        return item

    def _visibile(self, item) -> bool:
        """
        True se il gioco va mostrato. Con una ricerca in corso conta solo quella (i
        filtri restano salvati e tornano a ricerca finita); altrimenti vale `_passa_filtri`.
        """
        parole = self._parole_ricerca()
        if parole:
            testo = (item.text() + " " + nome_file(item.data(Qt.ItemDataRole.UserRole))).lower()
            return all(p in testo for p in parole)
        return self._passa_filtri(item)

    def _parole_ricerca(self) -> list[str]:
        """Le parole del criterio di ricerca (maiuscole ininfluenti); vuoto = nessuna ricerca."""
        return self._campo_cerca.text().lower().split()

    def _mostra_ricerca(self, attiva: bool):
        """La lente apre o chiude il campo; chiuderlo annulla il criterio e la lista torna
        a quella dei filtri."""
        self._campo_cerca.setVisible(attiva)
        if attiva:
            self._campo_cerca.setFocus()
        else:
            self._campo_cerca.clear()      # riapplica da solo i filtri (textChanged)
        # a ricerca aperta il pulsante è evidenziato: sopra, la lente blu si perderebbe
        self._btn_cerca.setIcon(_icona_cerca(palette.TEXT if attiva else palette.ACCENT))

    def _passa_filtri(self, item) -> bool:
        """
        True se il gioco passa tutti i gruppi di filtri. In un gruppo basta una delle
        voci spuntate; un gruppo senza spunte non esclude nulla.
        """
        caratteristiche = item.data(self._RUOLO_CARATTERISTICHE)
        for chiave, voluti in self._filtri.items():
            if not voluti:
                continue
            valore = caratteristiche[chiave]
            # Qt può restituire un insieme come lista
            valori = set(valore) if isinstance(valore, (set, list)) else {valore}
            if not voluti & valori:
                return False
        return True

    def filtri(self) -> dict:
        """{chiave del gruppo: insieme dei valori spuntati}."""
        return {chiave: set(voluti) for chiave, voluti in self._filtri.items()}

    def imposta_filtro(self, chiave: str, valore, attivo: bool):
        """Spunta o toglie una voce di filtro, la salva e aggiorna la lista."""
        if attivo:
            self._filtri[chiave].add(valore)
        else:
            self._filtri[chiave].discard(valore)
        self._salva_filtri()
        self._applica_filtro()

    def azzera_filtri(self, salva: bool = True):
        """Toglie tutte le spunte: la lista torna completa."""
        for voluti in self._filtri.values():
            voluti.clear()
        if salva:
            self._salva_filtri()
        self._applica_filtro()

    def _salva_filtri(self):
        _salva_preferenza("filtri", {chiave: [v for _, v in voci if v in self._filtri[chiave]]
                                     for chiave, _, voci in FILTRI})

    def conteggio_filtri(self) -> tuple[int, int]:
        """(giochi che passano i filtri, giochi totali), ricerca a parte."""
        totale = self._list.count()
        return sum(self._passa_filtri(self._list.item(r)) for r in range(totale)), totale

    def conteggio(self) -> tuple[int, int]:
        """(giochi mostrati, giochi totali)."""
        totale = self._list.count()
        return sum(not self._list.item(r).isHidden() for r in range(totale)), totale

    def _aggiorna_titolo(self):
        mostrati, totale = self.conteggio()
        filtrata = any(self._filtri.values())
        cercando = bool(self._parole_ricerca())
        self._titolo.setText(tr("SOLITARI ({mostrati} di {totale})", mostrati=mostrati, totale=totale) if filtrata or cercando
                             else tr("SOLITARI"))
        # con un filtro attivo l'imbuto si riempie
        self._btn_filtri.setIcon(_icona_filtro(palette.AMBER, pieno=filtrata))
        self._btn_filtri.setToolTip(tr("Filtri attivi: clic per cambiarli") if filtrata
                                    else tr("Filtri giochi…"))
        if cercando:
            self._btn_filtri.setToolTip(self._btn_filtri.toolTip()
                                        + tr("\n(durante la ricerca non si applicano)"))

    def _apri_filtri(self):
        """L'imbuto a destra del titolo: lo stesso pannello di Opzioni → Filtri giochi…"""
        from ui.finestra_filtri import FinestraFiltri  # importa questo modulo
        FinestraFiltri(self, self.window()).exec()

    def _applica_filtro(self):
        """
        Nasconde i giochi esclusi dai filtri. Se il gioco selezionato sparisce,
        seleziona il primo rimasto visibile.
        """
        for r in range(self._list.count()):
            item = self._list.item(r)
            item.setHidden(not self._visibile(item))
        self._aggiorna_titolo()
        cur = self._list.currentItem()
        if cur is None or cur.isHidden():
            visibili = [r for r in range(self._list.count())
                        if not self._list.item(r).isHidden()]
            if visibili:
                self._list.setCurrentRow(visibili[0])
            else:
                self._list.setCurrentRow(-1)

    def ricarica(self, modulo):
        """
        Rilegge il file del gioco `modulo` e sostituisce il modulo nella lista.
        Restituisce (nuovo modulo, None) oppure (None, traceback) se il file
        non si carica più; in quel caso la lista tiene il modulo vecchio.
        """
        nome = nome_file(modulo)
        try:
            nuovo = giochi_installati.carica(giochi_installati.percorso(nome) or modulo.__file__)
        except Exception:
            import traceback
            return None, traceback.format_exc()
        for r in range(self._list.count()):
            item = self._list.item(r)
            # per nome del file: chi chiede può avere una copia del modulo riletta da sé
            if nome_file(item.data(Qt.ItemDataRole.UserRole)) == nome:
                item.setData(Qt.ItemDataRole.UserRole, nuovo)
                item.setData(self._RUOLO_CARATTERISTICHE, caratteristiche_gioco(nuovo))
                item.setText(nuovo.GIOCO_INFO.get("nome", modulo.__name__))
                _segna_stato(item, nuovo)
                self._segna_nota(item)
                self._segna_giocato(item)
        self._applica_filtro()
        return nuovo, None

    def aggiungi(self, percorso: str):
        """
        Carica il gioco dal file e lo mostra nella lista (o sostituisce quello con
        lo stesso nome di file), poi lo seleziona. Restituisce None oppure il traceback.
        """
        try:
            mod = giochi_installati.carica(percorso)
        except Exception:
            import traceback
            return traceback.format_exc()
        if not (hasattr(mod, "GIOCO_INFO") and hasattr(mod, "gioca_n_partite_gui")):
            return tr("manca GIOCO_INFO o gioca_n_partite_gui")
        nome = mod.GIOCO_INFO.get("nome", nome_file(mod))
        for r in range(self._list.count()):
            if nome_file(self._list.item(r).data(Qt.ItemDataRole.UserRole)) == nome_file(mod):
                self._list.takeItem(r)
                break
        riga = next((r for r in range(self._list.count())
                     if self._list.item(r).text().lower() > nome.lower()), self._list.count())
        item = self._nuovo_item(nome, mod)
        if not self._visibile(item):
            # il gioco appena installato si vede sempre (la scelta salvata resta)
            self.azzera_filtri(salva=False)
        self._list.insertItem(riga, item)
        self._list.setCurrentRow(riga)
        self._applica_filtro()
        return None

    def rimuovi(self, modulo):
        """
        Toglie il gioco dalla lista. Se era quello selezionato, seleziona quello
        che ne prende il posto; altrimenti la selezione non cambia.
        """
        for r in range(self._list.count()):
            if self._list.item(r).data(Qt.ItemDataRole.UserRole) is modulo:
                era_selezionato = self._list.currentRow() == r
                self._list.takeItem(r)
                if era_selezionato and self._list.count():
                    self._list.setCurrentRow(min(r, self._list.count() - 1))
                    self._applica_filtro()
                self._aggiorna_titolo()
                return

    def _menu_contestuale(self, pos):
        """Click destro su un gioco: Gioca una partita, Esporta in Wizard, Disinstalla."""
        item = self._list.itemAt(pos)
        if item is None:
            return
        modulo = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        azione_gioca = menu.addAction(tr("Gioca una partita…"))
        azione_gioca.setToolTip(tr("Gioca a mano una partita con le regole del gioco"))
        azione_nota = menu.addAction(tr("Scrivi nota…"))
        azione_nota.setToolTip(tr("Appunti su questo gioco, per esempio durante la partita a mano"))
        azione_schermata = menu.addAction(tr("Screenshot"))
        azione_schermata.setToolTip(tr("Fotografa la distribuzione delle carte e la mostra nel Log"))
        menu.addSeparator()
        azione_duplica = menu.addAction(tr("Duplica gioco"))
        azione_duplica.setToolTip(tr("Installa una copia di questo gioco con il nome rinumerato"))
        azione_esporta = menu.addAction(tr("Esporta in Wizard…\tCtrl+E"))
        azione_esporta.setToolTip(tr("Apre il wizard con i parametri di questo gioco"))
        azione_guida = menu.addAction(tr("Come costruirlo nel Wizard…"))
        azione_guida.setToolTip(tr("Guida passo passo, scheda per scheda, per rifare questo gioco nel wizard"))
        menu.addSeparator()
        azione_originale = None
        if giochi_installati.modificato(nome_file(modulo)):
            azione_originale = menu.addAction(tr("Torna all'originale…"))
            azione_originale.setToolTip(tr("Rimette il gioco fornito con il programma; la tua copia "
                                           "va in un backup"))
            azione_originale.setEnabled(not self._bloccata)
        azione_dis = menu.addAction(tr("Disinstalla {text}…", text=item.text()))
        # ad analisi avviata si può solo giocare a mano
        azione_esporta.setEnabled(not self._bloccata)
        azione_duplica.setEnabled(not self._bloccata)
        azione_dis.setEnabled(not self._bloccata)
        azione_schermata.setEnabled(not self._bloccata)
        scelta = menu.exec(self._list.viewport().mapToGlobal(pos))
        if scelta is None:
            return
        if scelta is azione_gioca:
            self.gioca_richiesto.emit(modulo)
        elif scelta is azione_schermata:
            self.schermata_richiesta.emit(modulo)
        elif scelta is azione_nota:
            self.nota_richiesta.emit(modulo)
        elif scelta is azione_duplica:
            self.duplica_richiesto.emit(modulo)
        elif scelta is azione_esporta:
            self.esporta_wizard_richiesto.emit(modulo)
        elif scelta is azione_guida:
            self.guida_richiesta.emit(modulo)
        elif scelta is azione_originale:
            self.originale_richiesto.emit(modulo)
        elif scelta is azione_dis:
            self.disinstalla_richiesto.emit(modulo)

    def _doppio_clic(self, item):
        """Doppio clic sul nome di un gioco: partita a mano."""
        if item is not None:
            self.gioca_richiesto.emit(item.data(Qt.ItemDataRole.UserRole))

    def _sorvolo(self, item):
        if QCursor.pos() != self._pos_mouse:        # il mouse si è mosso davvero
            self._pos_mouse = QCursor.pos()
            self.gioco_sorvolato.emit(item.data(Qt.ItemDataRole.UserRole))

    def _on_change(self, item):
        self._timer_scelta.stop()
        if item:
            modulo = item.data(Qt.ItemDataRole.UserRole)
            self.gioco_selezionato.emit(modulo)

    def _fine_tasto(self):
        self._da_tastiera = False

    def modulo_da_file(self, nome: str):
        """Il modulo del gioco il cui file è `nome`.py, o None se non è installato."""
        for modulo in self.moduli().values():
            if nome_file(modulo) == nome:
                return modulo
        return None

    def seleziona(self, modulo):
        """Seleziona il gioco nella lista (se i filtri lo nascondono, li toglie)."""
        for r in range(self._list.count()):
            item = self._list.item(r)
            if item.data(Qt.ItemDataRole.UserRole) is modulo:
                if item.isHidden():
                    self.azzera_filtri(salva=False)
                self._list.setCurrentRow(r)
                return

    def moduli(self) -> dict:
        """{nome: modulo} di tutti i giochi della lista (anche quelli nascosti dal filtro)."""
        return {self._list.item(r).text(): self._list.item(r).data(Qt.ItemDataRole.UserRole)
                for r in range(self._list.count())}

    def nomi_visibili(self) -> set[str]:
        """Nomi dei giochi che passano i filtri."""
        return {self._list.item(r).text() for r in range(self._list.count())
                if not self._list.item(r).isHidden()}

    @property
    def bloccata(self) -> bool:
        """Vero ad analisi avviata: selezione e filtri non si cambiano."""
        return self._bloccata

    def setEnabled(self, enabled: bool):
        """Falso ad analisi avviata: il gioco selezionato (quello analizzato) non si
        cambia, ma col doppio clic o il tasto destro si può giocare a mano qualunque gioco."""
        self._bloccata = not enabled
        self._btn_cerca.setEnabled(enabled)
        self._campo_cerca.setEnabled(enabled)
        self._list.setToolTip("" if enabled else
                              tr("Analisi in corso: doppio clic su un gioco per giocare una partita a mano"))

    def eventFilter(self, oggetto, evento):
        """A lista bloccata ferma clic e tasti che cambierebbero la selezione. La rotella
        e il menu contestuale (un evento a sé) passano; il doppio clic apre la partita
        a mano senza cambiare la selezione."""
        if (oggetto is self._campo_cerca and evento.type() == QEvent.Type.KeyPress
                and evento.key() == Qt.Key.Key_Escape):
            self._btn_cerca.setChecked(False)      # Esc chiude la ricerca
            return True
        # uscendo dai nomi (fuori dalla lista o nello spazio vuoto) si torna al Log
        lista = getattr(self, "_list", None)        # il campo di ricerca nasce prima
        if lista is not None and oggetto is lista and evento.type() == QEvent.Type.KeyPress:
            self._da_tastiera = True
            self._pos_mouse = QCursor.pos()
            self.gioco_sorvolato.emit(None)         # con le frecce conta il gioco scelto
            QTimer.singleShot(0, self._fine_tasto)
        if lista is not None and oggetto is lista.viewport() and (
                evento.type() == QEvent.Type.Leave
                or evento.type() == QEvent.Type.MouseMove
                and lista.itemAt(evento.position().toPoint()) is None):
            self.gioco_sorvolato.emit(None)
        if (getattr(self, "_bloccata", False)
                and evento.type() == QEvent.Type.MouseButtonDblClick
                and evento.button() == Qt.MouseButton.LeftButton
                and oggetto is self._list.viewport()):
            self._doppio_clic(self._list.itemAt(evento.position().toPoint()))
            return True
        if getattr(self, "_bloccata", False) and evento.type() in (
                QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseMove, QEvent.Type.KeyPress):
            return True
        return super().eventFilter(oggetto, evento)