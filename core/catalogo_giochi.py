"""
core/catalogo_giochi.py
=======================
I giochi installati come li mostrano gli elenchi: caricamento, caratteristiche e
filtri. Senza interfaccia: serve all'applicazione e alla versione web.
"""
import os

from core import giochi_installati, percorsi
from core.lingua import testi, tr

#: gruppi di filtri della lista (pannello Opzioni → Filtri giochi…): (chiave, titolo,
#: voci), ogni voce è (testo della casella, valore voluto). La chiave è anche il nome
#: della caratteristica in caratteristiche_gioco().
FILTRI = [
    ("origine", testi("Origine"), [(testi("Costruiti col wizard (_wiz)"), True), (testi("Scritti a mano"), False)]),
    ("tipo", testi("Tipo"), [(testi("D_ (deterministici)"), "D"), (testi("S_ (strategici)"), "S")]),
    ("genere", testi("Genere"),
     [(testi("Solitari"), "solitario"), (testi("Avventure con le carte"), "avventura")]),
    ("mazzi", testi("Mazzi"), [(testi("A 1 mazzo"), 1), (testi("A 2 mazzi"), 2)]),
    ("ribaltamenti", testi("Ribaltamenti del pozzo"),
     [(testi("Con «Max ribaltamenti» (n_round)"), True), (testi("Senza"), False)]),
    ("struttura", testi("Struttura del tavolo"),
     [(testi("Con colonne"), "colonne"), (testi("Con basi"), "basi"), (testi("Con tallone"), "tallone"),
      (testi("Con celle libere"), "celle"), (testi("A griglia"), "griglia"), (testi("A file"), "file"),
      (testi("A piramide o picchi"), "piramide"), (testi("A cerchio o cornice"), "cerchio")]),
    ("note", testi("Note"), [(testi("Con note"), True), (testi("Senza note"), False)]),
    ("mano", testi("A mano"), [(testi("Sì"), True), (testi("No"), False)]),
    ("analisi", testi("Analisi"), [(testi("Sì"), True), (testi("No"), False)]),
]

#: gruppi di FILTRI che la finestra dei filtri disegna insieme, sotto un solo titolo
#: (chiave del gruppo → titolo della sezione)
SEZIONI_FILTRI = testi({"mano": "Eseguite", "analisi": "Eseguite"})


def filtri_da_mostrare() -> list[tuple]:
    """FILTRI con titoli e voci nella lingua in uso. Non `traduci(FILTRI)`: chiavi e valori sono anche
    parole tradotte altrove («colonne», «ribaltamenti») e cambierebbero."""
    return [(chiave, tr(titolo), [(tr(testo), valore) for testo, valore in voci])
            for chiave, titolo, voci in FILTRI]


#: tipo di zona del tableau_spec → elemento del tavolo del filtro «struttura»
_STRUTTURA_DA_TIPO = {
    "colonne": "colonne", "basi_seme": "basi", "pila_coperta": "tallone",
    "griglia": "griglia", "griglia_righe": "griglia",
    "righe": "file", "file_aperte": "file",
    "piramide": "piramide", "tripeaks": "piramide",
    "circolare": "cerchio", "cornice": "cerchio",
}

#: nome di zona che dice di più del tipo (i giochi scritti a mano usano spesso «pila»)
_STRUTTURA_DA_NOME = {
    "basi": "basi", "base": "basi", "assi": "basi", "tallone": "tallone", "mazzo": "tallone",
    "celle": "celle", "piramide": "piramide", "cornice": "cerchio",
}


def classe_del_gioco(modulo):
    """Classe della partita definita nel modulo (quella con gioca())."""
    for v in vars(modulo).values():
        if isinstance(v, type) and v.__module__ == modulo.__name__ and hasattr(v, "gioca"):
            return v
    return None


def e_gioco_wizard(modulo) -> bool:
    """
    True se il gioco è stato costruito col wizard: il suo file finisce con la riga
    ``# WIZARD-CONFIG`` scritta dal wizard, oppure il nome finisce in ``_wiz``.
    """
    nome = getattr(modulo, "GIOCO_INFO", {}).get("nome", getattr(modulo, "__name__", ""))
    if nome.endswith("_wiz"):
        return True
    try:
        with open(modulo.__file__, encoding="utf-8") as f:
            return any(riga.startswith("# WIZARD-CONFIG:") for riga in f)
    except (OSError, AttributeError, TypeError):
        return False


def numero_mazzi(modulo) -> int:
    """
    Mazzi di carte usati dal gioco, contati sul numero di carte: Spider a un seme
    (8 copie di un seme solo) è a 2 mazzi. Il wizard scrive ``N_MAZZI`` e
    ``SEMI_USATI``; ``VALORI_NO_ASSI`` indica il mazzo doppio senza Assi (Stella).
    """
    if hasattr(modulo, "VALORI_NO_ASSI"):
        return 2
    copie = getattr(modulo, "N_MAZZI", 1)
    semi = len(getattr(modulo, "SEMI_USATI", "cqfp"))
    return max(1, round(copie * semi / 4))


def struttura_tavolo(modulo) -> set[str]:
    """Elementi presenti sul tavolo, ricavati dalle zone del ``tableau_spec``."""
    spec = getattr(modulo, "GIOCO_INFO", {}).get("tableau_spec") or {}
    elementi = set()
    for zona in spec.get("zone", []):
        nome, tipo = zona.get("nome"), zona.get("tipo")
        # le celle libere e le basi disegnate a griglia non fanno un «tavolo a griglia»
        if not (tipo == "griglia" and nome in _STRUTTURA_DA_NOME):
            elementi.add(_STRUTTURA_DA_TIPO.get(tipo))
        elementi.add(_STRUTTURA_DA_NOME.get(nome))
    elementi.discard(None)
    return elementi


def caratteristiche_gioco(modulo) -> dict:
    """Per ogni filtro della lista, il valore (o l'insieme di valori) del gioco."""
    info = getattr(modulo, "GIOCO_INFO", {})
    ingressi = info.get("input", [])
    # come GameEngine: è strategico il gioco che chiede il look-ahead
    strategico = any(p.get("chiave") == "lookahead_max" for p in ingressi
                     if isinstance(p, dict)) or "lookahead_max" in ingressi
    return {
        "origine": e_gioco_wizard(modulo),
        "tipo": "S" if strategico else "D",
        "genere": info.get("genere", "solitario"),
        "mazzi": numero_mazzi(modulo),
        "ribaltamenti": any(isinstance(p, dict) and p.get("chiave") == "n_round" for p in ingressi),
        "struttura": struttura_tavolo(modulo),
        "note": False,      # lo aggiorna il pannello (GameListPanel._segna_nota)
        "mano": False,          # li aggiorna il pannello (GameListPanel.aggiorna_giocati):
        "analisi": False,       # partite a mano / analisi automatiche nel database
    }


def scopri_giochi() -> tuple[dict, list[tuple[str, str]]]:
    """
    Carica i giochi installati (forniti e dell'utente, ``core/giochi_installati.py``) e
    restituisce:

    - {nome: modulo} per ogni file che espone GIOCO_INFO e gioca_n_partite_gui,
      ordinati alfabeticamente per nome;
    - lista di (nome_file, messaggio_errore) per ogni file che non è stato
      caricato correttamente, da mostrare nel Tab Log.
    """
    lista_temporanea = []
    errori: list[tuple[str, str]] = []
    for nome, percorso in giochi_installati.elenco().items():
        fname = os.path.basename(percorso)
        try:
            mod = giochi_installati.carica(percorso)
        except Exception as exc:
            import traceback
            errore = traceback.format_exc()
            print(f"[scopri_giochi] errore caricando {fname}: {exc}")
            mod = None
            if giochi_installati.modificato(nome):
                try:
                    mod = giochi_installati.carica(giochi_installati.percorso_fornito(nome))
                    errore = tr("La tua copia modificata non si carica: uso il gioco originale. La copia "
                                "resta in {file}.", file=percorsi.mostra(percorso)) + f"\n{errore}"
                except Exception:
                    pass        # nemmeno l'originale: vale il primo errore
            errori.append((fname, errore))
            if mod is None:
                continue

        if hasattr(mod, "GIOCO_INFO") and hasattr(mod, "gioca_n_partite_gui"):
            lista_temporanea.append((mod.GIOCO_INFO.get("nome", nome), mod))
        else:
            # File valido ma senza le interfacce richieste: segnala nel log
            mancanti = [n for n in ("GIOCO_INFO", "gioca_n_partite_gui") if not hasattr(mod, n)]
            errori.append((fname, tr("Ignorato: manca {nomi}", nomi=", ".join(mancanti))))

    lista_temporanea.sort(key=lambda x: x[0].lower())
    return dict(lista_temporanea), errori
