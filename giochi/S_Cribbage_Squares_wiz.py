from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Cribbage_Squares_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: quello del cribbage: l'Asso vale 1, le figure 10.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 posti in quadrato 4×4, vuoti.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo.\n"
        "- Altre zone: posto per la carta comune, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta girata va in un posto vuoto vicino a una carta già posata, anche in diagonale; poi non si muove più.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: la prima carta va in un posto qualsiasi.\n"
        "- Uso del tallone: si gira una carta alla volta, 16 per il quadrato e una carta comune.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: ogni riga e ogni colonna, con la carta comune, è una mano: 2 punti per ogni somma di 15 e per ogni coppia, uno per carta nelle scale, 4 o 5 per il colore, 1 per il Fante del seme della carta comune; 2 punti in tutto se la carta comune è un Fante.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: i punti sono almeno 61.\n"
        "- Sconfitta: a quadrato pieno i punti sono meno di 61.\n"
        "- Risultato: punti che mancano a 61 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 1},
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
                "nome": "griglia",
                "tipo": "griglia",
                "etichetta": "Griglia",
                "n": 16
            },
            {
                "nome": "starter",
                "tipo": "pila",
                "etichetta": "Starter"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Cribbage_Squares_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CribbageSquaresWiz:
    """Logica di una singola partita a S_Cribbage_Squares_wiz."""

    SOGLIA = 61  # punti che servono per vincere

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
        self.griglia: list = [[] for _ in range(16)]  # 16 pile
        self.starter: list = []  # pila singola
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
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
                    "type": "s_cribbage_squares_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "griglia": [list(c) for c in getattr(self, "griglia", [])],
                        "starter": list(getattr(self, "starter", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA posa                 cima(zona)(tallone) -> ogni_pila(zona)(griglia)  SE zona_vuota  EFF nessuno
    # MOSSA gira_starter         cima(zona)(tallone) -> cima(zona)(starter)  SE zona_vuota e nessuna_altra_mossa  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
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

    def _mosse_posa(self, stato) -> list:
        """Mosse legali: posa - cima(zona)(tallone) -> ogni_pila(zona)(griglia) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.griglia))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('posa', _i_da, _k, _i_a))
        return mosse

    def _applica_posa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.griglia[_i_a].extend(_carte)
        return stato

    def _ammesse_posa(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _vicina(_i):  # il posto tocca una carta già posata
            _g = self.griglia
            return not any(_g) or any(_g[_j] for _j in range(len(_g)) if _j != _i
                                     and abs(_j // 4 - _i // 4) <= 1 and abs(_j % 4 - _i % 4) <= 1)

        return [_m for _m in mosse
                if _vicina(_m[3])]

    def _mosse_gira_starter(self, stato) -> list:
        """Mosse legali: gira_starter - cima(zona)(tallone) -> cima(zona)(starter) se zona_vuota e nessuna_altra_mossa"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.starter)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (True):
                    mosse.append(('gira_starter', _i_da, _k, _i_a))
        return mosse

    def _applica_gira_starter(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.starter.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_posa(self._mosse_posa(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_gira_starter(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'posa':
            stato = self._applica_posa(stato, mossa)
        elif tipo == 'gira_starter':
            stato = self._applica_gira_starter(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'griglia': [list(_p) for _p in self.griglia],
            'starter': list(self.starter),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.griglia = [list(_p) for _p in salvato['griglia']]
        self.starter = list(salvato['starter'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.griglia)), tuple(self.starter),)

    def _linee(self, griglia) -> list:
        """Carte di ogni riga e di ogni colonna della griglia quadrata."""
        n = round(len(griglia) ** 0.5)
        posti = [range(r * n, r * n + n) for r in range(n)] + [range(c, n * n, n) for c in range(n)]
        return [[griglia[i][-1] for i in linea if griglia[i]] for linea in posti]

    def _punti_cribbage(self, griglia, starter) -> int:
        """Punti del cribbage di righe e colonne, ciascuna con lo starter."""
        extra = list(starter[-1:])
        totale = 2 if extra and self._rango(extra[0]) == 11 else 0
        for linea in self._linee(griglia):
            mano = linea + extra
            valori = [min(self._rango(c), 10) for c in mano]
            for k in range(2, len(mano) + 1):
                totale += 2 * sum(sum(g) == 15 for g in itertools.combinations(valori, k))
            totale += 2 * sum(a[0] == b[0] for a, b in itertools.combinations(mano, 2))
            ranghi = [self._rango(c) for c in mano]
            for k in range(len(mano), 2, -1):  # solo le scale più lunghe
                scale = sum(sorted(g) == list(range(min(g), min(g) + k))
                            for g in itertools.combinations(ranghi, k))
                if scale:
                    totale += k * scale
                    break
            if len(linea) == 4 and len({c[1] for c in linea}) == 1:
                totale += 5 if extra and extra[0][1] == linea[0][1] else 4
            totale += sum(1 for c in linea if extra and self._rango(c) == 11 and c[1] == extra[0][1])
        return totale

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: punti_cribbage(griglia:61,starter:1)."""
        return max(0, self.SOGLIA - self._punti_cribbage(self.griglia, self.starter))

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (False) and not (not mosse_totali) and mosse_totali:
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
            if False:  # vittoria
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
    engine = GameEngine(game_class=CribbageSquaresWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Cribbage_Squares_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 17, 19, 283, 341
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.25), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((17 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((29 - BB_Y) * _sy)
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

    # ── griglia (griglia) ──
    _griglia_x0 = margin_x + int((77 - BB_X) * _sx)
    _griglia_y0 = margin_y + int((19 - BB_Y) * _sy)
    _griglia_w, _griglia_h = int(165 * _sc), int(341 * _sc)
    _griglia_nc = 4   # pile per riga
    _griglia_dx, _griglia_dy = max(_griglia_w // _griglia_nc, CARD_W + 4), 0
    _griglia_dr = max(_griglia_h // 4, CARD_H + 4)   # passo tra le righe
    griglia_raw = data.get("griglia", [])
    _griglia_lst = griglia_raw if isinstance(griglia_raw, list) else []
    for _ci in range(16):
        _col = _griglia_lst[_ci] if _ci < len(_griglia_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _griglia_x0 + (_ci % _griglia_nc) * _griglia_dx,
            "y":          _griglia_y0 + (_ci // _griglia_nc) * _griglia_dr + _ci * _griglia_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── starter (pila) ──
    _starter_x0 = margin_x + int((260 - BB_X) * _sx)
    _starter_y0 = margin_y + int((29 - BB_Y) * _sy)
    _starter_w, _starter_h = int(40 * _sc), int(78 * _sc)
    _starter_dx, _starter_dy = max(_starter_w // 5, CARD_W + 4), 0
    _starter_nc, _starter_dr = 5, 0   # una sola fila
    starter_raw = data.get("starter", [])
    _starter_lst = starter_raw if isinstance(starter_raw, list) else []
    _starter_top = _starter_lst[-1] if _starter_lst else None
    nodi.append({
        "carta":      _starter_top,
        "x":          _starter_x0,
        "y":          _starter_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _starter_top is None,
        "depth":      len(_starter_lst),
        "carte":      len(_starter_lst),   # numero di carte (opzione del tavolo)
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La prima carta può andare in qualsiasi posto della griglia: la pagina chiede solo che le carte tocchino quelle già posate.", "Le carte si girano e si posano una alla volta, senza vedere le successive (versione base; la variante «open» mostra tutte le 17 carte in anticipo).", "Soglia di vittoria di 61 punti: la pagina la attribuisce a «The Complete Book of Solitaire and Patience Games», mentre altrove indica come scopo il punteggio più alto possibile.", "His nobs vale per un Jack tra le quattro carte della riga o colonna, dello stesso seme dello starter; his heels si conta una sola volta sul totale.", "Il colore richiede le quattro carte della griglia dello stesso seme; lo starter dello stesso seme aggiunge un punto.", "Le varianti con una o due riserve da 5 carte non sono considerate.", "Il risultato è il numero di punti che mancano alla soglia (0 = vittoria). Il look-ahead non sceglie i posti in base ai punti."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del cribbage: l'Asso vale 1, le figure 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato 4×4, vuoti.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: posto per la carta comune, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta girata va in un posto vuoto vicino a una carta già posata, anche in diagonale; poi non si muove più.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la prima carta va in un posto qualsiasi.\n- Uso del tallone: si gira una carta alla volta, 16 per il quadrato e una carta comune.\n- Giri del tallone: non applicabile.\n- Regole particolari: ogni riga e ogni colonna, con la carta comune, è una mano: 2 punti per ogni somma di 15 e per ogni coppia, uno per carta nelle scale, 4 o 5 per il colore, 1 per il Fante del seme della carta comune; 2 punti in tutto se la carta comune è un Fante.\n\n4. Condizione di vittoria\n- Vittoria: i punti sono almeno 61.\n- Sconfitta: a quadrato pieno i punti sono meno di 61.\n- Risultato: punti che mancano a 61 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del cribbage: l'Asso vale 1, le figure 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato 4×4, vuoti.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: posto per la carta comune, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta girata va in un posto vuoto vicino a una carta già posata, anche in diagonale; poi non si muove più.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la prima carta va in un posto qualsiasi.\n- Uso del tallone: si gira una carta alla volta, 16 per il quadrato e una carta comune.\n- Giri del tallone: non applicabile.\n- Regole particolari: ogni riga e ogni colonna, con la carta comune, è una mano: 2 punti per ogni somma di 15 e per ogni coppia, uno per carta nelle scale, 4 o 5 per il colore, 1 per il Fante del seme della carta comune; 2 punti in tutto se la carta comune è un Fante.\n\n4. Condizione di vittoria\n- Vittoria: i punti sono almeno 61.\n- Sconfitta: a quadrato pieno i punti sono meno di 61.\n- Risultato: punti che mancano a 61 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Cribbage_Squares", "regole_non_esprimibili": [], "titolo": "Cribbage Squares", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La prima carta può andare in qualsiasi posto della griglia: la pagina chiede solo che le carte tocchino quelle già posate.", "modifiche": [["-v", "posa", "vicina"]], "frasi": [["La prima carta può andare in qualsiasi posto della griglia: la pagina chiede solo che le carte tocchino quelle già posate.", "Risposta «No»: la prima carta va dove serve, ma le altre possono andare in qualsiasi posto."]]}], "note": ["Il risultato è il numero di punti che mancano alla soglia (0 = vittoria). Il look-ahead non sceglie i posti in base ai punti.", "Le carte si girano e si posano una alla volta, senza vedere le successive (versione base; la variante «open» mostra tutte le 17 carte in anticipo).", "Le varianti con una o due riserve da 5 carte non sono considerate."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 17, "y": 29}, {"h": 341, "label": "Griglia", "nome": "griglia", "props": {"n": 16, "n_cols": 4, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 165, "x": 77, "y": 19}, {"h": 78, "label": "Starter", "nome": "starter", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 260, "y": 29}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del cribbage: l'Asso vale 1, le figure 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato 4×4, vuoti.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: posto per la carta comune, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta girata va in un posto vuoto vicino a una carta già posata, anche in diagonale; poi non si muove più.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la prima carta va in un posto qualsiasi.\n- Uso del tallone: si gira una carta alla volta, 16 per il quadrato e una carta comune.\n- Giri del tallone: non applicabile.\n- Regole particolari: ogni riga e ogni colonna, con la carta comune, è una mano: 2 punti per ogni somma di 15 e per ogni coppia, uno per carta nelle scale, 4 o 5 per il colore, 1 per il Fante del seme della carta comune; 2 punti in tutto se la carta comune è un Fante.\n\n4. Condizione di vittoria\n- Vittoria: i punti sono almeno 61.\n- Sconfitta: a quadrato pieno i punti sono meno di 61.\n- Risultato: punti che mancano a 61 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Cribbage_Squares_wiz", "risultato": "punti_cribbage(griglia:61,starter:1)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "griglia", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "posa", "op": "", "param": "| vicina:4"}, {"a": "cima(zona)", "a_zona": "starter", "condizione": "zona_vuota", "condizione2": "nessuna_altra_mossa", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira_starter", "op": "e", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 1, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Griglia", "n": 16, "nome": "griglia", "tipo": "griglia"}, {"etichetta": "Starter", "nome": "starter", "tipo": "pila"}]}
