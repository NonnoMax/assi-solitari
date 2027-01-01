from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Cribbage_Solitaire_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: quello del cribbage: l'Asso vale 1, le figure 10.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: due mani da 6 carte (12 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 40 carte coperte.\n"
        "- Altre zone: la terza mano (crib) e le carte già contate, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle delle due mani.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: due carte di ogni mano vanno nel crib.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: preparato il crib, si gira una carta comune che vale per le due mani e per il crib; poi si danno altre 12 carte.\n"
        "- Giri del tallone: uno solo, in quattro distribuzioni.\n"
        "- Regole particolari: punti del cribbage: 2 per ogni somma di 15 e per ogni coppia, uno per carta nelle scale, 4 o 5 per il colore, 1 per il Fante del seme della carta comune, 2 se la carta comune è un Fante.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: in quattro distribuzioni si fanno almeno 101 punti.\n"
        "- Sconfitta: dopo quattro distribuzioni i punti sono meno di 101.\n"
        "- Risultato: punti che mancano a 101 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: la soglia, che si potrebbe scegliere fra 101 e 121, è fissata a 101.\n"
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
                "nome": "crib",
                "tipo": "pila",
                "etichetta": "Crib"
            },
            {
                "nome": "mano1",
                "tipo": "pila",
                "etichetta": "Prima mano"
            },
            {
                "nome": "mano2",
                "tipo": "pila",
                "etichetta": "Seconda mano"
            },
            {
                "nome": "punti",
                "tipo": "contatore",
                "etichetta": "Punti"
            },
            {
                "nome": "usate",
                "tipo": "scarti",
                "etichetta": "Carte contate"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Cribbage_Solitaire_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CribbageSolitaireWiz:
    """Logica di una singola partita a S_Cribbage_Solitaire_wiz."""

    SOGLIA = 101  # punti che servono per vincere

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
        self.crib: list = []  # pila singola
        self.mano1: list = []  # pila singola
        self.mano2: list = []  # pila singola
        self.punti: int = 0  # contatore
        self.usate: list = []  # pila singola (carte uscite dal gioco)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # mano1: n_carte (6)
        self.mano1.extend(_carte[_pos:_pos + 6])
        _pos += 6
        # mano2: n_carte (6)
        self.mano2.extend(_carte[_pos:_pos + 6])
        _pos += 6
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
                    "type": "s_cribbage_solitaire_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "crib": list(getattr(self, "crib", [])),
                        "mano1": list(getattr(self, "mano1", [])),
                        "mano2": list(getattr(self, "mano2", [])),
                        "punti": getattr(self, "punti", 0),
                        "usate": list(getattr(self, "usate", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA crib_da_mano1        ogni_carta(zona)(mano1) -> cima(zona)(crib)  SE sempre  EFF nessuno
    # MOSSA crib_da_mano2        ogni_carta(zona)(mano2) -> cima(zona)(crib)  SE sempre  EFF nessuno
    # MOSSA conta                tutta(zona)(crib,mano1,mano2) -> fuori_gioco(usate)  SE sempre  PAR punti:4  EFF cribbage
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

    def _mosse_crib_da_mano1(self, stato) -> list:
        """Mosse legali: crib_da_mano1 - ogni_carta(zona)(mano1) -> cima(zona)(crib)"""
        mosse = []
        _sorgenti = [(None, self.mano1, _j) for _j in range(len(self.mano1))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.crib)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('crib_da_mano1', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_crib_da_mano1(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.mano1
        _carte = [_pila_da.pop(_j)]
        self.crib.extend(_carte)
        return stato

    def _ammesse_crib_da_mano1(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.crib) + _m[2] <= 2]

    def _mosse_crib_da_mano2(self, stato) -> list:
        """Mosse legali: crib_da_mano2 - ogni_carta(zona)(mano2) -> cima(zona)(crib)"""
        mosse = []
        _sorgenti = [(None, self.mano2, _j) for _j in range(len(self.mano2))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.crib)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('crib_da_mano2', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_crib_da_mano2(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.mano2
        _carte = [_pila_da.pop(_j)]
        self.crib.extend(_carte)
        return stato

    def _ammesse_crib_da_mano2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.crib) + _m[2] <= 4
                and len(self.crib) >= 2]

    def _mosse_conta(self, stato) -> list:
        """Mosse legali: conta - con 4 carte nel crib si gira lo starter e si contano i punti"""
        return [('conta', None, 0, 0)] if len(self.crib) == 4 and self.tallone else []

    def _applica_conta(self, stato, mossa):
        starter = self.tallone.pop()
        if self._rango(starter) == 11:  # his heels
            self.punti += 2
        for mano in (self.mano1, self.mano2):
            self.punti += self._punti_mano(mano, starter, False)
        self.punti += self._punti_mano(self.crib, starter, True)
        self.usate += self.crib + self.mano1 + self.mano2 + [starter]
        self.crib.clear()
        self.mano1.clear()
        self.mano2.clear()
        if len(self.usate) // 13 < 4 and len(self.tallone) >= 13:
            self.mano1 += [self.tallone.pop() for _ in range(6)]
            self.mano2 += [self.tallone.pop() for _ in range(6)]
        return stato

    def _punti_mano(self, mano, starter, crib) -> int:
        """Punti di una mano di 4 carte con lo starter."""
        carte = list(mano) + [starter]
        valori = [min(self._rango(c), 10) for c in carte]
        totale = sum(2 for k in range(2, len(carte) + 1)
                     for g in itertools.combinations(valori, k) if sum(g) == 15)
        totale += sum(2 for a, b in itertools.combinations(carte, 2) if a[0] == b[0])
        ranghi = [self._rango(c) for c in carte]
        for k in range(len(carte), 2, -1):  # solo le scale più lunghe
            scale = sum(sorted(g) == list(range(min(g), min(g) + k))
                        for g in itertools.combinations(ranghi, k))
            if scale:
                totale += k * scale
                break
        if len({c[1] for c in mano}) == 1:  # colore: nel crib vale solo di 5
            totale += 5 if starter[1] == mano[0][1] else 0 if crib else 4
        return totale + sum(1 for c in mano if self._rango(c) == 11 and c[1] == starter[1])

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_crib_da_mano1(self._mosse_crib_da_mano1(stato))
        mosse += self._ammesse_crib_da_mano2(self._mosse_crib_da_mano2(stato))
        mosse += self._mosse_conta(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'crib_da_mano1':
            stato = self._applica_crib_da_mano1(stato, mossa)
        elif tipo == 'crib_da_mano2':
            stato = self._applica_crib_da_mano2(stato, mossa)
        elif tipo == 'conta':
            stato = self._applica_conta(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'crib': list(self.crib),
            'mano1': list(self.mano1),
            'mano2': list(self.mano2),
            'punti': self.punti,
            'usate': list(self.usate),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.crib = list(salvato['crib'])
        self.mano1 = list(salvato['mano1'])
        self.mano2 = list(salvato['mano2'])
        self.punti = salvato['punti']
        self.usate = list(salvato['usate'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.crib), tuple(self.mano1), tuple(self.mano2), self.punti, tuple(self.usate),)

    def _linee(self, griglia) -> list:
        """Carte di ogni riga e di ogni colonna della griglia quadrata."""
        n = round(len(griglia) ** 0.5)
        posti = [range(r * n, r * n + n) for r in range(n)] + [range(c, n * n, n) for c in range(n)]
        return [[griglia[i][-1] for i in linea if griglia[i]] for linea in posti]

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.usate))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: punti_mancanti(punti:101)."""
        return max(0, self.SOGLIA - self.punti)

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
    engine = GameEngine(game_class=CribbageSolitaireWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Cribbage_Solitaire_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 345
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.11), max(_sc, 0.56)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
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

    # ── crib (pila) ──
    _crib_x0 = margin_x + int((77 - BB_X) * _sx)
    _crib_y0 = margin_y + int((12 - BB_Y) * _sy)
    _crib_w, _crib_h = int(40 * _sc), int(89 * _sc)
    _crib_dx, _crib_dy = max(_crib_w // 5, CARD_W + 4), 0
    _crib_nc, _crib_dr = 5, 0   # una sola fila
    crib_raw = data.get("crib", [])
    _crib_lst = crib_raw if isinstance(crib_raw, list) else []
    _crib_top = _crib_lst[-1] if _crib_lst else None
    nodi.append({
        "carta":      _crib_top,
        "x":          _crib_x0,
        "y":          _crib_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _crib_top is None,
        "depth":      len(_crib_lst),
        "carte":      len(_crib_lst),   # numero di carte (opzione del tavolo)
    })

    # ── mano1 (pila) ──
    _mano1_x0 = margin_x + int((12 - BB_X) * _sx)
    _mano1_y0 = margin_y + int((140 - BB_Y) * _sy)
    _mano1_w, _mano1_h = int(148 * _sc), int(89 * _sc)
    _mano1_dx, _mano1_dy = max(_mano1_w // 5, CARD_W + 4), 0
    _mano1_nc, _mano1_dr = 5, 0   # una sola fila
    mano1_raw = data.get("mano1", [])
    _mano1_lst = mano1_raw if isinstance(mano1_raw, list) else []
    _mano1_top = _mano1_lst[-1] if _mano1_lst else None
    nodi.append({
        "carta":      _mano1_top,
        "x":          _mano1_x0,
        "y":          _mano1_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _mano1_top is None,
        "depth":      len(_mano1_lst),
        "carte":      len(_mano1_lst),   # numero di carte (opzione del tavolo)
    })

    # ── mano2 (pila) ──
    _mano2_x0 = margin_x + int((12 - BB_X) * _sx)
    _mano2_y0 = margin_y + int((268 - BB_Y) * _sy)
    _mano2_w, _mano2_h = int(148 * _sc), int(89 * _sc)
    _mano2_dx, _mano2_dy = max(_mano2_w // 5, CARD_W + 4), 0
    _mano2_nc, _mano2_dr = 5, 0   # una sola fila
    mano2_raw = data.get("mano2", [])
    _mano2_lst = mano2_raw if isinstance(mano2_raw, list) else []
    _mano2_top = _mano2_lst[-1] if _mano2_lst else None
    nodi.append({
        "carta":      _mano2_top,
        "x":          _mano2_x0,
        "y":          _mano2_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _mano2_top is None,
        "depth":      len(_mano2_lst),
        "carte":      len(_mano2_lst),   # numero di carte (opzione del tavolo)
    })

    # ── punti (contatore) ──
    _punti_x0 = margin_x + int((192 - BB_X) * _sx)
    _punti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _punti_w, _punti_h = int(41 * _sc), int(89 * _sc)
    _punti_dx, _punti_dy = max(_punti_w // 5, CARD_W + 4), 0
    _punti_nc, _punti_dr = 5, 0   # una sola fila
    punti_raw = data.get("punti", [])
    _punti_v = data.get("punti_detto") or (punti_raw if isinstance(punti_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Punti",
        "valore":     _punti_v,
        "x":          _punti_x0,
        "y":          _punti_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    # ── usate (scarti) ──
    _usate_x0 = margin_x + int((254 - BB_X) * _sx)
    _usate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _usate_w, _usate_h = int(53 * _sc), int(89 * _sc)
    _usate_dx, _usate_dy = max(_usate_w // 5, CARD_W + 4), 0
    _usate_nc, _usate_dr = 5, 0   # una sola fila
    usate_raw = data.get("usate", [])
    _usate_lst = usate_raw if isinstance(usate_raw, list) else []
    _usate_top = _usate_lst[-1] if _usate_lst else None
    nodi.append({
        "carta":      _usate_top,
        "x":          _usate_x0,
        "y":          _usate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _usate_top is None,
        "depth":      len(_usate_lst),
        "carte":      len(_usate_lst),   # numero di carte (opzione del tavolo)
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si segue la versione di Peter Arnold: 13 carte per mano, quattro mani.", "La soglia di vittoria è 101 punti (il giocatore può sceglierne una tra 101 e 121).", "Lo starter si gira solo dopo aver completato il crib.", "Risultato: punti che mancano alla soglia (0 = vittoria)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del cribbage: l'Asso vale 1, le figure 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: due mani da 6 carte (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: la terza mano (crib) e le carte già contate, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle due mani.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: due carte di ogni mano vanno nel crib.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: preparato il crib, si gira una carta comune che vale per le due mani e per il crib; poi si danno altre 12 carte.\n- Giri del tallone: uno solo, in quattro distribuzioni.\n- Regole particolari: punti del cribbage: 2 per ogni somma di 15 e per ogni coppia, uno per carta nelle scale, 4 o 5 per il colore, 1 per il Fante del seme della carta comune, 2 se la carta comune è un Fante.\n\n4. Condizione di vittoria\n- Vittoria: in quattro distribuzioni si fanno almeno 101 punti.\n- Sconfitta: dopo quattro distribuzioni i punti sono meno di 101.\n- Risultato: punti che mancano a 101 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la soglia, che si potrebbe scegliere fra 101 e 121, è fissata a 101.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del cribbage: l'Asso vale 1, le figure 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: due mani da 6 carte (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: la terza mano (crib) e le carte già contate, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle due mani.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: due carte di ogni mano vanno nel crib.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: preparato il crib, si gira una carta comune che vale per le due mani e per il crib; poi si danno altre 12 carte.\n- Giri del tallone: uno solo, in quattro distribuzioni.\n- Regole particolari: punti del cribbage: 2 per ogni somma di 15 e per ogni coppia, uno per carta nelle scale, 4 o 5 per il colore, 1 per il Fante del seme della carta comune, 2 se la carta comune è un Fante.\n\n4. Condizione di vittoria\n- Vittoria: in quattro distribuzioni si fanno almeno 101 punti.\n- Sconfitta: dopo quattro distribuzioni i punti sono meno di 101.\n- Risultato: punti che mancano a 101 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la soglia, che si potrebbe scegliere fra 101 e 121, è fissata a 101.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Cribbage_solitaire", "regole_non_esprimibili": [], "titolo": "Cribbage Solitaire", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Risultato: punti che mancano alla soglia (0 = vittoria).", "Si segue la versione di Peter Arnold: 13 carte per mano, quattro mani."]}, "builder_originale": null, "designer": [{"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 89, "label": "Crib", "nome": "crib", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 77, "y": 12}, {"h": 89, "label": "Prima mano", "nome": "mano1", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 148, "x": 12, "y": 140}, {"h": 89, "label": "Seconda mano", "nome": "mano2", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 148, "x": 12, "y": 268}, {"h": 89, "label": "Punti", "nome": "punti", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 41, "x": 192, "y": 12}, {"h": 89, "label": "Carte contate", "nome": "usate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 53, "x": 254, "y": 12}, {"h": 35, "label": "Conta", "nome": "pulsante_conta", "props": {"azione": "conta"}, "tipo": "pulsante", "w": 47, "x": 137, "y": 40}], "distrib": [{"carte": 6, "coperte": "nessuna", "schema": "n_carte", "zona": "mano1"}, {"carte": 6, "coperte": "nessuna", "schema": "n_carte", "zona": "mano2"}, {"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del cribbage: l'Asso vale 1, le figure 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: due mani da 6 carte (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: la terza mano (crib) e le carte già contate, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle due mani.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: due carte di ogni mano vanno nel crib.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: preparato il crib, si gira una carta comune che vale per le due mani e per il crib; poi si danno altre 12 carte.\n- Giri del tallone: uno solo, in quattro distribuzioni.\n- Regole particolari: punti del cribbage: 2 per ogni somma di 15 e per ogni coppia, uno per carta nelle scale, 4 o 5 per il colore, 1 per il Fante del seme della carta comune, 2 se la carta comune è un Fante.\n\n4. Condizione di vittoria\n- Vittoria: in quattro distribuzioni si fanno almeno 101 punti.\n- Sconfitta: dopo quattro distribuzioni i punti sono meno di 101.\n- Risultato: punti che mancano a 101 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la soglia, che si potrebbe scegliere fra 101 e 121, è fissata a 101.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Cribbage_Solitaire_wiz", "risultato": "punti_mancanti(punti:101)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "crib", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "mano1", "effetto": "nessuno", "nome": "crib_da_mano1", "op": "", "param": "| max:2"}, {"a": "cima(zona)", "a_zona": "crib", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "mano2", "effetto": "nessuno", "nome": "crib_da_mano2", "op": "", "param": "| min:2,max:4"}, {"a": "fuori_gioco", "a_zona": "usate", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "crib,mano1,mano2", "effetto": "cribbage", "nome": "conta", "op": "", "param": "punti:4"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Crib", "nome": "crib", "tipo": "pila"}, {"etichetta": "Prima mano", "nome": "mano1", "tipo": "pila"}, {"etichetta": "Seconda mano", "nome": "mano2", "tipo": "pila"}, {"etichetta": "Punti", "nome": "punti", "tipo": "contatore"}, {"etichetta": "Carte contate", "nome": "usate", "tipo": "scarti"}]}
