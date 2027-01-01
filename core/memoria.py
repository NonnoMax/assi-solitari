"""
core/memoria.py
===============
Memoria consumata durante l'esecuzione, in megabyte.

* :func:`processo_mb` — memoria del processo (RSS) adesso e il suo picco, per le
  analisi: costa nulla. Linux (``/proc/self/status``), Windows (``psapi``) e
  macOS/Unix (``resource``, solo il picco). Su Linux :func:`azzera_picco` riparte
  da adesso, così il picco è quello di un livello di look-ahead; altrove il
  picco è quello dall'avvio del programma.
* :func:`stima_mb` — stima veloce di quanto occupa una struttura (la memoria e le
  posizioni viste di un motore BT): dimensione del contenitore più la dimensione
  media di un campione di elementi, moltiplicata per il loro numero.
* :class:`Picco` — picco misurato con ``tracemalloc`` (esatto per gli oggetti
  Python, ma rende il programma 2–3 volte più lento): per il confronto dei motori
  quando si chiede la misura vera.
"""
from __future__ import annotations

import os
import sys
import tracemalloc

MB = 1024 * 1024


def _linux() -> tuple[float, float] | None:
    try:
        valori = {}
        with open("/proc/self/status", encoding="ascii") as f:
            for riga in f:
                if riga.startswith(("VmRSS:", "VmHWM:")):
                    chiave, n, _ = riga.split()
                    valori[chiave[:-1]] = int(n) * 1024 / MB
        return valori.get("VmRSS", 0.0), valori.get("VmHWM", 0.0)
    except (OSError, ValueError):
        return None


def _windows() -> tuple[float, float] | None:
    try:
        import ctypes
        from ctypes import wintypes

        class _Contatori(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        c = _Contatori()
        c.cb = ctypes.sizeof(c)
        processo = ctypes.windll.kernel32.GetCurrentProcess()
        if not ctypes.windll.psapi.GetProcessMemoryInfo(processo, ctypes.byref(c), c.cb):
            return None
        return c.WorkingSetSize / MB, c.PeakWorkingSetSize / MB
    except (AttributeError, OSError, ImportError):
        return None


def _unix() -> tuple[float, float] | None:
    try:
        import resource
        picco = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        picco = picco / MB if sys.platform == "darwin" else picco * 1024 / MB
        return picco, picco
    except (ImportError, OSError, ValueError):
        return None


def processo_mb() -> tuple[float, float] | None:
    """(memoria del processo adesso, picco) in MB, o None se non si sa misurare."""
    if sys.platform.startswith("linux"):
        return _linux() or _unix()
    if os.name == "nt":
        return _windows()
    return _unix()


def azzera_picco() -> bool:
    """Fa ripartire il picco da adesso (solo Linux). True se c'è riuscito."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        with open("/proc/self/clear_refs", "w", encoding="ascii") as f:
            f.write("5")
        return True
    except OSError:
        return False


def _dimensione(oggetto, visti: set) -> int:
    """Dimensione di un oggetto e di quello che contiene (una volta sola ciascuno)."""
    if id(oggetto) in visti:
        return 0
    visti.add(id(oggetto))
    n = sys.getsizeof(oggetto)
    if isinstance(oggetto, dict):
        n += sum(_dimensione(k, visti) + _dimensione(v, visti) for k, v in oggetto.items())
    elif isinstance(oggetto, (list, tuple, set, frozenset)):
        n += sum(_dimensione(x, visti) for x in oggetto)
    return n


def stima_mb(*strutture, campioni: int = 200) -> float:
    """Stima in MB di quanto occupano dizionari, insiemi e liste (con il loro
    contenuto). Per le strutture grandi si misura un campione di elementi."""
    totale = 0.0
    for s in strutture:
        if not isinstance(s, (dict, set, frozenset, list, tuple)):
            totale += _dimensione(s, set())
            continue
        n = len(s)
        totale += sys.getsizeof(s)
        if not n:
            continue
        passo = max(1, n // campioni)
        elementi = list(s.items() if isinstance(s, dict) else s)[::passo][:campioni]
        visti: set = set()
        misurati = sum(_dimensione(e, visti) - (sys.getsizeof(e) if isinstance(s, dict) else 0)
                       for e in elementi)
        totale += misurati / len(elementi) * n
    return totale / MB


class Picco:
    """Picco di memoria Python di un blocco, con ``tracemalloc``::

        with Picco() as p:
            ...
        p.mb   # MB in più rispetto all'inizio del blocco, al massimo
    """

    def __init__(self):
        self.mb = 0.0
        self._avviato = False

    def __enter__(self):
        self._avviato = not tracemalloc.is_tracing()
        if self._avviato:
            tracemalloc.start()
        tracemalloc.reset_peak()
        self._base = tracemalloc.get_traced_memory()[0]
        return self

    def __exit__(self, *exc):
        self.mb = max(0.0, (tracemalloc.get_traced_memory()[1] - self._base) / MB)
        if self._avviato:
            tracemalloc.stop()
        return False
