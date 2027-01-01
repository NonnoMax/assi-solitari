from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Simple_Simon_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 10 colonne, da sinistra 8, 8, 8, 7, 6, 5, 4, 3, 2 e 1 carte (52 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: pila delle sequenze complete, vuota.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna.\n"
        "- Eliminazioni: una sequenza completa per seme, dal Re all'Asso, esce dal gioco.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: sulle colonne in discesa, di qualsiasi seme.\n"
        "- Gruppi di carte: sequenze ordinate dello stesso seme, intere o in parte, da una colonna all'altra.\n"
        "- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 4 sequenze complete sono uscite.\n"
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
                "nome": "completate",
                "tipo": "scarti",
                "etichetta": "Basi (serie completate)"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 10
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
    "id": "analizzatore/S_Simple_Simon_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SimpleSimonWiz:
    """Logica di una singola partita a S_Simple_Simon_wiz."""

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
        self.completate: list = []  # pila singola (carte uscite dal gioco)
        self.colonne: list = [[] for _ in range(10)]  # 10 pile
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: a_giro (10)
        for _i in range(10):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 10
        # colonne: a_giro (9)
        for _i in range(9):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 9
        # colonne: a_giro (8)
        for _i in range(8):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 8
        # colonne: a_giro (7)
        for _i in range(7):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 7
        # colonne: a_giro (6)
        for _i in range(6):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 6
        # colonne: a_giro (5)
        for _i in range(5):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 5
        # colonne: a_giro (4)
        for _i in range(4):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 4
        # colonne: a_giro (3)
        for _i in range(3):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 3
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_simple_simon_wiz",
                    "data": {
                        "completate": list(getattr(self, "completate", [])),
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA sequenza             sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE scende_seq_stesso_seme o zona_vuota  PAR tutte  EFF rimuovi_sequenza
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

    def _rimuovi_sequenza(self, pila: list, coperte: int = 0) -> int:
        # Se la pila finisce con una sequenza completa scoperta (dal Re all'Asso,
        # stesso seme) la toglie: esce dal gioco. Restituisce le carte tolte.
        n = len(self.VALORI)
        if len(pila) - n < coperte or len(pila) < n:
            return 0
        coda = pila[-n:]
        if all(c[1] == coda[0][1] for c in coda) and \
                [self._rango(c) for c in coda] == list(range(n, 0, -1)):
            del pila[-n:]
            self.completate.extend(coda)
            return n
        return 0

    def _ordinata_sequenza(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) - 1) for _j in range(len(_s) - 1))

    def _mosse_sequenza(self, stato) -> list:
        """Mosse legali: sequenza - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se scende_seq_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.colonne)
                     for _j in range(0, len(_p))
                     if self._ordinata_sequenza(_p[_j:])]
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
                if (_a_carta is not None and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('sequenza', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        if self._rimuovi_sequenza(self.colonne[_i_a], 0):  # sequenza completa: esce dal gioco
            pass
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_sequenza(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'sequenza':
            stato = self._applica_sequenza(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'completate': list(self.completate),
            'colonne': [list(_p) for _p in self.colonne],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.completate = list(salvato['completate'])
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.completate), tuple(map(tuple, self.colonne)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.completate))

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
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.colonne):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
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
    engine = GameEngine(game_class=SimpleSimonWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Simple_Simon_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 297, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.81)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── completate (scarti) ──
    _completate_x0 = margin_x + int((269 - BB_X) * _sx)
    _completate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _completate_w, _completate_h = int(40 * _sc), int(64 * _sc)
    _completate_dx, _completate_dy = max(_completate_w // 5, CARD_W + 4), 0
    _completate_nc, _completate_dr = 5, 0   # una sola fila
    completate_raw = data.get("completate", [])
    _completate_lst = completate_raw if isinstance(completate_raw, list) else []
    _completate_top = _completate_lst[-1] if _completate_lst else None
    nodi.append({
        "carta":      _completate_top,
        "x":          _completate_x0,
        "y":          _completate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _completate_top is None,
        "depth":      len(_completate_lst),
        "carte":      len(_completate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((101 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(296 * _sc), int(267 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 10, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 10, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(10):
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
    _rimaste_x0 = margin_x + int((145 - BB_X) * _sx)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Tutte le carte sono scoperte: la pagina dice che sono distribuite «rivolte verso il giocatore».", "La distribuzione è fatta a giri successivi (10, 9, 8, 7, 6, 5, 4 e 3 carte, sempre dalla prima colonna): dà colonne da 8, 8, 8, 7, 6, 5, 4, 3, 2, 1. La pagina indica solo le lunghezze, non l'ordine in cui si danno le carte.", "Su una carta si può posare una carta di qualsiasi seme che vale un punto in meno. Non c'è giro dal Re all'Asso.", "Si può spostare anche solo una parte finale di una sequenza dello stesso seme, senza limiti di lunghezza.", "In una colonna vuota va una carta o una sequenza dello stesso seme. Le sequenze di semi misti si spostano solo un blocco alla volta, come alcune versioni descritte dalla pagina richiedono al giocatore.", "La serie completa dal Re all'Asso va nelle basi automaticamente: la pagina dice solo che «può» essere spostata.", "Sconfitta: nessuna mossa che porti a una posizione nuova (la pagina non la definisce).", "La pagina non dice dove stanno le basi sul tavolo: sono in alto a destra."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 colonne, da sinistra 8, 8, 8, 7, 6, 5, 4, 3, 2 e 1 carte (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: pila delle sequenze complete, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: una sequenza completa per seme, dal Re all'Asso, esce dal gioco.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa, di qualsiasi seme.\n- Gruppi di carte: sequenze ordinate dello stesso seme, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 4 sequenze complete sono uscite.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 colonne, da sinistra 8, 8, 8, 7, 6, 5, 4, 3, 2 e 1 carte (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: pila delle sequenze complete, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: una sequenza completa per seme, dal Re all'Asso, esce dal gioco.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa, di qualsiasi seme.\n- Gruppi di carte: sequenze ordinate dello stesso seme, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 4 sequenze complete sono uscite.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Simple_Simon_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Simple Simon", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La distribuzione è fatta a giri successivi (10, 9, 8, 7, 6, 5, 4 e 3 carte, sempre dalla prima colonna): dà colonne da 8, 8, 8, 7, 6, 5, 4, 3, 2, 1. La pagina indica solo le lunghezze, non l'ordine in cui si danno le carte.", "La pagina non dice dove stanno le basi sul tavolo: sono in alto a destra.", "Sconfitta: nessuna mossa che porti a una posizione nuova (la pagina non la definisce).", "Tutte le carte sono scoperte: la pagina dice che sono distribuite «rivolte verso il giocatore»."], "alternative": [{"assunzione": "Si può spostare anche solo una parte finale di una sequenza dello stesso seme, senza limiti di lunghezza.", "modifiche": [["m", "sequenza", {"param": ""}]], "frasi": [["Si può spostare anche solo una parte finale di una sequenza dello stesso seme, senza limiti di lunghezza.", "Risposta «No»: una sequenza dello stesso seme si sposta solo per intero."]]}]}, "builder_originale": null, "designer": [{"h": 64, "label": "Basi (serie completate)", "nome": "completate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 269, "y": 12}, {"h": 267, "label": "Colonne", "nome": "colonne", "props": {"n": 10, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 101}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 145, "y": 12}], "distrib": [{"carte": 10, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}, {"carte": 9, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}, {"carte": 8, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}, {"carte": 7, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}, {"carte": 6, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}, {"carte": 5, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}, {"carte": 4, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}, {"carte": 3, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 colonne, da sinistra 8, 8, 8, 7, 6, 5, 4, 3, 2 e 1 carte (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: pila delle sequenze complete, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: una sequenza completa per seme, dal Re all'Asso, esce dal gioco.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa, di qualsiasi seme.\n- Gruppi di carte: sequenze ordinate dello stesso seme, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 4 sequenze complete sono uscite.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Simple_Simon_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende_seq_stesso_seme", "condizione2": "zona_vuota", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "rimuovi_sequenza", "nome": "sequenza", "op": "o", "param": "tutte"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi (serie completate)", "nome": "completate", "tipo": "scarti"}, {"etichetta": "Colonne", "n": 10, "nome": "colonne", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
