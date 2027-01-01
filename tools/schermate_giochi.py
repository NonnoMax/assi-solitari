"""
tools/schermate_giochi.py
=========================
Fa gli screenshot (ui/schermata_gioco.py) dei giochi installati e li memorizza.

    .venv/bin/python -m tools.schermate_giochi                  # quelli che mancano
    .venv/bin/python -m tools.schermate_giochi --tutti          # li rifà tutti
    .venv/bin/python -m tools.schermate_giochi S_Golf_wiz …     # solo questi
"""
import os
import sys


def main(argomenti: list[str]) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from ui import palette, schermata_gioco
    from core import giochi_installati
    palette.applica(app)
    tutti = "--tutti" in argomenti
    nomi = [a for a in argomenti if not a.startswith("--")]
    fatti, errori = 0, []
    for nome in nomi or sorted(giochi_installati.elenco()):
        if not (nomi or tutti) and schermata_gioco.leggi(nome) is not None:
            continue
        try:
            schermata_gioco.crea(giochi_installati.carica(giochi_installati.percorso(nome)))
            fatti += 1
        except Exception as e:
            errori.append(f"{nome}: {type(e).__name__}: {e}")
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)     # chiude le finestre usate
    print(f"Screenshot fatti: {fatti}; non riusciti: {len(errori)}")
    print("\n".join(errori))
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
