from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Quadriglia_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: di 2 in 2, in giro: dopo il Fante il Re, dopo la Donna l'Asso, dopo il Re il 2.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: un mazzetto centrale di 13 carte.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 83 carte coperte.\n"
        "- Altre zone: 8 basi attorno al mazzetto, con gli Assi e i 2 di un mazzo; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima del mazzetto centrale e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, una dall'Asso e una dal 2, in salita di 2 in 2 fino a 13 carte; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ribaltamenti del pozzo", "tipo": "intero", "min": 0, "max": 9, "default": 2},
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
                "nome": "centro",
                "tipo": "pila",
                "etichetta": "Pacchetto centrale"
            },
            {
                "nome": "basi",
                "tipo": "circolare",
                "etichetta": "Basi",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Quadriglia_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class QuadrigliaWiz:
    """Logica di una singola partita a S_Quadriglia_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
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
        self.centro: list = []  # pila singola
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.pozzo: list = []  # pila singola
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: scelte (8)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('1', 'c', False), ('1', 'q', False), ('1', 'f', False), ('1', 'p', False), ('2', 'c', False), ('2', 'q', False), ('2', 'f', False), ('2', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi[_i % len(self.basi)].append(_c)
        # centro: n_carte (13)
        self.centro.extend(_carte[_pos:_pos + 13])
        _pos += 13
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
                    "type": "s_quadriglia_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "centro": list(getattr(self, "centro", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "pozzo": list(getattr(self, "pozzo", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA pozzo_base           pozzo(pozzo) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,stesso_seme,passo:2,giro,massimo:13  EFF nessuno
    # MOSSA centro_base          cima(zona)(centro) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,stesso_seme,passo:2,giro,massimo:13  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se basi_complete(basi)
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

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 2 and len(_pila_a) < 13:
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_centro_base(self, stato) -> list:
        """Mosse legali: centro_base - cima(zona)(centro) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.centro, 1)] if self.centro else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 2 and len(_pila_a) < 13:
                    mosse.append(('centro_base', _i_da, _k, _i_a))
        return mosse

    def _applica_centro_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.centro
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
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
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_centro_base(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'centro_base':
            stato = self._applica_centro_base(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'centro': list(self.centro),
            'basi': [list(_p) for _p in self.basi],
            'pozzo': list(self.pozzo),
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.centro = list(salvato['centro'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.pozzo = list(salvato['pozzo'])
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.centro), tuple(map(tuple, self.basi)), tuple(self.pozzo),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() == 0) and not (not mosse_totali) and mosse_totali:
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
            if self._carte_rimaste() == 0:  # vittoria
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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=QuadrigliaWiz, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
        generator_fn=_genera_mazzo,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """Builder layout per S_Quadriglia_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 236, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.22), max(_sc, 0.95)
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

    # ── centro (pila) ──
    _centro_x0 = margin_x + int((145 - BB_X) * _sx)
    _centro_y0 = margin_y + int((154 - BB_Y) * _sy)
    _centro_w, _centro_h = int(40 * _sc), int(71 * _sc)
    _centro_dx, _centro_dy = max(_centro_w // 5, CARD_W + 4), 0
    _centro_nc, _centro_dr = 5, 0   # una sola fila
    centro_raw = data.get("centro", [])
    _centro_lst = centro_raw if isinstance(centro_raw, list) else []
    _centro_top = _centro_lst[-1] if _centro_lst else None
    nodi.append({
        "carta":      _centro_top,
        "x":          _centro_x0,
        "y":          _centro_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _centro_top is None,
        "depth":      len(_centro_lst),
        "carte":      len(_centro_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi (circolare) ──
    _basi_x0 = margin_x + int((71 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(177 * _sc), int(356 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 8, CARD_W + 4), 0
    _basi_nc, _basi_dr = 8, 0   # una sola fila
    basi_raw = data.get("basi", [])
    import math as _math
    _basi_lst  = basi_raw if isinstance(basi_raw, list) else []
    _cx_basi   = _basi_x0 + _basi_w // 2
    _cy_basi   = _basi_y0 + _basi_h // 2
    _raggio_basi = max(min(_basi_w, _basi_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(8):
        _ang  = 2 * _math.pi * _ci / 8 - _math.pi / 2
        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_basi + _raggio_basi * _math.cos(_ang)) - 24,
            "y":        int(_cy_basi + _raggio_basi * _math.sin(_ang)) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((88 - BB_Y) * _sy)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Nella prima sequenza riportata dalla pagina manca il 5: è un errore di stampa evidente, si legge A, 3, 5, 7, 9, J, K, 2, 4, 6, 8, 10, Q (passi di due, 13 carte).", "Le basi sono 8 (un Asso e un 2 per seme), perché 8 basi da 13 carte esauriscono le 104 carte; la pagina dice solo di togliere dal mazzo Assi e 2. Ogni base è per un seme preciso.", "Il pacchetto centrale ha 13 carte prese dalla cima del mazzo, senza imporre valori diversi: il formato non sa estrarre un valore per volta. Gli A e i 2 delle basi si tolgono prima del pacchetto, quindi il pacchetto non contiene l'Asso e il 2 destinati alle basi.", "Il pacchetto centrale è scoperto e si gioca solo la carta in cima; la pagina dice solo che «quando serve» se ne prende una carta per volta, quindi si può giocare in qualsiasi momento.", "Il pozzo è vuoto all'inizio; il tallone si gira una carta per volta. Una carta girata che può andare su una base va nel pozzo e da lì sulla base: l'effetto è lo stesso di metterla subito sulla base.", "Ripetizione indicata dalla pagina: il pozzo si ribalta al massimo due volte (n_round = 2, tre passate in tutto, «Smazzate: tre»), senza mescolare.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce); vittoria con tutte le basi complete.", "Le carte sulle basi non tornano sul tavolo; la pagina non lo permette."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 2 in 2, in giro: dopo il Fante il Re, dopo la Donna l'Asso, dopo il Re il 2.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: un mazzetto centrale di 13 carte.\n- Carte coperte: nessuna.\n- Tallone: 83 carte coperte.\n- Altre zone: 8 basi attorno al mazzetto, con gli Assi e i 2 di un mazzo; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del mazzetto centrale e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, una dall'Asso e una dal 2, in salita di 2 in 2 fino a 13 carte; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 2 in 2, in giro: dopo il Fante il Re, dopo la Donna l'Asso, dopo il Re il 2.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: un mazzetto centrale di 13 carte.\n- Carte coperte: nessuna.\n- Tallone: 83 carte coperte.\n- Altre zone: 8 basi attorno al mazzetto, con gli Assi e i 2 di un mazzo; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del mazzetto centrale e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, una dall'Asso e una dal 2, in salita di 2 in 2 fino a 13 carte; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Quadriglia", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il pacchetto centrale è scoperto e si gioca solo la carta in cima; la pagina dice solo che «quando serve» se ne prende una carta per volta, quindi si può giocare in qualsiasi momento.", "modifiche": [["q", "centro_base", "ripiego"]], "frasi": [["Il pacchetto centrale è scoperto e si gioca solo la carta in cima; la pagina dice solo che «quando serve» se ne prende una carta per volta, quindi si può giocare in qualsiasi momento.", "Risposta «No»: il pacchetto centrale si usa solo quando non ci sono altre mosse."]]}, {"assunzione": "Le carte sulle basi non tornano sul tavolo; la pagina non lo permette.", "modifiche": [["cp", "pesca", "pesca_riporta_basi", {"da": "ogni_pila(zona)", "da_zona": "basi", "effetto": "nessuno", "param": ""}]], "frasi": [["Le carte sulle basi non tornano sul tavolo; la pagina non lo permette.", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}, {"assunzione": "Ripetizione indicata dalla pagina: il pozzo si ribalta al massimo due volte (n_round = 2, tre passate in tutto, «Smazzate: tre»), senza mescolare.", "modifiche": [["p", "n_round", {"default": 1}]], "frasi": [["Ripetizione indicata dalla pagina: il pozzo si ribalta al massimo due volte (n_round = 2, tre passate in tutto, «Smazzate: tre»), senza mescolare.", "Risposta «No»: un solo ribaltamento (due passaggi in tutto)."]]}], "note": ["Il pozzo è vuoto all'inizio; il tallone si gira una carta per volta. Una carta girata che può andare su una base va nel pozzo e da lì sulla base: l'effetto è lo stesso di metterla subito sulla base.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce); vittoria con tutte le basi complete."]}, "builder_originale": {"codice": "def build_s_quadriglia_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Quadriglia_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 356\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.22), max(_sc, 0.0)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── centro (pila) ──\n    _centro_x0 = margin_x + int((145 - BB_X) * _sx)\n    _centro_y0 = margin_y + int((154 - BB_Y) * _sy)\n    _centro_w, _centro_h = int(40 * _sc), int(71 * _sc)\n    _centro_dx, _centro_dy = max(_centro_w // 5, CARD_W + 4), 0\n    _centro_nc, _centro_dr = 5, 0   # una sola fila\n    centro_raw = data.get(\"centro\", [])\n    _centro_lst = centro_raw if isinstance(centro_raw, list) else []\n    _centro_top = _centro_lst[-1] if _centro_lst else None\n    nodi.append({\n        \"carta\":      _centro_top,\n        \"x\":          _centro_x0,\n        \"y\":          _centro_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _centro_top is None,\n        \"depth\":      len(_centro_lst),\n        \"carte\":      len(_centro_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── basi (circolare) ──\n    _basi_x0 = margin_x + int((71 - BB_X) * _sx)\n    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_w, _basi_h = int(177 * _sc), int(356 * _sc)\n    _basi_dx, _basi_dy = max(_basi_w // 8, CARD_W + 4), 0\n    _basi_nc, _basi_dr = 8, 0   # una sola fila\n    basi_raw = data.get(\"basi\", [])\n    import math as _math\n    _basi_lst  = basi_raw if isinstance(basi_raw, list) else []\n    _cx_basi   = _basi_x0 + _basi_w // 2\n    _cy_basi   = _basi_y0 + _basi_h // 2\n    _raggio_basi = max(min(_basi_w, _basi_h) // 2 - CARD_H // 2, CARD_H)\n    for _ci in range(8):\n        _ang  = 2 * _math.pi * _ci / 8 - _math.pi / 2\n        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else None\n        # pila (lista di carte, se ne vede la cima) o carta sola\n        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila\n        nodi.append({\n            \"carta\":    _carta,\n            \"x\":        int(_cx_basi + _raggio_basi * _math.cos(_ang)) - 24,\n            \"y\":        int(_cy_basi + _raggio_basi * _math.sin(_ang)) - 32,\n            \"visibile\": True,\n            \"vuoto\":    _carta is None,\n            \"depth\":    len(_pila) if isinstance(_pila, list) else 0,\n            \"carte\":    len(_pila) if isinstance(_pila, list) else 0,\n        })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((272 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((289 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_s_quadriglia_wiz"}, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pacchetto centrale", "nome": "centro", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 145, "y": 154}, {"h": 356, "label": "Basi", "nome": "basi", "props": {"n": 8, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 177, "x": 71, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 88}], "distrib": [{"carte": 8, "coperte": "nessuna", "scelte": "A:c,A:q,A:f,A:p,2:c,2:q,2:f,2:p", "schema": "scelte", "zona": "basi"}, {"carte": 13, "coperte": "nessuna", "schema": "n_carte", "zona": "centro"}, {"carte": 83, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 2 in 2, in giro: dopo il Fante il Re, dopo la Donna l'Asso, dopo il Re il 2.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: un mazzetto centrale di 13 carte.\n- Carte coperte: nessuna.\n- Tallone: 83 carte coperte.\n- Altre zone: 8 basi attorno al mazzetto, con gli Assi e i 2 di un mazzo; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del mazzetto centrale e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, una dall'Asso e una dal 2, in salita di 2 in 2 fino a 13 carte; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Quadriglia_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "", "param": "sale,stesso_seme,passo:2,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "centro", "effetto": "nessuno", "nome": "centro_base", "op": "", "param": "sale,stesso_seme,passo:2,giro,massimo:13"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ribaltamenti del pozzo", "max": 9, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pacchetto centrale", "nome": "centro", "tipo": "pila"}, {"etichetta": "Basi", "n": 8, "nome": "basi", "sistemate": true, "tipo": "circolare"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}]}
