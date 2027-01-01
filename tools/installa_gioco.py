"""
tools/installa_gioco.py
=======================

Installa, disinstalla e ripristina i giochi.

Un gioco è **un file solo**, ``<Nome>.py``, con dentro le regole, la scheda e il disegno del
tavolo (``core/scheda_gioco.py``): installarlo non modifica il programma. Il file va dove
dice ``core/giochi_installati.py``: in ``giochi/`` lavorando dalla cartella di sviluppo,
fra i giochi dell'utente nelle versioni installate e portatili.

**Installazione** (Wizard Nuovo Gioco, «Salva e installa»): scrive il file. Se il gioco è
uno di quelli forniti e il programma è di sola lettura, nasce una copia dell'utente che ne
prende il posto. Si annulla rimettendo il file com'era, ma solo se nel frattempo non è
stato modificato: altrimenti si disinstalla.

**Disinstallazione** (Analizzatore, menu Strumenti, o terminale): vale per qualunque gioco,
installato dal wizard o no. Un gioco fornito, dove il programma è di sola lettura, viene
nascosto. In modalità sviluppo toglie anche la sezione della documentazione
(docs/source/giochi.rst) e il tutorial delle correzioni, se ci sono.

I backup sono in backup_giochi/<Nome>/<data>/ con un manifest.json. Quelli fatti quando il
builder del tavolo stava in core/layout_manager.py si usano ancora: il builder finisce nel
file del gioco.

    .venv/bin/python -m tools.installa_gioco elenco [gioco]
    .venv/bin/python -m tools.installa_gioco disinstalla D_Klondike
    .venv/bin/python -m tools.installa_gioco ripristina D_Klondike
    .venv/bin/python -m tools.installa_gioco annulla D_Klondike
    .venv/bin/python -m tools.installa_gioco originale D_Klondike
    .venv/bin/python -m tools.installa_gioco verifica D_Klondike
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import giochi_installati, percorsi, scheda_gioco  # noqa: E402
from core.lingua import tr


def cartella_backup() -> str:
    """Cartella dei backup dei giochi (Opzioni → Percorsi…, predefinita backup_giochi/)."""
    return percorsi.cartella("backup_giochi")


DOC_GIOCHI = os.path.join("docs", "source", "giochi.rst")
#: dove stavano i builder dei tavoli: serve a leggere i backup di allora
_VECCHIO_LAYOUT_MANAGER = os.path.join("core", "layout_manager.py")

# Tipi di backup (campo "tipo" del manifest)
INSTALLAZIONE = "installazione"
DISINSTALLAZIONE = "disinstallazione"
#: copia dell'utente tolta per tornare al gioco fornito
ORIGINALE = "originale"
# Suffissi delle cartelle già usate
ANNULLATA = "-annullata"
RIPRISTINATA = "-ripristinata"


class InstallazioneNonRiuscita(RuntimeError):
    """Un file non ha la forma attesa, o l'operazione non è sicura: non è stato scritto nulla."""


# =============================================================================
# Nomi e file
# =============================================================================

def file_gioco(nome: str) -> str:
    """Nome del file del gioco nei backup e nei messaggi."""
    return f"giochi/{nome}.py"


def file_tutorial(nome: str) -> str:
    return os.path.join("tutorials", f"tutorial_{nome}.docx")


def _leggi(percorso: str) -> str:
    with open(percorso, encoding="utf-8") as f:
        return f.read()


def _scrivi(percorso: str, testo: str):
    with open(percorso, "w", encoding="utf-8") as f:
        f.write(testo)


def _nel_programma(rel: str) -> str:
    """Tutorial e documentazione: esistono, e si toccano, solo in modalità sviluppo."""
    return os.path.join(ROOT, rel)


def _nel_backup(cartella: str, nome: str) -> str:
    return os.path.join(cartella, "giochi", f"{nome}.py")


# =============================================================================
# Sezione della documentazione (funzioni pure: testo → testo)
# =============================================================================

def _riga_dopo(sorgente: str, frammento: str) -> str:
    """Prima riga che segue il frammento nel sorgente: l'ancora per rimetterlo a posto."""
    resto = sorgente[sorgente.index(frammento) + len(frammento):]
    return resto.split("\n", 1)[0] if resto.strip() else ""


def _inserisci_prima(sorgente: str, ancora: str, blocco: str) -> str | None:
    """Inserisce il blocco prima della riga ancora, se c'è una sola volta."""
    if not ancora or sorgente.count(ancora + "\n") != 1:
        return None
    i = sorgente.index(ancora + "\n")
    if i and sorgente[i - 1] != "\n":
        return None
    return sorgente[:i] + blocco + sorgente[i:]


def _re_sezione_doc(nome: str):
    titolo = re.escape(f"giochi.{nome}".replace("_", "\\_") + " module")
    return re.compile(rf"^{titolo}\n-+\n.*?(?=^\S[^\n]*\n-+\n|\Z)", re.MULTILINE | re.DOTALL)


def estrai_sezione_doc(sorgente: str, nome: str) -> tuple[str, str] | None:
    """(rst senza la sezione del gioco, sezione), o None se non c'è."""
    m = _re_sezione_doc(nome).search(sorgente)
    if m is None:
        return None
    return sorgente[:m.start()] + sorgente[m.end():], m.group()


def inserisci_sezione_doc(sorgente: str, sezione: str, ancora: str = "") -> str:
    """Rimette la sezione prima della riga ancora, o di giochi.costanti, o in fondo."""
    rimessa = _inserisci_prima(sorgente, ancora, sezione)
    if rimessa is not None:
        return rimessa
    m = re.search(r"^giochi\.costanti module\n", sorgente, re.MULTILINE)
    if m is None:
        return sorgente.rstrip("\n") + "\n\n" + sezione
    return sorgente[:m.start()] + sezione + sorgente[m.start():]


# =============================================================================
# Backup
# =============================================================================

def _crea_cartella(nome: str) -> str:
    data = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    cartella, n = os.path.join(cartella_backup(), nome, data), 1
    while any(os.path.exists(cartella + s) for s in ("", ANNULLATA, RIPRISTINATA)):
        n += 1   # due operazioni nello stesso secondo: ognuna ha il suo backup
        cartella = os.path.join(cartella_backup(), nome, f"{data}-{n}")
    os.makedirs(cartella)
    return cartella


def _copia(da: str, a: str):
    """Copia un file senza i permessi (quelli di un programma installato sono di sola lettura)."""
    os.makedirs(os.path.dirname(a), exist_ok=True)
    shutil.copyfile(da, a)


def _scrivi_manifest(cartella: str, manifest: dict):
    with open(os.path.join(cartella, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)


def leggi_manifest(cartella: str) -> dict:
    with open(os.path.join(cartella, "manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    m.setdefault("tipo", INSTALLAZIONE)
    return m


def elenco_backup(nome: str | None = None, tipo: str | None = None) -> list[str]:
    """Cartelle di backup ancora utilizzabili, dalla più recente."""
    if not os.path.isdir(cartella_backup()):
        return []
    giochi = [nome] if nome else sorted(os.listdir(cartella_backup()))
    cartelle = []
    for g in giochi:
        base = os.path.join(cartella_backup(), g)
        if os.path.isdir(base):
            cartelle += [os.path.join(base, d) for d in os.listdir(base)
                         if not d.endswith((ANNULLATA, RIPRISTINATA))
                         and os.path.exists(os.path.join(base, d, "manifest.json"))]
    if tipo:
        cartelle = [c for c in cartelle if leggi_manifest(c)["tipo"] == tipo]
    return sorted(cartelle, key=os.path.basename, reverse=True)


def salva_con_backup(nome: str, codice: str, tipo: str, deriva_da: dict | None = None, **altro) -> str:
    """
    Scrive il gioco con `giochi_installati.scrivi` dopo aver messo in un backup il file che
    prende il suo posto. Restituisce la cartella del backup. Vale per ogni modifica: wizard,
    cambio di motore, correzioni. Se il codice non è valido non scrive nulla.
    """
    try:
        compile(codice, f"{nome}.py", "exec")
    except SyntaxError as e:
        raise InstallazioneNonRiuscita(tr("{nome}.py non compilerebbe: riga {lineno}: {msg}",
                                          nome=nome, lineno=e.lineno, msg=e.msg)) from e
    if "GIOCO_INFO" not in codice:
        raise InstallazioneNonRiuscita(tr("{nome}.py: manca GIOCO_INFO", nome=nome))
    destinazione = giochi_installati.percorso_utente(nome)
    esisteva = os.path.exists(destinazione)
    nascosto = nome in giochi_installati.nascosti()
    cartella = _crea_cartella(nome)
    if esisteva:
        _copia(destinazione, _nel_backup(cartella, nome))
    try:
        file = giochi_installati.scrivi(nome, codice, deriva_da)
    except (OSError, ValueError, SyntaxError) as e:
        shutil.rmtree(cartella)          # il backup di un'operazione mai avvenuta
        raise InstallazioneNonRiuscita(tr("il gioco non si può salvare: {errore}", errore=e)) from e
    _scrivi_manifest(cartella, {
        **altro, "tipo": tipo, "gioco": nome, "data": os.path.basename(cartella),
        "nascosto": nascosto,
        "file": [{"percorso": file_gioco(nome), "esisteva": esisteva,
                  "impronta_dopo": giochi_installati.impronta(file)}]})
    return cartella


def rimetti_come_prima(cartella: str) -> str:
    """
    Annulla `salva_con_backup`: rimette il file di prima o, se non c'era, toglie quello
    scritto (di un gioco fornito torna l'originale). Lo fa solo se il gioco non è cambiato
    dopo. Restituisce che cosa ha fatto.
    """
    manifest = leggi_manifest(cartella)
    nome = manifest["gioco"]
    voce = next((v for v in manifest["file"]
                 if v["percorso"].replace(os.sep, "/") == file_gioco(nome)), None)
    attuale = giochi_installati.percorso_utente(nome)
    if voce is None or not os.path.exists(attuale):
        raise InstallazioneNonRiuscita(tr("{nome}.py non c'è più: il gioco è stato disinstallato", nome=nome))
    if voce.get("impronta_dopo", "?") != giochi_installati.impronta(attuale):
        raise InstallazioneNonRiuscita(
            tr("dopo questa operazione {nome}.py è cambiato ancora: rimettere il file di prima "
               "cancellerebbe quelle modifiche.", nome=nome))
    if voce["esisteva"]:
        testo = _leggi(_nel_backup(cartella, nome))
        giochi_installati.scrivi_testo(nome, con_disegno_salvato(testo, cartella, nome))
        return tr("ripristinato {nome}.py", nome=nome)
    giochi_installati.elimina(nome)
    if manifest.get("nascosto"):
        giochi_installati.nascondi(nome)
    return (tr("{nome} è di nuovo quello fornito con il programma", nome=nome)
            if giochi_installati.esiste(nome) else tr("eliminato {nome}.py", nome=nome))


def builder_salvato(cartella: str, nome: str) -> str | None:
    """Il builder del tavolo in un backup di quando stava fuori dal file del gioco."""
    da_solo = os.path.join(cartella, "builder.py")
    if os.path.exists(da_solo):
        return _leggi(da_solo)
    centrale = os.path.join(cartella, _VECCHIO_LAYOUT_MANAGER)
    if os.path.exists(centrale):
        return scheda_gioco.estrai_funzione(_leggi(centrale), f"build_{nome.lower()}")
    return None


def con_disegno_salvato(testo: str, cartella: str, nome: str) -> str:
    """
    Il testo di un gioco preso dal backup `cartella`, con il disegno del tavolo nel file. Nei
    backup di quando stava fuori si usa il builder salvato lì o, se il backup non lo ha (cambi
    di motore, correzioni), il disegno di oggi.
    """
    if scheda_gioco.disegno(testo):
        return testo
    builder = builder_salvato(cartella, nome) or (
        giochi_installati.codice_disegno(nome) if giochi_installati.esiste(nome) else None)
    return scheda_gioco.con_disegno(testo, builder) if builder else testo


# =============================================================================
# Installazione
# =============================================================================

def installa(nome: str, codice: str, deriva_da: dict | None = None) -> str:
    """Installa il gioco (o sostituisce quello con lo stesso nome) e restituisce la cartella
    del backup. `deriva_da` (`giochi_installati.origine`) dice da quale gioco viene uno
    nuovo. Se il codice non va bene solleva InstallazioneNonRiuscita e non tocca nulla."""
    if not re.fullmatch(r"[DS]_\w+", nome):
        raise InstallazioneNonRiuscita(tr("il nome deve iniziare con D_ o S_ e contenere solo lettere, "
                                          "cifre e trattini bassi"))
    return salva_con_backup(nome, codice, INSTALLAZIONE, deriva_da)


def annulla_installazione(cartella: str) -> list[str]:
    """Rimette il gioco com'era prima dell'installazione, se non è cambiato dopo."""
    if leggi_manifest(cartella)["tipo"] != INSTALLAZIONE:
        raise InstallazioneNonRiuscita(tr("questo backup non è di un'installazione"))
    try:
        fatto = rimetti_come_prima(cartella)
    except InstallazioneNonRiuscita as e:
        raise InstallazioneNonRiuscita(tr("{errore} Usa invece «Disinstalla gioco» (menu Strumenti "
                                          "dell'Analizzatore).", errore=e)) from e
    os.rename(cartella, cartella + ANNULLATA)
    return [fatto]


# =============================================================================
# Disinstallazione e ripristino
# =============================================================================

def parti_del_gioco(nome: str) -> dict[str, bool]:
    """Quali parti del gioco ci sono, e quindi che cosa toglie la disinstallazione."""
    sviluppo = percorsi.in_sviluppo()
    doc = _nel_programma(DOC_GIOCHI)
    fornito = (not sviluppo and os.path.exists(giochi_installati.percorso_fornito(nome))
               and nome not in giochi_installati.nascosti())
    return {
        "file": os.path.exists(giochi_installati.percorso_utente(nome)),
        "fornito": fornito,
        "documentazione": sviluppo and os.path.exists(doc)
                          and estrai_sezione_doc(_leggi(doc), nome) is not None,
        "tutorial": sviluppo and os.path.exists(_nel_programma(file_tutorial(nome))),
    }


def descrivi_parti(nome: str, parti: dict[str, bool]) -> list[str]:
    testi = {
        "file": (tr("la tua copia modificata di {0}") if parti.get("fornito") else tr("il file {0}.py")),
        "fornito": tr("{0} dall'elenco (è fornito con il programma: viene nascosto, non cancellato)"),
        "documentazione": tr("la sezione della documentazione in ") + DOC_GIOCHI,
        "tutorial": tr("il tutorial ") + file_tutorial(nome),
    }
    return [testi[p].format(nome) for p, c in parti.items() if c and p in testi]


def nome_copia(nome: str) -> str:
    """Nome libero per una copia di `nome`, con il numero prima dell'eventuale _wiz:
    S_Klondike_wiz → S_Klondike_2_wiz, poi _3_wiz…; una copia si rinumera (S_Klondike_2_wiz
    → S_Klondike_3_wiz) e il numero scelto è il primo che non esiste già."""
    m = re.fullmatch(r"([DS]_)(.+?)((?:_wiz(?:ard)?)?)", nome)
    if m is None:
        raise InstallazioneNonRiuscita(tr("«{nome}» non è un nome di gioco (D_… o S_…)", nome=nome))
    prefisso, base, suffisso = m.groups()
    base = re.sub(r"_\d+$", "", base)
    n = 2
    while _nome_usato(f"{prefisso}{base}_{n}{suffisso}"):
        n += 1
    return f"{prefisso}{base}_{n}{suffisso}"


def _nome_usato(nome: str) -> bool:
    """Il nome è di un gioco installato, o di uno fornito e nascosto."""
    return giochi_installati.esiste(nome) or nome in giochi_installati.nascosti()


def duplica(nome: str) -> tuple[str, str]:
    """
    Installa una copia di `nome` con il nome rinumerato (`nome_copia`): stesse regole e
    stesso tavolo. Restituisce (nome della copia, cartella del backup). Un gioco senza
    disegno del tavolo non si può duplicare: InstallazioneNonRiuscita.
    """
    try:
        sorgente = giochi_installati.sorgente(nome)
    except FileNotFoundError as e:
        raise InstallazioneNonRiuscita(str(e)) from e
    disegno = giochi_installati.codice_disegno(nome)
    if disegno is None:
        raise InstallazioneNonRiuscita(tr("{nome} non ha un disegno del tavolo proprio", nome=nome))
    nuovo = nome_copia(nome)
    # prima il nome con le maiuscole (GIOCO_INFO, docstring), poi la chiave dello snapshot
    codice = (scheda_gioco.con_disegno(sorgente, disegno)
              .replace(nome, nuovo).replace(nome.lower(), nuovo.lower()))
    return nuovo, salva_con_backup(nuovo, codice, INSTALLAZIONE, giochi_installati.origine(nome))


def disinstalla(nome: str) -> tuple[str, list[str]]:
    """
    Toglie il gioco e lo salva in un backup da cui ripristina() lo rimette. Un gioco fornito
    viene nascosto, dove il programma è di sola lettura. Restituisce (cartella del backup,
    descrizione).
    """
    parti = parti_del_gioco(nome)
    if not any(parti.values()):
        raise InstallazioneNonRiuscita(tr("{nome}: non c'è nulla da disinstallare", nome=nome))
    cartella, ancore = _crea_cartella(nome), {}
    nuova_doc = None
    if parti["file"]:
        _copia(giochi_installati.percorso_utente(nome), _nel_backup(cartella, nome))
        # il disegno, finché sta fuori dal file del gioco, va salvato con lui
        testo = _leggi(_nel_backup(cartella, nome))
        disegno = None if scheda_gioco.disegno(testo) else giochi_installati.codice_disegno(nome)
        if disegno:
            _scrivi(os.path.join(cartella, "builder.py"), disegno)
    if parti["tutorial"]:
        _copia(_nel_programma(file_tutorial(nome)), os.path.join(cartella, file_tutorial(nome)))
    if parti["documentazione"]:
        doc = _leggi(_nel_programma(DOC_GIOCHI))
        nuova_doc, sezione = estrai_sezione_doc(doc, nome)
        ancore["documentazione"] = _riga_dopo(doc, sezione)
        _scrivi(os.path.join(cartella, "documentazione.rst"), sezione)
    _scrivi_manifest(cartella, {"tipo": DISINSTALLAZIONE, "gioco": nome,
                                "data": os.path.basename(cartella), "parti": parti,
                                "ancore": ancore})

    giochi_installati.elimina(nome)
    if parti["fornito"]:
        giochi_installati.nascondi(nome)
    if parti["tutorial"]:
        os.remove(_nel_programma(file_tutorial(nome)))
    if nuova_doc is not None:
        _scrivi(_nel_programma(DOC_GIOCHI), nuova_doc)
    return cartella, descrivi_parti(nome, parti)


def torna_originale(nome: str) -> str:
    """Toglie la copia dell'utente di un gioco fornito, che torna quello del programma. La
    copia va in un backup, da cui si rimette; restituisce la cartella."""
    if not giochi_installati.modificato(nome):
        raise InstallazioneNonRiuscita(tr("{nome} non è una tua modifica di un gioco fornito", nome=nome))
    cartella = _crea_cartella(nome)
    _copia(giochi_installati.percorso_utente(nome), _nel_backup(cartella, nome))
    _scrivi_manifest(cartella, {"tipo": ORIGINALE, "gioco": nome,
                                "data": os.path.basename(cartella), "parti": {"file": True}})
    giochi_installati.elimina(nome)
    giochi_installati.nascondi(nome, False)
    return cartella


def ripristina(cartella: str) -> list[str]:
    """Rimette un gioco disinstallato, o la copia modificata tolta da torna_originale()."""
    manifest = leggi_manifest(cartella)
    if manifest["tipo"] not in (DISINSTALLAZIONE, ORIGINALE):
        raise InstallazioneNonRiuscita(tr("questo backup non è di una disinstallazione"))
    nome, parti = manifest["gioco"], manifest["parti"]
    if (os.path.exists(giochi_installati.percorso_utente(nome))
            or (manifest["tipo"] == DISINSTALLAZIONE and giochi_installati.esiste(nome))):
        raise InstallazioneNonRiuscita(tr("{nome} c'è già: per rimettere quello del backup "
                                          "disinstallalo prima", nome=nome))
    testo = None
    if parti.get("file"):
        testo = con_disegno_salvato(_leggi(_nel_backup(cartella, nome)), cartella, nome)
        compile(testo, f"{nome}.py", "exec")
    if testo is not None:
        giochi_installati.scrivi_testo(nome, testo)
    giochi_installati.nascondi(nome, False)
    if percorsi.in_sviluppo():
        if parti.get("documentazione"):
            doc = _nel_programma(DOC_GIOCHI)
            _scrivi(doc, inserisci_sezione_doc(
                _leggi(doc), _leggi(os.path.join(cartella, "documentazione.rst")),
                manifest.get("ancore", {}).get("documentazione", "")))
        if parti.get("tutorial"):
            _copia(os.path.join(cartella, file_tutorial(nome)), _nel_programma(file_tutorial(nome)))
    os.rename(cartella, cartella + RIPRISTINATA)
    return [tr("rimesso {nome}", nome=nome) + (tr(" (la tua copia modificata)") if giochi_installati.modificato(nome)
                                 else "")]


def giochi_ripristinabili() -> dict[str, str]:
    """{gioco: cartella} per i giochi disinstallati che non sono stati reinstallati."""
    trovati = {}
    for c in elenco_backup(tipo=DISINSTALLAZIONE):
        nome = leggi_manifest(c)["gioco"]
        if nome not in trovati and not giochi_installati.esiste(nome):
            trovati[nome] = c
    return trovati


# =============================================================================
# Verifica
# =============================================================================

def verifica(nome: str) -> tuple[bool, str]:
    """
    Esegue tools.verifica_struttura e core.validator sul gioco installato,
    in un processo separato che legge i file appena scritti.
    """
    righe, ok = [], True
    # Il validator non ha un codice d'uscita: si usa la sua funzione validate_file()
    validator = ("import sys; from core.validator import validate_file; "
                 "e, w = validate_file(sys.argv[1]); "
                 "print('\\n'.join([f'ERRORE: {x}' for x in e] + [f'AVVISO: {x}' for x in w]) or 'OK'); "
                 "sys.exit(1 if e else 0)")
    for etichetta, cmd in ((tr("tools.verifica_struttura {nome}", nome=nome), ["-m", "tools.verifica_struttura", nome]),
                           (tr("core.validator {nome}", nome=nome), ["-c", validator, str(giochi_installati.percorso(nome))])):
        r = subprocess.run([sys.executable, *cmd], cwd=ROOT, capture_output=True, text=True)
        ok = ok and r.returncode == 0
        righe.append(f"{etichetta}:\n{(r.stdout + r.stderr).strip()}")
    return ok, "\n\n".join(righe)


# =============================================================================
# Riga di comando
# =============================================================================

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Installa, disinstalla e ripristina i giochi.")
    sub = parser.add_subparsers(dest="comando", required=True)
    p = sub.add_parser("elenco", help="backup utilizzabili (installazioni e disinstallazioni)")
    p.add_argument("gioco", nargs="?")
    for comando, aiuto in (("disinstalla", "toglie il gioco, con backup"),
                           ("ripristina", "rimette l'ultimo gioco disinstallato con quel nome"),
                           ("annulla", "annulla l'ultima installazione dal wizard"),
                           ("originale", "toglie la tua copia di un gioco fornito, con backup"),
                           ("verifica", "verifica un gioco installato")):
        p = sub.add_parser(comando, help=aiuto)
        p.add_argument("gioco")
    args = parser.parse_args(argv)

    try:
        if args.comando == "elenco":
            cartelle = elenco_backup(args.gioco)
            for c in cartelle:
                print(f"{percorsi.mostra(c)}  ({leggi_manifest(c)['tipo']})")
            if not cartelle:
                print("Nessun backup utilizzabile.")
            return 0
        if args.comando == "verifica":
            ok, testo = verifica(args.gioco)
            print(testo)
            return 0 if ok else 1
        if args.comando == "disinstalla":
            cartella, parti = disinstalla(args.gioco)
            print(f"{args.gioco} disinstallato. Tolti:\n  " + "\n  ".join(parti))
            print(f"Backup: {percorsi.mostra(cartella)}")
        elif args.comando == "ripristina":
            cartella = giochi_ripristinabili().get(args.gioco)
            if cartella is None:
                print(f"{args.gioco}: nessun gioco disinstallato da ripristinare.")
                return 1
            print(f"{args.gioco} ripristinato:\n  " + "\n  ".join(ripristina(cartella)))
        elif args.comando == "originale":
            print(f"{args.gioco}: tornato l'originale. Backup della tua copia: "
                  f"{percorsi.mostra(torna_originale(args.gioco))}")
        else:
            cartelle = elenco_backup(args.gioco, INSTALLAZIONE)
            if not cartelle:
                print(f"{args.gioco}: nessuna installazione da annullare.")
                return 1
            print("\n".join(annulla_installazione(cartelle[0])))
    except InstallazioneNonRiuscita as e:
        print(f"Non eseguito: {e}")
        return 1
    print("Se l'applicazione è aperta, riavviala per vedere l'effetto.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
