from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Baroness_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (1) al Re (13).\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 5 pile da una carta (5 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 47 carte coperte.\n"
        "- Altre zone: due posti per le ultime carte e scarti, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila e le ultime due carte del tallone, quando sono uscite.\n"
        "- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: ricevono una carta solo alla distribuzione successiva.\n"
        "- Uso del tallone: quando non c'è più niente da eliminare si dà una carta a ogni pila, anche se è vuota; le ultime 2 vanno nei due posti a parte.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si distribuisce solo quando non c'è più niente da eliminare.\n"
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
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte rimaste",
                "conta": "carte_rimaste"
            },
            {
                "nome": "scartate",
                "tipo": "scarti",
                "etichetta": "Scarti"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Pile",
                "n": 5
            },
            {
                "nome": "grazia",
                "tipo": "griglia",
                "etichetta": "Ultime due carte",
                "n": 2
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Baroness_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BaronessWiz:
    """Logica di una singola partita a S_Baroness_wiz."""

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
        self.rimaste: int = 0  # contatore
        self.scartate: list = []  # pila singola (carte uscite dal gioco)
        self.colonne: list = [[] for _ in range(5)]  # 5 pile
        self.grazia: list = [[] for _ in range(2)]  # 2 pile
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
                    "type": "s_baroness_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "rimaste": self._carte_rimaste(),
                        "scartate": list(getattr(self, "scartate", [])),
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "grazia": [list(c) for c in getattr(self, "grazia", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA re_pile              ogni_pila(zona)(colonne) -> fuori_gioco(scartate)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA re_ultime            ogni_pila(zona)(grazia) -> fuori_gioco(scartate)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA coppia_13            coppia(zona)(colonne,grazia) -> fuori_gioco(scartate)  SE somma_target  PAR 13  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(colonne)  SE nessuna_altra_mossa  PAR per_pila:1,lascia:2  EFF nessuno
    # MOSSA ultime_carte         tallone(tallone) -> ogni_pila(zona)(grazia)  SE nessuna_altra_mossa  PAR ultime:2  EFF nessuno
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

    def _mosse_re_pile(self, stato) -> list:
        """Mosse legali: re_pile - ogni_pila(zona)(colonne) -> fuori_gioco(scartate) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scartate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('K',):
                    mosse.append(('re_pile', _i_da, _k, _i_a))
        return mosse

    def _applica_re_pile(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scartate.extend(_carte)
        return stato

    def _mosse_re_ultime(self, stato) -> list:
        """Mosse legali: re_ultime - ogni_pila(zona)(grazia) -> fuori_gioco(scartate) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.grazia) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scartate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('K',):
                    mosse.append(('re_ultime', _i_da, _k, _i_a))
        return mosse

    def _applica_re_ultime(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.grazia[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scartate.extend(_carte)
        return stato

    def _mosse_coppia_13(self, stato) -> list:
        """Mosse legali: coppia_13 - coppia(colonne, grazia) fuori dal gioco se somma_target"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.colonne):
            if _p:
                _libere.append((('colonne', _i, -1), _p[-1]))
        for _i, _p in enumerate(self.grazia):
            if _p:
                _libere.append((('grazia', _i, -1), _p[-1]))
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
                        mosse.append(('coppia_13', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_13(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.scartate.append(_pila.pop(_pos))
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di colonne, lasciandone 2 nel tallone."""
        if self.tallone and len(self.tallone) > 2:
            return [('distribuisci', 'distribuisci', min(len(self.tallone) - 2, len(self.colonne)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.colonne[_i].append(self.tallone.pop())
        return stato

    def _mosse_ultime_carte(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di grazia; solo quando nel tallone restano al massimo 2 carte."""
        if self.tallone and len(self.tallone) <= 2:
            return [('ultime_carte', 'distribuisci', min(len(self.tallone), len(self.grazia)), None)]
        return []

    def _applica_ultime_carte(self, stato, mossa):
        for _i in range(mossa[2]):
            self.grazia[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_re_pile(stato)
        mosse += self._mosse_re_ultime(stato)
        mosse += self._mosse_coppia_13(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_distribuisci(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ultime_carte(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 're_pile':
            stato = self._applica_re_pile(stato, mossa)
        elif tipo == 're_ultime':
            stato = self._applica_re_ultime(stato, mossa)
        elif tipo == 'coppia_13':
            stato = self._applica_coppia_13(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        elif tipo == 'ultime_carte':
            stato = self._applica_ultime_carte(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'rimaste': self.rimaste,
            'scartate': list(self.scartate),
            'colonne': [list(_p) for _p in self.colonne],
            'grazia': [list(_p) for _p in self.grazia],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.rimaste = salvato['rimaste']
        self.scartate = list(salvato['scartate'])
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.grazia = [list(_p) for _p in salvato['grazia']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), self.rimaste, tuple(self.scartate), tuple(map(tuple, self.colonne)), tuple(map(tuple, self.grazia)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scartate))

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
    engine = GameEngine(game_class=BaronessWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Baroness_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 294, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.31), max(_sc, 0.68)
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((142 - BB_X) * _sx)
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

    # ── scartate (scarti) ──
    _scartate_x0 = margin_x + int((266 - BB_X) * _sx)
    _scartate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _scartate_w, _scartate_h = int(40 * _sc), int(78 * _sc)
    _scartate_dx, _scartate_dy = max(_scartate_w // 5, CARD_W + 4), 0
    _scartate_nc, _scartate_dr = 5, 0   # una sola fila
    scartate_raw = data.get("scartate", [])
    _scartate_lst = scartate_raw if isinstance(scartate_raw, list) else []
    _scartate_top = _scartate_lst[-1] if _scartate_lst else None
    nodi.append({
        "carta":      _scartate_top,
        "x":          _scartate_x0,
        "y":          _scartate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scartate_top is None,
        "depth":      len(_scartate_lst),
        "carte":      len(_scartate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((118 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(201 * _sc), int(249 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 5, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 5, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(5):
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

    # ── grazia (griglia) ──
    _grazia_x0 = margin_x + int((225 - BB_X) * _sx)
    _grazia_y0 = margin_y + int((118 - BB_Y) * _sy)
    _grazia_w, _grazia_h = int(79 * _sc), int(89 * _sc)
    _grazia_dx, _grazia_dy = max(_grazia_w // 2, CARD_W + 4), 0
    _grazia_nc, _grazia_dr = 2, 0   # una sola fila
    grazia_raw = data.get("grazia", [])
    _grazia_lst = grazia_raw if isinstance(grazia_raw, list) else []
    for _ci in range(2):
        _col = _grazia_lst[_ci] if _ci < len(_grazia_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _grazia_x0 + (_ci % _grazia_nc) * _grazia_dx,
            "y":          _grazia_y0 + (_ci // _grazia_nc) * _grazia_dr + _ci * _grazia_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["I Re si scartano da soli durante il gioco, come nelle versioni più recenti; nelle regole più antiche si tolgono dal mazzo all'inizio.", "Le ultime 2 carte vanno in due posti a parte in fondo alla fila (versione di Arnold); le regole originali non lo dicono e lasciano intendere che vadano sulle prime due pile.", "Si distribuisce solo quando non c'è più nulla da scartare: la pagina dice di farlo dopo aver fatto tutti gli scarti possibili.", "Una pila vuota non si riempie con carte spostate: riceve una carta solo alla distribuzione successiva. Le ultime due carte non vengono spostate sulle pile.", "Non si usano le varianti di Keller (6 o 7 pile, spostamenti negli spazi vuoti, coppia con la carta sottostante).", "Sconfitta: tallone finito e nessuno scarto possibile (la pagina definisce solo la vittoria)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (1) al Re (13).\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile da una carta (5 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 47 carte coperte.\n- Altre zone: due posti per le ultime carte e scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e le ultime due carte del tallone, quando sono uscite.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta solo alla distribuzione successiva.\n- Uso del tallone: quando non c'è più niente da eliminare si dà una carta a ogni pila, anche se è vuota; le ultime 2 vanno nei due posti a parte.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si distribuisce solo quando non c'è più niente da eliminare.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (1) al Re (13).\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile da una carta (5 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 47 carte coperte.\n- Altre zone: due posti per le ultime carte e scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e le ultime due carte del tallone, quando sono uscite.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta solo alla distribuzione successiva.\n- Uso del tallone: quando non c'è più niente da eliminare si dà una carta a ogni pila, anche se è vuota; le ultime 2 vanno nei due posti a parte.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si distribuisce solo quando non c'è più niente da eliminare.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Baroness_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Baroness", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si distribuisce solo quando non c'è più nulla da scartare: la pagina dice di farlo dopo aver fatto tutti gli scarti possibili.", "modifiche": [["q", "distribuisci", "scelta"], ["q", "ultime_carte", "scelta"]], "frasi": [["Si distribuisce solo quando non c'è più nulla da scartare: la pagina dice di farlo dopo aver fatto tutti gli scarti possibili.", "Risposta «No»: si può distribuire in qualsiasi momento."]]}, {"assunzione": "Una pila vuota non si riempie con carte spostate: riceve una carta solo alla distribuzione successiva. Le ultime due carte non vengono spostate sulle pile.", "modifiche": [["cp", "re_pile", "re_pile_riempi", {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota"}]], "frasi": [["Una pila vuota non si riempie con carte spostate: riceve una carta solo alla distribuzione successiva. Le ultime due carte non vengono spostate sulle pile.", "Risposta «No»: una pila vuota accetta la cima di un'altra pila."]]}], "note": ["Sconfitta: tallone finito e nessuno scarto possibile (la pagina definisce solo la vittoria)."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 142, "y": 12}, {"h": 78, "label": "Scarti", "nome": "scartate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 266, "y": 12}, {"h": 249, "label": "Pile", "nome": "colonne", "props": {"n": 5, "tipo_zona": "colonne"}, "tipo": "riga", "w": 201, "x": 12, "y": 118}, {"h": 89, "label": "Ultime due carte", "nome": "grazia", "props": {"n": 2, "tipo_zona": "griglia"}, "tipo": "riga", "w": 79, "x": 225, "y": 118}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 47, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (1) al Re (13).\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile da una carta (5 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 47 carte coperte.\n- Altre zone: due posti per le ultime carte e scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e le ultime due carte del tallone, quando sono uscite.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta solo alla distribuzione successiva.\n- Uso del tallone: quando non c'è più niente da eliminare si dà una carta a ogni pila, anche se è vuota; le ultime 2 vanno nei due posti a parte.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si distribuisce solo quando non c'è più niente da eliminare.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Baroness_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scartate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "re_pile", "op": "", "param": "K"}, {"a": "fuori_gioco", "a_zona": "scartate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "grazia", "effetto": "nessuno", "nome": "re_ultime", "op": "", "param": "K"}, {"a": "fuori_gioco", "a_zona": "scartate", "condizione": "somma_target", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "colonne,grazia", "effetto": "nessuno", "nome": "coppia_13", "op": "", "param": "13"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": "per_pila:1,lascia:2"}, {"a": "ogni_pila(zona)", "a_zona": "grazia", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "ultime_carte", "op": "", "param": "ultime:2"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}, {"etichetta": "Scarti", "nome": "scartate", "tipo": "scarti"}, {"etichetta": "Pile", "n": 5, "nome": "colonne", "tipo": "colonne"}, {"etichetta": "Ultime due carte", "n": 2, "nome": "grazia", "tipo": "griglia"}]}
