"""
ui/palette.py
=============
Temi e colori dell'applicazione (analizzatore, wizard, designer, finestre).

Un tema è un insieme di colori con un nome («Scuro», «Chiaro», …, vedi
``TEMI``); ogni colore si può poi cambiare uno per uno. La scelta si fa dal
menu Opzioni → Tema e colori… (``ui/finestra_tema.py``) e sta in ``tema.json``
nella radice del progetto (impostazione personale, come ``percorsi.json``)::

    {"tema": "Chiaro", "colori": {"ACCENT": "#7c3aed"}}

All'import questo modulo legge la scelta e definisce i nomi dei colori
(``BG``, ``TEXT``, ``ACCENT``, …) che gli altri moduli importano con
``from ui.palette import …``: per questo un cambio di tema vale del tutto solo
al riavvio. Il foglio di stile generale (``foglio_di_stile``), la QPalette e
le icone di spunte e frecce si applicano invece subito (``applica``).

Nei fogli di stile non si scrive ``f"{ACCENT}44"`` per un colore
semitrasparente: Qt legge 8 cifre come #AARRGGBB, non #RRGGBBAA. Si usa
``trasparente(ACCENT, 0.27)``.
"""
import json
import os
import tempfile

from core.lingua import testi, tr
from core.percorsi import file_dati

FILE_TEMA = file_dati("tema.json")

#: tema usato quando tema.json manca o nomina un tema che non c'è
TEMA_PREDEFINITO = "Scuro"

# ── Colori modificabili: nome → (etichetta, a cosa serve) ─────────────
COLORI = testi({
    "BG":          ("Sfondo", "Sfondo delle finestre e delle aree di testo"),
    "PANEL":       ("Pannelli", "Elenco dei giochi, tabelle, schede non scelte"),
    "PANEL2":      ("Campi", "Campi da compilare, caselle, intestazioni, pulsanti"),
    "BORDER":      ("Bordi", "Cornici, righe di separazione, bordi dei campi"),
    "TEXT":        ("Testo", "Testo normale"),
    "MUTED":       ("Testo secondario", "Etichette, note, testo disattivato"),
    "ACCENT":      ("Accento", "Pulsante principale, campo attivo, spunte, titoli"),
    "ACCENT_TEXT": ("Testo sull'accento", "Testo e spunte sopra il colore d'accento"),
    "ACCENT2":     ("Vittorie / conferme", "Vittorie nel log, intestazioni del wizard"),
    "WARN":        ("Errori", "Errori, sconfitte, pulsanti per togliere"),
    "AMBER":       ("Avvisi", "Avvisi e correzioni"),
    "SEL_BG":      ("Selezione", "Sfondo della voce scelta in elenchi e testi"),
    "SEL_FG":      ("Testo selezionato", "Testo della voce scelta"),
    "MENU_BG":     ("Barra dei menu", "Sfondo della barra dei menu e dei menu"),
    "MENU_TEXT":   ("Testo dei menu", "Testo della barra dei menu e dei menu"),
    "MENU_HOVER":  ("Menu sotto il mouse", "Voce di menu sotto il mouse"),
    "LOG_BG":      ("Sfondo del log", "Sfondo della scheda Log e dei report"),
    "TAG_TABLEAU": ("Tavolo nel log", "Stampe del tavolo nella scheda Log"),
    "CODE_STR":    ("Stringhe nel codice", "Stringhe nell'anteprima del codice del wizard"),
})

# ── Temi ──────────────────────────────────────────────────────────────
TEMI = {
    # Scuro con bordi, campi e testo secondario ben distinti dallo sfondo
    "Scuro": {
        "BG": "#1b1e26", "PANEL": "#222632", "PANEL2": "#2b303d", "BORDER": "#4a5163",
        "TEXT": "#e6e9f2", "MUTED": "#a0a7b9", "ACCENT": "#4a8af4", "ACCENT_TEXT": "#ffffff",
        "ACCENT2": "#3ddc97", "WARN": "#ff7676", "AMBER": "#f5b335",
        "SEL_BG": "#34508a", "SEL_FG": "#ffffff",
        "MENU_BG": "#2b303d", "MENU_TEXT": "#e6e9f2", "MENU_HOVER": "#3d4456",
        "LOG_BG": "#15171d", "TAG_TABLEAU": "#b0c4f8", "CODE_STR": "#e2a27e",
    },
    # Chiaro, testo scuro su fondo bianco-grigio
    "Chiaro": {
        "BG": "#f3f4f7", "PANEL": "#ffffff", "PANEL2": "#ffffff", "BORDER": "#a9b0bf",
        "TEXT": "#1c2130", "MUTED": "#566075", "ACCENT": "#2563eb", "ACCENT_TEXT": "#ffffff",
        "ACCENT2": "#0b8a55", "WARN": "#c62828", "AMBER": "#a65f00",
        "SEL_BG": "#cfe0ff", "SEL_FG": "#0b1530",
        "MENU_BG": "#e2e5ec", "MENU_TEXT": "#1c2130", "MENU_HOVER": "#c9cfdb",
        "LOG_BG": "#ffffff", "TAG_TABLEAU": "#1f4fa3", "CODE_STR": "#a3411c",
    },
    # Grigio medio, meno stancante del nero per molte ore
    "Grafite": {
        "BG": "#2d3038", "PANEL": "#353943", "PANEL2": "#3e434f", "BORDER": "#5f6677",
        "TEXT": "#eceef4", "MUTED": "#b3b9c8", "ACCENT": "#7aa7ff", "ACCENT_TEXT": "#10182a",
        "ACCENT2": "#5fe0a8", "WARN": "#ff8a8a", "AMBER": "#ffc457",
        "SEL_BG": "#4a6aa8", "SEL_FG": "#ffffff",
        "MENU_BG": "#3a3e49", "MENU_TEXT": "#eceef4", "MENU_HOVER": "#4b505d",
        "LOG_BG": "#262930", "TAG_TABLEAU": "#bcd0ff", "CODE_STR": "#f0b48f",
    },
    # Nero e bianco con bordi chiari, per chi vede poco i contrasti
    "Alto contrasto": {
        "BG": "#000000", "PANEL": "#0a0a0a", "PANEL2": "#161616", "BORDER": "#c8c8c8",
        "TEXT": "#ffffff", "MUTED": "#d6d6d6", "ACCENT": "#4da3ff", "ACCENT_TEXT": "#000000",
        "ACCENT2": "#4dff9a", "WARN": "#ff6b6b", "AMBER": "#ffd24d",
        "SEL_BG": "#ffd24d", "SEL_FG": "#000000",
        "MENU_BG": "#000000", "MENU_TEXT": "#ffffff", "MENU_HOVER": "#333333",
        "LOG_BG": "#000000", "TAG_TABLEAU": "#9cc4ff", "CODE_STR": "#ffb38a",
    },
    # I colori di prima (nero e grigio scuro)
    "Scuro originale": {
        "BG": "#0e1015", "PANEL": "#16181f", "PANEL2": "#1c1f2b", "BORDER": "#252836",
        "TEXT": "#dde1ed", "MUTED": "#5a6072", "ACCENT": "#4f8ef7", "ACCENT_TEXT": "#ffffff",
        "ACCENT2": "#2ecc8f", "WARN": "#e05c5c", "AMBER": "#f0a500",
        "SEL_BG": "#2a3a5e", "SEL_FG": "#ffffff",
        "MENU_BG": "#374151", "MENU_TEXT": "#d1d5db", "MENU_HOVER": "#4b5563",
        "LOG_BG": "#0c0e12", "TAG_TABLEAU": "#b0c4f8", "CODE_STR": "#ce9178",
    },
}

#: i nomi dei temi: restano in italiano in tema.json, si traducono quando si mostrano
NOMI_TEMI = testi(("Scuro", "Chiaro", "Grafite", "Alto contrasto", "Scuro originale"))

# ── Font ──────────────────────────────────────────────────────────────
FONT_MONO  = "JetBrains Mono, Fira Mono, Consolas, monospace"
FONT_UI    = "Segoe UI, Ubuntu, sans-serif"


# ── Funzioni sui colori ───────────────────────────────────────────────
def _rgb(colore: str) -> tuple[int, int, int]:
    c = colore.lstrip("#")
    if len(c) == 3:
        c = "".join(x * 2 for x in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _hex(r: float, g: float, b: float) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in (r, g, b))


def trasparente(colore: str, alfa: float) -> str:
    """Colore semitrasparente per i fogli di stile Qt (alfa da 0 a 1)."""
    r, g, b = _rgb(colore)
    return f"rgba({r}, {g}, {b}, {round(alfa * 255)})"


def mescola(colore: str, altro: str, quota: float) -> str:
    """Colore a metà strada: quota 0 = colore, 1 = altro."""
    a, b = _rgb(colore), _rgb(altro)
    return _hex(*(x + (y - x) * quota for x, y in zip(a, b)))


def luminanza(colore: str) -> float:
    """Luminanza relativa (WCAG), da 0 (nero) a 1 (bianco)."""
    def canale(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(colore)
    return 0.2126 * canale(r) + 0.7152 * canale(g) + 0.0722 * canale(b)


def contrasto(a: str, b: str) -> float:
    """Rapporto di contrasto WCAG fra due colori (1–21; il testo vuole almeno 4.5)."""
    la, lb = sorted((luminanza(a), luminanza(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


#: controlli di leggibilità: (colore del testo, colore di sfondo, minimo, descrizione)
CONTROLLI = testi((
    ("TEXT", "BG", 4.5, "testo sullo sfondo"),
    ("TEXT", "PANEL2", 4.5, "testo nei campi"),
    ("MUTED", "BG", 3.0, "testo secondario sullo sfondo"),
    ("MUTED", "PANEL2", 3.0, "testo secondario nei campi"),
    ("ACCENT_TEXT", "ACCENT", 3.0, "testo sull'accento"),
    ("SEL_FG", "SEL_BG", 4.5, "testo selezionato"),
    ("MENU_TEXT", "MENU_BG", 4.5, "testo dei menu"),
    ("BORDER", "BG", 1.8, "bordi sullo sfondo"),
    ("BORDER", "PANEL2", 1.5, "bordi dei campi"),
    ("ACCENT", "BG", 3.0, "accento sullo sfondo"),
))


def avvisi_contrasto(colori: dict) -> list[str]:
    """Coppie di colori che si distinguono poco (rapporto WCAG sotto il minimo)."""
    avvisi = []
    for testo, sfondo, minimo, descr in CONTROLLI:
        r = contrasto(colori[testo], colori[sfondo])
        if r < minimo:
            avvisi.append(tr("{controllo}: contrasto {rapporto} (meglio almeno {minimo}) — {testo} su {sfondo}",
                             controllo=tr(descr), rapporto=f"{r:.1f}", minimo=f"{minimo:g}",
                             testo=tr(COLORI[testo][0]), sfondo=tr(COLORI[sfondo][0])))
    return avvisi


def e_chiaro(colori: dict | None = None) -> bool:
    """Vero se il tema ha lo sfondo chiaro."""
    return luminanza((colori or _attivi)["BG"]) > 0.4


def valido(colore) -> bool:
    """Vero per un colore #rgb o #rrggbb."""
    if not isinstance(colore, str) or not colore.startswith("#") or len(colore) not in (4, 7):
        return False
    try:
        int(colore[1:], 16)
    except ValueError:
        return False
    return True


# ── Scelta salvata ────────────────────────────────────────────────────
def leggi_scelta() -> tuple[str, dict]:
    """(nome del tema, colori cambiati a mano) da tema.json."""
    try:
        with open(FILE_TEMA, encoding="utf-8") as f:
            dati = json.load(f)
    except (OSError, ValueError):
        dati = {}
    if not isinstance(dati, dict):
        dati = {}
    tema = dati.get("tema") if dati.get("tema") in TEMI else TEMA_PREDEFINITO
    colori = dati.get("colori") if isinstance(dati.get("colori"), dict) else {}
    return tema, {k: v for k, v in colori.items() if k in COLORI and valido(v)}


def salva_scelta(tema: str, sovrascritti: dict):
    """Scrive tema.json."""
    with open(FILE_TEMA, "w", encoding="utf-8") as f:
        json.dump({"tema": tema, "colori": sovrascritti}, f, ensure_ascii=False, indent=2)
        f.write("\n")


def colori_tema(tema: str, sovrascritti: dict | None = None) -> dict:
    """Tutti i colori del tema, con quelli cambiati a mano al loro posto."""
    colori = dict(TEMI.get(tema, TEMI[TEMA_PREDEFINITO]))
    colori.update(sovrascritti or {})
    return colori


# ── Icone (spunte e frecce) nei colori del tema ───────────────────────
_CARTELLA_ICONE = None


def _icone(c: dict) -> dict:
    """Scrive in una cartella temporanea le icone SVG usate dal foglio di stile."""
    global _CARTELLA_ICONE
    if _CARTELLA_ICONE is None:
        _CARTELLA_ICONE = tempfile.mkdtemp(prefix="solitari_tema_")
    disegni = {
        "spunta": f'<path d="M3.5 8.5 L6.8 11.6 L12.5 4.8" fill="none" stroke="{c["ACCENT_TEXT"]}" '
                  'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
        "giu": f'<path d="M4 6 L8 10 L12 6" fill="none" stroke="{c["TEXT"]}" stroke-width="1.8" '
               'stroke-linecap="round" stroke-linejoin="round"/>',
        "su": f'<path d="M4 10 L8 6 L12 10" fill="none" stroke="{c["TEXT"]}" stroke-width="1.8" '
              'stroke-linecap="round" stroke-linejoin="round"/>',
        "punto": f'<circle cx="8" cy="8" r="3.5" fill="{c["ACCENT_TEXT"]}"/>',
    }
    # maniglia del divisore: una pastiglia con tre puntini
    disegni["maniglia"] = (f'<rect x="0.5" y="0.5" width="39" height="10" rx="5" fill="{c["PANEL2"]}" '
                           f'stroke="{c["BORDER"]}"/>'
                           + "".join(f'<circle cx="{x}" cy="5.5" r="1.5" fill="{c["MUTED"]}"/>'
                                     for x in (14, 20, 26)))
    misure = {"maniglia": (40, 11)}     # larghezza e altezza; le altre sono 16×16
    percorsi = {}
    for nome, corpo in disegni.items():
        w, h = misure.get(nome, (16, 16))
        # nome diverso per ogni colore: Qt tiene in cache le immagini per percorso
        firma = abs(hash(corpo)) % 10 ** 8
        percorso = os.path.join(_CARTELLA_ICONE, f"{nome}_{firma}.svg")
        if not os.path.exists(percorso):
            with open(percorso, "w", encoding="utf-8") as f:
                f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
                        f'viewBox="0 0 {w} {h}">{corpo}</svg>')
        percorsi[nome] = percorso.replace(os.sep, "/")
    return percorsi


# ── Foglio di stile ───────────────────────────────────────────────────
def foglio_di_stile(c: dict) -> str:
    """Foglio di stile Qt dell'applicazione per i colori c."""
    ic = _icone(c)
    acc_hover = mescola(c["ACCENT"], "#ffffff", 0.18)
    acc_premuto = mescola(c["ACCENT"], "#000000", 0.15)
    hover = mescola(c["PANEL2"], c["TEXT"], 0.08)
    scrollbar = mescola(c["BORDER"], c["BG"], 0.15)
    return f"""
QWidget {{
    background-color: {c["BG"]};
    color: {c["TEXT"]};
    font-family: {FONT_UI};
    font-size: 13px;
}}
QWidget:disabled {{
    color: {c["MUTED"]};
}}
QToolTip {{
    background-color: {c["PANEL2"]};
    color: {c["TEXT"]};
    border: 1px solid {c["BORDER"]};
    padding: 4px 6px;
}}

/* Barra dei menu e menu */
QMenuBar {{
    background-color: {c["MENU_BG"]};
    color: {c["MENU_TEXT"]};
    border-bottom: 1px solid {c["BORDER"]};
}}
QMenuBar::item {{
    background-color: transparent;
    padding: 5px 10px;
}}
QMenuBar::item:selected {{
    background-color: {c["MENU_HOVER"]};
    border-radius: 4px;
}}
QMenu {{
    background-color: {c["MENU_BG"]};
    color: {c["MENU_TEXT"]};
    border: 1px solid {c["BORDER"]};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 24px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {c["MENU_HOVER"]};
}}
QMenu::item:disabled {{
    color: {c["MUTED"]};
}}
QMenu::separator {{
    height: 1px;
    background: {c["BORDER"]};
    margin: 4px 8px;
}}

QSplitter::handle {{
    background-color: {c["BORDER"]};
    width: 1px;
    height: 1px;
}}
/* Database Partite: linea sottile con maniglia fra i giochi (sopra) e i loro record (sotto) */
QSplitter#divisore_db::handle:vertical {{
    height: 11px;
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {c["BG"]}, stop:0.454 {c["BG"]}, stop:0.455 {c["BORDER"]},
        stop:0.545 {c["BORDER"]}, stop:0.546 {c["BG"]}, stop:1 {c["BG"]});
    image: url({ic["maniglia"]});
}}

/* Elenchi */
QListWidget, QListView, QTreeWidget, QTreeView {{
    background-color: {c["PANEL"]};
    border: 1px solid {c["BORDER"]};
    border-radius: 4px;
    outline: none;
    padding: 2px 0;
}}
QListWidget::item, QTreeWidget::item {{
    padding: 4px 8px;
}}
QListWidget::item:selected, QTreeWidget::item:selected {{
    background-color: {c["SEL_BG"]};
    color: {c["SEL_FG"]};
}}
QListWidget::item:hover:!selected, QTreeWidget::item:hover:!selected {{
    background-color: {hover};
}}
/* Elenco dei giochi a sinistra: senza cornice, con la barra d'accento */
QListWidget#lista_giochi {{
    border: none;
    border-radius: 0;
    padding: 4px 0;
}}
QListWidget#lista_giochi::item {{
    padding: 9px 16px;
    border-left: 3px solid transparent;
}}
QListWidget#lista_giochi::item:selected {{
    border-left: 3px solid {c["ACCENT"]};
}}

QLabel {{
    background-color: transparent;
}}
QLabel#section {{
    color: {c["MUTED"]};
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 1.5px;
    padding: 8px 16px 6px 16px;
    border-bottom: 1px solid {c["BORDER"]};
}}
QWidget#testata_lista {{
    border-bottom: 1px solid {c["BORDER"]};
}}
QWidget#testata_lista QLabel#section {{
    border: none;
    padding-right: 6px;
}}
QLabel#game_title {{
    color: {c["ACCENT"]};
    font-size: 15px;
    font-weight: bold;
    padding: 12px 0 6px 0;
}}
QTextEdit, QPlainTextEdit, QTextBrowser {{
    background-color: {c["BG"]};
    border: none;
    selection-background-color: {c["SEL_BG"]};
    selection-color: {c["SEL_FG"]};
}}
QTextEdit {{
    font-family: {FONT_MONO};
    font-size: 12px;
}}

/* Schede */
QTabWidget::pane {{
    border: 1px solid {c["BORDER"]};
    border-radius: 4px;
    top: -1px;
}}
QTabBar::tab {{
    background-color: {c["PANEL"]};
    color: {c["MUTED"]};
    border: 1px solid {c["BORDER"]};
    border-bottom: none;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    padding: 5px 12px;
    margin-right: 2px;
}}
QTabBar::tab:selected {{
    background-color: {c["BG"]};
    color: {c["TEXT"]};
    border-top: 2px solid {c["ACCENT"]};
}}
QTabBar::tab:hover:!selected {{
    color: {c["TEXT"]};
}}

/* Riquadri */
QGroupBox {{
    border: 1px solid {c["BORDER"]};
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 6px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {c["ACCENT"]};
    font-weight: bold;
}}
QFrame[frameShape="4"], QFrame[frameShape="5"] {{
    color: {c["BORDER"]};
}}

/* Barre di scorrimento */
QScrollBar:vertical {{
    background: {c["PANEL"]};
    width: 10px;
    border: none;
}}
QScrollBar::handle:vertical {{
    background: {scrollbar};
    border-radius: 4px;
    min-height: 24px;
    margin: 1px;
}}
QScrollBar::handle:vertical:hover {{
    background: {c["MUTED"]};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: {c["PANEL"]};
    height: 10px;
    border: none;
}}
QScrollBar::handle:horizontal {{
    background: {scrollbar};
    border-radius: 4px;
    min-width: 24px;
    margin: 1px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {c["MUTED"]};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: none;
}}

/* Campi */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {c["PANEL2"]};
    border: 1px solid {c["BORDER"]};
    border-radius: 5px;
    padding: 3px 6px;
    color: {c["TEXT"]};
    selection-background-color: {c["SEL_BG"]};
    selection-color: {c["SEL_FG"]};
}}
QSpinBox, QComboBox {{
    min-width: 60px;
}}
/* elenco a scorrimento: quello «a menu» di Qt ignora il numero massimo di voci
   visibili e, se è lungo, esce dallo schermo */
QComboBox {{
    combobox-popup: 0;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{
    border-color: {c["ACCENT"]};
}}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{
    color: {c["MUTED"]};
    background-color: {c["PANEL"]};
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox::down-arrow {{
    image: url({ic["giu"]});
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background-color: {c["PANEL2"]};
    color: {c["TEXT"]};
    border: 1px solid {c["BORDER"]};
    selection-background-color: {c["SEL_BG"]};
    selection-color: {c["SEL_FG"]};
    outline: none;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    border: none;
    width: 16px;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url({ic["su"]});
    width: 10px;
    height: 10px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url({ic["giu"]});
    width: 10px;
    height: 10px;
}}

/* Caselle di spunta e scelte */
QCheckBox, QRadioButton {{
    spacing: 8px;
    background-color: transparent;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {c["MUTED"]};
    background: {c["PANEL2"]};
}}
QCheckBox::indicator {{
    border-radius: 4px;
}}
QRadioButton::indicator {{
    border-radius: 9px;
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {c["ACCENT"]};
}}
QCheckBox::indicator:checked {{
    background: {c["ACCENT"]};
    border-color: {c["ACCENT"]};
    image: url({ic["spunta"]});
}}
QRadioButton::indicator:checked {{
    background: {c["ACCENT"]};
    border-color: {c["ACCENT"]};
    image: url({ic["punto"]});
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    border-color: {c["BORDER"]};
    background: {c["PANEL"]};
}}

/* Pulsanti */
QPushButton, QToolButton {{
    background-color: {c["PANEL2"]};
    color: {c["TEXT"]};
    border: 1px solid {c["BORDER"]};
    border-radius: 5px;
    padding: 4px 12px;
}}
QToolButton {{
    padding: 3px 6px;
}}
QPushButton:hover, QToolButton:hover {{
    border-color: {c["ACCENT"]};
    background-color: {hover};
}}
QPushButton:pressed, QToolButton:pressed, QToolButton:checked {{
    background-color: {c["SEL_BG"]};
    color: {c["SEL_FG"]};
}}
QPushButton:default {{
    border-color: {c["ACCENT"]};
}}
QPushButton:disabled, QToolButton:disabled {{
    color: {c["MUTED"]};
    border-color: {c["BORDER"]};
    background-color: {c["PANEL"]};
}}

QProgressBar {{
    background-color: {c["PANEL2"]};
    border: none;
    border-radius: 4px;
    height: 6px;
    text-align: center;
}}
QProgressBar::chunk {{
    background-color: {c["ACCENT"]};
    border-radius: 4px;
}}
QPushButton#avvia {{
    background-color: {c["ACCENT"]};
    color: {c["ACCENT_TEXT"]};
    border: none;
    border-radius: 8px;
    padding: 9px 28px;
    font-weight: bold;
    font-size: 13px;
}}
QPushButton#avvia:hover {{
    background-color: {acc_hover};
}}
QPushButton#avvia:pressed {{
    background-color: {acc_premuto};
}}
QPushButton#avvia:disabled {{
    background-color: {c["BORDER"]};
    color: {c["MUTED"]};
}}
QPushButton#secondary {{
    background-color: transparent;
    color: {c["MUTED"]};
    border: 1px solid {c["BORDER"]};
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 11px;
}}
QPushButton#secondary:hover {{
    color: {c["TEXT"]};
    border-color: {c["ACCENT"]};
}}

/* Tabelle */
QTableWidget, QTableView {{
    background-color: {c["PANEL"]};
    border: 1px solid {c["BORDER"]};
    gridline-color: {c["BORDER"]};
    outline: none;
}}
QTableWidget::item {{
    padding: 6px 10px;
}}
QTableWidget::item:selected {{
    background-color: {c["SEL_BG"]};
    color: {c["SEL_FG"]};
}}
QHeaderView::section {{
    background-color: {c["PANEL2"]};
    color: {c["MUTED"]};
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 1px;
    padding: 6px 10px;
    border: none;
    border-bottom: 1px solid {c["BORDER"]};
    border-right: 1px solid {c["BORDER"]};
}}
QTableCornerButton::section {{
    background-color: {c["PANEL2"]};
    border: none;
}}
QFrame#divider {{
    background-color: {c["BORDER"]};
    max-height: 1px;
    min-height: 1px;
}}
"""


def palette_qt(c: dict):
    """QPalette coi colori c (per le parti che non seguono il foglio di stile)."""
    from PyQt6.QtGui import QColor, QPalette
    p = QPalette()
    R = QPalette.ColorRole
    for ruolo, chiave in ((R.Window, "BG"), (R.WindowText, "TEXT"), (R.Base, "PANEL2"),
                          (R.AlternateBase, "PANEL"), (R.Text, "TEXT"), (R.Button, "PANEL2"),
                          (R.ButtonText, "TEXT"), (R.Highlight, "SEL_BG"),
                          (R.HighlightedText, "SEL_FG"), (R.ToolTipBase, "PANEL2"),
                          (R.ToolTipText, "TEXT"), (R.PlaceholderText, "MUTED"),
                          (R.Link, "ACCENT"), (R.Mid, "BORDER"), (R.Midlight, "BORDER"),
                          (R.Dark, "BORDER"), (R.Light, "PANEL2"), (R.Shadow, "BG")):
        p.setColor(ruolo, QColor(c[chiave]))
    for ruolo in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, ruolo, QColor(c["MUTED"]))
    return p


def applica(app, colori: dict | None = None):
    """Applica all'app stile Fusion, QPalette e foglio di stile dei colori dati
    (senza colori: quelli scelti in tema.json)."""
    c = colori or _attivi
    app.setStyle("Fusion")
    app.setPalette(palette_qt(c))
    app.setStyleSheet(foglio_di_stile(c))


# ── Colori attivi (letti all'import) ──────────────────────────────────
TEMA, SOVRASCRITTI = leggi_scelta()
_attivi = colori_tema(TEMA, SOVRASCRITTI)

BG          = _attivi["BG"]
PANEL       = _attivi["PANEL"]
PANEL2      = _attivi["PANEL2"]
BORDER      = _attivi["BORDER"]
TEXT        = _attivi["TEXT"]
MUTED       = _attivi["MUTED"]
ACCENT      = _attivi["ACCENT"]
ACCENT_TEXT = _attivi["ACCENT_TEXT"]
ACCENT2     = _attivi["ACCENT2"]
WARN        = _attivi["WARN"]
AMBER       = _attivi["AMBER"]
SEL_BG      = _attivi["SEL_BG"]
SEL_FG      = _attivi["SEL_FG"]
MENU_BG     = _attivi["MENU_BG"]
MENU_TEXT   = _attivi["MENU_TEXT"]
MENU_HOVER  = _attivi["MENU_HOVER"]
LOG_BG      = _attivi["LOG_BG"]
TAG_TABLEAU = _attivi["TAG_TABLEAU"]
CODE_STR    = _attivi["CODE_STR"]
CHIARO      = e_chiaro(_attivi)

# ── Tag di testo per QTextEdit ────────────────────────────────────────
# Usati come chiave nel pannello output: tag → colore HTML
TAG_COLORS = {
    "":        TEXT,
    "win":     ACCENT2,
    "head":    ACCENT,
    "muted":   MUTED,
    "sep":     BORDER,
    "warn":    WARN,
    "amber":   AMBER,
    "tableau": TAG_TABLEAU,
}


def stile_pannello(oggetto: str, sfondo: str, bordo: str = "") -> str:
    """Foglio di stile per un pannello (widget con objectName ``oggetto``) e
    tutto ciò che contiene: sfondo ``sfondo`` per tutti, campi da compilare
    staccati dallo sfondo e un bordo solo sul pannello (``bordo`` come
    ``"border-left"``), non sui figli. Un foglio senza selettori, come
    ``"background: …; border-left: …"``, darebbe il bordo a ogni etichetta e
    campo del pannello."""
    campo = BG if sfondo != BG else PANEL2
    regole = (f"* {{ background-color: {sfondo}; }}"
              f" QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background-color: {campo}; }}"
              f" QLabel, QCheckBox, QRadioButton {{ background-color: transparent; }}")
    if bordo:
        regole += f" #{oggetto} {{ {bordo}: 1px solid {BORDER}; }}"
    return regole


def stylesheet() -> str:
    """Foglio di stile dei colori attivi."""
    return foglio_di_stile(_attivi)

#: colore di ogni tipo di widget del Designer; con un tema chiaro i pastelli, che si leggono poco,
#: si scuriscono (COLORI_WIDGET)
TINTE_WIDGET = {
    "pila":          "#5b9bd5",
    "tallone":       "#7c6af7",
    "pozzo":         "#5dcaa5",
    "riga":          "#e8a838",
    "colonna":       "#e05c5c",
    "griglia":       "#a07cc5",
    "circolare":     "#f38ba8",
    "cornice":       "#f9c97f",
    "flauto_di_pan": "#89dceb",
    "contatore":     "#94e2d5",
    "piramide":      "#f9c74f",
    "tripeaks":      "#fab387",
    "pulsante":      "#b4befe",
}
#: quanto nero si aggiunge alle tinte con un tema chiaro
SCURISCI_TINTE = 0.38
COLORI_WIDGET = ({k: mescola(v, "#000000", SCURISCI_TINTE) for k, v in TINTE_WIDGET.items()}
                 if CHIARO else TINTE_WIDGET)
