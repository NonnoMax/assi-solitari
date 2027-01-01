"""
ui/tooltip.py
=============

Box di spiegazione (tooltip) di dimensioni contenute: il testo lungo va a capo
dopo ``LARGHEZZA_MAX`` pixel invece di allargarsi su mezzo schermo.

Qt non permette di limitare la larghezza dei tooltip da stylesheet: si intercetta
la comparsa del box (un ``QLabel`` interno di Qt) e lo si ridimensiona. Vale per
tutti i tooltip dell'applicazione: menu, pulsanti, tabelle, liste.
"""
from PyQt6.QtCore import QObject, QEvent, QSize

#: larghezza massima del box, in pixel
LARGHEZZA_MAX = 380


class _FiltroTooltip(QObject):
    def eventFilter(self, oggetto, evento):
        if (evento.type() == QEvent.Type.Show
                and oggetto.metaObject().className() == "QTipLabel"):
            self._contieni(oggetto)
        return False

    @staticmethod
    def _contieni(box):
        if box.size().width() <= LARGHEZZA_MAX:
            return
        box.setWordWrap(True)
        box.setMaximumWidth(LARGHEZZA_MAX)
        altezza = box.heightForWidth(LARGHEZZA_MAX)
        if altezza < 0:
            altezza = box.sizeHint().height()
        box.resize(QSize(LARGHEZZA_MAX, altezza))


def installa(app):
    """Attiva il limite di larghezza dei tooltip per tutta l'applicazione."""
    app._filtro_tooltip = _FiltroTooltip(app)   # riferimento: evita che venga distrutto
    app.installEventFilter(app._filtro_tooltip)
