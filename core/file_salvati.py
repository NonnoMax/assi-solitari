"""
core/file_salvati.py
====================
Elenco dei file salvati dall'applicazione e dai suoi strumenti, per tipo
(menu File → File salvati…, ui/finestra_file_salvati.py).

Ogni tipo ha la sua cartella in ``core/percorsi.py`` (stessa chiave). Per i
file scritti prima che ogni tipo avesse una cartella propria si guarda anche
nella vecchia posizione: restano dove sono, ma compaiono nell'elenco.

Qui non c'è nulla di Qt.
"""
import difflib
import fnmatch
import json
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime

from core import giochi_installati, percorsi
from core.lingua import data_ora, testi, tr, trn
from giochi.costanti import NOME_SEME, SEMI_ICON

#: tipo di anteprima e di riutilizzo
FILE, BACKUP = "file", "backup"

#: backup: cartelle <gioco>/<data>/ con un manifest.json
TIPI_BACKUP = ("backup_giochi", "backup_correzioni")

#: suffisso di una cartella di backup già usata → come dirlo
_CHIUSI = testi({"-annullata": "annullata", "-ripristinata": "ripristinata",
                 "-ripristinato": "ripristinato", "-confermato": "confermato"})
#: tipo scritto nel manifest di un backup → come dirlo
_TIPI = testi({"installazione": "installazione", "disinstallazione": "disinstallazione",
               "originale": "tornato all'originale"})


def _fonti(chiave: str) -> list[tuple[str, tuple, tuple]]:
    """[(cartella, modelli dei file, modelli da escludere)]; la prima è quella attuale."""
    qui = percorsi.cartella(chiave)
    radice = percorsi.DATI
    report = percorsi.cartella("report")
    if chiave == "partite":
        return [(qui, ("partite.db",), ())]
    if chiave == "statistiche":
        return [(qui, ("*.csv", "*.txt"), ()), (radice, ("S_*.csv", "D_*.csv"), ())]
    if chiave == "grafici":
        return [(qui, ("*.png", "*.svg", "*.pdf", "*.csv"), ())]
    if chiave == "mazzi":
        return [(qui, ("*.txt",), ()), (radice, ("mazzo_*.txt",), ())]
    if chiave == "confronti_bt":
        return [(qui, ("*.csv",), ()), (report, ("confronto_bt_*.csv",), ()),
                (radice, ("confronto_bt_*.csv",), ())]
    if chiave == "piani_confronto":
        return [(qui, ("*.md", "*.csv"), ()), (report, ("piano_confronto_*",), ())]
    if chiave == "log_operazioni":
        return [(qui, ("operazioni.jsonl", "comandi_visti.json"), ())]
    if chiave == "note":
        return [(qui, ("note.json",), ())]
    if chiave == "note_esportate":
        return [(qui, ("*.txt",), ())]
    if chiave == "schermate":
        return [(qui, ("*.json",), ())]
    if chiave == "analisi_esportate":
        return [(qui, ("*.json",), ())]
    if chiave == "riferimento_wizard":
        return [(qui, ("*.py",), ()), (os.path.join(qui, "nuovo"), ("*.py",), ())]
    if chiave == "richieste_ia":
        return [(qui, ("*.md",), ()),
                (radice, ("richiesta_claude.md", "analisi_wizard_*.md", "prompt_wizard_*.md"), ())]
    if chiave == "report":
        return [(qui, ("*.txt",), ("*_tableau.txt",))]
    if chiave == "bozze_tableau":
        return [(qui, ("*_tableau.txt",), ()), (report, ("*_tableau.txt",), ())]
    if chiave == "backup_docstring":
        return [(qui, ("*.bak",), ())]
    if chiave == "backup_database":
        return [(qui, ("*.db",), ())]
    if chiave == "backup_importazione":
        return [(base, ("*",), ()) for base, _, _ in os.walk(qui)]
    if chiave == "database_giochi":
        return [(qui, ("solitari.db",), ()),
                (os.path.join(qui, "analisi"), ("*.json",), ()),
                (os.path.join(qui, "richieste"), ("*.md",), ()),
                (os.path.join(qui, "pagine"), ("*.txt",), ()),
                (os.path.join(qui, "testi_locali"), ("*.txt",), ())]
    return []


@dataclass
class Voce:
    """Un file salvato, o una cartella di backup."""
    tipo: str            # chiave di percorsi.PERCORSI
    percorso: str
    nome: str
    quando: float        # data di modifica (secondi)
    dimensione: int      # byte
    dettaglio: str = ""

    @property
    def data(self) -> str:
        return data_ora(datetime.fromtimestamp(self.quando))


def _dimensione_cartella(cartella: str) -> int:
    return sum(os.path.getsize(os.path.join(d, f))
               for d, _, file in os.walk(cartella) for f in file)


def _leggi_manifest(cartella: str) -> dict:
    try:
        with open(os.path.join(cartella, "manifest.json"), encoding="utf-8") as f:
            dati = json.load(f)
        return dati if isinstance(dati, dict) else {}
    except (OSError, ValueError):
        return {}


def _stato_chiuso(cartella: str) -> str:
    return next((tr(v) for s, v in _CHIUSI.items() if cartella.endswith(s)), "")


def _descrivi_backup(chiave: str, cartella: str, manifest: dict) -> str:
    if chiave == "backup_correzioni":
        n = len(manifest.get("correzioni", []))
        testo = trn("{n} correzione", "{n} correzioni", n)
    else:
        testo = manifest.get("tipo", "installazione")
        if testo == "motore":
            testo = tr("motore: {motore_prima} → {motore}",
                       motore_prima=manifest.get('motore_prima', '?'), motore=manifest.get('motore', '?'))
    chiuso = _stato_chiuso(cartella)
    testo = tr(_TIPI.get(testo, testo))
    return f"{testo} ({chiuso})" if chiuso else testo


def _elenco_backup(chiave: str) -> list[Voce]:
    base = percorsi.cartella(chiave)
    voci = []
    if not os.path.isdir(base):
        return voci
    for gioco in os.listdir(base):
        del_gioco = os.path.join(base, gioco)
        if not os.path.isdir(del_gioco):
            continue
        for data in os.listdir(del_gioco):
            cartella = os.path.join(del_gioco, data)
            manifest = _leggi_manifest(cartella)
            if manifest:
                voci.append(Voce(chiave, cartella, gioco,
                                 os.path.getmtime(os.path.join(cartella, "manifest.json")),
                                 _dimensione_cartella(cartella),
                                 _descrivi_backup(chiave, cartella, manifest)))
    return voci


def elenco(chiave: str) -> list[Voce]:
    """I file di un tipo, dal più recente."""
    if chiave in TIPI_BACKUP:
        voci = _elenco_backup(chiave)
    else:
        voci, visti = [], set()
        attuale = percorsi.cartella(chiave)
        for cartella, modelli, esclusi in _fonti(chiave):
            if not os.path.isdir(cartella):
                continue
            for nome in os.listdir(cartella):
                percorso = os.path.join(cartella, nome)
                if (percorso in visti or not os.path.isfile(percorso)
                        or not any(fnmatch.fnmatch(nome, m) for m in modelli)
                        or any(fnmatch.fnmatch(nome, m) for m in esclusi)):
                    continue
                visti.add(percorso)
                if chiave == "database_giochi":
                    dettaglio = os.path.relpath(cartella, attuale) if cartella != attuale else "database"
                elif cartella != attuale:
                    dove = (tr("cartella del progetto") if cartella == percorsi.DATI
                            else percorsi.mostra(cartella))
                    dettaglio = tr("vecchia posizione: {dove}", dove=dove)
                else:
                    dettaglio = ""
                voci.append(Voce(chiave, percorso, nome, os.path.getmtime(percorso),
                                 os.path.getsize(percorso), dettaglio))
    return sorted(voci, key=lambda v: (v.quando, v.nome), reverse=True)


# =============================================================================
# Mazzi salvati
# =============================================================================

_MARCA_MAZZO = "# MAZZO-JSON: "


def riga_mazzo(gioco: str, mazzo: list, parametri: dict) -> str:
    """La riga, in fondo al file di un mazzo salvato, da cui lo si può rigiocare."""
    semplici = {k: v for k, v in (parametri or {}).items()
                if not k.startswith("_") and isinstance(v, (str, int, float, bool))}
    return _MARCA_MAZZO + json.dumps(
        {"gioco": gioco, "mazzo": [list(c) for c in mazzo], "parametri": semplici},
        ensure_ascii=False) + "\n"


def testo_mazzo(mazzo: list) -> str:
    """Il mazzo da leggere: tutte le carte in breve, poi una per riga con la posizione."""
    carte = [f"{v}{SEMI_ICON.get(s, s)}" for v, s in mazzo]
    breve = "\n".join("  ".join(carte[i:i + 13]) for i in range(0, len(carte), 13))
    dettaglio = "\n".join(tr("{i:3d}.  {c:6s}  {v} di {get}", i=i, c=c, v=v, get=NOME_SEME.get(s, s))
                          for i, (c, (v, s)) in enumerate(zip(carte, mazzo), 1))
    return (tr("MAZZO ({n_carte} carte)  —  sequenza dall'alto\n{valore}\n\n{breve}\n\n"
               "{valore2}\nDettaglio posizione per posizione:\n\n{dettaglio}\n",
               n_carte=len(carte), valore='═' * 40, breve=breve, valore2='─' * 40, dettaglio=dettaglio))


def nome_file_mazzo(gioco: str) -> str:
    return f"mazzo_{gioco or 'replay'}_{datetime.now():%Y%m%d_%H%M%S}.txt"


def scrivi_mazzo(percorso: str, gioco: str, mazzo: list, parametri: dict):
    """Salva un mazzo; se si sa il gioco, File → File salvati… lo può rigiocare."""
    with open(percorso, "w", encoding="utf-8") as f:
        f.write(testo_mazzo(mazzo))
        if gioco:
            f.write("\n" + riga_mazzo(gioco, mazzo, parametri))


def leggi_mazzo(percorso: str) -> dict | None:
    """{"gioco", "mazzo": [(valore, seme)], "parametri"} o None se il file non li ha."""
    try:
        with open(percorso, encoding="utf-8") as f:
            for riga in f:
                if riga.startswith(_MARCA_MAZZO):
                    dati = json.loads(riga[len(_MARCA_MAZZO):])
                    return {"gioco": str(dati["gioco"]),
                            "mazzo": [(v, s) for v, s in dati["mazzo"]],
                            "parametri": dict(dati.get("parametri", {}))}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


# =============================================================================
# Backup: che cosa contengono e che cosa se ne può fare
# =============================================================================

def azione_backup(voce: Voce) -> tuple[str, str]:
    """
    (azione, spiegazione) per un backup. L'azione è "ripristina_gioco",
    "annulla_installazione", "ripristina_motore", "annulla_correzioni" oppure ""
    quando non c'è nulla da fare, e la spiegazione dice perché.
    """
    chiuso = _stato_chiuso(voce.percorso)
    if chiuso:
        return "", tr("Backup già usato ({chiuso}): si può solo consultare.", chiuso=chiuso)
    manifest = _leggi_manifest(voce.percorso)
    gioco = manifest.get("gioco", voce.nome)
    if voce.tipo == "backup_correzioni":
        from tools.correggi_giochi import ultimo_backup
        ultimo = ultimo_backup(gioco)
        if ultimo is None or os.path.normpath(ultimo["cartella"]) != os.path.normpath(voce.percorso):
            return "", tr("Prima vanno annullate le correzioni più recenti di questo gioco.")
        return "annulla_correzioni", tr("Si possono annullare: il gioco torna com'era prima.")
    tipo = manifest.get("tipo", "installazione")
    if tipo == "disinstallazione":
        if giochi_installati.esiste(gioco):
            return "", tr("{gioco} è di nuovo installato: non c'è nulla da ripristinare.", gioco=gioco)
        return "ripristina_gioco", tr("Il gioco disinstallato si può rimettere nel progetto.")
    if tipo == "originale":
        if giochi_installati.modificato(gioco):
            return "", tr("C'è già una tua copia di {gioco}: disinstallala prima di rimettere questa.", gioco=gioco)
        return "ripristina_gioco", tr("Si può rimettere la tua copia modificata al posto dell'originale.")
    if tipo == "motore":
        return "ripristina_motore", tr("Si può tornare al file del gioco com'era prima del cambio di motore.")
    return "annulla_installazione", (tr("Si può annullare l'installazione, se i file non sono "
                                        "cambiati dopo."))


def _righe(percorso: str) -> list[str]:
    with open(percorso, encoding="utf-8") as f:
        return f.read().splitlines()


def _file_di_oggi(rel: str) -> str:
    """Il file attuale che corrisponde a uno del backup (i giochi possono essere dell'utente)."""
    cartella, nome = os.path.split(rel)
    if cartella == "giochi" and nome.endswith(".py"):
        return giochi_installati.percorso(nome[:-3]) or giochi_installati.percorso_utente(nome[:-3])
    return os.path.join(percorsi.PROGRAMMA, rel)


def descrizione_backup(voce: Voce, max_righe: int = 400) -> str:
    """Testo dell'anteprima: manifest, file contenuti e differenze rispetto a oggi."""
    manifest = _leggi_manifest(voce.percorso)
    out = [tr("Gioco: {gioco}", gioco=manifest.get('gioco', voce.nome)),
           tr("Backup: {dettaglio}", dettaglio=voce.dettaglio),
           tr("Cartella: {mostra}", mostra=percorsi.mostra(voce.percorso)),
           "", azione_backup(voce)[1]]
    if manifest.get("correzioni"):
        out += ["", tr("Correzioni applicate:")] + [f"  • {c}" for c in manifest["correzioni"]]
    contenuti = sorted(os.path.relpath(os.path.join(d, f), voce.percorso)
                       for d, _, file in os.walk(voce.percorso) for f in file
                       if f != "manifest.json")
    out += ["", tr("File salvati:")] + ([f"  • {c}" for c in contenuti] or [tr("  (nessuno)")])
    differenze = []
    for rel in contenuti:
        attuale = _file_di_oggi(rel)
        if not rel.endswith((".py", ".rst")) or not os.path.isfile(attuale):
            continue
        try:
            diff = list(difflib.unified_diff(
                _righe(os.path.join(voce.percorso, rel)), _righe(attuale),
                f"backup/{rel}", f"oggi/{rel}", lineterm="", n=2))
        except (OSError, UnicodeDecodeError):
            continue
        differenze += diff or [tr("{rel}: oggi è identico al backup.", rel=rel)]
        differenze.append("")
    if differenze:
        out += ["", tr("Differenze fra il backup (-) e i file di oggi (+):"), ""] + differenze[:max_righe]
        if len(differenze) > max_righe:
            out.append(tr("… altre {n_differenze} righe", n_differenze=len(differenze) - max_righe))
    return "\n".join(out)


# =============================================================================
# Backup delle docstring
# =============================================================================

def destinazione_docstring(percorso: str) -> str:
    """Il file del gioco da cui viene un backup «<gioco>.py[.<data>].bak»."""
    nome = re.sub(r"(\.\d{8}-\d{6})?\.bak$", "", os.path.basename(percorso))
    return giochi_installati.percorso_utente(nome.removesuffix(".py"))


def ripristina_docstring(percorso: str) -> str:
    """
    Rimette il file del backup in giochi/. Il file di oggi viene prima salvato
    accanto al backup, con la data nel nome. Restituisce quel nuovo backup ('' se
    il file non c'era).
    """
    destinazione = destinazione_docstring(percorso)
    copia = ""
    if os.path.exists(destinazione):
        copia = os.path.join(os.path.dirname(percorso),
                             f"{os.path.basename(destinazione)}.{datetime.now():%Y%m%d-%H%M%S}.bak")
        shutil.copyfile(destinazione, copia)
    from tools.installa_gioco import con_disegno_salvato
    nome = os.path.basename(destinazione).removesuffix(".py")
    with open(percorso, encoding="utf-8") as f:
        giochi_installati.scrivi_testo(
            nome, con_disegno_salvato(f.read(), os.path.dirname(percorso), nome))
    return copia
