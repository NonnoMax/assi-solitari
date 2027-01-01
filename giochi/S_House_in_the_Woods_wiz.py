from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_House_in_the_Woods_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 35 mazzetti, 34 da 3 carte e uno da 2 (104 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "nome": "basi1",
                "tipo": "basi_seme",
                "etichetta": "Basi (prima serie)"
            },
            {
                "nome": "basi2",
                "tipo": "basi_seme",
                "etichetta": "Basi (seconda serie)"
            },
            {
                "nome": "mazzetti",
                "tipo": "colonne",
                "etichetta": "Mazzetti",
                "n": 35
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_House_in_the_Woods_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class HouseInTheWoodsWiz:
    """Logica di una singola partita a S_House_in_the_Woods_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi
        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone
        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi1: dict = {s: [] for s in semi}  # basi per seme
        self.basi2: dict = {s: [] for s in semi}  # basi per seme
        self.mazzetti: list = [[] for _ in range(35)]  # 35 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # mazzetti: a_giro (104)
        for _i in range(104):  # una carta per pila, a giro
            self.mazzetti[_i % len(self.mazzetti)].append(_carte[_pos + _i])
        _pos += 104
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_house_in_the_woods_wiz",
                    "data": {
                        "basi1": {s: list(v) for s, v in getattr(self, "basi1", {}).items()},
                        "basi2": {s: list(v) for s, v in getattr(self, "basi2", {}).items()},
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA mazzetto_base1       ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA mazzetto_base2       ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA mazzetto_mazzetto    ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti)  SE stesso_seme e adiacente_rango  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se n_carte_rimaste(0)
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

    def _mosse_mazzetto_base1(self, stato) -> list:
        """Mosse legali: mazzetto_base1 - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('mazzetto_base1', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_base1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi1[_i_a].extend(_carte)
        return stato

    def _mosse_mazzetto_base2(self, stato) -> list:
        """Mosse legali: mazzetto_base2 - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('mazzetto_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi2[_i_a].extend(_carte)
        return stato

    def _mosse_mazzetto_mazzetto(self, stato) -> list:
        """Mosse legali: mazzetto_mazzetto - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti) se stesso_seme e adiacente_rango"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.mazzetti))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1]) and (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1):
                    mosse.append(('mazzetto_mazzetto', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_mazzetto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_mazzetto_base1(stato)
        mosse += self._mosse_mazzetto_base2(stato)
        mosse += self._mosse_mazzetto_mazzetto(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'mazzetto_base1':
            stato = self._applica_mazzetto_base1(stato, mossa)
        elif tipo == 'mazzetto_base2':
            stato = self._applica_mazzetto_base2(stato, mossa)
        elif tipo == 'mazzetto_mazzetto':
            stato = self._applica_mazzetto_mazzetto(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi1': {_s: list(_p) for _s, _p in self.basi1.items()},
            'basi2': {_s: list(_p) for _s, _p in self.basi2.items()},
            'mazzetti': [list(_p) for _p in self.mazzetti],
        }

    def _ripristina(self, salvato: dict):
        self.basi1 = {_s: list(_p) for _s, _p in salvato['basi1'].items()}
        self.basi2 = {_s: list(_p) for _s, _p in salvato['basi2'].items()}
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi1.values()), tuple(tuple(_p) for _p in self.basi2.values()), tuple(map(tuple, self.mazzetti)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi1.values()) + sum(len(p) for p in self.basi2.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() <= 0) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato()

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
            if self._carte_rimaste() <= 0:  # vittoria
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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=HouseInTheWoodsWiz, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
        generator_fn=_genera_mazzo,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """Builder layout per S_House_in_the_Woods_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.33), max(_sc, 1.01)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi1 (basi_seme) ──
    _basi1_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi1_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi1_w, _basi1_h = int(124 * _sc), int(56 * _sc)
    _basi1_dx, _basi1_dy = max(_basi1_w // 4, CARD_W + 4), 0
    _basi1_nc, _basi1_dr = 4, 0   # una sola fila
    basi1_raw = data.get("basi1", {})
    _semi_ord_basi1 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi1):
        _p = basi1_raw.get(_s, []) if isinstance(basi1_raw, dict) \
            else (basi1_raw[_i] if _i < len(basi1_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi1_x0 + (_i % _basi1_nc) * _basi1_dx,
            "y":          _basi1_y0 + (_i // _basi1_nc) * _basi1_dr + _i * _basi1_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi2 (basi_seme) ──
    _basi2_x0 = margin_x + int((183 - BB_X) * _sx)
    _basi2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi2_w, _basi2_h = int(124 * _sc), int(56 * _sc)
    _basi2_dx, _basi2_dy = max(_basi2_w // 4, CARD_W + 4), 0
    _basi2_nc, _basi2_dr = 4, 0   # una sola fila
    basi2_raw = data.get("basi2", {})
    _semi_ord_basi2 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi2):
        _p = basi2_raw.get(_s, []) if isinstance(basi2_raw, dict) \
            else (basi2_raw[_i] if _i < len(basi2_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi2_x0 + (_i % _basi2_nc) * _basi2_dx,
            "y":          _basi2_y0 + (_i // _basi2_nc) * _basi2_dr + _i * _basi2_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── mazzetti (colonne) ──
    _mazzetti_x0 = margin_x + int((12 - BB_X) * _sx)
    _mazzetti_y0 = margin_y + int((83 - BB_Y) * _sy)
    _mazzetti_w, _mazzetti_h = int(296 * _sc), int(284 * _sc)
    _mazzetti_dx, _mazzetti_dy = max(_mazzetti_w // 35, CARD_W + 4), 0
    _mazzetti_nc, _mazzetti_dr = 35, 0   # una sola fila
    mazzetti_raw = data.get("mazzetti", [])
    _mazzetti_lst = mazzetti_raw if isinstance(mazzetti_raw, list) else []
    _mazzetti_cop = data.get("mazzetti_coperte", [0] * len(_mazzetti_lst))
    _mazzetti_sot = data.get("mazzetti_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(35):
        _col = _mazzetti_lst[_ci] if _ci < len(_mazzetti_lst) else []
        _nc  = _mazzetti_cop[_ci] if _ci < len(_mazzetti_cop) else 0
        _ns  = _mazzetti_sot[_ci] if _ci < len(_mazzetti_sot) else 0
        _x   = _mazzetti_x0 + (_ci % _mazzetti_nc) * _mazzetti_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Tutte le carte sono scoperte: la pagina non lo dice, ma è la regola di La Belle Lucie, di cui il gioco è la versione a due mazzi.", "Le carte si distribuiscono una per mazzetto a giro: la pagina dice «a gruppi di tre»; il risultato è lo stesso, 34 mazzetti da 3 e uno da 2.", "Si muove una sola carta alla volta, non sequenze: la pagina dice solo che è disponibile la carta in cima a ogni mazzetto.", "Le carte già sulle basi non tornano sui mazzetti: la pagina non lo prevede.", "Il divieto di mettere l'Asso sul Re e viceversa esclude solo il giro tra Re e Asso: un Asso si può mettere su un 2 dello stesso seme. La frase «l'Asso va trasferito sulle basi» non è trattata come mossa obbligatoria.", "Le otto basi sono rese come due serie di quattro basi, una per seme in ciascuna.", "Sconfitta: nessuna mossa utile possibile (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 35 mazzetti, 34 da 3 carte e uno da 2 (104 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 35 mazzetti, 34 da 3 carte e uno da 2 (104 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/House_in_the_Woods", "regole_non_esprimibili": [], "titolo": "House in the Woods", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si muove una sola carta alla volta, non sequenze: la pagina dice solo che è disponibile la carta in cima a ogni mazzetto.", "modifiche": [["m", "mazzetto_mazzetto", {"da": "sequenza(zona)"}]], "frasi": [["Si muove una sola carta alla volta, non sequenze: la pagina dice solo che è disponibile la carta in cima a ogni mazzetto.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Le carte già sulle basi non tornano sui mazzetti: la pagina non lo prevede.", "modifiche": [["cp", "mazzetto_mazzetto", "riporta_basi1", {"da": "base_del_seme(zona)", "da_zona": "basi1", "effetto": "nessuno"}], ["cp", "riporta_basi1", "riporta_basi2", {"da": "base_del_seme(zona)", "da_zona": "basi2", "effetto": "nessuno"}]], "frasi": [["Le carte già sulle basi non tornano sui mazzetti: la pagina non lo prevede.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Il divieto di mettere l'Asso sul Re e viceversa esclude solo il giro tra Re e Asso: un Asso si può mettere su un 2 dello stesso seme. La frase «l'Asso va trasferito sulle basi» non è trattata come mossa obbligatoria.", "modifiche": [["cp", "mazzetto_mazzetto", "mazzetto_mazzetto_vuoto", {"condizione": "zona_vuota", "param": ""}]], "frasi": [["Il divieto di mettere l'Asso sul Re e viceversa esclude solo il giro tra Re e Asso: un Asso si può mettere su un 2 dello stesso seme. La frase «l'Asso va trasferito sulle basi» non è trattata come mossa obbligatoria.", "Risposta «No»: un mazzetto vuoto accetta qualsiasi carta."]]}], "note": ["Le carte si distribuiscono una per mazzetto a giro: la pagina dice «a gruppi di tre»; il risultato è lo stesso, 34 mazzetti da 3 e uno da 2.", "Le otto basi sono rese come due serie di quattro basi, una per seme in ciascuna.", "Sconfitta: nessuna mossa utile possibile (la pagina non la definisce).", "Tutte le carte sono scoperte: la pagina non lo dice, ma è la regola di La Belle Lucie, di cui il gioco è la versione a due mazzi."]}, "builder_originale": null, "designer": [{"h": 56, "label": "Basi (prima serie)", "nome": "basi1", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 124, "x": 12, "y": 12}, {"h": 56, "label": "Basi (seconda serie)", "nome": "basi2", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 124, "x": 183, "y": 12}, {"h": 284, "label": "Mazzetti", "nome": "mazzetti", "props": {"n": 12, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 83}], "distrib": [{"carte": 104, "coperte": "nessuna", "schema": "a_giro", "zona": "mazzetti"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 35 mazzetti, 34 da 3 carte e uno da 2 (104 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_House_in_the_Woods_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "mazzetto_base1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "mazzetto_base2", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "stesso_seme", "condizione2": "adiacente_rango", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "mazzetto_mazzetto", "op": "e", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi (prima serie)", "nome": "basi1", "tipo": "basi_seme"}, {"etichetta": "Basi (seconda serie)", "nome": "basi2", "tipo": "basi_seme"}, {"etichetta": "Mazzetti", "n": 35, "nome": "mazzetti", "tipo": "colonne"}]}
