from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Eight_Cards_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re valgono 11.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 posti in due file da 4, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 44 carte coperte.\n"
        "- Altre zone: posto per una nona carta, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle sul tavolo e la nona carta.\n"
        "- Eliminazioni: Fanti, Donne e Re da soli; due carte che insieme fanno 11.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito dal tallone.\n"
        "- Uso del tallone: riempie i posti vuoti; si può girare in qualsiasi momento una nona carta, due volte in tutta la partita.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: il tallone è finito, anche se restano carte sul tavolo.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste nel tallone (0 = vittoria).\n"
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
        .istogramma("Carte rimaste nel tallone", "Frequenza")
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
                "nome": "tavolo",
                "tipo": "griglia",
                "etichetta": "Tavolo",
                "n": 8
            },
            {
                "nome": "nona",
                "tipo": "pila",
                "etichetta": "Nona carta"
            },
            {
                "nome": "eliminate",
                "tipo": "scarti",
                "etichetta": "Carte eliminate"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Eight_Cards_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class EightCardsWiz:
    """Logica di una singola partita a S_Eight_Cards_wiz."""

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
        self.tavolo: list = [[] for _ in range(8)]  # 8 pile
        self.nona: list = []  # pila singola
        self.eliminate: list = []  # pila singola (carte uscite dal gioco)
        self._usi_gira_nona = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # tavolo: per_pila (1)
        for _i in range(len(self.tavolo)):
            self.tavolo[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_eight_cards_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "tavolo": [list(c) for c in getattr(self, "tavolo", [])],
                        "nona": list(getattr(self, "nona", [])),
                        "eliminate": list(getattr(self, "eliminate", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi               cima(zona)(tallone) -> ogni_pila(zona)(tavolo)  SE zona_vuota  EFF obbligatoria
    # MOSSA figura_tavolo        ogni_pila(zona)(tavolo) -> fuori_gioco(eliminate)  SE valori_elenco  PAR J,Q,K  EFF nessuno
    # MOSSA figura_nona          cima(zona)(nona) -> fuori_gioco(eliminate)  SE valori_elenco  PAR J,Q,K  EFF nessuno
    # MOSSA coppia_undici        coppia(zona)(tavolo,nona) -> fuori_gioco(eliminate)  SE somma_target  PAR 11  EFF nessuno
    # MOSSA gira_nona            cima(zona)(tallone) -> cima(zona)(nona)  SE zona_vuota  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(tallone)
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
        """Mosse legali: riempi - cima(zona)(tallone) -> ogni_pila(zona)(tavolo) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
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
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _mosse_figura_tavolo(self, stato) -> list:
        """Mosse legali: figura_tavolo - ogni_pila(zona)(tavolo) -> fuori_gioco(eliminate) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.eliminate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('J', 'Q', 'K'):
                    mosse.append(('figura_tavolo', _i_da, _k, _i_a))
        return mosse

    def _applica_figura_tavolo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.eliminate.extend(_carte)
        return stato

    def _mosse_figura_nona(self, stato) -> list:
        """Mosse legali: figura_nona - cima(zona)(nona) -> fuori_gioco(eliminate) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.nona, 1)] if self.nona else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.eliminate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('J', 'Q', 'K'):
                    mosse.append(('figura_nona', _i_da, _k, _i_a))
        return mosse

    def _applica_figura_nona(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.nona
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.eliminate.extend(_carte)
        return stato

    def _mosse_coppia_undici(self, stato) -> list:
        """Mosse legali: coppia_undici - coppia(tavolo, nona) fuori dal gioco se somma_target"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.tavolo):
            if _p:
                _libere.append((('tavolo', _i, -1), _p[-1]))
        if self.nona:
            _libere.append((('nona', None, -1), self.nona[-1]))
        _libere = [_x for _x in _libere if self._rango(_x[1]) < 11]
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if sum(self._rango(_c) for _c in _g) == 11:
                        mosse.append(('coppia_undici', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_undici(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.eliminate.append(_pila.pop(_pos))
        return stato

    def _mosse_gira_nona(self, stato) -> list:
        """Mosse legali: gira_nona - cima(zona)(tallone) -> cima(zona)(nona) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.nona)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('gira_nona', _i_da, _k, _i_a))
        return mosse

    def _applica_gira_nona(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.nona.extend(_carte)
        return stato

    def _ammesse_gira_nona(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._usi_gira_nona < 2:
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_figura_tavolo(stato)
        mosse += self._mosse_figura_nona(stato)
        mosse += self._mosse_coppia_undici(stato)
        mosse += self._ammesse_gira_nona(self._mosse_gira_nona(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi':
            stato = self._applica_riempi(stato, mossa)
        elif tipo == 'figura_tavolo':
            stato = self._applica_figura_tavolo(stato, mossa)
        elif tipo == 'figura_nona':
            stato = self._applica_figura_nona(stato, mossa)
        elif tipo == 'coppia_undici':
            stato = self._applica_coppia_undici(stato, mossa)
        elif tipo == 'gira_nona':
            stato = self._applica_gira_nona(stato, mossa)
            self._usi_gira_nona += 1
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'tavolo': [list(_p) for _p in self.tavolo],
            'nona': list(self.nona),
            'eliminate': list(self.eliminate),
            '_usi_gira_nona': self._usi_gira_nona,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.tavolo = [list(_p) for _p in salvato['tavolo']]
        self.nona = list(salvato['nona'])
        self.eliminate = list(salvato['eliminate'])
        self._usi_gira_nona = salvato['_usi_gira_nona']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.tavolo)), tuple(self.nona), tuple(self.eliminate),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.eliminate))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone)."""
        return len(self.tallone)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (not self.tallone) and not (not mosse_totali) and mosse_totali:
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
            if not self.tallone:  # vittoria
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
    engine = GameEngine(game_class=EightCardsWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Eight_Cards_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 17, 47, 280, 267
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.27), max(_sc, 0.45)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((17 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((47 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(106 * _sc)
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

    # ── tavolo (griglia) ──
    _tavolo_x0 = margin_x + int((77 - BB_X) * _sx)
    _tavolo_y0 = margin_y + int((47 - BB_Y) * _sy)
    _tavolo_w, _tavolo_h = int(162 * _sc), int(267 * _sc)
    _tavolo_nc = 4   # pile per riga
    _tavolo_dx, _tavolo_dy = max(_tavolo_w // _tavolo_nc, CARD_W + 4), 0
    _tavolo_dr = max(_tavolo_h // 2, CARD_H + 4)   # passo tra le righe
    tavolo_raw = data.get("tavolo", [])
    _tavolo_lst = tavolo_raw if isinstance(tavolo_raw, list) else []
    for _ci in range(8):
        _col = _tavolo_lst[_ci] if _ci < len(_tavolo_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _tavolo_x0 + (_ci % _tavolo_nc) * _tavolo_dx,
            "y":          _tavolo_y0 + (_ci // _tavolo_nc) * _tavolo_dr + _ci * _tavolo_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── nona (pila) ──
    _nona_x0 = margin_x + int((257 - BB_X) * _sx)
    _nona_y0 = margin_y + int((47 - BB_Y) * _sy)
    _nona_w, _nona_h = int(40 * _sc), int(106 * _sc)
    _nona_dx, _nona_dy = max(_nona_w // 5, CARD_W + 4), 0
    _nona_nc, _nona_dr = 5, 0   # una sola fila
    nona_raw = data.get("nona", [])
    _nona_lst = nona_raw if isinstance(nona_raw, list) else []
    _nona_top = _nona_lst[-1] if _nona_lst else None
    nodi.append({
        "carta":      _nona_top,
        "x":          _nona_x0,
        "y":          _nona_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _nona_top is None,
        "depth":      len(_nona_lst),
        "carte":      len(_nona_lst),   # numero di carte (opzione del tavolo)
    })

    # ── eliminate (scarti) ──
    _eliminate_x0 = margin_x + int((257 - BB_X) * _sx)
    _eliminate_y0 = margin_y + int((207 - BB_Y) * _sy)
    _eliminate_w, _eliminate_h = int(40 * _sc), int(106 * _sc)
    _eliminate_dx, _eliminate_dy = max(_eliminate_w // 5, CARD_W + 4), 0
    _eliminate_nc, _eliminate_dr = 5, 0   # una sola fila
    eliminate_raw = data.get("eliminate", [])
    _eliminate_lst = eliminate_raw if isinstance(eliminate_raw, list) else []
    _eliminate_top = _eliminate_lst[-1] if _eliminate_lst else None
    nodi.append({
        "carta":      _eliminate_top,
        "x":          _eliminate_x0,
        "y":          _eliminate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _eliminate_top is None,
        "depth":      len(_eliminate_lst),
        "carte":      len(_eliminate_lst),   # numero di carte (opzione del tavolo)
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La vittoria si ha appena il tallone è esaurito, anche se restano carte sul tavolo: la pagina dice «If the stock can be exhausted successfully the player has won».", "La nona carta è la prima del tallone, si gira quando si vuole e resta in un posto a parte finché non viene eliminata; la pagina non lo specifica.", "I posti vuoti del tavolo si riempiono subito e solo dal tallone, non con la nona carta.", "La nona carta si può accoppiare con una qualsiasi delle 8 carte del tavolo.", "Il giocatore sceglie quale coppia eliminare quando ce ne sono più di una."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re valgono 11.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti in due file da 4, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: posto per una nona carta, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo e la nona carta.\n- Eliminazioni: Fanti, Donne e Re da soli; due carte che insieme fanno 11.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: riempie i posti vuoti; si può girare in qualsiasi momento una nona carta, due volte in tutta la partita.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: il tallone è finito, anche se restano carte sul tavolo.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re valgono 11.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti in due file da 4, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: posto per una nona carta, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo e la nona carta.\n- Eliminazioni: Fanti, Donne e Re da soli; due carte che insieme fanno 11.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: riempie i posti vuoti; si può girare in qualsiasi momento una nona carta, due volte in tutta la partita.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: il tallone è finito, anche se restano carte sul tavolo.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Eight_Cards", "regole_non_esprimibili": [], "titolo": "Eight Cards (Acht Karten)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "I posti vuoti del tavolo si riempiono subito e solo dal tallone, non con la nona carta.", "modifiche": [["m", "riempi", {"effetto": "nessuno"}]], "frasi": [["I posti vuoti del tavolo si riempiono subito e solo dal tallone, non con la nona carta.", "Risposta «No»: riempire i posti vuoti è facoltativo."]]}, {"assunzione": "La nona carta si può accoppiare con una qualsiasi delle 8 carte del tavolo.", "modifiche": [["m", "coppia_undici", {"da_zona": "tavolo"}]], "frasi": [["La nona carta si può accoppiare con una qualsiasi delle 8 carte del tavolo.", "Risposta «No»: la nona carta non si accoppia con il tavolo."]]}]}, "builder_originale": null, "designer": [{"h": 106, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 17, "y": 47}, {"h": 267, "label": "Tavolo", "nome": "tavolo", "props": {"n": 8, "n_cols": 4, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 162, "x": 77, "y": 47}, {"h": 106, "label": "Nona carta", "nome": "nona", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 257, "y": 47}, {"h": 106, "label": "Carte eliminate", "nome": "eliminate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 257, "y": 207}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tavolo"}, {"carte": 44, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "tallone"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste nel tallone", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re valgono 11.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti in due file da 4, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: posto per una nona carta, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo e la nona carta.\n- Eliminazioni: Fanti, Donne e Re da soli; due carte che insieme fanno 11.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone.\n- Uso del tallone: riempie i posti vuoti; si può girare in qualsiasi momento una nona carta, due volte in tutta la partita.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: il tallone è finito, anche se restano carte sul tavolo.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Eight_Cards_wiz", "risultato": "carte_in(tallone)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi", "op": "", "param": ""}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "figura_tavolo", "op": "", "param": "J,Q,K"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "nona", "effetto": "nessuno", "nome": "figura_nona", "op": "", "param": "J,Q,K"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "somma_target", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "tavolo,nona", "effetto": "nessuno", "nome": "coppia_undici", "op": "", "param": "11"}, {"a": "cima(zona)", "a_zona": "nona", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira_nona", "op": "", "param": "| volte:2"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Tavolo", "n": 8, "nome": "tavolo", "tipo": "griglia"}, {"etichetta": "Nona carta", "nome": "nona", "tipo": "pila"}, {"etichetta": "Carte eliminate", "nome": "eliminate", "tipo": "scarti"}]}
