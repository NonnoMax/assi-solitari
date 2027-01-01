from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Tuts_Tomb_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (3); Con rimescolamento (no); Max ribaltamenti (3).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto), con il Re di picche in punta.\n"
        "- Carte coperte: non applicabile.\n"
        "- Tallone: 24 carte coperte.\n"
        "- Altre zone: pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e la cima del pozzo.\n"
        "- Eliminazioni: un Re da solo o due carte che insieme fanno 13.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: la piramide è vuota.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste nella piramide (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 3},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_round", "etichetta": "Max ribaltamenti", "tipo": "intero", "min": 0, "max": 99, "default": 3},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste nella piramide", "Frequenza")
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
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "scarti",
                "tipo": "scarti",
                "etichetta": "Coppie eliminate"
            },
            {
                "nome": "piramide",
                "tipo": "piramide",
                "etichetta": "Piramide"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Tuts_Tomb_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class TutsTombWiz:
    """Logica di una singola partita a S_Tuts_Tomb_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=3, carte_pescate=3, rimescola=False, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        self.piramide: list = []  # lista di liste [piramide]
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # piramide: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('K', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        _carte[_pos:_pos] = _scelte  # in cima: le prime date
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
                    "type": "s_tuts_tomb_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                        "piramide": [list(riga) for riga in getattr(self, "piramide", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA re_piramide          esposta(zona)(piramide) -> fuori_gioco(scarti)  SE re_singolo  EFF nessuno
    # MOSSA re_pozzo             pozzo(pozzo) -> fuori_gioco(scarti)  SE re_singolo  EFF nessuno
    # MOSSA coppia               coppia(zona)(piramide,pozzo) -> fuori_gioco(scarti)  SE somma_target  PAR 13  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 3  EFF ricicla_illimitato
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(piramide)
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
        """Mosse legali: re_piramide - esposta(zona)(piramide) -> fuori_gioco(scarti)"""
        mosse = []
        _sorgenti = [(_r, _riga, _c) for _r, _riga in enumerate(self.piramide)
                     for _c in range(len(_riga))
                     if _riga[_c] is not None and self._libera_piramide(self.piramide, _r, _c)]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None
                if _da_carta[0] == self.VALORI[-1]:
                    mosse.append(('re_piramide', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_re_piramide(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.piramide[_i_da]
        _carte = [_pila_da[_j]]
        _pila_da[_j] = None  # il posto resta vuoto: si liberano le carte sopra
        self.scarti.extend(_carte)
        return stato

    def _mosse_re_pozzo(self, stato) -> list:
        """Mosse legali: re_pozzo - pozzo(pozzo) -> fuori_gioco(scarti) se re_singolo"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] == self.VALORI[-1]:
                    mosse.append(('re_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_re_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti.extend(_carte)
        return stato

    def _mosse_coppia(self, stato) -> list:
        """Mosse legali: coppia - coppia(piramide, pozzo) fuori dal gioco se somma_target"""
        _libere = []  # (posto, carta) delle carte libere
        for _r, _riga in enumerate(self.piramide):
            for _c, _x in enumerate(_riga):
                if _x is not None and self._libera_piramide(self.piramide, _r, _c):
                    _libere.append((('piramide', _r, _c), _x))
        if self.pozzo:
            _libere.append((('pozzo', None, -1), self.pozzo[-1]))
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
                        mosse.append(('coppia', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            if _z in ('piramide',):  # nella piramide il posto resta vuoto
                self.scarti.append(_pila[_pos])
                _pila[_pos] = None
                continue
            self.scarti.append(_pila.pop(_pos))
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        if self.pozzo and self._giri_pesca < self.N_ROUND:
            return [('pesca', 'ricicla', 0, None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            if self.RIMESCOLA:  # «Con rimescolamento»
                self._rng.shuffle(self.tallone)  # il nuovo tallone si rimescola
            self._giri_pesca += 1
        return stato

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return (self.RIMESCOLA and mossa[0] in ('pesca',) and mossa[1] == 'ricicla')

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_re_piramide(stato)
        mosse += self._mosse_re_pozzo(stato)
        mosse += self._mosse_coppia(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 're_piramide':
            stato = self._applica_re_piramide(stato, mossa)
        elif tipo == 're_pozzo':
            stato = self._applica_re_pozzo(stato, mossa)
        elif tipo == 'coppia':
            stato = self._applica_coppia(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'scarti': list(self.scarti),
            'piramide': [list(_p) for _p in self.piramide],
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.scarti = list(salvato['scarti'])
        self.piramide = [list(_p) for _p in salvato['piramide']]
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(self.scarti), tuple(map(tuple, self.piramide)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(piramide)."""
        return sum(_c is not None for _r in self.piramide for _c in _r)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (all(_c is None for _r in self.piramide for _c in _r)) and not (not mosse_totali) and mosse_totali:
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
                if self._casuale(mossa):
                    continue  # mossa a caso: il look-ahead non la esplora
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
            if self._casuale(mossa):
                continue  # mossa a caso: il suo esito non si conosce prima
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
            if all(_c is None for _r in self.piramide for _c in _r):  # vittoria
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
                    # l'esito di una mossa a caso non si conosce prima: vale
                    # la posizione di partenza (il look-ahead non la esplora)
                    if self._casuale(mossa):
                        v = attuale
                    else:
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
    engine = GameEngine(game_class=TutsTombWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Tuts_Tomb_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 348
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.32), max(_sc, 0.92)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)
    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0
    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila
    pozzo_raw = data.get("pozzo", [])
    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []
    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None
    nodi.append({
        "carta":      _pozzo_top,
        "x":          _pozzo_x0,
        "y":          _pozzo_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pozzo_top is None,
        "depth":      len(_pozzo_lst),
        "carte":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)
    })

    # ── scarti (scarti) ──
    _scarti_x0 = margin_x + int((272 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((12 - BB_Y) * _sy)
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

    # ── piramide (piramide) ──
    _piramide_x0 = margin_x + int((41 - BB_X) * _sx)
    _piramide_y0 = margin_y + int((90 - BB_Y) * _sy)
    _piramide_w, _piramide_h = int(236 * _sc), int(270 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La variante descrive solo le differenze: tutto il resto (piramide di 7 file da 28 carte, carte libere, coppie a somma 13, Re eliminati da soli) è preso dalle regole di Pyramid sulla stessa pagina.", "«The King of Spades is laid down first... atop a pyramid» è stato inteso così: il Re di picche è la carta al vertice e fa parte delle 28 carte della piramide.", "«Dealing three cards at a time» è stato inteso come 3 carte girate dal tallone al pozzo, con giocabile solo quella in cima.", "«Repeating until no matches can be made» è stato inteso come ribaltamenti ripetuti del pozzo finché un giro permette ancora eliminazioni, con un massimo dato dal parametro «Max ribaltamenti» (predefinito 3).", "Per la vittoria basta svuotare la piramide, come dicono l'obiettivo iniziale e il punteggio della pagina. La stessa sezione delle regole dice anche che per vincere devono uscire tutte le carte, comprese quelle del tallone, e la variante non specifica quale criterio usare.", "Entrambe le carte di una coppia devono essere libere: la pagina cita versioni che permettono di accoppiare una carta con quella che copre, ma non le attribuisce a Tut's Tomb.", "Il tallone è coperto, come nelle regole base; la pagina dice che nella versione Microsoft Solitaire Collection le carte del tallone sono scoperte."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: Carte per pescata, da 1 a 5 (3); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto), con il Re di picche in punta.\n- Carte coperte: non applicabile.\n- Tallone: 24 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e la cima del pozzo.\n- Eliminazioni: un Re da solo o due carte che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la piramide è vuota.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nella piramide (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: Carte per pescata, da 1 a 5 (3); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto), con il Re di picche in punta.\n- Carte coperte: non applicabile.\n- Tallone: 24 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e la cima del pozzo.\n- Eliminazioni: un Re da solo o due carte che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la piramide è vuota.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nella piramide (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Pyramid_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Tut's Tomb (King Tut)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "«Repeating until no matches can be made» è stato inteso come ribaltamenti ripetuti del pozzo finché un giro permette ancora eliminazioni, con un massimo dato dal parametro «Max ribaltamenti» (predefinito 3).", "modifiche": [["p", "n_round", {"default": 0}]], "frasi": [["«Repeating until no matches can be made» è stato inteso come ribaltamenti ripetuti del pozzo finché un giro permette ancora eliminazioni, con un massimo dato dal parametro «Max ribaltamenti» (predefinito 3).", "Risposta «No»: il pozzo non si ribalta: un solo passaggio."]]}]}, "builder_originale": {"codice": "def build_s_tuts_tomb_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Tuts_Tomb_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 348\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.32), max(_sc, 0.92)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── scarti (scarti) ──\n    _scarti_x0 = margin_x + int((272 - BB_X) * _sx)\n    _scarti_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _scarti_w, _scarti_h = int(40 * _sc), int(71 * _sc)\n    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0\n    _scarti_nc, _scarti_dr = 5, 0   # una sola fila\n    scarti_raw = data.get(\"scarti\", [])\n    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []\n    _scarti_top = _scarti_lst[-1] if _scarti_lst else None\n    nodi.append({\n        \"carta\":      _scarti_top,\n        \"x\":          _scarti_x0,\n        \"y\":          _scarti_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _scarti_top is None,\n        \"depth\":      len(_scarti_lst),\n        \"carte\":      len(_scarti_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── piramide (piramide) ──\n    _piramide_x0 = margin_x + int((41 - BB_X) * _sx)\n    _piramide_y0 = margin_y + int((90 - BB_Y) * _sy)\n    _piramide_w, _piramide_h = int(236 * _sc), int(270 * _sc)\n    _piramide_dx, _piramide_dy = max(_piramide_w // 5, CARD_W + 4), 0\n    _piramide_nc, _piramide_dr = 5, 0   # una sola fila\n    piramide_raw = data.get(\"piramide\", [])\n    # -- piramide (piramide): struttura triangolare --\n    _piramide_lst = piramide_raw if isinstance(piramide_raw, list) else []\n    _piramide_nr = max((len(_r) for _r in _piramide_lst), default=1)   # carte della fila più larga\n    _piramide_px = max(CARD_W // 2, min(col_w, (width - _piramide_x0 - margin_x - CARD_W) // max(1, _piramide_nr - 1)))\n    _piramide_py = CARD_H // 2\n    for _r, _riga in enumerate(_piramide_lst):\n        _xr = _piramide_x0 + (_piramide_nr - len(_riga)) * _piramide_px // 2   # fila centrata\n        for _c, _carta in enumerate(_riga):\n            nodi.append({\n                \"carta\":    _carta if _carta is not None else None,\n                \"x\":        _xr + _c * _piramide_px,\n                \"y\":        _piramide_y0 + _r * _piramide_py,\n                \"visibile\": _carta is not None,\n                \"vuoto\":    _carta is None,\n                \"riga\":     _r,\n                \"col\":      _c,\n                \"depth\":    0,\n            })\n\n    return nodi", "nome": "build_s_tuts_tomb_wiz"}, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 71, "label": "Coppie eliminate", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 272, "y": 12}, {"h": 270, "label": "Piramide", "nome": "piramide", "props": {"n_righe": 4, "tipo_zona": "piramide"}, "tipo": "piramide", "w": 236, "x": 41, "y": 90}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "K:p", "schema": "scelte", "zona": "piramide"}, {"carte": 7, "coperte": "nessuna", "schema": "piramide", "zona": "piramide"}, {"carte": 23, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "piramide"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste nella piramide", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: Carte per pescata, da 1 a 5 (3); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto), con il Re di picche in punta.\n- Carte coperte: non applicabile.\n- Tallone: 24 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto e la cima del pozzo.\n- Eliminazioni: un Re da solo o due carte che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la piramide è vuota.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nella piramide (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Tuts_Tomb_wiz", "risultato": "carte_in(piramide)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scarti", "condizione": "re_singolo", "condizione2": "sempre", "da": "esposta(zona)", "da_zona": "piramide", "effetto": "nessuno", "nome": "re_piramide", "op": "", "param": ""}, {"a": "fuori_gioco", "a_zona": "scarti", "condizione": "re_singolo", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "re_pozzo", "op": "", "param": ""}, {"a": "fuori_gioco", "a_zona": "scarti", "condizione": "somma_target", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "piramide,pozzo", "effetto": "nessuno", "nome": "coppia", "op": "", "param": "13"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_illimitato", "nome": "pesca", "op": "", "param": "3"}], "params": [{"chiave": "n_round", "default": 3, "etichetta": "Max ribaltamenti", "max": 99, "min": 0, "tipo": "intero"}, {"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Coppie eliminate", "nome": "scarti", "tipo": "scarti"}, {"etichetta": "Piramide", "nome": "piramide", "tipo": "piramide"}]}
