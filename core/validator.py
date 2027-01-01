"""
core/validator.py
=================
Validazione dei file gioco, usata dalla GUI quando si seleziona un gioco.

Produce due liste:
  errors   — problemi bloccanti che impediscono l'avvio del gioco
  warnings — deviazioni dalla struttura comune

Gli errori bloccanti sono quelli senza cui GameEngine non può far girare il
gioco (GIOCO_INFO incompleto, classe senza gioca(), mazzo_fisso o stop_check
mancanti, gioca_n_partite_gui assente, modulo non importabile).

Gli avvisi sono i controlli statici di tools/verifica_struttura.py, cioè le
stesse regole della struttura comune (tutorials/tutorial_struttura_comune.docx)
che tools/correggi_giochi.py sa correggere. Le regole stanno quindi in un solo
posto: se cambia lo standard, va cambiato solo tools/verifica_struttura.py.
"""
import ast
import inspect
import os
import sys
import argparse
from core.lingua import tr

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


# =============================================================================
# UTIL — rilevamento file
# =============================================================================

def is_game_file(filename: str) -> bool:
    return filename.startswith("D_") or filename.startswith("S_")


def get_files_from_path(path: str) -> list:
    path = os.path.abspath(path)
    if not os.path.exists(path):
        print(tr("Percorso non valido: {path}", path=path))
        sys.exit(1)
    if os.path.isfile(path):
        return [path]
    files = []
    for root, _, filenames in os.walk(path):
        for f in filenames:
            if f.endswith(".py") and is_game_file(f):
                files.append(os.path.join(root, f))
    return sorted(files)


# =============================================================================
# ANALISI AST — visitatore di base
# =============================================================================

class Analyzer(ast.NodeVisitor):
    def __init__(self):
        self.functions      = {}
        self.classes        = {}
        self.calls          = []
        self.instantiations = []
        self.assignments    = {}
        self.gioco_info     = False

    def visit_Assign(self, node):
        for t in node.targets:
            if isinstance(t, ast.Name):
                self.assignments[t.id] = node
                if t.id == "GIOCO_INFO":
                    self.gioco_info = True
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        self.functions[node.name] = node
        self.generic_visit(node)

    def visit_ClassDef(self, node):
        methods = {
            n.name: n
            for n in node.body
            if isinstance(n, ast.FunctionDef)
        }
        self.classes[node.name] = {"node": node, "methods": methods}
        self.generic_visit(node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name):
            self.calls.append(("func", node.func.id, node))
            self.instantiations.append((node.func.id, node))
        elif isinstance(node.func, ast.Attribute):
            obj = node.func.value.id if isinstance(node.func.value, ast.Name) else None
            self.calls.append(("method", node.func.attr, obj, node))
        self.generic_visit(node)


# =============================================================================
# HELPER — introspezione runtime
# =============================================================================

def _firma(fn) -> set:
    try:
        return set(inspect.signature(fn).parameters) - {"self"}
    except Exception:
        return set()


def _classi_proprie(mod) -> list:
    """Classi definite nel modulo stesso (non importate)."""
    return [
        obj
        for _, obj in inspect.getmembers(mod, inspect.isclass)
        if obj.__module__ == mod.__name__
    ]


# =============================================================================
# VALIDAZIONE PRINCIPALE
# =============================================================================

def validate_file(filepath: str):
    """
    Restituisce (errors, warnings) per il file gioco indicato.
    errors   = problemi bloccanti
    warnings = deviazioni dalla struttura comune (tools/verifica_struttura.py)
    """
    with open(filepath, "r", encoding="utf-8") as f:
        source = f.read()

    tree     = ast.parse(source)
    analyzer = Analyzer()
    analyzer.visit(tree)

    errors   = []
    warnings = []

    fname_base = os.path.basename(filepath)
    nome_breve = fname_base[:-3] if fname_base.endswith(".py") else fname_base
    tipo       = nome_breve[0] if nome_breve else "?"   # "S" o "D"

    # ── A) Import del modulo
    try:
        from core import giochi_installati
        mod = giochi_installati.esegui(filepath, "_val_tmp")
    except Exception as exc:
        errors.append(tr("Impossibile importare il modulo: {errore}", errore=exc))
        _analisi_ast_fallback(analyzer, source, tipo, errors, warnings)
        return errors, warnings

    # ── B) GIOCO_INFO
    info = getattr(mod, "GIOCO_INFO", None)
    if not isinstance(info, dict):
        errors.append(tr("GIOCO_INFO mancante"))
    else:
        for k in ["nome", "descrizione", "input", "output"]:
            if k not in info:
                errors.append(tr("GIOCO_INFO manca '{k}'", k=k))
        for i, p in enumerate(info.get("input", [])):
            if "chiave" not in p:
                errors.append(tr("input[{i}] manca 'chiave'", i=i))
            if "tipo" not in p:
                errors.append(tr("input[{i}] manca 'tipo'", i=i))
            if p.get("tipo") == "scelta" and "opzioni" not in p:
                errors.append(tr("input[{i}] (scelta) senza opzioni", i=i))
        out = info.get("output")
        if out is not None and not hasattr(out, "vittoria"):
            errors.append(tr("GIOCO_INFO: output non valido (manca vittoria)"))

    # ── C) Classe di gioco
    gioco_cls = next((c for c in _classi_proprie(mod) if hasattr(c, "gioca")), None)
    if gioco_cls is None:
        errors.append(tr("Nessuna classe con metodo 'gioca'"))
    else:
        if "mazzo_fisso" not in _firma(gioco_cls.__init__):
            errors.append(
                tr("{name}.__init__() manca di 'mazzo_fisso' "
                   "(necessario per il replay dei mazzi notevoli)", name=gioco_cls.__name__)
            )
        if "stop_check" not in _firma(gioco_cls.gioca):
            errors.append(
                tr("{name}.gioca() manca di 'stop_check' "
                   "— il pulsante Stop non funzionera'", name=gioco_cls.__name__)
            )

    # ── D) gioca_n_partite_gui
    if not callable(getattr(mod, "gioca_n_partite_gui", None)):
        errors.append(tr("gioca_n_partite_gui() mancante"))

    # ── E) Struttura comune (solo se il gioco è avviabile)
    if not errors:
        try:
            from tools.verifica_struttura import controlli_statici
            warnings.extend(controlli_statici(nome_breve, mod, source))
        except Exception as exc:
            warnings.append(tr("Controllo della struttura comune non riuscito: {errore!r}", errore=exc))

    return errors, warnings


# =============================================================================
# FALLBACK — analisi puramente AST quando il modulo non puo' essere importato
# =============================================================================

def _analisi_ast_fallback(analyzer, source, tipo, errors, warnings):
    if not analyzer.gioco_info:
        errors.append(tr("GIOCO_INFO mancante (rilevato via AST)"))
    if not any("gioca" in cdata["methods"] for cdata in analyzer.classes.values()):
        errors.append(tr("Nessuna classe con metodo 'gioca' (rilevato via AST)"))
    if "gioca_n_partite_gui" not in analyzer.functions:
        errors.append(tr("gioca_n_partite_gui() mancante (rilevato via AST)"))
    if "mazzo_fisso" not in source:
        errors.append(tr("'mazzo_fisso' non trovato nel sorgente (AST)"))
    if "stop_check" not in source:
        errors.append(tr("'stop_check' non trovato nel sorgente (AST)"))


# =============================================================================
# OUTPUT
# =============================================================================

def format_results(results) -> str:
    lines = []
    for filename, errors, warnings in results:
        lines.append(filename)
        if not errors and not warnings:
            lines.append(tr("  OK"))
        for e in errors:
            lines.append(tr("  ERRORE: {errore}", errore=e))
        for w in warnings:
            lines.append(tr("  AVVISO: {w}", w=w))
        lines.append("")
    return "\n".join(lines)


# =============================================================================
# MAIN (uso da riga di comando)
# =============================================================================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="File o directory")
    parser.add_argument("-o", "--output", help="File output")
    parser.add_argument("--no-console", action="store_true")
    args = parser.parse_args()

    files   = get_files_from_path(args.path)
    results = []
    games_methods_map = {}

    for f in files:
        errors, warnings = validate_file(f)
        results.append((os.path.basename(f), errors, warnings))

        with open(f, "r", encoding="utf-8") as fobj:
            tree = ast.parse(fobj.read())
            a    = Analyzer()
            a.visit(tree)
            game_methods = []
            for cname, cdata in a.classes.items():
                if "gioca" in cdata["methods"]:
                    game_methods.extend(cdata["methods"].keys())
            if game_methods:
                games_methods_map[os.path.basename(f)] = sorted(set(game_methods))

    output = format_results(results)

    extra = ["\n=========================", "METODI PER GIOCO", "========================="]
    for game, methods in games_methods_map.items():
        extra.append(f"{game}: {', '.join(methods)}")

    extra.extend([
        "\n=========================", "GIOCHI CON METODI IDENTICI", "========================="
    ])
    grouped = {}
    for game, methods in games_methods_map.items():
        key = tuple(methods)
        grouped.setdefault(key, []).append(game)
    for methods, games in grouped.items():
        if len(games) > 1:
            extra.append(f"Metodi condivisi ({len(methods)}): {', '.join(methods)}")
            for g in games:
                extra.append(f"  - {g}")

    output += "\n".join(extra) + "\n"

    if not args.no_console:
        print(output)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output)


if __name__ == "__main__":
    main()
