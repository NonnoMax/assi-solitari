# tools/migra_giochi.py
"""
Analizzatore di compatibilità con GameEngine universale.

Per ogni gioco genera un file di testo in ./giochi_new/<NomeGioco>_migrazione.txt
con:
  - diagnosi classificata (bloccanti / patch / uniformità)
  - codice Python PRONTO da copiare per ogni patch
  - descrizione della sintassi TABLEAU_SPEC per la generazione del builder grafico
  - codice di disegna_tavolo() da aggiungere al file del gioco

Uso:
    python -m tools.migra_giochi                   # tutti i giochi
    python -m tools.migra_giochi giochi.S_Coppie   # singolo gioco
    python -m tools.migra_giochi --solo-report      # solo stampa, non scrive file
"""

import inspect
import ast
import os
import re
import sys
import textwrap
import pathlib


# =========================================================
# LETTURA FILE REALI (layout_manager + output_panel)
# =========================================================

def _trova_file(nome_relativo: str) -> pathlib.Path | None:
    """
    Cerca il file percorrendo i candidati comuni partendo dalla posizione
    di questo script. Restituisce il Path se trovato, None altrimenti.
    """
    base = pathlib.Path(__file__).resolve().parent.parent  # root progetto
    candidati = [
        base / nome_relativo,
        base / nome_relativo.replace('/', os.sep),
        pathlib.Path(nome_relativo),
    ]
    for p in candidati:
        if p.exists():
            return p
    return None


def _leggi_layout_manager() -> str:
    p = _trova_file('core/layout_manager.py')
    return p.read_text(encoding='utf-8') if p else ''


def _leggi_output_panel() -> str:
    p = _trova_file('ui/output_panel.py')
    return p.read_text(encoding='utf-8') if p else ''


# ── Cache: letti una sola volta per tutta la sessione ─────────────────────
_SRC_LAYOUT_MANAGER: str | None = None
_SRC_OUTPUT_PANEL:   str | None = None


def _src_lm() -> str:
    global _SRC_LAYOUT_MANAGER
    if _SRC_LAYOUT_MANAGER is None:
        _SRC_LAYOUT_MANAGER = _leggi_layout_manager()
    return _SRC_LAYOUT_MANAGER


def _src_op() -> str:
    global _SRC_OUTPUT_PANEL
    if _SRC_OUTPUT_PANEL is None:
        _SRC_OUTPUT_PANEL = _leggi_output_panel()
    return _SRC_OUTPUT_PANEL


# ── Informazioni derivate dai file reali ──────────────────────────────────

def _chiave_vuota_in_output_panel() -> str:
    """
    Legge output_panel.py e restituisce la chiave usata da _TavoloNodi
    per lo slot vuoto: 'vuota' o 'vuoto'.
    Default conservativo: 'vuota'.
    """
    m = re.search(r'nodo\.get\(["\'](\bvuot[ao]\b)["\']', _src_op())
    return m.group(1) if m else 'vuota'


def _ha_contatore_widget() -> bool:
    """True se output_panel.py definisce _ContatoreWidget."""
    return '_ContatoreWidget' in _src_op()


def _chiave_tipo_contatore() -> str:
    """
    Restituisce la stringa usata da _TavoloNodi per riconoscere i nodi
    contatore (es. 'contatore'). Default: 'contatore'.
    """
    m = re.search(
        r'nodo\.get\s*\(\s*["\']tipo["\'].*?==\s*["\'](\w+)["\']',
        _src_op()
    )
    return m.group(1) if m else 'contatore'


def _output_panel_gestisce_stock_waste() -> bool:
    """
    True se LayoutManager.build() in layout_manager.py elabora le zone
    'stock' e 'waste' (producendo nodi fantasma se emesse vuote).
    """
    return 'if "stock" in zones' in _src_lm() or 'if "waste" in zones' in _src_lm()


def _nome_tipo_da_nome_gioco(nome_breve: str) -> str:
    """
    Restituisce la chiave 'type' dello snapshot: il nome del file in minuscolo.
    """
    return nome_breve.lower()

# =========================================================
# CONTRATTO TARGET
# =========================================================

INIT_STANDARD    = {'semi', 'valori', 'mazzo_fisso'}
INIT_S_EXTRA     = {'lookahead'}
GIOCA_TARGET     = {'stop_check', 'callback_snapshot'}

def _scopri_giochi() -> list[str]:
    """I giochi installati, come nomi di modulo «giochi.<Nome>»."""
    from core import giochi_installati
    return [f'giochi.{n}' for n in giochi_installati.elenco()]

TUTTI_I_GIOCHI = _scopri_giochi()

from core import percorsi  # noqa: E402

#: cartella dei report (menu Opzioni → Percorsi…, predefinita giochi_new/)
OUTPUT_DIR = percorsi.cartella("report")


# =========================================================
# SINTASSI TABLEAU_SPEC
# =========================================================
#
# TABLEAU_SPEC è un dizionario opzionale dentro GIOCO_INFO che descrive
# la struttura del tableau per la generazione automatica del builder grafico.
#
# Formato:
#
#   "tableau_spec": {
#       "layout": "colonne",          # tipo di layout (vedi sotto)
#       "zone": [                     # zone da renderizzare, nell'ordine top→bottom
#           {
#               "nome":    "basi",        # nome dell'attributo in self.*
#               "tipo":    "basi_seme",   # come renderizzare (vedi tipi zona)
#               "etichetta": "Basi",      # label testuale opzionale
#               "n":       4,             # numero di slot (se fisso)
#           },
#           {
#               "nome":    "tableau",
#               "tipo":    "colonne",
#               "n":       8,
#               "scoperte": True,         # True = tutte scoperte
#               "cima_attiva": True,      # True = solo ultima carta cliccabile
#           },
#           {
#               "nome":    "scarti",
#               "tipo":    "pila",
#               "etichetta": "Scarti",
#           },
#       ]
#   }
#
# TIPI LAYOUT (campo "layout"):
#   "colonne"    — zone disposte verticalmente, colonne orizzontali
#   "righe"      — zone disposte verticalmente, righe orizzontali
#   "circolare"  — carte disposte in cerchio (Orologio)
#   "griglia"    — griglia NxM (Stella)
#
# TIPI ZONA (campo "tipo" dentro ogni zona):
#   "colonne"    — lista di colonne verticali (tableau classico)
#   "righe"      — lista di righe orizzontali
#   "basi_seme"  — dict {seme: [carte]} o lista di pile per seme
#   "pila"       — singola lista di carte (scarti, pozzo, tallone)
#   "contatore"  — solo numero intero (es. "tallone_n")
#
# ESEMPIO COMPLETO per S_Cavadenti:
#
#   "tableau_spec": {
#       "layout": "colonne",
#       "zone": [
#           {"nome": "basi",    "tipo": "basi_seme", "etichetta": "Basi",    "n": 4},
#           {"nome": "tableau", "tipo": "colonne",   "etichetta": "Tableau", "n": 8,
#            "scoperte": True, "cima_attiva": True},
#           {"nome": "scarti",  "tipo": "pila",      "etichetta": "Scarti"},
#       ]
#   }

TABLEAU_SPEC_EXAMPLES = {
    'S_Cavadenti': {
        "layout": "colonne",
        "zone": [
            {"nome": "basi",    "tipo": "basi_seme", "etichetta": "Basi",    "n": 4},
            {"nome": "tableau", "tipo": "colonne",   "etichetta": "Tableau", "n": 8,
             "scoperte": True, "cima_attiva": True},
            {"nome": "scarti",  "tipo": "pila",      "etichetta": "Scarti"},
        ]
    },
    'S_Coppie': {
        "layout": "righe",
        "zone": [
            {"nome": "coppie", "tipo": "righe", "etichetta": "Tableau",
             "n": 4, "scoperte": True, "cima_attiva": False},
        ]
    },
    'S_Aces_up': {
        "layout": "colonne",
        "zone": [
            {"nome": "tableau", "tipo": "colonne",   "etichetta": "Colonne", "n": 4,
             "scoperte": True, "cima_attiva": True},
            {"nome": "scarti",  "tipo": "pila",      "etichetta": "Scarti"},
            {"nome": "mazzo",   "tipo": "contatore",  "etichetta": "Tallone"},
        ]
    },
    'S_Canfield': {
        "layout": "colonne",
        "zone": [
            {"nome": "basi",    "tipo": "basi_seme",  "etichetta": "Basi",    "n": 4},
            {"nome": "tableau", "tipo": "colonne",    "etichetta": "Tableau", "n": 4,
             "scoperte": True, "cima_attiva": True},
            {"nome": "riserva", "tipo": "pila",       "etichetta": "Riserva"},
            {"nome": "pozzo",   "tipo": "pila",       "etichetta": "Pozzo"},
        ]
    },
}


# =========================================================
# GENERATORE BUILDER
# =========================================================


def genera_builder_da_spec(nome_gioco: str, spec: dict) -> str:
    """
    Genera il codice Python di disegna_tavolo() a partire da uno
    tableau_spec. Il codice è pronto da incollare nel file del gioco.

    Legge layout_manager.py e output_panel.py per:
      - usare la chiave 'vuota'/'vuoto' coerente con _TavoloNodi.aggiorna()
      - generare nodi contatore con "tipo":"contatore" se _ContatoreWidget esiste
    """
    layout   = spec.get('layout', 'colonne')
    zone     = spec.get('zone', [])

    # ── Lettura file reali ────────────────────────────────────────────────
    chiave_vuota    = _chiave_vuota_in_output_panel()   # 'vuota' o 'vuoto'
    usa_contatore_w = _ha_contatore_widget()            # True → nodo tipo:contatore
    tipo_cont       = _chiave_tipo_contatore()          # es. 'contatore'

    lines = []
    lines.append('def disegna_tavolo(zona, width, height):')
    lines.append(f'    """')
    lines.append(f'    Builder layout per {nome_gioco}.')
    lines.append(f'    Layout: {layout}')
    for z in zone:
        lines.append(f'    Zona "{z["nome"]}": tipo={z["tipo"]}'
                     + (f', n={z["n"]}' if "n" in z else ''))
    lines.append(f'    Generato da tools/migra_giochi.py — personalizzare le')
    lines.append(f'    coordinate x/y in base al look desiderato.')
    lines.append(f'    """')
    lines.append(f'    data  = zona.get("data", {{}})')
    lines.append(f'    nodi  = []')
    lines.append(f'    CARD_W, CARD_H = 48, 64')
    lines.append(f'    GAP_X, GAP_Y   = 12, 8')
    lines.append(f'    scale = min(width / 600, height / 500, 1.0)')
    lines.append(f'    cw    = int((CARD_W + GAP_X) * scale)')
    lines.append(f'    ch    = int((CARD_H + GAP_Y) * scale)')
    lines.append(f'    cw_px = int(CARD_W * scale)')
    lines.append(f'    ch_px = int(CARD_H * scale)')
    lines.append(f'')
    y_cursore = 'margin_y'
    lines.append(f'    margin_x = int(width  * 0.03)')
    lines.append(f'    margin_y = int(height * 0.03)')
    lines.append(f'')

    for zi, zona_def in enumerate(zone):
        nome_zona  = zona_def['nome']
        tipo_zona  = zona_def['tipo']
        etichetta  = zona_def.get('etichetta', nome_zona)
        n_slot     = zona_def.get('n', None)
        cima_att   = zona_def.get('cima_attiva', False)

        lines.append(f'    # ── zona "{nome_zona}" ({tipo_zona}) ──────────')
        lines.append(f'    {nome_zona}_raw = data.get("{nome_zona}", '
                     + ('{}' if tipo_zona == 'basi_seme' else '[]') + ')')

        if tipo_zona == 'basi_seme':
            lines.append(f'    semi_ord = ["c", "q", "f", "p"]')
            lines.append(f'    for col_i, seme in enumerate(semi_ord):')
            lines.append(f'        pila = {nome_zona}_raw.get(seme, []) if isinstance({nome_zona}_raw, dict) \\')
            lines.append(f'               else ({nome_zona}_raw[col_i] if col_i < len({nome_zona}_raw) else [])')
            lines.append(f'        carta = pila[-1] if pila else None')
            lines.append(f'        nodi.append({{')
            lines.append(f'            "carta":      carta,')
            lines.append(f'            "x":          margin_x + col_i * cw,')
            lines.append(f'            "y":          {y_cursore},')
            lines.append(f'            "visibile":   True,')
            lines.append(f'            "cliccabile": False,')
            lines.append(f'            "{chiave_vuota}": carta is None,')
            lines.append(f'            "size":       (cw_px, ch_px),')
            lines.append(f'            "depth":      len(pila),')
            lines.append(f'        }})')
            lines.append(f'    y_{nome_zona}_end = {y_cursore} + ch + GAP_Y * 2')
            y_cursore = f'y_{nome_zona}_end'

        elif tipo_zona == 'colonne':
            lines.append(f'    for col_i, col in enumerate({nome_zona}_raw):')
            lines.append(f'        for row_i, carta in enumerate(col):')
            lines.append(f'            e_cima = (row_i == len(col) - 1)')
            lines.append(f'            nodi.append({{')
            lines.append(f'                "carta":      carta,')
            lines.append(f'                "x":          margin_x + col_i * cw,')
            lines.append(f'                "y":          {y_cursore} + row_i * int(ch_px * 0.25),')
            lines.append(f'                "visibile":   True,')
            lines.append(f'                "cliccabile": {"e_cima" if cima_att else "True"},')
            lines.append(f'                "{chiave_vuota}": False,')
            lines.append(f'                "size":       (cw_px, ch_px),')
            lines.append(f'                "depth":      1,')
            lines.append(f'            }})')
            lines.append(f'        if not {nome_zona}_raw[col_i]:  # slot vuoto')
            lines.append(f'            nodi.append({{')
            lines.append(f'                "carta": None, "x": margin_x + col_i * cw,')
            lines.append(f'                "y": {y_cursore}, "visibile": True,')
            lines.append(f'                "cliccabile": False, "{chiave_vuota}": True,')
            lines.append(f'                "size": (cw_px, ch_px), "depth": 0,')
            lines.append(f'            }})')
            if n_slot:
                lines.append(f'    y_{nome_zona}_end = {y_cursore} + ch + int(max((len(c) for c in {nome_zona}_raw), default=0) * ch_px * 0.25)')
            else:
                lines.append(f'    y_{nome_zona}_end = {y_cursore} + ch * 4')
            y_cursore = f'y_{nome_zona}_end'

        elif tipo_zona == 'righe':
            lines.append(f'    for row_i, riga in enumerate({nome_zona}_raw):')
            lines.append(f'        for col_i, carta in enumerate(riga):')
            lines.append(f'            nodi.append({{')
            lines.append(f'                "carta":      carta,')
            lines.append(f'                "x":          margin_x + col_i * cw,')
            lines.append(f'                "y":          {y_cursore} + row_i * (ch_px + GAP_Y),')
            lines.append(f'                "visibile":   True,')
            lines.append(f'                "cliccabile": carta is not None,')
            lines.append(f'                "{chiave_vuota}": carta is None,')
            lines.append(f'                "size":       (cw_px, ch_px),')
            lines.append(f'                "depth":      1,')
            lines.append(f'            }})')
            n_r = n_slot or 4
            lines.append(f'    y_{nome_zona}_end = {y_cursore} + {n_r} * (ch_px + GAP_Y) + GAP_Y')
            y_cursore = f'y_{nome_zona}_end'

        elif tipo_zona == 'pila':
            lines.append(f'    _pila = {nome_zona}_raw if isinstance({nome_zona}_raw, list) else []')
            lines.append(f'    _carta_pila = _pila[-1] if _pila else None')
            lines.append(f'    nodi.append({{')
            lines.append(f'        "carta":      _carta_pila,')
            lines.append(f'        "x":          margin_x + {zi} * cw * 2,')
            lines.append(f'        "y":          {y_cursore},')
            lines.append(f'        "visibile":   True,')
            lines.append(f'        "cliccabile": False,')
            lines.append(f'        "{chiave_vuota}": _carta_pila is None,')
            lines.append(f'        "size":       (cw_px, ch_px),')
            lines.append(f'        "depth":      len(_pila),')
            lines.append(f'    }})')

        elif tipo_zona == 'contatore':
            if usa_contatore_w:
                # output_panel ha _ContatoreWidget: genera nodo tipo:contatore
                lines.append(f'    # Zona contatore "{nome_zona}": renderizzata da _ContatoreWidget.')
                lines.append(f'    _v_{nome_zona} = {nome_zona}_raw if isinstance({nome_zona}_raw, int) \\')
                lines.append(f'                    else len({nome_zona}_raw)')
                lines.append(f'    nodi.append({{')
                lines.append(f'        "tipo":       "{tipo_cont}",')
                lines.append(f'        "label":      "{etichetta}",')
                lines.append(f'        "valore":     _v_{nome_zona},')
                lines.append(f'        "x":          margin_x + {zi} * cw * 2,')
                lines.append(f'        "y":          {y_cursore},')
                lines.append(f'        "visibile":   True,')
                lines.append(f'        "cliccabile": False,')
                lines.append(f'        "size":       (cw_px, ch_px),')
                lines.append(f'    }})')
            else:
                # Fallback legacy: nodo carta vuota con depth = valore
                lines.append(f'    # Zona contatore "{nome_zona}" (fallback: nodo segnaposto).')
                lines.append(f'    _n_{nome_zona} = {nome_zona}_raw if isinstance({nome_zona}_raw, int) \\')
                lines.append(f'                    else len({nome_zona}_raw)')
                lines.append(f'    nodi.append({{')
                lines.append(f'        "carta": None, "x": margin_x + {zi} * cw * 2,')
                lines.append(f'        "y": {y_cursore}, "visibile": True,')
                lines.append(f'        "cliccabile": False, "{chiave_vuota}": True,')
                lines.append(f'        "size": (cw_px, ch_px), "depth": _n_{nome_zona},')
                lines.append(f'    }})')

        lines.append(f'')

    lines.append(f'    return nodi')

    return '\n'.join(lines)


def genera_snapshot_method(nome_gioco: str, spec: dict) -> str:
    """
    Genera il metodo _build_snapshot() da aggiungere alla classe gioco.
    """
    zone     = spec.get('zone', [])
    nome_key = nome_gioco.lower()

    lines = []
    lines.append(f'    def _build_snapshot(self, label: str = "") -> dict:')
    lines.append(f'        """Snapshot nel formato zones/tableau/type per il replay."""')
    lines.append(f'        return {{')
    lines.append(f'            "zones": {{')
    lines.append(f'                "tableau": {{')
    lines.append(f'                    "type": "{nome_key}",')
    lines.append(f'                    "data": {{')
    for zona_def in zone:
        nome_zona = zona_def['nome']
        tipo_zona = zona_def['tipo']
        if tipo_zona == 'basi_seme':
            lines.append(f'                        "{nome_zona}": self.{nome_zona},')
        elif tipo_zona in ('colonne', 'righe'):
            lines.append(f'                        "{nome_zona}": [list(c) for c in self.{nome_zona}],')
        elif tipo_zona == 'pila':
            lines.append(f'                        "{nome_zona}": list(self.{nome_zona}),')
        elif tipo_zona == 'contatore':
            lines.append(f'                        "{nome_zona}": self.{nome_zona},')
            # contatore: il valore è un intero diretto, non una lista    lines.append(f'                    }}')
    lines.append(f'                }},')
    lines.append(f'                "stock": {{"data": []}},')
    lines.append(f'                "waste": {{"data": []}},')
    lines.append(f'            }},')
    lines.append(f'            "mossa": label,')
    lines.append(f'        }}')
    return '\n'.join(lines)


# ─── Inferenza automatica di tableau_spec e _build_snapshot ──────────────────

# Attributi da escludere sempre dall'inferenza (interni, non da rendere)
_ATTRS_ESCLUSI = frozenset({
    'SEMI', 'VALORI', 'LOOKAHEAD', 'NUM_TURNI', 'SOMMA', 'SCOPRI',
    'ok_mostra', 'ok_stampa', '_mazzo_orig', '_cache', '_stop_check',
    'valori_ordinati', 'tot_carte', 'num_mazzetti',
})

# Mappe: nome-attributo → tipo-zona preferito
_ATTR_TIPO_HINT = {
    'basi':          'basi_seme',
    'fondazione':    'basi_seme',
    'tableau':       'colonne',
    'colonne':       'colonne',
    'piramide':      'colonne',
    'coppie':        'righe',
    'righe':         'righe',
    'tallone':       'pila',
    'mazzo':         'pila',
    'pozzo':         'pila',
    'scarti':        'pila',
    'scarto':        'pila',
    'riserva':       'pila',
    'kappa':         'pila',
    'pozzo_centrale': 'pila',
    'pozzo_sinistro': 'pila',
    'pozzo_destro':   'pila',
    'mazzo_completo': 'pila',
    'round_totali':  'contatore',
    'n_ricicli':     'contatore',
    'conteggio_n':   'contatore',
    'carte_eliminate': 'contatore',
    'giocatore':     'contatore',
}


def _inferisci_tipo_attr(cls_init_src: str, attr_nome: str) -> str:
    """
    Inferisce il tipo Python di self.<attr> dall'RHS dell'assegnazione in __init__.
    Restituisce 'list', 'dict', 'int', 'bool', 'none', 'unknown'.
    """
    m = re.search(
        rf'self\.{re.escape(attr_nome)}\s*=\s*(.+)',
        cls_init_src
    )
    if not m:
        return 'unknown'
    rhs = m.group(1).split('#')[0].strip().rstrip(',')

    if rhs in ('[]', 'list()', '') or rhs.startswith('list(') or rhs.startswith('['):
        return 'list'
    if rhs in ('{}', 'dict()') or rhs.startswith('{') or rhs.startswith('dict('):
        return 'dict'
    if rhs in ('0', '1', '2') or re.match(r'^-?\d+$', rhs):
        return 'int'
    if rhs in ('True', 'False'):
        return 'bool'
    if rhs == 'None':
        return 'none'
    if 'itertools.product' in rhs or 'product(' in rhs:
        return 'list'
    if '.copy()' in rhs or 'list(' in rhs or rhs.endswith(']'):
        return 'list'
    return 'list'  # default conservativo per attributi di gioco


def _tipo_zona_da_attr(attr_nome: str, tipo_python: str) -> str:
    """
    Mappa nome-attributo + tipo-python → tipo-zona per tableau_spec.
    """
    # Hint espliciti per nome
    for hint_key, hint_tipo in _ATTR_TIPO_HINT.items():
        if attr_nome == hint_key or attr_nome.startswith(hint_key):
            return hint_tipo
    # Fallback su tipo Python
    if tipo_python == 'int':
        return 'contatore'
    if tipo_python == 'dict':
        return 'basi_seme'
    return 'pila'


def _inferisci_tableau_spec(gioco_cls) -> dict:
    """
    Inferisce tableau_spec dagli attributi self.* dichiarati in __init__(),
    escludendo quelli tecnici (_cache, SEMI, ecc.) e scalari booleani.
    Restituisce un dict nel formato standard tableau_spec.
    """
    try:
        init_src = textwrap.dedent(inspect.getsource(gioco_cls.__init__))
        tree     = ast.parse(init_src)
    except Exception:
        return {}

    # Raccoglie tutti gli attributi self.* assegnati in __init__, in ordine
    seen  = set()
    attrs = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute)
                and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name)
                and node.value.id == 'self'
                and node.attr not in seen):
            seen.add(node.attr)
            attrs.append(node.attr)

    zone = []
    for attr in attrs:
        if attr in _ATTRS_ESCLUSI or attr.startswith('_'):
            continue
        tipo_py   = _inferisci_tipo_attr(init_src, attr)
        if tipo_py in ('bool', 'none', 'unknown'):
            continue
        tipo_zona = _tipo_zona_da_attr(attr, tipo_py)
        etichetta = attr.replace('_', ' ').title()
        zona: dict = {'nome': attr, 'tipo': tipo_zona, 'etichetta': etichetta}
        if tipo_zona == 'colonne':
            zona['scoperte']    = True
            zona['cima_attiva'] = True
        elif tipo_zona == 'righe':
            zona['scoperte']    = True
            zona['cima_attiva'] = False
        zone.append(zona)

    if not zone:
        return {}

    # Determina il layout
    tipi_presenti = {z['tipo'] for z in zone}
    if 'colonne' in tipi_presenti or 'basi_seme' in tipi_presenti:
        layout = 'colonne'
    elif 'righe' in tipi_presenti:
        layout = 'righe'
    else:
        layout = 'colonne'

    return {'layout': layout, 'zone': zone}


def _genera_tableau_spec_patch(nome_breve: str, spec: dict) -> str:
    """
    Genera il frammento Python da aggiungere in GIOCO_INFO per la chiave
    'tableau_spec'. Il codice è pronto da incollare.
    """
    import json
    spec_json = json.dumps(spec, indent=4, ensure_ascii=False)
    # Re-indent per essere dentro GIOCO_INFO (4 spazi)
    indented = '\n'.join(
        '    ' + l if l.strip() else l
        for l in spec_json.split('\n')
    )
    return (
        f'# Aggiungere in GIOCO_INFO (prima della parentesi chiusa del dict):\n'
        f'"tableau_spec": {indented},\n\n'
        f'# Aggiungere anche (se non presente):\n'
        f'# "mossa": {{"etichetta": "Mossa", "tipo": "testo"}}'
    )


def _genera_build_snapshot_da_attrs(nome_gioco: str, gioco_cls,
                                     spec: dict = None) -> str:
    """
    Genera _build_snapshot() compatibile con il formato zones/tableau/type.
    Se spec è None o vuoto, inferisce tableau_spec dagli attributi __init__.
    Il metodo generato è robusto: usa getattr con default per ogni attributo,
    evitando AttributeError anche se lo stato non è ancora aggiornato.
    """
    if not spec or not spec.get('zone'):
        spec = _inferisci_tableau_spec(gioco_cls)

    nome_key = nome_gioco.lower()
    zone     = spec.get('zone', [])

    lines = [
        f'    def _build_snapshot(self, label: str = "") -> dict:',
        f'        """Snapshot nel formato zones/tableau/type per il replay."""',
        f'        return {{',
        f'            "zones": {{',
        f'                "tableau": {{',
        f'                    "type": "{nome_key}",',
        f'                    "data": {{',
    ]

    for z in zone:
        nome_z = z['nome']
        tipo_z = z['tipo']
        # Usa getattr con default robusto per evitare AttributeError
        if tipo_z in ('colonne', 'righe'):
            lines.append(
                f'                        "{nome_z}": '
                f'[list(c) for c in getattr(self, "{nome_z}", [])],')
        elif tipo_z == 'pila':
            lines.append(
                f'                        "{nome_z}": '
                f'list(getattr(self, "{nome_z}", [])),')
        elif tipo_z == 'basi_seme':
            lines.append(
                f'                        "{nome_z}": '
                f'getattr(self, "{nome_z}", {{}}),')
        elif tipo_z == 'contatore':
            lines.append(
                f'                        "{nome_z}": '
                f'getattr(self, "{nome_z}", 0),')
        else:
            lines.append(
                f'                        "{nome_z}": '
                f'getattr(self, "{nome_z}", None),')

    lines += [
        f'                    }},',
        f'                }},',
        f'                "stock": {{"data": []}},',
        f'                "waste": {{"data": []}},',
        f'            }},',
        f'            "mossa": label,',
        f'        }}',
    ]
    return '\n'.join(lines)


# =========================================================
# HELPERS ANALISI
# =========================================================

def _classi_proprie(mod):
    return [
        obj for _, obj in inspect.getmembers(mod, inspect.isclass)
        if obj.__module__ == mod.__name__
    ]


def _firma(fn) -> set:
    try:
        return set(inspect.signature(fn).parameters) - {'self'}
    except Exception:
        return set()


def _firma_ord(fn) -> list:
    """Parametri in ordine, senza self."""
    try:
        return [k for k in inspect.signature(fn).parameters if k != 'self']
    except Exception:
        return []


def _param_posizionale(fn, nome: str) -> bool:
    """True se il parametro `nome` non ha default (è posizionale obbligatorio)."""
    try:
        p = inspect.signature(fn).parameters.get(nome)
        return p is not None and p.default is inspect.Parameter.empty
    except Exception:
        return False


def _ha_disegno(mod) -> bool:
    """Il gioco ha il disegno del suo tavolo (disegna_tavolo nel suo file)."""
    from core import giochi_installati
    return giochi_installati.disegno(mod) is not None


def _usa_engine(mod) -> bool:
    try:
        src = inspect.getsource(mod.gioca_n_partite_gui)
        tree = ast.parse(textwrap.dedent(src))
        return any(
            isinstance(n, ast.Attribute) and n.attr == 'run'
            for n in ast.walk(tree)
        )
    except Exception:
        return False


def _src(mod) -> str:
    try:
        return inspect.getsource(mod)
    except Exception:
        return ''


def _gioca_chiama_callback_snapshot(gioco_cls) -> bool:
    """
    True se gioca() contiene una chiamata EFFETTIVA a callback_snapshot(...)
    (non commentata). Usa AST — immune ai commenti.
    """
    try:
        src = textwrap.dedent(inspect.getsource(gioco_cls.gioca))
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Name) and fn.id == 'callback_snapshot':
                    return True
        return False
    except Exception:
        return False


def _build_snapshot_attrs_mancanti(gioco_cls) -> set:
    """
    Attributi self.* usati in _build_snapshot() ma NON definiti in __init__().
    Set vuoto = tutto coerente.
    """
    try:
        init_attrs  = set()
        build_attrs = set()
        for method in gioco_cls.__dict__.values():
            if not callable(method):
                continue
            try:
                src  = textwrap.dedent(inspect.getsource(method))
                tree = ast.parse(src)
            except Exception:
                continue
            nome = getattr(method, '__name__', '')
            if nome == '__init__':
                for node in ast.walk(tree):
                    if (isinstance(node, ast.Attribute)
                            and isinstance(node.ctx, ast.Store)
                            and isinstance(node.value, ast.Name)
                            and node.value.id == 'self'):
                        init_attrs.add(node.attr)
            elif nome == '_build_snapshot':
                for node in ast.walk(tree):
                    if (isinstance(node, ast.Attribute)
                            and isinstance(node.value, ast.Name)
                            and node.value.id == 'self'):
                        build_attrs.add(node.attr)
        return build_attrs - init_attrs - {'_build_snapshot'}
    except Exception:
        return set()


def _spec_zone_mancanti_in_init(gioco_cls, tableau_spec: dict) -> list:
    """
    Zone di tableau_spec il cui campo 'nome' non corrisponde a nessun
    attributo self.* dichiarato in __init__(). Lista vuota = tutto OK.
    """
    if not tableau_spec:
        return []
    try:
        src  = textwrap.dedent(inspect.getsource(gioco_cls.__init__))
        tree = ast.parse(src)
        init_attrs = set()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute)
                    and isinstance(node.ctx, ast.Store)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == 'self'):
                init_attrs.add(node.attr)
        return [
            z.get('nome', '')
            for z in tableau_spec.get('zone', [])
            if z.get('nome') and z['nome'] not in init_attrs
        ]
    except Exception:
        return []


def _estrai_label_sicura(src: str) -> str:
    """
    Restituisce una stringa Python valida da usare come label dello snapshot.
    Cerca variabili REALMENTE disponibili nel loop di gioca() per evitare
    NameError a runtime. Non usa mai la f-string di callback_log (troppo lunga
    e contenente variabili locali non sempre in scope al momento dello snapshot).

    Priorità:
      1. format_mossa(x)        — se il modulo espone format_mossa
      2. _snap("literal")       — se _snap è già chiamata con stringa letterale
      3. f"#{i+1} {carta_str(c)}" — se il loop è enumerate(...carta...)
      4. str(mossa)             — se 'mossa' è variabile del loop
      5. str(best_mossa)        — se 'best_mossa' è variabile del loop
      6. str(m)                 — se 'm' è variabile mossa (S_Coppie pattern)
      7. ""                     — fallback sicuro (stringa vuota)
    """
    if 'format_mossa' in src:
        m = re.search(r'format_mossa\s*\((\w+)\)', src)
        return f'format_mossa({m.group(1)})' if m else 'format_mossa(mossa)'
    m = re.search(r'_snap\s*\(\s*(["\'][^"\']{2,50}["\'])', src)
    if m:
        return m.group(1)
    if re.search(r'for\s+\w+\s*,\s*carta\s+in\s+enumerate', src):
        return 'f"#{i+1} {carta_str(carta)}"'
    if re.search(r'\bmossa\s*=', src):
        return 'str(mossa)'
    if re.search(r'\bbest_mossa\b', src):
        return 'str(best_mossa)'
    if re.search(r'\bm\s*=\s*mosse\[', src):
        # Attenzione: 'm' potrebbe non essere definita se il loop esce per
        # assenza di mosse. Usiamo getattr-style con fallback sicuro.
        return 'str(m) if "m" in dir() else ""'
    return '""'


def _aggiungi_cs_firma(lines: list, def_idx: int) -> tuple:
    """
    Trova la riga che chiude la firma di gioca() (gestisce firme multiriga)
    e aggiunge callback_snapshot=None prima della '):'  finale.
    Restituisce (lines_modificate, idx_fine_firma).
    Idempotente: se callback_snapshot è già presente non fa nulla.
    """
    firma_src = '\n'.join(lines[def_idx:def_idx + 10])
    if 'callback_snapshot' in firma_src:
        # Già presente: troviamo solo l'indice di fine firma
        for i in range(def_idx, min(def_idx + 10, len(lines))):
            s = lines[i].rstrip()
            if s.endswith('):') or (s.endswith(')') and not s.strip().startswith('#')):
                return lines, i
        return lines, def_idx

    # Cerca la riga che chiude la firma (può essere diversa da def_idx)
    firma_end_idx = def_idx
    for i in range(def_idx, min(def_idx + 10, len(lines))):
        s = lines[i].rstrip()
        if s.endswith('):'):
            firma_end_idx = i
            break
        if s.endswith(')') and not s.strip().startswith('def '):
            firma_end_idx = i
            break

    line = lines[firma_end_idx].rstrip()
    if line.endswith('):'):
        lines[firma_end_idx] = line[:-2] + ', callback_snapshot=None):'
    elif line.endswith(')'):
        lines[firma_end_idx] = line[:-1] + ', callback_snapshot=None)'

    return lines, firma_end_idx


def genera_gioca_completo(cls, tableau_spec: dict) -> str:
    """
    Legge il sorgente reale di gioca() e restituisce il metodo COMPLETO
    con tutte le patch applicate, pronto da incollare nella classe:
      - callback_snapshot aggiunto alla firma (se mancante)
      - attributi di stato inizializzati (da tableau_spec.zone)
      - snapshot iniziale emesso prima del loop
      - callback_snapshot(...) inserito prima di ogni return
      - label della mossa derivata dal codice reale (non "descrizione mossa")

    Il codice restituito è già indentato di 4 spazi (livello classe).
    """
    try:
        src_orig = inspect.getsource(cls.gioca)
    except Exception as e:
        return f"    # Impossibile leggere gioca(): {e}"

    src_dedent = textwrap.dedent(src_orig)
    lines      = src_dedent.split('\n')
    label      = _estrai_label_sicura(src_dedent)

    # --- 1. Modifica firma ---
    def_idx = next(
        (i for i, l in enumerate(lines) if l.strip().startswith('def gioca(')), 0
    )
    lines, firma_end_idx = _aggiungi_cs_firma(lines, def_idx)

    # --- 2. Identazione base del corpo ---
    base_indent = '    '
    # Il corpo inizia dopo la fine della firma (firma_end_idx + 1)
    for i in range(firma_end_idx + 1, min(firma_end_idx + 15, len(lines))):
        l = lines[i]
        if l.strip() and not l.strip().startswith(('"""', "'''")):
            base_indent = ' ' * (len(l) - len(l.lstrip()))
            break

    # --- 3. Trova fine docstring (a partire da fine firma) ---
    insert_after = firma_end_idx + 1
    in_ds, ds_char = False, None
    for i in range(firma_end_idx + 1, len(lines)):
        s = lines[i].strip()
        if not in_ds:
            if s.startswith('"""') or s.startswith("'''"):
                ds_char = s[:3]
                in_ds   = True
                if s.count(ds_char) >= 2 and len(s) > 3:
                    insert_after = i + 1
                    in_ds = False
            else:
                break
        else:
            if ds_char and ds_char in s:
                insert_after = i + 1
                in_ds = False
                break

    # --- 4. Blocco inserimento ---
    insert_block = []
    zone = (tableau_spec or {}).get('zone', [])

    # Determina quali attributi self.* esistono già in __init__
    # → inizializza SOLO le zone il cui nome NON è già in __init__
    # (evita di azzerare strutture di gioco già popolate correttamente)
    try:
        init_src  = textwrap.dedent(inspect.getsource(cls.__init__))
        init_tree = ast.parse(init_src)
        init_attrs = {
            node.attr
            for node in ast.walk(init_tree)
            if (isinstance(node, ast.Attribute)
                and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name)
                and node.value.id == 'self')
        }
    except Exception:
        init_attrs = set()

    zone_nuove = [z for z in zone if z['nome'] not in init_attrs]
    zone_nomi  = {z['nome'] for z in zone_nuove}  # per skip fase 5

    if zone_nuove:
        insert_block.append(
            f'{base_indent}# ── stato replay (nuovi attributi, non in __init__) ──'
        )
        for zona in zone_nuove:
            nome = zona['nome']
            tipo = zona['tipo']
            if tipo in ('pila', 'colonne', 'righe'):
                insert_block.append(f'{base_indent}self.{nome} = []')
            elif tipo == 'basi_seme':
                insert_block.append(f'{base_indent}self.{nome} = {{}}')
            elif tipo == 'contatore':
                insert_block.append(f'{base_indent}self.{nome} = 0')
            else:
                insert_block.append(f'{base_indent}self.{nome} = None')
        insert_block.append('')

    insert_block += [
        f'{base_indent}if callback_snapshot:',
        f'{base_indent}    callback_snapshot(self._build_snapshot("Inizio"))',
        '',
    ]

    lines = lines[:insert_after] + insert_block + lines[insert_after:]

    # --- 5. Inserisci callback_snapshot prima di ogni return nel corpo ---
    MARKER_INIZIO = 'callback_snapshot(self._build_snapshot("Inizio"))'
    MARKER_STATO  = '# ── stato replay'

    new_lines = []
    for i, line in enumerate(lines):
        stripped = line.strip()

        is_added = (
            i <= def_idx or
            MARKER_INIZIO in line or
            MARKER_STATO in line or
            any(f'self.{n} =' in line and n in zone_nomi for n in zone_nomi)
        )

        if (not is_added and
                stripped.startswith('return') and
                i > def_idx + 1):
            indent = ' ' * (len(line) - len(line.lstrip()))
            new_lines.append(f'{indent}if callback_snapshot:')
            new_lines.append(
                f'{indent}    callback_snapshot(self._build_snapshot({label}))'
            )

        new_lines.append(line)

    # --- 6. Re-indent per il livello classe ---
    # Il sorgente originale ha indentazione della classe (es. 4 spazi per def).
    # textwrap.dedent rimuove l'indentazione comune → def a 0 spazi, corpo a 4.
    # Aggiungiamo poi 4 spazi per rientrare nel corpo della classe destinataria.
    raw_joined = '\n'.join(new_lines)
    dedented   = textwrap.dedent(raw_joined)
    result     = '\n'.join(
        '    ' + l if l.strip() else ''
        for l in dedented.split('\n')
    )
    return result


# =========================================================
# ANALISI
# =========================================================

class AnalisiGioco:

    def __init__(self, modulo_nome: str):
        self.modulo_nome  = modulo_nome
        self.nome_breve   = modulo_nome.split('.')[-1]
        self.tipo         = 'S' if self.nome_breve.startswith('S_') else 'D'
        self.mod          = None

        self.usa_engine        = False
        self.ha_gioco_info     = False
        self.ha_gioca_n        = False
        self.gioco_cls         = None
        self.nome_classe       = '—'
        self.init_params       = set()
        self.init_params_ord   = []
        self.gioca_params      = set()
        self.gioca_n_params    = set()
        self.ha_mazzo_orig     = False
        self.ha_snapshot_zones = False
        self.ha_lookahead_info = False
        self.vittoria_valore   = 0
        self.tableau_spec      = None   # tableau_spec da GIOCO_INFO se presente

        self.bloccanti  = []
        self.patch      = []   # lista di dict {titolo, codice}
        self.uniformita = []
        self.note       = []

    # ------------------------------------------------------------------
    def analizza(self):
        try:
            from core import giochi_installati
            self.mod = giochi_installati.modulo(self.modulo_nome.split(".")[-1])
        except Exception as e:
            self.bloccanti.append({
                'titolo': f'Impossibile importare il modulo: {e}',
                'codice': ''
            })
            return

        src = _src(self.mod)

        self.usa_engine        = _usa_engine(self.mod)
        self.ha_gioco_info     = hasattr(self.mod, 'GIOCO_INFO')
        self.ha_gioca_n        = hasattr(self.mod, 'gioca_n_partite_gui')
        self.ha_snapshot_zones = '"zones"' in src
        self.ha_mazzo_orig     = '_mazzo_orig' in src

        if self.ha_gioco_info:
            info = self.mod.GIOCO_INFO
            out  = info.get('output')
            if out:
                self.vittoria_valore = getattr(out, 'vittoria', 0) or 0
            chiavi = [p.get('chiave') for p in info.get('input', [])]
            self.ha_lookahead_info = 'lookahead_max' in chiavi
            self.tableau_spec = info.get('tableau_spec')   # eventuale spec esistente

        classi = _classi_proprie(self.mod)
        for cls in classi:
            if hasattr(cls, 'gioca'):
                self.gioco_cls       = cls
                self.nome_classe     = cls.__name__
                self.init_params     = _firma(cls.__init__)
                self.init_params_ord = _firma_ord(cls.__init__)
                self.gioca_params    = _firma(cls.gioca)
                break

        if self.ha_gioca_n:
            self.gioca_n_params = _firma(self.mod.gioca_n_partite_gui)

        if self.usa_engine:
            # usa_engine = True garantisce che gioca_n_partite_gui() delega a engine.run().
            # Questo NON è sufficiente per il replay grafico: verifichiamo anche
            # che gioca() abbia callback_snapshot nella firma E la chiami davvero,
            # e che _build_snapshot() (se presente) sia coerente con __init__().
            self._verifica_post_engine()
            if not self.patch and not self.bloccanti:
                self.note.append(
                    'gioca_n_partite_gui() delega già a engine.run() — nessuna modifica necessaria.'
                )
            return

        # =================================================================
        self._analizza_gioco_info()
        self._analizza_classe()
        self._analizza_gioca_n()
        self._analizza_snapshot()
        self._analizza_uniformita()

    # ------------------------------------------------------------------
    def _verifica_post_engine(self):
        """
        Verifiche eseguite ANCHE quando usa_engine=True.
        Rileva i tre problemi che usa_engine non garantisce:
          1. callback_snapshot assente dalla firma di gioca()
          2. callback_snapshot presente ma mai chiamata (commentata)
          3. _build_snapshot() referenzia attributi self.* non dichiarati in __init__
          4. tableau_spec dichiara zone.nome non corrispondenti ad attributi self.*
        """
        if self.gioco_cls is None:
            return

        # --- 1+2: callback_snapshot in gioca() ---
        ha_cs_param = 'callback_snapshot' in self.gioca_params
        chiama_cs   = _gioca_chiama_callback_snapshot(self.gioco_cls) if ha_cs_param else False

        if not ha_cs_param:
            ha_layout = bool(self.tableau_spec or self.ha_snapshot_zones)
            if ha_layout:
                spec = self.tableau_spec or TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
                self.patch.append({
                    'titolo': 'gioca() manca di callback_snapshot — replay dichiarato '
                              '(tableau_spec presente) ma non funziona — metodo completo da sostituire',
                    'codice': genera_gioca_completo(self.gioco_cls, spec or {}),
                })
            else:
                self.note.append(
                    'gioca() non ha callback_snapshot — nessun replay grafico. '
                    'Se si vuole aggiungere il replay, definire tableau_spec in GIOCO_INFO '
                    'e aggiungere callback_snapshot a gioca() (vedi architettura.rst §2.2).'
                )

        elif ha_cs_param and not chiama_cs:
            spec = self.tableau_spec or TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
            self.patch.append({
                'titolo': 'callback_snapshot è nella firma di gioca() ma non viene '
                          'mai chiamata (es. commentata) — metodo completo da sostituire',
                'codice': genera_gioca_completo(self.gioco_cls, spec or {}),
            })

        # --- 3: _build_snapshot coerenza con __init__ ---
        mancanti = _build_snapshot_attrs_mancanti(self.gioco_cls)
        if mancanti:
            elenco = ', '.join(f'self.{a}' for a in sorted(mancanti))
            spec   = self.tableau_spec or _inferisci_tableau_spec(self.gioco_cls)
            self.patch.append({
                'titolo': f'_build_snapshot() usa attributi non dichiarati in __init__(): {elenco} '
                          f'— metodo corretto da sostituire',
                'codice': _genera_build_snapshot_da_attrs(
                    self.nome_breve, self.gioco_cls, spec
                ),
            })

        # --- 4: tableau_spec zone.nome non in __init__ ---
        if self.tableau_spec and self.gioco_cls:
            zone_mancanti = _spec_zone_mancanti_in_init(self.gioco_cls, self.tableau_spec)
            if zone_mancanti:
                elenco = ', '.join(f'"{n}"' for n in zone_mancanti)
                self.patch.append({
                    'titolo': f'tableau_spec dichiara zone.nome non corrispondenti '
                              f'ad attributi self.* in __init__(): {elenco}',
                    'codice': textwrap.dedent(f'''\
                        # tableau_spec dichiara le zone: {elenco}
                        # ma questi nomi non corrispondono ad alcun self.* in __init__().
                        # _build_snapshot() non potrà serializzarli correttamente.
                        #
                        # OPZIONE A — rinominare le zone in tableau_spec per usare
                        # i nomi degli attributi reali:
                        #   es. "nome": "tallone"  →  "nome": "mazzo"   (se self.mazzo esiste)
                        #
                        # OPZIONE B — aggiungere gli attributi mancanti in __init__()
                        # e aggiornarli in gioca() ad ogni mossa (vedi PATCH callback_snapshot).''')
                })

        # --- 5: _build_snapshot assente → generala sempre ---
        # Anche se non ci sono altri problemi, un gioco con usa_engine=True
        # deve avere _build_snapshot() per non causare AttributeError
        # quando GameEngine passa callback_snapshot a gioca().
        if not hasattr(self.gioco_cls, '_build_snapshot'):
            spec = self.tableau_spec or TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
            if not spec:
                spec = _inferisci_tableau_spec(self.gioco_cls)
            self.patch.append({
                'titolo': '_build_snapshot() assente — metodo da aggiungere alla classe '
                          '(genera AttributeError quando GameEngine avvia il replay)',
                'codice': _genera_build_snapshot_da_attrs(
                    self.nome_breve, self.gioco_cls, spec
                ),
            })
            if spec:
                self.patch.append({
                    'titolo': 'disegna_tavolo() da aggiungere al file del gioco',
                    'codice': genera_builder_da_spec(self.nome_breve, spec),
                })

        # --- 6: tableau_spec assente in GIOCO_INFO ---
        if not self.tableau_spec and self.gioco_cls:
            spec = TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
            if not spec:
                spec = _inferisci_tableau_spec(self.gioco_cls)
            if spec:
                self.patch.append({
                    'titolo': 'tableau_spec assente in GIOCO_INFO — aggiungere per il rendering grafico',
                    'codice': _genera_tableau_spec_patch(self.nome_breve, spec),
                })
                self.patch.append({
                    'titolo': 'disegna_tavolo() da aggiungere al file del gioco',
                    'codice': genera_builder_da_spec(self.nome_breve, spec),
                })

        # --- 8: vittoria != 0 ---
        if self.vittoria_valore != 0:
            self.patch.append({
                'titolo': f'target_valore() dichiara vittoria={self.vittoria_valore!r} '
                          f'— deve essere 0 (convenzione universale: 0 = vittoria)',
                'codice': textwrap.dedent('''\
                    # In GIOCO_INFO["output"], cambiare il primo argomento di target_valore:
                    OutputConfigBuilder()
                    .target_valore(0, "Vittoria")   # ← era {valore}, deve essere 0
                    ...
                    # In gioca(), restituire GameResult con:
                    #   vittoria  → GameResult(vinto=True,  valore=0)
                    #   sconfitta → GameResult(vinto=False, valore=<n_carte_rimaste_o_altro>)'''.format(
                        valore=self.vittoria_valore))
            })

        # --- 9: gioca() non restituisce GameResult ---
        if self.gioco_cls and hasattr(self.gioco_cls, 'gioca'):
            try:
                src_gioca = inspect.getsource(self.gioco_cls.gioca)
                tree_gioca = ast.parse(textwrap.dedent(src_gioca))
                usa_game_result = any(
                    (isinstance(n, ast.Call) and
                     isinstance(n.func, ast.Name) and
                     n.func.id == 'GameResult')
                    or
                    (isinstance(n, ast.Call) and
                     isinstance(n.func, ast.Attribute) and
                     n.func.attr == 'GameResult')
                    for n in ast.walk(tree_gioca)
                )
                if not usa_game_result:
                    self.patch.append({
                        'titolo': 'gioca() non restituisce GameResult — '
                                  'il motore usa _normalize_result() come fallback '
                                  'ma la semantica vinto/valore non è garantita',
                        'codice': textwrap.dedent('''\
                            # Aggiungere in cima al file (o all'import esistente):
                            from core.game_engine import GameResult

                            # Sostituire ogni "return esito, durata" con:
                            #   vittoria  → return GameResult(vinto=True,  valore=0)
                            #   sconfitta → return GameResult(vinto=False, valore=<n_rimaste>)
                            #
                            # Convenzione valore per le sconfitte:
                            #   usare una quantità decrescente al migliorare (es. carte rimaste,
                            #   mosse mancate) in modo che valore=0 sia SEMPRE la vittoria.
                            #
                            # Esempio:
                            return GameResult(vinto=True,  valore=0)
                            return GameResult(vinto=False, valore=n_carte_totali - carte_eliminate)''')
                    })
            except Exception:
                pass
        if self.mod is None or not _ha_disegno(self.mod):
            spec = (self.tableau_spec
                    or TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
                    or (_inferisci_tableau_spec(self.gioco_cls) if self.gioco_cls else {}))
            if spec:
                self.patch.append({
                    'titolo': f'disegna_tavolo() assente nel file del gioco '
                              f'— il replay grafico non funziona senza di esso',
                    'codice': genera_builder_da_spec(self.nome_breve, spec),
                })

    # ------------------------------------------------------------------
    def _analizza_gioco_info(self):
        if not self.ha_gioco_info:
            self.bloccanti.append({
                'titolo': 'Manca GIOCO_INFO',
                'codice': textwrap.dedent('''\
                    from core.output_config import OutputConfigBuilder
                    GIOCO_INFO = {
                        "nome":        "S_NomeGioco",
                        "descrizione": "...",
                        "input": [
                            {"chiave": "n_partite",    "tipo": "intero",  "min": 1, "max": 100000, "default": 100},
                            {"chiave": "lookahead_max","tipo": "intero",  "min": 1, "max": 6,       "default": 2},
                        ],
                        "output": (
                            OutputConfigBuilder()
                            .target_valore(0, "Vittoria")
                            .istogramma("Carte rimaste", "Frequenza")
                            .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
                            .build()
                        ),
                    }''')
            })

        if self.tipo == 'S' and self.ha_gioco_info and not self.ha_lookahead_info:
            # controlla se usa 'lookahead' invece di 'lookahead_max'
            src = _src(self.mod)
            if '"lookahead"' in src and '"lookahead_max"' not in src:
                self.patch.append({
                    'titolo': 'GIOCO_INFO usa "lookahead" come chiave input invece di "lookahead_max"',
                    'codice': textwrap.dedent('''\
                        # In GIOCO_INFO["input"], rinominare:
                        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max",
                         "tipo": "intero", "min": 1, "max": 6, "default": 2},
                        # Eliminare la vecchia voce con "chiave": "lookahead"''')
                })

    # ------------------------------------------------------------------
    def _analizza_classe(self):
        if self.gioco_cls is None:
            self.bloccanti.append({
                'titolo': 'Nessuna classe con metodo gioca() trovata',
                'codice': ''
            })
            return

        # Le patch di questa sezione vengono accumulate in ordine logico
        # e poi invertite prima di essere aggiunte a self.patch,
        # così il report le elenca dalla più urgente/strutturale alla più fine.
        _patch_classe: list = []

        # --- mazzo_fisso ---
        if 'mazzo_fisso' not in self.init_params:
            altri = [p for p in self.init_params_ord
                     if p not in ('self','semi','valori','SEMI','VALORI',
                                  'ok_mostra','callback_log','lookahead')]
            extra_params = ', '.join(altri) + (', ' if altri else '')
            _patch_classe.append({
                'titolo': '__init__() manca del parametro mazzo_fisso',
                'codice': textwrap.dedent(f'''\
                    # Aggiungere mazzo_fisso alla firma di __init__:
                    def __init__(self, semi, valori, lookahead=1, mazzo_fisso=None):
                        ...
                        if mazzo_fisso:
                            self.mazzo = list(mazzo_fisso)
                        else:
                            self.mazzo = list(itertools.product(valori, semi))
                            random.shuffle(self.mazzo)
                        self._mazzo_orig = list(self.mazzo)  # ← OBBLIGATORIO''')
            })

        # --- _mazzo_orig ---
        if not self.ha_mazzo_orig:
            _patch_classe.append({
                'titolo': '_mazzo_orig non salvato in __init__()',
                'codice': textwrap.dedent('''\
                    # Aggiungere SUBITO DOPO la creazione del mazzo in __init__():
                    self._mazzo_orig = list(self.mazzo)
                    # Nota: deve essere la copia PRIMA di qualsiasi distribuzione
                    # delle carte nelle strutture di gioco (tableau, basi, ecc.)''')
            })

        # --- stop_check e/o callback_snapshot in gioca() ---
        # Entrambi richiedono la sostituzione integrale di gioca(): una sola patch
        # per evitare di proporre lo stesso metodo due volte.
        manca_stop = 'stop_check'        not in self.gioca_params
        manca_cs   = 'callback_snapshot' not in self.gioca_params
        ha_cp      = 'callback_partita'  in self.gioca_params

        if manca_stop or manca_cs or ha_cp:
            ha_backtrack = any(
                m.startswith('_backtrack') or m.startswith('_bt') or m.startswith('_dfs')
                for m in dir(self.gioco_cls)
            )
            bt_nota = ''
            if ha_backtrack and manca_stop:
                bt_nota = textwrap.dedent('''\
                    # NOTA backtracking: in _backtrack() / _bt() / _dfs() aggiungere
                    # come PRIMA RIGA (salvare stop_check in self prima del loop):
                    #     self._stop_check = stop_check
                    # poi in _backtrack:
                    #     if self._stop_check and self._stop_check(): return ...''')

            spec      = self.tableau_spec or TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
            gioca_gen = genera_gioca_completo(self.gioco_cls, spec or {})
            codice    = gioca_gen + ('\n\n' + bt_nota if bt_nota else '')

            if manca_stop and (manca_cs or ha_cp):
                if ha_cp:
                    titolo = ('gioca() manca di stop_check e usa callback_partita invece di '
                              'callback_snapshot — metodo completo da sostituire')
                else:
                    titolo = ('gioca() manca di stop_check e callback_snapshot '
                              '— metodo completo da sostituire')
            elif manca_stop:
                titolo = 'gioca() manca del parametro stop_check — metodo completo da sostituire'
            elif ha_cp:
                titolo = ('gioca() usa callback_partita invece di callback_snapshot '
                          '— metodo completo da sostituire')
            else:
                titolo = 'gioca() manca di callback_snapshot — metodo completo da sostituire'

            # Emetti solo se effettivamente necessario per questo tipo di gioco
            if manca_stop or ha_cp or self.tipo == 'S' or not self.ha_snapshot_zones:
                _patch_classe.append({
                    'titolo': titolo,
                    'codice': codice,
                })

        # --- lookahead in S_* ---
        if self.tipo == 'S' and 'lookahead' not in self.init_params:
            _patch_classe.append({
                'titolo': 'Gioco S_* senza lookahead in __init__()',
                'codice': textwrap.dedent('''\
                    # Aggiungere lookahead alla firma di __init__():
                    def __init__(self, semi, valori, lookahead=1, mazzo_fisso=None):
                        self.LOOKAHEAD = max(1, lookahead)
                        ...
                    # Aggiungere in GIOCO_INFO["input"]:
                    {"chiave": "lookahead_max", "etichetta": "Look-ahead Max",
                     "tipo": "intero", "min": 1, "max": 6, "default": 2},''')
            })

        # --- S_Canfield: mazzo e lookahead in gioca() (refactoring strutturale) ---
        if 'mazzo' in self.gioca_params and 'lookahead' in self.gioca_params:
            _patch_classe.append({
                'titolo': 'REFACTORING STRUTTURALE: mazzo e lookahead sono parametri di gioca()',
                'codice': textwrap.dedent('''\
                    # Il contratto standard prevede che mazzo e lookahead siano in __init__().
                    # STEP 1 — Modificare __init__():
                    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
                        self.LOOKAHEAD = max(1, lookahead)
                        if mazzo_fisso:
                            self.mazzo = list(mazzo_fisso)
                        else:
                            self.mazzo = list(itertools.product(valori, semi))
                            random.shuffle(self.mazzo)
                        self._mazzo_orig = list(self.mazzo)
                        self.inizializza(self.mazzo)   # ← usa il mazzo interno
                        ...

                    # STEP 2 — Modificare gioca():
                    def gioca(self, stop_check=None, callback_snapshot=None):
                        # Rimuovere i parametri mazzo e lookahead dalla firma.
                        # gioca() usa self.mazzo e self.LOOKAHEAD direttamente.
                        ...

                    # STEP 3 — Modificare inizializza():
                    def inizializza(self, mazzo=None):
                        # Usare self.mazzo se mazzo non è fornito
                        if mazzo is None:
                            mazzo = self.mazzo
                        ...''')
            })

        # --- S_Aces_up: gioca() senza argomenti ---
        if not self.gioca_params and self.tipo == 'S':
            _patch_classe.append({
                'titolo': 'gioca() non accetta argomenti (stop_check, callback_snapshot mancanti)',
                'codice': textwrap.dedent('''\
                    # Aggiungere i parametri standard a gioca():
                    def gioca(self, stop_check=None, callback_snapshot=None):
                        self._stop_check = stop_check   # accessibile nelle funzioni interne
                        ...
                    # Nelle funzioni di backtracking ricorsive (_dfs_turno, risolvi_turno, ecc.):
                    # passare stop_check come argomento o accedere tramite self._stop_check.
                    # PRIMA RIGA di ogni frame ricorsivo:
                    if getattr(self, "_stop_check", None) and self._stop_check():
                        return stato_attuale_valutato''')
            })

        # Inserisci le patch in ordine inverso rispetto all'ordine di rilevamento
        self.patch.extend(reversed(_patch_classe))

    # ------------------------------------------------------------------
    def _analizza_gioca_n(self):
        if not self.ha_gioca_n:
            classe = self.nome_classe
            self.bloccanti.append({
                'titolo': 'Manca gioca_n_partite_gui()',
                'codice': textwrap.dedent(f'''\
                    from core.game_engine import GameEngine, GameResult
                    from giochi.costanti import SEMI, VALORI52

                    def gioca_n_partite_gui(
                        params,
                        callback_partita=None, callback_stat=None,
                        callback_progresso=None, callback_distribuzione=None,
                        callback_mazzo_vinto=None, callback_fine=None,
                        stop_flag=None,
                    ):
                        engine = GameEngine(game_class={classe}, semi=SEMI, valori=VALORI52)
                        engine.run(
                            params=params,
                            callback_partita=callback_partita,
                            callback_stat=callback_stat,
                            callback_progresso=callback_progresso,
                            callback_distribuzione=callback_distribuzione,
                            callback_mazzo_vinto=callback_mazzo_vinto,
                            callback_fine=callback_fine,
                            stop_flag=stop_flag,
                        )

                    # NOTA: gioca() deve restituire GameResult, NON una tupla:
                    #   vittoria  → return GameResult(vinto=True,  valore=0)
                    #   sconfitta → return GameResult(vinto=False, valore=<n_rimaste>)''')
            })
            return

        # ── Patch unica: gioca_n_partite_gui() va sempre sostituita in blocco ──
        # Condizioni che la rendono necessaria (OR):
        #   A) non usa ancora GameEngine
        #   B) stop_flag non viene passato a gioca() come stop_check
        #   C) callback_riga è posizionale (senza default=None)
        try:
            src_n = inspect.getsource(self.mod.gioca_n_partite_gui)
        except Exception:
            src_n = ''

        cond_no_engine  = not self.usa_engine
        cond_stop_flag  = ('stop_flag' in src_n and 'gioca(' in src_n
                           and 'stop_check=stop_flag' not in src_n)
        cond_posizionale = ('callback_riga' in self.gioca_n_params and
                            _param_posizionale(self.mod.gioca_n_partite_gui, 'callback_riga'))

        if cond_no_engine or cond_stop_flag or cond_posizionale:
            classe = self.nome_classe
            src    = _src(self.mod)

            # Motivo sintetico nel titolo
            motivi = []
            if cond_no_engine:
                motivi.append('non usa GameEngine')
            if cond_stop_flag:
                motivi.append('stop_flag non passato a gioca()')
            if cond_posizionale:
                motivi.append('callback_riga posizionale')
            titolo = ('gioca_n_partite_gui() da sostituire in blocco'
                      + f' ({", ".join(motivi)})')

            # generator_fn solo se il mazzo è non standard
            needs_gen = ('VALORI_NO_ASSI' in src or
                         'mazzo da 40'    in src.lower() or
                         'valori40'       in src.lower())
            gen_block = textwrap.dedent('''\


                    # Mazzo non standard — sostituire i ... con la logica specifica:
                    def _genera_mazzo():
                        m = ...
                        random.shuffle(m)
                        return m

                    engine.run(
                        params=params,
                        callback_partita=callback_partita,
                        callback_stat=callback_stat,
                        callback_progresso=callback_progresso,
                        callback_distribuzione=callback_distribuzione,
                        callback_mazzo_vinto=callback_mazzo_vinto,
                        callback_fine=callback_fine,
                        stop_flag=stop_flag,
                        generator_fn=_genera_mazzo,
                    )''') if needs_gen else ''

            self.patch.append({
                'titolo': titolo,
                'codice': textwrap.dedent(f'''\
                    from core.game_engine import GameEngine, GameResult
                    from giochi.costanti import SEMI, VALORI52

                    def gioca_n_partite_gui(
                        params,
                        callback_partita=None, callback_stat=None,
                        callback_progresso=None, callback_distribuzione=None,
                        callback_mazzo_vinto=None, callback_fine=None,
                        stop_flag=None,
                    ):
                        engine = GameEngine(game_class={classe}, semi=SEMI, valori=VALORI52)
                        engine.run(
                            params=params,
                            callback_partita=callback_partita,
                            callback_stat=callback_stat,
                            callback_progresso=callback_progresso,
                            callback_distribuzione=callback_distribuzione,
                            callback_mazzo_vinto=callback_mazzo_vinto,
                            callback_fine=callback_fine,
                            stop_flag=stop_flag,
                        ){gen_block}

                    # NOTA: gioca() deve restituire GameResult, NON una tupla:
                    #   vittoria  → return GameResult(vinto=True,  valore=0)
                    #   sconfitta → return GameResult(vinto=False, valore=<n_rimaste>)''')
            })

    # ------------------------------------------------------------------
    def _analizza_snapshot(self):
        if self.ha_snapshot_zones:
            return  # già nel formato corretto

        # Giochi con callback_partita o callback_snapshot ma formato vecchio
        ha_output_grafico = (
            'callback_partita' in self.gioca_params or
            'callback_snapshot' in self.gioca_params or
            '_snapshot' in _src(self.mod)
        )

        if ha_output_grafico:
            spec = self.tableau_spec or TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
            if not spec:
                spec = _inferisci_tableau_spec(self.gioco_cls) if self.gioco_cls else {}
            self.patch.append({
                'titolo': 'Snapshot non in formato zones/tableau/type — '
                          '_build_snapshot() da sostituire',
                'codice': _genera_build_snapshot_da_attrs(
                    self.nome_breve, self.gioco_cls, spec
                ) if self.gioco_cls else textwrap.dedent('''\
                    # Sostituire il metodo _snapshot() con _build_snapshot():
                    def _build_snapshot(self, label: str = "") -> dict:
                        return {
                            "zones": {
                                "tableau": {
                                    "type": "nome_layout",
                                    "data": {}
                                },
                                "stock": {"data": []},
                                "waste": {"data": []},
                            },
                            "mossa": label,
                        }'''),
            })
            if spec:
                self.patch.append({
                    'titolo': 'disegna_tavolo() da aggiungere al file del gioco',
                    'codice': genera_builder_da_spec(self.nome_breve, spec),
                })

        # Sempre: se _build_snapshot è assente, generala dagli attributi
        if self.gioco_cls and not hasattr(self.gioco_cls, '_build_snapshot'):
            spec = self.tableau_spec or TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
            if not spec:
                spec = _inferisci_tableau_spec(self.gioco_cls)
            # Aggiungila solo se non è già stata aggiunta dalla patch sopra
            titoli = [p['titolo'] for p in self.patch]
            if not any('_build_snapshot' in t and 'sostituire' in t for t in titoli):
                self.patch.append({
                    'titolo': '_build_snapshot() assente — metodo da aggiungere alla classe',
                    'codice': _genera_build_snapshot_da_attrs(
                        self.nome_breve, self.gioco_cls, spec
                    ),
                })
                if spec:
                    self.patch.append({
                        'titolo': 'disegna_tavolo() da aggiungere al file del gioco',
                        'codice': genera_builder_da_spec(self.nome_breve, spec),
                    })

        # Aggiungi patch per tableau_spec mancante in GIOCO_INFO
        if self.gioco_cls and not self.tableau_spec:
            spec = TABLEAU_SPEC_EXAMPLES.get(self.nome_breve)
            if not spec:
                spec = _inferisci_tableau_spec(self.gioco_cls)
            if spec:
                self.patch.append({
                    'titolo': 'tableau_spec assente in GIOCO_INFO — aggiungere per il rendering grafico',
                    'codice': _genera_tableau_spec_patch(self.nome_breve, spec),
                })

    # ------------------------------------------------------------------
    def _analizza_uniformita(self):
        if 'SEMI' in self.init_params or 'VALORI' in self.init_params:
            self.uniformita.append(
                '__init__() usa SEMI/VALORI in maiuscolo. '
                'GameEngine gestisce entrambe le varianti automaticamente. '
                'Per uniformità futura con lo standard S_Piramide/S_Stella, '
                'rinominare in semi/valori (minuscolo).'
            )
        if 'ok_mostra' in self.init_params:
            self.uniformita.append(
                '__init__() ha il parametro ok_mostra. '
                'GameEngine lo passa sempre come False. '
                'Verificare che ok_mostra=False disabiliti qualsiasi print/log diretto '
                '(tutto il log deve passare per callback_log o callback_riga).'
            )

        # --- vittoria deve essere 0 ---
        if self.vittoria_valore != 0:
            self.patch.append({
                'titolo': f'target_valore() dichiara vittoria={self.vittoria_valore!r} '
                          f'— deve essere 0 (convenzione: valore=0 → vittoria)',
                'codice': textwrap.dedent('''\
                    # In GIOCO_INFO["output"]:
                    OutputConfigBuilder()
                    .target_valore(0, "Vittoria")   # ← 0, non altro valore
                    ...
                    # In gioca(), vittoria → GameResult(vinto=True, valore=0)
                    # sconfitta → GameResult(vinto=False, valore=<quantità_rimasta>)''')
            })

        # --- gioca() deve restituire GameResult ---
        if self.gioco_cls and hasattr(self.gioco_cls, 'gioca'):
            try:
                src_gioca = inspect.getsource(self.gioco_cls.gioca)
                tree_gioca = ast.parse(textwrap.dedent(src_gioca))
                usa_game_result = any(
                    (isinstance(n, ast.Call) and
                     isinstance(n.func, ast.Name) and
                     n.func.id == 'GameResult')
                    or
                    (isinstance(n, ast.Call) and
                     isinstance(n.func, ast.Attribute) and
                     n.func.attr == 'GameResult')
                    for n in ast.walk(tree_gioca)
                )
                if not usa_game_result:
                    self.patch.append({
                        'titolo': 'gioca() non restituisce GameResult — '
                                  'sostituire ogni return con GameResult esplicito',
                        'codice': textwrap.dedent('''\
                            from core.game_engine import GameResult

                            # vittoria  → return GameResult(vinto=True,  valore=0)
                            # sconfitta → return GameResult(vinto=False, valore=<n_rimaste>)''')
                    })
            except Exception:
                pass

    # ------------------------------------------------------------------
    def stato(self) -> str:
        if self.bloccanti:
            return 'NON_MIGRABILE'
        if self.patch:
            # Anche se usa_engine=True, se ci sono patch il gioco non è completamente pronto
            return 'PATCH_NECESSARIA'
        if self.usa_engine:
            return 'PRONTO'
        return 'PRONTO_CON_UNIFORMITA'


# =========================================================
# FORMATTAZIONE REPORT
# =========================================================

STATO_LABEL = {
    'PRONTO':               '✅  PRONTO',
    'PRONTO_CON_UNIFORMITA':'✅  PRONTO (solo uniformità opzionale)',
    'PATCH_NECESSARIA':     '🔧  PATCH NECESSARIA',
    'NON_MIGRABILE':        '🚫  BLOCCATO',
}


def _categoria_patch(titolo: str) -> int:
    """
    Assegna una categoria ordinale a una patch in base al titolo.
    0 = patch relative al gioco (import, GIOCO_INFO, gioca(), gioca_n_partite_gui)
    1 = disegno del tavolo (disegna_tavolo)
    """
    t = titolo.lower()
    if 'disegna_tavolo' in t or 'builder' in t:
        return 1
    return 0  # tutto il resto: import, GIOCO_INFO, gioca(), gioca_n_partite_gui


def _deduplicata_e_ordinata(patch: list) -> list:
    """
    Rimuove patch duplicate (stesso titolo, prima occorrenza vince)
    e le riordina in 2 gruppi:
      0 — patch gioco (import, GIOCO_INFO, gioca(), gioca_n_partite_gui)
      1 — disegno del tavolo
    """
    seen = set()
    unica = []
    for p in patch:
        key = p['titolo'].lower()
        if key not in seen:
            seen.add(key)
            unica.append(p)

    gruppi = {0: [], 1: []}
    for p in unica:
        gruppi[_categoria_patch(p['titolo'])].append(p)

    return gruppi[0] + gruppi[1]


_GRUPPO_LABEL = {
    0: '📦  PATCH GIOCO  (import / GIOCO_INFO / gioca() / gioca_n_partite_gui)',
    1: '🎨  DISEGNO DEL TAVOLO DA AGGIUNGERE AL FILE DEL GIOCO',
}


def genera_report(a: AnalisiGioco) -> str:
    sep  = '=' * 64
    sep2 = '─' * 64
    lines = []

    lines += [
        sep,
        f'  {a.nome_breve}  '
        f'[{"S_* con backtracking" if a.tipo == "S" else "D_* deterministico"}]',
        sep,
        f'  Modulo  : {a.modulo_nome}',
        f'  Classe  : {a.nome_classe}',
    ]
    if a.gioco_cls:
        lines.append(f'  __init__: ({", ".join(a.init_params_ord)})')
        lines.append(f'  gioca() : ({", ".join(sorted(a.gioca_params))})')

    # Indicatore vittoria — segnala ⚠ se non è 0 o se gioca() non usa GameResult
    vittoria_ok = (a.vittoria_valore == 0)
    game_result_ok = True
    if a.gioco_cls and hasattr(a.gioco_cls, 'gioca'):
        try:
            src_gr = inspect.getsource(a.gioco_cls.gioca)
            tree_gr = ast.parse(textwrap.dedent(src_gr))
            game_result_ok = any(
                (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                 and n.func.id == 'GameResult')
                or
                (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == 'GameResult')
                for n in ast.walk(tree_gr)
            )
        except Exception:
            game_result_ok = True  # non rilevabile → non segnalare

    v_label = (f'{a.vittoria_valore}'
               if vittoria_ok else f'{a.vittoria_valore}  ⚠  deve essere 0')
    gr_label = '✓ GameResult' if game_result_ok else '⚠  gioca() non usa GameResult'

    lines += [
        f'  Vittoria: res == {v_label}',
        f'  Ritorno : {gr_label}',
        f'  Stato   : {STATO_LABEL.get(a.stato(), a.stato())}',
        '',
    ]

    if a.note:
        lines.append('NOTE')
        for n in a.note:
            lines.append(f'  ℹ  {n}')
        lines.append('')

    # Bloccanti
    if a.bloccanti:
        lines += [sep2, '❌  PROBLEMI BLOCCANTI', sep2]
        for i, b in enumerate(a.bloccanti, 1):
            lines.append(f'\n{i}. {b["titolo"]}')
            if b['codice']:
                lines.append('')
                for rl in b['codice'].split('\n'):
                    lines.append(f'    {rl}')
        lines.append('')

    # ── Arricchimento patch: disegno del tavolo ──────────────────────────────
    # Eseguito PRIMA di _deduplicata_e_ordinata così tutto finisce nel blocco
    # ordinato e deduplicato.
    nome_breve = a.nome_breve
    spec = a.tableau_spec or TABLEAU_SPEC_EXAMPLES.get(nome_breve)
    if not spec and a.gioco_cls:
        spec = _inferisci_tableau_spec(a.gioco_cls)

    nome_key = nome_breve.lower()
    nome_str = nome_breve.replace('S_', '').replace('D_', '')
    titoli_esistenti = {p['titolo'].lower() for p in a.patch}

    if spec:
        # Disegno del tavolo — solo se il file del gioco non ce l'ha
        if (a.mod is None or not _ha_disegno(a.mod)) and not any('disegna_tavolo' in t for t in titoli_esistenti):
            a.patch.append({
                'titolo': 'disegna_tavolo() da aggiungere al file del gioco',
                'codice': genera_builder_da_spec(nome_breve, spec),
            })

    # Patch con codice
    if a.patch:
        patch_ord = _deduplicata_e_ordinata(a.patch)
        gruppo_corrente = -1
        counter = 0
        lines += [sep2, '🔧  PATCH NECESSARIE', sep2]
        for p in patch_ord:
            cat = _categoria_patch(p['titolo'])
            if cat != gruppo_corrente:
                gruppo_corrente = cat
                lines.append('')
                lines.append(_GRUPPO_LABEL[cat])
                lines.append('·' * 64)
            counter += 1
            lines.append(f'\n[PATCH {counter}] {p["titolo"]}')
            if p['codice']:
                lines.append('')
                for rl in p['codice'].split('\n'):
                    lines.append(f'    {rl}')
        lines.append('')

    # Uniformità
    if a.uniformita:
        lines += ['', sep2, '📐  UNIFORMITÀ (opzionale)', sep2]
        for u in a.uniformita:
            lines.append(f'  • {u}')
        lines.append('')

    lines += ['', f'  Generato da tools/migra_giochi.py']
    return '\n'.join(lines)


# =========================================================
# SCRITTURA FILE
# =========================================================

def scrivi_report(a: AnalisiGioco, output_dir: str) -> str:
    os.makedirs(output_dir, exist_ok=True)
    fname = os.path.join(output_dir, f'{a.nome_breve}_migrazione.txt')
    with open(fname, 'w', encoding='utf-8') as f:
        f.write(genera_report(a))
    return fname


def scrivi_riepilogo(analisi: list, output_dir: str) -> str:
    os.makedirs(output_dir, exist_ok=True)
    fname = os.path.join(output_dir, '_riepilogo.txt')
    sep  = '=' * 64
    sep2 = '─' * 64
    lines = [
        sep,
        '  RIEPILOGO MIGRAZIONE — Analizzatore Solitari',
        sep, '',
    ]

    ordine_stati = ['PRONTO', 'PRONTO_CON_UNIFORMITA', 'PATCH_NECESSARIA', 'NON_MIGRABILE']
    per_stato = {}
    for a in analisi:
        per_stato.setdefault(a.stato(), []).append(a)

    for stato in ordine_stati:
        gruppo = per_stato.get(stato, [])
        if not gruppo:
            continue
        lines.append(STATO_LABEL[stato])
        for a in gruppo:
            nb = len(a.bloccanti)
            np = len(a.patch)
            detail = (f'{nb} bloccanti' if nb else '') + (f', {np} patch' if np else '')
            lines.append(f'    {a.nome_breve:<26} [{a.tipo}]  {detail}')
        lines.append('')

    lines += [sep2, 'ORDINE DI MIGRAZIONE CONSIGLIATO', sep2, '']
    lines.append('Fase 1 — S_* con 1 patch (rapidi):')
    for a in analisi:
        if a.tipo == 'S' and a.stato() == 'PATCH_NECESSARIA' and len(a.patch) <= 2:
            lines.append(f'  {a.nome_breve} ({len(a.patch)} patch)')
    lines.append('')
    lines.append('Fase 2 — S_* con refactoring strutturale:')
    for a in analisi:
        if a.tipo == 'S' and a.stato() == 'PATCH_NECESSARIA' and len(a.patch) > 2:
            lines.append(f'  {a.nome_breve} ({len(a.patch)} patch)')
    lines.append('')
    lines.append('Fase 3 — D_* con poche patch (≤3):')
    for a in analisi:
        if a.tipo == 'D' and a.stato() == 'PATCH_NECESSARIA' and len(a.patch) <= 3:
            lines.append(f'  {a.nome_breve} ({len(a.patch)} patch)')
    lines.append('')
    lines.append('Fase 4 — D_* con molte patch o bloccanti:')
    for a in analisi:
        if a.tipo == 'D' and (a.stato() == 'NON_MIGRABILE' or
                               (a.stato() == 'PATCH_NECESSARIA' and len(a.patch) > 3)):
            lines.append(f'  {a.nome_breve} ({len(a.bloccanti)} bloccanti, {len(a.patch)} patch)')
    lines.append('')
    lines.append(f'Report dettagliati in: {output_dir}/')
    with open(fname, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    return fname


# =========================================================
# ENTRY POINT
# =========================================================

def main(moduli=None, solo_report=False, output_dir=None):
    if output_dir is None:
        output_dir = OUTPUT_DIR
    if moduli is None:
        moduli = TUTTI_I_GIOCHI

    analisi = []
    for nome in moduli:
        a = AnalisiGioco(nome)
        a.analizza()
        analisi.append(a)
        print(genera_report(a))
        if not solo_report:
            path = scrivi_report(a, output_dir)
            print(f'  → Scritto: {path}\n')

    if not solo_report and len(analisi) > 1:
        path = scrivi_riepilogo(analisi, output_dir)
        print(f'\n{"="*64}')
        print(f'  Riepilogo: {path}')

    # Genera report libreria
    if not solo_report:
        giochi_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'giochi'
        )
        lib_path = os.path.join(output_dir, 'report_lib.txt')
        if os.path.isdir(giochi_dir):
            genera_report_lib(giochi_dir, lib_path)
            print(f'  Report lib: {lib_path}')

    return analisi




# =========================================================
# REPORT LIBRERIA CONDIVISA
# =========================================================

# Contiene la funzione genera_report_lib() e la scrittura di report_lib.txt


# =========================================================
# ANALISI PATTERN PER IL REPORT LIB
# =========================================================

# Descrizione di ogni funzione lib con i pattern che sostituisce
LIB_FUNZIONI = [

    # ── 1. crea_mazzo ────────────────────────────────────────────────
    {
        'nome':    'crea_mazzo',
        'modulo':  'lib.giochi',
        'firma':   'crea_mazzo(semi, valori, mazzo_fisso=None, filtro_valori=None, moltiplicatore=1)',
        'restituisce': '(mazzo: list, mazzo_orig: list)',
        'descrizione': (
            'Genera un mazzo mescolato da itertools.product(valori, semi) '
            'oppure restituisce mazzo_fisso come lista di tuple. '
            'Restituisce anche _mazzo_orig per il replay.'
        ),
        'pattern_rilevato': [
            'if mazzo_fisso:',
            '    self.mazzo = [tuple(c) for c in mazzo_fisso]',
            'else:',
            '    self.mazzo = list(itertools.product(valori, semi))',
            '    random.shuffle(self.mazzo)',
            'self._mazzo_orig = list(self.mazzo)',
        ],
        'refactoring': (
            '# Prima (in __init__):\n'
            'if mazzo_fisso:\n'
            '    self.mazzo = [tuple(c) for c in mazzo_fisso]\n'
            'else:\n'
            '    self.mazzo = list(itertools.product(VALORI, SEMI))\n'
            '    random.shuffle(self.mazzo)\n'
            'self._mazzo_orig = list(self.mazzo)\n\n'
            '# Dopo:\n'
            'from lib.giochi import crea_mazzo\n'
            'self.mazzo, self._mazzo_orig = crea_mazzo(semi, valori, mazzo_fisso)'
        ),
        'note_speciali': {
            'S_Stella':   'moltiplicatore=2, filtro_valori=lambda v: [x for x in v if x != "A"]',
            'D_Tappeto':  'nessun shuffle (mazzo_fisso obbligatorio in pratica)',
            'S_Piramide': 'mazzo_fisso sempre fornito da GameEngine, nessun else',
        },
        'rilevatore': lambda src: (
            'mazzo_fisso' in src and 'shuffle' in src and
            ('itertools.product' in src or '_mazzo_orig' in src)
        ),
    },

    # ── 2. crea_notevoli / aggiorna_notevoli / emetti_notevoli ───────
    {
        'nome':    'crea_notevoli + aggiorna_notevoli + emetti_notevoli',
        'modulo':  'lib.giochi',
        'firma':   (
            'crea_notevoli(valore_vittoria=0) -> dict\n'
            'aggiorna_notevoli(notevoli, res, mazzo_orig, valore_vittoria=0, maggiore_e_meglio=False)\n'
            'emetti_notevoli(notevoli, callback_mazzo_vinto, mazzo_fisso=None)'
        ),
        'restituisce': 'void / void / void',
        'descrizione': (
            'Il blocco notevoli (init + aggiornamento + emissione) è identico '
            'in tutti i 14 giochi che lo usano, con piccole varianti nel segno '
            'del confronto (< vs >) e nel numero di elementi per partita.'
        ),
        'pattern_rilevato': [
            'notevoli = {"vinta": [None, None], "migliore": [float("inf"), None], "peggiore": [-1, None]}',
            'if res == vittoria and notevoli["vinta"][1] is None:',
            '    notevoli["vinta"] = [res, _mo]',
            'elif res != vittoria:',
            '    if res < notevoli["migliore"][0]: notevoli["migliore"] = [res, _mo]',
            '    if res > notevoli["peggiore"][0]: notevoli["peggiore"] = [res, _mo]',
            'if not _mazzo_fisso and callback_mazzo_vinto:',
            '    if notevoli["vinta"][1] is not None: callback_mazzo_vinto(("vinta", ...))',
        ],
        'refactoring': (
            '# Prima (~15 righe replicate in 14 giochi):\n'
            'notevoli = {"vinta": [None, None], "migliore": [float("inf"), None], "peggiore": [-1, None]}\n'
            '...\n'
            '_mo = list(gioco._mazzo_orig)\n'
            'if res == vittoria and notevoli["vinta"][1] is None:\n'
            '    notevoli["vinta"] = [res, _mo]\n'
            '...\n\n'
            '# Dopo (~4 righe):\n'
            'from lib.giochi import crea_notevoli, aggiorna_notevoli, emetti_notevoli\n'
            'notevoli = crea_notevoli(valore_vittoria)\n'
            '...\n'
            'aggiorna_notevoli(notevoli, res, gioco._mazzo_orig, valore_vittoria)\n'
            '...\n'
            'emetti_notevoli(notevoli, callback_mazzo_vinto, mazzo_fisso)'
        ),
        'note_speciali': {
            'D_Edvige':       'maggiore_e_meglio=True (più mazzetti risolti = meglio)',
            'D_Strappacamicia': 'usa durata invece di res come metrica',
            'D_Tre_a_tre':    'struttura notevoli parzialmente diversa (mazzo_iniziale)',
        },
        'rilevatore': lambda src: 'notevoli' in src and 'migliore' in src,
    },

    # ── 3. stat_dict ──────────────────────────────────────────────────
    {
        'nome':    'stat_dict',
        'modulo':  'lib.giochi',
        'firma':   'stat_dict(esiti, durata, lk_key, valore_vittoria=0) -> dict',
        'restituisce': 'dict con chiavi standard per callback_stat',
        'descrizione': (
            'Il dizionario passato a callback_stat ha sempre le stesse 9 chiavi '
            '(lookahead, n, tempo, vinte, pct_vinte, media, std, vmin, vmax). '
            'Il calcolo con mean/stdev/count è identico in tutti i giochi.'
        ),
        'pattern_rilevato': [
            'vinte = esiti.count(vittoria)',
            'callback_stat({"lookahead": lk, "n": len(esiti), "tempo": durata,',
            '               "vinte": vinte, "pct_vinte": 100*vinte/len(esiti),',
            '               "media": mean(esiti), "std": stdev(esiti) if ... else 0,',
            '               "vmin": min(esiti), "vmax": max(esiti)})',
        ],
        'refactoring': (
            '# Prima:\n'
            'vinte = esiti.count(vittoria)\n'
            'callback_stat({\n'
            '    "lookahead": lk, "n": len(esiti), "tempo": durata,\n'
            '    "vinte": vinte, "pct_vinte": 100*vinte/len(esiti),\n'
            '    "media": mean(esiti), "std": stdev(esiti) if len(esiti)>1 else 0,\n'
            '    "vmin": min(esiti), "vmax": max(esiti),\n'
            '})\n\n'
            '# Dopo:\n'
            'from lib.giochi import stat_dict\n'
            'if callback_stat and esiti:\n'
            '    callback_stat(stat_dict(esiti, durata, lk_key=lk, valore_vittoria=vittoria))'
        ),
        'note_speciali': {
            'D_Edvige':    'manca la chiave "lookahead" (aggiunta con "-")',
            'S_Cavadenti': 'usa f"LK {lk}" come valore lookahead invece di int',
        },
        'rilevatore': lambda src: (
            'callback_stat' in src and 'mean(esiti)' in src and 'stdev' in src
        ),
    },

    # ── 4. build_snapshot ────────────────────────────────────────────
    {
        'nome':    'build_snapshot',
        'modulo':  'lib.giochi',
        'firma':   'build_snapshot(tipo, data, label="") -> dict',
        'restituisce': 'dict nel formato zones/tableau/type',
        'descrizione': (
            'Il formato snapshot zones/tableau/type è identico in tutti i giochi '
            'che lo usano (S_Piramide, S_Stella, D_Carcerato). '
            'Solo "tipo" e "data" cambiano tra un gioco e l\'altro.'
        ),
        'pattern_rilevato': [
            'return {',
            '    "zones": {',
            '        "tableau": {"type": tipo, "data": {...}},',
            '        "stock":   {"data": []},',
            '        "waste":   {"data": []},',
            '    },',
            '    "mossa": label,',
            '}',
        ],
        'refactoring': (
            '# Prima (in ogni _build_snapshot):\n'
            'return {\n'
            '    "zones": {\n'
            '        "tableau": {"type": "stella", "data": {...}},\n'
            '        "stock": {"data": []},\n'
            '        "waste": {"data": []},\n'
            '    },\n'
            '    "mossa": label,\n'
            '}\n\n'
            '# Dopo:\n'
            'from lib.giochi import build_snapshot\n'
            'def _build_snapshot(self, label=""):\n'
            '    return build_snapshot("stella", {\n'
            '        "assi": self.assi, "mazzetti": self.mazzetti,\n'
            '    }, label)'
        ),
        'note_speciali': {
            'D_*_legacy': (
                'I giochi D_* usano ancora il formato {"tipo": ..., "orologio": ...}. '
                'Migrarli al formato zones/tableau richiede anche disegna_tavolo() nel loro file.'
            ),
        },
        'rilevatore': lambda src: '"zones"' in src and '"tableau"' in src,
    },

    # ── 5. crea_snap_fn ───────────────────────────────────────────────
    {
        'nome':    'crea_snap_fn',
        'modulo':  'lib.giochi',
        'firma':   'crea_snap_fn(callback_snapshot, build_fn) -> callable',
        'restituisce': 'callable: _snap(label="") — no-op se callback è None',
        'descrizione': (
            'Il pattern "funzione _snap interna a gioca()" è ripetuto in 9 giochi. '
            'Ogni gioco definisce _snap come def o lambda per evitare i guard '
            '"if callback_partita" sparsi nel codice.'
        ),
        'pattern_rilevato': [
            '# Variante 1 (def):',
            'def _snap(m=""):',
            '    if callback_partita:',
            '        callback_partita(self._snapshot(m))',
            '',
            '# Variante 2 (lambda):',
            '_snap = lambda m="": callback_partita(self._snapshot(m)) if callback_partita else None',
        ],
        'refactoring': (
            '# Prima (def interno a gioca()):\n'
            'def _snap(m=""):\n'
            '    if callback_partita: callback_partita(self._snapshot(m))\n\n'
            '# Dopo (una riga a inizio gioca()):\n'
            'from lib.giochi import crea_snap_fn\n'
            '_snap = crea_snap_fn(callback_snapshot, self._build_snapshot)'
        ),
        'note_speciali': {
            'D_Orologio': '_snap accetta un argomento "pescata" extra → non sostituibile direttamente',
        },
        'rilevatore': lambda src: (
            ('def _snap' in src or '_snap = lambda' in src) and
            ('callback_partita' in src or 'callback_snapshot' in src)
        ),
    },

    # ── 6. bt_cache_check / bt_cache_store ───────────────────────────
    {
        'nome':    'bt_cache_check + bt_cache_store',
        'modulo':  'lib.giochi',
        'firma':   (
            'bt_cache_check(cache, key, depth, valuta_fn, *args) -> (trovato, valore)\n'
            'bt_cache_store(cache, key, valore, max_size=50_000)'
        ),
        'restituisce': 'bool, Any / void',
        'descrizione': (
            'Il pattern check-cache + store-with-autoclean è identico '
            'in S_Piramide e riproducibile negli altri giochi con backtracking.'
        ),
        'pattern_rilevato': [
            'key = self._hash_stato(pir, pozzo)',
            'if key in self._cache:',
            '    return self._cache[key]',
            '...',
            'self._cache[key] = best',
            'if len(self._cache) > 50000:',
            '    self._cache.clear()',
        ],
        'refactoring': (
            '# Prima:\n'
            'key = self._hash_stato(pir, pozzo)\n'
            'if key in self._cache: return self._cache[key]\n'
            'if depth <= 0: return self._valuta_stato(pir)\n'
            '...\n'
            'self._cache[key] = best\n'
            'if len(self._cache) > 50000: self._cache.clear()\n\n'
            '# Dopo:\n'
            'from lib.giochi import bt_cache_check, bt_cache_store\n'
            'key = self._hash_stato(pir, pozzo)\n'
            'trovato, val = bt_cache_check(self._cache, key, depth, self._valuta_stato, pir)\n'
            'if trovato: return val\n'
            '...\n'
            'bt_cache_store(self._cache, key, best)'
        ),
        'note_speciali': {
            'S_Piramide': 'unico gioco con cache attiva e hash_stato esplicito',
            'S_Cavadenti':   '_stato_hash() esiste ma la cache è su (stato, mossa) non su stato',
            'S_Coppie':      'usa self._cache ma con clear() manuale nel while True',
        },
        'rilevatore': lambda src: (
            '_cache' in src and ('_hash_stato' in src or '_stato_hash' in src or
            'key in self._cache' in src)
        ),
    },
]


def _analizza_tutti_i_giochi(giochi_dir: str) -> dict:
    """Carica tutti i sorgenti dei giochi e ne rileva i pattern."""
    risultati = {}
    for fname in sorted(os.listdir(giochi_dir)):
        if not fname.endswith('.py') or fname in ('__init__.py', 'costanti.py'):
            continue
        path = os.path.join(giochi_dir, fname)
        with open(path, encoding='utf-8') as f:
            src = f.read()
        risultati[fname[:-3]] = src
    return risultati


def _conta_linee_eliminabili(src: str, funz: dict) -> int:
    """Stima le righe eliminate applicando il refactoring della funzione."""
    pattern = funz['pattern_rilevato']
    # Conta le righe del pattern che compaiono effettivamente nel sorgente
    presenti = sum(1 for p in pattern if p.strip() and p.strip() in src)
    return presenti * 2  # stima conservativa


def genera_report_lib(giochi_dir: str, output_path: str) -> str:
    """
    Analizza tutti i giochi e genera report_lib.txt con:
    - tabella di presenza di ogni pattern per gioco
    - analisi quantitativa (righe duplicate stimate)
    - proposta di refactoring con codice pronto
    - struttura suggerita di lib/giochi.py
    """
    sorgenti = _analizza_tutti_i_giochi(giochi_dir)
    nomi_giochi = sorted(sorgenti.keys())

    sep  = '=' * 70
    sep2 = '─' * 70
    lines = []

    lines += [
        sep,
        '  REPORT LIBRERIA CONDIVISA — lib/giochi.py',
        '  Analisi dei pattern duplicati in tutti i giochi',
        sep,
        '',
        'Obiettivo: estrarre in lib/giochi.py le funzioni riutilizzabili,',
        'eliminando circa 300-400 righe di codice duplicato.',
        '',
        'Struttura proposta:',
        '    lib/',
        '    ├── __init__.py',
        '    └── giochi.py      ← funzioni condivise',
        '',
    ]

    # ─── SEZIONE 1: TABELLA PRESENZA PATTERN ────────────────────────
    lines += [sep2, '1. PRESENZA DEI PATTERN PER GIOCO', sep2, '']

    # Header tabella (abbreviazioni giochi)
    abbrev = {n: n.replace('D_', 'D').replace('S_', 'S') for n in nomi_giochi}
    col_w = 22
    header_giochi = '  '.join(f"{abbrev[n][:14]:<14}" for n in nomi_giochi)
    lines.append(f"{'Pattern':<36}  {header_giochi}")
    lines.append('─' * (36 + 2 + len(header_giochi)))

    for funz in LIB_FUNZIONI:
        nome_fn = funz['nome'][:34]
        presenza = []
        for n in nomi_giochi:
            src = sorgenti[n]
            ha = funz['rilevatore'](src)
            presenza.append('✓' if ha else '·')
        riga_giochi = '  '.join(f"{p:<14}" for p in presenza)
        lines.append(f"{nome_fn:<36}  {riga_giochi}")

    lines.append('')
    lines.append('Legenda: ✓ = pattern presente  · = assente')
    lines.append('')

    # ─── SEZIONE 2: ANALISI QUANTITATIVA ────────────────────────────
    lines += ['', sep2, '2. STIMA LINEE DUPLICATE', sep2, '']

    totale_righe_dup = 0
    for funz in LIB_FUNZIONI:
        presenti_in = [n for n in nomi_giochi if funz['rilevatore'](sorgenti[n])]
        n_giochi = len(presenti_in)
        if n_giochi == 0:
            continue
        # Stima: pattern_rilevato ha N righe, ripetuto in M giochi
        n_righe_pattern = len([p for p in funz['pattern_rilevato'] if p.strip()])
        righe_dup = n_righe_pattern * n_giochi
        righe_lib = n_righe_pattern + 2   # def + docstring compatta
        risparmio = righe_dup - righe_lib - n_giochi  # -1 per import per gioco
        totale_righe_dup += risparmio

        lines.append(f"  {funz['nome']}")
        lines.append(f"    Presente in {n_giochi} giochi: {', '.join(presenti_in)}")
        lines.append(f"    Righe pattern: ~{n_righe_pattern}  ×  {n_giochi} giochi  = ~{righe_dup} righe duplicate")
        lines.append(f"    Dopo lib: ~{righe_lib} (lib) + {n_giochi} (import) = risparmio ~{max(0,risparmio)} righe")
        lines.append('')

    lines.append(f"  RISPARMIO TOTALE STIMATO: ~{totale_righe_dup} righe eliminate")
    lines.append('')

    # ─── SEZIONE 3: SCHEDA PER OGNI FUNZIONE ────────────────────────
    lines += ['', sep2, '3. SCHEDE DI REFACTORING', sep2]

    for i, funz in enumerate(LIB_FUNZIONI, 1):
        presenti_in = [n for n in nomi_giochi if funz['rilevatore'](sorgenti[n])]
        lines += ['', f'[{i}] {funz["nome"]}', '    ' + '─' * 60]
        lines.append(f'    Modulo : from {funz["modulo"]} import {funz["nome"].split("+")[0].strip()}')
        lines.append(f'    Firma  : {funz["firma"]}')
        lines.append(f'    Ritorna: {funz["restituisce"]}')
        lines.append(f'    Giochi : {", ".join(presenti_in) if presenti_in else "nessuno"}')
        lines.append('')
        lines.append('    Descrizione:')
        for row in textwrap.wrap(funz['descrizione'], 64):
            lines.append(f'      {row}')
        lines.append('')
        lines.append('    Pattern attuale (ripetuto in ogni gioco):')
        for p in funz['pattern_rilevato']:
            lines.append(f'      {p}')
        lines.append('')
        lines.append('    Refactoring proposto:')
        for row in funz['refactoring'].split('\n'):
            lines.append(f'      {row}')
        if funz.get('note_speciali'):
            lines.append('')
            lines.append('    Note per giochi specifici:')
            for gioco, nota in funz['note_speciali'].items():
                for row in textwrap.wrap(f'{gioco}: {nota}', 60):
                    lines.append(f'      {row}')
        lines.append('')

    # ─── SEZIONE 4: STRUTTURA lib/giochi.py ────────────────────────
    lines += ['', sep2, '4. STRUTTURA DI lib/giochi.py', sep2, '']
    lines.append(textwrap.dedent('''\
    # lib/giochi.py
    """
    Libreria condivisa per i solitari dell\'Analizzatore.
    """
    import itertools, random, time
    from statistics import mean, stdev
    from typing import Callable, Optional, Any

    # ── 1. Generazione mazzo ──────────────────────────────────────────
    def crea_mazzo(semi, valori, mazzo_fisso=None,
                   filtro_valori=None, moltiplicatore=1):
        ...

    # ── 2. Notevoli ───────────────────────────────────────────────────
    def crea_notevoli(valore_vittoria=0): ...
    def aggiorna_notevoli(notevoli, res, mazzo_orig,
                          valore_vittoria=0, maggiore_e_meglio=False): ...
    def emetti_notevoli(notevoli, callback_mazzo_vinto, mazzo_fisso=None): ...

    # ── 3. Statistiche ────────────────────────────────────────────────
    def stat_dict(esiti, durata, lk_key, valore_vittoria=0) -> dict: ...

    # ── 4. Snapshot ───────────────────────────────────────────────────
    def build_snapshot(tipo, data, label="") -> dict: ...
    def crea_snap_fn(callback_snapshot, build_fn) -> callable: ...

    # ── 5. Backtracking ───────────────────────────────────────────────
    def bt_cache_check(cache, key, depth, valuta_fn, *args): ...
    def bt_cache_store(cache, key, valore, max_size=50_000): ...
    '''))

    # ─── SEZIONE 5: PIANO DI MIGRAZIONE ─────────────────────────────
    lines += ['', sep2, '5. PIANO DI MIGRAZIONE', sep2, '']
    lines.append(textwrap.dedent('''\
    Ordine consigliato (dal meno al più invasivo):

    Fase A — Nessuna modifica ai giochi esistenti (lib pronta, GameEngine la usa)
      1. Creare lib/__init__.py (vuoto)
      2. Creare lib/giochi.py con tutte le funzioni (vedi sezione 4)
      3. Aggiornare core/game_engine.py per usare:
           aggiorna_notevoli(), emetti_notevoli(), stat_dict()
         → I giochi già migrati (S_Stella, S_Piramide, D_Carcerato)
           beneficiano automaticamente senza modifiche.

    Fase B — Migrazione giochi uno alla volta (basso rischio)
      Per ogni gioco in ordine di semplicità:
      4. D_Serpentone, D_Strigoli, D_Otto, D_Tappeto  → crea_mazzo + crea_snap_fn
      5. S_Cavadenti, S_Coppie                         → crea_mazzo + build_snapshot
      6. S_Canfield, D_Orologio                        → crea_snap_fn parziale

    Fase C — Refactoring avanzato (richiede test)
      7. S_Piramide                                 → bt_cache_check/store
      8. Giochi con ok_mostra → rimuovere ok_mostra, usare crea_snap_fn

    Verifica dopo ogni fase:
      python -m tools.migra_giochi  → tutti i giochi restano PRONTO
    '''))

    lines += ['', f'  Generato da tools/migra_giochi.py — report_lib']

    contenuto = '\n'.join(lines)
    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(contenuto)
    return output_path


if __name__ == '__main__':
    args = sys.argv[1:]
    solo_report = '--solo-report' in args
    args = [a for a in args if a != '--solo-report']
    main(moduli=args if args else None, solo_report=solo_report)
