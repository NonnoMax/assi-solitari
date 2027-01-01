import sys
import os
import importlib
import json
import inspect


def genera_builder(nome_modulo):
    # 1. Setup percorsi e importazione
    root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    sys.path.insert(0, root_dir)

    from core import percorsi
    output_dir = percorsi.cartella("bozze_tableau")
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    try:
        modulo = importlib.import_module(nome_modulo)
    except ImportError as e:
        print(f"❌ ERRORE: Impossibile importare '{nome_modulo}': {e}")
        sys.exit(1)

    gioco_info = getattr(modulo, 'GIOCO_INFO', None)
    if not gioco_info:
        print(f"❌ ERRORE: GIOCO_INFO non trovato in {nome_modulo}.")
        sys.exit(1)

    nome_gioco = gioco_info.get("nome", nome_modulo.split('.')[-1])
    nome_gioco_clean = nome_gioco.replace(" ", "_").lower()
    descrizione = gioco_info.get("descrizione", "").lower()

    # 2. Euristica Tableau Spec basata sulle regole
    layout = "colonne"
    zone = []

    if "stella" in descrizione:
        layout = "griglia"
        zone = [
            {"nome": "basi", "tipo": "basi_seme", "etichetta": "Assi", "n": 8},
            {"nome": "tableau", "tipo": "colonne", "etichetta": "Mazzetti", "n": 8, "scoperte": True},
            {"nome": "centro", "tipo": "pila", "etichetta": "Centro"}
        ]
    elif any(x in descrizione for x in ["cavadenti", "carcerato", "tre a tre"]):
        zone = [
            {"nome": "mazzo", "tipo": "contatore", "etichetta": "Tallone"},
            {"nome": "scarti", "tipo": "pila", "etichetta": "Carta Girata", "scoperte": True}
        ]
    else:
        # Default (Aces Up Style)
        zone = [
            {"nome": "tableau", "tipo": "colonne", "etichetta": "Colonne", "n": 4, "scoperte": True,
             "cima_attiva": True},
            {"nome": "scarti", "tipo": "pila", "etichetta": "Scarti"},
            {"nome": "mazzo", "tipo": "contatore", "etichetta": "Tallone"}
        ]

    tableau_spec = {"layout": layout, "zone": zone}

    # 3. Composizione del Testo Report
    report = []
    report.append("=" * 64)
    report.append(f"  {nome_gioco}  [GENERATORE LAYOUT AUTOMATICO]")
    report.append("=" * 64)

    # SEZIONE 1: TABLEAU_SPEC
    report.append("\n" + "─" * 64)
    report.append("📐   TABLEAU_SPEC — SINTASSI")
    report.append("─" * 64)
    report.append("TABLEAU_SPEC è un dizionario opzionale in GIOCO_INFO che descrive la")
    report.append("struttura del tableau per la generazione automatica del builder grafico.\n")
    report.append("Aggiungere in GIOCO_INFO:\n")
    spec_json = json.dumps({"tableau_spec": tableau_spec}, indent=4, ensure_ascii=False)
    report.append(spec_json.replace("true", "True").replace("false", "False"))

    # SEZIONE 2: SNAPSHOT
    report.append("\n" + "─" * 64)
    report.append("📸   _build_snapshot() DA AGGIUNGERE ALLA CLASSE")
    report.append("─" * 64)
    snapshot_code = [
        f"\ndef _build_snapshot(self, label: str = \"\") -> dict:",
        "    \"\"\"Snapshot nel formato zones/tableau/type per il replay.\"\"\"",
        "    return {",
        "        \"zones\": {",
        f"            \"tableau\": {{",
        f"                \"type\": \"{nome_gioco_clean}\",",
        "                \"data\": {"
    ]
    for z in zone:
        if z['tipo'] == "colonne":
            snapshot_code.append(f"                    \"{z['nome']}\": [list(c) for c in self.{z['nome']}],")
        elif z['tipo'] == "contatore":
            snapshot_code.append(
                f"                    \"{z['nome']}\": len(self.{z['nome']}) if hasattr(self.{z['nome']}, '__len__') else self.{z['nome']},")
        else:
            snapshot_code.append(f"                    \"{z['nome']}\": list(self.{z['nome']}),")

    snapshot_code.extend([
        "                }",
        "            },",
        "            \"stock\": {\"data\": []},",
        "            \"waste\": {\"data\": []},",
        "        },",
        "        \"mossa\": label,",
        "    }"
    ])
    report.append("\n".join(snapshot_code))

    # SEZIONE 3: BUILDER
    report.append("\n" + "─" * 64)
    report.append("🎨   DISEGNO DEL TAVOLO DA AGGIUNGERE AL FILE DEL GIOCO")
    report.append("─" * 64)

    builder_code = [
        f"\ndef disegna_tavolo(zona, width, height):",
        f"    \"\"\"Builder layout per {nome_gioco}. Generato da builder_tableau.py \"\"\"",
        "    data  = zona.get(\"data\", {})",
        "    nodi  = []",
        "    CARD_W, CARD_H = 48, 64",
        "    GAP_X, GAP_Y   = 12, 8",
        "    scale = min(width / 600, height / 500, 1.0)",
        "    cw, ch = int((CARD_W + GAP_X) * scale), int((CARD_H + GAP_Y) * scale)",
        "    cw_px, ch_px = int(CARD_W * scale), int(CARD_H * scale)",
        "    margin_x, margin_y = int(width * 0.03), int(height * 0.03)",
        "    curr_y = margin_y\n"
    ]

    for z in zone:
        nome, tipo = z['nome'], z['tipo']
        builder_code.append(f"    # --- zona \"{nome}\" ({tipo}) ---")
        if tipo == "colonne":
            builder_code.append(
                f"    col_raw = data.get(\"{nome}\", [])\n    for col_i, col in enumerate(col_raw):\n        for row_i, carta in enumerate(col):\n            nodi.append({{\"carta\": carta, \"x\": margin_x + col_i * cw, \"y\": curr_y + row_i * int(ch_px * 0.25), \"visibile\": True, \"cliccabile\": (row_i == len(col)-1), \"vuota\": False, \"size\": (cw_px, ch_px), \"depth\": 1}})\n        if not col: nodi.append({{\"carta\": None, \"x\": margin_x + col_i * cw, \"y\": curr_y, \"visibile\": True, \"cliccabile\": False, \"vuota\": True, \"size\": (cw_px, ch_px), \"depth\": 0}})")
            builder_code.append("    curr_y += ch + (10 * int(ch_px * 0.25))\n")
        elif tipo in ["pila", "basi_seme"]:
            builder_code.append(
                f"    _p = data.get(\"{nome}\", [])\n    _c = _p[-1] if _p else None\n    nodi.append({{\"carta\": _c, \"x\": margin_x, \"y\": curr_y, \"visibile\": True, \"cliccabile\": False, \"vuota\": _c is None, \"size\": (cw_px, ch_px), \"depth\": len(_p)}})")
            builder_code.append("    curr_y += ch + GAP_Y\n")
        elif tipo == "contatore":
            builder_code.append(
                f"    val = data.get(\"{nome}\", 0)\n    nodi.append({{\"carta\": None, \"x\": margin_x, \"y\": curr_y, \"visibile\": True, \"cliccabile\": False, \"vuota\": True, \"size\": (cw_px, ch_px), \"depth\": val}})")
            builder_code.append("    curr_y += ch + GAP_Y\n")

    builder_code.append("    return nodi")
    report.append("\n".join(builder_code))

    # 4. Scrittura su File e Terminale
    testo_finale = "\n".join(report)
    file_path = os.path.join(output_dir, f"{nome_gioco_clean}_tableau.txt")

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(testo_finale)

    print(testo_finale)
    print(f"\n✅ Report salvato in: {file_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python3 tools/builder_tableau.py giochi.D_Carcerato")
        sys.exit(1)
    genera_builder(sys.argv[1])