"""
ui/gioco_automatico.py
======================
Giocatore automatico della finestra «Gioca una partita…» (``ui/gioca_partita.py``)
e del confronto dei motori (``tools/confronta_bt.py``).

Sceglie le mosse una alla volta, così la finestra può mostrarle con calma:

* giochi D_ (senza look-ahead): la prima mossa, nell'ordine delle regole, che porta
  a una posizione mai vista, come il loro ``gioca()``;
* giochi S_: il motore scelto (``core/motori_bt.py``). Il motore «gioco» è il
  ``_valuta`` del gioco con la stessa memoria (memo) e le stesse regole del
  ``gioca()`` generato (:meth:`GiocatoreAutomatico._regole_pilota`): da PESCA_DOPO
  mosse senza un nuovo record si va per la strada più corta verso la mossa che
  supera il record, o si pesca se si è fermi; per pescare si riempiono prima le
  pile vuote (Spider); resa dopo STALLO mosse senza record. La partita è
  identica a quella della simulazione. Gli altri motori cambiano solo la
  valutazione delle mosse; le regole del pilota sono le stesse.

Motore e profondità si possono cambiare tra una mossa e l'altra
(:meth:`GiocatoreAutomatico.imposta_motore`, :meth:`imposta_lookahead`): ogni motore
ha la sua memoria, le cui chiavi contengono la profondità, quindi restano valide.

Per far vedere l'esplorazione, con il motore «gioco» durante la decisione ``_valuta``
e ``_applica_mossa`` dell'istanza vengono intercettati; gli altri motori registrano
da soli le posizioni visitate (``core.motori_bt.Ricerca``). Ogni posizione valutata
diventa un :class:`Nodo`.

Per la modalità passo passo (debug) lo stato del giocatore si salva prima di ogni
mossa (:meth:`GiocatoreAutomatico.salva_stato`) e si ripristina tornando indietro:
posizioni viste, record, stallo, generatore della mossa a caso e le memorie
(troncate alle voci che c'erano: i dizionari conservano l'ordine di inserimento e
le ricerche aggiungono soltanto), così la scelta ricalcolata con lo stesso motore e
la stessa profondità è quella che il gioco aveva fatto allora.
"""
from __future__ import annotations

import random
import time
from collections import deque

from core.motori_bt import (MOTORI, MAX_STATI_SALVATI, Decisione, Nodo, Ricerca,
                            copri_tallone, migliore, sbircia_tallone)
from core.motori_bt import sbircia_scarti as _sbircia_scarti_opzione
from core.lingua import tr

__all__ = ["GiocatoreAutomatico", "Decisione", "Nodo", "MOTORI", "senza_sbocco", "cerca_sbocco"]

#: posizioni esplorate al massimo da :func:`senza_sbocco` prima di rinunciare
MAX_POSIZIONI_SBOCCO = 3000


def cerca_sbocco(gioco, record: int, massimo: int = MAX_POSIZIONI_SBOCCO,
                 secondi: float | None = None) -> tuple:
    """Esplora in ampiezza le posizioni raggiungibili da questa. Risponde (verdetto, mossa):

    * «persa»: esplorate *tutte*, nessuna è una vittoria né ha un risultato migliore di
      `record` (il migliore avuto finora in partita; 0 = vittoria);
    * «via»: si può ancora progredire, e `mossa` è la prima della strada più corta;
    * «troppe»: più di `massimo` posizioni o di `secondi` di ricerca, nessun verdetto;
    * «caso»: una mossa pesca a caso, non si può sapere.

    La partita non viene toccata."""
    if not all(hasattr(gioco, a) for a in ("_salva", "_ripristina", "_risultato")):
        return "troppe", None
    rng = gioco._rng.getstate() if hasattr(gioco, "_rng") else None
    partenza = gioco._salva()
    # chiave: lo stato completo, anche i giri del tallone rimasti (che _chiave_posizione
    # ignora): la stessa disposizione con un giro in più permette altre mosse
    viste = {repr(partenza)}
    da_fare = deque([(partenza, None)])     # in ampiezza: le vie d'uscita vicine si trovano subito
    scadenza = None if secondi is None else time.monotonic() + secondi
    try:
        while da_fare:
            if scadenza is not None and time.monotonic() > scadenza:
                return "troppe", None
            posizione, prima = da_fare.popleft()
            gioco._ripristina(posizione)
            mosse = gioco._mosse_da_stato(None)
            if hasattr(gioco, "_esito") and gioco._esito(mosse) is not None:
                continue                            # posizione finale: non si va oltre
            for mossa in mosse:
                gioco._applica_mossa(None, mossa)
                if rng is not None and gioco._rng.getstate() != rng:
                    return "caso", None             # esito a caso: non si può sapere
                salvato = gioco._salva()
                chiave = repr(salvato)
                if chiave not in viste:
                    risultato = gioco._risultato()
                    if risultato == 0 or risultato < record:
                        return "via", prima if prima is not None else mossa
                    if len(viste) >= massimo:
                        return "troppe", None
                    viste.add(chiave)
                    da_fare.append((salvato, prima if prima is not None else mossa))
                gioco._ripristina(posizione)
        return "persa", None
    finally:
        gioco._ripristina(partenza)
        if rng is not None:
            gioco._rng.setstate(rng)


def senza_sbocco(gioco, record: int, massimo: int = MAX_POSIZIONI_SBOCCO) -> bool:
    """True se la partita gira in tondo per sempre (:func:`cerca_sbocco` dice «persa»).
    Per esempio gli assi che vanno e vengono tra le basi e un 2 in colonna."""
    return cerca_sbocco(gioco, record, massimo)[0] == "persa"


class GiocatoreAutomatico:
    """Gioca la partita una mossa alla volta, come il ``gioca()`` del gioco."""

    def __init__(self, gioco, lookahead: int | None = None, motore: str = "gioco",
                 regole_casuali=(), sbircia: bool | None = None,
                 sbircia_scarti: bool | None = None):
        self.gioco = gioco
        #: «Sbircia il tallone» (None: l'opzione generale del menu Opzioni)
        self.sbircia = sbircia_tallone() if sbircia is None else bool(sbircia)
        #: «Sbircia gli scarti» (None: l'opzione generale)
        self.sbircia_scarti = _sbircia_scarti_opzione() if sbircia_scarti is None else bool(sbircia_scarti)
        self.con_lookahead = hasattr(gioco, "_valuta") and hasattr(gioco, "LOOKAHEAD")
        self.lookahead = max(1, int(lookahead or getattr(gioco, "LOOKAHEAD", 1) or 1))
        self.motore = motore if self.con_lookahead and motore in MOTORI else "gioco"
        self.regole_casuali = set(regole_casuali)
        if self.con_lookahead:
            gioco.LOOKAHEAD = self.lookahead
            copri_tallone(type(gioco))
            gioco.SBIRCIA_TALLONE = self.sbircia
            gioco.SBIRCIA_SCARTI = self.sbircia_scarti
        self.viste = {gioco._chiave_posizione()}
        self.memorie: dict[str, dict] = {}
        self.caso = random.Random(repr(getattr(gioco, "_mazzo_orig", "")))
        self.record = gioco._punteggio() if hasattr(gioco, "_punteggio") else 0
        self.stallo = 0
        self.riempiendo = False         # si riempiono le pile vuote per poter pescare
        self.bloccata = False
        self.esplorate = 0              # posizioni esplorate nell'ultima decisione

    @property
    def memo(self) -> dict:
        """La memoria del motore in uso."""
        return self.memorie.setdefault(self.motore, {})

    # ── impostazioni (anche a partita in corso) ───────────────────────
    def imposta_lookahead(self, valore: int):
        self.lookahead = max(1, int(valore))
        if self.con_lookahead:
            self.gioco.LOOKAHEAD = self.lookahead

    def imposta_motore(self, motore: str):
        if self.con_lookahead and motore in MOTORI:
            self.motore = motore

    # ── scelta ────────────────────────────────────────────────────────
    def decidi(self, traccia: bool = True) -> Decisione | None:
        """La prossima mossa, o None se la partita è finita o bloccata."""
        g = self.gioco
        self.esplorate = 0
        # memorie e generatore come erano prima di decidere: tornando indietro si
        # ripristinano questi, così la decisione ricalcolata è la stessa
        self._prima_di_decidere = ({k: len(m) for k, m in self.memorie.items()},
                                   self.caso.getstate())
        if self.bloccata:
            return None
        mosse = g._mosse_da_stato(None)
        if not mosse or (hasattr(g, "_esito") and g._esito(mosse) is not None):
            return None
        if not self.con_lookahead:
            salvato = g._salva()
            for mossa in mosse:
                g._applica_mossa(None, mossa)
                chiave = g._chiave_posizione()
                g._ripristina(salvato)
                if chiave not in self.viste:
                    return Decisione(mossa)
            return None
        g.LOOKAHEAD = self.lookahead
        if self.motore != "gioco":
            dec = self._decidi_motore(mosse, traccia)
        elif traccia:
            dec = self._decidi_tracciando(mosse)
        else:
            dec = self._decidi_lookahead(mosse)
        if dec is not None and (self.motore == "gioco" or MOTORI[self.motore].regola_pesca):
            self._regole_pilota(dec, mosse)
        return dec

    def _regole_pilota(self, dec: Decisione, mosse):
        """Le regole del gioca() generato dopo la valutazione (vedi la scelta in
        core/generatore_gioco.py), con gli stessi confronti e nello stesso ordine.

        Da PESCA_DOPO mosse senza un nuovo record: se una mossa supera il record ma
        tutte lo lasciano a portata, a parità vincerebbe sempre la prima e il
        miglioramento sarebbe rimandato per sempre: si va per la strada più corta.
        Se si è fermi (nessuna mossa migliora la posizione o, dopo GIRO_A_VUOTO mosse,
        nessuna supera il record) si pesca dal tallone invece di spostare carte a
        vuoto; se per pescare non ci devono essere pile vuote, prima si riempiono.

        I giochi generati prima di queste regole (senza ``_piu_vicina``) hanno solo
        la pescata forzata quando nessuna mossa migliora la posizione: si gioca come
        il loro ``gioca()``."""
        g = self.gioco
        if dec.valore is None:
            return
        pesca, riempie = self._pesca_e_riempie(mosse)
        stallo = self.stallo >= g.PESCA_DOPO
        if not hasattr(g, "_piu_vicina"):
            if stallo and dec.valore <= dec.attuale and pesca is not None:
                dec.mossa = pesca
                dec.motivo = (tr("nessuna mossa migliora il punteggio da {stallo} mosse: "
                                 "si pesca dal tallone", stallo=self.stallo))
            return
        fermo = stallo and (dec.valore <= dec.attuale or (
            self.stallo >= g.GIRO_A_VUOTO and dec.valore <= self.record))
        if stallo and dec.valore > self.record:
            pari = [m for m, v in dec.valutate if v is not None and v == dec.valore]
            if len(pari) > 1:
                mossa = self._piu_vicina(pari, dec.valore)
                if mossa != dec.mossa:
                    dec.mossa = mossa
                    dec.motivo = (tr("nessun record da {stallo} mosse: verso il punteggio "
                                     "migliore per la strada più corta", stallo=self.stallo))
        if not hasattr(g, "_pile_vuote"):
            if fermo and pesca is not None:
                dec.mossa = pesca
                dec.motivo = tr("fermi da {stallo} mosse: si pesca dal tallone", stallo=self.stallo)
            return
        vuote = g._pile_vuote()
        riempiendo = self.riempiendo if vuote else False
        tallone = g._carte_tallone() if hasattr(g, "_carte_tallone") else 0
        if riempiendo and pesca is not None:
            dec.mossa, dec.motivo = pesca, tr("pile vuote riempite: si pesca dal tallone")
        elif fermo and pesca is not None:
            dec.mossa = pesca
            dec.motivo = tr("fermi da {stallo} mosse: si pesca dal tallone", stallo=self.stallo)
        elif ((dec.valore <= dec.attuale or riempiendo or fermo)
              and riempie is not None and tallone):
            dec.mossa, dec.riempiendo = riempie, True
            dec.motivo = tr("si riempiono le pile vuote per poter pescare dal tallone")

    def _pesca_e_riempie(self, mosse):
        """La prima mossa verso una posizione nuova che pesca dal tallone e la prima
        che riempie una pila vuota (None se non ce ne sono)."""
        g = self.gioco
        tallone = g._carte_tallone() if hasattr(g, "_carte_tallone") else None
        vuote = g._pile_vuote() if hasattr(g, "_pile_vuote") else None
        pesca = riempie = None
        if tallone is None and vuote is None:
            return pesca, riempie
        rng = g._rng.getstate() if hasattr(g, "_rng") else None
        salvato = g._salva()
        for mossa in mosse:
            g._applica_mossa(None, mossa)
            if g._chiave_posizione() not in self.viste:
                if pesca is None and tallone is not None and g._carte_tallone() != tallone:
                    pesca = mossa
                if riempie is None and vuote is not None and g._pile_vuote() < vuote:
                    riempie = mossa
            g._ripristina(salvato)
        if rng is not None:
            g._rng.setstate(rng)
        return pesca, riempie

    def _piu_vicina(self, pari: list, valore):
        """Tra mosse che valgono `valore`, quella che lo raggiunge in meno mosse (a
        parità la prima): come _piu_vicina del gioca() generato, anche per i giochi
        generati prima; con gli altri motori la stessa ricerca a profondità minori."""
        g = self.gioco
        rng = g._rng.getstate() if hasattr(g, "_rng") else None
        salvato = g._salva()
        scelta, distanza = pari[0], None
        try:
            for mossa in pari:
                if isinstance(mossa, tuple) and mossa and (
                        mossa[0] in self.regole_casuali
                        or (hasattr(g, "_casuale") and g._casuale(mossa))):
                    continue                    # il suo esito non si conosce prima
                d = self.lookahead
                if self.motore == "gioco":
                    g._applica_mossa(None, mossa)
                    chiave = g._chiave_posizione()
                    self.viste.add(chiave)
                    d = next((d for d in range(g.LOOKAHEAD)
                              if g._valuta(d, self.viste, self.memo) >= valore), g.LOOKAHEAD)
                    self.viste.discard(chiave)
                    g._ripristina(salvato)
                else:
                    motore = MOTORI[self.motore]
                    for p in range(self.lookahead):
                        r = Ricerca(g, self.viste, self.memo, p + 1, self.regole_casuali,
                                    self.caso, False, self.sbircia, self.sbircia_scarti)
                        v = motore.valuta(r, [mossa])[0][1]
                        g._ripristina(salvato)
                        if v is not None and v >= valore:
                            d = p
                            break
                if distanza is None or d < distanza:
                    scelta, distanza = mossa, d
        finally:
            g._ripristina(salvato)
            if rng is not None:
                g._rng.setstate(rng)
        return scelta

    def _decidi_lookahead(self, mosse, nuovo_candidato=None) -> Decisione | None:
        """La scelta del ``gioca()`` generato (stesso ordine, stessi confronti)."""
        g = self.gioco
        scelta, valore = None, None
        valutate = []
        attuale = g._punteggio()
        salvato = g._salva()
        n_memo = len(self.memo)
        for mossa in mosse:
            g._applica_mossa(None, mossa)
            chiave = g._chiave_posizione()
            if chiave not in self.viste:
                self.viste.add(chiave)
                v = g._valuta(g.LOOKAHEAD - 1, self.viste, self.memo)
                self.viste.discard(chiave)
                valutate.append((mossa, v))
                if valore is None or v > valore:
                    scelta, valore = mossa, v
            else:
                valutate.append((mossa, None))
                if nuovo_candidato:
                    nuovo_candidato(mossa)       # posizione già vista: scartata
            g._ripristina(salvato)
        if self.esplorate == 0:
            self.esplorate = len(self.memo) - n_memo + len(mosse)   # stima: voci nuove in memoria
        if scelta is None:
            return None
        return Decisione(scelta, valore, attuale, valutate=valutate, esplorate=self.esplorate)

    def _decidi_tracciando(self, mosse) -> Decisione | None:
        """Come _decidi_lookahead, registrando ogni posizione valutata."""
        g = self.gioco
        classe = type(g)
        radice = Nodo(0, None, None)
        pila, nodi, ultima = [radice], [], [None]

        def applica(stato, mossa):
            ultima[0] = mossa
            return classe._applica_mossa(g, stato, mossa)

        def valuta(profondita, viste, memo):
            in_memoria = (g._chiave_posizione(), profondita) in memo
            nodo = Nodo(len(pila), ultima[0],
                        g._salva() if len(nodi) < MAX_STATI_SALVATI else None,
                        in_memoria=in_memoria)
            pila[-1].figli.append(nodo)
            nodi.append(nodo)
            pila.append(nodo)
            try:
                v = classe._valuta(g, profondita, viste, memo)
            finally:
                pila.pop()
            nodo.punteggio = v
            return v

        def scartata(mossa):
            # la mossa porta a una posizione già vista: la si mostra come scartata
            nodo = Nodo(1, mossa, g._salva() if len(nodi) < MAX_STATI_SALVATI else None,
                        gia_vista=True)
            radice.figli.append(nodo)
            nodi.append(nodo)

        g._applica_mossa, g._valuta = applica, valuta
        try:
            dec = self._decidi_lookahead(mosse, scartata)
        finally:
            del g._applica_mossa, g._valuta     # tornano i metodi della classe
        self.esplorate = len(nodi)
        if dec is not None:
            dec.candidati, dec.nodi = radice.figli, nodi
            dec.esplorate = len(nodi)
        return dec

    def _decidi_motore(self, mosse, traccia) -> Decisione | None:
        """Decisione con un motore di core/motori_bt.py."""
        g = self.gioco
        motore = MOTORI[self.motore]
        attuale = g._punteggio()
        rng = g._rng.getstate() if hasattr(g, "_rng") else None
        salvato = g._salva()
        r = Ricerca(g, self.viste, self.memo, self.lookahead, self.regole_casuali,
                    self.caso, traccia, self.sbircia, self.sbircia_scarti)
        try:
            valutate = motore.valuta(r, mosse)
        finally:
            g._ripristina(salvato)
            if rng is not None:
                g._rng.setstate(rng)        # la ricerca non cambia le carte che usciranno
        self.esplorate = r.esplorate
        scelta, valore = migliore(valutate)
        if scelta is None:
            return None
        return Decisione(scelta, valore, attuale, candidati=r.radice.figli, nodi=r.nodi,
                         valutate=valutate, esplorate=r.esplorate)

    # ── indietro (modalità passo passo) ───────────────────────────────
    def salva_stato(self) -> tuple:
        """Lo stato del giocatore prima di una mossa, per poterci tornare."""
        lunghezze, caso = getattr(self, "_prima_di_decidere", None) or (
            {k: len(m) for k, m in self.memorie.items()}, self.caso.getstate())
        return (set(self.viste), lunghezze, self.record, self.stallo, self.bloccata, caso,
                self.riempiendo)

    def ripristina_stato(self, stato: tuple, gioco):
        """Torna allo stato salvato; `gioco` è la partita com'era allora."""
        viste, lunghezze, self.record, self.stallo, self.bloccata, caso, self.riempiendo = stato
        self.viste = set(viste)
        for k, memo in self.memorie.items():
            for chiave in list(memo)[lunghezze.get(k, 0):]:
                del memo[chiave]
        self.caso.setstate(caso)
        self.gioco = gioco
        if self.con_lookahead:
            gioco.LOOKAHEAD = self.lookahead
            gioco.SBIRCIA_TALLONE = self.sbircia
            gioco.SBIRCIA_SCARTI = self.sbircia_scarti

    # ── mossa ─────────────────────────────────────────────────────────
    def applica(self, decisione: Decisione):
        """Fa la mossa scelta e aggiorna posizioni viste, record e stallo."""
        g = self.gioco
        g._applica_mossa(None, decisione.mossa)
        self.viste.add(g._chiave_posizione())
        if not self.con_lookahead:
            return
        self.riempiendo = decisione.riempiendo
        if g._punteggio() > self.record:
            self.record, self.stallo = g._punteggio(), 0
        else:
            self.stallo += 1
            if self.stallo >= g.STALLO:
                self.bloccata = True     # si gira a vuoto, come nel gioca()

    def gioca_fino_alla_fine(self, stop=None, massimo: int = 10_000) -> dict:
        """Partita completa senza grafica (confronto dei motori): risultato, mosse,
        posizioni esplorate in tutto. Con STOP la partita non risulta vinta."""
        mosse, esplorate, fermata = 0, 0, False
        while mosse < massimo:
            if stop and stop():
                fermata = True
                break
            d = self.decidi(traccia=False)
            esplorate += self.esplorate
            if d is None:
                break
            self.applica(d)
            mosse += 1
        ris = self.gioco._risultato()
        return {"risultato": ris, "vinta": ris == 0 and not fermata, "mosse": mosse,
                "esplorate": esplorate, "fermata": fermata}
