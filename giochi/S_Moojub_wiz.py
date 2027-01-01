from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Moojub_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile di riserva da una carta (4 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 100 carte coperte.\n"
        "- Altre zone: 8 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila di riserva.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 8 in due colonne da 4, in salita per seme fino a 13 carte, con l'Asso dopo il Re; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: ricevono carte solo dal tallone.\n"
        "- Uso del tallone: quando non ci sono altre mosse si dà una carta scoperta a ogni pila di riserva.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: la prima colonna di basi si apre con la carta più bassa disponibile di ogni seme; la seconda quando la prima ha i 4 semi, nello stesso ordine di semi; una carta che può andare su una base ci va subito.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tallone e riserva sono vuoti.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste nel tallone e nella riserva (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: aprire una nuova base non è obbligatorio.\n"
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
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "riserva",
                "tipo": "colonne",
                "etichetta": "Riserva",
                "n": 4
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8,
                "sistemate": True
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Moojub_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class MoojubWiz:
    """Logica di una singola partita a S_Moojub_wiz."""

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
        self.tallone: list = []  # pila singola
        self.riserva: list = [[] for _ in range(4)]  # 4 pile
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_moojub_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_base         ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,stesso_seme,giro,massimo:13  EFF obbligatoria
    # MOSSA nuova_base           ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi)  SE apre_colonna_basi  PAR 4  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(riserva)  SE nessuna_altra_mossa  EFF nessuno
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

    def _mosse_riserva_base(self, stato) -> list:
        """Mosse legali: riserva_base - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('riserva_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_nuova_base(self, stato) -> list:
        """Mosse legali: nuova_base - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi) se apre_colonna_basi"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and all(self.basi[:_i_a]) and (_da_carta[1] not in [_p[0][1] for _p in self.basi if _p] if _i_a < 4 else _da_carta[1] == self.basi[_i_a - 4][0][1]) and not any(self._rango(_q[-1]) < self._rango(_da_carta) and (_q[-1][1] not in [_p[0][1] for _p in self.basi if _p] if _i_a < 4 else _q[-1][1] == self.basi[_i_a - 4][0][1]) for _q in self.riserva if _q):
                    mosse.append(('nuova_base', _i_da, _k, _i_a))
        return mosse

    def _applica_nuova_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di riserva."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.riserva)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.riserva[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riserva_base(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_nuova_base(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_base':
            stato = self._applica_riserva_base(stato, mossa)
        elif tipo == 'nuova_base':
            stato = self._applica_nuova_base(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'riserva': [list(_p) for _p in self.riserva],
            'basi': [list(_p) for _p in self.basi],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.basi = [list(_p) for _p in salvato['basi']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.riserva)), tuple(map(tuple, self.basi)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,riserva)."""
        return len(self.tallone) + sum(len(_p) for _p in self.riserva)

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
        return len(self.tallone)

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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=MoojubWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Moojub_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.48), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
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

    # ── riserva (colonne) ──
    _riserva_x0 = margin_x + int((65 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(133 * _sc), int(356 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 4, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 4, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    _riserva_sot = data.get("riserva_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _nc  = _riserva_cop[_ci] if _ci < len(_riserva_cop) else 0
        _ns  = _riserva_sot[_ci] if _ci < len(_riserva_sot) else 0
        _x   = _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr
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

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((219 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(88 * _sc), int(356 * _sc)
    _basi_nc = 2   # pile per riga
    _basi_dx, _basi_dy = max(_basi_w // _basi_nc, CARD_W + 4), 0
    _basi_dr = max(_basi_h // 4, CARD_H + 4)   # passo tra le righe
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(8):
        _col = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_x0 + (_ci % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_ci // _basi_nc) * _basi_dr + _ci * _basi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si usano due mazzi (104 carte): il testo dice «one deck», ma la scheda e la categoria indicano un doppio mazzo, e con 52 carte non potrebbe esistere una seconda colonna di basi.", "Le basi sono 8, due colonne da 4: ogni base contiene 13 carte di un seme.", "Le carte per formare le basi si prendono solo dalle cime della riserva, man mano che si rendono disponibili; la pagina non dice se la prima colonna vada scelta tra le sole 4 carte iniziali.", "Si distribuisce solo quando non ci sono altre mosse.", "Le carte non si spostano tra le pile di riserva né dalle basi, e una pila di riserva vuota si riempie solo con la distribuzione successiva.", "Aprire una nuova base è facoltativo: la pagina dice che il giocatore «può» farlo.", "Vittoria: tallone e riserva vuoti."], "avvisi": ["«apre_colonna_basi» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE.", "«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di riserva da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 100 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 8 in due colonne da 4, in salita per seme fino a 13 carte, con l'Asso dopo il Re; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta scoperta a ogni pila di riserva.\n- Giri del tallone: uno solo.\n- Regole particolari: la prima colonna di basi si apre con la carta più bassa disponibile di ogni seme; la seconda quando la prima ha i 4 semi, nello stesso ordine di semi; una carta che può andare su una base ci va subito.\n\n4. Condizione di vittoria\n- Vittoria: tallone e riserva sono vuoti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nel tallone e nella riserva (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: aprire una nuova base non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di riserva da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 100 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 8 in due colonne da 4, in salita per seme fino a 13 carte, con l'Asso dopo il Re; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta scoperta a ogni pila di riserva.\n- Giri del tallone: uno solo.\n- Regole particolari: la prima colonna di basi si apre con la carta più bassa disponibile di ogni seme; la seconda quando la prima ha i 4 semi, nello stesso ordine di semi; una carta che può andare su una base ci va subito.\n\n4. Condizione di vittoria\n- Vittoria: tallone e riserva sono vuoti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nel tallone e nella riserva (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: aprire una nuova base non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Moojub", "regole_non_esprimibili": [], "titolo": "Moojub", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Aprire una nuova base è facoltativo: la pagina dice che il giocatore «può» farlo.", "modifiche": [["q", "nuova_base", "obbligatoria"]], "frasi": [["Aprire una nuova base è facoltativo: la pagina dice che il giocatore «può» farlo.", "Risposta «No»: aprire una nuova base è obbligatorio."]]}, {"assunzione": "Le carte non si spostano tra le pile di riserva né dalle basi, e una pila di riserva vuota si riempie solo con la distribuzione successiva.", "modifiche": [["cp", "distribuisci", "distribuisci_riporta_basi", {"da": "ogni_pila(zona)", "da_zona": "basi", "effetto": "nessuno", "param": ""}]], "frasi": [["Le carte non si spostano tra le pile di riserva né dalle basi, e una pila di riserva vuota si riempie solo con la distribuzione successiva.", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}], "note": ["Le basi sono 8, due colonne da 4: ogni base contiene 13 carte di un seme.", "Si usano due mazzi (104 carte): il testo dice «one deck», ma la scheda e la categoria indicano un doppio mazzo, e con 52 carte non potrebbe esistere una seconda colonna di basi.", "Vittoria: tallone e riserva vuoti."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 356, "label": "Riserva", "nome": "riserva", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 133, "x": 65, "y": 12}, {"h": 356, "label": "Basi", "nome": "basi", "props": {"n": 8, "n_cols": 2, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 88, "x": 219, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 100, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di riserva da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 100 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 8 in due colonne da 4, in salita per seme fino a 13 carte, con l'Asso dopo il Re; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta scoperta a ogni pila di riserva.\n- Giri del tallone: uno solo.\n- Regole particolari: la prima colonna di basi si apre con la carta più bassa disponibile di ogni seme; la seconda quando la prima ha i 4 semi, nello stesso ordine di semi; una carta che può andare su una base ci va subito.\n\n4. Condizione di vittoria\n- Vittoria: tallone e riserva sono vuoti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nel tallone e nella riserva (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: aprire una nuova base non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Moojub_wiz", "risultato": "carte_in(tallone,riserva)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "obbligatoria", "nome": "riserva_base", "op": "", "param": "sale,stesso_seme,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "apre_colonna_basi", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "nuova_base", "op": "", "param": "4"}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Riserva", "n": 4, "nome": "riserva", "tipo": "colonne"}, {"etichetta": "Basi", "n": 8, "nome": "basi", "sistemate": true, "tipo": "griglia"}]}
