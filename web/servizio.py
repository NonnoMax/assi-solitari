"""
web/servizio.py
===============
Che cosa sa fare la versione web, senza sapere come ci arrivano le richieste
(``web/server.py``): elenco e schede dei giochi, controllo dei parametri, analisi e replay.
Tutto quello che entra ed esce si scrive in JSON.
"""
import json
import os
import sqlite3
import subprocess
import sys
import threading
import uuid

from core import (db_partite, file_salvati, giochi_installati, impostazioni, info_app, note_giochi,
                  percorsi, piano_analisi)
from core.catalogo_giochi import (SEZIONI_FILTRI, caratteristiche_gioco, classe_del_gioco, filtri_da_mostrare,
                                   scopri_giochi)
from core.motori_bt import MOTORI, giocabile_dai_motori, motore_della_classe
from core.opzioni_arresto import opzioni_del_gioco
from core.output_config import DESCRIZIONI_METRICHE
from core.partita_mano import motivo_non_giocabile
from core.resoconto import colonne_del_gioco
from core.lingua import tr, traduci
from ui import mazzi_carte, palette
from web import archivio, mano, wizard
from web.rifiuto import Rifiuto

#: analisi e replay che possono girare insieme (uno per processore, senza esagerare)
MASSIMO_LAVORI = max(1, min(4, (os.cpu_count() or 2) - 1))
#: lavori finiti che si tengono (per i mazzi notevoli da rivedere)
LAVORI_TENUTI = 12


# =============================================================================
# Giochi
# =============================================================================

class Catalogo:
    """I giochi installati, ricaricati quando un file cambia (es. dall'applicazione)."""

    def __init__(self):
        self._blocco = threading.Lock()
        self._impronta = None
        self._moduli: dict = {}
        self.errori: list = []

    def moduli(self) -> dict:
        """{nome del file: modulo}, in ordine di nome mostrato."""
        with self._blocco:
            impronta = [(f, os.path.getmtime(f)) for f in giochi_installati.elenco().values()]
            if impronta != self._impronta:
                trovati, self.errori = scopri_giochi()
                self._moduli = {giochi_installati.nome_file(m): m for m in trovati.values()}
                self._impronta = impronta
            return self._moduli

    def modulo(self, nome: str):
        modulo = self.moduli().get(nome)
        if modulo is None:
            raise Rifiuto(tr("Questo gioco non è installato."), 404)
        return modulo


catalogo = Catalogo()


def elenco_giochi() -> dict:
    """I giochi con le loro caratteristiche, e i filtri della lista."""
    try:
        giocati = {v["gioco"]: v for v in db_partite.riepilogo()}
    except (sqlite3.Error, OSError):
        giocati = {}
    note = note_giochi.tutte()
    giochi = []
    for file, modulo in catalogo.moduli().items():
        c = caratteristiche_gioco(modulo)
        c["struttura"] = sorted(c["struttura"])
        c.update(note=file in note, mano=bool(giocati.get(file, {}).get("giocate")),
                 analisi=bool(giocati.get(file, {}).get("analisi")))
        giochi.append({"file": file, "nome": modulo.GIOCO_INFO.get("nome", file),
                       "modificato": giochi_installati.modificato(file), "caratteristiche": c,
                       "piano": piano_analisi.caratteristiche(modulo),
                       "confronto": giocabile_dai_motori(classe_del_gioco(modulo))})
    return {"applicazione": tr(info_app.NOME), "versione": info_app.VERSIONE,
            "modalita": percorsi.nome_modalita(), "giochi": giochi,
            "filtri": [{"chiave": k, "titolo": t, "sezione": traduci(SEZIONI_FILTRI.get(k)), "voci": v}
                       for k, t, v in filtri_da_mostrare()],
            "errori": [f"{f}: {e.strip().splitlines()[-1]}" for f, e in catalogo.errori]}


def _ingressi(modulo) -> list[dict]:
    return [p for p in modulo.GIOCO_INFO.get("input", []) if isinstance(p, dict)]


def _motore(modulo) -> str | None:
    """Il motore del gioco, se è un S_ che può usarne altri."""
    classe = classe_del_gioco(modulo)
    if any(p.get("chiave") == "lookahead_max" for p in _ingressi(modulo)) and giocabile_dai_motori(classe):
        return motore_della_classe(classe)
    return None


def _soglia(modulo) -> int | None:
    """I punti che servono per vincere, nei giochi a punti."""
    return next((v.SOGLIA for v in vars(modulo).values()
                 if isinstance(v, type) and hasattr(v, "SOGLIA")), None)


def modulo_del_gioco(nome: str):
    """Il modulo di un gioco installato, o di uno in prova dal wizard."""
    return wizard.modulo_in_prova(nome) if wizard.e_prova(nome) else catalogo.modulo(nome)


def scheda_gioco(nome: str) -> dict:
    """Regole, parametri e colonne delle statistiche di un gioco."""
    return scheda_del_modulo(nome, modulo_del_gioco(nome))


def _tradotto(p: dict) -> dict:
    """Un parametro del gioco col nome nella lingua in uso (le scelte restano quelle del gioco)."""
    return {**p, "etichetta": tr(p.get("etichetta", p.get("chiave", "")))}


def scheda_del_modulo(nome: str, modulo) -> dict:
    from ui.analisi_gioco import descrizione_html
    info = modulo.GIOCO_INFO
    motore = _motore(modulo)
    uscita = info["output"]
    return {
        "file": nome, "nome": info.get("nome", nome),
        # i colori sono quelli di /tema.css, non quelli letti all'avvio
        "descrizione": descrizione_html(info.get("descrizione", ""))
        .replace(palette.ACCENT, "var(--accent)").replace(palette.MUTED, "var(--muted)"),
        "nota": "" if wizard.e_prova(nome) else note_giochi.leggi(nome),
        "prova": wizard.e_prova(nome),
        "parametri": [{k: p.get(k) for k in ("chiave", "etichetta", "tipo", "min", "max", "default",
                                             "opzioni", "forzato")} for p in map(_tradotto, _ingressi(modulo))],
        "motore": motore,
        "motori": [{"id": m.id, "sigla": m.sigla, "nome": tr(m.nome), "breve": tr(m.breve)}
                   for m in MOTORI.values()] if motore else [],
        "arresto": [{"chiave": c, "etichetta": e, "default": d, "max": m, "aiuto": a}
                    for c, _, e, d, m, a in traduci(opzioni_del_gioco(classe_del_gioco(modulo)))],
        "soglia": _soglia(modulo),
        "vittoria": uscita.vittoria, "asse_x": tr(uscita.asse_x), "asse_y": tr(uscita.asse_y),
        "colonne": [{"chiave": c, "titolo": t, "aiuto": tr(DESCRIZIONI_METRICHE.get(c, ""))}
                    for c, t, _ in colonne_del_gioco(info, motore is not None)],
        "mano": motivo_non_giocabile(modulo),       # perché non si gioca a mano, o None
        "tavolo": giochi_installati.disegno(modulo) is not None or nome == "D_Orologio",
    }


def tema_css() -> str:
    """I colori scelti nell'applicazione, come variabili CSS."""
    colori = palette.colori_tema(*palette.leggi_scelta())
    schema = "light" if palette.e_chiaro(colori) else "dark"
    return (":root{color-scheme:" + schema + ";"
            + f"--quota-tinta:{100 * (1 - palette.SCURISCI_TINTE) if schema == 'light' else 100:g}%;"
            + "".join(f"--{k.lower().replace('_', '-')}:{v};" for k, v in colori.items()) + "}")


def elenco_mazzi() -> dict:
    """I mazzi di carte della libreria e quello scelto nell'applicazione."""
    scelto = mazzi_carte.mazzo_scelto()
    return {"scelto": scelto.id if scelto else "",
            "mazzi": [{"id": m.id, "nome": m.nome, "proporzione": m.proporzione, "dorso": m.dorso}
                      for m in mazzi_carte.elenco_mazzi()]}


def _intero(valore, minimo: int, massimo: int, nome: str) -> int:
    try:
        n = int(valore)
    except (TypeError, ValueError):
        raise Rifiuto(tr("«{nome}» deve essere un numero intero.", nome=nome)) from None
    if not minimo <= n <= massimo:
        raise Rifiuto(tr("«{nome}» deve stare tra {minimo} e {massimo}.", nome=nome, minimo=minimo, massimo=massimo))
    return n


def controlla_parametri(modulo, grezzi: dict) -> dict:
    """I parametri arrivati dalla pagina, solo quelli che il gioco conosce e nei limiti."""
    if not isinstance(grezzi, dict):
        raise Rifiuto(tr("Parametri non validi."))
    params = {}
    for p in _ingressi(modulo):
        chiave, nome = p["chiave"], tr(p.get("etichetta", p["chiave"]))
        valore = grezzi.get(chiave, p.get("default"))
        if p["tipo"] == "intero":
            valore = _intero(valore, p.get("min", 0), p.get("max", 999999), nome)
        elif p["tipo"] == "scelta":
            if valore not in p.get("opzioni", []):
                raise Rifiuto(tr("«{nome}»: scelta non prevista.", nome=nome))
        elif p.get("forzato"):
            valore = bool(p.get("default"))
        else:
            valore = bool(valore)
        params[chiave] = valore
        if chiave == "n_round" and grezzi.get("n_round_max"):
            massimo = _intero(grezzi["n_round_max"], 0, p.get("max", 999999), tr("fino a"))
            if massimo > valore:
                params["n_round_max"] = massimo
    if _soglia(modulo) is not None and grezzi.get("soglia_a"):
        da = _intero(grezzi.get("soglia_da"), 1, 9999, tr("Soglia da"))
        params.update(soglia_da=da, soglia_a=max(da, _intero(grezzi["soglia_a"], 1, 9999, tr("Soglia a"))),
                      soglia_passo=_intero(grezzi.get("soglia_passo"), 1, 9999, tr("Passo")))
    if grezzi.get("_seme"):
        params["_seme"] = _intero(grezzi["_seme"], 1, 999_999_999, tr("Seme"))
    for chiave, _, nome, predefinito, massimo, _ in opzioni_del_gioco(classe_del_gioco(modulo)):
        if chiave in grezzi:
            valore = _intero(grezzi[chiave], 1, massimo, nome)
            if valore != predefinito:
                params[chiave] = valore
    motore = _motore(modulo)
    if motore is not None:
        params["_motore"] = grezzi.get("_motore") or motore
        if params["_motore"] not in MOTORI:
            raise Rifiuto(tr("Motore di ricerca sconosciuto."))
    return params


# =============================================================================
# Analisi e replay
# =============================================================================

class Lavoro:
    """Un processo ``web.lavoro`` e le notizie che ha mandato finora."""

    def __init__(self, gioco: str, nome: str, params: dict, area=None, modulo=None, piano: str | None = None,
                 confronto: bool = False):
        """`confronto`: le partite di un piano di confronto. `modulo`: il gioco di un'analisi da registrare nel Database Partite, nel piano `piano`."""
        self.id = uuid.uuid4().hex
        self.gioco, self.nome, self.params = gioco, nome, params
        self.modulo, self.piano = modulo, piano
        self.registrata, self.guasto = False, None
        self.avanzamento = (0, 0)
        self.notizie: list = []
        self.notevoli: dict = {}
        self.finito = False
        self._novita = threading.Condition()
        opzioni = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        self._processo = subprocess.Popen(
            [sys.executable, "-m", "web.lavoro"], cwd=percorsi.PROGRAMMA, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", **opzioni)
        self._opzioni = impostazioni.scelte_qui()       # il filo che ascolta scrive nella stessa lingua
        threading.Thread(target=self._ascolta, daemon=True).start()
        self._scrivi(json.dumps({"gioco": gioco, "params": params, "area": area,
                                 "opzioni": self._opzioni, "confronto": confronto,
                                 "file": wizard.file_della_prova(gioco) if wizard.e_prova(gioco) else None}))

    def _scrivi(self, riga: str):
        try:
            self._processo.stdin.write(riga + "\n")
            self._processo.stdin.flush()
        except (OSError, ValueError):
            pass                        # il processo è già finito

    def _aggiungi(self, nome: str, dati):
        with self._novita:
            # dell'avanzamento serve solo l'ultimo, ma chi legge conta le notizie
            self.notizie.append([nome, dati])
            if nome == "progresso":
                self.avanzamento = tuple(dati)
            self._novita.notify_all()

    def _ascolta(self):
        with impostazioni.solo_qui(self._opzioni):
            self._ascolta_processo()

    def _ascolta_processo(self):
        concluso = False
        try:
            for riga in self._processo.stdout:
                nome, dati = json.loads(riga)
                if nome == "notevole":
                    self.notevoli[dati["tipo"]] = dati
                elif nome == "fine":
                    self._registra(dati["interrotta"])
                concluso = concluso or nome in ("fine", "errore")
                self._aggiungi(nome, dati)
        except (ValueError, OSError) as e:
            self._aggiungi("errore", tr("Notizia non leggibile dal processo dell'analisi: {errore}", errore=e))
            concluso = True
        codice = self._processo.wait()
        if not concluso:
            self._aggiungi("errore", tr("L'analisi si è interrotta da sola (codice {codice}).", codice=codice))
        with self._novita:
            self.finito = True
            self._novita.notify_all()

    def _registra(self, interrotta: bool):
        """L'analisi finita (o fermata) entra nel Database Partite, come nell'applicazione."""
        if self.modulo is None:
            return
        try:
            self.registrata = archivio.registra(
                self.gioco, self.modulo, self.params, [d["dati"] for n, d in self.notizie if n == "stat"],
                [d for n, d in self.notizie if n == "serie"], interrotta,
                next((len(d["mazzo"]) for d in self.notevoli.values()), None), self.piano)
        except (sqlite3.Error, OSError) as e:
            self.guasto = tr("analisi non salvata nel database partite: {errore}", errore=e)
            self._aggiungi("riga", [self.guasto[0].upper() + self.guasto[1:] + "\n", "warn"])

    def aspetta(self, attesa: float) -> bool:
        """True se il lavoro è finito entro `attesa` secondi."""
        with self._novita:
            return self._novita.wait_for(lambda: self.finito, attesa)

    def novita(self, da: int, attesa: float) -> dict:
        """Le notizie dalla numero ``da``; se non ce ne sono aspetta fino a ``attesa`` secondi."""
        with self._novita:
            self._novita.wait_for(lambda: self.finito or len(self.notizie) > da, attesa)
            nuove, n = self.notizie[da:], len(self.notizie)
            finito = self.finito
        avanti = [x for x in nuove if x[0] == "progresso"][-1:]
        return {"notizie": [x for x in nuove if x[0] != "progresso"] + avanti,
                "prossima": n, "finito": finito}

    def ferma(self):
        self._scrivi("stop")

    def uccidi(self):
        if self._processo.poll() is None:
            self._processo.kill()


_lavori: dict[str, Lavoro] = {}
_blocco = threading.Lock()


def _avvia(crea) -> dict:
    with _blocco:
        if sum(not v.finito for v in _lavori.values()) >= MASSIMO_LAVORI:
            raise Rifiuto(tr("Girano già {n} analisi: aspetta che una finisca o fermala.",
                             n=MASSIMO_LAVORI), 409)
        for vecchio in [k for k, v in _lavori.items() if v.finito][:-LAVORI_TENUTI]:
            del _lavori[vecchio]
        nuovo = crea()
        _lavori[nuovo.id] = nuovo
        return {"id": nuovo.id}


def lavoro(id_lavoro: str) -> Lavoro:
    trovato = _lavori.get(id_lavoro)
    if trovato is None:
        raise Rifiuto(tr("Questa analisi non è più in memoria: rilanciala."), 404)
    return trovato


def avvia_analisi(gioco: str, grezzi: dict) -> dict:
    modulo = modulo_del_gioco(gioco)
    params = controlla_parametri(modulo, grezzi)
    return _avvia(lambda: Lavoro(gioco, modulo.GIOCO_INFO.get("nome", gioco), params,
                                 modulo=None if wizard.e_prova(gioco) else modulo))


def parametri_notevole(params: dict, voce: dict) -> dict:
    """I parametri con cui è stata trovata una partita notevole."""
    params = {k: v for k, v in params.items() if k != "n_round_max"}
    if voce.get("n_round") is not None and "n_round" in params:
        params["n_round"] = voce["n_round"]
    if voce.get("lk") is not None and "lookahead_max" in params:
        params["lookahead_max"] = voce["lk"]
    return params


def _notevole(id_analisi: str, tipo: str) -> tuple[Lavoro, list, dict]:
    """(analisi, mazzo notevole, parametri con cui è stato trovato)."""
    analisi = lavoro(id_analisi)
    voce = analisi.notevoli.get(tipo)
    if voce is None:
        raise Rifiuto(tr("Questa analisi non ha una partita di questo tipo."), 404)
    return analisi, voce["mazzo"], parametri_notevole(analisi.params, voce)


def avvia_replay(id_analisi: str, tipo: str, area) -> dict:
    """Rigioca un mazzo notevole."""
    analisi, mazzo, params = _notevole(id_analisi, tipo)
    try:
        area = [int(area[0]), int(area[1])]
    except (TypeError, ValueError, IndexError, KeyError):
        area = None
    params.update(_mazzo_fisso=mazzo, n_partite=1)
    return _avvia(lambda: Lavoro(analisi.gioco, analisi.nome, params, area=area))


def salva_mazzo(id_analisi: str, tipo: str) -> dict:
    """Salva un mazzo notevole tra i «File salvati» dell'applicazione, che può rigiocarlo."""
    analisi, mazzo, params = _notevole(id_analisi, tipo)
    if wizard.e_prova(analisi.gioco):
        raise Rifiuto(tr("Il gioco è in prova: il mazzo si salva solo con un gioco installato."))
    try:
        percorso = percorsi.proposta("mazzi", file_salvati.nome_file_mazzo(analisi.gioco))
        file_salvati.scrivi_mazzo(percorso, analisi.gioco, mazzo, params)
    except OSError as e:
        raise Rifiuto(tr("Mazzo non salvato: {errore}", errore=e), 500) from None
    return {"file": percorsi.mostra(percorso)}


def gioca_a_mano(dati: dict) -> dict:
    """Una partita a mano nuova, con i parametri della pagina."""
    return apri_mano(modulo_del_gioco(dati.get("gioco")), dati, registra=True)


def apri_mano(modulo, dati: dict, registra: bool = False) -> dict:
    params = controlla_parametri(modulo, dati.get("params"))
    if not wizard.e_prova(dati["gioco"]):
        return mano.nuova(modulo, params, dati, registra)
    try:
        return mano.nuova(modulo, params, dati)
    except Rifiuto:
        raise
    except Exception as e:          # il gioco in costruzione non sa ancora distribuire le carte
        raise Rifiuto(tr("Con la configurazione attuale le carte non si possono distribuire "
                         "({tipo}: {errore}). Controlla «Cosa resta da fare», le zone e la "
                         "distribuzione.", tipo=type(e).__name__, errore=e)) from None


# =============================================================================
# Wizard
# =============================================================================

def _base(dati: dict):
    """Il gioco da cui viene il disegno del tavolo, se c'è."""
    return catalogo.modulo(dati["base"]) if dati.get("base") else None


def wizard_apri(dati: dict) -> dict:
    return wizard.apri(catalogo.modulo(dati.get("gioco")))


def wizard_genera(dati: dict) -> dict:
    return wizard.genera(dati, _base(dati))


def wizard_prova(dati: dict) -> dict:
    """La scheda del gioco in prova, come quella di un gioco installato."""
    return scheda_gioco(wizard.prova(dati, _base(dati))["id"])


def wizard_tavolo(dati: dict) -> dict:
    return wizard.tavolo(dati, _base(dati))


def chiudi_tutto():
    """Ferma i processi ancora in corso (il server si spegne)."""
    from web import piani
    for v in list(_lavori.values()):
        v.uccidi()
    piani.chiudi()
    wizard.chiudi()
