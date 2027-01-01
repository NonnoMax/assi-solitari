"""
tools/schermate.py
==================
Le schermate della guida (``docs/source/_static/schermate``), rifatte nella lingua chiesta:
stessi giochi, semi e misure di quelle di partenza, tema Scuro, 256 colori, dati vuoti in una
cartella temporanea (quindi niente di personale).

    .venv/bin/python -m tools.schermate en        # nome.en.png, che Sphinx usa nella guida inglese
    .venv/bin/python -m tools.schermate it        # nome.png
    .venv/bin/python -m tools.schermate en wizard # una sola

Dopo, guardarle: se i risultati dei giochi sono cambiati vanno aggiornati anche i numeri citati
nelle pagine (primi_passi, confronto_motori, database_partite).
"""
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARTELLA = os.path.join(ROOT, "docs", "source", "_static", "schermate")

#: i giochi del piano di esempio del Database Partite
_PIANO = ("S_FreeCell_wiz", "S_TriPeaks_wiz", "S_Coppie_wiz", "S_Golf_wiz", "S_Accordion_wiz", "S_Canfield_wiz")


def _attendi(finito=lambda: False, secondi: float = 1.0):
    """Fa vivere le finestre finché `finito()` o finché è passato il tempo."""
    from PyQt6.QtWidgets import QApplication
    fine = time.time() + secondi
    while time.time() < fine and not finito():
        QApplication.processEvents()
        time.sleep(0.005)


def _salva(finestra, nome: str, codice: str):
    from PIL import Image
    file = os.path.join(CARTELLA, f"{nome}.png" if codice == "it" else f"{nome}.{codice}.png")
    getattr(finestra, "grab", lambda: finestra)().save(file)     # finestra o immagine già pronta
    with Image.open(file) as intera:            # 256 colori scelti fra i suoi: pesa un terzo
        immagine = intera.convert("RGB").quantize(256, dither=Image.Dither.NONE)
    immagine.save(file, optimize=True)
    print(os.path.relpath(file, ROOT), "%d×%d" % immagine.size, flush=True)


def _finestra_principale(codice: str):
    """finestra_principale, frequenze e partita: Golf, 100 partite, seme 1."""
    from ui.main_window import MainWindow
    from ui.param_panel import _SpinSeme
    w = MainWindow()
    w.resize(1280, 780)
    w.show()
    w._game_list.seleziona(w._game_list.moduli()["S_Golf_wiz"])
    _attendi()
    w.findChild(_SpinSeme).setValue(1)
    w._on_avvia()
    _attendi(lambda: w._runner.isFinished(), 60)
    _attendi()
    _salva(w, "finestra_principale", codice)
    w._output._tabs.setCurrentIndex(2)
    _attendi()
    _salva(w, "frequenze", codice)
    w._avvia_notevole("quasi vinta")
    _attendi(lambda: w._runner.isFinished(), 30)
    _attendi()
    w._output._btn_allarga.setChecked(True)
    if w._output._snap_timer.isActive():
        w._output._snap_toggle_auto()
    w._output._snap_vai(16)
    _attendi()
    _salva(w, "partita", codice)


def _curve(codice: str):
    """La distribuzione delle carte rimaste a Otto, 100 000 partite dal seme 1: per la home page."""
    from PyQt6.QtCore import QPointF
    from ui.main_window import MainWindow
    from ui.output_panel import _IstogrammaWidget
    from ui.param_panel import _SpinSeme
    w = MainWindow()
    w.resize(1280, 780)
    w.show()
    w._game_list.seleziona(w._game_list.moduli()["D_Otto_wiz"])
    _attendi()
    w.findChild(_SpinSeme).setValue(1)
    for chiave, campo, _ in w._params._param_widgets:
        if chiave == "n_partite":
            campo.setValue(100_000)
    w._on_avvia()
    _attendi(lambda: w._runner.isFinished(), 170)
    _attendi()
    w._output._tabs.setCurrentIndex(2)
    _attendi()
    w._output._btn_allarga.setChecked(True)
    _attendi()
    # il riquadro delle equazioni a sinistra, dove non ci sono barre
    for grafico in w.findChildren(_IstogrammaWidget):
        grafico._riq_spost = QPointF(-530, 0)
        grafico.update()
    _attendi()
    _salva(w, "curve", codice)


def _partita_a_mano(codice: str):
    import random
    from core import giochi_installati
    from ui.gioca_partita import FinestraGioca
    random.seed(3)
    w = FinestraGioca(giochi_installati.modulo("S_Klondike_wiz"))
    w.resize(1180, 789)
    w.show()
    _attendi(secondi=6)                 # le carte volano al loro posto
    _salva(w, "partita_a_mano", codice)


def _wizard(codice: str):
    from core import giochi_installati
    from ui.wizard_scaffold import FinestraScaffoldGioco
    w = FinestraScaffoldGioco()
    w.resize(1700, 940)
    w.show()
    w.carica_da_gioco(giochi_installati.modulo("S_Klondike_wiz"))
    w._tabs_passi.setCurrentIndex(3)
    w._tabs_anteprima.setCurrentWidget(w._designer)
    _attendi()
    _salva(w, "wizard", codice)


def _crazy_quilt(codice: str):
    """Il tavolo di Crazy Quilt, per la home page del sito: un gioco costruito con il wizard."""
    from core import giochi_installati
    from ui import schermata_gioco
    _salva(schermata_gioco.fotografa(giochi_installati.modulo("S_Crazy_Quilt_wiz")), "crazy_quilt", codice)


def _confronto_motori(codice: str):
    """Golf, 200 mazzi dal seme 1000, profondità 1: GIO, BTR e MCA."""
    from PyQt6.QtCore import Qt
    from core import giochi_installati
    from ui.finestra_confronto_bt import FinestraConfrontoBT
    golf = giochi_installati.modulo("S_Golf_wiz")
    w = FinestraConfrontoBT({"S_Golf_wiz": golf}, golf)
    w.resize(1250, 720)
    w.show()
    for i in range(w._lista.count()):
        voce = w._lista.item(i)
        voce.setCheckState(Qt.CheckState.Checked if voce.text()[:3] in ("GIO", "BTR", "MCA") else Qt.CheckState.Unchecked)
    w._sp_partite.setValue(200)
    w._sp_seme.setValue(1000)
    w._sp_da.setValue(1)
    w._sp_a.setValue(1)
    w.avvia()
    _attendi(lambda: w._lavoro.isFinished(), 170)
    _attendi()
    _salva(w, "confronto_motori", codice)


def _database_partite(codice: str):
    """Un piano di sei giochi: 100 partite, motore standard, look-ahead 1, seme 1."""
    from core import giochi_installati, percorsi, piano_analisi
    from core.lingua import tr
    from ui.finestra_db_partite import FinestraDbPartite
    etichetta = "Prova di sei giochi" if codice == "it" else "Test of six games"
    for nome in _PIANO:
        gioco = giochi_installati.modulo(nome)
        piano_analisi.analizza_gioco(gioco, piano_analisi.parametri_gioco(gioco, 100, "gioco", 1), etichetta, seme=1)
    w = FinestraDbPartite()
    w.resize(1180, 800)
    w.show()
    w.scegli_piano(etichetta)
    _attendi()
    colonna = next(c for c in range(w._giochi.columnCount())
                   if w._giochi.horizontalHeaderItem(c).text() == tr("% vinte"))
    w._ordina_colonna(colonna)
    if float(w._giochi.item(0, colonna).text()) < float(w._giochi.item(len(_PIANO) - 1, colonna).text()):
        w._ordina_colonna(colonna)      # era crescente
    w._giochi.selectRow(0)
    w._schede.setCurrentIndex(2)
    _attendi()
    # al posto della cartella temporanea, quella di chi ha installato l'applicazione
    w._totali.setText(w._totali.text().replace(os.path.dirname(percorsi.cartella("partite")),
                                               "~/.local/share/AnalizzatoreSolitari"))
    _salva(w, "database_partite", codice)


_SCHERMATE = {"finestra_principale": _finestra_principale, "partita_a_mano": _partita_a_mano, "wizard": _wizard,
              "crazy_quilt": _crazy_quilt, "curve": _curve,
              "confronto_motori": _confronto_motori, "database_partite": _database_partite}


def _una(nome: str, codice: str):
    sys.path.insert(0, ROOT)
    from PyQt6.QtCore import QLocale
    from PyQt6.QtWidgets import QApplication
    from core import impostazioni, percorsi
    with open(percorsi.file_dati("tema.json"), "w", encoding="utf-8") as f:
        f.write('{"tema": "Scuro", "colori": {}}')
    from ui import palette
    impostazioni.imposta("lingua", codice)
    app = QApplication(sys.argv[:1])
    QLocale.setDefault(QLocale(codice))
    palette.applica(app)
    _SCHERMATE[nome](codice)
    sys.stdout.flush()
    os._exit(0)                 # i dati sono temporanei: niente domande alla chiusura


def main():
    argomenti = sys.argv[1:]
    if argomenti[:1] == ["--una"]:
        _una(*argomenti[1:])
    codice, nomi = (argomenti or ["en"])[0], argomenti[1:] or list(_SCHERMATE)
    with tempfile.TemporaryDirectory() as dati:
        lavori = []
        for nome in nomi:           # una finestra per processo, insieme
            sua = os.path.join(dati, nome)
            os.makedirs(sua)
            lavori.append((nome, subprocess.Popen(
                [sys.executable, "-m", "tools.schermate", "--una", nome, codice], cwd=ROOT,
                env={**os.environ, "SOLITARI_DATI": sua, "QT_QPA_PLATFORM": "offscreen"})))
        falliti = [nome for nome, p in lavori if p.wait()]
    if falliti:
        sys.exit("Non riuscite: " + ", ".join(falliti))


if __name__ == "__main__":
    main()
