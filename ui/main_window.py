"""
ui/main_window.py
=================
Versione ottimizzata:
- Gestione terzo elemento (prefisso stringa) in _on_mazzo_vinto.
- Dimensionamento automatico delle sezioni (Lista fissa, Centro ampio, Output stretch).
- Correzione Replay con prefisso nei log.
- Integrazione Wizard Scaffold per nuovi GIOCO_INFO.
"""
import os
from datetime import datetime
import sqlite3
from PyQt6.QtWidgets import (
    QMainWindow, QSplitter, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QMessageBox, QApplication, QFileDialog,
)
from PyQt6.QtGui import QAction, QActionGroup, QKeySequence
from PyQt6.QtCore import Qt, QTimer, QEventLoop

from ui.game_list    import GameListPanel
from ui import schermata_gioco
from ui.param_panel  import ParamPanel
from ui.output_panel import OutputPanel
from core import semi as scelta_semi
from core.runner     import RunnerThread
from core.resoconto  import colonne_del_gioco
from core           import db_partite, giochi_installati, info_app, percorsi, impostazioni, note_giochi
from core           import piano_analisi
from core.lingua    import LINGUE, tr
from core.lingua import tr, traduci
from ui.wizard_scaffold import FinestraScaffoldGioco
from ui import finestra_info, finestre, log_comandi
from ui.barra_stato import BarraStato
from ui.palette import ACCENT, ACCENT_TEXT, mescola

#: Radice del progetto (per i percorsi dei tutorial)
_ROOT = percorsi.PROGRAMMA

def _ha_tavolo(modulo) -> bool:
    """Il gioco sa disegnare il suo tavolo nella scheda Partita."""
    return giochi_installati.disegno(modulo) is not None


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr(info_app.NOME) + percorsi.titolo_modalita())

        # Dimensionamento iniziale per visibilità completa
        self.resize(1550, 850)
        self.setMinimumSize(1100, 700)

        self._modulo_corrente  = None
        self._gioco_in_anteprima = None     # gioco di cui il Log mostra la schermata
        self._ultima_analisi = None         # (modulo, parametri con il seme) per «Scrivi all'autore…»
        self._avvisi_struttura: list[str] = []   # avvisi del validator per il gioco corrente
        self._runner: RunnerThread | None = None
        self._analisi_in_corso = None      # (modulo, parametri, righe statistiche)
        # Struttura: { tipo: (mazzo, prefisso) }
        self._mazzi_notevoli = {"vinta": None, "quasi vinta": None, "persa male": None}

        self._crea_menu()
        self._build()

    def _crea_menu(self):
        menu_bar = self.menuBar()

        menu_file = menu_bar.addMenu(tr("File"))
        menu_file.setToolTipsVisible(True)
        azione_salvati = QAction(tr("File salvati…"), self)
        azione_salvati.setShortcut(QKeySequence("Ctrl+O"))
        azione_salvati.setToolTip(tr("Sfoglia, apri e riusa esportazioni, report e backup"))
        azione_salvati.triggered.connect(self._apri_file_salvati)
        menu_file.addAction(azione_salvati)
        azione_importa = QAction(tr("Importa dati da un'altra cartella…"), self)
        azione_importa.setToolTip(tr("Copia qui preferenze, partite, note, backup e giochi modificati di "
                                     "un'altra copia dell'Analizzatore; gli originali non cambiano"))
        azione_importa.triggered.connect(self._importa_dati)
        menu_file.addAction(azione_importa)
        menu_file.addSeparator()
        azione_esci = QAction(tr("Esci"), self)
        azione_esci.setShortcut(QKeySequence("Ctrl+Q"))
        azione_esci.triggered.connect(self.close)
        menu_file.addAction(azione_esci)

        menu_strumenti = menu_bar.addMenu(tr("Strumenti"))

        azione_nuovo = QAction(tr("Wizard Nuovo Gioco…"), self)
        azione_nuovo.setShortcut(QKeySequence("Ctrl+N"))
        azione_nuovo.triggered.connect(self._apri_wizard_scaffold)
        menu_strumenti.addAction(azione_nuovo)
        azione_esporta = QAction(tr("Wizard gioco selezionato"), self)
        azione_esporta.setShortcut(QKeySequence("Ctrl+E"))
        azione_esporta.triggered.connect(
            lambda: self._modulo_corrente and self._esporta_in_wizard(self._modulo_corrente))
        menu_strumenti.addAction(azione_esporta)

        azione_bt = QAction(tr("Confronta motori BT…"), self)
        azione_bt.setShortcut(QKeySequence("Ctrl+B"))
        azione_bt.setToolTip(tr("Gioca gli stessi mazzi con motori di ricerca diversi e confronta i risultati"))
        azione_bt.triggered.connect(self._confronta_motori)
        menu_strumenti.addAction(azione_bt)
        menu_strumenti.addSeparator()

        azione_piano = QAction(tr("Piano confronto motori BT"), self)
        azione_piano.setToolTip(tr("Confronta i motori su più solitari, in background, con un unico "
                                   "report alla fine"))
        azione_piano.triggered.connect(lambda: self._piano_confronto())
        menu_strumenti.addAction(azione_piano)

        azione_piano_analisi = QAction(tr("Piano analisi partite…"), self)
        azione_piano_analisi.setToolTip(tr("Analizza in background più solitari con le stesse scelte e "
                                           "registra le analisi nel Database Partite, con l'etichetta del piano"))
        azione_piano_analisi.triggered.connect(self._piano_analisi)
        menu_strumenti.addAction(azione_piano_analisi)
        menu_strumenti.addSeparator()

        azione_db = QAction(tr("Database Solitari"), self)
        azione_db.setToolTip(tr("L'elenco dei solitari di Wikipedia: analisi e installazione a comando"))
        azione_db.triggered.connect(self._apri_database)
        menu_strumenti.addAction(azione_db)

        azione_partite = QAction(tr("Database Partite"), self)
        azione_partite.setShortcut(QKeySequence("Ctrl+P"))
        azione_partite.setToolTip(tr("Partite giocate a mano e analisi automatiche di ogni gioco"))
        azione_partite.triggered.connect(lambda: self._apri_db_partite())
        menu_strumenti.addAction(azione_partite)
        menu_strumenti.addSeparator()

        azione_log = QAction(tr("Log operazioni…"), self)
        azione_log.setShortcut(QKeySequence("Ctrl+L"))
        azione_log.setToolTip(tr("Le operazioni ordinate in ogni finestra; svuota il log; i comandi "
                                 "mai eseguiti, per collaudare l'applicazione"))
        azione_log.triggered.connect(self._apri_log_operazioni)
        menu_strumenti.addAction(azione_log)

        azione_note = QAction(tr("Esporta note…"), self)
        azione_note.setToolTip(tr("Compila un file di testo con le note scritte su ogni gioco"))
        azione_note.triggered.connect(self._esporta_note)
        menu_strumenti.addAction(azione_note)

        menu_strumenti.addSeparator()
        azione_dis = QAction(tr("Disinstalla gioco selezionato…"), self)
        azione_dis.triggered.connect(self._disinstalla_gioco)
        menu_strumenti.addAction(azione_dis)
        azione_rip = QAction(tr("Ripristina gioco disinstallato…"), self)
        azione_rip.triggered.connect(self._ripristina_gioco)
        menu_strumenti.addAction(azione_rip)

        # Opzioni: impostazioni dell'applicazione (lingua, percorsi, tema)
        menu_opzioni = menu_bar.addMenu(tr("Opzioni"))
        menu_opzioni.setToolTipsVisible(True)
        menu_lingua = menu_opzioni.addMenu(tr("Lingua"))
        menu_lingua.setToolTipsVisible(True)
        gruppo_lingua = QActionGroup(self)
        gruppo_lingua.setExclusive(True)
        for codice, nome_lingua in LINGUE.items():
            azione_lingua = QAction(nome_lingua, self, checkable=True)
            azione_lingua.setChecked(codice == impostazioni.valore("lingua"))
            azione_lingua.triggered.connect(lambda _=False, c=codice: self._cambia_lingua(c))
            gruppo_lingua.addAction(azione_lingua)
            menu_lingua.addAction(azione_lingua)
        azione_percorsi = QAction(tr("Percorsi…"), self)
        azione_percorsi.setToolTip(tr("La cartella di ogni tipo di file: esportazioni, report, backup"))
        azione_percorsi.triggered.connect(self._apri_percorsi)
        menu_opzioni.addAction(azione_percorsi)
        azione_tema = QAction(tr("Tema e colori…"), self)
        azione_tema.setToolTip(tr("Sceglie il tema (scuro, chiaro, …) e cambia i singoli colori"))
        azione_tema.triggered.connect(self._apri_tema)
        menu_opzioni.addAction(azione_tema)
        azione_filtri = QAction(tr("Filtri giochi…"), self)
        azione_filtri.setToolTip(tr("Sceglie quali solitari mostrare nell'elenco: origine, tipo, "
                                    "numero di mazzi, struttura del tavolo"))
        azione_filtri.triggered.connect(self._apri_filtri)
        menu_opzioni.addAction(azione_filtri)
        azione_motori = QAction(tr("Motori del confronto…"), self)
        azione_motori.setToolTip(tr("I motori BT spuntati in partenza nel confronto, con pro e contro "
                                    "di ciascuno"))
        azione_motori.triggered.connect(self._scegli_motori)
        menu_opzioni.addAction(azione_motori)
        azione_fonte = QAction(tr("Fonte dei giochi…"), self)
        azione_fonte.setToolTip(tr("La pagina web da cui il database dei solitari prende l'elenco"))
        azione_fonte.triggered.connect(self._scegli_fonte)
        menu_opzioni.addAction(azione_fonte)
        from ui.finestra_database import riempi_menu_auto, riempi_menu_chat
        menu_auto = menu_opzioni.addMenu(tr("Analisi automatica con"))
        menu_auto.aboutToShow.connect(lambda: riempi_menu_auto(menu_auto, self))
        riempi_menu_auto(menu_auto, self)
        menu_ia = menu_opzioni.addMenu(tr("IA per la chat"))
        menu_ia.aboutToShow.connect(lambda: riempi_menu_chat(menu_ia, self))
        riempi_menu_chat(menu_ia, self)
        menu_opzioni.addSeparator()
        for quanti in (1, 2, 3):
            self._menu_semi(menu_opzioni, quanti)
        menu_opzioni.addSeparator()
        azione_conta = QAction(traduci(impostazioni.OPZIONI_GIOCO["conta_carte"])[0], self, checkable=True)
        azione_conta.setChecked(impostazioni.conta_carte())
        azione_conta.setToolTip(traduci(impostazioni.OPZIONI_GIOCO["conta_carte"])[1])
        azione_conta.toggled.connect(self._cambia_conta_carte)
        menu_opzioni.addAction(azione_conta)
        azione_autore = QAction(tr("Autore dei tuoi giochi…"), self)
        azione_autore.setToolTip(tr("Il nome scritto nei giochi che crei o modifichi"))
        azione_autore.triggered.connect(self._scegli_autore)
        menu_opzioni.addAction(azione_autore)
        azione_effetti = QAction(tr("Effetti speciali nella partita a mano"), self, checkable=True)
        azione_effetti.setChecked(impostazioni.effetti_carte())
        azione_effetti.setToolTip(tr("«Gioca una partita…»: le carte che spariscono dal tavolo "
                                     "esplodono, quelle spostate con il doppio clic o pescate dal "
                                     "tallone volano fino alla pila dove arrivano"))
        azione_effetti.toggled.connect(lambda acceso: impostazioni.imposta("effetti_carte", bool(acceso)))
        menu_opzioni.addAction(azione_effetti)
        self._azione_sbircia = QAction(traduci(impostazioni.OPZIONI_GIOCO["sbircia_tallone"])[0], self, checkable=True)
        self._azione_sbircia.setChecked(impostazioni.sbircia_tallone())
        self._azione_sbircia.setToolTip(traduci(impostazioni.OPZIONI_GIOCO["sbircia_tallone"])[1])
        self._azione_sbircia.toggled.connect(self._cambia_sbircia)
        menu_opzioni.addAction(self._azione_sbircia)
        self._azione_scarti = QAction(traduci(impostazioni.OPZIONI_GIOCO["sbircia_scarti"])[0], self, checkable=True)
        self._azione_scarti.setChecked(impostazioni.sbircia_scarti())
        self._azione_scarti.setToolTip(traduci(impostazioni.OPZIONI_GIOCO["sbircia_scarti"])[1])
        self._azione_scarti.toggled.connect(self._cambia_scarti)
        menu_opzioni.addAction(self._azione_scarti)

        menu_help = menu_bar.addMenu(tr("Aiuto"))
        azione_scopo = QAction(tr("Scopo…"), self)
        azione_scopo.setShortcut(QKeySequence.StandardKey.HelpContents)
        azione_scopo.triggered.connect(lambda: finestra_info.mostra_scopo(self))
        menu_help.addAction(azione_scopo)
        azione_claude = QAction(tr("Analizza un nuovo gioco con l'IA"), self)
        azione_claude.setToolTip(tr("Come far scrivere a Claude l'analisi di un solitario e importarla nel wizard"))
        azione_claude.triggered.connect(lambda: finestra_info.mostra_analisi_claude(self))
        menu_help.addAction(azione_claude)
        azione_aiuto_db = QAction(tr("Database Solitari"), self)
        azione_aiuto_db.setToolTip(tr("Come analizzare i giochi del database, l'accesso a Claude e i costi"))
        azione_aiuto_db.triggered.connect(lambda: finestra_info.mostra_database(self))
        menu_help.addAction(azione_aiuto_db)
        azione_sphinx = QAction(tr("Documentazione (Sphinx)…"), self)
        azione_sphinx.setToolTip(tr("Apre nel browser la documentazione generata con Sphinx (docs/build/html)"))
        azione_sphinx.triggered.connect(lambda: finestra_info.apri_documentazione_sphinx(self))
        menu_help.addAction(azione_sphinx)
        menu_help.addSeparator()
        azione_scrivi = QAction(tr("Scrivi all'autore…"), self)
        azione_scrivi.setToolTip(tr("Un errore, una regola sbagliata, un'idea: prepara il messaggio da inviare"))
        azione_scrivi.triggered.connect(self._scrivi_all_autore)
        menu_help.addAction(azione_scrivi)
        azione_info = QAction(tr("Autore e versione…"), self)
        azione_info.triggered.connect(
            lambda: finestra_info.mostra_autore_versione(self, self._scrivi_all_autore))
        menu_help.addAction(azione_info)

    def _solitario_del_giorno(self):
        """Seleziona a caso un solitario fra tutti quelli della lista."""
        import random
        if self._game_list.bloccata:
            self.statusBar().showMessage(tr("Analisi in corso: la selezione è bloccata"), 4000)
            return
        moduli = list(self._game_list.moduli().items())
        if not moduli:
            return
        nome, modulo = random.choice(moduli)
        self._game_list.seleziona(modulo)
        self.statusBar().showMessage(tr("🎲 Il solitario del giorno è: {nome}", nome=nome), 6000)

    def _menu_semi(self, menu_opzioni, quanti: int):
        """Opzioni → «Semi dei giochi a N semi»: quali semi usare al posto di quelli del gioco."""
        menu = menu_opzioni.addMenu(scelta_semi.titolo(quanti))
        menu.setToolTipsVisible(True)
        gruppo = QActionGroup(self)
        gruppo.setExclusive(True)
        scelto = impostazioni.valore(scelta_semi.chiave(quanti))
        for codici, testo in scelta_semi.voci(quanti):
            azione = QAction(testo, self, checkable=True)
            azione.setChecked(codici == scelto)
            azione.setToolTip(tr(scelta_semi.AIUTO))
            azione.triggered.connect(lambda _=False, q=quanti, c=codici: self._cambia_semi(q, c))
            gruppo.addAction(azione)
            menu.addAction(azione)

    def _cambia_semi(self, quanti: int, codici: str):
        """Salva la scelta dei semi; vale dalla prossima analisi o partita."""
        impostazioni.imposta(scelta_semi.chiave(quanti), codici)
        self._output.append_riga(
            f"{scelta_semi.titolo(quanti)}: "
            + (scelta_semi.descrizione(codici) if codici else tr("quelli del gioco")) + ".\n", "muted")

    def _cambia_sbircia(self, acceso: bool):
        """Opzione «Sbircia il tallone»: si salva; vale dalla prossima analisi o partita."""
        impostazioni.imposta("sbircia_tallone", bool(acceso))
        self._output.append_riga(impostazioni.descrivi("sbircia_tallone", acceso) + "\n", "muted")

    def _cambia_scarti(self, acceso: bool):
        """Opzione «Sbircia gli scarti»: si salva; vale dalla prossima analisi o partita."""
        impostazioni.imposta("sbircia_scarti", bool(acceso))
        self._output.append_riga(impostazioni.descrivi("sbircia_scarti", acceso) + "\n", "muted")

    def _cambia_conta_carte(self, acceso: bool):
        """Opzione «Numero di carte su tutte le pile»: si salva e si ridisegnano
        la scheda Partita e i tavoli delle partite a mano aperte."""
        impostazioni.imposta("conta_carte", bool(acceso))
        tavolo = getattr(self._output, "_nodi_tavolo", None)
        if tavolo is not None:
            tavolo.ridisegna()
        for w in QApplication.topLevelWidgets():
            if hasattr(w, "tavolo") and hasattr(w.tavolo, "update"):
                w.tavolo.update()

    def _cambia_lingua(self, codice: str):
        """Opzioni → Lingua: i testi già disegnati non cambiano, quindi vale dal riavvio."""
        if codice == impostazioni.valore("lingua"):
            return
        impostazioni.imposta("lingua", codice)
        if QMessageBox.question(
                self, tr("Lingua"),
                tr("Lingua scelta: {lingua}. Vale dal prossimo avvio dell'applicazione.\n\nRiavvio adesso?",
                   lingua=LINGUE[codice])) == QMessageBox.StandardButton.Yes:
            from ui.finestra_tema import riavvia
            riavvia()

    def _apri_tema(self):
        from ui.finestra_tema import FinestraTema
        FinestraTema(self).exec()

    def _apri_filtri(self):
        from ui.finestra_filtri import FinestraFiltri
        FinestraFiltri(self._game_list, self).exec()

    def _scegli_motori(self):
        """Opzioni → «Motori del confronto…»."""
        from ui.finestra_motori import FinestraMotori
        FinestraMotori(self).exec()

    def _scegli_autore(self):
        """Opzioni → «Autore dei tuoi giochi…»."""
        from PyQt6.QtWidgets import QInputDialog
        nome, ok = QInputDialog.getText(
            self, tr("Autore dei tuoi giochi"),
            tr("Nome da scrivere nei giochi che crei o modifichi d'ora in poi\n(vuoto: nessun nome):"),
            text=impostazioni.valore("autore") or "")
        if ok:
            impostazioni.imposta("autore", nome.strip())

    def _importa_dati(self):
        """File → «Importa dati da un'altra cartella…»."""
        from ui.finestra_importa import FinestraImporta
        if self._partita_in_corso():
            return
        finestra = FinestraImporta(self)
        finestra.exec()
        if finestra.importato and QMessageBox.question(
                self, tr("Importa dati"),
                tr("I dati importati si usano dal prossimo avvio.\n\nRiavvio adesso?")
        ) == QMessageBox.StandardButton.Yes:
            from ui.finestra_tema import riavvia
            riavvia()

    def _apri_percorsi(self):
        from ui.finestra_percorsi import FinestraPercorsi
        if FinestraPercorsi(self).exec():
            righe = [f"  {percorsi.etichetta(k)}: {percorsi.mostra(v)}\n"
                     for k, v in percorsi.tutte().items()]
            self._output.append_riga(tr("Percorsi aggiornati:\n") + "".join(righe), "info")

    # ------------------------------------------------------------------
    # File → File salvati… (ui/finestra_file_salvati.py) e riutilizzo
    # ------------------------------------------------------------------

    def _apri_file_salvati(self):
        from ui.finestra_file_salvati import FinestraFileSalvati
        finestra = getattr(self, "_file_salvati", None)
        if finestra is None or not finestra.isVisible():
            self._file_salvati = finestra = FinestraFileSalvati(self)
        else:
            finestra.aggiorna()
        finestra.show()
        finestra.raise_()
        finestra.activateWindow()

    def _apri_log_operazioni(self):
        """Strumenti → «Log operazioni…» (ui/finestra_log_operazioni.py), una sola finestra."""
        from ui.finestra_log_operazioni import FinestraLogOperazioni
        finestra = getattr(self, "_log_operazioni", None)
        if finestra is None or not finestra.isVisible():
            self._log_operazioni = finestra = FinestraLogOperazioni()
            finestre.mostra_indipendente(finestra)
        finestra.raise_()
        finestra.activateWindow()

    def _apri_db_partite(self, piano: str | None = None):
        """Strumenti → «Database Partite» (ui/finestra_db_partite.py); `piano`: l'etichetta
        di un piano su cui filtrare subito."""
        from ui.finestra_db_partite import FinestraDbPartite
        finestra = getattr(self, "_db_partite", None)
        if finestra is None or not finestra.isVisible():
            self._db_partite = finestra = FinestraDbPartite()
            finestra.ripeti_piano.connect(lambda piano: self._piano_analisi(ripeti=piano))
            finestra.gioca_salvata.connect(lambda dati: self.gioca_mazzo_salvato(dati, True))
            finestre.mostra_indipendente(finestra)
        finestra.aggiorna()
        if piano:
            finestra.scegli_piano(piano)
        finestra.raise_()
        finestra.activateWindow()

    def apri_analisi_nel_wizard(self, percorso: str):
        self._apri_wizard_scaffold(analisi=percorso)

    def gioca_mazzo_salvato(self, dati: dict, a_mano: bool):
        """Un mazzo salvato (core.file_salvati.leggi_mazzo): a mano o come replay."""
        modulo = self._game_list.modulo_da_file(dati["gioco"])
        if modulo is None:
            QMessageBox.information(self, tr("Mazzo salvato"),
                                    tr("Il gioco {gioco} non è installato.", gioco=dati['gioco']))
            return
        if a_mano:
            from ui import gioca_partita
            finestra = gioca_partita.gioca(modulo, self)
            if finestra is not None:
                finestra.carica_mazzo(dati["mazzo"], dati["parametri"], dati.get("titolo"))
            return
        if self._runner is not None and self._runner.isRunning():
            QMessageBox.information(self, tr("Partite in corso"),
                                    tr("Ferma le partite in corso prima di rivedere un mazzo."))
            return
        self._game_list.seleziona(modulo)
        if self._modulo_corrente is not modulo:
            return
        params = {**self._params.get_params(), **dati["parametri"]}
        self._mostra_replay(list(dati["mazzo"]), params, "mazzo salvato", "mazzo salvato")

    def usa_backup(self, voce) -> bool:
        """
        Esegue, dopo conferma, quello che si può fare con un backup (vedi
        core.file_salvati.azione_backup). Restituisce True se qualcosa è cambiato.
        """
        from core import file_salvati
        from tools import installa_gioco as ig
        azione = file_salvati.azione_backup(voce)[0]
        if not azione or self._partita_in_corso():
            return False
        gioco = voce.nome
        modulo = self._game_list.modulo_da_file(gioco)
        domande = {
            "ripristina_gioco": tr("Rimetto il gioco {gioco}?", gioco=gioco),
            "annulla_installazione": tr("Annullo l'installazione di {gioco}? I file tornano com'erano "
                                        "prima (un gioco nuovo viene eliminato).", gioco=gioco),
            "ripristina_motore": tr("Rimetto {gioco} com'era prima del cambio di motore?", gioco=gioco),
            "annulla_correzioni": tr("Annullo le correzioni di {gioco} salvate in questo backup?", gioco=gioco),
        }
        testo = domande[azione]
        if azione == "annulla_correzioni":
            from tools.correggi_giochi import ultimo_backup
            modificati = ultimo_backup(gioco)["modificati"]
            if modificati:
                testo += (tr("\n\nAttenzione: questi file sono cambiati dopo le correzioni e anche "
                             "quelle modifiche andrebbero perse:\n")
                          + "".join(f"  • {p}\n" for p in modificati))
        if QMessageBox.question(
                self, tr("Usa il backup"), testo,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
        try:
            if azione == "ripristina_gioco":
                self._ripristina_da(gioco, voce.percorso)
            elif azione == "annulla_installazione":
                fatti = ig.annulla_installazione(voce.percorso)
                self._gioco_installato(gioco)
                self._output.append_riga(
                    tr("↶ Installazione di {gioco} annullata:\n", gioco=gioco) + "".join(f"  {r}\n" for r in fatti), "warn")
            elif azione == "ripristina_motore":
                from tools.motore_gioco import ripristina_motore
                ripristina_motore(voce.percorso)
                if modulo is not None:
                    self._motore_installato(modulo)
            else:
                from tools.correggi_giochi import ripristina_backup
                file, esito = ripristina_backup(voce.percorso)
                righe = [tr("BACKUP RIPRISTINATO per {gioco}:\n", gioco=gioco)]
                righe += [f"  ↶ {p}\n" for p in file] + [f"{esito}\n"]
                if modulo is not None:
                    self._game_list.seleziona(modulo)
                    self._ricarica_gioco(righe)
        except (ig.InstallazioneNonRiuscita, OSError, ValueError, KeyError) as e:
            QMessageBox.critical(self, tr("Usa il backup"), tr("Non riuscito:\n\n{errore}", errore=e))
            return False
        return True

    def _apri_wizard_scaffold(self, modulo=None, analisi: str | None = None):
        """Apre il wizard; con `modulo` lo riempie con i parametri di quel gioco,
        con `analisi` importa quel file JSON."""
        esporta = hasattr(modulo, "GIOCO_INFO")
        nome = modulo.__name__.split(".")[-1] if esporta else ""
        chiave = "esporta-wizard"
        # Esporta in Wizard: la riga di stato mostra a che punto è (una fase per volta)
        totali = len(FinestraScaffoldGioco.FASI_ESPORTAZIONE) + 1

        def avanza(testo, fatte):
            if esporta:
                self._barra_stato.attivita(chiave, tr("Esporta in Wizard — {nome}: {testo}…", nome=nome, testo=testo),
                                           fatte, totali)
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

        avanza(tr("Apro il wizard"), 0)
        wizard = FinestraScaffoldGioco(self)
        wizard.gioco_installato.connect(self._gioco_installato)
        if analisi:
            QTimer.singleShot(0, lambda: wizard._importa_analisi(analisi))
        if esporta:
            try:
                note, provenienza = wizard.carica_da_gioco(
                    modulo, lambda testo, i, _n: avanza(testo, i + 1))
            except Exception:
                self._barra_stato.fine(chiave, tr("Esporta in Wizard — {nome}: non riuscita.", nome=nome))
                raise
            self._barra_stato.fine(chiave, tr("Esporta in Wizard — {nome}: gioco caricato nel wizard.", nome=nome))
            if provenienza == "completa":
                if wizard._get_nome() == nome:
                    note = [tr("Il wizard contiene la configurazione completa di {nome}. "
                               "«Salva e installa» lo sostituisce, con un backup.", nome=nome)] + note
                else:
                    note = [tr("Il wizard contiene la configurazione completa di {nome}. "
                               "Un gioco del wizard ha il prefisso D_/S_ secondo le regole e il "
                               "suffisso _wiz: «Salva e installa» lo installa come "
                               "{get_nome} e {nome} resta com'è (si può disinstallare "
                               "dal menu Strumenti).", nome=nome, get_nome=wizard._get_nome())] + note
            testo = "\n\n".join(note)
            QTimer.singleShot(0, lambda: QMessageBox.information(
                wizard, tr("Esporta in Wizard — {nome}", nome=nome), testo))
        wizard.exec()

    def _gioca_partita(self, modulo):
        """Menu contestuale «Gioca una partita…»: finestra indipendente, se ne aprono anche più."""
        from ui import gioca_partita
        gioca_partita.gioca(modulo, self)

    def _scrivi_nota(self, modulo):
        """Menu del gioco → «Scrivi nota…»: finestra non modale, una per gioco."""
        from ui.finestra_note import FinestraNota
        gioco = os.path.splitext(os.path.basename(modulo.__file__))[0]
        aperte = self.__dict__.setdefault("_finestre_note", {})
        finestra = aperte.get(gioco)
        if finestra is None or not finestra.isVisible():
            nome = getattr(modulo, "GIOCO_INFO", {}).get("nome", gioco)
            aperte[gioco] = finestra = FinestraNota(gioco, nome, self)
            finestra.salvata.connect(self._game_list.aggiorna_note)
        finestra.show()
        finestra.raise_()
        finestra.activateWindow()

    def _guida_costruzione(self, modulo):
        """Menu del gioco → «Come costruirlo nel Wizard…»: la guida passo passo (senza IA)
        in una finestra non modale."""
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QPlainTextEdit, QPushButton, QMessageBox
        from PyQt6.QtGui import QFontDatabase
        from ui import guida_costruzione
        nome = getattr(modulo, "GIOCO_INFO", {}).get("nome", modulo.__name__)
        analisi = guida_costruzione.analisi_del_gioco(modulo)
        if analisi is None:
            QMessageBox.information(
                self, tr("Come costruirlo nel Wizard"),
                tr("«{nome}» è scritto a mano e non ha una descrizione per il wizard: "
                   "la guida c'è solo per i giochi fatti con il wizard (nome che finisce per _wiz).", nome=nome))
            return
        d = QDialog(self)
        d.setWindowTitle(tr("Come costruire «{nome}» nel wizard", nome=nome))
        d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        lay = QVBoxLayout(d)
        testo = QPlainTextEdit(guida_costruzione.guida(analisi))
        testo.setReadOnly(True)
        testo.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        lay.addWidget(testo)
        copia = QPushButton(tr("Copia"))
        copia.clicked.connect(lambda: QApplication.clipboard().setText(testo.toPlainText()))
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(d.accept)
        lay.addWidget(copia)
        lay.addWidget(chiudi)
        d.resize(900, 700)
        d.show()

    def _esporta_note(self):
        """Strumenti → «Esporta note…»: un file di testo con le note, gioco per gioco."""
        for finestra in self.__dict__.get("_finestre_note", {}).values():
            if finestra.isVisible():
                finestra.salva()            # anche la nota ancora aperta
        if not note_giochi.tutte():
            QMessageBox.information(self, tr("Esporta note"), tr("Non hai ancora scritto nessuna nota: "
                                       "usa «Scrivi nota…» nel menu di un gioco (tasto destro)."))
            return
        nomi = {os.path.splitext(os.path.basename(getattr(m, "__file__", "")))[0]:
                getattr(m, "GIOCO_INFO", {}).get("nome", n)
                for n, m in self._game_list.moduli().items()}
        percorso, _ = QFileDialog.getSaveFileName(
            self, tr("Esporta note"),
            percorsi.proposta("note_esportate", f"note_{datetime.now():%Y%m%d_%H%M}.txt"),
            tr("Testo (*.txt)"))
        if not percorso:
            return
        try:
            with open(percorso, "w", encoding="utf-8") as f:
                f.write(note_giochi.testo_esportazione(nomi))
        except OSError as e:
            QMessageBox.warning(self, tr("Esporta note"), tr("Non riesco a scrivere il file:\n{errore}", errore=e))
            return
        self._output.append_riga(tr("Note esportate in {percorso}\n", percorso=percorso), "info")

    def _gioca_mazzo_replay(self):
        """«Gioca a mano» della scheda Partita: il mazzo del replay, da giocare."""
        from ui import gioca_partita
        modulo, mazzo, params = self._replay
        finestra = gioca_partita.gioca(modulo, self)
        if finestra is not None:
            finestra.carica_mazzo(mazzo, params)

    def _confronta_motori(self):
        """Strumenti → «Confronta motori BT…» (ui/finestra_confronto_bt.py)."""
        from ui.finestra_confronto_bt import FinestraConfrontoBT
        finestra = FinestraConfrontoBT(self._game_list.moduli(), self._modulo_corrente,
                                       elenco=self._game_list, barra=self._barra_stato)
        if not finestra.giochi:
            QMessageBox.information(self, tr("Confronta motori BT"),
                                    tr("Nessun gioco S_ del wizard installato: i motori si confrontano "
                                       "sui giochi generati dal wizard."))
            return
        finestra.motore_installato.connect(self._motore_installato)
        finestra.piano_richiesto.connect(self._piano_confronto)
        finestre.mostra_indipendente(finestra)

    def _piano_confronto(self, da_finestra=None):
        """«Piano confronto motori BT»: sceglie i giochi e avvia il confronto in background.
        `da_finestra`: la finestra «Confronta motori BT» da cui prendere le scelte."""
        from ui.finestra_piano import FinestraPiano, PianoInCorso
        if self._piano is not None and self._piano.in_corso():
            QMessageBox.information(da_finestra or self, tr("Piano confronto motori BT"),
                                    tr("C'è già un piano di confronto in corso: aspetta che finisca "
                                       "o fermalo dalla riga di stato in basso."))
            return
        scelte = da_finestra.impostazioni_correnti() if da_finestra is not None else {}
        finestra = FinestraPiano(self._game_list.moduli(), self._game_list.nomi_visibili(),
                                 scelte, da_finestra or self)
        if not finestra.giochi:
            QMessageBox.information(self, tr("Piano confronto motori BT"),
                                    tr("Nessun gioco S_ del wizard installato: i motori si confrontano "
                                       "sui giochi generati dal wizard."))
            return
        if not finestra.exec():
            return
        self._piano = PianoInCorso(finestra.piano(), self._barra_stato, self)
        self._piano.motore_installato.connect(self._motore_installato)
        self._piano.avvia()

    def _piano_analisi(self, ripeti: str | None = None):
        """Strumenti → «Piano analisi partite…» (ui/finestra_piano_analisi.py): analizza in
        background i giochi scelti e registra le analisi nel database partite.
        `ripeti`: l'etichetta di un piano del database da rifare con altri parametri."""
        from ui.finestra_piano_analisi import FinestraPianoAnalisi, PianoAnalisiInCorso
        if self._piano_analisi_in_corso is not None and self._piano_analisi_in_corso.in_corso():
            QMessageBox.information(self, tr("Piano analisi partite"),
                                    tr("C'è già un piano di analisi in corso: aspetta che finisca "
                                       "o fermalo dalla riga di stato in basso."))
            return
        if self._runner is not None and self._runner.isRunning():
            QMessageBox.information(self, tr("Piano analisi partite"),
                                    tr("C'è un'analisi in corso: aspetta che finisca (o fermala) prima "
                                       "di avviare un piano."))
            return
        precedente = etichetta = None
        if ripeti:
            precedente = db_partite.scelte_del_piano(ripeti)
            moduli = self._game_list.moduli()
            mancanti = [g for g in precedente["giochi"] if g not in moduli]
            precedente["giochi"] = [g for g in precedente["giochi"] if g in moduli]
            if not precedente["giochi"]:
                QMessageBox.information(self, tr("Piano analisi partite"),
                                        tr("Nessun gioco del piano «{ripeti}» è più installato.", ripeti=ripeti))
                return
            if mancanti:
                QMessageBox.information(self, tr("Piano analisi partite"),
                                        tr("Non più installati, restano fuori dal piano: ")
                                        + ", ".join(mancanti))
            etichetta = piano_analisi.etichetta_libera(ripeti)
        finestra = FinestraPianoAnalisi(self._game_list.moduli(), self._game_list.nomi_visibili(), self,
                                        precedente=precedente, etichetta=etichetta,
                                        elenco=self._game_list)
        if not finestra.exec():
            return
        self._piano_analisi_in_corso = PianoAnalisiInCorso(
            finestra.piano(), self._barra_stato, self, apri_database=self._apri_db_partite)
        self._piano_analisi_in_corso.avvia()

    def closeEvent(self, evento):
        """Un piano di analisi o di confronto in corso va fermato prima di chiudere."""
        if self._piano_analisi_in_corso is not None and self._piano_analisi_in_corso.in_corso():
            if QMessageBox.question(
                    self, tr("Piano analisi partite in corso"),
                    tr("C'è un piano di analisi partite in corso. Lo fermo ed esco?\n\n"
                       "Le analisi già finite restano nel database partite.")
            ) != QMessageBox.StandardButton.Yes:
                evento.ignore()
                return
            self._piano_analisi_in_corso.chiudi()
        if self._piano is not None and self._piano.in_corso():
            if QMessageBox.question(
                    self, tr("Piano confronto motori BT in corso"),
                    tr("C'è un piano di confronto in corso. Lo fermo ed esco?\n\n"
                       "Il report con i risultati ottenuti finora viene salvato.")
            ) != QMessageBox.StandardButton.Yes:
                evento.ignore()
                return
            self._piano.chiudi()
        # il database è una finestra a sé: senza chiuderla l'applicazione resterebbe aperta
        if self._finestra_database is not None:
            self._finestra_database.close()
        finestre.chiudi_tutte()
        super().closeEvent(evento)

    def _scegli_fonte(self):
        """Opzioni → «Fonte dei giochi…»."""
        from ui.finestra_database import scegli_fonte
        scegli_fonte(self)

    def _apri_database(self):
        """Strumenti → «Database Solitari» (ui/finestra_database.py): finestra
        indipendente, senza genitore, così non resta sopra la principale né si
        riduce a icona con lei."""
        from ui.finestra_database import FinestraDatabase
        if self._finestra_database is None:
            self._finestra_database = FinestraDatabase(barra=self._barra_stato)
            self._finestra_database.gioco_installato.connect(self._gioco_installato)
            self._finestra_database.gioca_richiesto.connect(self._gioca_dal_database)
        finestra = self._finestra_database
        # se era ridotta a icona torna com'era (anche ingrandita)
        finestra.setWindowState(finestra.windowState() & ~Qt.WindowState.WindowMinimized)
        finestra.show()
        finestra.raise_()
        finestra.activateWindow()
        finestra.aggiorna_vista()  # se era già aperta, show() non la ridisegna

    def _esporta_in_wizard(self, modulo):
        """Menu contestuale «Esporta in Wizard»."""
        self._apri_wizard_scaffold(modulo)

    def _gioca_dal_database(self, nome_file: str):
        """«Gioca una partita…» dal menu contestuale del database dei giochi."""
        modulo = self._game_list.modulo_da_file(nome_file)
        if modulo is None:
            QMessageBox.information(self, tr("Gioca una partita"),
                                    tr("Il gioco {nome_file} non è nella lista dei giochi.", nome_file=nome_file))
            return
        self._gioca_partita(modulo)

    # ------------------------------------------------------------------
    # Screenshot dei giochi (ui/schermata_gioco.py)
    # ------------------------------------------------------------------

    def _anteprima_gioco(self, modulo):
        """Il mouse sul nome di un gioco: la sua schermata memorizzata, al posto del Log."""
        nome = None if modulo is None else giochi_installati.nome_file(modulo)
        if nome != self._gioco_in_anteprima:
            self._gioco_in_anteprima = nome
            self._output.anteprima_gioco(None if nome is None else schermata_gioco.leggi(nome))

    def _scrivi_schermata(self, modulo):
        """La schermata memorizzata del gioco, se c'è, nel Log."""
        immagine = schermata_gioco.leggi(giochi_installati.nome_file(modulo))
        if immagine is not None:
            self._output.append_schermata(modulo.GIOCO_INFO.get("nome", ""), immagine)

    def _screenshot_gioco(self, modulo):
        """Menu del gioco → «Screenshot»: lo rifà, lo memorizza e lo scrive nel Log."""
        titolo = modulo.GIOCO_INFO.get("nome", "")
        try:
            immagine = schermata_gioco.fotografa(modulo)
        except Exception as e:           # il file del gioco può sbagliare in molti modi
            self._output.append_riga(tr("⚠ Screenshot di {nome} non riuscito: {errore}\n",
                                        nome=titolo, errore=e), "warn")
            return
        self._output.append_schermata(titolo, immagine)
        try:
            schermata_gioco.salva(giochi_installati.nome_file(modulo), immagine)
        except OSError as e:
            self._output.append_riga(tr("⚠ Lo screenshot non si memorizza: {errore}\n", errore=e), "warn")

    def _rifai_schermata(self, nome: str):
        """Gioco installato o cambiato: la schermata di prima non vale più, se ne fa una nuova.
        Ad analisi avviata si toglie soltanto (fotografare userebbe il caso delle partite)."""
        schermata_gioco.elimina(nome)
        self._gioco_in_anteprima = None
        modulo = self._game_list.modulo_da_file(nome)
        if modulo is None or (self._runner is not None and self._runner.isRunning()):
            return
        try:
            schermata_gioco.crea(modulo)
            if modulo is self._modulo_corrente:      # nel Log c'è ancora quella di prima
                self._scrivi_schermata(modulo)
        except Exception as e:
            self._output.append_riga(tr("⚠ Screenshot di {nome} non riuscito: {errore}\n",
                                        nome=nome, errore=e), "warn")

    def _gioco_installato(self, nome: str):
        """
        Mostra nella lista lo stato di un gioco appena installato, modificato, ripristinato o
        tornato quello di prima: caricandolo si registra anche il disegno del suo tavolo.
        """
        percorso = giochi_installati.percorso(nome)
        if percorso is None:                     # installazione annullata: non c'era prima
            modulo = self._game_list.modulo_da_file(nome)
            if modulo is not None:
                self._game_list.rimuovi(modulo)
            schermata_gioco.elimina(nome)
            return
        errore = self._game_list.aggiungi(percorso)
        if errore:
            self._output.append_riga(tr("⚠ {nome}: il gioco non si carica.\n{errore}\n", nome=nome, errore=errore), "warn")
            return
        self._rifai_schermata(nome)

    # ------------------------------------------------------------------
    # Disinstallazione e ripristino (tools/installa_gioco.py)
    # ------------------------------------------------------------------

    def _partita_in_corso(self) -> bool:
        if self._runner is not None and self._runner.isRunning():
            QMessageBox.information(self, tr("Partite in corso"),
                                    tr("Ferma le partite in corso prima di disinstallare o ripristinare."))
            return True
        return False

    def _duplica_gioco(self, modulo):
        """Menu del gioco → «Duplica gioco»: installa una copia con il nome rinumerato."""
        from tools import installa_gioco as ig
        nome = modulo.__name__.split(".")[-1]
        if self._partita_in_corso():
            return
        try:
            nuovo, cartella = ig.duplica(nome)
        except (ig.InstallazioneNonRiuscita, OSError) as e:
            QMessageBox.critical(self, tr("Duplica gioco"), tr("{errore}\n\nNessun file è stato modificato.", errore=e))
            return
        self._gioco_installato(nuovo)
        ok, rapporto = ig.verifica(nuovo)
        self._output.append_riga(
            tr("⧉ {nome} duplicato come {nuovo} (backup: {cartella}).\n",
               nome=nome, nuovo=nuovo, cartella=percorsi.mostra(cartella)), "info")
        if not ok:
            self._output.append_riga(tr("⚠ {nuovo}: le verifiche segnalano problemi:\n{rapporto}\n",
                                        nuovo=nuovo, rapporto=rapporto), "warn")

    def _torna_originale(self, modulo):
        """Menu del gioco → «Torna all'originale…»: toglie la copia modificata dall'utente."""
        from tools import installa_gioco as ig
        nome = giochi_installati.nome_file(modulo)
        if self._partita_in_corso():
            return
        if QMessageBox.question(
                self, tr("Torna all'originale"),
                tr("Rimetto {nome} com'è fornito con il programma?\n\nLa tua copia modificata va in "
                   "{cartella}/: la rimetti da File → «File salvati…».",
                   nome=nome, cartella=percorsi.mostra(ig.cartella_backup()))
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            cartella = ig.torna_originale(nome)
        except (ig.InstallazioneNonRiuscita, OSError) as e:
            QMessageBox.critical(self, tr("Torna all'originale"), tr("Non riuscito: {errore}", errore=e))
            return
        self._gioco_installato(nome)
        self._output.append_riga(tr("↶ {nome}: tornato l'originale (la tua copia è in "
                                    "{cartella}).\n", nome=nome, cartella=percorsi.mostra(cartella)), "info")

    def _disinstalla_gioco(self, modulo=None):
        """Disinstalla `modulo` (menu contestuale) o, dal menu Strumenti, il gioco selezionato."""
        from tools import installa_gioco as ig
        # triggered() di QAction passa un booleano: vale il gioco selezionato
        modulo = modulo if hasattr(modulo, "GIOCO_INFO") else self._modulo_corrente
        nome = modulo.__name__.split(".")[-1] if modulo else ""
        if not nome or self._partita_in_corso():
            return
        try:
            parti = ig.descrivi_parti(nome, ig.parti_del_gioco(nome))
        except ig.InstallazioneNonRiuscita as e:
            QMessageBox.critical(self, tr("Disinstalla gioco"), str(e))
            return
        if QMessageBox.question(
                self, tr("Disinstalla gioco"),
                tr("Disinstallo {nome}. Tolgo:\n\n", nome=nome)
                + "\n".join(f"• {p}" for p in parti)
                + tr("\n\nIl resto dei file non cambia. Le parti tolte vengono salvate in "
                     "{cartella}/: si rimettono con Strumenti → «Ripristina gioco disinstallato…».",
                     cartella=percorsi.mostra(ig.cartella_backup()))
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            cartella, _ = ig.disinstalla(nome)
        except (ig.InstallazioneNonRiuscita, OSError) as e:
            QMessageBox.critical(self, tr("Disinstallazione non riuscita"), tr("{errore}\n\nNessun file è stato modificato.",
                                                                           errore=e))
            return
        self._game_list.rimuovi(self._game_list.modulo_da_file(nome) or modulo)
        self._output.append_riga(tr("✖ {nome} disinstallato (backup: "
                                    "{cartella}).\n", nome=nome, cartella=percorsi.mostra(cartella)), "warn")

    def _ripristina_gioco(self):
        from PyQt6.QtWidgets import QInputDialog
        from tools import installa_gioco as ig
        if self._partita_in_corso():
            return
        disponibili = ig.giochi_ripristinabili()
        if not disponibili:
            QMessageBox.information(self, tr("Ripristina gioco"), tr("Nessun gioco disinstallato da ripristinare."))
            return
        voci = [tr("{gioco}  (disinstallato il {data})", gioco=g, data=os.path.basename(c).replace("_", " ", 1))
                for g, c in disponibili.items()]
        scelta, ok = QInputDialog.getItem(self, tr("Ripristina gioco"), tr("Gioco da rimettere:"), voci, 0, False)
        if not ok:
            return
        nome = scelta.split()[0]
        try:
            self._ripristina_da(nome, disponibili[nome])
        except (ig.InstallazioneNonRiuscita, OSError) as e:
            QMessageBox.critical(self, tr("Ripristino non riuscito"), tr("{errore}\n\nNessun file è stato modificato.",
                                                                     errore=e))

    def _ripristina_da(self, nome: str, cartella: str):
        """Rimette il gioco disinstallato dal backup `cartella`."""
        from tools import installa_gioco as ig
        ig.ripristina(cartella)
        self._gioco_installato(nome)
        self._output.append_riga(tr("✔ {nome} ripristinato.\n", nome=nome), "head")

    def _build(self):
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(2)

        # 1. Finestra Sinistra: Lista Giochi (Larghezza controllata)
        self._game_list = GameListPanel()
        self._game_list.setMinimumWidth(180)
        self._game_list.setMaximumWidth(280)
        self.splitter.addWidget(self._game_list)

        # 2. Finestra Centrale: Parametri + Descrizione
        center_widget = QWidget()
        center_lay = QVBoxLayout(center_widget)
        center_lay.setContentsMargins(5, 5, 5, 5)
        center_widget.setMinimumWidth(450)

        self._params = ParamPanel()
        center_lay.addWidget(self._params, stretch=1)

        # Pulsanti Replay
        self._btn_container = QWidget()
        btn_lay = QHBoxLayout(self._btn_container)
        self._btns = {}
        etichette = {"vinta": tr("Vinta"), "quasi vinta": tr("Migliore"), "persa male": tr("Peggiore")}
        for tipo in ["vinta", "quasi vinta", "persa male"]:
            btn = QPushButton(etichette[tipo])
            btn.clicked.connect(lambda checked, t=tipo: self._avvia_notevole(t))
            btn.setEnabled(False)
            btn_lay.addWidget(btn)
            self._btns[tipo] = btn
        self._btn_motori_mazzo = QPushButton(tr("Motori sul mazzo…"))
        self._btn_motori_mazzo.setToolTip(
            tr("Rigioca i mazzi notevoli con più motori di ricerca: efficienza su quelli vinti, "
               "carte rimaste su quelli persi (giochi S_ del wizard)"))
        self._btn_motori_mazzo.clicked.connect(self._motori_sul_mazzo)
        self._btn_motori_mazzo.setEnabled(False)
        btn_lay.addWidget(self._btn_motori_mazzo)
        self._replay = None

        center_lay.addWidget(self._btn_container, stretch=0)
        self.splitter.addWidget(center_widget)

        # 3. Finestra Destra: Output
        self._output = OutputPanel()
        self._output.setMinimumWidth(650)
        self.splitter.addWidget(self._output)

        # Stretch: Lista(0), Centro(1), Output(3)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 3)

        self.setCentralWidget(self.splitter)

        # Riga di stato: le attività in background (confronti, database)
        self._barra_stato = BarraStato()
        self.statusBar().addWidget(self._barra_stato, 1)
        self._piano = None
        self._piano_analisi_in_corso = None
        self._finestra_database = None  # creata alla prima apertura

        # Allarga/Riduci delle schede: il pannello centrale si chiude a larghezza 0
        self._dimensioni_normali = None
        self._output.allarga_cambiato.connect(self._allarga_schede)
        self.splitter.splitterMoved.connect(
            lambda *_: self._output.set_allargato(self._schede_allargate()))

        self._game_list.gioco_selezionato.connect(self._on_gioco_selezionato)
        self._game_list.disinstalla_richiesto.connect(self._disinstalla_gioco)
        self._game_list.esporta_wizard_richiesto.connect(self._esporta_in_wizard)
        self._game_list.nota_richiesta.connect(self._scrivi_nota)
        self._game_list.guida_richiesta.connect(self._guida_costruzione)
        self._game_list.duplica_richiesto.connect(self._duplica_gioco)
        self._game_list.originale_richiesto.connect(self._torna_originale)
        self._game_list.gioca_richiesto.connect(self._gioca_partita)
        self._game_list.schermata_richiesta.connect(self._screenshot_gioco)
        self._game_list.gioco_sorvolato.connect(self._anteprima_gioco)
        self._game_list.giorno_richiesto.connect(self._solitario_del_giorno)
        self._params.avvia_richiesto.connect(self._on_avvia)
        self._params.stop_richiesto.connect(self._on_stop)
        self._output.correggi_richiesto.connect(self._apri_correzioni)
        self._output.gioca_a_mano_richiesto.connect(self._gioca_mazzo_replay)
        self._output.motore_replay_scelto.connect(self._rigioca_con_motore)
        self._output.annulla_correzione_richiesto.connect(self._annulla_correzione)
        self._output.conferma_correzioni_richiesta.connect(self._conferma_correzioni)

        # Mostra nel Tab Log gli eventuali file non caricati
        # (dopo la prima selezione della lista, che svuota il Log)
        QTimer.singleShot(0, self._mostra_errori_caricamento)

    def _mostra_errori_caricamento(self):
        """Emette nel Tab Log la diagnosi dei file gioco che non hanno potuto essere caricati."""
        aggiornati = [n for n in giochi_installati.dell_utente()
                      if giochi_installati.originale_aggiornato(n)]
        if aggiornati:
            self._output.append_riga(
                tr("⚠ L'aggiornamento del programma ha cambiato l'originale di questi giochi, che hai modificato: "
                   "{giochi}.\nSi usa ancora la tua copia; per la versione nuova: clic destro sul gioco → «Torna "
                   "all'originale…».\n", giochi=", ".join(sorted(aggiornati))), "warn")
        errori = getattr(self._game_list, "errori_caricamento", [])
        if not errori:
            return

        # Porta il focus sul Tab Log (indice 0) così l'utente li vede subito
        if hasattr(self._output, "_tabs"):
            self._output._tabs.setCurrentIndex(0)

        intestazione = tr("⚠ {n_errori} file con errori durante il caricamento:\n\n", n_errori=len(errori))
        self._output.append_riga(intestazione, "warn")

        for fname, dettaglio in errori:
            self._output.append_riga(f"▶ {fname}\n", "head")
            self._output.append_riga(f"{dettaglio}\n", "warn")

    def _aggiorna_pulsanti_replay(self):
        """Abilita e colora i pulsanti se il mazzo corrispondente è stato trovato."""
        stile_azzurro = f"""
            QPushButton {{
                background-color: {ACCENT};
                color: {ACCENT_TEXT};
                font-weight: bold;
                border-radius: 4px;
                padding: 5px;
            }}
            QPushButton:hover {{ background-color: {mescola(ACCENT, "#000000", 0.2)}; }}
        """

        # Iteriamo sulle chiavi del dizionario definito in _build()
        for tipo, btn in self._btns.items():
            # Controlla se in _mazzi_notevoli c'è qualcosa per questo tipo
            mazzo_data = self._mazzi_notevoli.get(tipo)
            ha_dati = mazzo_data is not None

            btn.setEnabled(ha_dati)
            if ha_dati:
                btn.setStyleSheet(stile_azzurro)
            else:
                btn.setStyleSheet("")  # Reset allo stile standard
        self._btn_motori_mazzo.setEnabled(bool(self._mazzi_per_motori()))

    def _schede_allargate(self) -> bool:
        """True se il pannello centrale è chiuso (col pulsante o trascinando il divisore)."""
        return self.splitter.sizes()[1] == 0

    def _allarga_schede(self, allarga: bool):
        """Chiude il pannello centrale a favore delle schede, o lo riapre."""
        dim = self.splitter.sizes()
        if allarga:
            if dim[1] > 0:
                self._dimensioni_normali = dim
            self.splitter.setSizes([dim[0], 0, dim[1] + dim[2]])
        else:
            normali = self._dimensioni_normali
            if not normali or sum(normali) != sum(dim) or normali[1] == 0:
                # finestra ridimensionata nel frattempo: proporzioni predefinite
                resto = sum(dim) - dim[0]
                centro = max(self.splitter.widget(1).minimumWidth(), resto // 4)
                normali = [dim[0], centro, resto - centro]
            self.splitter.setSizes(normali)
        self._output.set_allargato(self._schede_allargate())

    def _on_gioco_selezionato(self, modulo):
        self._modulo_corrente = modulo
        if self._schede_allargate():          # cambio gioco: vista normale
            self._allarga_schede(False)

        # 1. RESET LOGICA E UI REPLAY
        self._mazzi_notevoli = {k: None for k in self._mazzi_notevoli}
        self._aggiorna_pulsanti_replay()

        # 2. PULIZIA OUTPUT E RESET FOCUS
        self._output.pulisci()

        # CORREZIONE: Accedi al widget tab interno per cambiare pagina
        # Se nel tuo OutputPanel il QTabWidget si chiama in modo diverso (es. .tabs), usa quello.
        if hasattr(self._output, "_tabs"):
            self._output._tabs.setCurrentIndex(0)

        self._avvisi_struttura = []
        self._aggiorna_barra_correzioni()

        if hasattr(modulo, "GIOCO_INFO"):
            info = modulo.GIOCO_INFO

            params_da_caricare = list(info.get("input", info.get("parametri", [])))
            self._params.carica_gioco_con_params(modulo, params_da_caricare)

            try:
                from core.validator import validate_file
                errors, warnings = validate_file(modulo.__file__)

                if errors or warnings:
                    msg = tr("VALIDAZIONE {name}\n", name=modulo.__name__)
                    for e in errors: msg += f"❌ {e}\n"
                    for w in warnings: msg += f"⚠ {w}\n"
                    if warnings and not errors:
                        # Gli avvisi sono le regole della struttura comune:
                        # indica dove trovare la spiegazione e la correzione.
                        self._avvisi_struttura = list(warnings)
                        nome = modulo.__name__.split(".")[-1]
                        tutorial = os.path.join("tutorials", f"tutorial_{nome}.docx")
                        msg += (tr("Il gioco funziona; per uniformarlo alla struttura comune usa "
                                   "«Correggi struttura…» qui sopra")
                                + (tr(", oppure da terminale .venv/bin/python -m "
                                      "tools.correggi_giochi correggi {nome}", nome=nome)
                                   if percorsi.in_sviluppo() else "")
                                + (tr(" (tutorial: {tutorial})", tutorial=tutorial)
                                   if os.path.exists(os.path.join(_ROOT, tutorial)) else "")
                                + "\n")
                    self._output.append_riga(msg)

                    if errors:
                        self._params.set_running(False)
                        self._params._btn_avvia.setEnabled(False)
                        return
            except Exception as e:
                self._output.append_riga(tr("Errore validazione: {errore}\n", errore=e), "warn")

            out_cfg = info.get("output")
            if out_cfg is not None:
                ha_vittoria = out_cfg.vittoria is not None
                self._btns["vinta"].setVisible(ha_vittoria)
                colonne = colonne_del_gioco(info, self._params.motore_disponibile())
                self._output.set_vittoria(
                    out_cfg.vittoria,
                    tr(out_cfg.asse_x),
                    tr(out_cfg.asse_y),
                    colonne,
                )
            else:
                ha_vittoria = info.get("vittoria") is not None
                self._btns["vinta"].setVisible(ha_vittoria)

            nome_gioco = info.get('nome', '')
            self._output.abilita_tavolo(nome_gioco)

        # anche scorrendo la lista con le frecce: la schermata del gioco sotto i messaggi
        self._anteprima_gioco(None)
        self._scrivi_schermata(modulo)

    def _on_mazzo_vinto(self, mazzo_data, label: str = ""):
        """
        Gestisce i mazzi notevoli.
        mazzo_data: tupla (tipo, mazzo[, lk]) — tipo in {"vinta","migliore","peggiore"}
        lk: lookahead con cui è stata trovata la partita; serve per il replay
            fedele (un mazzo trovato con lk=1 rigiocato con lk=2 dà risultato diverso).
        """
        tipo_raw = "vinta"
        mazzo = None
        lk = None
        n_round = None   # solo nel ciclo sui ribaltamenti: il valore con cui il mazzo è stato trovato

        if isinstance(mazzo_data, tuple) and len(mazzo_data) >= 2:
            tipo_raw = mazzo_data[0]
            mazzo    = mazzo_data[1]
            lk       = mazzo_data[2] if len(mazzo_data) >= 3 else None
            n_round  = mazzo_data[4] if len(mazzo_data) >= 5 else None
        else:
            mazzo = mazzo_data

        mappa = {"migliore": "quasi vinta", "peggiore": "persa male", "vinta": "vinta"}
        tipo_final = mappa.get(tipo_raw, tipo_raw)

        if tipo_final in self._mazzi_notevoli:
            self._mazzi_notevoli[tipo_final] = (mazzo, label, lk, n_round)
            self._aggiorna_pulsanti_replay()

    def _on_avvia(self):
        """Gestisce l'inizio di una nuova sessione di analisi."""
        if not self._modulo_corrente:
            return
        if self._piano_analisi_in_corso is not None and self._piano_analisi_in_corso.in_corso():
            QMessageBox.information(self, tr("Analisi"), tr("Un piano analisi partite è in corso: aspetta che "
                                       "finisca o fermalo dalla riga di stato in basso."))
            return

        # Recupero parametri
        params = self._params.get_params()

        # Reset logica: svuota i mazzi trovati precedentemente
        for k in self._mazzi_notevoli:
            self._mazzi_notevoli[k] = None

        # Reset UI: pulisce i log e "spegne" i pulsanti replay
        self._output.pulisci()
        self._output.titolo_frequenze(self._nome_file_gioco(), self._parametri_leggibili(params))
        self._aggiorna_pulsanti_replay()

        # Configurazione Runner
        self._params.set_running(True)
        # prima il motore mescola tutti i mazzi (con molte partite anche secondi), poi
        # gioca: il primo avanzamento dice che l'analisi è cominciata
        self._params.set_stato(tr("Preparazione mazzi…"))
        self._game_list.setEnabled(False)
        self._output.abilita_correzioni(False)

        self._runner = RunnerThread(self._modulo_corrente, params)

        # Connessione segnali
        self._runner.riga.connect(self._output.append_riga)
        self._runner.progresso.connect(self._params.set_progresso)
        runner = self._runner

        def prima_partita(*_):
            runner.progresso.disconnect(prima_partita)
            if not runner.interrotto:           # dopo uno Stop resta «Arresto in corso…»
                self._params.set_stato(tr("Analisi in corso…"))
        self._runner.progresso.connect(prima_partita)
        self._runner.riga_stat.connect(self._output.append_stat)
        # righe delle statistiche, per il database delle partite
        righe = []
        self._analisi_in_corso = (self._modulo_corrente, dict(params), righe)
        self._runner.riga_stat.connect(lambda dati: righe.append(dict(dati)))
        self._runner.distribuzione.connect(self._output.append_distribuzione)
        self._runner.mazzo_vinto.connect(self._on_mazzo_vinto)

        # Gestione fine
        self._runner.fine.connect(self._on_fine)
        self._runner.errore.connect(self._on_errore)

        log_comandi.durante_analisi(self._runner)   # il log non rallenti la finestra
        self._runner.start()

    def _parametri_leggibili(self, params: dict) -> str:
        """I parametri dell'analisi con le etichette del pannello, su una riga."""
        voci = []
        for p in self._modulo_corrente.GIOCO_INFO.get("input", []):
            valore = params.get(p["chiave"])
            if valore is None or p["chiave"] == "mostra_log":
                continue
            if isinstance(valore, bool):
                valore = tr("sì") if valore else tr("no")
            voci.append(f"{tr(p.get('etichetta', p['chiave']))}: {tr(str(valore))}")
        if params.get("_motore"):
            from core.motori_bt import MOTORI
            voci.append(tr("Motore: {sigla}", sigla=MOTORI[params['_motore']].sigla))
        return "  ·  ".join(voci)

    def _scrivi_all_autore(self):
        """«Scrivi all'autore…», con il gioco scelto e, se c'è, la sua ultima analisi."""
        from ui.finestra_scrivi import FinestraScrivi
        gioco, parametri, seme = "", "", None
        if self._modulo_corrente:
            gioco, params = self._nome_file_gioco(), self._params.get_params()
            if self._ultima_analisi and self._ultima_analisi[0] is self._modulo_corrente:
                params = self._ultima_analisi[1]
            parametri, seme = self._parametri_leggibili(params), params.get("_seme")
        finestre.mostra_indipendente(FinestraScrivi(gioco, parametri, seme))

    def _classe_per_motori(self):
        """La classe del gioco corrente, se i motori BT la sanno giocare."""
        from core.motori_bt import giocabile_dai_motori
        from ui import gioca_partita
        if not self._modulo_corrente:
            return None
        classe = gioca_partita.classe_del_gioco(self._modulo_corrente)
        return classe if giocabile_dai_motori(classe) else None

    def _mazzi_per_motori(self) -> list:
        """I mazzi notevoli (e quello del replay, se è un altro) per «Motori sul mazzo»."""
        if self._classe_per_motori() is None:
            return []
        voci = []
        for tipo, nome in (("vinta", tr("Vinta")), ("quasi vinta", tr("Migliore")),
                           ("persa male", tr("Peggiore"))):
            dati = self._mazzi_notevoli.get(tipo)
            if dati and dati[0]:
                params = self._params_notevole(tipo)
                voci.append({"nome": nome, "mazzo": list(dati[0]), "parametri": params,
                             "profondita": params.get("lookahead_max")})
        if self._replay and self._replay[0] is self._modulo_corrente \
                and all(v["mazzo"] != self._replay[1] for v in voci):
            params = dict(self._replay[2])
            voci.append({"nome": tr("Mazzo del replay"), "mazzo": list(self._replay[1]),
                         "parametri": params, "profondita": params.get("lookahead_max")})
        return voci

    def _motori_sul_mazzo(self):
        from ui.finestra_motori_mazzo import FinestraMotoriMazzo
        voci = self._mazzi_per_motori()
        if not voci:
            return
        modulo = self._modulo_corrente
        finestra = FinestraMotoriMazzo(modulo, voci, barra=self._barra_stato)

        def rivedi(voce, motore, profondita):
            if self._modulo_corrente is not modulo or not self._game_list.isEnabled():
                QMessageBox.information(finestra, tr("Motori sul mazzo"), tr("Per rivedere la partita "
                                           "scegli di nuovo il gioco e aspetta che non sia in corso "
                                           "un'analisi o un replay."))
                return
            params = dict(voce["parametri"], _motore=motore)
            if profondita and "lookahead_max" in params:
                params["lookahead_max"] = profondita
            self._mostra_replay(voce["mazzo"], params, voce["nome"], voce["nome"])
            self.raise_()
            self.activateWindow()

        finestra.replay_richiesto.connect(rivedi)
        finestre.mostra_indipendente(finestra)

    def _rigioca_con_motore(self, motore: str):
        """Tendina «Motore» della barra del replay: lo stesso mazzo con un altro motore."""
        if not self._replay or not self._game_list.isEnabled():
            return
        modulo, mazzo, params = self._replay
        if modulo is self._modulo_corrente:
            self._mostra_replay(list(mazzo), dict(params, _motore=motore), "mazzo",
                                tr("motore {motore}", motore=motore))

    def _params_notevole(self, tipo) -> dict:
        """I parametri con cui rigiocare il mazzo notevole `tipo`."""
        dati = self._mazzi_notevoli[tipo]
        lk       = dati[2] if len(dati) > 2 else None
        n_round  = dati[3] if len(dati) > 3 else None

        params = self._params.get_params()
        # Il replay è di una sola partita: niente ciclo sui ribaltamenti, e il mazzo
        # si rigioca con i ribaltamenti con cui è stato trovato.
        params.pop("n_round_max", None)
        if n_round is not None and "n_round" in params:
            params["n_round"] = n_round

        # Ripristina il lookahead con cui la partita era stata trovata.
        # Senza questo, un mazzo trovato con lk=1 viene rigiocato con lk=2
        # (valore corrente del widget): scelte diverse → risultato diverso.
        if lk is not None and "lookahead_max" in params:
            params["lookahead_max"] = lk
        return params

    def _avvia_notevole(self, tipo):
        dati = self._mazzi_notevoli.get(tipo)
        if dati and dati[0]:
            prefisso = dati[1] if len(dati) > 1 else ""
            self._mostra_replay(dati[0], self._params_notevole(tipo), tipo, prefisso)

    def _mostra_replay(self, mazzo, params, tipo, prefisso=""):
        """Prepara Log e scheda Partita e rigioca `mazzo`."""
        # Pulisce SOLO il log, lasciando Statistiche e Frequenze intatti
        self._output.pulisci_log()
        if _ha_tavolo(self._modulo_corrente):
            self._output.mostra_partita()
        else:
            self._output.mostra_log()

        if prefisso:
            self._output.append_riga(tr("--- REPLAY: {prefisso} ---\n", prefisso=prefisso), "info")

        self._avvia_replay(mazzo, params, tipo)

    def _avvia_replay(self, mazzo, params, tipo):
        params["_mazzo_fisso"] = mazzo
        params["n_partite"] = 1

        # self._output.pulisci()  <--- RIMOSSO DA QUI

        # Passa il mazzo alla tab Partita per il popup di scaricamento
        nome_file = os.path.splitext(os.path.basename(self._modulo_corrente.__file__))[0]
        self._output.set_mazzo_replay(mazzo, nome_file, params)
        from ui import gioca_partita
        self._replay = (self._modulo_corrente, list(mazzo), dict(params))
        classe = self._classe_per_motori()
        if classe is None:
            self._output.imposta_motori_replay(None)
        else:
            from core.motori_bt import motore_della_classe
            self._output.imposta_motori_replay(params.get("_motore") or motore_della_classe(classe))
        self._output.abilita_gioco_a_mano(gioca_partita.motivo_non_giocabile(self._modulo_corrente))

        self._params.set_running(True)
        self._params.set_stato(tr("Replay in corso di {tipo}...", tipo=tipo))
        self._game_list.setEnabled(False)
        self._output.abilita_correzioni(False)

        self._runner = RunnerThread(self._modulo_corrente, params)
        self._runner.riga.connect(self._output.append_riga)
        self._runner.partita.connect(self._output.aggiorna_partita)
        self._runner.fine.connect(self._on_fine_replay)
        self._runner.errore.connect(self._on_errore)
        log_comandi.durante_analisi(self._runner)   # il log non rallenti la finestra
        self._runner.start()

    def _on_stop(self):
        if self._runner:
            self._runner.stop()
            # segno subito che lo stop è arrivato: la partita in corso finisce prima
            self._params.set_stato(tr("Arresto in corso…"))
            self._params._btn_stop.setEnabled(False)
        self._aggiorna_pulsanti_replay()

    def _on_fine(self):
        self._params.set_running(False)
        if self._runner is not None and self._runner.interrotto:
            self._params.set_stato(tr("■ Analisi fermata"), ok=False)
        else:
            self._params.set_stato(tr("✓ Completato"))
        self._output.mostra_stat()
        self._game_list.setEnabled(True)
        self._output.abilita_correzioni(True)
        self._aggiorna_pulsanti_replay()
        self._registra_analisi()
        self._game_list.aggiorna_giocati()

    def _registra_analisi(self):
        """L'analisi appena finita (o fermata) entra nel database delle partite."""
        analisi, self._analisi_in_corso = self._analisi_in_corso, None
        if analisi is None:
            return
        modulo, params, righe = analisi
        if not righe:
            return
        gioco = os.path.splitext(os.path.basename(modulo.__file__))[0]
        nome = getattr(modulo, "GIOCO_INFO", {}).get("nome", gioco)
        # il seme scelto a caso dal runner lo riportano le righe delle statistiche
        params.setdefault("_seme", None)
        if not params["_seme"]:
            params["_seme"] = righe[0].get("seme")
        self._ultima_analisi = (modulo, dict(params))
        # il mazzo anche per i giochi senza «Tipo mazzo»: lo dicono i mazzi notevoli
        mazzo = next((d[0] for d in self._mazzi_notevoli.values() if d and d[0]), None)
        if mazzo and not params.get("mazzo"):
            params["mazzo"] = db_partite.nome_mazzo(len(mazzo))
        try:
            db_partite.registra_analisi(gioco, nome, righe, params,
                                        interrotta=self._runner.interrotto,
                                        frequenze=self._output.stato_frequenze())
        except (sqlite3.Error, OSError) as e:
            self._output.append_riga(tr("Analisi non salvata nel database partite: {errore}\n", errore=e), "warn")

    def _on_fine_replay(self):
        self._params.set_running(False)
        self._params.set_stato(tr("✓ Replay completato"))
        self._game_list.setEnabled(True)
        self._output.abilita_correzioni(True)

        # Notifica la tab Partita: buffer completo, mostra controlli
        self._output.replay_completato()
        if _ha_tavolo(self._modulo_corrente):
            self._output.mostra_partita()
        else:
            self._output.mostra_log()
            scrollbar = self._output._log.verticalScrollBar()
            scrollbar.setValue(scrollbar.minimum())

    def _on_errore(self, msg: str):
        self._params.set_running(False)
        self._params.set_stato(tr("Errore!"), ok=False)
        self._game_list.setEnabled(True)
        self._output.abilita_correzioni(True)
        self._analisi_in_corso = None
        self._output.append_riga(tr("ERRORE:\n{msg}\n", msg=msg), "warn")

    # ------------------------------------------------------------------
    # Correzioni della struttura comune (stesse funzioni di tools.correggi_giochi)
    # ------------------------------------------------------------------

    def _nome_file_gioco(self) -> str:
        return self._modulo_corrente.__name__.split(".")[-1] if self._modulo_corrente else ""

    def _aggiorna_barra_correzioni(self):
        """Mostra «Correggi» se ci sono passi applicabili e «Annulla» se c'è un backup."""
        from tools.correggi_giochi import CORREZIONI, DA_APPLICARE, stati_correzioni, ultimo_backup
        gioco = self._nome_file_gioco()
        da_applicare, backup = 0, False
        if gioco in CORREZIONI:
            try:
                da_applicare = sum(1 for *_, s in stati_correzioni(gioco) if s == DA_APPLICARE)
                backup = ultimo_backup(gioco) is not None
            except Exception as e:
                self._output.append_riga(tr("Correzioni non disponibili: {errore!r}\n", errore=e), "warn")
        self._output.imposta_correzioni(da_applicare, backup)

    def _apri_correzioni(self):
        from ui.finestra_correzioni import FinestraCorrezioni
        gioco = self._nome_file_gioco()
        finestra = FinestraCorrezioni(gioco, self._avvisi_struttura, self)
        finestra.exec()
        esito = finestra.esito
        if not esito or not esito["applicati"]:
            return
        righe = [tr("CORREZIONI APPLICATE a {gioco} "
                    "(backup in {cartella}):\n", gioco=gioco, cartella=percorsi.mostra(esito['cartella']))]
        righe += [f"  ✓ {t}\n" for t in esito["applicati"]]
        righe += [tr("  – {nome}: saltato, il codice era cambiato\n", nome=t) for t in esito["saltati"]]
        righe.append(f"{esito['tutorial']}\n")
        self._ricarica_gioco(righe)

    def _annulla_correzione(self):
        from tools.correggi_giochi import ripristina_backup, ultimo_backup
        gioco = self._nome_file_gioco()
        ultimo = ultimo_backup(gioco)
        if ultimo is None:
            self._aggiorna_barra_correzioni()
            return
        m = ultimo["manifest"]
        testo = (tr("Ripristino il backup del {data}?\n\n"
                    "Annulla {n_correzioni} correzioni:\n", data=m['data'], n_correzioni=len(m['correzioni']))
                 + "".join(f"  • {t}\n" for t in m["correzioni"])
                 + tr("\nAnche il tutorial torna com'era prima della correzione.\n"))
        if ultimo["modificati"]:
            testo += (tr("\nAttenzione: questi file sono cambiati dopo le correzioni (a mano o "
                         "per un altro gioco) e il ripristino annullerebbe anche quelle modifiche:\n")
                      + "".join(f"  • {p}\n" for p in ultimo["modificati"]))
        risposta = QMessageBox.question(
            self, tr("Annulla correzione — {gioco}", gioco=gioco), testo,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No if ultimo["modificati"] else QMessageBox.StandardButton.Yes)
        if risposta != QMessageBox.StandardButton.Yes:
            return
        file, esito_tutorial = ripristina_backup(ultimo["cartella"])
        righe = [tr("BACKUP RIPRISTINATO per {gioco} ({data}):\n", gioco=gioco, data=m['data'])]
        righe += [f"  ↶ {p}\n" for p in file]
        righe.append(f"{esito_tutorial}\n")
        self._ricarica_gioco(righe)

    def _conferma_correzioni(self):
        """Rende definitive le correzioni del gioco: «Annulla» non viene più proposto."""
        from tools.correggi_giochi import conferma_backup, elenco_backup
        gioco = self._nome_file_gioco()
        n = len(elenco_backup(gioco))
        risposta = QMessageBox.question(
            self, tr("Rendi definitive — {gioco}", gioco=gioco),
            tr("Rendo definitive le correzioni di {gioco}?\n\n"
               "{n} backup non saranno più proposti per l'annullamento. Le cartelle restano "
               "in {cartella}/ con il suffisso -confermato, da cui si possono ancora "
               "recuperare i file a mano.",
               gioco=gioco, n=n, cartella=percorsi.mostra(percorsi.cartella('backup_correzioni'))),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if risposta != QMessageBox.StandardButton.Yes:
            return
        date = conferma_backup(gioco)
        self._aggiorna_barra_correzioni()
        self._output.append_riga(
            tr("Correzioni di {gioco} rese definitive ({n_date} backup confermati).\n", gioco=gioco, n_date=len(date)), "win")

    def _motore_installato(self, modulo):
        """«Confronta motori BT» ha cambiato il motore delle simulazioni di `modulo`:
        si rilegge il gioco (e, se è quello scelto, si riselezionano parametri e Log)."""
        nuovo, errore = self._game_list.ricarica(modulo)
        if nuovo is None:
            self._output.append_riga(tr("Il gioco non si carica più dopo il cambio di motore:\n{errore}\n",
                                        errore=errore),
                                     "warn")
            return
        if giochi_installati.nome_file(self._modulo_corrente) == giochi_installati.nome_file(modulo):
            self._on_gioco_selezionato(nuovo)
        self._output.append_riga(
            tr("{nome}: motore delle simulazioni cambiato "
               "(Strumenti → Confronta motori BT).\n", nome=nuovo.GIOCO_INFO.get('nome', '')), "win")

    def _ricarica_gioco(self, righe: list[str]):
        """Ricarica il gioco corrente dal file, rifà la validazione e riporta l'esito nel Log."""
        nuovo, errore = self._game_list.ricarica(self._modulo_corrente)
        if nuovo is None:
            self._output.pulisci_log()
            for r in righe:
                self._output.append_riga(r, "head")
            self._output.append_riga(
                tr("Il gioco non si carica più dopo la modifica; usa «Annulla ultima correzione» "
                   "per ripristinare il backup.\n{errore}\n", errore=errore), "warn")
            self._params._btn_avvia.setEnabled(False)
            self._output.imposta_correzioni(0, True)
            return
        self._on_gioco_selezionato(nuovo)   # pulisce il Log e rifà la validazione
        for r in righe:
            self._output.append_riga(r, "head")
        self._output.append_riga(tr("Gioco ricaricato.\n"), "win")
        self._game_list.setEnabled(True)