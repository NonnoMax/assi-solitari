import ast
import os
import sys
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import percorsi  # noqa: E402


# -------------------------------
# UTILITIES
# -------------------------------

def safe_parse(source):
    try:
        return ast.parse(source)
    except Exception:
        return None


def has_return(node):
    for n in ast.walk(node):
        if isinstance(n, ast.Return) and n.value is not None:
            return True
    return False


def uses_stats(node):
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    return any(x in names for x in ["mean", "stdev", "min", "max"])


def is_callback(name):
    return name.startswith("callback_")


def is_stop_flag(name):
    return name in ("stop_flag", "stop_check")


# -------------------------------
# DESCRIZIONI INTELLIGENTI
# -------------------------------

def descrizione_funzione(nome):
    if nome == "gioca":
        return "Esegue una singola partita del solitario."
    if nome.startswith("gioca_n_partite"):
        return "Esegue più partite del solitario e gestisce l'integrazione con la GUI."
    if nome.startswith("calcola"):
        return "Calcola un risultato."
    return "TODO: descrizione."


def descrizione_parametro(nome):
    if nome == "params":
        return (
            "Parametri di esecuzione del gioco. Include:\n"
            "        - n_partite (int): numero di simulazioni\n"
            "        - modalita_gui (str): modalità operativa\n"
            "        - _mazzo_fisso (list): mazzo per replay"
        )
    if nome == "callback_riga":
        return "Log testuale (messaggio, livello)."
    if nome == "callback_stat":
        return (
            "Riceve statistiche finali:\n"
            "        n, tempo, vinte, pct_vinte, media, std, vmin, vmax."
        )
    if nome == "callback_progresso":
        return "Aggiorna avanzamento (corrente, totale)."
    if nome == "callback_mazzo_vinto":
        return "Invocato quando una partita è vinta."
    if nome == "callback_fine":
        return "Invocato al termine dell'esecuzione."
    if is_callback(nome):
        return "Callback della GUI."
    if is_stop_flag(nome):
        return "Interrompe l'esecuzione se restituisce True."
    if "mazzo" in nome:
        return "Mazzo di carte (list[tuple])."
    return ""


# -------------------------------
# GENERATORE DOCSTRING (LOGICA)
# -------------------------------

def genera_testo_docstring(node):
    """Genera il contenuto testuale della docstring senza formattazione AST."""
    if isinstance(node, ast.ClassDef):
        return f"""Gestisce la logica della classe `{node.name}`.

Questo componente fa parte dei moduli di gioco utilizzabili come plugin.
"""

    if isinstance(node, ast.FunctionDef):
        params = [arg.arg for arg in node.args.args if arg.arg != "self"]
        args_lines = []
        for p in params:
            desc = descrizione_parametro(p)
            if desc:
                if "\n" in desc:
                    args_lines.append(f"    {p} (dict): {desc}")
                else:
                    args_lines.append(f"    {p}: {desc}")
            else:
                args_lines.append(f"    {p}: ")

        args_block = "\n".join(args_lines) if args_lines else "    None"

        if has_return(node):
            returns_block = "    dict: Statistiche aggregate." if uses_stats(node) else "    TODO: descrizione"
        else:
            returns_block = "    None"

        return f"""{descrizione_funzione(node.name)}

Args:
{args_block}

Returns:
{returns_block}
"""
    return None


# -------------------------------
# PROCESSING CHIRURGICO
# -------------------------------

def process_file(filepath):
    print(f"\n→ {filepath}")

    with open(filepath, "r", encoding="utf-8") as f:
        lines = f.readlines()

    content = "".join(lines)
    if "TODO: descrizione" in content:
        print("↷ già processato → skip")
        return

    tree = safe_parse(content)
    if tree is None:
        print("✖ file non parsabile → skip")
        return

    # --- Gestione Backup ---
    bak_dir = percorsi.cartella("backup_docstring")
    os.makedirs(bak_dir, exist_ok=True)
    backup_path = os.path.join(bak_dir, os.path.basename(filepath) + ".bak")
    shutil.copy(filepath, backup_path)
    # -----------------------

    # Raccogliamo i punti di inserimento (dal basso verso l'alto per non sballare gli indici)
    insertions = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            if ast.get_docstring(node) is None:
                # Il punto di inserimento è la riga del primo statement nel body
                first_stmt = node.body[0]
                line_idx = first_stmt.lineno - 1

                # Calcoliamo l'indentazione originale basandoci sulla riga del primo statement
                original_line = lines[line_idx]
                indent = original_line[:len(original_line) - len(original_line.lstrip())]

                doc_text = genera_testo_docstring(node)
                if doc_text:
                    # Formattiamo la docstring con le triple virgolette e l'indentazione corretta
                    formatted_doc = f'{indent}"""{doc_text}{indent}"""\n'
                    insertions.append((line_idx, formatted_doc))

    if not insertions:
        print("↷ nessuna docstring da aggiungere")
        return

    # Ordiniamo per riga decrescente per evitare conflitti durante l'inserimento
    insertions.sort(key=lambda x: x[0], reverse=True)

    try:
        new_lines = list(lines)
        for idx, doc in insertions:
            new_lines.insert(idx, doc)

        new_code = "".join(new_lines)

        # Verifica finale che il codice sia ancora valido sintatticamente
        if safe_parse(new_code) is None:
            raise Exception("Il codice generato ha rotto la sintassi")

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(new_code)

        print("✔ OK (Modifica chirurgica)")

    except Exception as e:
        shutil.copy(backup_path, filepath)
        print(f"✖ ERRORE → rollback ({e})")


def process_directory(directory):
    for filename in os.listdir(directory):
        if (
                filename.endswith(".py")
                and (filename.startswith("D_") or filename.startswith("S_"))
        ):
            process_file(os.path.join(directory, filename))


def main():
    if len(sys.argv) != 2:
        print("Uso: python genera_docstring.py <file_o_cartella>")
        return

    target = sys.argv[1]
    if os.path.isfile(target):
        process_file(target)
    elif os.path.isdir(target):
        process_directory(target)
    else:
        print("Percorso non valido")


if __name__ == "__main__":
    main()