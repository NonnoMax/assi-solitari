from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Block_10_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 9 posti in quadrato 3×3, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 43 carte coperte.\n"
        "- Altre zone: carte eliminate, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle sul tavolo.\n"
        "- Eliminazioni: due carte che insieme fanno 10; due Fanti, due Donne o due Re.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito dal tallone.\n"
        "- Uso del tallone: serve solo a riempire i posti vuoti.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: i quattro 10 non si possono eliminare e restano sul tavolo.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: sono eliminate tutte le carte tranne i quattro 10.\n"
        "- Sconfitta: sul tavolo non c'è più niente da eliminare.\n"
        "- Risultato: carte rimaste oltre ai quattro 10 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: si elimina la prima coppia trovata, perché l'ordine non cambia l'esito.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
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
                "nome": "tavolo",
                "tipo": "griglia",
                "etichetta": "Tavolo",
                "n": 9
            },
            {
                "nome": "eliminate",
                "tipo": "scarti",
                "etichetta": "Carte eliminate"
            },
            {
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte rimaste",
                "conta": "carte_rimaste"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Block_10_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class Block10Wiz:
    """Logica di una singola partita a D_Block_10_wiz."""

    def __init__(self, semi, valori, mazzo_fisso=None):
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
        self.tavolo: list = [[] for _ in range(9)]  # 9 pile
        self.eliminate: list = []  # pila singola (carte uscite dal gioco)
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # tavolo: per_pila (1)
        for _i in range(len(self.tavolo)):
            self.tavolo[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "d_block_10_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "tavolo": [list(c) for c in getattr(self, "tavolo", [])],
                        "eliminate": list(getattr(self, "eliminate", [])),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi               cima(zona)(tallone) -> ogni_pila(zona)(tavolo)  SE zona_vuota  EFF obbligatoria
    # MOSSA somma_dieci          coppia(zona)(tavolo) -> fuori_gioco(eliminate)  SE somma_target  PAR 10  EFF nessuno
    # MOSSA coppia_fanti         coppia(zona)(tavolo) -> fuori_gioco(eliminate)  SE valori_elenco  PAR J,J  EFF nessuno
    # MOSSA coppia_donne         coppia(zona)(tavolo) -> fuori_gioco(eliminate)  SE valori_elenco  PAR Q,Q  EFF nessuno
    # MOSSA coppia_re            coppia(zona)(tavolo) -> fuori_gioco(eliminate)  SE valori_elenco  PAR K,K  EFF nessuno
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

    def _mosse_riempi(self, stato) -> list:
        """Mosse legali: riempi - cima(zona)(tallone) -> ogni_pila(zona)(tavolo) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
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
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _mosse_somma_dieci(self, stato) -> list:
        """Mosse legali: somma_dieci - coppia(tavolo) fuori dal gioco se somma_target"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.tavolo):
            if _p:
                _libere.append((('tavolo', _i, -1), _p[-1]))
        _libere = [_x for _x in _libere if self._rango(_x[1]) < 10]
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if sum(self._rango(_c) for _c in _g) == 10:
                        mosse.append(('somma_dieci', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_somma_dieci(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.eliminate.append(_pila.pop(_pos))
        return stato

    def _mosse_coppia_fanti(self, stato) -> list:
        """Mosse legali: coppia_fanti - coppia(tavolo) fuori dal gioco se valori_elenco"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.tavolo):
            if _p:
                _libere.append((('tavolo', _i, -1), _p[-1]))
        _libere = [_x for _x in _libere if _x[1][0] in ('J',)]
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if sorted(_c[0] for _c in _g) == ['J', 'J']:
                        mosse.append(('coppia_fanti', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_fanti(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.eliminate.append(_pila.pop(_pos))
        return stato

    def _mosse_coppia_donne(self, stato) -> list:
        """Mosse legali: coppia_donne - coppia(tavolo) fuori dal gioco se valori_elenco"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.tavolo):
            if _p:
                _libere.append((('tavolo', _i, -1), _p[-1]))
        _libere = [_x for _x in _libere if _x[1][0] in ('Q',)]
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if sorted(_c[0] for _c in _g) == ['Q', 'Q']:
                        mosse.append(('coppia_donne', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_donne(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.eliminate.append(_pila.pop(_pos))
        return stato

    def _mosse_coppia_re(self, stato) -> list:
        """Mosse legali: coppia_re - coppia(tavolo) fuori dal gioco se valori_elenco"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.tavolo):
            if _p:
                _libere.append((('tavolo', _i, -1), _p[-1]))
        _libere = [_x for _x in _libere if _x[1][0] in ('K',)]
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if sorted(_c[0] for _c in _g) == ['K', 'K']:
                        mosse.append(('coppia_re', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_re(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.eliminate.append(_pila.pop(_pos))
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_somma_dieci(stato)
        mosse += self._mosse_coppia_fanti(stato)
        mosse += self._mosse_coppia_donne(stato)
        mosse += self._mosse_coppia_re(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi':
            stato = self._applica_riempi(stato, mossa)
        elif tipo == 'somma_dieci':
            stato = self._applica_somma_dieci(stato, mossa)
        elif tipo == 'coppia_fanti':
            stato = self._applica_coppia_fanti(stato, mossa)
        elif tipo == 'coppia_donne':
            stato = self._applica_coppia_donne(stato, mossa)
        elif tipo == 'coppia_re':
            stato = self._applica_coppia_re(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'tavolo': [list(_p) for _p in self.tavolo],
            'eliminate': list(self.eliminate),
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.tavolo = [list(_p) for _p in salvato['tavolo']]
        self.eliminate = list(salvato['eliminate'])
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.tavolo)), tuple(self.eliminate), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.eliminate))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste - 4."""
        return max(0, self._carte_rimaste() - 4)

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
    engine = GameEngine(game_class=Block10Wiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Block_10_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 292, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.22), max(_sc, 0.68)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(41 * _sc), int(81 * _sc)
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

    # ── tavolo (griglia) ──
    _tavolo_x0 = margin_x + int((71 - BB_X) * _sx)
    _tavolo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tavolo_w, _tavolo_h = int(177 * _sc), int(356 * _sc)
    _tavolo_nc = 3   # pile per riga
    _tavolo_dx, _tavolo_dy = max(_tavolo_w // _tavolo_nc, CARD_W + 4), 0
    _tavolo_dr = max(_tavolo_h // 3, CARD_H + 4)   # passo tra le righe
    tavolo_raw = data.get("tavolo", [])
    _tavolo_lst = tavolo_raw if isinstance(tavolo_raw, list) else []
    for _ci in range(9):
        _col = _tavolo_lst[_ci] if _ci < len(_tavolo_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _tavolo_x0 + (_ci % _tavolo_nc) * _tavolo_dx,
            "y":          _tavolo_y0 + (_ci // _tavolo_nc) * _tavolo_dr + _ci * _tavolo_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── eliminate (scarti) ──
    _eliminate_x0 = margin_x + int((263 - BB_X) * _sx)
    _eliminate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _eliminate_w, _eliminate_h = int(41 * _sc), int(81 * _sc)
    _eliminate_dx, _eliminate_dy = max(_eliminate_w // 5, CARD_W + 4), 0
    _eliminate_nc, _eliminate_dr = 5, 0   # una sola fila
    eliminate_raw = data.get("eliminate", [])
    _eliminate_lst = eliminate_raw if isinstance(eliminate_raw, list) else []
    _eliminate_top = _eliminate_lst[-1] if _eliminate_lst else None
    nodi.append({
        "carta":      _eliminate_top,
        "x":          _eliminate_x0,
        "y":          _eliminate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _eliminate_top is None,
        "depth":      len(_eliminate_lst),
        "carte":      len(_eliminate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((118 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(41 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = data.get("rimaste_detto") or (rimaste_raw if isinstance(rimaste_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte rimaste",
        "valore":     _rimaste_v,
        "x":          _rimaste_x0,
        "y":          _rimaste_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina di Wikipedia (Elevens, variante Block 10) nomina solo il gioco: si sono adottate le regole tradizionali di Block Ten, come in PySolFC (https://pysolfc.sourceforge.io/doc/rules/blockten.html).", "Il risultato sottrae alle carte non eliminate i quattro 10, che non si possono togliere.", "L'ordine in cui si eliminano le coppie non cambia il risultato (le carte dello stesso valore sono intercambiabili): il gioco è senza scelte e si elimina la prima coppia trovata."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 43 carte coperte.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: due carte che insieme fanno 10; due Fanti, due Donne o due Re.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: serve solo a riempire i posti vuoti.\n- Giri del tallone: non applicabile.\n- Regole particolari: i quattro 10 non si possono eliminare e restano sul tavolo.\n\n4. Condizione di vittoria\n- Vittoria: sono eliminate tutte le carte tranne i quattro 10.\n- Sconfitta: sul tavolo non c'è più niente da eliminare.\n- Risultato: carte rimaste oltre ai quattro 10 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima coppia trovata, perché l'ordine non cambia l'esito.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 43 carte coperte.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: due carte che insieme fanno 10; due Fanti, due Donne o due Re.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: serve solo a riempire i posti vuoti.\n- Giri del tallone: non applicabile.\n- Regole particolari: i quattro 10 non si possono eliminare e restano sul tavolo.\n\n4. Condizione di vittoria\n- Vittoria: sono eliminate tutte le carte tranne i quattro 10.\n- Sconfitta: sul tavolo non c'è più niente da eliminare.\n- Risultato: carte rimaste oltre ai quattro 10 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima coppia trovata, perché l'ordine non cambia l'esito.\n- Regole non applicate: non applicabile.", "fonte": "https://pysolfc.sourceforge.io/doc/rules/blockten.html", "regole_non_esprimibili": [], "titolo": "Block 10", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["L'ordine in cui si eliminano le coppie non cambia il risultato (le carte dello stesso valore sono intercambiabili): il gioco è senza scelte e si elimina la prima coppia trovata.", "La pagina di Wikipedia (Elevens, variante Block 10) nomina solo il gioco: si sono adottate le regole tradizionali di Block Ten, come in PySolFC (https://pysolfc.sourceforge.io/doc/rules/blockten.html)."]}, "builder_originale": null, "designer": [{"h": 81, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 41, "x": 12, "y": 12}, {"h": 356, "label": "Tavolo", "nome": "tavolo", "props": {"n": 9, "n_cols": 3, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 177, "x": 71, "y": 12}, {"h": 81, "label": "Carte eliminate", "nome": "eliminate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 41, "x": 263, "y": 12}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 41, "x": 12, "y": 118}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tavolo"}, {"carte": 43, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 43 carte coperte.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: due carte che insieme fanno 10; due Fanti, due Donne o due Re.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: serve solo a riempire i posti vuoti.\n- Giri del tallone: non applicabile.\n- Regole particolari: i quattro 10 non si possono eliminare e restano sul tavolo.\n\n4. Condizione di vittoria\n- Vittoria: sono eliminate tutte le carte tranne i quattro 10.\n- Sconfitta: sul tavolo non c'è più niente da eliminare.\n- Risultato: carte rimaste oltre ai quattro 10 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima coppia trovata, perché l'ordine non cambia l'esito.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Block_10_wiz", "risultato": "carte_rimaste - 4", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi", "op": "", "param": ""}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "somma_target", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "somma_dieci", "op": "", "param": "10"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "coppia_fanti", "op": "", "param": "J,J"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "coppia_donne", "op": "", "param": "Q,Q"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "coppia_re", "op": "", "param": "K,K"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Tavolo", "n": 9, "nome": "tavolo", "tipo": "griglia"}, {"etichetta": "Carte eliminate", "nome": "eliminate", "tipo": "scarti"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
