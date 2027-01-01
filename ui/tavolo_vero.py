"""
Il tavolo della partita a mano come sfondo del Designer tavolo.

La partita a mano non ingrandisce il disegno e basta: in altezza avvicina le
zone e ingrandisce le carte quanto possono. Qui si chiede a lei dove finisce
ogni zona, e il Designer disegna i riquadri in quei punti.
"""
from PyQt6.QtCore import QRectF, Qt

#: finestra della partita a mano alla sua dimensione iniziale
_FINESTRA = (1200, 780)


class TavoloVero:
    """Disegna il tavolo di una FinestraGioca (mai mostrata) con gli elementi dati."""

    def __init__(self, finestra):
        self.finestra = finestra
        finestra.resize(*_FINESTRA)
        # mostrata senza comparire: solo così il tavolo prende la misura che avrà in partita
        finestra.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        finestra.show()
        finestra.layout().activate()
        self.misura = finestra.tavolo.size()
        finestra.hide()

    def disegna(self, elementi: list[dict], misura=None) -> dict | None:
        """
        elementi: quelli del Designer (CanvasItem.to_dict). Restituisce
        {"immagine": QPixmap, "riquadri": {nome elemento: QRectF sul tavolo},
         "sx", "sy": unità del Designer per pixel del tavolo,
         "vuoti": nomi degli elementi che il tavolo non disegna,
         "origine": (x, y) del Designer che cade nel punto "cima" del tavolo}, o None.
        """
        f = self.finestra
        f.config["designer"] = elementi
        f.pulsanti_designer = [d for d in elementi if d.get("tipo") == "pulsante"
                               and d.get("props", {}).get("azione")]
        t = f.tavolo
        t.resize(misura or self.misura)
        t.effetti.effetti.clear()               # niente animazione della distribuzione
        t._trasformazione = None
        immagine = t.grab()
        vero = t.riquadri_designer(elementi, [(r, info["designer"]) for r, info in getattr(t, "_pulsanti", [])
                                              if info.get("designer")])
        if vero is None:            # il tavolo non dice nulla sui widget: resta lo schema
            return None
        return {**vero, "immagine": immagine,
                "riquadri": {n: QRectF(*r) for n, r in vero["riquadri"].items()}}
