from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SENZA = ('2', '3', '4', '5', '6')  # valori tolti dal mazzo

GIOCO_INFO = {
    "nome": "D_Knockout_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n"
        "- Ordine dei valori: contano solo i semi.\n"
        "- Opzioni: Ridistribuzioni (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 3 posti in fila, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 29 carte coperte.\n"
        "- Altre zone: carte messe da parte e fiori eliminati, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della fila.\n"
        "- Eliminazioni: ogni carta di fiori.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito dal tallone.\n"
        "- Uso del tallone: quando nella fila non ci sono fiori, le tre carte si mettono da parte e se ne danno altre tre: cinque gruppi per giro.\n"
        "- Giri del tallone: tre: a fine giro si mescolano tutte le carte tranne i fiori eliminati.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: gli 8 fiori sono tutti eliminati.\n"
        "- Sconfitta: il terzo giro è finito e manca qualche fiore.\n"
        "- Risultato: fiori non eliminati (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 99, "default": 2},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Fiori non eliminati", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "riga",
                "tipo": "griglia",
                "etichetta": "Fila",
                "n": 3
            },
            {
                "nome": "da_parte",
                "tipo": "pila",
                "etichetta": "Carte messe da parte"
            },
            {
                "nome": "eliminati",
                "tipo": "scarti",
                "etichetta": "Fiori eliminati"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Knockout_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class KnockoutWiz:
    """Logica di una singola partita a D_Knockout_wiz."""

    def __init__(self, semi, valori, mazzo_fisso=None):
        valori = [v for v in valori if v not in SENZA]  # mazzo ridotto
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.riga: list = [[] for _ in range(3)]  # 3 pile
        self.da_parte: list = []  # pila singola
        self.eliminati: list = []  # pila singola (carte uscite dal gioco)
        self._usi_metti_da_parte = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._usi_rimescola = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riga: per_pila (1)
        for _i in range(len(self.riga)):
            self.riga[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # tallone: resto, coperte: tutte
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "d_knockout_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "riga": [list(c) for c in getattr(self, "riga", [])],
                        "da_parte": list(getattr(self, "da_parte", [])),
                        "eliminati": list(getattr(self, "eliminati", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA elimina_fiore        ogni_pila(zona)(riga) -> fuori_gioco(eliminati)  SE sempre  EFF obbligatoria
    # MOSSA riempi               cima(zona)(tallone) -> ogni_pila(zona)(riga)  SE zona_vuota  EFF obbligatoria
    # MOSSA metti_da_parte       tutta(zona)(riga) -> cima(zona)(da_parte)  SE sempre  EFF nessuno
    # MOSSA rimescola            tutta(zona)(da_parte,riga,tallone) -> cima(zona)(tallone)  SE nessuna_altra_mossa  EFF mescola
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se risultato_zero()
    # SCONFITTA    se nessuna_mossa()

    def _rango(self, carta) -> int:
        # Rango numerico: posizione del valore nel mazzo (Asso = 1, Re = len(VALORI)).
        if carta is None: return 0
        ranghi = self.__dict__.get('_ranghi')
        if ranghi is None:  # tabella calcolata una volta sola: è chiamata molto spesso
            ranghi = self._ranghi = {v: i + 1 for i, v in enumerate(self.VALORI)}
        return ranghi.get(carta[0], 0)

    def _colore_alterno_e_scende(self, da, a) -> bool:
        # Colori alterni (cuori e quadri rossi) e rango che scende di 1.
        if da is None or a is None: return False
        rossi = {'c', 'q'}
        return (da[1] in rossi) != (a[1] in rossi) and self._rango(da) == self._rango(a) - 1

    def _mosse_elimina_fiore(self, stato) -> list:
        """Mosse legali: elimina_fiore - ogni_pila(zona)(riga) -> fuori_gioco(eliminati) se sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.eliminati)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if True:
                    mosse.append(('elimina_fiore', _i_da, _k, _i_a))
        return mosse

    def _applica_elimina_fiore(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.eliminati.extend(_carte)
        return stato

    def _ammesse_elimina_fiore(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self.riga[_m[1]][-_m[2]][1] in 'f']

    def _mosse_riempi(self, stato) -> list:
        """Mosse legali: riempi - cima(zona)(tallone) -> ogni_pila(zona)(riga) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga[_i_a].extend(_carte)
        return stato

    def _mosse_metti_da_parte(self, stato) -> list:
        """Mosse legali: metti_da_parte - tutte le carte di riga -> cima(zona)(da_parte)"""
        _carte = [_c for _p in self.riga for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.da_parte)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if True:
                mosse.append(('metti_da_parte', None, len(_carte), _i_a))
        return mosse

    def _applica_metti_da_parte(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.riga:
            _carte += _p
            _p.clear()
        self.da_parte.extend(_carte)
        return stato

    def _ammesse_metti_da_parte(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._usi_metti_da_parte < 4:
            return []
        return mosse

    def _mosse_rimescola(self, stato) -> list:
        """Mosse legali: rimescola - tutte le carte di da_parte, riga, tallone -> cima(zona)(tallone)"""
        _carte = list(self.da_parte) + [_c for _p in self.riga for _c in _p] + list(self.tallone)
        if not _carte:
            return []
        _pila_da = self.da_parte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if True:
                mosse.append(('rimescola', None, len(_carte), _i_a))
        return mosse

    def _applica_rimescola(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        _carte += self.da_parte
        self.da_parte.clear()
        for _p in self.riga:
            _carte += _p
            _p.clear()
        _carte += self.tallone
        self.tallone.clear()
        self._rng.shuffle(_carte)
        self.tallone.extend(_carte)
        return stato

    def _ammesse_rimescola(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._usi_rimescola < 2:
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._ammesse_elimina_fiore(self._mosse_elimina_fiore(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_metti_da_parte(self._mosse_metti_da_parte(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_rimescola(self._mosse_rimescola(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'elimina_fiore':
            stato = self._applica_elimina_fiore(stato, mossa)
        elif tipo == 'riempi':
            stato = self._applica_riempi(stato, mossa)
        elif tipo == 'metti_da_parte':
            stato = self._applica_metti_da_parte(stato, mossa)
            self._usi_metti_da_parte += 1
        elif tipo == 'rimescola':
            stato = self._applica_rimescola(stato, mossa)
            self._usi_rimescola += 1
            self._usi_metti_da_parte = 0
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'riga': [list(_p) for _p in self.riga],
            'da_parte': list(self.da_parte),
            'eliminati': list(self.eliminati),
            '_usi_metti_da_parte': self._usi_metti_da_parte,
            '_usi_rimescola': self._usi_rimescola,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.riga = [list(_p) for _p in salvato['riga']]
        self.da_parte = list(salvato['da_parte'])
        self.eliminati = list(salvato['eliminati'])
        self._usi_metti_da_parte = salvato['_usi_metti_da_parte']
        self._usi_rimescola = salvato['_usi_rimescola']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.riga)), tuple(self.da_parte), tuple(self.eliminati),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.eliminati))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste - 24."""
        return max(0, self._carte_rimaste() - 24)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if self._risultato() == 0:  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta: la prima mossa, in ordine di priorità, che porta a una
            # posizione mai vista. Così la partita non gira a vuoto: un giro del
            # tallone senza progressi riporta a una posizione già vista e finisce.
            scelta = None
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    viste.add(chiave)
                    scelta = mossa
                    break
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
            emit(str(scelta))

        # Esito: anche con STOP la partita vale per il suo risultato,
        # ma non risulta mai vinta se non è finita.
        rimaste = self._risultato()
        if interrotta and rimaste == 0:
            rimaste = 1  # fermata prima della fine: non è una vittoria
        emit('VITTORIA!' if rimaste == 0 else f'Perso: risultato {rimaste}')
        return GameResult(rimaste == 0, rimaste)


# ---------------------------------------------------------------------------
# Interfaccia GUI - firma STANDARD
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
    params,
    callback_partita=None, callback_stat=None,
    callback_progresso=None, callback_distribuzione=None,
    callback_mazzo_vinto=None, callback_fine=None,
    stop_flag=None,
):
    valori = VALORI52
    valori = [v for v in valori if v not in SENZA]
    engine = GameEngine(game_class=KnockoutWiz, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """Builder layout per D_Knockout_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 17, 29, 284, 320
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.04), max(_sc, 0.34)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((17 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((29 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(41 * _sc), int(106 * _sc)
    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0
    _tallone_nc, _tallone_dr = 5, 0   # una sola fila
    tallone_raw = data.get("tallone", [])
    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []
    _tallone_top = _tallone_lst[-1] if _tallone_lst else None
    nodi.append({
        "carta":      "##" if _tallone_lst else None,
        "x":          _tallone_x0,
        "y":          _tallone_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _tallone_top is None,
        "depth":      len(_tallone_lst),
        "carte":      len(_tallone_lst),   # numero di carte (opzione del tavolo)
    })

    # ── riga (griglia) ──
    _riga_x0 = margin_x + int((86 - BB_X) * _sx)
    _riga_y0 = margin_y + int((154 - BB_Y) * _sy)
    _riga_w, _riga_h = int(148 * _sc), int(106 * _sc)
    _riga_dx, _riga_dy = max(_riga_w // 3, CARD_W + 4), 0
    _riga_nc, _riga_dr = 3, 0   # una sola fila
    riga_raw = data.get("riga", [])
    _riga_lst = riga_raw if isinstance(riga_raw, list) else []
    for _ci in range(3):
        _col = _riga_lst[_ci] if _ci < len(_riga_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riga_x0 + (_ci % _riga_nc) * _riga_dx,
            "y":          _riga_y0 + (_ci // _riga_nc) * _riga_dr + _ci * _riga_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── da_parte (pila) ──
    _da_parte_x0 = margin_x + int((17 - BB_X) * _sx)
    _da_parte_y0 = margin_y + int((243 - BB_Y) * _sy)
    _da_parte_w, _da_parte_h = int(41 * _sc), int(106 * _sc)
    _da_parte_dx, _da_parte_dy = max(_da_parte_w // 5, CARD_W + 4), 0
    _da_parte_nc, _da_parte_dr = 5, 0   # una sola fila
    da_parte_raw = data.get("da_parte", [])
    _da_parte_lst = da_parte_raw if isinstance(da_parte_raw, list) else []
    _da_parte_top = _da_parte_lst[-1] if _da_parte_lst else None
    nodi.append({
        "carta":      _da_parte_top,
        "x":          _da_parte_x0,
        "y":          _da_parte_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _da_parte_top is None,
        "depth":      len(_da_parte_lst),
        "carte":      len(_da_parte_lst),   # numero di carte (opzione del tavolo)
    })

    # ── eliminati (scarti) ──
    _eliminati_x0 = margin_x + int((260 - BB_X) * _sx)
    _eliminati_y0 = margin_y + int((29 - BB_Y) * _sy)
    _eliminati_w, _eliminati_h = int(41 * _sc), int(106 * _sc)
    _eliminati_dx, _eliminati_dy = max(_eliminati_w // 5, CARD_W + 4), 0
    _eliminati_nc, _eliminati_dr = 5, 0   # una sola fila
    eliminati_raw = data.get("eliminati", [])
    _eliminati_lst = eliminati_raw if isinstance(eliminati_raw, list) else []
    _eliminati_top = _eliminati_lst[-1] if _eliminati_lst else None
    nodi.append({
        "carta":      _eliminati_top,
        "x":          _eliminati_x0,
        "y":          _eliminati_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _eliminati_top is None,
        "depth":      len(_eliminati_lst),
        "carte":      len(_eliminati_lst),   # numero di carte (opzione del tavolo)
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La richiesta colloca Knockout nella sezione «Variants», ma la pagina lo descrive sotto «Rules», come altro nome di Hope Deferred. Si è analizzato Knockout/Hope Deferred, non le varianti Abandon Hope e Herz zu Herz né l'originale Hope.", "Il rimpiazzo di un fiore eliminato è immediato e vale anche per i fiori usciti come rimpiazzo.", "Le 3 carte rimaste in fila vengono messe da parte prima del gruppo successivo e tornano nel mazzo al rimescolamento di fine giro. La pagina non dice dove vadano.", "Ogni giro, compreso il terzo, ha 5 gruppi di 3 carte. Per l'originale Hope la pagina dice solo che nel terzo passaggio si distribuiscono gruppi di tre, senza ripetere il numero.", "Al rimescolamento si riuniscono il resto del tallone, le carte messe da parte e quelle scoperte; restano fuori solo i fiori eliminati."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: contano solo i semi.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 3 posti in fila, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 29 carte coperte.\n- Altre zone: carte messe da parte e fiori eliminati, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: ogni carta di fiori.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: quando nella fila non ci sono fiori, le tre carte si mettono da parte e se ne danno altre tre: cinque gruppi per giro.\n- Giri del tallone: tre: a fine giro si mescolano tutte le carte tranne i fiori eliminati.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: gli 8 fiori sono tutti eliminati.\n- Sconfitta: il terzo giro è finito e manca qualche fiore.\n- Risultato: fiori non eliminati (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: contano solo i semi.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 3 posti in fila, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 29 carte coperte.\n- Altre zone: carte messe da parte e fiori eliminati, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: ogni carta di fiori.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: quando nella fila non ci sono fiori, le tre carte si mettono da parte e se ne danno altre tre: cinque gruppi per giro.\n- Giri del tallone: tre: a fine giro si mescolano tutte le carte tranne i fiori eliminati.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: gli 8 fiori sono tutti eliminati.\n- Sconfitta: il terzo giro è finito e manca qualche fiore.\n- Risultato: fiori non eliminati (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Hope_Deferred", "regole_non_esprimibili": [], "titolo": "Knockout (Hope Deferred)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il rimpiazzo di un fiore eliminato è immediato e vale anche per i fiori usciti come rimpiazzo.", "modifiche": [["m", "riempi", {"effetto": "nessuno"}]], "frasi": [["Il rimpiazzo di un fiore eliminato è immediato e vale anche per i fiori usciti come rimpiazzo.", "Risposta «No»: il rimpiazzo del fiore eliminato è facoltativo."]]}], "note": ["Al rimescolamento si riuniscono il resto del tallone, le carte messe da parte e quelle scoperte; restano fuori solo i fiori eliminati.", "La richiesta colloca Knockout nella sezione «Variants», ma la pagina lo descrive sotto «Rules», come altro nome di Hope Deferred. Si è analizzato Knockout/Hope Deferred, non le varianti Abandon Hope e Herz zu Herz né l'originale Hope."]}, "builder_originale": null, "designer": [{"h": 106, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 41, "x": 17, "y": 29}, {"h": 106, "label": "Fila", "nome": "riga", "props": {"n": 3, "tipo_zona": "griglia"}, "tipo": "riga", "w": 148, "x": 86, "y": 154}, {"h": 106, "label": "Carte messe da parte", "nome": "da_parte", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 41, "x": 17, "y": 243}, {"h": 106, "label": "Fiori eliminati", "nome": "eliminati", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 41, "x": 260, "y": 29}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riga"}, {"carte": 29, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Fiori non eliminati", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: contano solo i semi.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 3 posti in fila, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 29 carte coperte.\n- Altre zone: carte messe da parte e fiori eliminati, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: ogni carta di fiori.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: quando nella fila non ci sono fiori, le tre carte si mettono da parte e se ne danno altre tre: cinque gruppi per giro.\n- Giri del tallone: tre: a fine giro si mescolano tutte le carte tranne i fiori eliminati.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: gli 8 fiori sono tutti eliminati.\n- Sconfitta: il terzo giro è finito e manca qualche fiore.\n- Risultato: fiori non eliminati (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Knockout_wiz", "risultato": "carte_rimaste - 24", "semi": "cqfp", "senza": "2,3,4,5,6", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "eliminati", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga", "effetto": "obbligatoria", "nome": "elimina_fiore", "op": "", "param": "| semi:f"}, {"a": "ogni_pila(zona)", "a_zona": "riga", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "da_parte", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "riga", "effetto": "nessuno", "nome": "metti_da_parte", "op": "", "param": "| volte:4"}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "da_parte,riga,tallone", "effetto": "mescola", "nome": "rimescola", "op": "", "param": "| volte:2, azzera:metti_da_parte"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Fila", "n": 3, "nome": "riga", "tipo": "griglia"}, {"etichetta": "Carte messe da parte", "nome": "da_parte", "tipo": "pila"}, {"etichetta": "Fiori eliminati", "nome": "eliminati", "tipo": "scarti"}]}
