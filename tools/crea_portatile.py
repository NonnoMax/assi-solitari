"""
tools/crea_portatile.py
=======================
Prepara le versioni che si avviano senza installare nulla: la portatile, una cartella con
dentro l'applicazione, Python e le librerie, e l'AppImage, la stessa cosa in un file solo.

    .venv/bin/python -m tools.crea_portatile                 # tutte: Linux, Windows, Mac e AppImage
    .venv/bin/python -m tools.crea_portatile linux           # uno solo
    .venv/bin/python -m tools.crea_portatile mac-arm64       # Mac con processore Apple
    .venv/bin/python -m tools.crea_portatile --senza-guida   # senza la guida Sphinx (più veloce)

Si usa solo dalla cartella di sviluppo. Il risultato va in ``distribuzione/`` (non in git):
``AnalizzatoreSolitari-<versione>-linux.tar.xz``, ``…-windows.zip``, ``…-x86_64.AppImage`` e, per il Mac (macOS 14.4 o successivo),
``…-mac-arm64.tar.gz`` (processori Apple) e ``…-mac-intel.tar.gz``.

L'AppImage è in sola lettura: i dati vanno nella cartella dell'utente, o nella cartella
``dati`` accanto al file se esiste (``core/percorsi.py``). Per crearla serve ``mksquashfs``.

Dentro la cartella c'è un Python vero, non un eseguibile impacchettato: così gli strumenti
che l'applicazione avvia con ``sys.executable -m tools.…`` funzionano come in sviluppo.
Tutte le versioni si preparano da Linux. Python viene da python-build-standalone, con
versione e impronta fissate qui sotto; le librerie da PyPI, nelle stesse versioni del
``.venv`` con cui l'applicazione è stata provata.
"""
import argparse
import compileall
import hashlib
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.parse
import urllib.request
import zipfile
from importlib import metadata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import info_app, percorsi

DESTINAZIONE = os.path.join(ROOT, "distribuzione")
SCARICATI = os.path.join(DESTINAZIONE, "scaricati")
CARTELLA_APP = "AnalizzatoreSolitari"

VERSIONE_PYTHON = "3.14.11"
RILASCIO_PYTHON = "20261215"
_INDIRIZZO = "https://github.com/astral-sh/python-build-standalone/releases/download/"

#: per ogni sistema: triplo di python-build-standalone, impronta SHA-256, piattaforme di pip
SISTEMI = {
    "linux": ("x86_64-unknown-linux-gnu",
              "af8720bd1e0d71d84f3da6cbf0d8ac93fc1bc381e868f173c880a3f134bd0b19",
              ["manylinux_2_34_x86_64", "manylinux_2_28_x86_64", "manylinux_2_27_x86_64",
               "manylinux_2_17_x86_64", "manylinux2014_x86_64"]),
    "windows": ("x86_64-pc-windows-msvc",
                "2f672c11688b2da2978d8cdad544ae6b8260e015a913f0890b57855da0d7a69d",
                ["win_amd64"]),
    "mac-arm64": ("aarch64-apple-darwin",
                  "31560ea435133f1f81691492e56a84471e618ce242a835eb87e24c79c57c993c",
                  ["macosx_14_0_arm64"]),
    "mac-intel": ("x86_64-apple-darwin",
                  "9e108fdb39f20ebcd1e618c3ece8d34e9b98731429e5f81729c867e94604b191",
                  ["macosx_14_0_x86_64"]),
}

#: quelli che si preparano senza indicazioni, oltre all'AppImage
PREDEFINITI = tuple(SISTEMI)

#: parte iniziale dell'AppImage, che monta il resto e lo avvia: rilascio e impronta
RILASCIO_RUNTIME = "20251108"
IMPRONTA_RUNTIME = "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
_INDIRIZZO_RUNTIME = "https://github.com/AppImage/type2-runtime/releases/download/"
APPIMAGE = "appimage"

#: librerie usate dall'applicazione; le loro dipendenze le aggiunge pip
LIBRERIE = ("PyQt6", "PyQt6-Qt6", "PyQt6-sip", "matplotlib", "numpy", "pillow")

#: che cosa si copia dell'applicazione (solo file tracciati da git, quindi niente dati personali)
PROGRAMMA = ("main.py", "LICENSE", "THIRD_PARTY.md", "core", "ui", "web", "tools", "giochi", "lib", "analisi", "lingue", "database_giochi", "schermate",
             "docs/formato_analisi_gioco.md", "docs/meccanismi_BT.md")

# ── Parti di Qt che servono: il resto (QML, 3D, multimedia…) è metà del peso ─────────────
_MODULI_QT = {"QtCore", "QtGui", "QtWidgets", "QtSvg", "QtNetwork", "QtDBus", "sip"}
_LIB_QT = re.compile(r"(lib)?Qt6(Core|Gui|Widgets|Svg|Network|DBus|OpenGL|XcbQpa|WaylandClient|"
                     r"WlShellIntegration|WaylandEglClientHwIntegration)\b")
_LIB_ESCLUSE = re.compile(r"(lib)?(av|sw)[a-z]+[-.]|opengl32sw|d3dcompiler", re.I)
_PLUGIN_QT = {"platforms", "imageformats", "iconengines", "styles", "tls", "platformthemes",
              "platforminputcontexts", "xcbglintegrations", "wayland-shell-integration",
              "wayland-decoration-client", "wayland-graphics-integration-client"}
#: nel Mac le librerie di Qt sono «framework»
_FRAMEWORK_QT = {"QtCore", "QtGui", "QtWidgets", "QtSvg", "QtNetwork", "QtDBus", "QtOpenGL",
                 "QtPrintSupport"}


def _scrivi(percorso: str, testo: str, a_capo: str = "\n", codifica: str = "utf-8"):
    with open(percorso, "w", encoding=codifica, newline=a_capo) as f:
        f.write(testo)


# =============================================================================
# Pezzi: Python, librerie, applicazione, guida
# =============================================================================

def scarica(nome: str, indirizzo: str, impronta: str) -> str:
    """Un file da internet, scaricato una volta sola e verificato."""
    file = os.path.join(SCARICATI, nome)
    if not os.path.exists(file):
        os.makedirs(SCARICATI, exist_ok=True)
        print(f"  scarico {nome}", flush=True)
        with urllib.request.urlopen(indirizzo, timeout=60) as r, open(file + ".parte", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(file + ".parte", file)
    with open(file, "rb") as f:
        trovata = hashlib.file_digest(f, "sha256").hexdigest()
    if trovata != impronta:
        raise SystemExit(f"{file}: l'impronta non è quella attesa, il file va scaricato di nuovo.")
    return file


def scarica_python(sistema: str) -> str:
    """Il pacchetto di Python per il sistema."""
    triplo, impronta, _ = SISTEMI[sistema]
    nome = f"cpython-{VERSIONE_PYTHON}+{RILASCIO_PYTHON}-{triplo}-install_only_stripped.tar.gz"
    return scarica(nome, f"{_INDIRIZZO}{RILASCIO_PYTHON}/{urllib.parse.quote(nome)}", impronta)


def cartella_librerie(python: str, sistema: str) -> str:
    """La cartella site-packages del Python della versione portatile."""
    if sistema == "windows":
        return os.path.join(python, "Lib", "site-packages")
    minore = ".".join(VERSIONE_PYTHON.split(".")[:2])
    return os.path.join(python, "lib", f"python{minore}", "site-packages")


def installa_librerie(cartella: str, sistema: str):
    """Mette le librerie nella cartella, per il sistema scelto anche se non è questo."""
    comando = [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
               "--no-compile", "--only-binary=:all:", "--upgrade", "--target", cartella,
               "--python-version", ".".join(VERSIONE_PYTHON.split(".")[:2]),
               "--implementation", "cp"]
    for p in SISTEMI[sistema][2]:
        comando += ["--platform", p]
    subprocess.run(comando + [f"{n}=={metadata.version(n)}" for n in LIBRERIE], check=True)


def sfoltisci_python(python: str, sistema: str):
    """Toglie da Python quello che serve solo a sviluppare."""
    libreria = os.path.dirname(cartella_librerie(python, sistema))
    for nome in ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3"):
        shutil.rmtree(os.path.join(libreria, nome), ignore_errors=True)
    for nome in ("include", "share", "tcl", "libs", "Scripts"):
        shutil.rmtree(os.path.join(python, nome), ignore_errors=True)
    for radice, cartelle, file in os.walk(python):
        for c in [c for c in cartelle if c == "__pycache__" or re.match(r"(tcl|tk|itcl|thread)\d", c)
                  or (c == "tests" and "site-packages" in radice)]:
            shutil.rmtree(os.path.join(radice, c))
            cartelle.remove(c)
        for f in file:
            if re.match(r"_tkinter|(lib)?(tcl|tk)\d", f) or f.endswith((".pdb", ".pyi", ".lib")):
                os.remove(os.path.join(radice, f))
    pacchetti = cartella_librerie(python, sistema)
    for nome in os.listdir(pacchetti):
        if nome == "pip" or nome.startswith("pip-") or nome == "bin":
            shutil.rmtree(os.path.join(pacchetti, nome))


def sfoltisci_qt(cartella: str):
    """
    Lascia di Qt solo le parti usate. Controlla poi che nessun file rimasto chieda una
    libreria tolta: un plugin in quel caso si toglie anche lui, una libreria è un errore.
    """
    pyqt = os.path.join(cartella, "PyQt6")
    qt = os.path.join(pyqt, "Qt6")
    mac = os.path.isdir(os.path.join(qt, "lib", "QtCore.framework"))
    for nome in os.listdir(pyqt):
        intero = os.path.join(pyqt, nome)
        if nome.endswith((".so", ".pyd")) and nome.split(".")[0] not in _MODULI_QT:
            os.remove(intero)
        elif os.path.isdir(intero) and nome not in ("Qt6", "__pycache__"):
            shutil.rmtree(intero)            # uic, lupdate, bindings
    for nome in ("qml", "qsci", "metatypes", "libexec", "modules", "resources"):
        shutil.rmtree(os.path.join(qt, nome), ignore_errors=True)
    tolte = set()
    librerie = os.path.join(qt, "bin" if os.path.isdir(os.path.join(qt, "bin")) else "lib")
    for nome in os.listdir(librerie):
        if mac:
            base = nome.split(".")[0]
            if nome.endswith(".framework") and base not in _FRAMEWORK_QT:
                tolte.add(nome)
                shutil.rmtree(os.path.join(librerie, nome))
            elif _LIB_ESCLUSE.match(nome):              # ffmpeg, per il multimedia
                tolte.add(nome)
                os.remove(os.path.join(librerie, nome))
        elif (_LIB_ESCLUSE.match(nome) or not nome.lower().endswith(".dll") and ".so" not in nome
                or re.match(r"(lib)?Qt6", nome) and not _LIB_QT.match(nome)):
            tolte.add(nome)
            intero = os.path.join(librerie, nome)
            shutil.rmtree(intero) if os.path.isdir(intero) else os.remove(intero)
    plugin = os.path.join(qt, "plugins")
    for nome in os.listdir(plugin):
        if nome not in _PLUGIN_QT:
            shutil.rmtree(os.path.join(plugin, nome))
    traduzioni = os.path.join(qt, "translations")
    for nome in os.listdir(traduzioni):
        if not re.match(r"(qt|qtbase)_it\.qm$", nome):
            os.remove(os.path.join(traduzioni, nome))

    # nei file compilati il nome di una libreria richiesta: «X.dll», «libX.so.6», «X.framework/»
    richieste = [t.encode() + (b"/" if t.endswith(".framework") else b"\0") for t in tolte
                 if re.search(r"\.dll$|\.so|\.dylib$|\.framework$", t, re.I)]
    for radice, _, file in os.walk(pyqt):
        for f in file:
            intero = os.path.join(radice, f)
            if not (re.search(r"\.(dll|pyd|so|dylib)(\.\d+)*$", f, re.I)
                    or mac and f in _FRAMEWORK_QT):
                continue
            with open(intero, "rb") as x:
                contenuto = x.read()
            mancanti = [r[:-1].decode() for r in richieste if r in contenuto]
            if mancanti and radice.startswith(plugin):
                os.remove(intero)
            elif mancanti:
                raise SystemExit(f"{f} ha bisogno di {', '.join(mancanti)}: correggere _LIB_QT.")


def copia_programma(destinazione: str):
    """
    L'applicazione: solo i file tracciati da git, più il segno della versione portatile. Dei testi
    di regole copiati da libri e siti entra solo la riga con la fonte.
    """
    from tools import database_giochi as dbg
    elenco = subprocess.run(["git", "ls-files", "-z", "--", *PROGRAMMA], cwd=ROOT, check=True,
                            capture_output=True).stdout.decode("utf-8").split("\0")
    for relativo in filter(None, elenco):
        arrivo = os.path.join(destinazione, relativo)
        os.makedirs(os.path.dirname(arrivo), exist_ok=True)
        if relativo.startswith("database_giochi/pagine/"):
            _scrivi(arrivo, dbg.testo_da_distribuire("file:" + relativo))
        else:
            shutil.copyfile(os.path.join(ROOT, relativo), arrivo)
    _scrivi(os.path.join(destinazione, percorsi.SEGNAPOSTO_PORTATILE),
            "Finché c'è questo file l'applicazione tiene i dati nella cartella «dati», qui accanto.\n")


def genera_guida() -> str:
    """La guida Sphinx in HTML, generata dalle pagine di oggi: in italiano e, in una cartella per
    lingua, nelle altre. Restituisce la cartella."""
    from core import lingua
    uscita = os.path.join(DESTINAZIONE, "guida")
    shutil.rmtree(uscita, ignore_errors=True)
    for codice in lingua.LINGUE:
        qui = uscita if codice == lingua.ORIGINALE else os.path.join(uscita, codice)
        subprocess.run([sys.executable, "-m", "sphinx", "-E", "-b", "html", "-j", "4", "-Q",
                        "-d", os.path.join(SCARICATI, f"sphinx_{codice}"),
                        os.path.join(ROOT, "docs", "source"), qui], check=True,
                       env={**os.environ, "GUIDA_LINGUA": codice})
        for nome in (".buildinfo", "objects.inv", "_sources"):
            intero = os.path.join(qui, nome)
            shutil.rmtree(intero) if os.path.isdir(intero) else os.path.exists(intero) and os.remove(intero)
    # autodoc scrive i valori delle costanti, quindi anche i percorsi di questo computer
    casa = os.path.expanduser("~")
    for radice, _, file in os.walk(uscita):
        for f in file:
            if f.endswith((".html", ".js")):
                with open(os.path.join(radice, f), encoding="utf-8") as x:
                    testo = x.read()
                if casa in testo:
                    _scrivi(os.path.join(radice, f),
                            testo.replace(ROOT, CARTELLA_APP).replace(casa, "~"))
    return uscita


# =============================================================================
# File di avvio
# =============================================================================

_AVVIO_LINUX = r"""#!/bin/sh
# Avvia l'Analizzatore Solitari con il Python di questa cartella.
qui=$(cd "$(dirname "$(readlink -f "$0")")" && pwd) || exit 1
unset PYTHONHOME PYTHONPATH QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH
export PYTHONUTF8=1 PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export MPLCONFIGDIR="$qui/programma/dati/cache_matplotlib"
cd "$qui/programma" || exit 1
exec "$qui/python/bin/python3" "$qui/programma/main.py" "$@"
"""

_AVVIO_WINDOWS = r"""@echo off
rem Avvia l'Analizzatore Solitari con il Python di questa cartella.
setlocal
if not exist "%~dp0python\python.exe" (
    echo Prima estrai tutto il file zip in una cartella, poi avvia da li'.
    pause
    exit /b 1
)
set PYTHONHOME=
set PYTHONPATH=
set QT_PLUGIN_PATH=
set QT_QPA_PLATFORM_PLUGIN_PATH=
set PYTHONUTF8=1
set PYTHONNOUSERSITE=1
set PYTHONDONTWRITEBYTECODE=1
set "MPLCONFIGDIR=%~dp0programma\dati\cache_matplotlib"
cd /d "%~dp0programma"
@AVVIO@
"""

_AVVIO_MAC = r"""#!/bin/sh
# Avvia l'Analizzatore Solitari con il Python di questa cartella.
qui=$(cd "$(dirname "$0")" && pwd) || exit 1
unset PYTHONHOME PYTHONPATH QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH
export PYTHONUTF8=1 PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export MPLCONFIGDIR="$qui/programma/dati/cache_matplotlib"
cd "$qui/programma" || exit 1
exec "$qui/python/bin/python3" "$qui/programma/main.py" "$@"
"""

_AVVIO_APPIMAGE = r"""#!/bin/sh
# Avvia l'Analizzatore Solitari dall'interno dell'AppImage.
qui=$(dirname "$(readlink -f "$0")")
unset PYTHONHOME PYTHONPATH QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH
export PYTHONUTF8=1 PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export APPDIR="$qui"
exec "$qui/python/bin/python3" "$qui/programma/main.py" "$@"
"""

_DESKTOP = """[Desktop Entry]
Type=Application
Name={nome}
Comment=Statistiche, partite e creazione di solitari
Exec=AppRun
Icon=analizzatore-solitari
Categories=Game;CardGame;
Terminal=false
X-AppImage-Version={versione}
"""

_LEGGIMI = """{nome} {versione} — versione portatile per {sistema}

PACCHETTO NON FIRMATO
Non ha una firma digitale: il sistema può avvisare o bloccare il primo avvio, e sei tu ad
autorizzarlo. Fallo solo se l'hai avuto dalla pagina del progetto o da una persona di cui ti fidi.

AVVIO
{avvio}

I TUOI DATI
Partite, preferenze, note e giochi tuoi o modificati stanno in «programma/dati».
Per farne una copia di sicurezza basta copiare quella cartella.
Al primo avvio puoi importare i dati di un'altra copia dell'applicazione; si può fare anche
dopo, da File → «Importa dati da un'altra cartella…».

SPOSTARE LA CARTELLA
Puoi spostarla o copiarla dove vuoi, anche su una chiavetta, purché ci si possa scrivere.
Chiudi prima l'applicazione.

PASSARE A UNA VERSIONE NUOVA
1. Estrai la versione nuova in un'altra cartella, senza avviarla.
2. Copia «programma/dati» dalla cartella vecchia dentro «programma» di quella nuova.
3. Avvia la nuova; quando sei sicuro che ci sia tutto, togli la vecchia.

NEL BROWSER
La stessa applicazione si può usare in una pagina del browser, solo su questo computer.
Da un terminale aperto in questa cartella:
{web}

INTELLIGENZA ARTIFICIALE: FACOLTATIVA
Il programma funziona tutto senza. Serve solo, se si vuole, a far leggere le regole di un
solitario nuovo: va bene la chat di qualsiasi IA, anche gratuita. Claude non è obbligatorio né
consigliato: chi ha già Claude Code può usarlo per le analisi automatiche.

COMPONENTI
Python {python} (licenza PSF), PyQt6 (GPL v3) con Qt (LGPL v3), matplotlib, numpy, Pillow.
Le licenze sono in «python», nelle cartelle dei singoli componenti; quelle dei mazzi di carte
in «programma/ui/carte/LEGGIMI.txt».
"""

_ISTRUZIONI = {
    "linux": """Clic destro su «Avvia Analizzatore.sh» → «Esegui come programma».
Dal terminale: "./Avvia Analizzatore.sh"
Se la finestra non si apre e il terminale nomina «xcb-cursor», installa quel pacchetto:
sudo apt install libxcb-cursor0""",
    "windows": """Estrai tutto il file zip, poi doppio clic su «Avvia Analizzatore.bat».
Windows può avvisare che il programma non è riconosciuto, perché non è firmato:
«Ulteriori informazioni» → «Esegui comunque».
Se non si apre nulla, usa «Avvia con messaggi.bat»: mostra l'errore.
Serve Windows 10 (1809 o successivo) o Windows 11, a 64 bit.""",
    "mac-arm64": """Per Mac con processore Apple (M1 e successivi) e macOS 14.4 o successivo.
Il programma non è firmato, e il Mac blocca quel che arriva da internet. Una volta sola,
apri «Terminale», scrivi il comando qui sotto con uno spazio in fondo, trascina nella
finestra la cartella AnalizzatoreSolitari e premi Invio:
xattr -dr com.apple.quarantine
Poi doppio clic su «Avvia Analizzatore.command».""",
}
_ISTRUZIONI["mac-intel"] = "VERSIONE DI PROVA. " + _ISTRUZIONI["mac-arm64"].replace(
    "con processore Apple (M1 e successivi)", "con processore Intel")

_WEB = {"linux": '"./Avvia Analizzatore.sh" --web',
        "windows": r"python\python.exe programma\main.py --web",
        "mac-arm64": '"./Avvia Analizzatore.command" --web',
        "mac-intel": '"./Avvia Analizzatore.command" --web'}


def scrivi_avvio(cartella: str, sistema: str):
    """I file da avviare e le istruzioni."""
    if sistema == "linux" or sistema.startswith("mac-"):
        nome, testo = (("Avvia Analizzatore.sh", _AVVIO_LINUX) if sistema == "linux"
                       else ("Avvia Analizzatore.command", _AVVIO_MAC))
        avvio = os.path.join(cartella, nome)
        _scrivi(avvio, testo)
        os.chmod(avvio, 0o755)
    else:
        for nome, comando in (
                ("Avvia Analizzatore.bat",
                 'start "" "%~dp0python\\pythonw.exe" "%~dp0programma\\main.py"'),
                ("Avvia con messaggi.bat",
                 '"%~dp0python\\python.exe" "%~dp0programma\\main.py"\npause')):
            _scrivi(os.path.join(cartella, nome), _AVVIO_WINDOWS.replace("@AVVIO@", comando),
                    "\r\n", "ascii")
    testo = _LEGGIMI.format(nome=info_app.NOME, versione=info_app.VERSIONE,
                            sistema={"mac-arm64": "Mac con processore Apple",
                                     "mac-intel": "Mac con processore Intel"}.get(sistema, sistema.capitalize()),
                            avvio=_ISTRUZIONI[sistema], web=_WEB[sistema],
                            python=VERSIONE_PYTHON)
    _scrivi(os.path.join(cartella, "LEGGIMI.txt"), testo, *(
        ("\r\n", "utf-8-sig") if sistema == "windows" else ()))


# =============================================================================
# Tutto insieme
# =============================================================================

def compila(cartella: str):
    """
    Prepara i file compilati di Python, così l'applicazione parte subito e non ne scrive
    di suoi. Valgono finché il testo del file non cambia, qualunque sia la data.
    """
    compileall.compile_dir(cartella, quiet=2, workers=6, stripdir=cartella, force=True,
                           invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)


def comprimi(sistema: str) -> str:
    """Il file da distribuire."""
    base = os.path.join(DESTINAZIONE, f"{CARTELLA_APP}-{info_app.VERSIONE}-{sistema}")
    cartella = os.path.join(DESTINAZIONE, sistema)
    if sistema != "windows":
        file = base + (".tar.xz" if sistema == "linux" else ".tar.gz")
        def anonimo(t):
            t.uid = t.gid = 0
            t.uname = t.gname = ""
            return t
        modo, opzioni = ("w:xz", {"preset": 3}) if sistema == "linux" else ("w:gz", {"compresslevel": 6})
        with tarfile.open(file, modo, **opzioni) as archivio:
            archivio.add(os.path.join(cartella, CARTELLA_APP), CARTELLA_APP, filter=anonimo)
        return file
    file = base + ".zip"
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archivio:
        for radice, _, nomi in os.walk(cartella):
            for n in sorted(nomi):
                intero = os.path.join(radice, n)
                archivio.write(intero, os.path.relpath(intero, cartella))
    return file


def crea_appimage(guida: str | None) -> str:
    """Prepara l'AppImage e restituisce il file."""
    base = os.path.join(DESTINAZIONE, APPIMAGE)
    cartella = prepara("linux", base, guida)
    os.remove(os.path.join(cartella, "programma", percorsi.SEGNAPOSTO_PORTATILE))
    avvio = os.path.join(cartella, "AppRun")
    _scrivi(avvio, _AVVIO_APPIMAGE)
    os.chmod(avvio, 0o755)
    _scrivi(os.path.join(cartella, "analizzatore-solitari.desktop"),
            _DESKTOP.format(nome=info_app.NOME, versione=info_app.VERSIONE))
    icona = os.path.join(cartella, "analizzatore-solitari.png")
    shutil.copyfile(os.path.join(ROOT, "ui", "icona.png"), icona)
    os.symlink(os.path.basename(icona), os.path.join(cartella, ".DirIcon"))
    compila(cartella)
    print(f"{APPIMAGE}: compressione", flush=True)
    immagine = os.path.join(base, "contenuto.squashfs")
    subprocess.run(["mksquashfs", cartella, immagine, "-root-owned", "-noappend", "-quiet",
                    "-no-progress", "-comp", "zstd", "-Xcompression-level", "19",
                    "-processors", "6"], check=True)
    runtime = scarica(f"runtime-x86_64-{RILASCIO_RUNTIME}",
                      f"{_INDIRIZZO_RUNTIME}{RILASCIO_RUNTIME}/runtime-x86_64", IMPRONTA_RUNTIME)
    file = os.path.join(DESTINAZIONE, f"{CARTELLA_APP}-{info_app.VERSIONE}-x86_64.AppImage")
    with open(file + ".parte", "wb") as f:
        for pezzo in (runtime, immagine):
            with open(pezzo, "rb") as x:
                shutil.copyfileobj(x, f)
    os.chmod(file + ".parte", 0o755)
    os.replace(file + ".parte", file)
    os.remove(immagine)
    return file


def crea(sistema: str, guida: str | None) -> str:
    """Prepara la versione portatile per un sistema e restituisce il file compresso."""
    cartella = prepara(sistema, os.path.join(DESTINAZIONE, sistema), guida)
    scrivi_avvio(cartella, sistema)
    compila(cartella)
    print(f"{sistema}: compressione", flush=True)
    return comprimi(sistema)


def prepara(sistema: str, base: str, guida: str | None) -> str:
    """La cartella con Python, librerie, applicazione e guida, dentro `base`."""
    print(f"{sistema}: Python e librerie", flush=True)
    shutil.rmtree(base, ignore_errors=True)
    cartella = os.path.join(base, CARTELLA_APP)
    os.makedirs(cartella)
    with tarfile.open(scarica_python(sistema)) as archivio:
        archivio.extractall(cartella, filter="data")      # crea «python»
    python = os.path.join(cartella, "python")
    installa_librerie(cartella_librerie(python, sistema), sistema)
    sfoltisci_python(python, sistema)
    sfoltisci_qt(cartella_librerie(python, sistema))
    print(f"{sistema}: applicazione", flush=True)
    programma = os.path.join(cartella, "programma")
    copia_programma(programma)
    if guida:
        shutil.copytree(guida, os.path.join(programma, "docs", "build", "html"))
    return cartella


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Prepara le versioni portatili e l'AppImage.")
    parser.add_argument("sistemi", nargs="*", metavar="sistema",
                        help=f"{' o '.join((*SISTEMI, APPIMAGE))} (senza indicazioni: "
                             f"{', '.join((*PREDEFINITI, APPIMAGE))})")
    parser.add_argument("--senza-guida", action="store_true", help="non include la guida Sphinx")
    a = parser.parse_args(argv)
    sconosciuti = [s for s in a.sistemi if s not in (*SISTEMI, APPIMAGE)]
    if sconosciuti:
        parser.error(f"sistema sconosciuto: {', '.join(sconosciuti)}")
    if not percorsi.in_sviluppo():
        print("La versione portatile si prepara solo dalla cartella di sviluppo.")
        return 1
    if sys.version_info[:2] != tuple(map(int, VERSIONE_PYTHON.split(".")[:2])):
        print(f"Serve Python {VERSIONE_PYTHON.rsplit('.', 1)[0]}, lo stesso della versione portatile.")
        return 1
    if APPIMAGE in (a.sistemi or [APPIMAGE]) and not shutil.which("mksquashfs"):
        print("Per l'AppImage serve mksquashfs: sudo apt install squashfs-tools")
        return 1
    if subprocess.run(["git", "status", "--porcelain", "-uno"], cwd=ROOT, capture_output=True,
                      text=True).stdout.strip():
        print("Attenzione: ci sono modifiche non ancora salvate in git, finiranno nella versione portatile.")
    guida = None
    if not a.senza_guida:
        print("guida Sphinx", flush=True)
        guida = genera_guida()
    for sistema in a.sistemi or (*PREDEFINITI, APPIMAGE):
        file = crea_appimage(guida) if sistema == APPIMAGE else crea(sistema, guida)
        print(f"✓ {os.path.relpath(file, ROOT)}  ({os.path.getsize(file) / 1e6:.0f} MB)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
