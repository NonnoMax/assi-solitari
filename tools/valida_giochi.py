import ast
import os
import sys
import argparse


# =========================
# UTIL
# =========================

def is_game_file(filename):
    return (
        filename.startswith("D_")
        or filename.startswith("S_")
        or filename == "costanti.py"
    )


def get_files_from_path(path):
    path = os.path.abspath(path)

    if not os.path.exists(path):
        print(f"Percorso non valido: {path}")
        sys.exit(1)

    if os.path.isfile(path):
        return [path]

    files = []
    for root, _, filenames in os.walk(path):
        for f in filenames:
            if f.endswith(".py") and is_game_file(f):
                files.append(os.path.join(root, f))

    return sorted(files)


# =========================
# ANALISI AST
# =========================

class Analyzer(ast.NodeVisitor):
    def __init__(self):
        self.functions = {}
        self.classes = {}
        self.calls = []
        self.instantiations = []
        self.assignments = {}
        self.gioco_info = False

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
        methods = {}
        for n in node.body:
            if isinstance(n, ast.FunctionDef):
                methods[n.name] = n

        self.classes[node.name] = {
            "node": node,
            "methods": methods
        }

        self.generic_visit(node)

    def visit_Call(self, node):
        # funzione semplice
        if isinstance(node.func, ast.Name):
            self.calls.append(("func", node.func.id, node))

        # metodo oggetto.metodo()
        elif isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name):
                obj = node.func.value.id
            else:
                obj = None

            self.calls.append(("method", node.func.attr, obj, node))

        # istanziazione classe
        if isinstance(node.func, ast.Name):
            self.instantiations.append((node.func.id, node))

        self.generic_visit(node)


# =========================
# VALIDAZIONE
# =========================

def validate_file(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        source = f.read()

    tree = ast.parse(source)
    analyzer = Analyzer()
    analyzer.visit(tree)

    errors = []
    warnings = []

    # ---------------------
    # GIOCO_INFO
    # ---------------------
    if not analyzer.gioco_info:
        warnings.append("GIOCO_INFO mancante")

    # ---------------------
    # OUTPUT CONFIG
    # ---------------------
    # Verifica che GIOCO_INFO contenga il campo "output" con un OutputConfig valido
    try:
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location("_mod_tmp", filepath)
        _mod  = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        _info = getattr(_mod, "GIOCO_INFO", {})
        _out  = _info.get("output")
        if _out is None:
            warnings.append("GIOCO_INFO[\"output\"] mancante — aggiungere OutputConfigBuilder")
        elif not hasattr(_out, "vittoria"):
            warnings.append("GIOCO_INFO[\"output\"] non è un OutputConfig valido")
        if "input" not in _info and "parametri" not in _info:
            warnings.append("GIOCO_INFO[\"input\"] mancante")
    except Exception:
        pass  # errori di import già catturati sopra

    # ---------------------
    # CLASSI CON GIOCA
    # ---------------------
    classes_with_gioca = []

    for cname, cdata in analyzer.classes.items():
        if "gioca" in cdata["methods"]:
            classes_with_gioca.append(cname)

    if not classes_with_gioca:
        errors.append("Nessuna classe con metodo 'gioca' trovata")

    # ---------------------
    # ISTANZIAZIONE
    # ---------------------
    instantiated_classes = [c[0] for c in analyzer.instantiations]

    valid_classes = [
        c for c in classes_with_gioca
        if c in instantiated_classes
    ]

    if not valid_classes and classes_with_gioca:
        warnings.append("Classe con gioca() non istanziata")

    # ---------------------
    # CHIAMATA gioca()
    # ---------------------
    gioca_called = False

    for ctype, name, *rest in analyzer.calls:
        if name == "gioca":
            gioca_called = True

    if not gioca_called:
        errors.append("gioca() non viene mai chiamata")

    # ---------------------
    # gioca_n_partite_gui
    # ---------------------
    if "gioca_n_partite_gui" not in analyzer.functions:
        warnings.append("Funzione gioca_n_partite_gui mancante")
    else:
        # verifica che chiami gioca()
        func = analyzer.functions["gioca_n_partite_gui"]

        calls = []
        for n in ast.walk(func):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Attribute):
                    calls.append(n.func.attr)

        if "gioca" not in calls:
            warnings.append("gioca_n_partite_gui non usa gioca()")

    # ---------------------
    # PARAMETRI NON USATI
    # ---------------------
    for fname, fnode in analyzer.functions.items():
        args = [a.arg for a in fnode.args.args]

        body_names = {
            n.id for n in ast.walk(fnode)
            if isinstance(n, ast.Name)
        }

        for arg in args:
            if arg not in body_names:
                warnings.append(f"{fname}: parametro '{arg}' non utilizzato")

    return errors, warnings


# =========================
# OUTPUT
# =========================

def format_results(results):
    lines = []

    for filename, errors, warnings in results:
        lines.append(filename)

        if not errors and not warnings:
            lines.append("  ✔ OK")

        for e in errors:
            lines.append(f"  ❌ {e}")

        for w in warnings:
            lines.append(f"  ⚠ {w}")

        lines.append("")

    return "\n".join(lines)


# =========================
# MAIN
# =========================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="File o directory")
    parser.add_argument("-o", "--output", help="File output")
    parser.add_argument("--no-console", action="store_true")

    args = parser.parse_args()

    files = get_files_from_path(args.path)

    results = []
    games_methods_map = {}

    for f in files:
        errors, warnings = validate_file(f)
        results.append((os.path.basename(f), errors, warnings))

        # Estrazione chirurgica dei metodi per le classi che contengono 'gioca'
        with open(f, "r", encoding="utf-8") as file_obj:
            tree = ast.parse(file_obj.read())
            analyzer = Analyzer()
            analyzer.visit(tree)

            game_methods = []
            for cname, cdata in analyzer.classes.items():
                if "gioca" in cdata["methods"]:
                    game_methods.extend(cdata["methods"].keys())

            if game_methods:
                games_methods_map[os.path.basename(f)] = sorted(set(game_methods))

    output = format_results(results)

    # Aggiunta in coda: Lista dei metodi per gioco
    extra_output = ["\n=========================", "METODI PER GIOCO", "========================="]
    for game, methods in games_methods_map.items():
        extra_output.append(f"{game}: {', '.join(methods)}")

    # Aggiunta in coda: Elenco giochi con metodi identici
    extra_output.extend(["\n=========================", "GIOCHI CON METODI IDENTICI", "========================="])

    grouped_methods = {}
    for game, methods in games_methods_map.items():
        m_tuple = tuple(methods)
        if m_tuple not in grouped_methods:
            grouped_methods[m_tuple] = []
        grouped_methods[m_tuple].append(game)

    for methods, games in grouped_methods.items():
        if len(games) > 1:
            extra_output.append(f"Metodi condivisi ({len(methods)}): {', '.join(methods)}")
            for g in games:
                extra_output.append(f"  - {g}")

    output += "\n".join(extra_output) + "\n"

    if not args.no_console:
        print(output)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output)


if __name__ == "__main__":
    main()