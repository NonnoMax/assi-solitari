from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Eighteens_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 posti con una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 40 carte coperte.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle sul tavolo.\n"
        "- Eliminazioni: gli Assi da soli; una figura con tre carte numerali di valore diverso che insieme fanno 18.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito dal tallone, finché ce n'è.\n"
        "- Uso del tallone: serve solo a riempire i posti vuoti.\n"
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
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "colonne",
                "tipo": "griglia",
                "etichetta": "Tableau",
                "n": 12
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Eighteens_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class EighteensWiz:
    """Logica di una singola partita a S_Eighteens_wiz."""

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
        self.tallone: list = []  # pila singola
        self.colonne: list = [[] for _ in range(12)]  # 12 pile
        self._uscite: list = []  # carte uscite dal gioco (eliminate)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: per_pila (1)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_eighteens_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi               cima(zona)(tallone) -> ogni_pila(zona)(colonne)  SE zona_vuota  EFF obbligatoria
    # MOSSA elimina_asso         ogni_pila(zona)(colonne) -> fuori_gioco()  SE valori_elenco  PAR 1  EFF nessuno
    # MOSSA elimina_gruppo_18    gruppo(zona)(colonne) -> fuori_gioco()  SE sempre  EFF nessuno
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
        """Mosse legali: riempi - cima(zona)(tallone) -> ogni_pila(zona)(colonne) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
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
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_elimina_asso(self, stato) -> list:
        """Mosse legali: elimina_asso - ogni_pila(zona)(colonne) -> fuori_gioco(zona_a) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self._uscite)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('1',):
                    mosse.append(('elimina_asso', _i_da, _k, _i_a))
        return mosse

    def _applica_elimina_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self._uscite.extend(_carte)
        return stato

    def _mosse_elimina_gruppo_18(self, stato) -> list:
        """Mosse legali: elimina_gruppo_18 - gruppo(colonne) fuori dal gioco se sempre"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.colonne):
            if _p:
                _libere.append((('colonne', _i, -1), _p[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        # Con sole condizioni di valore o seme il gruppo è formato da tutte
        # le carte libere uguali.
        for _parte in _parti.values():
            for _n in (4,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if True:
                        mosse.append(('elimina_gruppo_18', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_elimina_gruppo_18(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self._uscite.append(_pila.pop(_pos))
        return stato

    def _ammesse_elimina_gruppo_18(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _carte(_posti):
            return [(getattr(self, _z) if _i is None else getattr(self, _z)[_i])[_pos]
                    for _z, _i, _pos in _posti]

        def _una_figura(_posti):  # una figura e carte diverse che sommano il numero
            _r = [self._rango(_c) for _c in _carte(_posti)]
            _n = [_v for _v in _r if _v <= 10]
            return len(_r) - len(_n) == 1 and len(set(_n)) == len(_n) and sum(_n) == 18

        return [_m for _m in mosse
                if _una_figura(_m[1])]

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_elimina_asso(stato)
        mosse += self._ammesse_elimina_gruppo_18(self._mosse_elimina_gruppo_18(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi':
            stato = self._applica_riempi(stato, mossa)
        elif tipo == 'elimina_asso':
            stato = self._applica_elimina_asso(stato, mossa)
        elif tipo == 'elimina_gruppo_18':
            stato = self._applica_elimina_gruppo_18(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'colonne': [list(_p) for _p in self.colonne],
            '_uscite': list(self._uscite),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self._uscite = list(salvato['_uscite'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.colonne)), tuple(self._uscite),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self._uscite))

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
    engine = GameEngine(game_class=EighteensWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Eighteens_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 26, 47, 267, 267
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.2), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((26 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((47 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(89 * _sc)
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

    # ── colonne (griglia) ──
    _colonne_x0 = margin_x + int((86 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((47 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(207 * _sc), int(267 * _sc)
    _colonne_nc = 6   # pile per riga
    _colonne_dx, _colonne_dy = max(_colonne_w // _colonne_nc, CARD_W + 4), 0
    _colonne_dr = max(_colonne_h // 2, CARD_H + 4)   # passo tra le righe
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    for _ci in range(12):
        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx,
            "y":          _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr + _ci * _colonne_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Sconfitta impostata su nessuna_mossa poiché la fonte non esplicita la condizione di perdita oltre al non riuscire a rimuovere tutte le carte."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: gli Assi da soli; una figura con tre carte numerali di valore diverso che insieme fanno 18.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, finché ce n'è.\n- Uso del tallone: serve solo a riempire i posti vuoti.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: gli Assi da soli; una figura con tre carte numerali di valore diverso che insieme fanno 18.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, finché ce n'è.\n- Uso del tallone: serve solo a riempire i posti vuoti.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://politaire.com/help/eighteens", "regole_non_esprimibili": [], "titolo": "Eighteens", "verifiche": [{"accettata": true, "nota": ""}], "note": ["Sconfitta impostata su nessuna_mossa poiché la fonte non esplicita la condizione di perdita oltre al non riuscire a rimuovere tutte le carte."]}, "builder_originale": null, "designer": [{"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 26, "y": 47}, {"h": 267, "label": "Tableau", "nome": "colonne", "props": {"n": 12, "n_cols": 6, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 207, "x": 86, "y": 47}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: gli Assi da soli; una figura con tre carte numerali di valore diverso che insieme fanno 18.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, finché ce n'è.\n- Uso del tallone: serve solo a riempire i posti vuoti.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Eighteens_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi", "op": "", "param": ""}, {"a": "fuori_gioco", "a_zona": "", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "elimina_asso", "op": "", "param": "1"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "sempre", "condizione2": "sempre", "da": "gruppo(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "elimina_gruppo_18", "op": "", "param": "| di:4, figura_e_somma:18"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Tableau", "n": 12, "nome": "colonne", "tipo": "griglia"}]}
