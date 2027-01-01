"""
core/elementi_designer.py
=========================
Gli elementi del Designer tavolo come dati, senza Qt: nome, tipo di widget, posizione, misure e
proprietà. La tela (``ui/tableau_designer.py``) li disegna e li sposta; il generatore
(``core/generatore_gioco.py``) ne ricava le zone e il disegno del tavolo.
"""

import math
from core.lingua import testi

# Misure minime di un elemento
MIN_W      = 40
MIN_H      = 40

_TIPO_LABEL = {
    "pila":          testi("Pila"),
    "tallone":       testi("Tallone"),
    "pozzo":         testi("Pozzo"),
    "riga":          testi("Riga"),
    "colonna":       testi("Colonna"),
    "griglia":       testi("Griglia"),
    "circolare":     testi("Circolare"),
    "cornice":       testi("Cornice"),
    "flauto_di_pan": testi("Flauto di Pan"),
    "contatore":     testi("Contatore"),
    "piramide":      testi("Piramide"),
    "tripeaks":      "TriPeaks",
    "pulsante":      testi("Pulsante"),
}

# Segno di ogni tipo nella palette
_TIPO_ICON = {
    "pila":          "♠",
    "tallone":       "▣",
    "pozzo":         "♦",
    "riga":          "═══",
    "colonna":       "║",
    "griglia":       "▦",
    "circolare":     "◎",
    "cornice":       "▭",
    "flauto_di_pan": "𝄞",
    "contatore":     "#",
    "piramide":      "△",
    "tripeaks":      "⛰",
    "pulsante":      "▶",
}

# Dimensioni default per tipo
_TIPO_SIZE = {
    "pila":          (64,  88),
    "tallone":       (64,  88),
    "pozzo":         (80, 108),
    "riga":          (220, 88),
    "colonna":       (64, 220),
    "griglia":       (220, 180),
    "circolare":     (200, 200),
    "cornice":       (420, 260),
    "flauto_di_pan": (260, 180),
    "contatore":     (96,  48),
    "piramide":      (190, 255),
    "tripeaks":      (400, 170),
    "pulsante":      (150, 46),
}

# Proprietà extra per tipo
_TIPO_PROPS = {
    "riga":          {"n": 5},
    "colonna":       {"n": 6},
    "griglia":       {"n_cols": 4, "n_rows": 3},
    "circolare":     {"n": 8},
    "cornice":       {"n": 16, "lati": "sinistra,alto,destra"},
    "flauto_di_pan": {"n": 5, "flip_h": 0, "flip_v": 0},
    "piramide":      {"n_righe": 4},
    "contatore":     {"conta": "a_mano"},      # che cosa conta: come «conta» della riga della zona
    "tripeaks":      {"n_picchi": 3, "n_righe": 4},
    # pulsante della partita a mano: «azione» è il nome della regola che fa
    # (Cavadenti: ridistribuisci); non è una zona, non ha carte
    "pulsante":      {"azione": ""},
}

#: elementi del Designer che non sono zone del gioco (niente carte, niente stato)
TIPI_NON_ZONA = ("pulsante",)

#: tipi di elemento che la tela conosce
TIPI_ELEMENTO = tuple(_TIPO_LABEL)


class Elemento:
    """Un widget del Designer: ``tipo``, ``nome``, ``label``, ``x``, ``y``, ``w``, ``h``, ``props``."""

    def to_dict(self) -> dict:
        return {
            "tipo":  self.tipo,
            "nome":  self.nome,
            "label": self.label,
            "x":     self.x,
            "y":     self.y,
            "w":     self.w,
            "h":     self.h,
            "props": self.props,
        }

    @classmethod
    def from_dict(cls, d: dict):
        item       = cls.__new__(cls)
        item.tipo  = d["tipo"]
        item.nome  = d["nome"]
        item.label = d.get("label", _TIPO_LABEL[item.tipo])
        item.x     = d["x"]
        item.y     = d["y"]
        item.w     = d["w"]
        item.h     = d["h"]
        item.props = d.get("props", {})
        return item


#: tipi di zona che hanno un widget con la loro forma: la misura non la cambia
_FORMA_PROPRIA = ("circolare", "cornice", "piramide", "tripeaks", "contatore", "flauto_di_pan")

#: tipi di zona formati da più pile (per loro conta "n")
_ZONE_MULTI = ("colonne", "righe", "griglia", "circolare", "cornice", "flauto_di_pan", "file_aperte")

#: tipo di zona → (tipo di widget con cui disegnarla, proprietà per n pile)
_WIDGET_DI_ZONA = {
    "pila":          ("pila", None),
    "pila_coperta":  ("tallone", None),
    "scarti":        ("pozzo", None),
    "slot_singolo":  ("pila", None),
    "basi_seme":     ("riga", "n"),
    "colonne":       ("riga", "n"),
    "righe":         ("colonna", "n"),
    "griglia":       ("griglia", None),
    "griglia_righe": ("griglia", None),
    "circolare":     ("circolare", "n"),
    "cornice":       ("cornice", "n"),
    "flauto_di_pan": ("flauto_di_pan", "n"),
    "contatore":     ("contatore", None),
    "file_aperte":   ("colonna", "n"),
    "carta_pensata": ("pila", None),
    "piramide":      ("piramide", None),
    "tripeaks":      ("tripeaks", None),
}


def elemento_da_zona(zona: dict, x: int, y: int, w: int | None = None,
                     h: int | None = None, forma: tuple | None = None) -> dict:
    """
    Elemento del canvas (formato di CanvasItem.to_dict) che rappresenta una
    zona di tableau_spec; il tipo di zona vero resta in props["tipo_zona"].

    `forma` = (colonne, righe) di carte come le disegna il gioco: il widget
    prende quella forma (8 posti su 2 righe → griglia 4×2, 13 carte in fila →
    riga da 13), così assomiglia al tavolo vero.
    """
    tipo_zona = zona.get("tipo", "pila")
    tipo, chiave_n = _WIDGET_DI_ZONA.get(tipo_zona, ("pila", None))
    props = dict(_TIPO_PROPS.get(tipo, {}))
    props["tipo_zona"] = tipo_zona
    n = 4 if tipo_zona == "basi_seme" else int(zona.get("n", 7) or 7)
    if chiave_n:
        props[chiave_n] = n
    if tipo_zona in _ZONE_MULTI:
        props["n"] = n
    if tipo_zona == "cornice" and zona.get("lati"):
        props["lati"] = zona["lati"]
    if zona.get("disposizione"):
        props["disposizione"] = zona["disposizione"]
    if tipo == "contatore":
        props["conta"] = zona.get("conta") or "a_mano"
    if not forma and tipo == "griglia" and int(zona.get("n", 0) or 0) > 0:
        # senza una forma dichiarata: una fila sola fino a 13 pile, poi quasi quadrata
        quante = int(zona["n"])
        colonne = quante if quante <= 13 else math.ceil(math.sqrt(quante))
        forma = (colonne, math.ceil(quante / colonne))
    if forma and tipo_zona not in _FORMA_PROPRIA:
        colonne, righe = (int(v or 1) for v in forma)
        if tipo_zona == "colonne" or (tipo_zona == "basi_seme" and colonne > 1):
            righe = 1   # pile a ventaglio: conta solo quante sono in fila
        base = {"tipo_zona": tipo_zona}
        if zona.get("disposizione"):
            base["disposizione"] = zona["disposizione"]
        if tipo_zona in _ZONE_MULTI:
            base["n"] = n
        if colonne > 1 and righe > 1:
            tipo, props = "griglia", {**base, "n_cols": colonne, "n_rows": righe}
        elif colonne > 1:
            tipo, props = "riga", {**base, "n": colonne}
        elif righe > 1:
            tipo, props = "colonna", {**base, "n": righe}
    dw, dh = _TIPO_SIZE[tipo]
    if w is None and chiave_n and tipo == "riga":
        dw = max(dw, n * 56)
    return {"tipo": tipo, "nome": zona.get("nome", tipo), "label": zona.get("etichetta") or
            zona.get("nome", tipo), "x": int(x), "y": int(y),
            "w": int(max(MIN_W, w if w else dw)), "h": int(max(MIN_H, h if h else dh)),
            "props": props}


def _zona_tipo(tipo_widget: str) -> str:
    """Mappa tipo-widget → tipo-zona tableau_spec."""
    _MAP = {
        "pila":          "pila",
        "tallone":       "pila_coperta",
        "pozzo":         "scarti",
        "riga":          "colonne",
        "colonna":       "righe",
        "griglia":       "griglia",
        "circolare":     "circolare",
        "cornice":       "cornice",
        "flauto_di_pan": "flauto_di_pan",
        "contatore":     "contatore",
        "piramide":      "piramide",
        "tripeaks":      "tripeaks",
    }
    return _MAP.get(tipo_widget, "pila")


def zone_degli_elementi(elementi) -> list[dict]:
    """
    Le zone disegnate, nel formato di tableau_spec["zone"]. Un elemento creato da una zona
    del gioco («Esporta in Wizard») ricorda il tipo di zona vero in props["tipo_zona"]
    (es. basi_seme, che non ha un widget).
    """
    zone = []
    for it in elementi:
        if it.tipo in TIPI_NON_ZONA:
            continue                        # i pulsanti non sono zone
        z = {"nome": it.nome,
             "tipo": it.props.get("tipo_zona") or _zona_tipo(it.tipo),
             "etichetta": it.label}
        if z["tipo"] in _ZONE_MULTI:
            z["n"] = int(it.props.get("n", 7))
        if z["tipo"] == "cornice":
            z["lati"] = it.props.get("lati", "sinistra,alto,destra")
        if it.props.get("disposizione"):
            z["disposizione"] = it.props["disposizione"]
        zone.append(z)
    return zone


def chiave_regola(nome) -> str:
    """Trattino e trattino basso nel nome di una regola si equivalgono."""
    return str(nome).strip().replace("-", "_")


def pile_del_widget(props: dict) -> int:
    """Quante pile ha la zona disegnata da un widget con quelle proprietà."""
    if "n" in props:                    # anche una griglia non piena: 13 pile su 4 colonne
        return int(props["n"])
    if "n_cols" in props:
        return int(props["n_cols"]) * int(props.get("n_rows", 1))
    return 7
