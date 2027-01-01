from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SENZA = ('2', '3', '4', '5', '6')  # valori tolti dal mazzo

GIOCO_INFO = {
    "nome": "D_Herz_zu_Herz_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n"
        "- Ordine dei valori: contano solo i semi.\n"
        "- Opzioni: Ridistribuzioni (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 3 posti in fila, vuoti.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 32 carte coperte.\n"
        "- Altre zone: pila dei cuori, vuota.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle scoperte nella fila.\n"
        "- Eliminazioni: ogni carta di cuori, che va nella sua pila.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si danno tre carte alla volta sulla fila, cinque volte per giro.\n"
        "- Giri del tallone: tre: alla fine del primo e del secondo giro si mescolano tutte le carte tranne i cuori già tolti.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: gli 8 cuori sono tutti nella loro pila.\n"
        "- Sconfitta: il terzo giro è finito e manca qualche cuore.\n"
        "- Risultato: cuori non trovati (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie; le altre carte restano nella fila e le nuove si posano sopra.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 99, "default": 2},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Cuori rimasti", "Frequenza")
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
                "nome": "cuori",
                "tipo": "scarti",
                "etichetta": "Cuori"
            },
            {
                "nome": "fila",
                "tipo": "griglia",
                "etichetta": "Fila",
                "n": 3
            },
            {
                "nome": "contatore_2",
                "tipo": "contatore",
                "etichetta": "Rimescolamenti",
                "conta": "mosse(rimescola)"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Herz_zu_Herz_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class HerzZuHerzWiz:
    """Logica di una singola partita a D_Herz_zu_Herz_wiz."""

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
        self.cuori: list = []  # pila singola (carte uscite dal gioco)
        self.fila: list = [[] for _ in range(3)]  # 3 pile
        self.contatore_2: int = 0  # contatore
        self._usi_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._usi_rimescola = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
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
                    "type": "d_herz_zu_herz_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "cuori": list(getattr(self, "cuori", [])),
                        "fila": [list(c) for c in getattr(self, "fila", [])],
                        "contatore_2": getattr(self, "contatore_2", 0),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA togli_cuore          ogni_carta(zona)(fila) -> cima(zona)(cuori)  SE sempre  EFF obbligatoria
    # MOSSA pesca                cima(zona)(tallone) -> ogni_pila(zona)(fila)  SE a_turno  EFF nessuno
    # MOSSA rimescola            tutta(zona)(fila,tallone) -> cima(zona)(tallone)  SE nessuna_altra_mossa  EFF mescola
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

    def _mosse_togli_cuore(self, stato) -> list:
        """Mosse legali: togli_cuore - ogni_carta(zona)(fila) -> cima(zona)(cuori)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.fila)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.cuori)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('togli_cuore', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_togli_cuore(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.fila[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.cuori.extend(_carte)
        return stato

    def _ammesse_togli_cuore(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self.fila[_m[1][0]][_m[1][1]][1] in 'c']

    def _mosse_pesca(self, stato) -> list:
        """Mosse legali: pesca - cima(zona)(tallone) -> ogni_pila(zona)(fila) se a_turno"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if len(_pila_a) == min(map(len, self.fila)) and all(len(_p) > len(_pila_a) for _p in self.fila[:_i_a]):
                    mosse.append(('pesca', _i_da, _k, _i_a))
        return mosse

    def _applica_pesca(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila[_i_a].extend(_carte)
        return stato

    def _ammesse_pesca(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._usi_pesca < 15:
            return []
        return mosse

    def _mosse_rimescola(self, stato) -> list:
        """Mosse legali: rimescola - tutte le carte di fila, tallone -> cima(zona)(tallone)"""
        _carte = [_c for _p in self.fila for _c in _p] + list(self.tallone)
        if not _carte:
            return []
        _pila_da = _carte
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
        for _p in self.fila:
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

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return mossa[0] in ('rimescola',)

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._ammesse_togli_cuore(self._mosse_togli_cuore(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_pesca(self._mosse_pesca(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_rimescola(self._mosse_rimescola(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'togli_cuore':
            stato = self._applica_togli_cuore(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
            self._usi_pesca += 1
        elif tipo == 'rimescola':
            stato = self._applica_rimescola(stato, mossa)
            self._usi_rimescola += 1
            self._usi_pesca = 0
            self.contatore_2 += 1  # contatore mosse(rimescola)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'cuori': list(self.cuori),
            'fila': [list(_p) for _p in self.fila],
            'contatore_2': self.contatore_2,
            '_usi_pesca': self._usi_pesca,
            '_usi_rimescola': self._usi_rimescola,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.cuori = list(salvato['cuori'])
        self.fila = [list(_p) for _p in salvato['fila']]
        self.contatore_2 = salvato['contatore_2']
        self._usi_pesca = salvato['_usi_pesca']
        self._usi_rimescola = salvato['_usi_rimescola']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.cuori), tuple(map(tuple, self.fila)), self.contatore_2,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.cuori))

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
    engine = GameEngine(game_class=HerzZuHerzWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Herz_zu_Herz_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 26, 29, 266, 303
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.84), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((26 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((29 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(44 * _sc), int(106 * _sc)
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

    # ── cuori (scarti) ──
    _cuori_x0 = margin_x + int((248 - BB_X) * _sx)
    _cuori_y0 = margin_y + int((29 - BB_Y) * _sy)
    _cuori_w, _cuori_h = int(44 * _sc), int(106 * _sc)
    _cuori_dx, _cuori_dy = max(_cuori_w // 5, CARD_W + 4), 0
    _cuori_nc, _cuori_dr = 5, 0   # una sola fila
    cuori_raw = data.get("cuori", [])
    _cuori_lst = cuori_raw if isinstance(cuori_raw, list) else []
    _cuori_top = _cuori_lst[-1] if _cuori_lst else None
    nodi.append({
        "carta":      _cuori_top,
        "x":          _cuori_x0,
        "y":          _cuori_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _cuori_top is None,
        "depth":      len(_cuori_lst),
        "carte":      len(_cuori_lst),   # numero di carte (opzione del tavolo)
    })

    # ── fila (griglia) ──
    _fila_x0 = margin_x + int((71 - BB_X) * _sx)
    _fila_y0 = margin_y + int((172 - BB_Y) * _sy)
    _fila_w, _fila_h = int(177 * _sc), int(160 * _sc)
    _fila_dx, _fila_dy = max(_fila_w // 3, CARD_W + 4), 0
    _fila_nc, _fila_dr = 3, 0   # una sola fila
    fila_raw = data.get("fila", [])
    _fila_lst = fila_raw if isinstance(fila_raw, list) else []
    for _ci in range(3):
        _col = _fila_lst[_ci] if _ci < len(_fila_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fila_x0 + (_ci % _fila_nc) * _fila_dx,
            "y":          _fila_y0 + (_ci // _fila_nc) * _fila_dr + _ci * _fila_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── contatore_2 (contatore) ──
    _contatore_2_x0 = margin_x + int((112 - BB_X) * _sx)
    _contatore_2_y0 = margin_y + int((32 - BB_Y) * _sy)
    _contatore_2_w, _contatore_2_h = int(96 * _sc), int(48 * _sc)
    _contatore_2_dx, _contatore_2_dy = max(_contatore_2_w // 5, CARD_W + 4), 0
    _contatore_2_nc, _contatore_2_dr = 5, 0   # una sola fila
    contatore_2_raw = data.get("contatore_2", [])
    _contatore_2_v = data.get("contatore_2_detto") or (contatore_2_raw if isinstance(contatore_2_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Rimescolamenti",
        "valore":     _contatore_2_v,
        "x":          _contatore_2_x0,
        "y":          _contatore_2_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["«Repeated four times» è inteso come quattro ripetizioni dopo la prima pescata, quindi cinque pescate di tre carte per giro, come nel secondo giro e nella versione originale (Hope).", "Il terzo giro ha anch'esso cinque pescate: la pagina dice solo che si rimescola, si pescano tre carte e si tolgono i cuori.", "Le carte che non sono di cuori restano scoperte nella fila, e le pescate successive vi si posano sopra, fino al rimescolamento: la pagina non dice dove vanno.", "I posti lasciati liberi dai cuori non si riempiono subito: il riempimento è descritto per Hope Deferred, non per Herz zu Herz.", "I cuori si mettono da parte in qualsiasi ordine di valore."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: contano solo i semi.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 3 posti in fila, vuoti.\n- Carte coperte: nessuna.\n- Tallone: 32 carte coperte.\n- Altre zone: pila dei cuori, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle scoperte nella fila.\n- Eliminazioni: ogni carta di cuori, che va nella sua pila.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si danno tre carte alla volta sulla fila, cinque volte per giro.\n- Giri del tallone: tre: alla fine del primo e del secondo giro si mescolano tutte le carte tranne i cuori già tolti.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: gli 8 cuori sono tutti nella loro pila.\n- Sconfitta: il terzo giro è finito e manca qualche cuore.\n- Risultato: cuori non trovati (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; le altre carte restano nella fila e le nuove si posano sopra.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: contano solo i semi.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 3 posti in fila, vuoti.\n- Carte coperte: nessuna.\n- Tallone: 32 carte coperte.\n- Altre zone: pila dei cuori, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle scoperte nella fila.\n- Eliminazioni: ogni carta di cuori, che va nella sua pila.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si danno tre carte alla volta sulla fila, cinque volte per giro.\n- Giri del tallone: tre: alla fine del primo e del secondo giro si mescolano tutte le carte tranne i cuori già tolti.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: gli 8 cuori sono tutti nella loro pila.\n- Sconfitta: il terzo giro è finito e manca qualche cuore.\n- Risultato: cuori non trovati (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; le altre carte restano nella fila e le nuove si posano sopra.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Hope_Deferred", "regole_non_esprimibili": [], "titolo": "Herz zu Herz", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "I posti lasciati liberi dai cuori non si riempiono subito: il riempimento è descritto per Hope Deferred, non per Herz zu Herz.", "modifiche": [["cp", "pesca", "pesca_riempi", {"condizione": "zona_vuota", "param": "", "effetto": "obbligatoria"}]], "frasi": [["I posti lasciati liberi dai cuori non si riempiono subito: il riempimento è descritto per Hope Deferred, non per Herz zu Herz.", "Risposta «No»: i posti liberati dai cuori si riempiono subito dal tallone."]]}]}, "builder_originale": {"codice": "def build_d_herz_zu_herz_wiz(zona, width, height):\n    \"\"\"Builder layout per D_Herz_zu_Herz_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 26, 29, 266, 303\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.32), max(_sc, 0.0)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((26 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((29 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(44 * _sc), int(106 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── cuori (scarti) ──\n    _cuori_x0 = margin_x + int((248 - BB_X) * _sx)\n    _cuori_y0 = margin_y + int((29 - BB_Y) * _sy)\n    _cuori_w, _cuori_h = int(44 * _sc), int(106 * _sc)\n    _cuori_dx, _cuori_dy = max(_cuori_w // 5, CARD_W + 4), 0\n    _cuori_nc, _cuori_dr = 5, 0   # una sola fila\n    cuori_raw = data.get(\"cuori\", [])\n    _cuori_lst = cuori_raw if isinstance(cuori_raw, list) else []\n    _cuori_top = _cuori_lst[-1] if _cuori_lst else None\n    nodi.append({\n        \"carta\":      _cuori_top,\n        \"x\":          _cuori_x0,\n        \"y\":          _cuori_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _cuori_top is None,\n        \"depth\":      len(_cuori_lst),\n        \"carte\":      len(_cuori_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── fila (griglia) ──\n    _fila_x0 = margin_x + int((71 - BB_X) * _sx)\n    _fila_y0 = margin_y + int((172 - BB_Y) * _sy)\n    _fila_w, _fila_h = int(177 * _sc), int(160 * _sc)\n    _fila_dx, _fila_dy = max(_fila_w // 3, CARD_W + 4), 0\n    _fila_nc, _fila_dr = 3, 0   # una sola fila\n    fila_raw = data.get(\"fila\", [])\n    _fila_lst = fila_raw if isinstance(fila_raw, list) else []\n    for _ci in range(3):\n        _col = _fila_lst[_ci] if _ci < len(_fila_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _fila_x0 + (_ci % _fila_nc) * _fila_dx,\n            \"y\":          _fila_y0 + (_ci // _fila_nc) * _fila_dr + _ci * _fila_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    return nodi", "nome": "build_d_herz_zu_herz_wiz"}, "designer": [{"h": 106, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 44, "x": 26, "y": 29}, {"h": 106, "label": "Cuori", "nome": "cuori", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 44, "x": 248, "y": 29}, {"h": 160, "label": "Fila", "nome": "fila", "props": {"n": 3, "tipo_zona": "griglia"}, "tipo": "riga", "w": 177, "x": 71, "y": 172}, {"h": 48, "label": "Rimescolamenti", "nome": "contatore_2", "props": {"conta": "mosse(rimescola)", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 96, "x": 112, "y": 32}], "distrib": [{"carte": 32, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Cuori rimasti", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: contano solo i semi.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 3 posti in fila, vuoti.\n- Carte coperte: nessuna.\n- Tallone: 32 carte coperte.\n- Altre zone: pila dei cuori, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle scoperte nella fila.\n- Eliminazioni: ogni carta di cuori, che va nella sua pila.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si danno tre carte alla volta sulla fila, cinque volte per giro.\n- Giri del tallone: tre: alla fine del primo e del secondo giro si mescolano tutte le carte tranne i cuori già tolti.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: gli 8 cuori sono tutti nella loro pila.\n- Sconfitta: il terzo giro è finito e manca qualche cuore.\n- Risultato: cuori non trovati (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; le altre carte restano nella fila e le nuove si posano sopra.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Herz_zu_Herz_wiz", "risultato": "carte_rimaste - 24", "semi": "cqfp", "senza": "2,3,4,5,6", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "cuori", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "fila", "effetto": "obbligatoria", "nome": "togli_cuore", "op": "", "param": "| semi:c"}, {"a": "ogni_pila(zona)", "a_zona": "fila", "condizione": "a_turno", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "| volte:15"}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "fila,tallone", "effetto": "mescola", "nome": "rimescola", "op": "", "param": "| volte:2, azzera:pesca"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Cuori", "nome": "cuori", "tipo": "scarti"}, {"etichetta": "Fila", "n": 3, "nome": "fila", "tipo": "griglia"}, {"conta": "mosse(rimescola)", "etichetta": "Rimescolamenti", "nome": "contatore_2", "tipo": "contatore"}]}
