from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Apophis_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (1) al Re (13).\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 24 carte coperte.\n"
        "- Altre zone: 3 pozzi e carte eliminate, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle della piramide non coperte da carte della fila sotto, e la cima dei tre pozzi.\n"
        "- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni pozzo.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: due carte della piramide, di cui una copre l'altra, non si eliminano insieme.\n"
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
                "nome": "pozzi",
                "tipo": "griglia",
                "etichetta": "Pozzi",
                "n": 3
            },
            {
                "nome": "eliminate",
                "tipo": "scarti",
                "etichetta": "Carte eliminate"
            },
            {
                "nome": "piramide",
                "tipo": "piramide",
                "etichetta": "Piramide"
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
    "id": "analizzatore/S_Apophis_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ApophisWiz:
    """Logica di una singola partita a S_Apophis_wiz."""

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
        self.pozzi: list = [[] for _ in range(3)]  # 3 pile
        self.eliminate: list = []  # pila singola (carte uscite dal gioco)
        self.piramide: list = []  # lista di liste [piramide]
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
                    "type": "s_apophis_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzi": [list(c) for c in getattr(self, "pozzi", [])],
                        "eliminate": list(getattr(self, "eliminate", [])),
                        "piramide": [list(riga) for riga in getattr(self, "piramide", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA re_piramide          esposta(zona)(piramide) -> fuori_gioco(eliminate)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA re_pozzo             ogni_pila(zona)(pozzi) -> fuori_gioco(eliminate)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA coppia_13            coppia(zona)(piramide,pozzi) -> fuori_gioco(eliminate)  SE somma_target  PAR 13  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(pozzi)  SE sempre  EFF nessuno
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

    def _mosse_re_piramide(self, stato) -> list:
        """Mosse legali: re_piramide - esposta(zona)(piramide) -> fuori_gioco(eliminate)"""
        mosse = []
        _sorgenti = [(_r, _riga, _c) for _r, _riga in enumerate(self.piramide)
                     for _c in range(len(_riga))
                     if _riga[_c] is not None and self._libera_piramide(self.piramide, _r, _c)]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.eliminate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None
                if _da_carta[0] in ('K',):
                    mosse.append(('re_piramide', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_re_piramide(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.piramide[_i_da]
        _carte = [_pila_da[_j]]
        _pila_da[_j] = None  # il posto resta vuoto: si liberano le carte sopra
        self.eliminate.extend(_carte)
        return stato

    def _mosse_re_pozzo(self, stato) -> list:
        """Mosse legali: re_pozzo - ogni_pila(zona)(pozzi) -> fuori_gioco(eliminate) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.eliminate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('K',):
                    mosse.append(('re_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_re_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.eliminate.extend(_carte)
        return stato

    def _mosse_coppia_13(self, stato) -> list:
        """Mosse legali: coppia_13 - coppia(piramide, pozzi) fuori dal gioco se somma_target"""
        _libere = []  # (posto, carta) delle carte libere
        for _r, _riga in enumerate(self.piramide):
            for _c, _x in enumerate(_riga):
                if _x is not None and self._libera_piramide(self.piramide, _r, _c):
                    _libere.append((('piramide', _r, _c), _x))
        for _i, _p in enumerate(self.pozzi):
            if _p:
                _libere.append((('pozzi', _i, -1), _p[-1]))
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
            if _z in ('piramide',):  # nella piramide il posto resta vuoto
                self.eliminate.append(_pila[_pos])
                _pila[_pos] = None
                continue
            self.eliminate.append(_pila.pop(_pos))
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di pozzi."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.pozzi)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.pozzi[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_re_piramide(stato)
        mosse += self._mosse_re_pozzo(stato)
        mosse += self._mosse_coppia_13(stato)
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 're_piramide':
            stato = self._applica_re_piramide(stato, mossa)
        elif tipo == 're_pozzo':
            stato = self._applica_re_pozzo(stato, mossa)
        elif tipo == 'coppia_13':
            stato = self._applica_coppia_13(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzi': [list(_p) for _p in self.pozzi],
            'eliminate': list(self.eliminate),
            'piramide': [list(_p) for _p in self.piramide],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzi = [list(_p) for _p in salvato['pozzi']]
        self.eliminate = list(salvato['eliminate'])
        self.piramide = [list(_p) for _p in salvato['piramide']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.pozzi)), tuple(self.eliminate), tuple(map(tuple, self.piramide)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.eliminate))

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
    engine = GameEngine(game_class=ApophisWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Apophis_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.41), max(_sc, 0.78)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)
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

    # ── pozzi (griglia) ──
    _pozzi_x0 = margin_x + int((50 - BB_X) * _sx)
    _pozzi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzi_w, _pozzi_h = int(94 * _sc), int(71 * _sc)
    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 3, CARD_W + 4), 0
    _pozzi_nc, _pozzi_dr = 3, 0   # una sola fila
    pozzi_raw = data.get("pozzi", [])
    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []
    for _ci in range(3):
        _col = _pozzi_lst[_ci] if _ci < len(_pozzi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _pozzi_x0 + (_ci % _pozzi_nc) * _pozzi_dx,
            "y":          _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr + _ci * _pozzi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── eliminate (scarti) ──
    _eliminate_x0 = margin_x + int((272 - BB_X) * _sx)
    _eliminate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _eliminate_w, _eliminate_h = int(40 * _sc), int(71 * _sc)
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

    # ── piramide (piramide) ──
    _piramide_x0 = margin_x + int((26 - BB_X) * _sx)
    _piramide_y0 = margin_y + int((104 - BB_Y) * _sy)
    _piramide_w, _piramide_h = int(266 * _sc), int(263 * _sc)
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((189 - BB_X) * _sx)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice solo «tre pozzi invece di uno»: si è deciso che ogni pescata distribuisce tre carte scoperte, una su ciascun pozzo (versione consueta di Apophis), e non una carta alla volta su un pozzo a scelta.", "Nessun ridare: il tallone si usa una volta sola, come nel gioco base. La pagina non ne prevede per Apophis; i ridare sono citati come varianti a parte.", "Le carte in cima ai tre pozzi sono tutte libere e si possono accoppiare tra loro o con le carte libere della piramide.", "La carta in cima al tallone non è giocabile prima di essere distribuita sui pozzi.", "Vittoria come nel gioco base descritto dalla pagina: vanno eliminate tutte le carte, anche quelle di tallone e pozzi, non solo la piramide. Il risultato conta quindi tutte le carte non eliminate, mentre la pagina per il punteggio conta quelle rimaste nella piramide.", "Per accoppiare due carte della piramide devono essere entrambe già libere: non si elimina una carta insieme a quella che copre.", "Mazzo da 52 carte; la variante con il mazzo spagnolo da 48 non è considerata.", "Le eliminazioni non sono obbligatorie: si può distribuire dal tallone anche se ci sono coppie disponibili."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (1) al Re (13).\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: 3 pozzi e carte eliminate, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto, e la cima dei tre pozzi.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si dà una carta scoperta a ogni pozzo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: due carte della piramide, di cui una copre l'altra, non si eliminano insieme.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (1) al Re (13).\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: 3 pozzi e carte eliminate, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto, e la cima dei tre pozzi.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si dà una carta scoperta a ogni pozzo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: due carte della piramide, di cui una copre l'altra, non si eliminano insieme.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Pyramid_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Apophis", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Nessun ridare: il tallone si usa una volta sola, come nel gioco base. La pagina non ne prevede per Apophis; i ridare sono citati come varianti a parte.", "modifiche": [["cp", "distribuisci", "distribuisci_ridai", {"da": "tutta(zona)", "da_zona": "pozzi", "a": "pozzo", "a_zona": "tallone", "condizione": "tallone_vuoto", "effetto": "capovolgi"}]], "frasi": [["Nessun ridare: il tallone si usa una volta sola, come nel gioco base. La pagina non ne prevede per Apophis; i ridare sono citati come varianti a parte.", "Risposta «No»: il pozzo si ridà una volta (ribaltando i tre pozzi)."]]}, {"assunzione": "Le eliminazioni non sono obbligatorie: si può distribuire dal tallone anche se ci sono coppie disponibili.", "modifiche": [["q", "distribuisci", "ripiego"]], "frasi": [["Le eliminazioni non sono obbligatorie: si può distribuire dal tallone anche se ci sono coppie disponibili.", "Risposta «No»: le eliminazioni hanno la precedenza sulla distribuzione."]]}], "note": ["La carta in cima al tallone non è giocabile prima di essere distribuita sui pozzi.", "Mazzo da 52 carte; la variante con il mazzo spagnolo da 48 non è considerata.", "Vittoria come nel gioco base descritto dalla pagina: vanno eliminate tutte le carte, anche quelle di tallone e pozzi, non solo la piramide. Il risultato conta quindi tutte le carte non eliminate, mentre la pagina per il punteggio conta quelle rimaste nella piramide."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzi", "nome": "pozzi", "props": {"n": 3, "tipo_zona": "griglia"}, "tipo": "riga", "w": 94, "x": 50, "y": 12}, {"h": 71, "label": "Carte eliminate", "nome": "eliminate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 272, "y": 12}, {"h": 263, "label": "Piramide", "nome": "piramide", "props": {"n_righe": 4, "tipo_zona": "piramide"}, "tipo": "piramide", "w": 266, "x": 26, "y": 104}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 189, "y": 12}], "distrib": [{"carte": 7, "coperte": "nessuna", "schema": "piramide", "zona": "piramide"}, {"carte": 24, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (1) al Re (13).\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: 3 pozzi e carte eliminate, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto, e la cima dei tre pozzi.\n- Eliminazioni: i Re da soli; due carte giocabili che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si dà una carta scoperta a ogni pozzo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: due carte della piramide, di cui una copre l'altra, non si eliminano insieme.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Apophis_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "esposta(zona)", "da_zona": "piramide", "effetto": "nessuno", "nome": "re_piramide", "op": "", "param": "K"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "re_pozzo", "op": "", "param": "K"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "somma_target", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "piramide,pozzi", "effetto": "nessuno", "nome": "coppia_13", "op": "", "param": "13"}, {"a": "ogni_pila(zona)", "a_zona": "pozzi", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzi", "n": 3, "nome": "pozzi", "tipo": "griglia"}, {"etichetta": "Carte eliminate", "nome": "eliminate", "tipo": "scarti"}, {"etichetta": "Piramide", "nome": "piramide", "tipo": "piramide"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
