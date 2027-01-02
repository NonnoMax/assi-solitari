"""
core/partita_mano.py
====================
Le regole di «Gioca una partita…», senza interfaccia: mosse permesse ed effetto di ognuna
sulle pile, mosse automatiche, mosse vietate e perché, fine della partita, suggerimento.
Le usano la finestra dell'applicazione (``ui/gioca_partita.py::FinestraGioca``) e la versione
web (``web/mano.py``); dove stanno le carte lo dice ``core/tavolo_mano.py``.
"""
import copy
from collections import Counter
import itertools
import json
import os
import sqlite3
import sys

from core import db_partite, impostazioni
from core import semi as scelta_semi
from core.catalogo_giochi import classe_del_gioco
from core.lingua import tr, trn
from core.motori_bt import regole_casuali
from core.tavolo_mano import (_A_CORNICE, _A_FILE, _A_GRIGLIA, _CARTA_SINGOLA, _FUORI_TAVOLO,
                              _IN_CERCHIO, _IN_COLONNA, _IN_RIGA, _NON_SUPPORTATE, coperte_della_zona,
                              regole_con_vincoli)
from giochi.costanti import SEMI, SEMI_ICON, VALORI40, VALORI52, nome_carta
from ui.palette import ACCENT2, AMBER, WARN

#: mosse che non si fanno trascinando carte: hanno sempre un pulsante
_EFFETTI_A_PULSANTE = ("compatta", "cribbage", "cerca_reale")

#: nomi delle zone da cui si rimpiazzano i posti vuoti
_FONTI_RIMPIAZZO = ("tallone", "pozzo", "scart", "riserva", "mazzo")

#: posizioni al massimo esplorate per dire che la partita è già vinta («Finisci la partita»)
LIMITE_FINALE = 400

#: mosse senza un risultato migliore prima di cercare se si sta girando in tondo
MOSSE_PRIMA_DEL_LOOP = 10

#: in stallo «Finisci la partita» cerca a fondo se si può ancora progredire: posizioni e
#: secondi al massimo (troppo per farlo dopo ogni mossa)
POSIZIONI_CHIUSURA = 100_000
SECONDI_CHIUSURA = 15

#: carte ancora nel tallone entro cui, nei giochi senza scelte, si provano tutti i loro
#: ordini per dire che la partita è vinta prima di averle viste (5 carte: 120 ordini;
#: con 6 in certi giochi una mossa aspettava un paio di secondi)
CARTE_NASCOSTE_CERTE = 5


def config_wizard(modulo) -> dict:
    """Configurazione del wizard scritta nel gioco (riga # WIZARD-CONFIG); per un gioco scritto
    a mano quello che dice ``TAVOLO_A_MANO`` (posti delle zone, pulsanti, regole automatiche), o {}."""
    from ui.esporta_wizard import MARCATORE
    try:
        with open(modulo.__file__, encoding="utf-8") as f:
            for riga in f:
                if riga.startswith(MARCATORE):
                    return json.loads(riga[len(MARCATORE):])
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return copy.deepcopy(getattr(modulo, "TAVOLO_A_MANO", {}))


def motivo_non_giocabile(modulo) -> str | None:
    """Perché il gioco non si può giocare a mano; None se si può."""
    classe = classe_del_gioco(modulo)
    if classe is None:
        return tr("Il modulo non ha una classe con gioca().")
    mancanti = [m for m in ("_mosse_da_stato", "_applica_mossa") if not hasattr(classe, m)]
    if mancanti:
        return tr("Il gioco non elenca le sue mosse legali in forma standard ({mancanti}), quindi non si possono "
                  "controllare le mosse fatte a mano. Si possono giocare a mano i giochi generati dal wizard; per "
                  "questo gioco «Esporta in Wizard…» e reinstallalo dal wizard.", mancanti=", ".join(mancanti))
    zone = getattr(modulo, "GIOCO_INFO", {}).get("tableau_spec", {}).get("zone", [])
    if not zone:
        return tr("Il gioco non dichiara le zone del tavolo (GIOCO_INFO['tableau_spec']).")
    strane = sorted({z.get("tipo") for z in zone} & set(_NON_SUPPORTATE))
    if strane:
        return tr("Le zone di tipo {tipi} non si possono ancora giocare a mano.", tipi=", ".join(strane))
    return None


def _motore_con_semi_usati(modulo) -> bool:
    """La simulazione del gioco costruisce la partita con i soli semi usati (SEMI_USATI)."""
    try:
        with open(modulo.__file__, encoding="utf-8") as f:
            return "semi=SEMI_USATI" in f.read()
    except (OSError, AttributeError):
        return False


def nuova_partita(modulo, mazzo=None, scelta_mazzo=None, parametri=None):
    """Istanza della partita, con un mazzo nuovo o con quello dato. I parametri
    sono i predefiniti del gioco; scelta_mazzo («40 carte»/«52 carte») cambia il
    parametro «Tipo mazzo» dei giochi che lo hanno; parametri sostituisce i
    predefiniti (quelli dell'analisi, per rivedere un mazzo notevole)."""
    from core.game_engine import _costruisci_gioco
    classe = classe_del_gioco(modulo)
    info = getattr(modulo, "GIOCO_INFO", {})
    params = {p["chiave"]: p.get("default") for p in info.get("input", []) if "chiave" in p}
    params.update(parametri or {})
    if scelta_mazzo and "mazzo" in params:
        params["mazzo"] = scelta_mazzo
    meta = config_wizard(modulo).get("meta", {})
    if "mazzo" in params:
        valori = VALORI40 if params["mazzo"] == "40 carte" else VALORI52
    else:
        valori = VALORI40 if meta.get("m40") and not meta.get("m52") else VALORI52
    if mazzo is not None:                       # il mazzo da rigiocare dice quante carte ha
        valori = VALORI40 if {c[0] for c in mazzo if c[1] != "j"} <= set(VALORI40) else valori
    lookahead = int(params.get("lookahead_max") or 1)
    n_round = int(params.get("n_round") or 1)
    # semi scelti nelle Opzioni (o del mazzo da rigiocare) per i giochi con meno di quattro
    scelta_semi.applica(modulo, mazzo)
    # il mazzo con meno semi (Aces and Kings: solo cuori) dà una pila per seme usato nelle basi
    semi = (getattr(modulo, "SEMI_USATI", SEMI) if _motore_con_semi_usati(modulo)
            else getattr(modulo, "SEMI", SEMI))
    return _costruisci_gioco(classe, semi, valori, lookahead, mazzo, n_round, params)


def zone_del_gioco(modulo) -> list[dict]:
    return [z for z in getattr(modulo, "GIOCO_INFO", {}).get("tableau_spec", {}).get("zone", [])
            if z.get("nome")]


def pile(gioco, zone) -> dict:
    """{(zona, indice o seme): [carte]} per tutte le pile del tavolo."""
    out = {}
    for z in zone:
        nome = z["nome"]
        v = getattr(gioco, nome, None)
        if z.get("tipo") in _A_FILE:
            for r, riga in enumerate(v or []):      # un posto per carta: (zona, (fila, posto))
                for c, carta in enumerate(riga):
                    out[(nome, (r, c))] = [carta] if carta is not None else []
        elif isinstance(v, dict):
            for k, lst in v.items():
                out[(nome, k)] = list(lst or [])
        elif isinstance(v, list) and v and all(isinstance(x, list) for x in v):
            for i, lst in enumerate(v):
                out[(nome, i)] = list(lst)
        elif isinstance(v, list) and z.get("tipo") in _IN_COLONNA + _IN_RIGA + _A_GRIGLIA + _IN_CERCHIO + _A_CORNICE:
            for i in range(max(int(z.get("n", 0) or 0), len(v))):   # zona a più pile vuota
                out[(nome, i)] = []
        elif isinstance(v, list):
            out[(nome, 0)] = [c for c in v if c is not None]
        elif isinstance(v, tuple):
            out[(nome, 0)] = [v]
        elif v is None and z.get("tipo") in ("slot_singolo", "carta_pensata"):
            out[(nome, 0)] = []
    return out


def effetto(prima: dict, dopo: dict) -> dict:
    """Per ogni pila cambiata: (carte tolte, carte aggiunte, indice della prima carta
    cambiata). Di solito le carte cambiano in cima; con il tratto comune anche in fondo
    si vedono le carte tolte dal mezzo (una carta di una fila) o messe sotto la pila."""
    out = {}
    for k in set(prima) | set(dopo):
        a, b = prima.get(k, []), dopo.get(k, [])
        if a == b:
            continue
        p = 0
        while p < min(len(a), len(b)) and a[p] == b[p]:
            p += 1
        s = 0
        while s < min(len(a), len(b)) - p and a[len(a) - 1 - s] == b[len(b) - 1 - s]:
            s += 1
        out[k] = (a[p:len(a) - s], b[p:len(b) - s], p)
    return out


#: carte al massimo in un effetto speciale
MASSIMO_EFFETTI = 60


def carte_sparite(prima: dict, posti_prima: dict, dopo: dict) -> list:
    """Le carte che dopo la mossa non sono più in nessuna pila: [(pila, indice)] di prima,
    dalla più in alto. `posti_prima`: {(pila, indice): (rettangolo, coperta)} delle carte in vista."""
    sparite = Counter(c for cs in prima.values() for c in cs) - Counter(c for cs in dopo.values() for c in cs)
    out = []
    for k, i in reversed(list(posti_prima)):
        carta = prima[k][i] if i < len(prima.get(k, [])) else None
        if carta is not None and sparite[carta] > 0 and len(out) < MASSIMO_EFFETTI:
            sparite[carta] -= 1
            out.append((k, i))
    return out


def voli_delle_carte(prima: dict, dopo: dict, posti_prima: dict, posti_dopo: dict,
                     pile_prima: dict, pile_dopo: dict) -> tuple[list, list]:
    """Le carte che la mossa porta da una pila a un'altra, per farle volare. `posti_*` come in
    :func:`carte_sparite`, `pile_*`: {pila: rettangolo}. Restituisce (voli, sotto): voli è
    [(carta, coperta, da, a, arrivo o None se là non si vede, partenza)], sotto è
    [(carta, coperta, rettangolo)] delle cime di prima da mostrare finché le carte non arrivano."""
    cambi = effetto(prima, dopo)
    da_dove = {}                                   # carta → [(pila, indice) di prima]
    for k, (tolte, _, p0) in cambi.items():
        for j, c in enumerate(tolte):
            da_dove.setdefault(c, []).append((k, p0 + j))
    voli, sotto = [], []
    for k2, (_, aggiunte, p0) in cambi.items():
        for j, c in enumerate(aggiunte):
            if not da_dove.get(c):
                continue
            k1, i1 = da_dove[c].pop(0)
            if k1 == k2:
                continue
            if (k1, i1) in posti_prima:
                da = posti_prima[(k1, i1)][0]
            else:   # carta nascosta sotto la cima (o pila mostrata chiusa): parte dalla cima
                cima = [r for (kk, _), (r, _) in posti_prima.items() if kk == k1]
                da = cima[-1] if cima else pile_prima.get(k1)
            arrivo = (k2, p0 + j)
            a, coperta = posti_dopo.get(arrivo, (pile_dopo.get(k2), False))
            if da is None or a is None:
                continue
            voli.append((c, coperta, da, a, arrivo if arrivo in posti_dopo else None, (k1, i1)))
        # pila d'arrivo di cui si vede solo la cima: la cima di prima resta finché arrivano
        sopra = (k2, p0 - 1)
        if aggiunte and sopra in posti_prima and sopra not in posti_dopo:
            rett, coperta = posti_prima[sopra]
            sotto.append((prima[k2][p0 - 1], coperta, rett))
    return voli[:MASSIMO_EFFETTI], sotto


def regole_riempimento(config: dict) -> set[str]:
    """Le regole che per obbligo riempiono un posto vuoto dal tallone, dal pozzo o dalla
    riserva (effetto «obbligatoria» o «automatica», condizione «zona_vuota»)."""
    return {m["nome"].replace("-", "_") for m in config.get("mosse", [])
            if m.get("effetto") in ("obbligatoria", "automatica")
            and "zona_vuota" in (m.get("condizione"), m.get("condizione2"))
            and any(f in str(m.get("da_zona", "")).lower() for f in _FONTI_RIMPIAZZO)}


def regole_obbligate(config: dict) -> set[str]:
    """Le regole «obbligatoria» che non sono riempimenti di un vuoto (quelli li fa
    «Auto: riempi i vuoti»): dividere il tallone nelle riserve (La Chatelaine), dare
    una carta a turno, scartare Assi, Re o Regine."""
    return {m["nome"].replace("-", "_") for m in config.get("mosse", [])
            if m.get("effetto") == "obbligatoria"} - regole_riempimento(config)


def senza_scelta(legali: list, regole: set, config: dict) -> bool:
    """Le mosse permesse non lasciano niente da decidere: ce n'è una sola, oppure sono
    tutte della stessa regola e mandano carte fuori gioco (l'ordine non conta)."""
    if len(legali) == 1:
        return True
    nomi = {m[0] for m in legali if isinstance(m, tuple) and m and isinstance(m[0], str)}
    if len(nomi) != 1 or len(legali) != sum(1 for m in legali if isinstance(m, tuple) and m
                                              and m[0] in nomi):
        return False
    nome = next(iter(nomi))
    return nome in regole and any(m.get("nome", "").replace("-", "_") == nome
                                  and m.get("a") == "fuori_gioco" for m in config.get("mosse", []))


def _in_alternativa(m: dict) -> bool:
    """La regola dal tallone che lascia la scelta con la successiva (vincolo «in_alternativa»)."""
    return m.get("da_zona") == "tallone" and any("in_alternativa" in v for _, v in regole_con_vincoli({"mosse": [m]}))


def regola_a_pulsante(m: dict) -> bool:
    """La regola si fa con un pulsante del tavolo: rimescola tutto il tavolo, o ha un
    effetto senza una carta da trascinare."""
    return (m.get("effetto") in _EFFETTI_A_PULSANTE or _in_alternativa(m)
            or (str(m.get("da", "")).startswith("tutta") and str(m.get("a", "")).startswith("ogni_pila")))


class Mossa:
    """Una mossa legale del gioco con il suo effetto sulle pile."""

    def __init__(self, mossa, cambi: dict):
        self.mossa = mossa
        self.cambi = cambi
        self.sorgenti = {k: tolte for k, (tolte, _, _) in cambi.items() if tolte}
        self.destinazioni = {k: aggiunte for k, (_, aggiunte, _) in cambi.items() if aggiunte}
        #: indice, in ogni pila sorgente, della prima carta presa
        self.inizio = {k: p for k, (tolte, _, p) in cambi.items() if tolte}
        #: pile che perdono carte senza riceverne di nuove (la pila dopo è una
        #: sottosequenza di quella prima): indici delle carte tolte. Coppie: la prima
        #: e l'ultima carta della stessa fila escono insieme, il diff le vede come
        #: tutta la fila tolta e rimessa senza le due.
        self.tolte_qui = {}
        for k, (tolte, aggiunte, p) in cambi.items():
            if tolte and len(aggiunte) < len(tolte):
                indici, j = [], 0
                for n, c in enumerate(tolte):
                    if j < len(aggiunte) and aggiunte[j] == c:
                        j += 1
                    else:
                        indici.append(p + n)
                if j == len(aggiunte):
                    self.tolte_qui[k] = set(indici)

    def prende(self, k, i) -> bool:
        """La mossa prende carte della pila k a partire dall'indice i (o, se dalla pila
        toglie solo carte, toglie proprio la carta i)."""
        return k in self.sorgenti and (self.inizio[k] == i or i in self.tolte_qui.get(k, ()))

    def descrizione(self) -> str:
        m = self.mossa
        return m[0] if isinstance(m, tuple) and m and isinstance(m[0], str) else str(m)


def copia_isolata(modulo):
    """Un secondo caricamento del gioco, con una classe e un generatore casuale propri:
    così una partita a mano non tocca l'analisi in corso sullo stesso o su un altro
    gioco (i mazzi nuovi non consumano il modulo ``random`` inizializzato col seme
    dell'analisi). Se il file non si ricarica, restituisce il modulo dato."""
    import importlib.util
    import random
    import sys
    import types
    nome = "partita_a_mano." + modulo.__name__.split(".")[-1]
    try:
        spec = importlib.util.spec_from_file_location(nome, modulo.__file__)
        copia = importlib.util.module_from_spec(spec)
        sys.modules[nome] = copia
        spec.loader.exec_module(copia)
    except Exception:
        return modulo
    if getattr(copia, "random", None) is random:
        proprio = random.Random()
        finto = types.ModuleType("random")
        finto.__dict__.update(vars(random))
        finto.__dict__.update({n: getattr(proprio, n) for n in vars(random)
                               if not n.startswith("_") and callable(getattr(proprio, n, None))})
        copia.random = finto
    return copia


class Partita:
    """
    Una partita a mano: posizione, mosse permesse, storia, fine. Chi la mostra mette in
    ``tavolo`` un :class:`core.tavolo_mano.DisposizioneTavolo` (con ``evidenzia`` ed
    ``evidenzia_carte``) e ridefinisce quello che gli serve: ``_aggiorna`` per mostrare la
    posizione, ``_aspetta`` per far partire dopo un po' le mosse automatiche, le scelte
    (``riempie_vuoti``, ``fa_obbligate``, ``ricerca_scelta``) e gli effetti.
    """
    messaggio, colore = "", None
    conto_rimaste = ("", None)
    di_tavolo, con_pulsante = [], set()

    def _prepara(self, modulo):
        self.modulo = modulo
        info = getattr(modulo, "GIOCO_INFO", {})
        #: registra le partite a mano nel database (lo accende :func:`gioca`: le
        #: finestre di prova, come la simulazione del wizard, non contano)
        self.registra = False
        self._id_partita = None         # record di questa partita in core.db_partite
        self._auto_usato = False        # il gioco automatico ha fatto mosse: non è vinta a mano
        #: gioco senza scelte (D_): le mosse che cambiano l'esito sono vietate
        self._deterministico = not any(p.get("chiave") == "lookahead_max" for p in info.get("input", []))
        self._cambiano_esito = []
        # gioco automatico
        self._auto = None               # GiocatoreAutomatico in corso
        self._vista = None              # copia del gioco mostrata durante l'esplorazione
        self._striscia = None           # (testo, colore, esplorazione) sul tavolo
        #: ms di pausa prima delle mosse automatiche (0 = subito, per le prove)
        self.ritardo_automatiche = 900
        self._in_attesa = False         # posizione mostrata prima delle mosse automatiche
        self._testo_attesa = ""
        self._volo_prossimo = False     # la prossima mossa (doppio clic, tallone) fa volare le carte
        # modalità passo passo (debug) del gioco automatico
        self._in_pausa = False          # fermo su una decisione: si può scegliere la mossa
        self._fase = "dopo"             # esplorazione / scelta / dopo (la mossa è fatta)
        self._decisione = None          # la decisione in corso (None = partita finita)
        self._ferma_alla_scelta = False # «Avanti»: fermarsi alla prossima decisione
        self._giocata_qui = None        # tornando indietro: la mossa che era stata giocata
        #: parallela a _storia: {"auto": stato del giocatore automatico o None, "mossa": …}
        self._storia_auto = []
        #: giochi D_: posizioni già viste (`_chiave_posizione`), nell'ordine; la partita
        #: è persa quando ogni mossa riporta a una di queste, come nel `gioca()` generato
        self._viste = []
        #: parallela a _storia: quante posizioni viste c'erano prima della mossa
        self._viste_storia = []
        self._loop_verificato = (None, False)
        self.nome = getattr(modulo, "GIOCO_INFO", {}).get("nome", modulo.__name__.split(".")[-1])
        self.config = config_wizard(modulo)
        self.zone = zone_del_gioco(modulo)
        #: pile singole da cui le regole prendono qualunque carta (`ogni_carta(zona)`,
        #: le pescate dell'Orologio): si disegnano a ventaglio, tutte visibili
        self.zone_ventaglio = {m.get("da_zona") for m in self.config.get("mosse", [])
                               if str(m.get("da", "")).startswith("ogni_carta")} \
            & {z["nome"] for z in self.zone if z.get("tipo") in ("pila", "scarti")}
        #: quelle tra loro da cui si solleva solo la carta presa (riserva di Grand Duchess):
        #: nessuna regola ne sposta carte in blocco
        self.zone_a_carta = self.zone_ventaglio - {
            m.get("da_zona") for m in self.config.get("mosse", [])
            if str(m.get("da", "")).startswith(("sequenza", "carta_e_sopra", "gruppo"))}
        #: regole che rimescolano il tavolo (tutta(zona) -> ogni_pila(zona): ridistribuzione
        #: del Cavadenti, Mescola di Crescent; effetto compatta di Aces Square): hanno un
        #: pulsante sul tavolo
        self.regole_tavolo = [m for m in self.config.get("mosse", []) if regola_a_pulsante(m)]
        #: pulsanti messi nel Designer (elementi «pulsante», proprietà «azione» = la regola)
        self.pulsanti_designer = [d for d in self.config.get("designer", [])
                                  if d.get("tipo") == "pulsante" and d.get("props", {}).get("azione")]
        #: zone degli scarti dove finiscono le serie completate (effetto «rimuovi_sequenza»)
        self.zone_serie = {z["nome"] for z in self.zone if z.get("tipo") == "scarti"} \
            if any(m.get("effetto") == "rimuovi_sequenza" for m in self.config.get("mosse", [])) else set()
        self._storia = []
        self._mazzo = None
        self._parametri = None          # parametri dell'analisi (mazzo notevole)

        #: «Finisci la partita» in corso, e le mosse che la vincono
        self._finendo, self._strada_vinta = False, None
        self._esito_attuale = None
        self._girata = None             # (tallone, posizione) con la carta scoperta da un clic
        self._con_lookahead = hasattr(classe_del_gioco(modulo), "_valuta")
        self._regole_casuali = regole_casuali(self.config)

    # ── scelte di chi gioca ───────────────────────────────────────────
    def riempie_vuoti(self) -> bool:
        """«Auto: riempi i vuoti»."""
        return bool(regole_riempimento(self.config)) and bool(impostazioni.valore("riempi_vuoti"))

    def fa_obbligate(self) -> bool:
        """«Auto: mosse obbligate»."""
        return bool(regole_obbligate(self.config)) and bool(impostazioni.valore("mosse_obbligate"))

    def ricerca_scelta(self) -> tuple:
        """(profondità, motore) del suggerimento e del gioco automatico."""
        return 1, "gioco"

    @property
    def gioco_mostrato(self):
        """Il gioco disegnato: la partita, o la posizione che il look-ahead sta provando."""
        return self._vista if self._vista is not None else self.gioco

    # ── partita ───────────────────────────────────────────────────────
    def _inizia(self, mazzo, scelta=None, parametri=None):
        """Una partita nuova, con un mazzo a caso o con quello dato."""
        self._in_attesa = False
        self.gioco = nuova_partita(self.modulo, mazzo, scelta, parametri)
        self._mazzo = list(self.gioco._mazzo_orig)
        self._storia = []
        self._storia_auto = []
        self._viste, self._viste_storia = [], []
        self._loop_verificato = (None, False)
        self._mosse_fatte = 0
        self._id_partita, self._auto_usato = None, False
        self._aggiorna(tr("Partita nuova: trascina le carte per giocare.") + self._automatiche())

    def _aggiorna(self, messaggio="", colore=None):
        """Ricalcola la partita e la mostra."""
        self._ricalcola(messaggio, colore)

    def _ricalcola(self, messaggio="", colore=None):
        """Ricalcola pile e mosse legali, controlla la fine della partita. Lascia in
        `messaggio` e `colore` che cosa dire, in `conto_rimaste` (nome, valore) del risultato
        e in `di_tavolo` le mosse che rimescolano il tavolo, con `con_pulsante` che ne hanno uno."""
        self.pile = pile(self.gioco, self.zone)
        try:
            self.dati_snapshot = self.gioco._build_snapshot("")["zones"]["tableau"]["data"]
        except Exception:
            self.dati_snapshot = {}
        self.mosse = []
        legali = self.gioco._mosse_da_stato(None)
        tavolo = [z for z in self.zone if z.get("tipo") not in _FUORI_TAVOLO]
        sul_tavolo = pile(self.gioco, tavolo)
        con_viste = hasattr(self.gioco, "_chiave_posizione")
        viste = set()
        if con_viste:
            self._viste.append(self.gioco._chiave_posizione())
            # la partita fin qui; _viste ha anche le posizioni tra le mosse automatiche
            viste = set(self._viste) | {p._chiave_posizione() for p in self._storia}
        tutte_gia_viste = con_viste and bool(legali)
        for m in legali:
            copia = copy.deepcopy(self.gioco)
            copia._applica_mossa(None, m)
            if tutte_gia_viste and copia._chiave_posizione() not in viste:
                tutte_gia_viste = False
            cambi = effetto(sul_tavolo, pile(copia, tavolo))
            if cambi:
                self.mosse.append(Mossa(m, cambi))
        self._cambiano_esito = []
        if self._deterministico and len(self.mosse) > 1 and self._auto is None:
            self._togli_mosse_che_cambiano_esito(legali)
        self.tavolo.evidenzia, self.tavolo.evidenzia_carte = {}, set()
        self.di_tavolo = self._mosse_tavolo()
        self.con_pulsante = {i["regola"]["nome"].replace("-", "_") for i in self.pulsanti_tavolo()}
        g = self.gioco
        # Risultato (0 = vittoria) ed esito secondo le condizioni di fine, se il gioco li ha
        if hasattr(g, "_risultato"):
            rimaste = g._risultato()
            nome_ris = (self.config.get("meta", {}).get("risultato") or "carte_rimaste")
            etichetta = tr("Carte rimaste") if nome_ris == "carte_rimaste" else tr("Risultato")
        else:
            rimaste = g._carte_rimaste() if hasattr(g, "_carte_rimaste") else None
            etichetta = tr("Carte rimaste")
        esito = g._esito(legali) if hasattr(g, "_esito") else (
            "vittoria" if rimaste == 0 else "sconfitta" if not self.mosse else None)
        if esito is None and not self.mosse:
            esito = "sconfitta"
        senza_mosse = not self.mosse
        # tutti i giochi, a mano e in automatico: come il `gioca()` generato, la partita
        # è persa quando nessuna mossa porta a una posizione nuova
        giro_a_vuoto = esito is None and tutte_gia_viste
        if giro_a_vuoto:
            esito = "sconfitta"
        # tutti i giochi, a mano e in automatico: si gira in tondo senza uscita
        in_loop = esito is None and self._in_loop()
        if in_loop:
            esito = "sconfitta"
        self._esito_attuale = esito
        if esito is not None:
            self.mosse = []   # partita finita: nessuna mossa
        self.conto_rimaste = (etichetta, rimaste)
        if esito == "vittoria":
            messaggio, colore = "🎉  " + tr("Hai vinto!"), ACCENT2
            if hasattr(g, "_testo_fine"):
                messaggio += " " + g._testo_fine()
        elif esito == "sconfitta" and hasattr(g, "_testo_fine"):
            messaggio, colore = "❌  " + tr("Partita persa") + ". " + g._testo_fine(), WARN
        elif esito == "sconfitta":
            messaggio, colore = ("❌  " + (tr("Nessuna mossa possibile: partita persa") if senza_mosse
                                  else tr("Partita persa: le mosse rimaste girano in tondo, senza poter più "
                                          "avanzare") if in_loop
                                  else tr("Partita persa: ogni mossa riporta a una posizione già vista")
                                  if giro_a_vuoto else tr("Partita persa"))
                                 + (f" ({etichetta.lower()}: {rimaste})." if rimaste is not None else ".")
                                 + ("" if in_loop else " " +
                                    tr("Se sai che il gioco dovrebbe continuare, verifica parametri, "
                                       "regole e assunzioni."))), WARN
        # Partita già vinta: si accende «Finisci la partita»
        self._strada_vinta = (self._finale_vinto() if esito is None and self._auto is None
                        and not self._in_attesa else None)
        if self._strada_vinta and not self._finendo:
            messaggio = (f"{messaggio}  " if messaggio else "") + \
                tr("La partita è vinta: «Finisci la partita» (F) fa le ultime mosse.")
        if esito is not None:
            self._finendo = False
        # in stallo da un pezzo: si dice come chiudere la partita
        if (esito is None and not self._strada_vinta and self._stallo(2 * MOSSE_PRIMA_DEL_LOOP) is not None
                and self._auto is None):
            consiglio = tr("Nessun progresso da un po': «Finisci la partita» (F) controlla se è persa.")
            messaggio = f"{messaggio}  {consiglio}" if messaggio else consiglio
        if esito is None and hasattr(g, "_suggerimento") and not self._strada_vinta:
            # il gioco dice che cosa fa la prossima mossa (Royal Flush: quale pila si gira)
            try:
                aiuto = g._suggerimento()
            except Exception:
                aiuto = ""
            if aiuto:
                messaggio = f"{messaggio}  {aiuto}" if messaggio else aiuto
        if esito is None:
            conto = self._conto_alla_rovescia()
            if conto:
                messaggio = f"{messaggio}  {conto}" if messaggio else conto
        self._annota_partita(esito == "vittoria")
        self.messaggio, self.colore = messaggio, colore

    def _esegui(self, mossa: Mossa):
        foto, volo, self._volo_prossimo = self._foto_tavolo(), self._volo_prossimo, False
        testo = self._parole_del_gioco(mossa.mossa) or tr("Mossa: {mossa}", mossa=mossa.descrizione())
        self._storia.append(copy.deepcopy(self.gioco))
        self._storia_auto.append({"auto": None, "mossa": mossa.mossa})
        self._viste_storia.append(len(self._viste))
        self.gioco._applica_mossa(None, mossa.mossa)
        self._mosse_fatte += 1
        self._registra_partita()
        prossima = self._prossima_automatica(self.gioco)
        if prossima is not None and self.ritardo_automatiche > 0:
            self._mostra_in_attesa(testo, prossima)
        else:
            self._aggiorna(testo + self._automatiche())
        self._effetti_dopo(foto, volo)

    def _foto_tavolo(self):
        """Il tavolo prima di una mossa, per gli effetti (qui nessuno)."""

    def _effetti_dopo(self, foto, volo=False):
        """Gli effetti dopo una mossa (qui nessuno)."""

    def _mostra_in_attesa(self, testo, prossima):
        """Mostra la posizione dopo la mossa (le carte appena pescate) e fa le mosse
        automatiche dopo una pausa; intanto il tavolo non si tocca."""
        self._in_attesa, self._testo_attesa = True, testo
        if hasattr(self.gioco, "_chiave_posizione"):
            self._viste.append(self.gioco._chiave_posizione())
        self.pile = pile(self.gioco, self.zone)
        try:
            self.dati_snapshot = self.gioco._build_snapshot("")["zones"]["tableau"]["data"]
        except Exception:
            self.dati_snapshot = {}
        self.mosse, self._cambiano_esito = [], []
        self.tavolo.evidenzia, self.tavolo.evidenzia_carte = {}, set()
        self.messaggio = f"{testo}  ·  " + tr("tra poco da sola: {mossa}…", mossa=prossima[0].replace("_", " "))
        self.colore = None
        self._aspetta()

    def _aspetta(self):
        """Tra ``ritardo_automatiche`` ms va chiamata ``_fine_attesa``."""

    def _fine_attesa(self):
        if self._in_attesa:
            self._in_attesa = False
            foto = self._foto_tavolo()
            self._aggiorna(self._testo_attesa + self._automatiche())
            self._effetti_dopo(foto)

    def annulla(self):
        self._in_attesa = False             # annulla anche la mossa che le aspettava
        if self._storia:
            if len(self._storia_auto) == len(self._storia):
                self._storia_auto.pop()
            self.gioco = self._storia.pop()
            self._torna_viste()
            self._mosse_fatte -= 1
            self._aggiorna(tr("Mossa annullata."))

    def _evidenzia_mossa(self, m: Mossa):
        """Evidenzia sul tavolo le carte che la mossa prende e le pile dove le porta."""
        self.tavolo.evidenzia_carte = set()
        for k, tolte in m.sorgenti.items():
            self.tavolo.evidenzia_carte |= {(k, i) for i in range(m.inizio[k], m.inizio[k] + len(tolte))}
        self.tavolo.evidenzia = {k: WARN for k in m.destinazioni}

    def suggerisci(self):
        """Evidenzia la mossa che farebbe il gioco automatico (motore e look-ahead
        scelti), mai verso una posizione già vista in questa partita: la prima mossa
        permessa spesso sposta una carta avanti e indietro all'infinito."""
        if self._in_attesa or not self.mosse:
            return
        m, perche = self.mosse[0], tr("la prima mossa permessa nell'ordine delle regole")
        if hasattr(self.gioco, "_chiave_posizione") and hasattr(self.gioco, "_salva"):
            giocatore = self._nuovo_giocatore(copy.deepcopy(self.gioco))
            decisione = giocatore.decidi(traccia=False)
            scelta = next((x for x in self.mosse
                           if decisione is not None and x.mossa == decisione.mossa), None)
            if scelta is not None:
                m = scelta
                perche = (tr("scelta guardando avanti; non è detto che porti alla vittoria") if giocatore.con_lookahead
                          else tr("la prima mossa permessa nell'ordine delle regole verso una posizione nuova"))
        self._evidenzia_mossa(m)
        self.messaggio, self.colore = (tr("Suggerimento: {mossa} ({perche}).", mossa=self._parole_del_gioco(m.mossa) or m.descrizione(),
                                          perche=perche), AMBER)

    def testo_mossa(self, mossa) -> str:
        """Che cosa fa una mossa permessa dalla posizione di adesso: con le parole del gioco
        (``_testo_mossa``), se le ha, altrimenti «regola: carte da → a»."""
        proprio = self._parole_del_gioco(mossa)
        if proprio:
            return proprio
        copia = copy.deepcopy(self.gioco)
        copia._applica_mossa(None, mossa)
        return self._descrivi(pile(self.gioco, self.zone), pile(copia, self.zone), mossa)

    def _parole_del_gioco(self, mossa) -> str:
        return self.gioco._testo_mossa(mossa) if hasattr(self.gioco, "_testo_mossa") else ""

    def _descrivi(self, prima, dopo, mossa) -> str:
        """«regola: 7♥ colonne 3 → basi ♥» dalla differenza tra due posizioni."""
        cambi = effetto(prima, dopo)
        nome = mossa[0] if isinstance(mossa, tuple) and mossa and isinstance(mossa[0], str) else str(mossa)
        sorgenti = [(k, t) for k, (t, _, _) in cambi.items() if t]
        destinazioni = [(k, a) for k, (_, a, _) in cambi.items() if a]

        def posto(k):
            zona, i = k
            n = len([kk for kk in prima if kk[0] == zona])
            zona = tr(zona)                 # «tallone», «pozzo»… si traducono; un nome inventato resta
            if isinstance(i, str):
                return f"{zona} {SEMI_ICON.get(i, i)}"
            return zona if n <= 1 else f"{zona} {i + 1 if isinstance(i, int) else i}"

        def carte(cs):
            cs = [c for c in cs if c]
            testo = " ".join(map(nome_carta, cs[:3]))
            return testo + ("…" if len(cs) > 3 else "")
        if len(cambi) > 3:
            return tr("{replace}: tutto il tavolo", replace=nome.replace('_', ' '))
        da = ", ".join(posto(k) for k, _ in sorgenti)
        a = ", ".join(posto(k) for k, _ in destinazioni)
        dal_tallone = any(self.tipo_zona(k) == "pila_coperta" for k, _ in sorgenti)
        if dal_tallone:
            mosse = tr("una carta") if destinazioni and len(destinazioni[0][1]) == 1 else tr("carte")  # coperte
        else:
            mosse = carte(destinazioni[0][1]) if destinazioni else carte(sorgenti[0][1]) if sorgenti else ""
        freccia = f"{da} → {a}" if a else tr("{da} → fuori", da=da)
        return f"{nome.replace('_', ' ')}: {mosse} {freccia}".strip()

    def spiega_mossa(self, m: Mossa, testo: str):
        """Evidenzia la mossa sul tavolo e scrive quale regola la permette."""
        if m not in self.mosse:
            return                          # la posizione è cambiata con il menu aperto
        self._evidenzia_mossa(m)
        regola = next((r for r in self.config.get("mosse", [])
                       if str(r.get("nome", "")).replace("-", "_") == m.descrizione()), {})
        condizioni = [str(c).replace("_", " ") for c in
                      (regola.get("condizione"), regola.get("condizione2"))
                      if c and c not in ("sempre", "nessuna")]
        if condizioni:
            unione = f" {tr('oppure')} " if regola.get("op") == "o" else f" {tr('e')} "
            testo += "  ·  " + tr("permessa perché: {elenco}", elenco=unione.join(condizioni))
        self.messaggio, self.colore = testo, AMBER

    def passo_finale(self) -> bool:
        """Una mossa di «Finisci la partita»; False se non ce ne sono più. Si segue la strada
        già trovata, anche se le mosse automatiche del gioco ne hanno già fatta una parte."""
        strada = self._finale_vinto()
        mossa = next((m for m in self.mosse if strada and m.mossa == strada[0]), None)
        if mossa is None:
            return False
        ritardo, self.ritardo_automatiche = self.ritardo_automatiche, 0
        try:
            self._volo_prossimo = True
            self._esegui(mossa)
        finally:
            self.ritardo_automatiche = ritardo
        return self._esito_attuale is None

    def nome_pila(self, k) -> str:
        """Etichetta della zona, con il numero della pila se la zona ne ha più d'una."""
        z = next((z for z in self.zone if z["nome"] == k[0]), {})
        nome = tr(z.get("etichetta") or k[0])
        if len([kk for kk in self.pile if kk[0] == k[0]]) > 1:
            nome += f" {SEMI_ICON.get(k[1], k[1]) if isinstance(k[1], str) else k[1] + 1 if isinstance(k[1], int) else k[1]}"
        return nome

    def tipo_zona(self, k) -> str:
        return next((z["tipo"] for z in self.zone if z["nome"] == (k[0] if k else None)), "")

    def _conto_alla_rovescia(self) -> str:
        """
        Per i giochi che ribaltano il pozzo nel tallone o lo ricostituiscono (regole con
        contatore ``_giri_<regola>`` e limite ``N_ROUND``, o 1 per «ricicla_tallone»):
        a che punto del ciclo si è, così il giocatore non deve ricordarlo.

        * ribaltamento del pozzo: pescate che mancano a finire il tallone (carte del
          tallone diviso carte per pescata) e ribaltamenti ancora permessi;
        * ridistribuzione o raccolta di tutto il tavolo: quante ne restano e, se c'è
          un tallone con carte, quante carte gli rimangono.
        Stringa vuota se il gioco non ha niente di simile.
        """
        g = self.gioco
        pezzi = []
        turno = self._turno_aperto()
        if turno:
            pezzi.append(tr("Mossa «{regola}» in corso: {mancano}", regola=turno["nome"].replace("_", " "),
                            mancano=self._testo_turno(turno)))
        if any(self._regola_giro(k) for k in self.pile if self.tipo_zona(k) == "pila_coperta"):
            pezzi.append(tr("Tallone: un clic dà una carta a ogni pila, trascinando scegli tu la pila"))
        for m in self.config.get("mosse", []):
            nome = m["nome"].replace("-", "_")
            giri = getattr(g, f"_giri_{nome}", None)
            if not isinstance(giri, int):
                continue
            effetto, da = m.get("effetto", ""), m.get("da", "")
            if da == "tallone" and effetto.startswith("ricicla"):
                limite = 1 if effetto == "ricicla_tallone" else getattr(g, "N_ROUND", None)
                if not isinstance(limite, int):
                    continue
                tallone = getattr(g, m.get("da_zona") or "tallone", None)
                pozzo = getattr(g, m.get("a_zona") or "pozzo", None)
                if not isinstance(tallone, list):
                    continue
                rimasti = max(0, limite - giri)
                per_pescata = max(1, int(getattr(g, "CARTE_PESCATE", 1) or 1))
                if tallone:
                    pescate = -(-len(tallone) // per_pescata)
                    parte = trn("Tallone: {n} carta", "Tallone: {n} carte", len(tallone))
                    if per_pescata > 1:        # con pescate da più carte conta anche quante
                        parte += " " + trn("({n} pescata)", "({n} pescate)", pescate)
                elif pozzo and rimasti:
                    parte = tr("Tallone finito: si può ribaltare il pozzo")
                else:
                    parte = tr("Tallone finito")
                parte += " · " + (tr("ribaltamenti rimasti: {n}", n=rimasti) if rimasti else
                                  tr("nessun ribaltamento rimasto"))
                pezzi.append(parte)
            elif da.startswith("tutta(") and isinstance(getattr(g, "N_ROUND", None), int):
                rimaste = max(0, g.N_ROUND - giri)
                parte = tr("Ridistribuzioni rimaste: {n}", n=rimaste)
                tallone = getattr(g, "tallone", None)
                if isinstance(tallone, list) and tallone:
                    parte += " · " + trn("tallone: {n} carta", "tallone: {n} carte", len(tallone))
                pezzi.append(parte)
        return "  ·  ".join(pezzi)

    def _turno_aperto(self, gioco=None) -> dict | None:
        """Il giro di una regola cominciato e non finito che ferma le altre mosse (vincoli
        «turno» e «fine_turno», la ricarica di Volpe Astuta): regola, zona di partenza e di
        arrivo, quante carte mancano e, se ogni pila ne riceve una sola, le pile già servite."""
        g = gioco or self.gioco
        regole = regole_con_vincoli(self.config)
        attese = {v["fine_turno"] for _, v in regole if "fine_turno" in v}
        for m, v in regole:
            nome = m["nome"].replace("-", "_")
            fatte = getattr(g, f"_turno_{nome}", 0)
            if nome not in attese or "turno" not in v or not fatte:
                continue
            da = str(m.get("da_zona") or "").split(",")[0].strip()
            resto = getattr(g, da, None)
            if resto:
                return {"nome": nome, "da": da, "a": m.get("a_zona"),
                        "mancano": min(int(v["turno"]) - fatte, len(resto)),
                        "servite": getattr(g, f"_serviti_{nome}", None)}
        return None

    def _testo_turno(self, turno: dict) -> str:
        n = turno["mancano"]
        testo = trn("manca {n} carta", "mancano {n} carte", n)
        if turno["servite"] is not None:
            testo += ", " + tr("una per pila, sulle pile col segno +")
        return testo

    def _motivo_turno(self, k, dest=None) -> str:
        """Perché la mossa da k (verso dest) aspetta la fine di un giro; "" se non è per quello."""
        turno = self._turno_aperto()
        if not turno:
            return ""
        if k[0] == turno["da"]:
            if dest is not None and dest[0] == turno["a"] and dest[1] in (turno["servite"] or ()):
                return tr("questa pila ha già avuto la sua carta.")
            return ""
        zone = [[z.strip() for z in str(m.get("da_zona") or "").split(",")] for m in self.config.get("mosse", [])]
        vincoli = {id(m): v for m, v in regole_con_vincoli(self.config)}
        regole = [vincoli.get(id(m), {}) for m, da in zip(self.config.get("mosse", []), zone)
                  if k[0] in da and (dest is None or dest[0] in str(m.get("a_zona") or "").replace(" ", "").split(","))]
        if regole and all(v.get("fine_turno", "").replace("-", "_") == turno["nome"] for v in regole):
            return tr("prima va finita la mossa «{regola}».", regola=turno["nome"].replace("_", " "))
        return ""

    def segni_pile(self) -> dict:
        """Pila → segno da mostrare sul tavolo: "+" se aspetta la carta di un giro cominciato
        (Volpe Astuta), "✓" se la sua carta è a posto e non si muove più (Sofia)."""
        g, segni = self.gioco_mostrato, {}
        turno = self._turno_aperto(g)
        if turno and turno["servite"] is not None:
            segni = {k: "+" for k in self.pile if k[0] == turno["a"] and k[1] not in turno["servite"]}
        for m, v in regole_con_vincoli(self.config):
            if "riga_del_seme" in v and hasattr(g, "_a_posto"):
                segni.update({k: "✓" for k in self.pile if k[0] == m.get("a_zona") and g._a_posto(k[1])})
        return segni

    def _niente_nascosto(self) -> bool:
        """Sul tavolo non c'è niente di nascosto: tallone vuoto e nessuna carta coperta."""
        g = self.gioco
        for z in self.zone:
            nome = z["nome"]
            if z.get("tipo") == "pila_coperta" and any(c for k, c in self.pile.items() if k[0] == nome):
                return False
            cop = coperte_della_zona(g, nome)
            if cop and any(len(r) for r in cop):
                return False
        return True

    def _vinta_in_ogni_ordine(self) -> bool:
        """Giochi senza scelte: il gioco vince qualunque sia l'ordine delle carte ancora
        nel tallone, se sono poche e non c'è altro di coperto. Così si può dire che la
        partita è vinta senza svelare niente."""
        g = self.gioco
        if not self._deterministico or hasattr(g, "_casuale"):
            return False
        talloni = []
        for z in self.zone:
            cop = coperte_della_zona(g, z["nome"])
            if cop and any(len(r) for r in cop):
                return False
            if z.get("tipo") == "pila_coperta" and any(c for k, c in self.pile.items() if k[0] == z["nome"]):
                talloni.append(z["nome"])
        if len(talloni) != 1:
            return False
        carte = getattr(g, talloni[0], None)
        if not (isinstance(carte, list) and all(isinstance(c, tuple) for c in carte)
                and 0 < len(carte) <= CARTE_NASCOSTE_CERTE):
            return False
        copia = copy.deepcopy(g)
        for ordine in dict.fromkeys(itertools.permutations(carte)):
            setattr(copia, talloni[0], list(ordine))
            if self._finale(copia) != 0:
                return False
        return True

    def _finale_vinto(self) -> list | None:
        """Le mosse che vincono la partita, se è già vinta in modo sicuro: niente di
        nascosto sul tavolo (o, nei giochi senza scelte, poche carte nel tallone con cui si
        vince in qualunque ordine), nessuna mossa a caso, nessuna mossa che peggiora il
        risultato o lo migliora di più di 2 (una carta o una coppia per mossa, o tutte le
        carte di una terna o di un gruppo: così la vittoria si vede), e una strada che arriva a 0 entro LIMITE_FINALE posizioni.
        Finché la strada trovata prima vale ancora si tiene quella: cercandone una nuova a
        ogni mossa si poteva riportare indietro la carta appena spostata, senza fine.
        Nei giochi senza scelte la strada usa solo mosse che il giocatore può fare, cioè
        che non cambiano l'esito."""
        g = self.gioco
        if not (hasattr(g, "_salva") and hasattr(g, "_risultato") and hasattr(g, "_chiave_posizione")):
            return None
        # a finale in corso la strada già trovata vale anche se ha rimesso carte coperte
        # nel tallone (una ridistribuzione)
        coperte = not self._niente_nascosto()
        if not self.mosse or (coperte and not self._deterministico
                              and not (self._finendo and self._strada_vinta)):
            return None
        copia = copy.deepcopy(g)
        viste, esplorate = {copia._chiave_posizione()}, [0]
        casuale = getattr(copia, "_casuale", None)
        #: mosse che tolgono insieme una terna o un gruppo (Otto: J, Q e K); la mossa è
        #: (regola, posti, numero di carte, …)
        di_gruppo = {str(r.get("nome", "")).replace("-", "_") for r in self.config.get("mosse", [])
                     if str(r.get("da", "")).startswith(("terna", "gruppo"))}

        def permessa(m):
            """Nei giochi senza scelte: la mossa del gioco, o una che porta ancora alla
            vittoria (come in :meth:`_togli_mosse_che_cambiano_esito`)."""
            return (not self._deterministico or m == copia._mosse_da_stato(None)[0]
                    or self._finale(copia, m) == 0)

        def resto_di(strada):
            """La coda più corta di `strada` che dalla posizione attuale arriva a 0, o None."""
            inizio = copia._salva()
            for j in range(len(strada) - 1, -1, -1):
                for m in strada[j:]:
                    if m not in copia._mosse_da_stato(None):
                        break
                    copia._applica_mossa(None, m)
                else:
                    vinta = copia._risultato() == 0
                    copia._ripristina(inizio)
                    if vinta and permessa(strada[j]):
                        return strada[j:]
                copia._ripristina(inizio)
            return None

        def possibili(conta=False):
            """Le mosse adatte a un finale dalla posizione della copia, come
            (risultato dopo, ordine, mossa, chiave). Con `conta` ogni mossa provata va nel
            limite, e a limite superato non ce ne sono."""
            prima, salvato, out = copia._risultato(), copia._salva(), []
            for m in copia._mosse_da_stato(None):
                if casuale is not None and casuale(m):
                    continue
                if conta:
                    esplorate[0] += 1
                    if esplorate[0] > LIMITE_FINALE:
                        return []
                copia._applica_mossa(None, m)
                dopo, chiave = copia._risultato(), copia._chiave_posizione()
                copia._ripristina(salvato)
                # una mossa del finale mette a posto al più una carta o una coppia, o le carte
                # di una terna o di un gruppo: se ne toglie di più (Royal Flush) la vittoria
                # non si vede a occhio
                massimo = m[2] if m[0] in di_gruppo else 2
                if 0 <= prima - dopo <= massimo and chiave not in viste:
                    out.append((dopo, len(out), m, chiave))
            return sorted(out, key=lambda c: c[:2])         # prima le migliori

        def avanti():
            """Fa finché ce ne sono la mossa che migliora di più il risultato, senza
            tentativi: i finali lunghi (24 carte di Limited) non stanno in LIMITE_FINALE."""
            fatte = []
            while copia._risultato() > 0:
                prima = copia._risultato()
                migliore = next((c for c in possibili() if c[0] < prima and permessa(c[2])), None)
                if migliore is None:
                    break
                _, _, m, chiave = migliore
                viste.add(chiave)
                copia._applica_mossa(None, m)
                fatte.append(m)
            return fatte

        def cerca():
            if copia._risultato() == 0:
                return []
            salvato = copia._salva()
            for _, _, m, chiave in possibili(conta=True):
                if not permessa(m):
                    continue
                viste.add(chiave)
                copia._applica_mossa(None, m)
                resto = cerca()
                copia._ripristina(salvato)
                if resto is not None:
                    return [m] + resto
                if esplorate[0] > LIMITE_FINALE:
                    return None
            return None

        try:
            # senza scelte: se il gioco da qui non vince, nessuna mossa permessa può vincere
            if self._deterministico and self._finale(g) != 0:
                return None
            if self._strada_vinta:
                resto = resto_di(self._strada_vinta)
                if resto:
                    return resto
            if coperte and not self._vinta_in_ogni_ordine():
                return None
            if self._finendo:       # strada persa a metà finale: mai tornare sui propri passi
                viste |= set(self._viste) | {p._chiave_posizione() for p in self._storia}
            inizio, da_qui = copia._salva(), set(viste)
            strada = avanti()
            if copia._risultato() != 0:     # la via diritta non basta: si cerca da capo
                copia._ripristina(inizio)
                viste = da_qui
                strada = cerca()
        except Exception:               # una ricerca che fallisce non deve fermare la partita
            return None
        return strada or None

    def _stallo(self, mosse: int = MOSSE_PRIMA_DEL_LOOP) -> int | None:
        """Il miglior risultato della partita, se le ultime `mosse` non l'hanno migliorato;
        None se si sta progredendo."""
        g = self.gioco
        if not hasattr(g, "_salva") or not hasattr(g, "_risultato") or len(self._storia) < mosse:
            return None
        risultati = [p._risultato() for p in (*self._storia, g)]
        record = min(risultati)
        return None if min(risultati[:-mosse]) > record else record

    def puo_chiudere_persa(self) -> bool:
        """«Finisci la partita» può cercare se la partita è persa: è in corso e in stallo."""
        return (self._esito_attuale is None and not self._strada_vinta and self._auto is None
                and not self._in_attesa and self._stallo() is not None)

    def chiudi_persa(self):
        """Cerca a fondo se si può ancora progredire. Se no la partita è persa; se sì
        evidenzia la prima mossa della strada."""
        if not self.puo_chiudere_persa():
            return
        from ui.gioco_automatico import cerca_sbocco
        g, record = self.gioco, self._stallo()
        verdetto, prima = cerca_sbocco(g, record, POSIZIONI_CHIUSURA, SECONDI_CHIUSURA)
        if verdetto == "persa":
            self._loop_verificato = ((repr(g._salva()), record), True)     # lo legge _in_loop
            self._aggiorna()
            return
        if verdetto == "via":
            testo = tr("Non è ancora persa: si può migliorare, a cominciare dalla mossa evidenziata.")
        elif verdetto == "caso":
            testo = tr("Non si può sapere se è persa: ci sono mosse a caso.")
        else:
            testo = tr("Non si può sapere se è persa: le posizioni possibili sono troppe.")
        self._aggiorna(testo, AMBER)
        mossa = next((m for m in self.mosse if m.mossa == prima), None)
        if mossa is not None:
            self._evidenzia_mossa(mossa)

    def _in_loop(self) -> bool:
        """La posizione attuale non ha sbocco (:func:`senza_sbocco`). Si controlla solo
        dopo MOSSE_PRIMA_DEL_LOOP mosse senza un risultato migliore: la verifica può
        costare un secondo e finché si progredisce non serve."""
        from ui.gioco_automatico import senza_sbocco
        g = self.gioco
        record = self._stallo()
        if record is None:
            return False
        chiave = (repr(g._salva()), record)
        if chiave != self._loop_verificato[0]:     # stessa posizione: stesso verdetto
            self._loop_verificato = (chiave, senza_sbocco(g, record))
        return self._loop_verificato[1]

    def _risultato_partita(self) -> int | None:
        g = self.gioco
        if hasattr(g, "_risultato"):
            return g._risultato()
        return g._carte_rimaste() if hasattr(g, "_carte_rimaste") else None

    def _registra_partita(self):
        """Alla prima mossa fatta a mano la partita entra nel database."""
        if not self.registra or self._id_partita is not None:
            return
        gioco = os.path.splitext(os.path.basename(self.modulo.__file__))[0]
        try:
            self._id_partita = db_partite.nuova_partita_mano(
                gioco, self.nome, self._mosse_fatte, self._risultato_partita(),
                db_partite.nome_mazzo(len(self._mazzo)))
        except (sqlite3.Error, OSError) as e:      # la partita continua lo stesso
            print(tr("Database Partite: {errore}", errore=e), file=sys.stderr)

    def _annota_partita(self, vinta: bool):
        """Aggiorna mosse, risultato ed esito della partita registrata. Dopo una
        mossa del gioco automatico il record non cambia più."""
        if self._id_partita is None or self._auto_usato:
            return
        try:
            db_partite.aggiorna_partita_mano(
                self._id_partita, vinta, self._mosse_fatte, self._risultato_partita())
        except (sqlite3.Error, OSError) as e:
            print(tr("Database Partite: {errore}", errore=e), file=sys.stderr)

    def _prossima_automatica(self, g):
        """La prima mossa permessa, se si fa da sola: regole con effetto «automatica» e,
        con «Auto: riempi i vuoti», i riempimenti obbligatori (senza, anche quelli
        «automatica» restano a mano)."""
        regole = {m["nome"].replace("-", "_") for m in self.config.get("mosse", [])
                  if m.get("effetto") == "automatica"}
        riempimenti = regole_riempimento(self.config)
        if self.riempie_vuoti():
            regole |= riempimenti
        else:
            regole -= riempimenti
        obbligate = set()
        if self.fa_obbligate():
            obbligate = regole_obbligate(self.config)
            regole |= obbligate
        if not regole:
            return None
        legali = g._mosse_da_stato(None)
        if not legali or (hasattr(g, "_esito") and g._esito(legali) is not None):
            return None
        prima = legali[0]
        nome = prima[0] if isinstance(prima, tuple) and prima and isinstance(prima[0], str) else None
        if nome not in regole:
            return None
        # più pile da cui prendere la carta (i ventagli di Duchess): sceglie il giocatore
        if nome in riempimenti and len({m[1:2] for m in legali if m[0] == nome}) > 1:
            return None
        # mossa obbligata: da sola solo se non c'è niente da scegliere
        if nome in obbligate and not senza_scelta(legali, obbligate, self.config):
            return None
        return prima

    @staticmethod
    def _finale(gioco, mossa=None):
        """Il risultato della partita giocata dal gioco stesso (la prima mossa per
        priorità, come nella simulazione) dopo la mossa data. Conta solo il risultato,
        non la posizione finale: l'Orologio elimina la stessa carta su una qualunque
        delle ore dello stesso valore."""
        copia = copy.deepcopy(gioco)
        if mossa is not None:
            copia._applica_mossa(None, mossa)
        return copia.gioca().valore

    def _togli_mosse_che_cambiano_esito(self, legali):
        """Giochi deterministici (D_): una mossa del giocatore è permessa solo se la
        partita, continuata dal gioco, arriva dove sarebbe arrivata con la mossa del
        gioco (la prima per priorità). Così l'ordine delle mosse è libero quando è
        indifferente (Tappeto: riempire un buco con la carta del pozzo che poi va sulla
        base) e vietato quando cambierebbe l'esito."""
        prima = legali[0] if legali else None
        riferimento = self._finale(self.gioco)
        tenute = []
        for m in self.mosse:
            if m.mossa == prima or self._finale(self.gioco, m.mossa) == riferimento:
                tenute.append(m)
            else:
                self._cambiano_esito.append(m)
        self.mosse = tenute

    def _vietata_o_esito(self, candidate_vietate, testo):
        """Rifiuta una mossa spiegando se è vietata dalle regole o perché cambierebbe
        l'esito del gioco deterministico."""
        if candidate_vietate:
            self._vietata(tr("cambierebbe l'esito del gioco: in questo gioco senza scelte le mosse si possono fare "
                             "in un altro ordine solo se il risultato non cambia."))
        else:
            self._vietata(testo)

    def _automatiche(self) -> str:
        """Fa da sole le mosse delle regole con effetto «automatica» finché la prima
        mossa permessa (nell'ordine delle regole) è una di quelle: le mosse obbligate
        dei giochi D_ (il Re di Strigoli al suo posto, i buchi del Tappeto dal pozzo).
        «Annulla mossa» le toglie insieme alla mossa che le ha fatte scattare.
        Restituisce il testo da aggiungere al messaggio."""
        fatte = []
        g = self.gioco
        for _ in range(500):
            prima = self._prossima_automatica(g)
            if prima is None:
                break
            nome = prima[0]
            g._applica_mossa(None, prima)
            if hasattr(g, "_chiave_posizione"):
                self._viste.append(g._chiave_posizione())
            self._mosse_fatte += 1
            fatte.append(nome)
        if not fatte:
            return ""
        return "  ·  " + tr("da sola: {mosse}", mosse=", ".join(dict.fromkeys(f.replace("_", " ") for f in fatte))) \
            + (f" ({len(fatte)})" if len(fatte) > 1 else "")

    def _nuovo_giocatore(self, gioco=None):
        """Il giocatore automatico dalla posizione attuale, che sa della partita fatta
        fin qui: le posizioni già viste, il miglior punteggio e da quante mosse non
        migliora."""
        from ui.gioco_automatico import GiocatoreAutomatico
        gioco = self.gioco if gioco is None else gioco
        lookahead, motore = self.ricerca_scelta()
        lk = lookahead if self._con_lookahead else None
        giocatore = GiocatoreAutomatico(gioco, lk, motore or "gioco",
                                        self._regole_casuali)
        if hasattr(gioco, "_chiave_posizione"):
            giocatore.viste |= {p._chiave_posizione() for p in self._storia}
        if hasattr(gioco, "_punteggio"):
            punteggi = [p._punteggio() for p in (*self._storia, gioco)]
            giocatore.record = max(punteggi)
            giocatore.stallo = len(punteggi) - 1 - punteggi.index(giocatore.record)
        return giocatore

    def _motivo_divieto(self, k, dest, n_carte: int) -> str:
        """Perché le carte della pila k non possono andare sulla pila dest: la regola
        violata, spiegata con le parole del glossario del wizard (`ui/spiega_regole.py`)."""
        from ui import spiega_regole
        motivo = self._motivo_turno(k, dest)
        if motivo:
            return motivo
        if hasattr(self.gioco, "_perche_vietata"):      # i giochi scritti a mano lo dicono loro
            return self.gioco._perche_vietata(k, dest) or tr("non c'è una regola che lo permetta.")
        try:
            return spiega_regole.perche_vietata(self.config, k[0], dest[0], self.nome_pila(k),
                                                self.nome_pila(dest), n_carte)
        except Exception:
            return trn("la carta non può andare lì per le regole del gioco.",
                       "le {n} carte non possono andare lì per le regole del gioco.", n_carte)

    def _vietata(self, testo):
        self._aggiorna("✋  " + tr("Mossa non permessa: {motivo}", motivo=testo), WARN)

    def _torna_viste(self):
        """Annullando una mossa si dimenticano le posizioni viste da lì in poi."""
        if self._viste_storia:
            del self._viste[self._viste_storia.pop():]

    def _mosse_tavolo(self):
        """Le mosse che rimescolano il tavolo, senza toccare il tallone: almeno 3 pile
        perdono e ricevono carte insieme (Mescola di Crescent) o almeno 3 pile ne
        ricevono (ridistribuzioni, anche dai soli scarti quando le colonne sono vuote).
        Le mosse di trascinamento hanno una pila di destinazione sola."""
        tallone = {z["nome"] for z in self.zone if z.get("tipo") == "pila_coperta"}
        compatta = {r["nome"].replace("-", "_") for r in self.config.get("mosse", [])
                    if r.get("effetto") in _EFFETTI_A_PULSANTE or _in_alternativa(r)}
        return [m for m in self.mosse
                if m.descrizione() in compatta
                or ((len(set(m.sorgenti) & set(m.destinazioni)) >= 3 or len(m.destinazioni) >= 3)
                    and not any(k[0] in tallone for k in m.cambi))]

    def _prende(self, m: Mossa, k, i) -> bool:
        """La mossa si fa prendendo la carta i della pila k: la prende proprio da lì,
        oppure k mostra solo la cima, i è la cima e la mossa prende carte fino in cima
        (Orologio: «nessuna_eliminata» sposta tutta la pila delle pescate)."""
        if m.prende(k, i):
            return True
        carte = self.pile.get(k, [])
        return (k in m.sorgenti and i == len(carte) - 1
                and self.tipo_zona(k) not in _IN_COLONNA + _IN_RIGA + ("pila_coperta",)
                and m.inizio[k] + len(m.sorgenti[k]) == len(carte))

    def pulsanti_tavolo(self) -> list[dict]:
        """I pulsanti sul tavolo: quelli messi nel Designer (con la loro azione) e, per le
        regole che rimescolano il tavolo senza un pulsante nel Designer, uno messo dalla
        finestra. Ognuno: regola, testo, rimasti (rimescolamenti, o None), attivo
        (la mossa è permessa adesso), designer (l'elemento del Designer, o None)."""
        regole = {m["nome"].replace("-", "_"): m for m in self.config.get("mosse", [])}
        permesse = set() if self._in_attesa else {m.descrizione() for m in self.mosse}
        di_tavolo = {r["nome"].replace("-", "_") for r in self.regole_tavolo}
        out = []

        def voce(nome, designer):
            giri, totale = getattr(self.gioco, f"_giri_{nome}", None), getattr(self.gioco, "N_ROUND", None)
            testo = tr((designer or {}).get("label") or nome.replace("_", " ").capitalize())
            if testo.lower() == "pulsante":
                testo = nome.replace("_", " ").capitalize()
            out.append({"regola": regole.get(nome, {"nome": nome}),
                        "testo": testo + ("  (M)" if nome in di_tavolo else ""),
                        "rimasti": max(0, totale - giri) if isinstance(giri, int) and isinstance(totale, int)
                        else None,
                        "attivo": nome in permesse, "designer": designer})

        fatte = set()
        for d in self.pulsanti_designer:
            nome = str(d["props"]["azione"]).replace("-", "_")
            voce(nome, d)
            fatte.add(nome)
        for r in self.regole_tavolo:
            nome = r["nome"].replace("-", "_")
            if nome not in fatte:
                voce(nome, None)
                fatte.add(nome)
        return out

    def clic_pulsante(self, info: dict):
        """Clic su un pulsante del tavolo: fa la sua mossa, o spiega perché adesso no."""
        if self._in_attesa or (self._auto is not None and not self._in_pausa):
            return
        nome = info["regola"]["nome"].replace("-", "_")
        regola = info["regola"]
        mossa = next((m for m in self.mosse if m.descrizione() == nome), None)
        if mossa is not None:
            self._esegui_da_pulsante(mossa)
        elif info["rimasti"] == 0:
            self._vietata(tr("non ci sono più rimescolamenti."))
        elif "nessuna_altra_mossa" in (regola.get("condizione"), regola.get("condizione2")):
            self._vietata(tr("si rimescola solo quando non ci sono altre mosse."))
        elif any(m.descrizione() == nome for m in self._cambiano_esito):
            self._vietata_o_esito([True], "")
        else:
            motivo = (self.gioco._perche_vietata((nome, None), (None, None))
                      if hasattr(self.gioco, "_perche_vietata") else "")
            self._vietata(motivo or tr("adesso le regole non permettono «{mossa}».", mossa=nome.replace("_", " ")))

    def _esegui_da_pulsante(self, mossa: Mossa):
        """La mossa di un pulsante del tavolo; se dà carte dal tallone, le carte volano."""
        if any(self.tipo_zona(k) == "pila_coperta" for k in mossa.sorgenti):
            self._volo_prossimo = True
        self._esegui(mossa)

    def carta_sola(self, k) -> bool:
        """Dalla pila k si solleva solo la carta presa, senza quelle che ha sopra."""
        return self.tipo_zona(k) in _CARTA_SINGOLA or k[0] in self.zone_a_carta

    def mossa_tavolo(self):
        if self._in_attesa:
            return                          # mosse automatiche in arrivo
        di_tavolo = self._mosse_tavolo()
        if di_tavolo:
            self._esegui_da_pulsante(di_tavolo[0])

    def lascia(self, k, i, dest):
        """Carte di k dall'indice i lasciate sulla pila dest."""
        if self._in_attesa:
            return                          # mosse automatiche in arrivo
        if self._auto is not None and not self._in_pausa:
            return                          # mentre il gioco automatico gioca il tavolo non si tocca
        carte = self.pile.get(k, [])[i:]
        if self.carta_sola(k):
            carte = carte[:1]
        if dest == k:
            # carta lasciata sulla sua stessa pila: una mossa che toglie da questa pila
            # quella carta e almeno un'altra (Coppie: prima e ultima carta della fila)
            stessa = [m for m in self.mosse if i in m.tolte_qui.get(k, ()) and len(m.tolte_qui[k]) > 1]
            if stessa:
                self._esegui(stessa[0])
                return
        if dest is None or dest == k:
            self._aggiorna()
            return
        candidate = [m for m in self.mosse if self._prende(m, k, i) and dest in m.cambi and dest != k]
        # prima le mosse che prendono proprio quelle carte e le portano proprio lì
        candidate.sort(key=lambda m: (0 if m.prende(k, i) else 1,
                                      0 if m.destinazioni.get(dest, [])[:len(carte)] == carte else 1,
                                      # «ordine_libero»: la pila trascinata si raccoglie per prima
                                      0 if m.mossa[1:2] and isinstance(m.mossa[1], tuple)
                                      and m.mossa[1][:1] == (k[1],) else 1))
        if candidate:
            self._esegui(candidate[0])
        elif not self._esegui_passando(k, dest):
            pesca = self._pesca_scoperta(k)     # c'è un pozzo: vale la sua regola
            self._vietata_o_esito([m for m in self._cambiano_esito if self._prende(m, k, i) and dest in m.cambi],
                                  self._motivo_divieto(pesca[1] if pesca else k, dest, len(carte)))

    def doppio_clic(self, k, i):
        if self._in_attesa:
            return                          # mosse automatiche in arrivo
        if self._auto is not None and not self._in_pausa:
            return                          # mentre il gioco automatico gioca il tavolo non si tocca
        if self.tipo_zona(k) == "pila_coperta":
            self.clic(k, i)                 # il secondo clic sul tallone vale come il primo
            return
        for m in sorted(self.mosse, key=lambda m: 0 if m.prende(k, i) else 1):
            if self._prende(m, k, i):
                self._volo_prossimo = True      # le carte volano dove vanno
                self._esegui(m)
                return
        self._vietata_o_esito([m for m in self._cambiano_esito if self._prende(m, k, i)],
                              self._motivo_turno(k)
                              or tr("per questa carta le regole non permettono nessuna mossa."))

    def _pesche_scoperte(self, k) -> list:
        """Le (mossa, pila d'arrivo) che portano da qualche parte la sola carta scoperta
        del tallone k; per prime quelle nel pozzo o negli scarti."""
        if k not in self.carte_girate():
            return []
        out = [(m, next(iter(m.destinazioni))) for m in self.mosse
               if len(m.sorgenti.get(k, ())) == 1 and len(m.destinazioni) == 1]
        return sorted(out, key=lambda p: not any(n in p[1][0] for n in ("pozzo", "scart")))

    def _pesca_scoperta(self, k):
        """La pesca nel pozzo o negli scarti della carta scoperta del tallone k, o None."""
        return next((p for p in self._pesche_scoperte(k)
                     if any(n in p[1][0] for n in ("pozzo", "scart"))), None)

    def _esegui_passando(self, k, dest) -> bool:
        """Porta su `dest` la carta scoperta del tallone k quando le regole lo permettono
        solo in due passi: prima nel pozzo (o in una casella che poi torna com'era: la
        Lettera A di Marco Antonio, l'anticamera di Udienze Reali), poi da lì a `dest`.
        Per il giocatore è una mossa sola, anche da annullare. False, senza toccare il
        tavolo, se non si può."""
        for pesca, passaggio in self._pesche_scoperte(k):
            if passaggio == dest:
                continue
            dopo = copy.deepcopy(self.gioco)
            dopo._applica_mossa(None, pesca.mossa)
            if self._prossima_automatica(dopo) is not None:
                continue
            prima_pile = pile(dopo, self.zone)
            cima = len(prima_pile[passaggio]) - 1
            for mossa in dopo._mosse_da_stato(None):
                copia = copy.deepcopy(dopo)
                copia._applica_mossa(None, mossa)
                seguito = Mossa(mossa, effetto(prima_pile, pile(copia, self.zone)))
                # solo la carta appena pescata, e solo verso `dest`
                if (seguito.prende(passaggio, cima) and set(seguito.sorgenti) == {passaggio}
                        and set(seguito.destinazioni) == {dest}):
                    break
            else:
                continue
            foto = self._foto_tavolo()
            self._storia.append(self.gioco)
            self._storia_auto.append({"auto": None, "mossa": mossa})
            self._viste_storia.append(len(self._viste))
            self.gioco = copia
            self._mosse_fatte += 1
            self._registra_partita()
            testo = self._parole_del_gioco(mossa) or tr("Mossa: {mossa}", mossa=seguito.descrizione())
            self._aggiorna(testo + self._automatiche())
            self._effetti_dopo(foto)
            return True
        return False

    def _destinazioni_tallone(self, k) -> int:
        """Su quante pile può andare la prima carta del tallone k, quando la scelta è del
        giocatore (nei giochi senza scelte una vale l'altra)."""
        if self._deterministico:
            return 0
        return len({d for m in self.mosse for d in m.destinazioni
                    if len(m.destinazioni) == 1 and len(m.sorgenti.get(k, ())) == 1})

    def _regola_giro(self, k) -> str:
        """La regola permessa adesso che dal tallone k dà una carta a ogni pila, nell'ordine
        che si vuole (vincoli «turno» e «una_per_giro», la ricarica di Volpe Astuta), o ""."""
        permesse = {m.descrizione() for m in self.mosse if k in m.sorgenti}
        return next((n for m, v in regole_con_vincoli(self.config) if "turno" in v and "una_per_giro" in v
                     for n in (m["nome"].replace("-", "_"),) if n in permesse), "")

    def _esegui_giro(self, regola: str):
        """Dà in una volta sola, pila dopo pila, le carte che mancano a finire il giro della
        regola: per il giocatore è una mossa sola, anche da annullare."""
        foto = self._foto_tavolo()
        prima, fatta = copy.deepcopy(self.gioco), None
        while fatta is None or getattr(self.gioco, f"_turno_{regola}"):
            mossa = next((m for m in self.gioco._mosse_da_stato(None) if m[0] == regola), None)
            if mossa is None:
                break                   # tallone finito
            self.gioco._applica_mossa(None, mossa)
            fatta = mossa
        if fatta is None:
            return
        self._storia.append(prima)
        self._storia_auto.append({"auto": None, "mossa": fatta})
        self._viste_storia.append(len(self._viste))
        self._mosse_fatte += 1
        self._registra_partita()
        self._aggiorna(tr("Mossa: {mossa}", mossa=regola) + self._automatiche())
        self._effetti_dopo(foto, True)

    def carte_girate(self) -> set:
        """I talloni di cui si vede la prima carta: scoperta con un clic per scegliere dove
        metterla, o di un giro cominciato in cui si sceglie la pila (Volpe Astuta)."""
        if self._auto is not None:
            return set()
        girate = set()
        if self._girata and self._girata[1:] == (id(self.gioco), len(self._storia)):
            girate.add(self._girata[0])
        turno = self._turno_aperto()
        if turno and turno["servite"] is not None:
            girate |= {k for k in self.pile if k[0] == turno["da"]}
        return girate

    def tallone_prendibile(self, k) -> bool:
        """La prima carta del tallone k si può trascinare: è scoperta, o comincia un giro in
        cui si sceglie la pila (si vede appena la si prende)."""
        return self.tipo_zona(k) == "pila_coperta" and self._auto is None \
            and (k in self.carte_girate() or bool(self._regola_giro(k)))

    def clic(self, k, i):
        """Clic senza trascinare: sul tallone pesca (o ricicla il pozzo)."""
        if self._in_attesa:
            return                          # mosse automatiche in arrivo
        if self._auto is not None and not self._in_pausa:
            return                          # mentre il gioco automatico gioca il tavolo non si tocca
        if k is None:
            return
        tipo = next((z["tipo"] for z in self.zone if z["nome"] == k[0]), "")
        if tipo != "pila_coperta":
            return
        giro = self._regola_giro(k)
        if giro and self._auto is None:
            self._esegui_giro(giro)
            return
        pesca = self._pesca_scoperta(k)
        if pesca:                   # secondo clic sulla carta già scoperta: va nel pozzo
            self._volo_prossimo = True
            self._esegui(pesca[0])
            return
        if self._destinazioni_tallone(k) > 1:
            self._girata = (k, id(self.gioco), len(self._storia))
            self._aggiorna(tr("Carta del tallone scoperta: trascinala sulla pila che vuoi."))
            return
        a_pulsante = {r["nome"].replace("-", "_") for r in self.regole_tavolo}
        # se le scelte sono due, il clic fa quella che non ha un pulsante sul tavolo
        for m in sorted(self.mosse, key=lambda m: m.descrizione() in a_pulsante):
            if k in m.cambi:
                self._volo_prossimo = True      # le carte pescate volano dove vanno
                self._esegui(m)
                return
        if self._deterministico and self.mosse:
            # dal tallone ora non si pesca ma altre mosse ci sono (Orologio: prima le
            # carte pescate eliminano le ore): le dice la prima mossa permessa
            self._vietata(tr("prima di pescare fai le mosse che restano: le carte evidenziate (trascina la carta "
                             "pescata sulla carta che elimina)."))
            self._evidenzia_mossa(self.mosse[0])
            return
        self._vietata_o_esito([m for m in self._cambiano_esito if k in m.cambi],
                              tr("adesso non si può pescare dal tallone."))
