"""
web/piani.py
============
I piani della versione web con il server, che continuano anche se la pagina si chiude o si ricarica:

- **analisi** (:class:`Piano`): i giochi scelti si analizzano ed entrano nel Database Partite;
- **confronto** (:class:`Confronto`): i motori giocano gli stessi mazzi, e alla fine c'è un report.

I giochi vanno uno dopo l'altro, ognuno nel suo processo (``web/lavoro.py``), come
nell'applicazione. Nella versione senza server lo stesso giro lo fa la pagina
(``web/statico/browser/ponte.js``).
"""
import threading

from core import impostazioni, percorsi
from core.lingua import testi, tr
from tools import confronta_bt
from web import archivio, confronto, servizio
from web.rifiuto import Rifiuto

#: secondi tra due occhiate al gioco in corso
PASSO = 0.2


class _Giro:
    """I giochi di un piano, uno dopo l'altro in un thread."""

    #: come cominciano i messaggi
    nome_piano = ""

    def __init__(self, scelte: dict):
        self.scelte = scelte
        self.opzioni = impostazioni.scelte_qui()
        self.moduli = {g: servizio.catalogo.modulo(g) for g in scelte["giochi"]}
        self.n, self.nome, self.lavoro = 0, "", None
        self.errori: list[str] = []
        self.fermato, self.in_corso = False, True
        threading.Thread(target=self._esegui, daemon=True).start()

    def _esegui(self):
        try:
            for self.n, (gioco, modulo) in enumerate(self.moduli.items(), start=1):
                if self.fermato:
                    break
                self.nome = modulo.GIOCO_INFO.get("nome", gioco)
                try:
                    self._gioco(gioco, modulo)
                except Exception as e:      # un gioco che non va non ferma gli altri
                    self.errori.append(f"{gioco}: {type(e).__name__}: {e}")
            self._concludi()
        except Exception as e:
            self.errori.append(f"{type(e).__name__}: {e}")
        finally:
            self.in_corso = False

    def _gioco(self, gioco: str, modulo):
        raise NotImplementedError

    def _concludi(self):
        pass

    def _svolgi(self, crea) -> str | None:
        """Avvia il processo del gioco e lo segue fino alla fine; restituisce l'errore, se c'è."""
        with impostazioni.solo_qui(self.opzioni):
            self.lavoro = crea()
        chiesto = False
        while not self.lavoro.aspetta(PASSO):
            if self.fermato and not chiesto:
                chiesto = True
                self.lavoro.ferma()
        return next((str(d).strip().splitlines()[-1] for n, d in self.lavoro.notizie if n == "errore"), None)

    def ferma(self):
        self.fermato = True

    def _finito(self) -> str:
        raise NotImplementedError

    def stato(self) -> dict:
        totale = len(self.moduli)
        fatte, massimo = self.lavoro.avanzamento if self.lavoro else (0, 0)
        d = {"etichetta": tr(self.nome_piano), "in_corso": self.in_corso, "n": self.n, "totale": totale,
             "avanzamento": min(1, (max(0, self.n - 1) + (fatte / massimo if massimo else 0)) / totale),
             "errori": self.errori}
        if not self.in_corso:
            d.update(avanzamento=1, messaggio=self._finito())
        elif self.fermato:
            d["messaggio"] = tr("{piano}: mi fermo dopo la partita in corso…", piano=tr(self.nome_piano))
        else:
            d["messaggio"] = tr("{piano}: {nome} (gioco {n} di {totale})",
                                piano=tr(self.nome_piano), nome=self.nome, n=max(1, self.n), totale=totale)
        return d


class Piano(_Giro):
    def __init__(self, scelte: dict):
        self.registrate = 0
        self.nome_piano = tr("Piano «{etichetta}»", etichetta=scelte['etichetta'])
        super().__init__(scelte)

    def _gioco(self, gioco: str, modulo):
        params = archivio.parametri_del_piano(modulo, self.scelte)
        errore = self._svolgi(lambda: servizio.Lavoro(gioco, self.nome, params, modulo=modulo,
                                                      piano=self.scelte["etichetta"]))
        lavoro = self.lavoro
        self.registrate += lavoro.registrata
        if errore or not lavoro.registrata and not self.fermato:
            self.errori.append(f"{gioco}: {errore or lavoro.guasto or tr('nessuna statistica prodotta')}")

    def _finito(self) -> str:
        return archivio.messaggio_fine(self.scelte["etichetta"], self.fermato, self.registrate,
                                       len(self.moduli), self.errori)

    def stato(self) -> dict:
        return {**super().stato(), "etichetta": self.scelte["etichetta"], "registrate": self.registrate}


class Confronto(_Giro):
    nome_piano = testi("Piano confronto motori BT")

    def __init__(self, scelte: dict):
        self.esiti: list[dict] = []
        self.report: dict | None = None
        super().__init__(scelte)

    def _gioco(self, gioco: str, modulo):
        errore = self._svolgi(lambda: servizio.Lavoro(gioco, self.nome, self.scelte, confronto=True))
        self.esiti.append({"nome": gioco, "righe": [d for n, d in self.lavoro.notizie if n == "partita"],
                           "errore": errore or ""})
        if errore:
            self.errori.append(f"{gioco}: {errore}")

    def _concludi(self):
        fatti = confronto.esiti(self.scelte, self.esiti)
        testo, percorso = confronta_bt.salva_piano(self.scelte, fatti, self.fermato)
        self.report = {"testo": testo, "csv": confronta_bt.csv_del_piano(fatti),
                       "file": percorso.replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".md"),
                       "dove": percorsi.mostra(percorso)}

    def _finito(self) -> str:
        return confronto.messaggio_fine(self.fermato, len(self.esiti), len(self.moduli), self.errori)

    def stato(self) -> dict:
        return {**super().stato(), "report": self.report is not None}


class _Posto:
    """Il piano di un tipo: uno alla volta, tenuto da parte finché la pagina non toglie l'avviso."""

    def __init__(self, crea, richiesto, occupato: str):
        self.crea, self.richiesto, self.occupato = crea, richiesto, occupato
        self.piano: _Giro | None = None
        self.blocco = threading.Lock()

    def avvia(self, dati: dict) -> dict:
        scelte = self.richiesto(dati)
        with self.blocco:
            if self.piano is not None and self.piano.in_corso:
                raise Rifiuto(self.occupato, 409)
            self.piano = self.crea(scelte)
            return self.piano.stato()

    def stato(self) -> dict:
        """Il piano in corso, o l'ultimo finito."""
        piano = self.piano
        return piano.stato() if piano is not None else {}

    def ferma(self) -> dict:
        """Ferma il piano in corso; se è già finito lo dimentica."""
        with self.blocco:
            if self.piano is not None and self.piano.in_corso:
                self.piano.ferma()
            else:
                self.piano = None
        return self.stato()

    def chiudi(self):
        if self.piano is not None:
            self.piano.ferma()
            if self.piano.lavoro is not None:
                self.piano.lavoro.uccidi()


analisi = _Posto(Piano, archivio.piano_richiesto,
                 testi("C'è già un piano di analisi in corso: aspetta che finisca o fermalo."))
confronti = _Posto(Confronto, confronto.richiesto,
                   testi("C'è già un piano di confronto in corso: aspetta che finisca o fermalo."))


def report() -> dict:
    """Il report dell'ultimo piano di confronto."""
    piano = confronti.piano
    if piano is None or piano.report is None:
        raise Rifiuto(tr("Il report non è più in memoria: lo trovi nell'applicazione, in File → File salvati…."), 404)
    return piano.report


def chiudi():
    analisi.chiudi()
    confronti.chiudi()
