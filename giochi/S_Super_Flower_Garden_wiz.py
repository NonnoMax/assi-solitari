from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Super_Flower_Garden_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ridistribuzioni (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 18 ventagli, 17 da 3 carte e uno da una (52 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 4 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni ventaglio.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sui ventagli in discesa, di qualsiasi seme.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: in qualsiasi momento le carte dei ventagli si possono mescolare e ridistribuire in ventagli da 3, fino a «Ridistribuzioni» volte.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 99, "default": 2},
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
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "ventagli",
                "tipo": "colonne",
                "etichetta": "Ventagli",
                "n": 18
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
    "id": "analizzatore/S_Super_Flower_Garden_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SuperFlowerGardenWiz:
    """Logica di una singola partita a S_Super_Flower_Garden_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi
        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone
        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.ventagli: list = [[] for _ in range(18)]  # 18 pile
        self.rimaste: int = 0  # contatore
        self._giri_ridistribuisci = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # ventagli: per_pila (3)
        for _i in range(len(self.ventagli)):
            self.ventagli[_i].extend(_carte[_pos:_pos + 3])
            _pos += 3
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_super_flower_garden_wiz",
                    "data": {
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "ventagli": [list(c) for c in getattr(self, "ventagli", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA ventaglio_base       ogni_pila(zona)(ventagli) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA ventaglio_ventaglio  ogni_pila(zona)(ventagli) -> ogni_pila(zona)(ventagli)  SE scende  EFF nessuno
    # MOSSA ridistribuisci       tutta(zona)(ventagli) -> ogni_pila(zona)(ventagli)  SE sempre  PAR per:3  EFF ridistribuisci
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se basi_complete(basi)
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

    def _mosse_ventaglio_base(self, stato) -> list:
        """Mosse legali: ventaglio_base - ogni_pila(zona)(ventagli) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.ventagli) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('ventaglio_base', _i_da, _k, _i_a))
        return mosse

    def _applica_ventaglio_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.ventagli[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_ventaglio_ventaglio(self, stato) -> list:
        """Mosse legali: ventaglio_ventaglio - ogni_pila(zona)(ventagli) -> ogni_pila(zona)(ventagli) se scende"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.ventagli) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.ventagli))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('ventaglio_ventaglio', _i_da, _k, _i_a))
        return mosse

    def _applica_ventaglio_ventaglio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.ventagli[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.ventagli[_i_a].extend(_carte)
        return stato

    def _mosse_ridistribuisci(self, stato) -> list:
        """Mosse legali: ridistribuisci - tutte le carte di ventagli -> ogni_pila(zona)(ventagli)"""
        _carte = [_c for _p in self.ventagli for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, None)]  # una sola mossa: tutte le pile
        for _i_a, _pila_a in _destinazioni:
            _a_carta = None
            if (True) and self._giri_ridistribuisci < self.N_ROUND:
                mosse.append(('ridistribuisci', None, len(_carte), _i_a))
        return mosse

    def _applica_ridistribuisci(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.ventagli:
            _carte += _p
            _p.clear()
        self._rng.shuffle(_carte)
        for _p in self.ventagli:
            _p.clear()
        for _i, _c in enumerate(_carte):  # mazzetti da 3, dal primo
            self.ventagli[min(_i // 3, len(self.ventagli) - 1)].append(_c)
        self._giri_ridistribuisci += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_ventaglio_base(stato)
        mosse += self._mosse_ventaglio_ventaglio(stato)
        mosse += self._mosse_ridistribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'ventaglio_base':
            stato = self._applica_ventaglio_base(stato, mossa)
        elif tipo == 'ventaglio_ventaglio':
            stato = self._applica_ventaglio_ventaglio(stato, mossa)
        elif tipo == 'ridistribuisci':
            stato = self._applica_ridistribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'ventagli': [list(_p) for _p in self.ventagli],
            'rimaste': self.rimaste,
            '_giri_ridistribuisci': self._giri_ridistribuisci,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.ventagli = [list(_p) for _p in salvato['ventagli']]
        self.rimaste = salvato['rimaste']
        self._giri_ridistribuisci = salvato['_giri_ridistribuisci']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.ventagli)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (all(len(b) == len(self.VALORI) for b in self.basi.values())) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.ventagli):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and self._rango(_su) == self._rango(_sotto) - 1:
                    n += 1
        return n

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return 0

    def _valuta(self, profondita: int, viste: set, memo: dict) -> int:
        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""
        chiave = (self._chiave_posizione(), profondita)
        if chiave in memo:
            return memo[chiave]
        migliore = self._punteggio()
        if profondita > 0 and self._risultato() > 0:
            salvato = self._salva()
            for mossa in self._mosse_da_stato(None):
                if mossa[0] in ('ridistribuisci',):
                    continue  # mossa a caso: il look-ahead non la esplora
                self._applica_mossa(None, mossa)
                k = self._chiave_posizione()
                if k not in viste:
                    viste.add(k)
                    migliore = max(migliore, self._valuta(profondita - 1, viste, memo))
                    viste.discard(k)
                self._ripristina(salvato)
        memo[chiave] = migliore
        return migliore

    def _piu_vicina(self, mosse: list, valore: int, viste: set, memo: dict):
        """Tra mosse che valgono `valore`, quella che lo raggiunge in meno mosse
        (a parità la prima). Senza, un miglioramento che resta a portata qualunque
        cosa si faccia viene rimandato per sempre: vince sempre la prima mossa."""
        salvato = self._salva()
        scelta, distanza = mosse[0], None
        for mossa in mosse:
            if mossa[0] in ('ridistribuisci',):
                continue  # mossa a caso: il suo esito non si conosce prima
            self._applica_mossa(None, mossa)
            chiave = self._chiave_posizione()
            viste.add(chiave)
            d = next((d for d in range(self.LOOKAHEAD)
                      if self._valuta(d, viste, memo) >= valore), self.LOOKAHEAD)
            viste.discard(chiave)
            self._ripristina(salvato)
            if distanza is None or d < distanza:
                scelta, distanza = mossa, d
        return scelta

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP
        memo = {}  # valutazioni del look-ahead, valide per tutta la partita
        record, stallo = self._punteggio(), 0  # miglior punteggio e mosse senza migliorarlo

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if all(len(b) == len(self.VALORI) for b in self.basi.values()):  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta con look-ahead: per ogni mossa che porta a una posizione
            # mai vista, il miglior punteggio raggiungibile in LOOKAHEAD mosse.
            # A parità vince la prima nell'ordine delle regole. Se nessuna
            # mossa porta a una posizione nuova la partita è bloccata.
            # Da PESCA_DOPO mosse senza un nuovo record: se una mossa supera il
            # record ci si va per la strada più corta; se si è fermi si pesca dal
            # tallone (se si può) invece di spostare carte a vuoto.
            # Dopo STALLO mosse senza record la partita è bloccata.
            scelta, valore, pesca = None, None, None
            pari = []  # le mosse che valgono quanto la migliore
            attuale, tallone = self._punteggio(), self._carte_tallone()
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    if pesca is None and self._carte_tallone() != tallone:
                        pesca = mossa
                    viste.add(chiave)
                    # l'esito di una mossa a caso non si conosce prima: vale
                    # la posizione di partenza (il look-ahead non la esplora)
                    if mossa[0] in ('ridistribuisci',):
                        v = attuale
                    else:
                        v = self._valuta(self.LOOKAHEAD - 1, viste, memo)
                    viste.discard(chiave)
                    if valore is None or v > valore:
                        scelta, valore, pari = mossa, v, []
                    if v == valore:
                        pari.append(mossa)
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
            # fermo: nessuna mossa migliora la posizione o, dopo GIRO_A_VUOTO mosse,
            # nessuna supera il record (si gira tra posizioni che non portano avanti)
            fermo = stallo >= self.PESCA_DOPO and (valore <= attuale or
                                                   (stallo >= self.GIRO_A_VUOTO and valore <= record))
            if stallo >= self.PESCA_DOPO and valore > record and len(pari) > 1:
                scelta = self._piu_vicina(pari, valore, viste, memo)
            if fermo and pesca is not None:
                scelta = pesca
            stato = self._applica_mossa(stato, scelta)
            viste.add(self._chiave_posizione())
            if self._punteggio() > record:
                record, stallo = self._punteggio(), 0
            else:
                stallo += 1
                if stallo >= self.STALLO:
                    break  # si gira a vuoto: partita bloccata
            emit(str(scelta))

        # Esito: anche con STOP la partita vale per il suo risultato,
        # ma non risulta mai vinta se non è finita.
        rimaste = self._risultato()
        if interrotta and rimaste == 0:
            rimaste = 1  # fermata prima della fine: non è una vittoria
        emit('VITTORIA!' if rimaste == 0 else f'Perso: {rimaste} carte rimaste')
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
    engine = GameEngine(game_class=SuperFlowerGardenWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Super_Flower_Garden_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.43), max(_sc, 0.92)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((100 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(118 * _sc), int(64 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", {})
    _semi_ord_basi = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi):
        _p = basi_raw.get(_s, []) if isinstance(basi_raw, dict) \
            else (basi_raw[_i] if _i < len(basi_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_x0 + (_i % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_i // _basi_nc) * _basi_dr + _i * _basi_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── ventagli (colonne) ──
    _ventagli_x0 = margin_x + int((12 - BB_X) * _sx)
    _ventagli_y0 = margin_y + int((90 - BB_Y) * _sy)
    _ventagli_w, _ventagli_h = int(296 * _sc), int(277 * _sc)
    _ventagli_dx, _ventagli_dy = max(_ventagli_w // 18, CARD_W + 4), 0
    _ventagli_nc, _ventagli_dr = 18, 0   # una sola fila
    ventagli_raw = data.get("ventagli", [])
    _ventagli_lst = ventagli_raw if isinstance(ventagli_raw, list) else []
    _ventagli_cop = data.get("ventagli_coperte", [0] * len(_ventagli_lst))
    _ventagli_sot = data.get("ventagli_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(18):
        _col = _ventagli_lst[_ci] if _ci < len(_ventagli_lst) else []
        _nc  = _ventagli_cop[_ci] if _ci < len(_ventagli_cop) else 0
        _ns  = _ventagli_sot[_ci] if _ci < len(_ventagli_sot) else 0
        _x   = _ventagli_x0 + (_ci % _ventagli_nc) * _ventagli_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _ventagli_y0 + (_ci // _ventagli_nc) * _ventagli_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _ventagli_y0 + (_ci // _ventagli_nc) * _ventagli_dr
        for _k, _carta in enumerate(_col):
            _coperta = _ns <= _k < _nc
            nodi.append({
                "carta":      "##" if _coperta else _carta,
                "x":          _x,
                "y":          _y,
                "visibile":   True,
                "cliccabile": True,
                "vuoto":      False,
                "depth":      _k,
                "carte":      len(_col) if _k == len(_col) - 1 else 0,
            })
            _y += 8 if _coperta else 40   # il valore della carta resta leggibile

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((260 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina descrive Super Flower Garden solo come La Belle Lucie con mosse tra ventagli indipendenti dal seme. Tutto il resto viene dalle regole principali di La Belle Lucie, comprese le 2 ridistribuzioni.", "«Indipendentemente dal seme» riguarda solo il seme: tra i ventagli si continua a scendere di un punto, come mostra l'esempio del 3♠ su un 4. Le basi restano per seme.", "Gli Assi non si tolgono prima della distribuzione (quella è la variante Trefoil): vanno sulle basi quando sono in cima a un ventaglio.", "Un ventaglio vuoto non si riempie: le varianti con il Re sui ventagli vuoti e con l'estrazione «merci» non sono applicate.", "La pagina ammette la ridistribuzione quando le mosse sono esaurite. Qui è sempre disponibile, come ultima mossa in ordine di priorità, perché una carta può passare avanti e indietro tra due ventagli e la condizione «nessuna altra mossa» potrebbe non verificarsi mai. Decide il giocatore quando non ha più mosse utili.", "Distribuzione iniziale di 3 carte per pila su 18 pile: si assume che l'ultima pila riceva la sola carta rimasta.", "Le carte sulle basi non tornano nei ventagli.", "Si può ridistribuire anche con mosse ancora possibili: spostare carte avanti e indietro non deve impedirlo."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 18 ventagli, 17 da 3 carte e uno da una (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni ventaglio.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui ventagli in discesa, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: in qualsiasi momento le carte dei ventagli si possono mescolare e ridistribuire in ventagli da 3, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 18 ventagli, 17 da 3 carte e uno da una (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni ventaglio.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui ventagli in discesa, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: in qualsiasi momento le carte dei ventagli si possono mescolare e ridistribuire in ventagli da 3, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/La_Belle_Lucie", "regole_non_esprimibili": [], "titolo": "Super Flower Garden", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte sulle basi non tornano nei ventagli.", "modifiche": [["cp", "ventaglio_ventaglio", "riporta_basi", {"da": "base_del_seme(zona)", "da_zona": "basi", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non tornano nei ventagli.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Un ventaglio vuoto non si riempie: le varianti con il Re sui ventagli vuoti e con l'estrazione «merci» non sono applicate.", "modifiche": [["cp", "ventaglio_ventaglio", "ventaglio_ventaglio_vuoto", {"condizione": "zona_vuota"}]], "frasi": [["Un ventaglio vuoto non si riempie: le varianti con il Re sui ventagli vuoti e con l'estrazione «merci» non sono applicate.", "Risposta «No»: un ventaglio vuoto accetta qualsiasi carta."]]}, {"assunzione": "Si può ridistribuire anche con mosse ancora possibili: spostare carte avanti e indietro non deve impedirlo.", "modifiche": [["m", "ridistribuisci", {"condizione": "nessuna_altra_mossa"}]], "frasi": [["Si può ridistribuire anche con mosse ancora possibili: spostare carte avanti e indietro non deve impedirlo.", "Risposta «No»: si ridistribuisce solo quando non ci sono altre mosse."]]}, {"assunzione": "La pagina descrive Super Flower Garden solo come La Belle Lucie con mosse tra ventagli indipendenti dal seme. Tutto il resto viene dalle regole principali di La Belle Lucie, comprese le 2 ridistribuzioni.", "modifiche": [["-m", "ridistribuisci"]], "frasi": [["La pagina descrive Super Flower Garden solo come La Belle Lucie con mosse tra ventagli indipendenti dal seme. Tutto il resto viene dalle regole principali di La Belle Lucie, comprese le 2 ridistribuzioni.", "Risposta «No»: nessuna ridistribuzione."]]}], "note": ["Distribuzione iniziale di 3 carte per pila su 18 pile: si assume che l'ultima pila riceva la sola carta rimasta.", "Gli Assi non si tolgono prima della distribuzione (quella è la variante Trefoil): vanno sulle basi quando sono in cima a un ventaglio."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 100, "y": 12}, {"h": 277, "label": "Ventagli", "nome": "ventagli", "props": {"n": 6, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 90}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 260, "y": 12}], "distrib": [{"carte": 3, "coperte": "nessuna", "schema": "per_pila", "zona": "ventagli"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 18 ventagli, 17 da 3 carte e uno da una (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni ventaglio.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui ventagli in discesa, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: in qualsiasi momento le carte dei ventagli si possono mescolare e ridistribuire in ventagli da 3, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Super_Flower_Garden_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "ventagli", "effetto": "nessuno", "nome": "ventaglio_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "ventagli", "condizione": "scende", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "ventagli", "effetto": "nessuno", "nome": "ventaglio_ventaglio", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "ventagli", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "ventagli", "effetto": "ridistribuisci", "nome": "ridistribuisci", "op": "", "param": "per:3"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "Ventagli", "n": 18, "nome": "ventagli", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
