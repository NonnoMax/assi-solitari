from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Giza_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto), e 8 colonne da 3 carte (24 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: carte eliminate, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e l'ultima di ogni colonna.\n"
        "- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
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
                "nome": "piramide",
                "tipo": "piramide",
                "etichetta": "Piramide"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 8
            },
            {
                "nome": "scarti",
                "tipo": "scarti",
                "etichetta": "Eliminate"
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
    "id": "analizzatore/S_Giza_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class GizaWiz:
    """Logica di una singola partita a S_Giza_wiz."""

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
        self.piramide: list = []  # lista di liste [piramide]
        self.colonne: list = [[] for _ in range(8)]  # 8 pile
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # piramide: piramide (7)
        for _r in range(1, 7 + 1):  # riga _r con _r carte
            self.piramide.append(list(_carte[_pos:_pos + _r]))
            _pos += _r
        # colonne: per_pila (3)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 3])
            _pos += 3
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_giza_wiz",
                    "data": {
                        "piramide": [list(riga) for riga in getattr(self, "piramide", [])],
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "scarti": list(getattr(self, "scarti", [])),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA elimina_re_piramide  esposta(zona)(piramide) -> fuori_gioco(scarti)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA elimina_re_colonne   ogni_pila(zona)(colonne) -> fuori_gioco(scarti)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA elimina_coppia       coppia(zona)(piramide,colonne) -> fuori_gioco(scarti)  SE somma_target  PAR 13  EFF nessuno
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

    @staticmethod
    def _libera_piramide(piramide, r, c) -> bool:
        # Libera: nell'ultima riga, o con i due posti sotto (r+1, c) e (r+1, c+1) vuoti.
        if r + 1 >= len(piramide):
            return True
        sotto = piramide[r + 1]
        return sotto[c] is None and sotto[c + 1] is None

    def _mosse_elimina_re_piramide(self, stato) -> list:
        """Mosse legali: elimina_re_piramide - esposta(zona)(piramide) -> fuori_gioco(scarti)"""
        mosse = []
        _sorgenti = [(_r, _riga, _c) for _r, _riga in enumerate(self.piramide)
                     for _c in range(len(_riga))
                     if _riga[_c] is not None and self._libera_piramide(self.piramide, _r, _c)]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None
                if _da_carta[0] in ('K',):
                    mosse.append(('elimina_re_piramide', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_elimina_re_piramide(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.piramide[_i_da]
        _carte = [_pila_da[_j]]
        _pila_da[_j] = None  # il posto resta vuoto: si liberano le carte sopra
        self.scarti.extend(_carte)
        return stato

    def _mosse_elimina_re_colonne(self, stato) -> list:
        """Mosse legali: elimina_re_colonne - ogni_pila(zona)(colonne) -> fuori_gioco(scarti) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('K',):
                    mosse.append(('elimina_re_colonne', _i_da, _k, _i_a))
        return mosse

    def _applica_elimina_re_colonne(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti.extend(_carte)
        return stato

    def _mosse_elimina_coppia(self, stato) -> list:
        """Mosse legali: elimina_coppia - coppia(piramide, colonne) fuori dal gioco se somma_target"""
        _libere = []  # (posto, carta) delle carte libere
        for _r, _riga in enumerate(self.piramide):
            for _c, _x in enumerate(_riga):
                if _x is not None and self._libera_piramide(self.piramide, _r, _c):
                    _libere.append((('piramide', _r, _c), _x))
        for _i, _p in enumerate(self.colonne):
            if _p:
                _libere.append((('colonne', _i, -1), _p[-1]))
        _libere = [_x for _x in _libere if self._rango(_x[1]) < 13]
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if sum(self._rango(_c) for _c in _g) == 13:
                        mosse.append(('elimina_coppia', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_elimina_coppia(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            if _z in ('piramide',):  # nella piramide il posto resta vuoto
                self.scarti.append(_pila[_pos])
                _pila[_pos] = None
                continue
            self.scarti.append(_pila.pop(_pos))
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_elimina_re_piramide(stato)
        mosse += self._mosse_elimina_re_colonne(stato)
        mosse += self._mosse_elimina_coppia(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'elimina_re_piramide':
            stato = self._applica_elimina_re_piramide(stato, mossa)
        elif tipo == 'elimina_re_colonne':
            stato = self._applica_elimina_re_colonne(stato, mossa)
        elif tipo == 'elimina_coppia':
            stato = self._applica_elimina_coppia(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'piramide': [list(_p) for _p in self.piramide],
            'colonne': [list(_p) for _p in self.colonne],
            'scarti': list(self.scarti),
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.piramide = [list(_p) for _p in salvato['piramide']]
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.scarti = list(salvato['scarti'])
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.piramide)), tuple(map(tuple, self.colonne)), tuple(self.scarti), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti))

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
    engine = GameEngine(game_class=GizaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Giza_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 17, 12, 295, 348
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.38)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── piramide (piramide) ──
    _piramide_x0 = margin_x + int((56 - BB_X) * _sx)
    _piramide_y0 = margin_y + int((12 - BB_Y) * _sy)
    _piramide_w, _piramide_h = int(207 * _sc), int(195 * _sc)
    _piramide_dx, _piramide_dy = max(_piramide_w // 5, CARD_W + 4), 0
    _piramide_nc, _piramide_dr = 5, 0   # una sola fila
    piramide_raw = data.get("piramide", [])
    # -- piramide (piramide): struttura triangolare --
    _piramide_lst = piramide_raw if isinstance(piramide_raw, list) else []
    _piramide_nr = max((len(_r) for _r in _piramide_lst), default=1)   # carte della fila più larga
    _piramide_px = max(CARD_W // 2, min(col_w, (width - _piramide_x0 - margin_x - CARD_W) // max(1, _piramide_nr - 1)))
    _piramide_py = CARD_H // 2
    for _r, _riga in enumerate(_piramide_lst):
        _xr = _piramide_x0 + (_piramide_nr - len(_riga)) * _piramide_px // 2   # fila centrata
        for _c, _carta in enumerate(_riga):
            nodi.append({
                "carta":    _carta if _carta is not None else None,
                "x":        _xr + _c * _piramide_px,
                "y":        _piramide_y0 + _r * _piramide_py,
                "visibile": _carta is not None,
                "vuoto":    _carta is None,
                "riga":     _r,
                "col":      _c,
                "depth":    0,
            })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((26 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((218 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(266 * _sc), int(142 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 8, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 8, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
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

    # ── scarti (scarti) ──
    _scarti_x0 = margin_x + int((272 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((29 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(71 * _sc)
    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0
    _scarti_nc, _scarti_dr = 5, 0   # una sola fila
    scarti_raw = data.get("scarti", [])
    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []
    _scarti_top = _scarti_lst[-1] if _scarti_lst else None
    nodi.append({
        "carta":      _scarti_top,
        "x":          _scarti_x0,
        "y":          _scarti_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scarti_top is None,
        "depth":      len(_scarti_lst),
        "carte":      len(_scarti_lst),   # numero di carte (opzione del tavolo)
    })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((17 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((29 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Tutte le carte sono distribuite scoperte fin dall'inizio, sia nella piramide che nelle colonne (come ideato da Michael Keller per rendere il gioco a perfetta informazione).", "La vittoria si ottiene eliminando tutte le 52 carte dal tavolo.", "Entrambe le carte che formano una coppia a somma 13 devono essere già completamente esposte per poter essere rimosse."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto), e 8 colonne da 3 carte (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e l'ultima di ogni colonna.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto), e 8 colonne da 3 carte (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e l'ultima di ogni colonna.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Pyramid_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Giza", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Tutte le carte sono distribuite scoperte fin dall'inizio, sia nella piramide che nelle colonne (come ideato da Michael Keller per rendere il gioco a perfetta informazione).", "modifiche": [["d", "colonne", {"coperte": "tranne_ultima"}], ["m", "elimina_re_colonne", {"effetto": "scopri_sotto"}], ["m", "elimina_coppia", {"effetto": "scopri_sotto"}]], "frasi": [["Tutte le carte sono distribuite scoperte fin dall'inizio, sia nella piramide che nelle colonne (come ideato da Michael Keller per rendere il gioco a perfetta informazione).", "Risposta «No»: nelle colonne è scoperta solo la carta in cima."]]}], "note": ["La vittoria si ottiene eliminando tutte le 52 carte dal tavolo."]}, "builder_originale": null, "designer": [{"h": 195, "label": "Piramide", "nome": "piramide", "props": {"n_righe": 4, "tipo_zona": "piramide"}, "tipo": "piramide", "w": 207, "x": 56, "y": 12}, {"h": 142, "label": "Colonne", "nome": "colonne", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 266, "x": 26, "y": 218}, {"h": 71, "label": "Eliminate", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 272, "y": 29}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 17, "y": 29}], "distrib": [{"carte": 7, "coperte": "nessuna", "schema": "piramide", "zona": "piramide"}, {"carte": 3, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto), e 8 colonne da 3 carte (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e l'ultima di ogni colonna.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Giza_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scarti", "condizione": "valori_elenco", "condizione2": "sempre", "da": "esposta(zona)", "da_zona": "piramide", "effetto": "nessuno", "nome": "elimina_re_piramide", "op": "", "param": "K"}, {"a": "fuori_gioco", "a_zona": "scarti", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "elimina_re_colonne", "op": "", "param": "K"}, {"a": "fuori_gioco", "a_zona": "scarti", "condizione": "somma_target", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "piramide,colonne", "effetto": "nessuno", "nome": "elimina_coppia", "op": "", "param": "13"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Piramide", "nome": "piramide", "tipo": "piramide"}, {"etichetta": "Colonne", "n": 8, "nome": "colonne", "tipo": "colonne"}, {"etichetta": "Eliminate", "nome": "scarti", "tipo": "scarti"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
