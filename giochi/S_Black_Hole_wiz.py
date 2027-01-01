from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Black_Hole_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 17 mazzetti da 3 carte (51 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: il buco nero al centro, con una carta.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: nel buco nero, su una carta che vale uno in più o in meno, di qualsiasi seme; Asso e Re sono vicini.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono nel buco nero.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste nei mazzetti (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: la carta del buco nero è quella che avanza dalla distribuzione, non per forza un Asso.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 5},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste nei mazzetti", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "buco",
                "tipo": "pila",
                "etichetta": "Buco Nero",
                "sistemate": True
            },
            {
                "nome": "mazzetti",
                "tipo": "colonne",
                "etichetta": "Mazzetti",
                "n": 17
            },
            {
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte nei mazzetti",
                "conta": "carte_rimaste"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Black_Hole_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BlackHoleWiz:
    """Logica di una singola partita a S_Black_Hole_wiz."""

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
        self.buco: list = []  # pila singola
        self.mazzetti: list = [[] for _ in range(17)]  # 17 pile
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # mazzetti: per_pila (3)
        for _i in range(len(self.mazzetti)):
            self.mazzetti[_i].extend(_carte[_pos:_pos + 3])
            _pos += 3
        # buco: n_carte (1)
        self.buco.extend(_carte[_pos:_pos + 1])
        _pos += 1
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_black_hole_wiz",
                    "data": {
                        "buco": list(getattr(self, "buco", [])),
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA nel_buco             ogni_pila(zona)(mazzetti) -> cima(zona)(buco)  SE adiacente_rango_circolare  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(mazzetti)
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

    def _mosse_nel_buco(self, stato) -> list:
        """Mosse legali: nel_buco - ogni_pila(zona)(mazzetti) -> cima(zona)(buco) se adiacente_rango_circolare"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.buco)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1):
                    mosse.append(('nel_buco', _i_da, _k, _i_a))
        return mosse

    def _applica_nel_buco(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.buco.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_nel_buco(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'nel_buco':
            stato = self._applica_nel_buco(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'buco': list(self.buco),
            'mazzetti': [list(_p) for _p in self.mazzetti],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.buco = list(salvato['buco'])
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.buco), tuple(map(tuple, self.mazzetti)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.buco))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(mazzetti)."""
        return sum(len(_p) for _p in self.mazzetti)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (not any(self.mazzetti)) and not (not mosse_totali) and mosse_totali:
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
            if not any(self.mazzetti):  # vittoria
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
    engine = GameEngine(game_class=BlackHoleWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Black_Hole_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.94), max(_sc, 0.78)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── buco (pila) ──
    _buco_x0 = margin_x + int((142 - BB_X) * _sx)
    _buco_y0 = margin_y + int((12 - BB_Y) * _sy)
    _buco_w, _buco_h = int(40 * _sc), int(71 * _sc)
    _buco_dx, _buco_dy = max(_buco_w // 5, CARD_W + 4), 0
    _buco_nc, _buco_dr = 5, 0   # una sola fila
    buco_raw = data.get("buco", [])
    _buco_lst = buco_raw if isinstance(buco_raw, list) else []
    _buco_top = _buco_lst[-1] if _buco_lst else None
    nodi.append({
        "carta":      _buco_top,
        "x":          _buco_x0,
        "y":          _buco_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _buco_top is None,
        "depth":      len(_buco_lst),
        "carte":      len(_buco_lst),   # numero di carte (opzione del tavolo)
    })

    # ── mazzetti (colonne) ──
    _mazzetti_x0 = margin_x + int((12 - BB_X) * _sx)
    _mazzetti_y0 = margin_y + int((104 - BB_Y) * _sy)
    _mazzetti_w, _mazzetti_h = int(296 * _sc), int(263 * _sc)
    _mazzetti_dx, _mazzetti_dy = max(_mazzetti_w // 17, CARD_W + 4), 0
    _mazzetti_nc, _mazzetti_dr = 17, 0   # una sola fila
    mazzetti_raw = data.get("mazzetti", [])
    _mazzetti_lst = mazzetti_raw if isinstance(mazzetti_raw, list) else []
    _mazzetti_cop = data.get("mazzetti_coperte", [0] * len(_mazzetti_lst))
    _mazzetti_sot = data.get("mazzetti_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(17):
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((219 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0
    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte nei mazzetti",
        "valore":     _rimaste_v,
        "x":          _rimaste_x0,
        "y":          _rimaste_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La carta iniziale del Buco Nero è quella che avanza dopo la distribuzione, qualunque sia: la pagina dice che di solito è l'Asso di picche, ma che va bene qualsiasi carta.", "La carta del Buco Nero si distribuisce per ultima (la pagina ammette per prima o per ultima).", "I 17 mazzetti sono disposti su due righe (9 + 8) sotto il Buco Nero: la pagina non descrive in modo preciso la disposizione.", "Tutte le carte dei mazzetti sono scoperte e visibili: la pagina classifica il gioco come «open builder» con ventagli come La Belle Lucie, senza dirlo esplicitamente."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 17 mazzetti da 3 carte (51 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: il buco nero al centro, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: nel buco nero, su una carta che vale uno in più o in meno, di qualsiasi seme; Asso e Re sono vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono nel buco nero.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei mazzetti (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta del buco nero è quella che avanza dalla distribuzione, non per forza un Asso.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 17 mazzetti da 3 carte (51 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: il buco nero al centro, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: nel buco nero, su una carta che vale uno in più o in meno, di qualsiasi seme; Asso e Re sono vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono nel buco nero.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei mazzetti (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta del buco nero è quella che avanza dalla distribuzione, non per forza un Asso.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Black_Hole_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Black Hole (Buco nero)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Tutte le carte dei mazzetti sono scoperte e visibili: la pagina classifica il gioco come «open builder» con ventagli come La Belle Lucie, senza dirlo esplicitamente.", "modifiche": [["d", "mazzetti", {"coperte": "tranne_ultima"}], ["m", "nel_buco", {"effetto": "scopri_sotto"}]], "frasi": [["Tutte le carte dei mazzetti sono scoperte e visibili: la pagina classifica il gioco come «open builder» con ventagli come La Belle Lucie, senza dirlo esplicitamente.", "Risposta «No»: nei mazzetti è scoperta solo la carta in cima."]]}], "note": ["I 17 mazzetti sono disposti su due righe (9 + 8) sotto il Buco Nero: la pagina non descrive in modo preciso la disposizione.", "La carta del Buco Nero si distribuisce per ultima (la pagina ammette per prima o per ultima).", "La carta iniziale del Buco Nero è quella che avanza dopo la distribuzione, qualunque sia: la pagina dice che di solito è l'Asso di picche, ma che va bene qualsiasi carta."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Buco Nero", "nome": "buco", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 142, "y": 12}, {"h": 263, "label": "Mazzetti", "nome": "mazzetti", "props": {"n": 9, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 104}, {"h": 42, "label": "Carte nei mazzetti", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 219, "y": 12}], "distrib": [{"carte": 3, "coperte": "nessuna", "schema": "per_pila", "zona": "mazzetti"}, {"carte": 1, "coperte": "nessuna", "schema": "n_carte", "zona": "buco"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "mazzetti"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste nei mazzetti", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 17 mazzetti da 3 carte (51 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: il buco nero al centro, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: nel buco nero, su una carta che vale uno in più o in meno, di qualsiasi seme; Asso e Re sono vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono nel buco nero.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei mazzetti (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta del buco nero è quella che avanza dalla distribuzione, non per forza un Asso.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Black_Hole_wiz", "risultato": "carte_in(mazzetti)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "buco", "condizione": "adiacente_rango_circolare", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "nel_buco", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 5, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Buco Nero", "nome": "buco", "sistemate": true, "tipo": "pila"}, {"etichetta": "Mazzetti", "n": 17, "nome": "mazzetti", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte nei mazzetti", "nome": "rimaste", "tipo": "contatore"}]}
