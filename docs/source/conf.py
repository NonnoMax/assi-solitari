# -- Path setup --------------------------------------------------------------

import importlib.util
import os
import re
import sys
sys.path.insert(0, os.path.abspath('../../'))

# -- Project information -----------------------------------------------------

from core import info_app  # noqa: E402  (nome, versione e autore: unica fonte)

project = info_app.NOME
copyright = f'{info_app.ANNO}, {info_app.AUTORE}'
author = info_app.AUTORE
release = info_app.VERSIONE

# -- General configuration ---------------------------------------------------

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.napoleon',
    'sphinx.ext.viewcode',
    'sphinx.ext.graphviz',      # diagrammi (serve il programma «dot» di Graphviz)
    'myst_parser',              # aggiunto: legge file .md come sorgenti
]

# -- Sorgenti accettate ------------------------------------------------------
# Necessario quando si usano sia .rst che .md nello stesso progetto.

source_suffix = {
    '.rst': 'restructuredtext',
    '.md':  'markdown',
}

templates_path = ['_templates']

# -- Lingua ------------------------------------------------------------------
# GUIDA_LINGUA=en genera la guida in inglese (in docs/build/html/en, vedi Makefile), con le
# traduzioni di lingue/guida_en.json. Le note per chi sviluppa restano solo in italiano.

language = os.environ.get('GUIDA_LINGUA') or 'it'
SOLO_ITALIANO = ['architettura', 'nuovo_gioco', 'meccanismi_bt', 'wizard_sviluppo',
                 'modules', 'core', 'giochi', 'main', 'ui']
# i capitoli sugli algoritmi (cartella algoritmi/), anche loro solo in italiano
SOLO_ITALIANO += ['algoritmi/' + f[:-3] for f in sorted(os.listdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'algoritmi')))
                  if f.endswith('.md')]
exclude_patterns = [] if language == 'it' else [p + '.*' for p in SOLO_ITALIANO]
gettext_compact = 'guida'           # un elenco solo per tutte le pagine
locale_dirs = [os.path.abspath('../build/locale')]


def _prepara_traduzioni():
    """Scrive per Sphinx, in docs/build/locale, le traduzioni di lingue/guida_<lingua>.json."""
    import json
    from babel.messages.catalog import Catalog
    from babel.messages.mofile import write_mo
    elenco = Catalog(locale=language)
    with open(os.path.abspath(f'../../lingue/guida_{language}.json'), encoding='utf-8') as f:
        for testo, tradotto in json.load(f).items():
            if tradotto:
                elenco.add(testo, tradotto)
    cartella = os.path.join(locale_dirs[0], language, 'LC_MESSAGES')
    os.makedirs(cartella, exist_ok=True)
    with open(os.path.join(cartella, 'guida.mo'), 'wb') as f:
        write_mo(f, elenco)


if language != 'it':
    _prepara_traduzioni()

# I file docs/sviluppo/*.md si rimandano tra loro con link a file .md, che nelle pagine incluse
# da wizard_sviluppo.md non esistono come documenti: non sono errori.
suppress_warnings = ['myst.xref_missing']
if language != 'it':
    suppress_warnings.append('toc.excluded')

# -- Mock imports ------------------------------------------------------------
# Permette ad autodoc di importare i moduli anche senza PyQt6 installato
# nell'ambiente Sphinx (es. CI, Read the Docs, macchine senza display).
# Aggiungere qui qualsiasi altra dipendenza non-pura-Python se necessario.

# Se PyQt6 c'è si usa quello vero: con i finti alcuni moduli di ui/ non si caricano.

autodoc_mock_imports = [] if importlib.util.find_spec('PyQt6') else [
    'PyQt6',
    'PyQt6.QtCore',
    'PyQt6.QtWidgets',
    'PyQt6.QtGui',
]

# -- Autodoc settings --------------------------------------------------------

autodoc_default_options = {
    'members': True,
    'undoc-members': False,
    'show-inheritance': True,
}

autodoc_typehints = "none"
autodoc_member_order = "bysource"
autodoc_inherit_docstrings = False

# -- PyQt SIGNAL FIX ---------------------------------------------------------

def process_qt_signals(app, what, name, obj, options, lines):
    """
    Trasforma i pyqtSignal in docstring valide per Sphinx
    evitando errori docutils.
    """
    if what == "attribute":
        tname = type(obj).__name__

        if tname in ("pyqtSignal", "pyqtBoundSignal"):
            lines.clear()
            lines.append(f"Segnale Qt: ``{name}``")
            lines.append("")
            lines.append("Segnale emesso dalla classe.")
            lines.append("")
            lines.append("Nota: vedere la docstring della classe per dettagli sugli argomenti.")


def senza_note_per_chi_sviluppa(app, docname, testo):
    """Nelle altre lingue toglie dall'indice la parte «Per chi sviluppa», che è l'ultima."""
    if language != 'it' and docname == 'index':
        testo[0] = testo[0][:testo[0].rindex('.. toctree::')]


def modello_della_descrizione(app, albero):
    """Nella pagina del formato il modello della descrizione è un blocco, che Sphinx non traduce: i nomi
    delle voci restano in italiano (si scrivono così), le spiegazioni si prendono da quelle del wizard."""
    if language == 'it' or app.env.docname != 'wizard_formato':
        return
    import json
    from docutils import nodes
    with open(os.path.join(app.srcdir, '..', '..', 'lingue', f'{language}.json'), encoding='utf-8') as f:
        testi = json.load(f)
    for blocco in albero.findall(nodes.literal_block):
        if not blocco.astext().startswith('1. Tipo mazzo'):
            continue
        righe = []
        for riga in blocco.astext().split('\n'):
            nome, punti, spiegazione = riga.partition(': ')
            tradotta = testi.get(spiegazione.rstrip('.')) or testi.get(spiegazione) or spiegazione
            righe.append(nome + punti + tradotta.rstrip('.') + ('.' if punti else ''))
        blocco.children = [nodes.Text('\n'.join(righe))]
        blocco.rawsource = blocco.astext()


def pagina_italiana(app, env, nodo, contenuto):
    """Il collegamento a una pagina che c'è solo in italiano porta alla guida italiana."""
    if language != 'it' and nodo.get('reftype') == 'doc' and nodo['reftarget'] in SOLO_ITALIANO:
        from docutils import nodes
        titolo = {'wizard_sviluppo': 'Wizard: developer notes (in Italian)'}.get(nodo['reftarget'], nodo['reftarget'])
        return nodes.reference('', titolo, refuri=f"../{nodo['reftarget']}.html", internal=False)


def collegamento_altra_lingua(app, pagename, templatename, context, doctree):
    """Per _templates/layout.html: la stessa pagina nell'altra lingua, o l'inizio se non c'è."""
    def indirizzo(pagina):
        if pagina in SOLO_ITALIANO or not app.env.found_docs or pagina not in app.env.found_docs:
            pagina = 'index'
        su = '../' * pagename.count('/')
        return f"{su}{'en/' if language == 'it' else '../'}{pagina}.html"
    context['altra_lingua'] = indirizzo


def titoli_dei_moduli_in_italiano(app, docname, source):
    """Le pagine dei moduli hanno i titoli inglesi di sphinx-apidoc: si traducono qui,
    perché tools/installa_gioco.py riconosce le sezioni di giochi.rst da quei titoli."""
    if docname not in ('core', 'giochi', 'main', 'ui'):
        return

    def traduci(m):
        titolo = m.group(1).replace('Submodules', 'Sottomoduli').replace(
            'Module contents', 'Contenuto del pacchetto')
        titolo = re.sub(r'^(\S+) module$', r'Modulo \1', titolo)
        titolo = re.sub(r'^(\S+) package$', r'Pacchetto \1', titolo)
        return f'{titolo}\n{m.group(2) * len(titolo)}\n'

    source[0] = re.sub(r'^(\S.*)\n([=-])\2+\n', traduci, source[0], flags=re.MULTILINE)


def setup(app):
    app.connect("autodoc-process-docstring", process_qt_signals)
    app.connect("source-read", senza_note_per_chi_sviluppa)
    app.connect("source-read", titoli_dei_moduli_in_italiano)
    app.connect("doctree-read", modello_della_descrizione)
    app.connect("missing-reference", pagina_italiana)
    app.connect("html-page-context", collegamento_altra_lingua)

# -- HTML output -------------------------------------------------------------

html_theme = 'sphinx_rtd_theme'
html_title = (f'Guida di {info_app.NOME} {info_app.VERSIONE}' if language == 'it'
              else f'Solitaire Analyzer {info_app.VERSIONE} guide')
if language != 'it':
    project = 'Solitaire Analyzer'
html_static_path = ['_static']
html_copy_source = False      # niente «Visualizza sorgente pagina»
# larghezza.css: pagina e tabelle si adattano alla finestra, senza scorrere di lato
html_css_files = ['larghezza.css']

# compatibilità vecchie versioni
master_doc = 'index'
