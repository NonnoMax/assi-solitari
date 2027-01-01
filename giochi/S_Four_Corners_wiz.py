from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Four_Corners_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 pile in due colonne da 6, su cui si dà tutto il mazzo a giro; le 4 alle estremità sono gli angoli.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila e la cima delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n"
        "- Spostamenti: sulle pile su una carta che vale uno in più o in meno, di qualsiasi seme; Asso e Re sono vicini.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: durante la distribuzione una carta può andare subito sulle basi: dagli angoli su tutte, dalle altre pile solo su quelle della sua riga; la pila riceve allora la carta successiva.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; la riga di un seme è decisa dalla sua prima carta che va su una base.\n"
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
                "nome": "pile",
                "tipo": "griglia",
                "etichetta": "Pile",
                "n": 12,
                "disposizione": "due_colonne"
            },
            {
                "nome": "basi_asso",
                "tipo": "basi_seme",
                "etichetta": "Basi dagli Assi"
            },
            {
                "nome": "basi_re",
                "tipo": "basi_seme",
                "etichetta": "Basi dai Re"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Four_Corners_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FourCornersWiz:
    """Logica di una singola partita a S_Four_Corners_wiz."""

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
        self.pile: list = [[] for _ in range(12)]  # 12 pile
        self.basi_asso: dict = {s: [] for s in semi}  # basi per seme
        self.basi_re: dict = {s: [] for s in semi}  # basi per seme
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # pile: con_basi (104)
        _riga = {}  # seme -> riga delle sue basi, decisa dalla prima carta che ci va
        _k = 0
        while _pos < len(_carte):
            _c = _carte[_pos]
            _pos += 1
            _i = _k % len(self.pile)
            _s, _r = _c[1], self._rango(_c)
            _base = None
            for _b, _passo, _primo in ((self.basi_asso[_s], 1, 1), (self.basi_re[_s], -1, len(self.VALORI))):
                if _base is None and (_r == _primo if not _b else _r == self._rango(_b[-1]) + _passo):
                    _base = _b
            if _base is not None:  # colonne di 6: agli estremi le pietre angolari
                if _i % 6 in (0, 5):
                    if _s not in _riga:  # prende la prima riga libera
                        _riga[_s] = next(_x for _x in range(1, 5) if _x not in _riga.values())
                elif _riga.get(_s, _i % 6) != _i % 6 or (_s not in _riga and _i % 6 in _riga.values()):
                    _base = None
                else:
                    _riga[_s] = _i % 6
            if _base is not None:
                _base.append(_c)  # il mazzetto non si salta: avrà la carta successiva
            else:
                self.pile[_i].append(_c)
                _k += 1
        self._righe_semi = _riga  # per disegnare le basi sulla loro riga

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_four_corners_wiz",
                    "data": {
                        "pile": [list(c) for c in getattr(self, "pile", [])],
                        "basi_asso": {s: list(v) for s, v in getattr(self, "basi_asso", {}).items()},
                        "basi_re": {s: list(v) for s, v in getattr(self, "basi_re", {}).items()},
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA pila_base_asso       ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_asso)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pila_base_re         ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA pila_pila            ogni_pila(zona)(pile) -> ogni_pila(zona)(pile)  SE adiacente_rango_circolare  EFF nessuno
    # MOSSA base_re_a_base_asso  base_del_seme(zona)(basi_re) -> base_del_seme(zona)(basi_asso)  SE stesso_seme_sale e non_carta_di_partenza  EFF nessuno
    # MOSSA base_asso_a_base_re  base_del_seme(zona)(basi_asso) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme e non_carta_di_partenza  EFF nessuno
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

    def _mosse_pila_base_asso(self, stato) -> list:
        """Mosse legali: pila_base_asso - ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_asso) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_asso[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pila_base_asso', _i_da, _k, _i_a))
        return mosse

    def _applica_pila_base_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_asso[_i_a].extend(_carte)
        return stato

    def _mosse_pila_base_re(self, stato) -> list:
        """Mosse legali: pila_base_re - ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_re) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pila_base_re', _i_da, _k, _i_a))
        return mosse

    def _applica_pila_base_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_pila_pila(self, stato) -> list:
        """Mosse legali: pila_pila - ogni_pila(zona)(pile) -> ogni_pila(zona)(pile) se adiacente_rango_circolare"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pile))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1):
                    mosse.append(('pila_pila', _i_da, _k, _i_a))
        return mosse

    def _applica_pila_pila(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pile[_i_a].extend(_carte)
        return stato

    def _mosse_base_re_a_base_asso(self, stato) -> list:
        """Mosse legali: base_re_a_base_asso - base_del_seme(zona)(basi_re) -> base_del_seme(zona)(basi_asso) se stesso_seme_sale e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_re.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_asso[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) and (len(_pila_da) > 1):
                    mosse.append(('base_re_a_base_asso', _i_da, _k, _i_a))
        return mosse

    def _applica_base_re_a_base_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_re[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_asso[_i_a].extend(_carte)
        return stato

    def _mosse_base_asso_a_base_re(self, stato) -> list:
        """Mosse legali: base_asso_a_base_re - base_del_seme(zona)(basi_asso) -> base_del_seme(zona)(basi_re) se scende_stesso_seme e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_asso.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) and (len(_pila_da) > 1):
                    mosse.append(('base_asso_a_base_re', _i_da, _k, _i_a))
        return mosse

    def _applica_base_asso_a_base_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_asso[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_pila_base_asso(stato)
        mosse += self._mosse_pila_base_re(stato)
        mosse += self._mosse_pila_pila(stato)
        mosse += self._mosse_base_re_a_base_asso(stato)
        mosse += self._mosse_base_asso_a_base_re(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'pila_base_asso':
            stato = self._applica_pila_base_asso(stato, mossa)
        elif tipo == 'pila_base_re':
            stato = self._applica_pila_base_re(stato, mossa)
        elif tipo == 'pila_pila':
            stato = self._applica_pila_pila(stato, mossa)
        elif tipo == 'base_re_a_base_asso':
            stato = self._applica_base_re_a_base_asso(stato, mossa)
        elif tipo == 'base_asso_a_base_re':
            stato = self._applica_base_asso_a_base_re(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'pile': [list(_p) for _p in self.pile],
            'basi_asso': {_s: list(_p) for _s, _p in self.basi_asso.items()},
            'basi_re': {_s: list(_p) for _s, _p in self.basi_re.items()},
        }

    def _ripristina(self, salvato: dict):
        self.pile = [list(_p) for _p in salvato['pile']]
        self.basi_asso = {_s: list(_p) for _s, _p in salvato['basi_asso'].items()}
        self.basi_re = {_s: list(_p) for _s, _p in salvato['basi_re'].items()}

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.pile)), tuple(tuple(_p) for _p in self.basi_asso.values()), tuple(tuple(_p) for _p in self.basi_re.values()),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_asso.values()) + sum(len(p) for p in self.basi_re.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not (not mosse_totali) and mosse_totali:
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
            if self._risultato() == 0:  # vittoria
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

    engine = GameEngine(game_class=FourCornersWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Four_Corners_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 53, 12, 213, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.11), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── pile (griglia) ──
    _pile_x0 = margin_x + int((53 - BB_X) * _sx)
    _pile_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pile_w, _pile_h = int(213 * _sc), int(356 * _sc)
    _pile_dx, _pile_dy = max(_pile_w // 12, CARD_W + 4), 0
    _pile_nc, _pile_dr = 12, 0   # una sola fila
    pile_raw = data.get("pile", [])
    _pile_lst = pile_raw if isinstance(pile_raw, list) else []
    for _ci, _pila in enumerate(_pile_lst):
        _top = _pila[-1] if _pila else None
        nodi.append({"carta": _top, "x": _pile_x0 + (max(0, _pile_w - CARD_W) if _ci < 6 else 0),
                     "y": _pile_y0 + (_ci % 6) * (CARD_H + 6), "visibile": True,
                     "cliccabile": _top is not None, "vuoto": _top is None,
                     "depth": len(_pila), "carte": len(_pila)})

    # ── basi_asso (basi_seme) ──
    _basi_asso_x0 = margin_x + int((109 - BB_X) * _sx)
    _basi_asso_y0 = margin_y + int((72 - BB_Y) * _sy)
    _basi_asso_w, _basi_asso_h = int(40 * _sc), int(234 * _sc)
    _basi_asso_dx, _basi_asso_dy = max(_basi_asso_w // 4, CARD_W + 4), 0
    _basi_asso_nc, _basi_asso_dr = 4, 0   # una sola fila
    basi_asso_raw = data.get("basi_asso", {})
    _basi_asso_nc, _basi_asso_dr, _basi_asso_dx = 1, CARD_H + 6, 0
    _semi_ord_basi_asso = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_asso):
        _p = basi_asso_raw.get(_s, []) if isinstance(basi_asso_raw, dict) \
            else (basi_asso_raw[_i] if _i < len(basi_asso_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_asso_x0 + (_i % _basi_asso_nc) * _basi_asso_dx,
            "y":          _basi_asso_y0 + (_i // _basi_asso_nc) * _basi_asso_dr + _i * _basi_asso_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_re (basi_seme) ──
    _basi_re_x0 = margin_x + int((174 - BB_X) * _sx)
    _basi_re_y0 = margin_y + int((72 - BB_Y) * _sy)
    _basi_re_w, _basi_re_h = int(40 * _sc), int(234 * _sc)
    _basi_re_dx, _basi_re_dy = max(_basi_re_w // 4, CARD_W + 4), 0
    _basi_re_nc, _basi_re_dr = 4, 0   # una sola fila
    basi_re_raw = data.get("basi_re", {})
    _basi_re_nc, _basi_re_dr, _basi_re_dx = 1, CARD_H + 6, 0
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si distribuisce una carta per pila a giro: la colonna destra dall'alto, poi la sinistra dall'alto.", "La riga di un seme è decisa dalla prima sua carta che va sulle basi; se è di un angolo, prende la prima riga libera.", "Le pile vuote non si riempiono.", "Versione principale, senza ridistribuzioni."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile in due colonne da 6, su cui si dà tutto il mazzo a giro; le 4 alle estremità sono gli angoli.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: sulle pile su una carta che vale uno in più o in meno, di qualsiasi seme; Asso e Re sono vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: durante la distribuzione una carta può andare subito sulle basi: dagli angoli su tutte, dalle altre pile solo su quelle della sua riga; la pila riceve allora la carta successiva.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la riga di un seme è decisa dalla sua prima carta che va su una base.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile in due colonne da 6, su cui si dà tutto il mazzo a giro; le 4 alle estremità sono gli angoli.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: sulle pile su una carta che vale uno in più o in meno, di qualsiasi seme; Asso e Re sono vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: durante la distribuzione una carta può andare subito sulle basi: dagli angoli su tutte, dalle altre pile solo su quelle della sua riga; la pila riceve allora la carta successiva.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la riga di un seme è decisa dalla sua prima carta che va su una base.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Four_Corners_%28patience%29", "regole_non_esprimibili": [], "titolo": "Four Corners (I quattro angoli)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le pile vuote non si riempiono.", "modifiche": [["m", "pila_pila", {"condizione2": "zona_vuota", "op": "o"}]], "frasi": [["Le pile vuote non si riempiono.", "Risposta «No»: le pile vuote accettano qualsiasi carta."]]}], "note": ["Si distribuisce una carta per pila a giro: la colonna destra dall'alto, poi la sinistra dall'alto."]}, "builder_originale": null, "designer": [{"h": 356, "label": "Pile", "nome": "pile", "props": {"disposizione": "due_colonne", "n": 12, "tipo_zona": "griglia"}, "tipo": "riga", "w": 213, "x": 53, "y": 12}, {"h": 234, "label": "Basi dagli Assi", "nome": "basi_asso", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "colonna", "w": 40, "x": 109, "y": 72}, {"h": 234, "label": "Basi dai Re", "nome": "basi_re", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "colonna", "w": 40, "x": 174, "y": 72}], "distrib": [{"carte": 104, "coperte": "nessuna", "scelte": "basi_asso,basi_re", "schema": "con_basi", "zona": "pile"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile in due colonne da 6, su cui si dà tutto il mazzo a giro; le 4 alle estremità sono gli angoli.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: sulle pile su una carta che vale uno in più o in meno, di qualsiasi seme; Asso e Re sono vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: durante la distribuzione una carta può andare subito sulle basi: dagli angoli su tutte, dalle altre pile solo su quelle della sua riga; la pila riceve allora la carta successiva.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la riga di un seme è decisa dalla sua prima carta che va su una base.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Four_Corners_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_asso", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "pila_base_asso", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "pila_base_re", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "adiacente_rango_circolare", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "pila_pila", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_asso", "condizione": "stesso_seme_sale", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_re", "effetto": "nessuno", "nome": "base_re_a_base_asso", "op": "e", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_asso", "effetto": "nessuno", "nome": "base_asso_a_base_re", "op": "e", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "due_colonne", "etichetta": "Pile", "n": 12, "nome": "pile", "tipo": "griglia"}, {"etichetta": "Basi dagli Assi", "nome": "basi_asso", "tipo": "basi_seme"}, {"etichetta": "Basi dai Re", "nome": "basi_re", "tipo": "basi_seme"}]}
