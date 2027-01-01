from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Bisley_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 13 colonne, nove da 4 e quattro da 3 carte (48 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, 4 con gli Assi e 4 vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle colonne su una carta dello stesso seme che vale uno in più o in meno.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: un Re libero può anche restare al suo posto; si muove una carta alla volta.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "nome": "basi_re",
                "tipo": "basi_seme",
                "etichetta": "Basi dei Re (scendono)"
            },
            {
                "nome": "basi_assi",
                "tipo": "basi_seme",
                "etichetta": "Basi degli Assi (salgono)"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 13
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
    "id": "analizzatore/S_Bisley_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BisleyWiz:
    """Logica di una singola partita a S_Bisley_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi_re: dict = {s: [] for s in semi}  # basi per seme
        self.basi_assi: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(13)]  # 13 pile
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_assi: assi (1)
        for _s in self.basi_assi:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_assi[_s].append(_asso)
        # colonne: a_giro (48)
        for _i in range(48):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 48
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_bisley_wiz",
                    "data": {
                        "basi_re": {s: list(v) for s, v in getattr(self, "basi_re", {}).items()},
                        "basi_assi": {s: list(v) for s, v in getattr(self, "basi_assi", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base_assi    ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_assi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA colonna_base_re      ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_re)  SE re_su_vuota o scende_stesso_seme  EFF nessuno
    # MOSSA colonna_colonna      ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE stesso_seme e adiacente_rango  EFF nessuno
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

    def _mosse_colonna_base_assi(self, stato) -> list:
        """Mosse legali: colonna_base_assi - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_assi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_assi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('colonna_base_assi', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_assi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_assi[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base_re(self, stato) -> list:
        """Mosse legali: colonna_base_re - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_re) se re_su_vuota o scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and _da_carta[0] == self.VALORI[-1]) or (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1):
                    mosse.append(('colonna_base_re', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_colonna(self, stato) -> list:
        """Mosse legali: colonna_colonna - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se stesso_seme e adiacente_rango"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1]) and (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1):
                    mosse.append(('colonna_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_colonna_base_assi(stato)
        mosse += self._mosse_colonna_base_re(stato)
        mosse += self._mosse_colonna_colonna(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base_assi':
            stato = self._applica_colonna_base_assi(stato, mossa)
        elif tipo == 'colonna_base_re':
            stato = self._applica_colonna_base_re(stato, mossa)
        elif tipo == 'colonna_colonna':
            stato = self._applica_colonna_colonna(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_re': {_s: list(_p) for _s, _p in self.basi_re.items()},
            'basi_assi': {_s: list(_p) for _s, _p in self.basi_assi.items()},
            'colonne': [list(_p) for _p in self.colonne],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.basi_re = {_s: list(_p) for _s, _p in salvato['basi_re'].items()}
        self.basi_assi = {_s: list(_p) for _s, _p in salvato['basi_assi'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_re.values()), tuple(tuple(_p) for _p in self.basi_assi.values()), tuple(map(tuple, self.colonne)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_re.values()) + sum(len(p) for p in self.basi_assi.values()))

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
    engine = GameEngine(game_class=BisleyWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Bisley_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.0), max(_sc, 1.01)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_re (basi_seme) ──
    _basi_re_x0 = margin_x + int((207 - BB_X) * _sx)
    _basi_re_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_re_w, _basi_re_h = int(100 * _sc), int(64 * _sc)
    _basi_re_dx, _basi_re_dy = max(_basi_re_w // 4, CARD_W + 4), 0
    _basi_re_nc, _basi_re_dr = 4, 0   # una sola fila
    basi_re_raw = data.get("basi_re", {})
    _semi_ord_basi_re = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_re):
        _p = basi_re_raw.get(_s, []) if isinstance(basi_re_raw, dict) \
            else (basi_re_raw[_i] if _i < len(basi_re_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_re_x0 + (_i % _basi_re_nc) * _basi_re_dx,
            "y":          _basi_re_y0 + (_i // _basi_re_nc) * _basi_re_dr + _i * _basi_re_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_assi (basi_seme) ──
    _basi_assi_x0 = margin_x + int((207 - BB_X) * _sx)
    _basi_assi_y0 = margin_y + int((83 - BB_Y) * _sy)
    _basi_assi_w, _basi_assi_h = int(100 * _sc), int(64 * _sc)
    _basi_assi_dx, _basi_assi_dy = max(_basi_assi_w // 4, CARD_W + 4), 0
    _basi_assi_nc, _basi_assi_dr = 4, 0   # una sola fila
    basi_assi_raw = data.get("basi_assi", {})
    _semi_ord_basi_assi = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_assi):
        _p = basi_assi_raw.get(_s, []) if isinstance(basi_assi_raw, dict) \
            else (basi_assi_raw[_i] if _i < len(basi_assi_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_assi_x0 + (_i % _basi_assi_nc) * _basi_assi_dx,
            "y":          _basi_assi_y0 + (_i // _basi_assi_nc) * _basi_assi_dr + _i * _basi_assi_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((161 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(296 * _sc), int(206 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 13, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 13, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(13):
        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _nc  = _colonne_cop[_ci] if _ci < len(_colonne_cop) else 0
        _ns  = _colonne_sot[_ci] if _ci < len(_colonne_sot) else 0
        _x   = _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr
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
    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Spostare un Re libero sulla base decrescente è facoltativo: la pagina dice che il Re liberato «diventa una base», ma qui il giocatore può anche lasciarlo in colonna o muoverlo sulla Donna dello stesso seme secondo la regola di costruzione.", "Le carte arrivate sulle basi non tornano sul tavolo e non passano da una base all'altra (la pagina non lo prevede).", "Le 4 colonne da 3 carte stanno a destra anziché a sinistra, sotto le basi: la distribuzione è a giro, una carta per colonna. La disposizione è speculare a quella della pagina e il gioco non cambia.", "La costruzione sulle colonne non è circolare: il Re e l'Asso non sono adiacenti (gli Assi sono comunque già sulle basi).", "Sconfitta quando non ci sono più mosse che portino a una posizione nuova (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 13 colonne, nove da 4 e quattro da 3 carte (48 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: un Re libero può anche restare al suo posto; si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 13 colonne, nove da 4 e quattro da 3 carte (48 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: un Re libero può anche restare al suo posto; si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Bisley_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Bisley", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte arrivate sulle basi non tornano sul tavolo e non passano da una base all'altra (la pagina non lo prevede).", "modifiche": [["cp", "colonna_colonna", "riporta_basi_assi", {"da": "base_del_seme(zona)", "da_zona": "basi_assi", "effetto": "nessuno"}], ["cp", "riporta_basi_assi", "riporta_basi_re", {"da": "base_del_seme(zona)", "da_zona": "basi_re", "effetto": "nessuno"}]], "frasi": [["Le carte arrivate sulle basi non tornano sul tavolo e non passano da una base all'altra (la pagina non lo prevede).", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Spostare un Re libero sulla base decrescente è facoltativo: la pagina dice che il Re liberato «diventa una base», ma qui il giocatore può anche lasciarlo in colonna o muoverlo sulla Donna dello stesso seme secondo la regola di costruzione.", "modifiche": [["q", "colonna_base_re", "obbligatoria"]], "frasi": [["Spostare un Re libero sulla base decrescente è facoltativo: la pagina dice che il Re liberato «diventa una base», ma qui il giocatore può anche lasciarlo in colonna o muoverlo sulla Donna dello stesso seme secondo la regola di costruzione.", "Risposta «No»: un Re liberato va obbligatoriamente sulla base decrescente."]]}, {"assunzione": "La costruzione sulle colonne non è circolare: il Re e l'Asso non sono adiacenti (gli Assi sono comunque già sulle basi).", "modifiche": [["m", "colonna_colonna", {"condizione": "stesso_seme_adiacente_circolare", "op": "", "condizione2": ""}]], "frasi": [["La costruzione sulle colonne non è circolare: il Re e l'Asso non sono adiacenti (gli Assi sono comunque già sulle basi).", "Risposta «No»: sulle colonne il Re e l'Asso sono adiacenti."]]}], "note": ["Le 4 colonne da 3 carte stanno a destra anziché a sinistra, sotto le basi: la distribuzione è a giro, una carta per colonna. La disposizione è speculare a quella della pagina e il gioco non cambia.", "Sconfitta quando non ci sono più mosse che portino a una posizione nuova (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Basi dei Re (scendono)", "nome": "basi_re", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 100, "x": 207, "y": 12}, {"h": 64, "label": "Basi degli Assi (salgono)", "nome": "basi_assi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 100, "x": 207, "y": 83}, {"h": 206, "label": "Colonne", "nome": "colonne", "props": {"n": 13, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 161}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_assi"}, {"carte": 48, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 13 colonne, nove da 4 e quattro da 3 carte (48 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: un Re libero può anche restare al suo posto; si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Bisley_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_assi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_assi", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "re_su_vuota", "condizione2": "scende_stesso_seme", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_re", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "stesso_seme", "condizione2": "adiacente_rango", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_colonna", "op": "e", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi dei Re (scendono)", "nome": "basi_re", "tipo": "basi_seme"}, {"etichetta": "Basi degli Assi (salgono)", "nome": "basi_assi", "tipo": "basi_seme"}, {"etichetta": "Colonne", "n": 13, "nome": "colonne", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
