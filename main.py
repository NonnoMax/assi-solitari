"""
main.py  —  Entry point
================================
Lancia con:  python main.py          (python main.py --web: versione web nel browser)
Richiede:    pip install PyQt6
"""
import os
import sys

if __name__ == "__main__" and "--web" in sys.argv[1:]:      # prima di caricare Qt, che non serve
    from web.server import main as versione_web
    sys.exit(versione_web([a for a in sys.argv[1:] if a != "--web"]))

from PyQt6.QtCore import QLibraryInfo, QLocale, QStandardPaths, QTranslator
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMessageBox
from core import impostazioni, lingua, percorsi
from core.lingua import tr
from ui import palette, tooltip, log_comandi
from ui.finestra_importa import FinestraImporta
from ui.main_window import MainWindow


def _traduzioni_qt(app: QApplication) -> None:
    """
    Carica le traduzioni italiane dei testi propri di Qt (menu contestuali dei
    campi di testo e delle tabelle: Copia, Incolla, Seleziona tutto…; pulsanti
    delle finestre di dialogo standard). In inglese Qt non ne ha bisogno.
    """
    if lingua.corrente() != "it":
        QLocale.setDefault(QLocale(QLocale.Language.English))
        return
    QLocale.setDefault(QLocale(QLocale.Language.Italian, QLocale.Country.Italy))
    cartella = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    app._traduttori = []          # riferimento tenuto vivo per tutta la sessione
    for nome in ("qt_it", "qtbase_it"):   # qt_it comprende qtbase_it
        t = QTranslator(app)
        if t.load(nome, cartella):
            app.installTranslator(t)
            app._traduttori.append(t)
            break


def _proponi_importazione() -> bool:
    """
    Al primo avvio di una versione installata o portatile propone di copiare i dati da
    un'altra cartella. Restituisce True se qualcosa è stato importato.
    """
    if percorsi.in_sviluppo() or impostazioni.valore("importazione_proposta"):
        return False
    impostazioni.imposta("importazione_proposta", True)
    if QMessageBox.question(
            None, tr("Benvenuto"),
            tr("Hai già usato l'Analizzatore Solitari in un'altra cartella di questo computer?\n\n"
               "Posso copiare qui preferenze, partite, note, backup e giochi modificati. I file "
               "originali non cambiano. Lo puoi fare anche dopo, da File → «Importa dati da "
               "un'altra cartella…»."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
        return False
    finestra = FinestraImporta()
    finestra.exec()
    return finestra.importato


def main():
    app = QApplication(sys.argv)
    _traduzioni_qt(app)
    app.setApplicationName(tr("Analizzatore Solitari"))
    # Icona sotto Wayland: solo se l'app è registrata nel sistema con il suo file .desktop,
    # altrimenti Qt scrive nel terminale «Failed to register with host portal»
    if QStandardPaths.locate(QStandardPaths.StandardLocation.ApplicationsLocation, "analizzatore-solitari.desktop"):
        app.setDesktopFileName("analizzatore-solitari")
    app.setWindowIcon(QIcon(os.path.join(percorsi.PROGRAMMA, "ui", "icona.png")))
    palette.applica(app)   # tema e colori scelti in Opzioni → Tema e colori…
    tooltip.installa(app)  # box di spiegazione stretti, con il testo a capo
    log_comandi.installa(app)  # log delle operazioni (Strumenti → Log operazioni…)
    if _proponi_importazione():
        palette.applica(app)   # il tema può essere fra i dati importati

    win = MainWindow()
    win.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
