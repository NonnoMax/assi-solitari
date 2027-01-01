"""
core/motori_bt.py
=================
Motori di ricerca (BT) intercambiabili per i giochi S_ generati dal wizard.

Un gioco del wizard ha già il suo modo di scegliere la mossa (``_valuta``: il
look-ahead sulle regole, quello della simulazione). Qui gli stessi meccanismi dei
solutori scritti a mano (docs/meccanismi_BT.md) sono riscritti **una volta sola**
sulle funzioni che tutti i giochi del wizard hanno:

* ``_mosse_da_stato(None)``   le mosse legali, nell'ordine delle regole;
* ``_applica_mossa(None, m)`` fa la mossa;
* ``_salva()`` / ``_ripristina(s)`` per provare una mossa e tornare indietro;
* ``_chiave_posizione()``     la posizione (per non ripassarci e per la memoria);
* ``_punteggio()``            la valutazione (più alta è meglio);
* ``_risultato()``            0 = vittoria;
* ``_carte_tallone()``        (se c'è) quante carte restano coperte nel tallone:
  se cambia, la mossa ha pescato.

Così ogni motore funziona con ogni gioco S_ del wizard e si possono confrontare a
parità di gioco e di mazzi (tools/confronta_bt.py, ui/finestra_confronto_bt.py).

Un motore riceve le mosse legali e restituisce, per ognuna, il suo valore
(None = porta a una posizione già vista nella partita, quindi esclusa). La scelta,
la pescata forzata dopo PESCA_DOPO mosse senza miglioramenti e la resa dopo
STALLO mosse sono comuni (``ui/gioco_automatico.py::GiocatoreAutomatico``), così
la differenza tra i motori è solo nella valutazione.

Le mosse di regole con effetto casuale (``mescola``, ``ridistribuisci``) valgono la
posizione da cui partono e non si esplorano oltre: il loro esito non si conosce in
anticipo (e, siccome ``_salva`` dei giochi generati contiene lo stato di ``_rng``,
provarle mostrerebbe proprio il mescolamento vero). Lo stato del generatore si
rimette com'era dopo ogni decisione anche per i giochi generati prima di questa
regola, così la ricerca non cambia le carte che usciranno davvero.

**Sbircia il tallone** (Opzioni, spento in partenza): spento, nessuna ricerca usa
l'ordine delle carte coperte del tallone, che un giocatore vero non conosce. Le
ricerche ad albero si fermano a una pescata (vale la posizione da cui parte, come
una mossa casuale); i motori Monte Carlo e il rollout giocano invece in «mondi»
possibili, con le carte coperte del tallone rimescolate (determinizzazione), e
fanno la media. Il motore standard (``_valuta`` generato) rispetta l'opzione
grazie a :func:`copri_tallone`, senza rigenerare i giochi.

**Sbircia gli scarti** (Opzioni, spento in partenza) conta solo nei giochi con un
pozzo degli scarti riutilizzabile (una regola con effetto ``ricicla_*`` lo rimette
nel tallone: Klondike, Canfield). Spento, il giocatore non ricorda le carte del
pozzo sotto quella in cima: giocare la carta in cima ne scopre una «nuova» (la
ricerca vale la posizione raggiunta e non guarda oltre) e, dopo il primo
riciclo, il tallone è fatto di carte di cui non ricorda l'ordine (le pescate sono
ignote anche con «Sbircia il tallone» acceso). Nei mondi della determinizzazione
anche queste carte si rimescolano.
"""
from __future__ import annotations

import inspect
import math
import random
import re
from dataclasses import dataclass, field

from core import impostazioni
from core.lingua import testi, tr

#: valore di una posizione vinta: più di qualunque punteggio
VITTORIA = 10 ** 9
#: posizioni esplorate al massimo per decisione (oltre: si valuta senza guardare avanti)
LIMITE_NODI = 25_000


def sbircia_tallone() -> bool:
    """L'opzione generale «Sbircia il tallone» (Opzioni; spenta in partenza)."""
    return bool(impostazioni.valore("sbircia_tallone"))


def sbircia_scarti() -> bool:
    """L'opzione generale «Sbircia gli scarti» (Opzioni; spenta in partenza)."""
    return bool(impostazioni.valore("sbircia_scarti"))


_POZZI: dict = {}


def _file_della_classe(classe) -> str:
    """Il file in cui è scritta la classe. I giochi sono caricati senza registrarli in
    ``sys.modules``, quindi ``inspect.getsourcefile`` non lo trova: lo dice il codice
    di un suo metodo (non avvolto da :func:`copri_tallone`)."""
    for c in classe.__mro__[:-1]:     # anche le sottoclassi di classe_con_motore
        for v in vars(c).values():
            codice = getattr(v, "__code__", None)
            if codice is not None and getattr(v, "__module__", None) == c.__module__:
                return codice.co_filename
    return inspect.getsourcefile(classe)


def config_della_classe(classe) -> dict:
    """La configurazione del wizard (riga ``# WIZARD-CONFIG``) scritta in fondo al
    file della classe, o {}."""
    import json
    try:
        with open(_file_della_classe(classe), encoding="utf-8") as f:
            for riga in f:
                if riga.startswith("# WIZARD-CONFIG: "):
                    return json.loads(riga[len("# WIZARD-CONFIG: "):])
    except (OSError, TypeError, ValueError):
        pass
    return {}


def pozzi_riciclabili(classe) -> tuple:
    """Le zone degli scarti che una regola ``ricicla_*`` rimette nel tallone (dalla
    configurazione del wizard scritta in fondo al file del gioco)."""
    if classe not in _POZZI:
        try:
            nomi = tuple(dict.fromkeys(
                m["a_zona"] for m in config_della_classe(classe).get("mosse", [])
                if str(m.get("effetto", "")).startswith("ricicla") and m.get("a_zona")))
        except (TypeError, KeyError, AttributeError):
            nomi = ()
        _POZZI[classe] = nomi
    return _POZZI[classe]


def foto(g, tallone_visto: bool, scarti_visti: bool) -> tuple:
    """Quello che serve per riconoscere, dopo una mossa, una carta nascosta che si
    scopre: (carte nel tallone, tallone ignoto, lunghezze dei pozzi ignoti)."""
    t = g._carte_tallone() if hasattr(g, "_carte_tallone") else None
    pozzi = pozzi_riciclabili(type(g))
    riciclato = getattr(g, "_giri_pesca", 0) > 0
    ignoto = t is not None and (not tallone_visto or (bool(pozzi) and not scarti_visti and riciclato))
    lunghezze = (tuple(len(getattr(g, p, ()) or ()) for p in pozzi)
                 if pozzi and not scarti_visti else ())
    return t, ignoto, lunghezze


def svela(g, f) -> str | None:
    """Dopo una mossa fatta dalla posizione fotografata in `f`: «pescata» se ha
    pescato da un tallone ignoto, «scarti» se ha scoperto una carta del pozzo che il
    giocatore non ricorda, None se non ha scoperto nulla di nascosto."""
    t, ignoto, lunghezze = f
    if ignoto and g._carte_tallone() < t:
        return "pescata"
    if lunghezze:
        for p, n in zip(pozzi_riciclabili(type(g)), lunghezze):
            m = len(getattr(g, p, ()) or ())
            if 1 <= m < n:
                return "scarti"
    return None


_ATTR_TALLONE: dict = {}


def attributi_tallone(classe) -> tuple:
    """Gli attributi (zone) che ``_carte_tallone`` conta: le carte coperte del tallone."""
    if classe not in _ATTR_TALLONE:
        try:
            testo = inspect.getsource(classe._carte_tallone)
            corpo = testo.split(":", 1)[1] if ":" in testo else testo
            nomi = tuple(dict.fromkeys(n for n in re.findall(r"self\.(\w+)", corpo)
                                       if not n.startswith("_")))
        except (AttributeError, OSError, TypeError):
            nomi = ()
        _ATTR_TALLONE[classe] = nomi
    return _ATTR_TALLONE[classe]


@dataclass
class Nodo:
    """Una posizione valutata dalla ricerca (per mostrare l'esplorazione)."""
    livello: int                    # 1 = dopo una mossa candidata, 2 = una mossa dopo…
    mossa: object                   # la mossa che porta qui
    salvato: dict | None            # stato del gioco (_salva()), None oltre il limite
    punteggio: int | None = None    # valore trovato da qui
    in_memoria: bool = False        # valore già calcolato (memo): non si riesplora
    gia_vista: bool = False         # posizione già vista nella partita: scartata
    figli: list = field(default_factory=list)


@dataclass
class Decisione:
    """La mossa scelta e come ci si è arrivati."""
    mossa: object
    valore: float | None = None             # valore della mossa scelta
    attuale: int | None = None              # punteggio della posizione di partenza
    candidati: list = field(default_factory=list)   # nodi di livello 1 (uno per mossa)
    nodi: list = field(default_factory=list)        # tutte le posizioni, nell'ordine di visita
    motivo: str = ""                        # perché questa mossa (pescata forzata…)
    #: ogni mossa legale con il suo valore (None = posizione già vista)
    valutate: list = field(default_factory=list)
    #: posizioni esplorate per questa decisione
    esplorate: int = 0
    #: dopo questa mossa si stanno riempiendo le pile vuote per poter pescare
    riempiendo: bool = False


#: posizioni esplorate di cui si tiene lo stato per mostrarle (le altre solo nell'albero)
MAX_STATI_SALVATI = 3000


class Ricerca:
    """Il contesto di una decisione: gioco, posizioni viste, memoria, traccia."""

    def __init__(self, gioco, viste: set, memo: dict, lookahead: int,
                 regole_casuali=(), caso: random.Random | None = None, traccia=False,
                 sbircia: bool | None = None, sbircia_scarti: bool | None = None):
        self.g = gioco
        #: si può usare l'ordine delle carte coperte del tallone
        self.sbircia = sbircia_tallone() if sbircia is None else bool(sbircia)
        #: si ricordano le carte del pozzo riutilizzabile sotto quella in cima
        self.sbircia_scarti = sbircia_scarti() if sbircia_scarti is None else bool(sbircia_scarti)
        #: si sta valutando in un «mondo» con il tallone rimescolato
        self.mondo = False
        #: valore di esplorate oltre il quale la ricerca si ferma (None: LIMITE_NODI)
        self.limite = None
        self.viste = viste
        self.memo = memo
        self.lookahead = max(1, int(lookahead))
        self.casuali = set(regole_casuali)
        self.caso = caso or random.Random(0)
        self.traccia = traccia
        self.esplorate = 0
        self.radice = Nodo(0, None, None)
        self._pila = [self.radice]
        self.nodi: list[Nodo] = []

    # ── primitive comuni ──────────────────────────────────────────────
    def mosse(self) -> list:
        return self.g._mosse_da_stato(None)

    def valore(self) -> int:
        """Punteggio della posizione; VITTORIA se la partita è vinta."""
        if self.g._risultato() == 0:
            return VITTORIA
        return self.g._punteggio()

    def tallone(self) -> int | None:
        return self.g._carte_tallone() if hasattr(self.g, "_carte_tallone") else None

    def casuale(self, mossa) -> bool:
        """La mossa è di una regola con effetto casuale (mescola, ridistribuisci) o il
        gioco la dice casuale (`_casuale`: il ribaltamento del pozzo «Con rimescolamento»)."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        if mossa[0] in self.casuali:
            return True
        decidi = getattr(self.g, "_casuale", None)
        return bool(decidi(mossa)) if decidi is not None else False

    def finita(self) -> bool:
        return self.esplorate >= (LIMITE_NODI if self.limite is None else self.limite)

    def foto(self, onesto: bool = False) -> tuple:
        """Prima di una mossa (vedi :func:`foto`); `onesto`: il tallone è ignoto
        qualunque sia l'opzione (motore bt_onesto)."""
        return foto(self.g, self.sbircia and not onesto, self.sbircia_scarti)

    def svela(self, f) -> str | None:
        """Dopo la mossa: «pescata», «scarti» o None (vedi :func:`svela`)."""
        return svela(self.g, f)

    def ha_ignoti(self) -> bool:
        """Nella posizione attuale ci sono carte che la ricerca non deve conoscere."""
        _, ignoto, lunghezze = self.foto()
        return ignoto or bool(lunghezze)

    def determinizza(self):
        """Un «mondo» possibile: rimescola le carte che il giocatore non conosce (il
        tallone ignoto e, senza «Sbircia gli scarti», il pozzo sotto la carta in
        cima), con il generatore della ricerca, quindi in modo riproducibile."""
        _, tallone_ignoto, lunghezze = self.foto()
        s = self.g._salva()
        carte, forme = [], []
        for a in (attributi_tallone(type(self.g)) if tallone_ignoto else ()):
            v = s.get(a)
            if isinstance(v, list) and v and all(isinstance(p, list) for p in v):
                forme.append((a, [len(p) for p in v], False))
                for p in v:
                    carte += p
            elif isinstance(v, list):
                forme.append((a, len(v), False))
                carte += v
        if lunghezze:
            for a in pozzi_riciclabili(type(self.g)):
                v = s.get(a)
                if isinstance(v, list) and len(v) > 1:
                    forme.append((a, len(v) - 1, True))    # la carta in cima resta
                    carte += v[:-1]
        if len(carte) < 2:
            return
        self.caso.shuffle(carte)
        i = 0
        for a, f, pozzo in forme:
            if isinstance(f, list):
                s[a] = []
                for n in f:
                    s[a].append(carte[i:i + n])
                    i += n
            elif pozzo:
                s[a] = carte[i:i + f] + [s[a][-1]]
                i += f
            else:
                s[a] = carte[i:i + f]
                i += f
        self.g._ripristina(s)

    def ha_tallone(self) -> bool:
        return bool(attributi_tallone(type(self.g)))

    # ── traccia (per la finestra della partita) ───────────────────────
    def apri(self, mossa, in_memoria=False, gia_vista=False) -> Nodo | None:
        self.esplorate += 1
        if not self.traccia:
            return None
        nodo = Nodo(len(self._pila), mossa,
                    self.g._salva() if len(self.nodi) < MAX_STATI_SALVATI else None,
                    in_memoria=in_memoria, gia_vista=gia_vista)
        self._pila[-1].figli.append(nodo)
        self.nodi.append(nodo)
        self._pila.append(nodo)
        return nodo

    def chiudi(self, nodo: Nodo | None, valore):
        if nodo is not None:
            nodo.punteggio = valore if valore is None or valore < VITTORIA else testi("vinta")
            self._pila.pop()


# ---------------------------------------------------------------------------
# Motori
# ---------------------------------------------------------------------------

class Motore:
    """Valuta le mosse legali; la scelta la fa il giocatore (la prima delle migliori)."""
    id = ""
    nome = ""
    #: sigla di tre lettere per le tabelle (tutte della stessa lunghezza)
    sigla = ""
    #: riga per i menu
    breve = ""
    #: la pescata forzata dopo PESCA_DOPO mosse senza miglioramenti ha senso
    #: solo se i valori sono punteggi confrontabili con quello attuale
    regola_pesca = True
    #: il motore usa la profondità (look-ahead)
    usa_profondita = True
    #: il motore guarda avanti: senza «Sbircia il tallone» una pescata è una foglia
    guarda = True
    #: non guarda mai oltre una pescata, qualunque sia l'opzione
    onesto = False
    #: senza «Sbircia il tallone» valuta ogni mossa in tanti mondi (tallone rimescolato)
    mondi = 0
    #: determinizza anche quando si può sbirciare (PIMC)
    sempre_mondi = False
    #: divide il limite di posizioni in parti uguali tra le mosse candidate
    dividi_limite = False

    def testo(self, v) -> str:
        """Il valore come lo legge una persona."""
        return testo_valore(v)

    def n_mondi(self, r: Ricerca) -> int:
        return self.mondi if r.ha_ignoti() else min(self.mondi, 1)

    def valuta(self, r: Ricerca, mosse: list) -> list:
        """[(mossa, valore o None)] nell'ordine delle mosse."""
        g, valutate = r.g, []
        salvato = g._salva()
        partenza = r.valore()
        prima = r.foto(self.onesto)
        nei_mondi = self.n_mondi(r) > 0 and (self.sempre_mondi or r.ha_ignoti())
        limite = r.limite
        for i, mossa in enumerate(mosse):
            if self.dividi_limite:
                restano = (LIMITE_NODI if limite is None else limite) - r.esplorate
                r.limite = r.esplorate + max(1, restano // (len(mosse) - i))
            g._applica_mossa(None, mossa)
            chiave = g._chiave_posizione()
            if chiave in r.viste:
                nodo = r.apri(mossa, gia_vista=True)
                r.chiudi(nodo, None)
                valutate.append((mossa, None))
            else:
                nodo = r.apri(mossa)
                if r.casuale(mossa):
                    v = partenza        # l'esito di una mossa a caso non si conosce prima
                elif nei_mondi:
                    v = self.valuta_nei_mondi(r, salvato, mossa)
                elif self.guarda and (svelata := r.svela(prima)):
                    # la carta che esce non si conosce prima: la pescata vale la partenza,
                    # la carta del pozzo scoperta la posizione raggiunta, senza guardare oltre
                    v = partenza if svelata == "pescata" else r.valore()
                else:
                    r.viste.add(chiave)
                    v = self.valuta_posizione(r, mossa)
                    r.viste.discard(chiave)
                r.chiudi(nodo, v)
                valutate.append((mossa, v))
            g._ripristina(salvato)
        r.limite = limite
        return valutate

    def valuta_nei_mondi(self, r: Ricerca, salvato: dict, mossa) -> float:
        """Media dei valori di `mossa` in n mondi: dalla posizione `salvato` si
        rimescolano le carte coperte del tallone, si fa la mossa e si valuta come se
        il tallone fosse scoperto (in quel mondo lo è)."""
        g = r.g
        valori = []
        sbircia, scarti, memo, mondo = r.sbircia, r.sbircia_scarti, r.memo, r.mondo
        r.sbircia, r.sbircia_scarti, r.mondo = True, True, True
        r.memo = memo.setdefault("__mondi__", {})   # chiavi dei mondi: memoria a parte
        try:
            for _ in range(self.n_mondi(r)):
                if valori and r.finita():
                    break
                g._ripristina(salvato)
                r.determinizza()
                g._applica_mossa(None, mossa)
                valori.append(self.valuta_posizione(r, mossa))
        finally:
            r.sbircia, r.sbircia_scarti, r.memo, r.mondo = sbircia, scarti, memo, mondo
            g._ripristina(salvato)
            g._applica_mossa(None, mossa)
        return sum(valori) / len(valori)

    def valuta_posizione(self, r: Ricerca, mossa) -> float:
        """Valore della posizione raggiunta con `mossa` (già fatta)."""
        return r.valore()


class PrimaMossa(Motore):
    id, nome, sigla = "prima", testi("Prima mossa nuova (ordine delle regole)"), "PRI"
    breve = testi("nessuna ricerca: la prima mossa che porta a una posizione nuova")
    regola_pesca, usa_profondita, guarda = False, False, False

    def valuta_posizione(self, r, mossa):
        return 0


class Caso(Motore):
    id, nome, sigla = "casuale", testi("Mossa a caso"), "CAS"
    breve = testi("una mossa a caso tra quelle che portano a posizioni nuove (riferimento minimo)")
    regola_pesca, usa_profondita, guarda = False, False, False

    def valuta_posizione(self, r, mossa):
        return r.caso.random()


class BTOrdinato(Motore):
    """BT a profondità limitata, memoria completa, mosse migliori prima, taglio alla
    vittoria (modelli 3 e 4 di docs/meccanismi_BT.md)."""
    id, nome, sigla = "bt_ordinato", testi("BT + memoria + ordinamento (Cavadenti, Coppie)"), "BTO"
    breve = (testi("ricerca in profondità con memoria a chiave completa, mosse migliori per "
                "prime, si ferma alla vittoria e prima delle mosse casuali"))
    memoria = True
    rollout = False

    def valuta_posizione(self, r, mossa):
        return self._cerca(r, r.lookahead - 1)

    def _figli(self, r: Ricerca):
        """Le mosse da qui ordinate per valore immediato (le migliori prima: trovano
        presto la vittoria, che taglia la ricerca); a parità l'ordine delle regole."""
        g = r.g
        salvato, prima = g._salva(), r.foto(self.onesto)
        figli = []
        for i, mossa in enumerate(r.mosse()):
            g._applica_mossa(None, mossa)
            chiave = g._chiave_posizione()
            if chiave not in r.viste:
                figli.append((-r.valore(), i, mossa, chiave, r.svela(prima)))
            g._ripristina(salvato)
        figli.sort(key=lambda f: (f[0], f[1]))
        return figli

    def _cerca(self, r: Ricerca, profondita: int) -> float:
        g = r.g
        attuale = r.valore()
        if attuale >= VITTORIA:
            return attuale
        if profondita <= 0 or r.finita():
            return continuazione_avida(r, onesto=self.onesto) if self.rollout else attuale
        chiave = (g._chiave_posizione(), profondita)
        if self.memoria and chiave in r.memo:
            return r.memo[chiave]
        migliore = attuale
        salvato = g._salva()
        for _, _, mossa, k, svelata in self._figli(r):
            g._applica_mossa(None, mossa)
            nodo = r.apri(mossa, in_memoria=self.memoria and (k, profondita - 1) in r.memo)
            if r.casuale(mossa):
                v = attuale           # l'esito del caso non si conosce prima
            elif svelata == "pescata":
                v = attuale           # la carta pescata non si conosce: non si guarda oltre
            elif svelata == "scarti":
                v = r.valore()        # scoperta una carta del pozzo non ricordata: foglia
            else:
                r.viste.add(k)
                v = self._cerca(r, profondita - 1)
                r.viste.discard(k)
            r.chiudi(nodo, v)
            g._ripristina(salvato)
            if v > migliore:
                migliore = v
                if migliore >= VITTORIA:
                    break               # taglio: meglio della vittoria non c'è
        if self.memoria:
            r.memo[chiave] = migliore
        return migliore


def continuazione_avida(r: Ricerca, passi: int = 30, pazienza: int = 6, onesto: bool = False) -> float:
    """Rollout avido (modello 2, Canfield): dalla posizione si gioca sempre la mossa
    col miglior valore immediato verso posizioni nuove, fino a `passi` mosse o
    `pazienza` mosse senza miglioramenti; vale il miglior punteggio toccato.
    Le pescate da un tallone ignoto non si giocano; una mossa che scopre una carta
    del pozzo non ricordata si gioca, ma è l'ultima. `onesto`: il tallone è ignoto
    qualunque sia l'opzione."""
    g = r.g
    salvato = g._salva()
    migliore = r.valore()
    locali, ferme = set(), 0
    for _ in range(passi):
        if migliore >= VITTORIA or r.finita():
            break
        scelta, valore, ultima = None, None, False
        prima = r.foto(onesto)
        prova = g._salva()
        for mossa in r.mosse():
            if r.casuale(mossa):
                continue
            g._applica_mossa(None, mossa)
            r.esplorate += 1
            k = g._chiave_posizione()
            svelata = r.svela(prima)
            if k not in r.viste and k not in locali and svelata != "pescata":
                v = r.valore()
                if valore is None or v > valore:
                    scelta, valore, ultima = mossa, v, svelata == "scarti"
            g._ripristina(prova)
        if scelta is None:
            break
        g._applica_mossa(None, scelta)
        locali.add(g._chiave_posizione())
        if ultima:
            migliore = max(migliore, valore)
            break
        if valore > migliore:
            migliore, ferme = valore, 0
        else:
            ferme += 1
            if ferme >= pazienza:
                break
    g._ripristina(salvato)
    return migliore


class BTSenzaMemoria(BTOrdinato):
    id, nome, sigla = "bt_senza_memoria", testi("BT senza memoria + ordinamento (Stella)"), "BTS"
    breve = (testi("come il BT ordinato ma senza memoria: stessi valori, utile per misurare "
                "quanto lavoro risparmia la memoria"))
    memoria = False


class BTRollout(BTOrdinato):
    id, nome, sigla = "bt_rollout", testi("BT + memoria + rollout alle foglie (Canfield)"), "BTR"
    breve = (testi("come il BT ordinato, ma alle foglie gioca una continuazione avida invece "
                "di fermarsi al punteggio statico"))
    rollout = True


class BTOnesto(BTOrdinato):
    id, nome, sigla = "bt_onesto", testi("BT che non sbircia il tallone"), "BTN"
    breve = (testi("come il BT ordinato, ma non guarda mai oltre una pescata dal tallone, anche "
                "con «Sbircia il tallone» acceso (spento, è uguale al BT ordinato)"))
    onesto = True


class PerTurno(Motore):
    """DFS di tutte le posizioni raggiungibili senza pescare (un «turno»), poi le
    pescate e i turni dopo (modello 1 di docs/meccanismi_BT.md, Aces up).
    La profondità conta i turni (pescate) da guardare avanti."""
    id, nome, sigla = "per_turno", testi("DFS per turno + look-ahead tra i turni (Aces up)"), "TUR"
    breve = (testi("esplora tutte le mosse possibili fino alla prossima pescata, poi guarda "
                "avanti di N pescate; la profondità conta le pescate"))
    #: posizioni al massimo dentro un turno
    LIMITE_TURNO = 400

    def valuta_posizione(self, r, mossa):
        return self._turno(r, r.lookahead - 1)

    def _turno(self, r: Ricerca, turni: int) -> float:
        g = r.g
        chiave = ("turno", g._chiave_posizione(), turni)
        if chiave in r.memo:
            return r.memo[chiave]
        partenza = g._salva()
        migliore = r.valore()
        pila, viste_turno = [partenza], {g._chiave_posizione()}
        while pila and migliore < VITTORIA and not r.finita():
            stato = pila.pop()
            g._ripristina(stato)
            migliore = max(migliore, r.valore())
            tallone = r.tallone()
            prima = r.foto(self.onesto)
            for mossa in r.mosse():
                if r.casuale(mossa):
                    continue
                g._applica_mossa(None, mossa)
                r.esplorate += 1
                k = g._chiave_posizione()
                pescata = tallone is not None and r.tallone() != tallone
                svelata = r.svela(prima)
                if svelata == "pescata":
                    pass                # la carta pescata non si conosce: non si guarda oltre
                elif svelata == "scarti":
                    migliore = max(migliore, r.valore())   # carta del pozzo non ricordata
                elif pescata:
                    if turni > 0 and k not in r.viste:
                        nodo = r.apri(mossa)
                        v = self._turno(r, turni - 1)
                        r.chiudi(nodo, v)
                        migliore = max(migliore, v)
                    else:
                        migliore = max(migliore, r.valore())
                elif k not in viste_turno and k not in r.viste and len(viste_turno) < self.LIMITE_TURNO:
                    viste_turno.add(k)
                    pila.append(g._salva())
                g._ripristina(stato)
        g._ripristina(partenza)
        r.memo[chiave] = migliore
        return migliore


class MonteCarlo(Motore):
    """Per ogni mossa gioca alcune partite a caso (con mosse verso posizioni nuove) e
    conta quante vincono e la media del miglior punteggio toccato da quelle che non
    vincono: «Monte Carlo piatto». Il valore è quota di vittorie × SCALA + media,
    così vale prima la quota di vittorie, poi il punteggio.
    La profondità moltiplica le partite per mossa (5 × profondità). Con il tallone
    coperto ogni partita a caso si gioca in un mondo diverso."""
    id, nome, sigla = "montecarlo", testi("Monte Carlo (partite a caso per ogni mossa)"), "MCA"
    breve = (testi("per ogni mossa 5 × profondità continuazioni a caso di 40 mosse; conta prima "
                "quante vincono, poi il punteggio medio raggiunto"))
    PASSI = 40
    SCALA = 1_000_000
    #: i valori non sono punteggi: la pescata forzata non si applica
    regola_pesca = False

    def n_mondi(self, r):
        return 5 * r.lookahead

    def testo(self, v) -> str:
        if v is None or v >= VITTORIA:
            return testo_valore(v)
        quota = round(v / self.SCALA, 2)
        media = v - quota * self.SCALA
        return (tr("vince {quota:.0%}", quota=quota) + " · " if quota else "") + tr("media {media:.0f}", media=media)

    def a_caso(self, r: Ricerca, passi: int | None = None) -> tuple[bool, float]:
        """Una partita a caso dalla posizione attuale (che non si rimette com'era):
        (vinta, miglior punteggio toccato)."""
        g = r.g
        migliore, locali = r.valore(), set()
        for _ in range(passi or self.PASSI):
            if migliore >= VITTORIA:
                break
            possibili = []
            salvato = g._salva()
            for m in r.mosse():
                if r.casuale(m):
                    continue        # il caso non si gioca in anticipo
                g._applica_mossa(None, m)
                k = g._chiave_posizione()
                if k not in r.viste and k not in locali:
                    possibili.append(m)
                g._ripristina(salvato)
            if not possibili:
                break
            g._applica_mossa(None, r.caso.choice(possibili))
            r.esplorate += 1
            locali.add(g._chiave_posizione())
            migliore = max(migliore, r.valore())
        return migliore >= VITTORIA, migliore

    def valuta_posizione(self, r, mossa):
        g = r.g
        partenza = g._salva()
        vinte, somma, n = 0, 0.0, (1 if r.mondo else 5 * r.lookahead)
        for _ in range(n):
            vinta, migliore = self.a_caso(r)
            if vinta:
                vinte += 1
            else:
                somma += migliore
            g._ripristina(partenza)
        media = somma / (n - vinte) if n > vinte else 0.0
        return vinte / n * self.SCALA + media


# ---------------------------------------------------------------------------
# Altri motori (docs/meccanismi_BT.md, «Altri BT possibili»)
# ---------------------------------------------------------------------------

class Approfondimento(BTOrdinato):
    """Approfondimento iterativo (IDDFS) a budget: BT ordinato a profondità 1, 2, 3…
    finché le posizioni esplorate restano entro 2000 × profondità; vale l'ultima
    profondità completata. Con la memoria il lavoro ripetuto costa poco."""
    id, nome, sigla = "iddfs", testi("Approfondimento iterativo a budget (IDDFS)"), "IDD"
    breve = (testi("BT ordinato a profondità 1, 2, 3… finché resta budget (2000 × profondità "
                "posizioni): dove le mosse sono poche guarda molto lontano"))
    BUDGET = 2000
    MASSIMA = 40

    def valuta(self, r, mosse):
        inizio, limite, traccia, lk = r.esplorate, r.limite, r.traccia, r.lookahead
        budget = self.BUDGET * lk
        risultato, completa = None, 0
        r.traccia = False
        try:
            for p in range(1, self.MASSIMA + 1):
                r.lookahead = p
                r.limite = min(inizio + budget, LIMITE_NODI if limite is None else limite)
                prima = r.esplorate
                valori = Motore.valuta(self, r, mosse)
                if r.finita() and risultato is not None:
                    break           # profondità non completata: vale la precedente
                risultato, completa = valori, p
                if r.finita() or r.esplorate == prima or any(
                        v is not None and v >= VITTORIA for _, v in valori):
                    break
        finally:
            r.limite, r.traccia = limite, traccia
        if traccia:                 # per la finestra: si ripete l'ultima (dalla memoria)
            r.lookahead = completa
            risultato = Motore.valuta(self, r, mosse)
        r.lookahead = lk
        return risultato


class Fascio(Motore):
    """Beam search: dalla posizione dopo la mossa, a ogni livello si tengono solo le
    LARGHEZZA posizioni migliori, fino a 4 × profondità livelli."""
    id, nome, sigla = "beam", testi("Beam search (le 5 posizioni migliori per livello)"), "BEA"
    breve = (testi("a ogni livello tiene solo le 5 posizioni col punteggio più alto e scende fino "
                "a 4 × profondità mosse: vede lontano a costo fisso"))
    LARGHEZZA = 5

    def valuta_posizione(self, r, mossa):
        g = r.g
        radice = g._salva()
        migliore = r.valore()
        fascio, locali = [radice], {g._chiave_posizione()}
        for _ in range(4 * r.lookahead):
            if migliore >= VITTORIA or r.finita():
                break
            figli = []
            for stato in fascio:
                g._ripristina(stato)
                prima = r.foto(self.onesto)
                for m in r.mosse():
                    if r.casuale(m):
                        continue
                    g._applica_mossa(None, m)
                    r.esplorate += 1
                    k = g._chiave_posizione()
                    svelata = r.svela(prima)
                    if k not in r.viste and k not in locali and svelata != "pescata":
                        locali.add(k)
                        if svelata == "scarti":         # foglia: non si scende oltre
                            migliore = max(migliore, r.valore())
                        else:
                            figli.append((r.valore(), len(figli), g._salva()))
                    g._ripristina(stato)
            if not figli:
                break
            figli.sort(key=lambda f: (-f[0], f[1]))
            fascio = [f[2] for f in figli[:self.LARGHEZZA]]
            migliore = max(migliore, figli[0][0])
        g._ripristina(radice)
        return migliore


class MigliorePrima(Motore):
    """Best-first: si espande sempre la posizione col punteggio più alto tra quelle
    trovate, fino a 300 × profondità posizioni; vale il miglior punteggio toccato."""
    id, nome, sigla = "best_first", testi("Best-first (la posizione più promettente prima)"), "BEF"
    breve = (testi("espande sempre la posizione col punteggio più alto tra quelle trovate, fino "
                "a 300 × profondità posizioni: segue la strada migliore anche se è lunga"))
    BUDGET = 300
    dividi_limite = True

    def valuta_posizione(self, r, mossa):
        import heapq
        g = r.g
        radice = g._salva()
        migliore = r.valore()
        coda, contatore = [(-migliore, 0, radice)], 1
        locali, espanse = {g._chiave_posizione()}, 0
        while coda and migliore < VITTORIA and espanse < self.BUDGET * r.lookahead and not r.finita():
            _, _, stato = heapq.heappop(coda)
            g._ripristina(stato)
            espanse += 1
            prima = r.foto(self.onesto)
            for m in r.mosse():
                if r.casuale(m):
                    continue
                g._applica_mossa(None, m)
                r.esplorate += 1
                k = g._chiave_posizione()
                svelata = r.svela(prima)
                if k not in r.viste and k not in locali and svelata != "pescata":
                    locali.add(k)
                    v = r.valore()
                    migliore = max(migliore, v)
                    if svelata != "scarti":             # carta del pozzo non ricordata: foglia
                        heapq.heappush(coda, (-v, contatore, g._salva()))
                        contatore += 1
                g._ripristina(stato)
        g._ripristina(radice)
        return migliore


class Risolutore(BTOrdinato):
    """BT ordinato con memoria fino alla fine della partita (profondità 200), con il
    limite di posizioni diviso tra le mosse: trova la vittoria se è a portata."""
    id, nome, sigla = "risolutore", testi("Risolutore (BT fino alla fine, a budget)"), "RIS"
    breve = (testi("BT ordinato con memoria senza limite di profondità, 25 000 posizioni per "
                "decisione divise tra le mosse: se la vittoria è a portata la trova"))
    usa_profondita = False
    dividi_limite = True
    PROFONDITA = 200

    def valuta_posizione(self, r, mossa):
        return self._cerca(r, self.PROFONDITA - 1)


class Rollout(Motore):
    """Rollout di Bertsekas: per ogni mossa si gioca il resto della partita con la
    politica avida (miglior valore immediato verso posizioni nuove) e la mossa vale
    dove si arriva. Con il tallone coperto: media su 3 mondi."""
    id, nome, sigla = "rollout", testi("Rollout di Bertsekas (politica avida fino alla fine)"), "ROL"
    breve = (testi("per ogni mossa gioca il resto della partita con la mossa avida e guarda dove "
                "arriva (Klondike: Yan e altri, 2005)"))
    usa_profondita = False
    dividi_limite = True
    mondi = 3

    def valuta_posizione(self, r, mossa):
        return continuazione_avida(r, passi=300, pazienza=40, onesto=self.onesto)


class UCT(MonteCarlo):
    """MCTS con UCB1: un albero di partite a caso che spende più prove sulle mosse
    promettenti. Ricompensa: 1 per la vittoria, se no tra 0 e 1 secondo quanto la
    partita a caso migliora il punteggio di partenza. Con il tallone coperto ogni
    iterazione si gioca in un mondo diverso (determinizzazione)."""
    id, nome, sigla = "mcts", testi("MCTS / UCT (albero Monte Carlo)"), "UCT"
    breve = (testi("costruisce un albero di partite a caso e spende più prove sulle mosse "
                "promettenti (UCB1): 40 × profondità iterazioni per decisione"))
    ITERAZIONI = 40
    C = 1.4

    def testo(self, v) -> str:
        if v is None or v >= VITTORIA or v < 0:
            return testo_valore(v)
        return tr("vale {punti:.2f}", punti=v / self.SCALA)

    @staticmethod
    def _k(mossa):
        try:
            hash(mossa)
            return mossa
        except TypeError:
            return repr(mossa)

    def valuta(self, r, mosse):
        g = r.g
        salvato = g._salva()
        partenza = r.valore()
        onesto = r.ha_ignoti()
        valutate, candidate = [], []
        for mossa in mosse:
            g._applica_mossa(None, mossa)
            chiave = g._chiave_posizione()
            g._ripristina(salvato)
            if chiave in r.viste:
                valutate.append((mossa, None))
            elif r.casuale(mossa):
                valutate.append((mossa, partenza))
            else:
                valutate.append((mossa, "uct"))
                candidate.append(mossa)
        radice = {"n": 0, "w": 0.0, "figli": {}}
        sbircia, scarti = r.sbircia, r.sbircia_scarti
        r.sbircia = r.sbircia_scarti = True
        try:
            for _ in range(self.ITERAZIONI * r.lookahead):
                if r.finita() or not candidate:
                    break
                g._ripristina(salvato)
                if onesto:
                    r.determinizza()
                nodo, cammino, locali = radice, [radice], set(r.viste)
                legali = candidate
                while True:
                    if g._risultato() == 0:
                        break
                    if legali is None:
                        legali = []
                        stato = g._salva()
                        for m in r.mosse():
                            if r.casuale(m):
                                continue
                            g._applica_mossa(None, m)
                            if g._chiave_posizione() not in locali:
                                legali.append(m)
                            g._ripristina(stato)
                    if not legali:
                        break
                    nuove = [m for m in legali if self._k(m) not in nodo["figli"]]
                    if nuove:
                        m = nuove[0]
                        figlio = nodo["figli"][self._k(m)] = {"n": 0, "w": 0.0, "figli": {}}
                    else:
                        ln = math.log(max(1, nodo["n"]))
                        m = max(legali, key=lambda x: (
                            nodo["figli"][self._k(x)]["w"] / nodo["figli"][self._k(x)]["n"]
                            + self.C * math.sqrt(ln / nodo["figli"][self._k(x)]["n"])))
                        figlio = nodo["figli"][self._k(m)]
                    g._applica_mossa(None, m)
                    r.esplorate += 1
                    locali.add(g._chiave_posizione())
                    cammino.append(figlio)
                    nodo, legali = figlio, None
                    if nuove:
                        break
                vinta, migliore = self.a_caso(r)
                premio = 1.0 if vinta else 0.5 * (1 + math.tanh((migliore - partenza) / 200))
                for n in cammino:
                    n["n"] += 1
                    n["w"] += premio
        finally:
            r.sbircia, r.sbircia_scarti = sbircia, scarti
            g._ripristina(salvato)
        out = []
        for mossa, v in valutate:
            if v == "uct":
                f = radice["figli"].get(self._k(mossa))
                v = f["w"] / f["n"] * self.SCALA if f and f["n"] else partenza
                nodo = r.apri(mossa)
                r.chiudi(nodo, v)
            out.append((mossa, v))
        return out


class Annidato(MonteCarlo):
    """Nested Monte Carlo Search (Cazenave): la continuazione di livello n sceglie
    ogni mossa provando tutte le mosse con continuazioni di livello n−1 (livello 0 =
    partita a caso). Livello 1, o 2 con profondità ≥ 3; limite di posizioni diviso
    tra le mosse. Con il tallone coperto: media su 3 mondi."""
    id, nome, sigla = "nmcs", testi("Nested Monte Carlo (Cazenave)"), "NMC"
    breve = (testi("ogni passo della continuazione sceglie la mossa con partite a caso (livello 1; "
                "profondità ≥ 3: livello 2): vede lontano, costoso"))
    PASSI_LIVELLO = 25
    dividi_limite = True

    def n_mondi(self, r):
        return 3 if r.ha_ignoti() else 1

    def valuta_posizione(self, r, mossa):
        return self._annidato(r, 2 if r.lookahead >= 3 else 1)

    def _annidato(self, r: Ricerca, livello: int) -> float:
        g = r.g
        partenza = g._salva()
        if livello == 0:
            vinta, migliore = self.a_caso(r, 30)
            g._ripristina(partenza)
            return VITTORIA if vinta else migliore
        migliore, locali = r.valore(), {g._chiave_posizione()}
        for _ in range(self.PASSI_LIVELLO):
            if migliore >= VITTORIA or r.finita():
                break
            stato = g._salva()
            scelta, valore = None, None
            for m in r.mosse():
                if r.casuale(m):
                    continue
                g._applica_mossa(None, m)
                r.esplorate += 1
                k = g._chiave_posizione()
                if k not in r.viste and k not in locali:
                    v = self._annidato(r, livello - 1)
                    if valore is None or v > valore:
                        scelta, valore = m, v
                g._ripristina(stato)
            if scelta is None:
                break
            g._applica_mossa(None, scelta)
            locali.add(g._chiave_posizione())
            migliore = max(migliore, r.valore(), valore)
        g._ripristina(partenza)
        return migliore


class Determinizzazione(BTOrdinato):
    """PIMC (Perfect Information Monte Carlo): le carte coperte del tallone si
    rimescolano in 4 mondi, in ognuno si cerca con il BT ordinato (lì il tallone è
    noto) e la mossa vale la media. Non usa mai l'ordine vero del tallone."""
    id, nome, sigla = "pimc", testi("Determinizzazione (PIMC: BT su 4 talloni possibili)"), "PIM"
    breve = (testi("rimescola le carte coperte del tallone in 4 modi, cerca con il BT ordinato in "
                "ognuno e fa la media: il giocatore «onesto» che guarda oltre le pescate"))
    mondi = 4
    sempre_mondi = True


class ModelloDelGioco(Motore):
    """Il look-ahead scritto nel gioco (``_valuta``): il motore delle simulazioni, finché
    «Installa nel gioco» non ne mette un altro.
    Lo usa direttamente il giocatore automatico; qui solo per nome e descrizione."""
    id, nome, sigla = "gioco", testi("Motore BT standard"), "GIO"
    breve = (testi("il look-ahead generato dal wizard (_valuta): miglior punteggio entro N mosse, "
                "con memoria; lo usano le simulazioni, se nel gioco non è installato un altro motore"))


#: i motori nell'ordine dei menu
MOTORI: dict[str, Motore] = {m.id: m for m in (
    ModelloDelGioco(), BTOrdinato(), BTRollout(), BTOnesto(), BTSenzaMemoria(),
    PerTurno(), Approfondimento(), Fascio(), MigliorePrima(), Risolutore(),
    MonteCarlo(), UCT(), Annidato(), Rollout(), Determinizzazione(),
    PrimaMossa(), Caso())}


#: motore → (pro, contro), in breve (la spiegazione lunga è in docs/meccanismi_BT.md)
PRO_CONTRO = {
    "gioco": (testi("È il metro di paragone per gli altri motori. Veloce."),
              testi("Guarda solo poche mosse avanti: non vede il vantaggio delle mosse che "
                 "preparano senza migliorare subito.")),
    "bt_ordinato": (testi("Prova prima le mosse migliori e si ferma appena trova una vittoria."),
                    testi("Fuori da questi casi dà quasi sempre gli stessi risultati del modello "
                       "del gioco.")),
    "bt_rollout": (testi("Vede oltre la profondità scelta a basso costo: aiuta quando servono mosse "
                      "di preparazione."),
                   testi("Più lento del motore standard; se la continuazione avida sbaglia, può "
                      "giocare peggio.")),
    "bt_onesto": (testi("Non sfrutta mai le carte coperte del tallone: percentuali più vicine a "
                     "quelle di una persona."),
                  testi("Vince meno. Con «Sbircia il tallone» spento è uguale al BT ordinato.")),
    "bt_senza_memoria": (testi("Occupa poca memoria; mostra quanto lavoro fa risparmiare la memoria."),
                         testi("Rivisita le stesse posizioni: più lento, senza giocare meglio.")),
    "per_turno": (testi("Esplora a fondo tutto ciò che si può fare prima di pescare."),
                  testi("Costoso se i turni sono lunghi; spreca risorse che il punteggio non conta "
                     "(in Aces up, le colonne vuote).")),
    "iddfs": (testi("Quando le mosse sono poche guarda molto più lontano della profondità scelta."),
              testi("Tempo meno prevedibile; con molte mosse non va oltre una ricerca normale.")),
    "beam": (testi("Arriva lontano con un costo che cresce poco con la profondità."),
             testi("Scarta la strada giusta se passa per posizioni con punteggio basso.")),
    "best_first": (testi("Segue fino in fondo le strade promettenti, anche se lunghe."),
                   testi("Dipende molto dal punteggio: se inganna, spende il budget nella "
                      "direzione sbagliata.")),
    "risolutore": (testi("Se la vittoria sta nel budget la trova: indica il massimo raggiungibile."),
                   testi("Lento e pesante in memoria; con il tallone sbirciato è ottimistico.")),
    "montecarlo": (testi("Guarda lontano e dipende poco da come è fatto il punteggio."),
                   testi("Lento e rumoroso: con poche prove la scelta della mossa oscilla.")),
    "mcts": (testi("Concentra le prove sulle mosse promettenti: le usa meglio del Monte Carlo."),
             testi("Lento; con poche iterazioni è ancora incerto.")),
    "nmcs": (testi("Tra i metodi più forti per i solitari."),
             testi("Tra i più lenti; il limite di posizioni lo frena nei giochi con molte mosse.")),
    "rollout": (testi("Metodo semplice e solido: giudica ogni mossa giocando la partita fino in fondo."),
                testi("Vale quanto la sua politica avida; più lento delle ricerche brevi.")),
    "pimc": (testi("Guarda oltre le pescate senza conoscere l'ordine vero del tallone."),
             testi("Rifà la ricerca in 4 mondi, quindi è più lento; può scegliere mosse buone solo "
                "a carte note.")),
    "prima": (testi("Immediato: misura quanto vale il solo ordine delle regole."),
              testi("Non guarda avanti: di solito vince poco.")),
    "casuale": (testi("Immediato: è il minimo che ogni motore deve superare."),
                testi("Gioca senza alcun criterio.")),
}

#: perché questi motori sono spuntati se non si è scelto altro in
#: Opzioni → «Motori del confronto…»: uno per ciascun modo di scegliere la mossa
MOTIVI_PREDEFINITI = {
    "gioco": testi("è il motore di partenza di ogni gioco: gli altri si confrontano con lui."),
    "bt_rollout": testi("rappresenta le ricerche che guardano avanti con una stima in fondo."),
    "per_turno": testi("rappresenta le ricerche che ragionano a turni (da una pescata all'altra)."),
    "montecarlo": testi("rappresenta i metodi a partite casuali, che non si fidano del punteggio."),
    "prima": testi("non ragiona: se un motore non lo batte, la ricerca non serve."),
}


def scheda_motore(motore: str) -> str:
    """Descrizione, pro e contro di un motore, per i box di spiegazione."""
    pro, contro = PRO_CONTRO[motore]
    return f"{tr(MOTORI[motore].breve)}\n\n{tr('Pro')}: {tr(pro)}\n{tr('Contro')}: {tr(contro)}"


def motori_confronto() -> list[str]:
    """I motori spuntati all'apertura del confronto e del piano di confronto
    (Opzioni → «Motori del confronto…»), nell'ordine di ``MOTORI``."""
    scelti = impostazioni.valore("motori_confronto")
    validi = [m for m in MOTORI if isinstance(scelti, list) and m in scelti]
    return validi or [m for m in MOTORI if m in MOTIVI_PREDEFINITI]

def regole_casuali(config: dict) -> set[str]:
    """Nomi (come compaiono nelle mosse) delle regole con effetto casuale."""
    return {m["nome"].replace("-", "_") for m in config.get("mosse", [])
            if m.get("effetto") in ("mescola", "ridistribuisci")}


def migliore(valutate: list):
    """(mossa, valore) migliore: il valore più alto, a parità la prima."""
    scelta, valore = None, None
    for mossa, v in valutate:
        if v is not None and (valore is None or v > valore):
            scelta, valore = mossa, v
    return scelta, valore


def testo_valore(v) -> str:
    if v is None:
        return tr("già vista")
    if v >= VITTORIA:
        return tr("vinta")
    if VITTORIA / 1000 <= v < VITTORIA:      # media su più mondi, alcuni vinti
        return tr("vince {quota:.0%}", quota=v / VITTORIA)
    if isinstance(v, float) and not v.is_integer():
        return f"{v:.1f}" if abs(v) >= 1 else f"{v:.3f}"
    return str(int(v)) if not math.isinf(v) else str(v)


def sigla(motore: str, profondita=None) -> str:
    """Sigla della combinazione per le tabelle: «BTR·2», «PRI»."""
    return MOTORI[motore].sigla + (f"·{profondita}" if profondita else "")


# ---------------------------------------------------------------------------
# Motore della simulazione
# ---------------------------------------------------------------------------

def usa_motore(classe, motore: str, regole_casuali=()):
    """Fa giocare le simulazioni del gioco (``classe.gioca``) con `motore` invece
    che con il look-ahead generato dal wizard (``_valuta``).

    La chiama il blocco «MOTORE-BT» che «Confronta motori BT» scrive in fondo al
    file del gioco (``tools/motore_gioco.py``). Il ``gioca()`` sostituito gioca
    come «Gioca automaticamente» e come il confronto: stesso giocatore
    (``ui/gioco_automatico.py::GiocatoreAutomatico``), stessa pescata forzata e
    stessa resa; la profondità è il look-ahead del livello (``self.LOOKAHEAD``).
    Il gioco originale resta in ``classe.gioca_modello`` e il motore in
    ``classe.MOTORE_BT``; con «gioco» non cambia nulla."""
    if motore not in MOTORI:
        raise ValueError(f"motore sconosciuto: {motore}")
    classe.MOTORE_BT = motore
    if motore == "gioco":
        return classe
    if "gioca_modello" not in vars(classe):
        classe.gioca_modello = classe.gioca
    casuali = tuple(regole_casuali)

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Partita giocata dal motore scelto con «Confronta motori BT»."""
        from core.game_engine import GameResult
        from ui.gioco_automatico import GiocatoreAutomatico

        def emit(label=""):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        emit(tr("Inizio"))
        giocatore = GiocatoreAutomatico(self, getattr(self, "LOOKAHEAD", 1), motore, casuali)
        interrotta = False
        for _ in range(10_000):           # limite di sicurezza, come nel gioca() generato
            if stop_check and stop_check():
                interrotta = True
                break
            decisione = giocatore.decidi(traccia=False)
            if decisione is None:
                break
            giocatore.applica(decisione)
            emit(str(decisione.mossa))
        rimaste = self._risultato()
        if interrotta and rimaste == 0:
            rimaste = 1                    # fermata prima della fine: non è una vittoria
        emit(tr("VITTORIA!") if rimaste == 0 else tr("Perso: risultato {n}", n=rimaste))
        return GameResult(rimaste == 0, rimaste)

    gioca.__qualname__ = f"{classe.__qualname__}.gioca"
    classe.gioca = gioca
    return classe


#: metodi dell'API standard dei giochi del wizard che servono ai motori
API_MOTORI = ("_valuta", "_mosse_da_stato", "_applica_mossa", "_salva", "_ripristina",
              "_chiave_posizione", "_punteggio", "_risultato")


def giocabile_dai_motori(classe) -> bool:
    """La classe del gioco ha l'API standard dei giochi S_ del wizard: ogni motore
    di ``MOTORI`` la può giocare."""
    return classe is not None and all(hasattr(classe, m) for m in API_MOTORI)


def motore_della_classe(classe) -> str:
    """Id del motore con cui la classe gioca le simulazioni («gioco» = il suo modello)."""
    return getattr(classe, "MOTORE_BT", "gioco")


def classe_con_motore(classe, motore: str):
    """Una sottoclasse di `classe` che gioca le simulazioni con `motore`, per una sola
    analisi (campo «Motore» dei parametri, ``params["_motore"]``, vedi
    ``GameEngine.run``): né la classe né il file del gioco cambiano.

    Con il motore già in uso restituisce `classe` stessa. Con «gioco» in un gioco
    che ha installato un altro motore (blocco MOTORE-BT) la sottoclasse torna al
    ``gioca()`` del modello (``gioca_modello``). Le regole casuali le legge dalla
    configurazione del wizard in fondo al file, come il blocco MOTORE-BT."""
    if motore not in MOTORI:
        raise ValueError(f"motore sconosciuto: {motore}")
    if motore == motore_della_classe(classe) or not giocabile_dai_motori(classe):
        return classe
    sotto = type(classe.__name__, (classe,), {
        "__module__": classe.__module__, "__qualname__": classe.__qualname__,
        "__doc__": classe.__doc__})
    modello = getattr(classe, "gioca_modello", classe.gioca)
    if motore == "gioco":
        sotto.gioca = modello
        sotto.MOTORE_BT = "gioco"
        return sotto
    sotto.gioca_modello = modello
    return usa_motore(sotto, motore, regole_casuali(config_della_classe(classe)))


def copri_tallone(classe):
    """Fa rispettare «Sbircia il tallone» e «Sbircia gli scarti» al ``_valuta``
    generato dal wizard (il motore standard), anche nei giochi già installati,
    senza rigenerarli.

    Avvolge ``_valuta`` e ``_mosse_da_stato`` della classe (una volta sola). Con
    ``SBIRCIA_TALLONE`` o ``SBIRCIA_SCARTI`` falsi (attributi della classe o della
    partita), una posizione raggiunta con una pescata da un tallone ignoto vale la
    posizione da cui parte, come una mossa casuale; una che scopre una carta del
    pozzo non ricordata vale sé stessa, senza guardare oltre (vedi :func:`svela`).
    La posizione «da cui parte» la ricorda ``_mosse_da_stato`` chiamata da
    ``gioca()`` (la radice) e ogni ``_valuta`` per i suoi figli."""
    richiesti = ("_valuta", "_carte_tallone", "_punteggio", "_mosse_da_stato")
    if classe.__dict__.get("_tallone_coperto") or not all(hasattr(classe, a) for a in richiesti):
        return classe
    valuta, mosse = classe._valuta, classe._mosse_da_stato

    def _vede(self):
        return getattr(self, "SBIRCIA_TALLONE", True), getattr(self, "SBIRCIA_SCARTI", True)

    def _mosse_da_stato(self, stato):
        if not self.__dict__.get("_dentro_valuta"):
            self._padre_tallone = (foto(self, *_vede(self)), self._punteggio())
        return mosse(self, stato)

    def _valuta(self, profondita, viste, memo):
        tallone_visto, scarti_visti = _vede(self)
        if tallone_visto and scarti_visti:
            return valuta(self, profondita, viste, memo)
        padre = self.__dict__.get("_padre_tallone")
        if padre is not None:
            svelata = svela(self, padre[0])
            if svelata == "pescata":
                return padre[1]         # pescata: non si guarda la carta uscita
            if svelata == "scarti":
                return self._punteggio()    # carta del pozzo non ricordata: foglia
        self._padre_tallone = (foto(self, tallone_visto, scarti_visti), self._punteggio())
        self._dentro_valuta = self.__dict__.get("_dentro_valuta", 0) + 1
        try:
            return valuta(self, profondita, viste, memo)
        finally:
            self._dentro_valuta -= 1
            self._padre_tallone = padre

    _valuta.__doc__ = valuta.__doc__
    _mosse_da_stato.__doc__ = mosse.__doc__
    classe._valuta, classe._mosse_da_stato = _valuta, _mosse_da_stato
    classe._tallone_coperto = True
    classe.SBIRCIA_TALLONE = sbircia_tallone()
    classe.SBIRCIA_SCARTI = sbircia_scarti()
    return classe


# ---------------------------------------------------------------------------
# Blocco del motore nel file di un gioco (tools/motore_gioco.py e il generatore del wizard)
# ---------------------------------------------------------------------------

INIZIO = "# >>> MOTORE-BT"
FINE = "# <<< MOTORE-BT"


def blocco(nome_classe: str, motore: str, casuali, migliore: bool = False) -> str:
    """Le righe che fanno giocare al file di un gioco le simulazioni con quel motore."""
    m = MOTORI[motore]
    if motore == "gioco":             # solo la stella: il gioco usa già il suo modello
        righe = (f"{INIZIO} (scritto da «Confronta motori BT»: il motore standard è risultato\n"
                 "# il motore migliore)\n")
    else:
        righe = (f"{INIZIO} (scritto da «Confronta motori BT»: le simulazioni usano il motore\n"
                 f"# {m.sigla} «{m.nome}» invece del look-ahead del gioco; per tornare al\n"
                 f"# motore standard installa «Motore BT standard» o togli queste righe)\n"
                 "from core.motori_bt import usa_motore  # noqa: E402\n"
                 f"usa_motore({nome_classe}, {motore!r}, regole_casuali={sorted(casuali)!r})\n")
    if migliore:
        righe += f"{nome_classe}.MOTORE_MIGLIORE = True  # ★ nell'elenco dei giochi\n"
    return righe + f"{FINE}\n"
