"""
web/mano.py
===========
«Gioca a mano» nella versione web: le partite aperte e quello che la pagina deve disegnare.
Le regole sono quelle dell'applicazione (``core/partita_mano.py``), la disposizione delle
carte pure (``core/tavolo_mano.py``); la pagina manda clic e trascinamenti e riceve il tavolo.

Il tavolo è un dizionario: le pile hanno un numero (``k``, la posizione in ``posti``) e le carte
coperte arrivano come ``##``, senza dire quali sono. ``turno`` cambia a ogni posizione:
un'azione pensata su un tavolo vecchio non si fa.
"""
import os
import sqlite3
import threading
import uuid
from collections import Counter
from datetime import datetime

from core import db_partite, impostazioni
from core.partita_mano import (Partita, carte_sparite, copia_isolata, motivo_non_giocabile, regole_obbligate,
                               regole_riempimento, voli_delle_carte)
from core.vocabolario_wizard import JOLLY
from core.tavolo_mano import _A_FILE, _CARTA_SINGOLA, DisposizioneTavolo
from core.lingua import data_ora, tr
from giochi.costanti import SEMI, SEMI_ICON, VALORI52
from ui.palette import ACCENT2, AMBER, WARN
from web.rifiuto import Rifiuto

#: partite aperte insieme: aprendone un'altra si chiude la più vecchia
MASSIMO_PARTITE = 8
#: misure ammesse per il tavolo chiesto dal browser
AREA_MINIMA, AREA_MASSIMA = (640, 440), (2600, 1600)
#: ms tra una mossa e l'altra di «Finisci la partita»
PASSO_FINALE = 160

_TONI = {ACCENT2: "win", WARN: "warn", AMBER: "amber"}


def _r(*numeri) -> list:
    return [round(n, 1) for n in numeri]


def _testo(carta) -> str:
    valore, seme = carta
    return ("A" if str(valore) == "1" else str(valore)) + SEMI_ICON.get(seme, seme)


class TavoloWeb(DisposizioneTavolo):
    """Il tavolo della pagina: solo misure ed evidenze, disegna il browser."""

    def __init__(self, partita):
        self.f = partita
        self._larga, self._alta = AREA_MINIMA
        self.forma = 1.45
        self.evidenzia, self.evidenzia_carte = {}, set()

    def width(self):
        return self._larga

    def height(self):
        return self._alta

    def proporzione(self) -> float:
        return self.forma

    def misura(self, larghezza, altezza):
        self._larga = max(AREA_MINIMA[0], min(int(larghezza), AREA_MASSIMA[0]))
        self._alta = max(AREA_MINIMA[1], min(int(altezza), AREA_MASSIMA[1]))


class PartitaWeb(Partita):
    """Una partita a mano aperta nella pagina."""

    def __init__(self, modulo, params: dict | None = None, registra: bool = False):
        self._prepara(modulo)
        self.registra = registra        # nel Database Partite, come nell'applicazione
        self.id = uuid.uuid4().hex
        self.blocco = threading.Lock()
        predefiniti = {p["chiave"]: p.get("default") for p in modulo.GIOCO_INFO.get("input", [])
                       if "chiave" in p}
        self.params = {k: v for k, v in {**predefiniti, **(params or {})}.items() if k != "n_partite"}
        self.tavolo = TavoloWeb(self)
        self.turno = 0
        self.scelte = {"riempi": bool(impostazioni.valore("riempi_vuoti")),
                       "obbligate": bool(impostazioni.valore("mosse_obbligate"))}
        self._possibili = {"riempi": bool(regole_riempimento(self.config)),
                           "obbligate": bool(regole_obbligate(self.config))}
        # effetti speciali: il tavolo prima della mossa, e se la pagina deve distribuire le carte
        self._foto, self._volo, self._distribuisci = None, False, False

    def riempie_vuoti(self) -> bool:
        return self._possibili["riempi"] and self.scelte["riempi"]

    def fa_obbligate(self) -> bool:
        return self._possibili["obbligate"] and self.scelte["obbligate"]

    def ricerca_scelta(self) -> tuple:
        return int(self.params.get("lookahead_max") or 1), self.params.get("_motore") or "gioco"

    def _avvia(self, mazzo=None):
        self._inizia(mazzo, None, {k: v for k, v in self.params.items() if not k.startswith("_")})
        self._foto, self._volo = None, False
        self._distribuisci = impostazioni.effetti_carte()

    # ── effetti speciali: li disegna la pagina (mano.js) ──────────────
    def _foto_tavolo(self):
        if not impostazioni.effetti_carte():
            return None
        t = self.tavolo
        t._contatore = {}
        t._calcola()
        return ({k: list(v) for k, v in self.pile.items()},
                {(k, i): (r, coperta) for r, k, i, coperta in t._carte}, dict(t._posti))

    def _effetti_dopo(self, foto, volo=False):
        # si calcolano in `stato`, sul tavolo com'è alla fine dell'azione
        self._foto = self._foto or foto
        self._volo = self._volo or volo

    def _effetti(self, numero: dict, disegnate: dict) -> dict:
        """Che cosa la pagina deve animare; `disegnate`: {(pila, indice): posto in «carte»}."""
        out = {"distribuisci": self._distribuisci, "scoppi": [], "voli": [], "sotto": []}
        foto, volo = self._foto, self._volo
        self._foto, self._volo, self._distribuisci = None, False, False
        if foto is None:
            return out
        prima, posti_prima, pile_prima = foto
        t = self.tavolo

        def rett(r):
            return _r(r.x(), r.y(), r.width(), r.height())

        def testo(carta, coperta):
            return "##" if coperta else _testo(carta)

        for k, i in carte_sparite(prima, posti_prima, self.pile):
            r, coperta = posti_prima[(k, i)]
            out["scoppi"].append([*rett(r), testo(prima[k][i], coperta), numero[k], i])
        if not volo:
            return out
        posti_dopo = {(k, i): (r, coperta) for r, k, i, coperta in t._carte}
        voli, sotto = voli_delle_carte(prima, self.pile, posti_prima, posti_dopo, pile_prima, t._posti)
        for carta, coperta, da, a, arrivo, partenza in voli:
            # una carta mai vista che va dove non si vede resta coperta
            nota = partenza in posti_prima and not posti_prima[partenza][1]
            out["voli"].append([testo(carta, coperta or (arrivo is None and not nota)), rett(da), rett(a),
                                disegnate.get(arrivo, -1)])
        out["sotto"] = [[*rett(r), testo(carta, coperta)] for carta, coperta, r in sotto]
        return out

    # ── azioni della pagina ───────────────────────────────────────────
    def fai(self, dati: dict):
        """Un'azione della pagina: ``azione`` e i suoi dati."""
        azione = dati.get("azione")
        if azione == "misura":
            self.misura(dati)
            return
        if dati.get("turno") != self.turno:
            return                      # il tavolo è cambiato: la pagina riceve quello di adesso
        self.turno += 1
        self._finendo = False
        if azione in ("lascia", "doppio", "clic"):
            chiavi = list(self.pile)
            k, i, dest = (self._numero(dati.get(n)) for n in ("k", "i", "dest"))
            k = chiavi[k] if k is not None and k < len(chiavi) else None
            dest = chiavi[dest] if dest is not None and dest < len(chiavi) else None
            if k is None or (azione != "clic" and (i is None or i >= len(self.pile[k]))):
                raise Rifiuto(tr("Mossa non valida."))
            if azione == "lascia":
                self.lascia(k, i, dest)
            elif azione == "doppio":
                self.doppio_clic(k, i)
            else:
                self.clic(k, i)
        elif azione == "pulsante":
            pulsanti, n = self.pulsanti_tavolo(), self._numero(dati.get("n"))
            if n is None or n >= len(pulsanti):
                raise Rifiuto(tr("Pulsante non valido."))
            self.clic_pulsante(pulsanti[n])
        elif azione == "prosegui":
            self._fine_attesa()
        elif azione == "annulla":
            self.annulla()
        elif azione == "suggerisci":
            self.suggerisci()
        elif azione == "spiega":
            n = self._numero(dati.get("n"))
            if self._in_attesa or n is None or n >= len(self.mosse):
                raise Rifiuto(tr("Mossa non valida."))
            self.spiega_mossa(self.mosse[n], self.testo_mossa(self.mosse[n].mossa))
        elif azione == "tavolo":
            self.mossa_tavolo()
        elif azione == "finale":
            if self.puo_chiudere_persa():
                self.chiudi_persa()
                return
            self._finendo = True
            self._finendo = self.passo_finale()
        elif azione == "rigioca":
            self._avvia(self._mazzo)
        elif azione == "scelta":
            if dati.get("nome") not in self.scelte:
                raise Rifiuto(tr("Scelta non valida."))
            self.scelte[dati["nome"]] = bool(dati.get("acceso"))
            if not self._in_attesa:
                fatte = self._automatiche()
                if fatte:
                    self._aggiorna(tr("Fatto") + fatte)
        else:
            raise Rifiuto(tr("Azione sconosciuta."))

    @staticmethod
    def _numero(valore) -> int | None:
        return valore if isinstance(valore, int) and not isinstance(valore, bool) and valore >= 0 else None

    def misura(self, dati: dict):
        try:
            self.tavolo.misura(*dati["area"])
            forma = float(dati.get("forma") or 1.45)
        except (TypeError, ValueError, KeyError, OverflowError):
            raise Rifiuto(tr("Misura del tavolo non valida.")) from None
        self.tavolo.forma = forma if 1.0 <= forma <= 2.5 else 1.45

    # ── il tavolo per la pagina ───────────────────────────────────────
    def stato(self) -> dict:
        t = self.tavolo
        t._contatore = {}
        t._calcola()
        numero = {k: n for n, k in enumerate(self.pile)}
        tutte = impostazioni.conta_carte()
        disegnate = {(k, i) for _, k, i, _ in t._carte}
        posti, segni = [], self.segni_pile()
        for k in self.pile:
            r, carte = t._posti.get(k), self.pile[k]
            if r is None:
                posti.append(None)
                continue
            posto = {"r": _r(r.x(), r.y(), r.width(), r.height()), "testo": t._testo_posto(k),
                     "vuoto": not carte and self.tipo_zona(k) not in _A_FILE,
                     "angolo": t._angoli.get(k, 0)}
            if self.carta_sola(k):
                posto["singola"] = True
            if self.tipo_zona(k) == "pila_coperta":
                posto["tallone"] = True
                if carte and self.tallone_prendibile(k):
                    # la carta si vede appena la si prende, anche da un tallone coperto
                    posto["prendibile"] = _testo(carte[-1])
            if len(carte) > 1 and (k, len(carte) - 2) not in disegnate:
                # quella che si scopre trascinando via la cima
                sotto = len(carte) - 2
                posto["sotto"] = "##" if sotto in t._coperte_pile.get(k, ()) else _testo(carte[sotto])
            if k in t.evidenzia:
                posto["evidenzia"] = True
            if k in segni:
                posto["segno"] = segni[k]
            posti.append(posto)
        carte = []
        for r, k, i, coperta in t._carte:
            n = len(self.pile[k])
            carte.append([numero[k], i, *_r(r.x(), r.y(), r.width(), r.height()),
                          "##" if coperta else _testo(self.pile[k][i]),
                          t._angoli.get((k, i) if k in t._stese else k, 0),
                          t._testo_numero(k) if i == n - 1 and t._con_numero(k, tutte) else "",
                          int((k, i) in t.evidenzia_carte),
                          round(t._indici_destra.get((k, i), 0), 1)])
        finita = self._esito_attuale is not None
        effetti = self._effetti(numero, {(k, i): n for n, (_, k, i, _) in enumerate(t._carte)})
        return {
            "id": self.id, "turno": self.turno, "nome": self.nome,
            "larghezza": t.width(), "altezza": t.height(), "carta": _r(t.cw, t.ch),
            "posti": posti, "carte": carte,
            "nomi": [[*_r(p.x(), p.y()), testo] for p, testo in t._etichette],
            "semi": [[*_r(r.x(), r.y(), r.width(), r.height()), SEMI_ICON.get(s, s)]
                     for r, s in t._semi_righe],
            "contatori": [[*_r(r.x(), r.y(), r.width(), r.height()), str(t._valore_contatore(n))]
                          for n, r in t._contatore.items()],
            "pulsanti": [{"r": _r(r.x(), r.y(), r.width(), r.height()), "testo": i["testo"],
                          "rimasti": i["rimasti"], "attivo": i["attivo"]}
                         for i in self.pulsanti_tavolo() for r in (t._rettangolo_pulsante(i),)],
            "messaggio": self.messaggio, "tono": _TONI.get(self.colore, ""),
            "esito": self._esito_attuale, "fatte": self._mosse_fatte, "possibili": len(self.mosse),
            "rimaste": list(self.conto_rimaste),
            "annulla": bool(self._storia), "suggerisci": bool(self.mosse),
            "finisci": bool(self._strada_vinta) or self.puo_chiudere_persa(), "finendo": self._finendo and not finita,
            "tavolo": (self.di_tavolo[0].descrizione().replace("_", " ").capitalize()
                       if self.di_tavolo and not finita and not self._in_attesa
                       and self.di_tavolo[0].descrizione() not in self.con_pulsante else ""),
            "attesa": self.ritardo_automatiche if self._in_attesa else 0,
            "effetti": effetti, "salvabile": self.registra, "scelte": {n: self.scelte[n] for n, si in self._possibili.items() if si},
        }


def _mazzo(grezzo) -> list | None:
    """Il mazzo di una partita notevole mandato dalla pagina, se è fatto di carte vere."""
    if grezzo is None:
        return None
    try:
        mazzo = [(str(v), str(s)) for v, s in grezzo]
    except (TypeError, ValueError):
        raise Rifiuto(tr("Mazzo non valido.")) from None
    vere = {(str(v), s) for v in VALORI52 for s in SEMI} | {JOLLY}
    if not 0 < len(mazzo) <= 416 or not set(mazzo) <= vere or max(Counter(mazzo).values()) > 32:
        raise Rifiuto(tr("Mazzo non valido."))
    return mazzo


_partite: dict[str, PartitaWeb] = {}
_blocco = threading.Lock()


def nuova(modulo, params: dict, dati: dict, registra: bool = False) -> dict:
    """Apre una partita: ``dati`` ha la misura del tavolo e, se c'è, il mazzo da giocare."""
    motivo = motivo_non_giocabile(modulo)
    if motivo:
        raise Rifiuto(motivo)
    partita = PartitaWeb(copia_isolata(modulo), params, registra)
    partita.misura(dati)
    partita._avvia(_mazzo(dati.get("mazzo")))
    with _blocco:
        while len(_partite) >= MASSIMO_PARTITE:
            del _partite[next(iter(_partite))]
        _partite[partita.id] = partita
    return partita.stato()


def salva(dati: dict) -> dict:
    """«Salva partita»: il mazzo di partenza e i parametri nel Database Partite, per rigiocarla."""
    partita = _partite.get(dati.get("id"))
    if partita is None:
        raise Rifiuto(tr("Questa partita non è più in memoria: iniziane un'altra."), 404)
    if not partita.registra:
        raise Rifiuto(tr("Il gioco è in prova: la partita si salva solo con un gioco installato."))
    titolo = str(dati.get("titolo") or "").strip()[:200] or f"{partita.nome} — {data_ora(datetime.now())}"
    with partita.blocco:
        try:
            db_partite.salva_partita(
                os.path.splitext(os.path.basename(partita.modulo.__file__))[0], partita.nome, titolo, partita._mazzo,
                {k: v for k, v in partita.params.items() if not k.startswith("_")}, partita._mosse_fatte,
                partita._risultato_partita(), partita._esito_attuale == "vittoria")
        except (sqlite3.Error, OSError) as e:
            raise Rifiuto(tr("Partita non salvata: {errore}", errore=e), 500) from None
    return {"titolo": titolo}


def azione(dati: dict) -> dict:
    """Un'azione su una partita aperta; restituisce il tavolo com'è dopo."""
    partita = _partite.get(dati.get("id"))
    if partita is None:
        raise Rifiuto(tr("Questa partita non è più in memoria: iniziane un'altra."), 404)
    with partita.blocco:
        if dati.get("azione") == "mosse":       # solo i testi, per il menu: il tavolo non cambia
            return {"mosse": [] if partita._in_attesa else [partita.testo_mossa(m.mossa) for m in partita.mosse]}
        partita.fai(dati)
        return partita.stato()
