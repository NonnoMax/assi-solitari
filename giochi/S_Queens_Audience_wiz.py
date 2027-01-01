from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Queens_Audience_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dal Fante al 2 sulle basi; Asso e Fante, Re e Donna fanno coppia.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 posti in quadrato, l'anticamera, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 36 carte coperte.\n"
        "- Altre zone: scarti, camera delle udienze e 4 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle dell'anticamera e la cima degli scarti.\n"
        "- Eliminazioni: il Re e la Donna dello stesso seme, che vanno nella camera delle udienze.\n"
        "- Basi: una per seme, aperta dal Fante con l'Asso dello stesso seme, in discesa fino al 2; le carte non tornano indietro.\n"
        "- Spostamenti: nell'anticamera non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito con la cima degli scarti o, se sono vuoti, dal tallone.\n"
        "- Uso del tallone: si gira una carta alla volta sugli scarti, solo quando non ci sono altre mosse.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sistemate: 4 coppie nella camera e 4 basi complete.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non sistemate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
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
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Anticamera",
                "n": 16,
                "disposizione": "celle:1,0;2,0;3,0;4,0;5,1;5,2;5,3;5,4;4,5;3,5;2,5;1,5;0,4;0,3;0,2;0,1"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "scarti",
                "tipo": "pila",
                "etichetta": "Scarti"
            },
            {
                "nome": "udienze",
                "tipo": "scarti",
                "etichetta": "Camera delle udienze",
                "disposizione": "celle:2.5,3"
            },
            {
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi per seme",
                "disposizione": "celle:1,2;2,2;3,2;4,2"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Queens_Audience_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class QueensAudienceWiz:
    """Logica di una singola partita a S_Queens_Audience_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.riserva: list = [[] for _ in range(16)]  # 16 pile
        self.tallone: list = []  # pila singola
        self.scarti: list = []  # pila singola
        self.udienze: list = []  # pila singola (carte uscite dal gioco)
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riserva: a_giro (16)
        for _i in range(16):  # una carta per pila, a giro
            self.riserva[_i % len(self.riserva)].append(_carte[_pos + _i])
        _pos += 16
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
                    "type": "s_queens_audience_wiz",
                    "data": {
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                        "udienze": list(getattr(self, "udienze", [])),
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_scarti        cima(zona)(scarti) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_tallone       cima(zona)(tallone) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF obbligatoria
    # MOSSA coppia_reale         coppia(zona)(riserva,scarti) -> fuori_gioco(udienze)  SE stesso_seme  EFF nessuno
    # MOSSA coppia_base          coppia(zona)(riserva,scarti) -> base_del_seme(zona)(basi)  SE stesso_seme  EFF nessuno
    # MOSSA costruisci_base      ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi)  SE scende_stesso_seme  EFF nessuno
    # MOSSA costruisci_base_scarti pozzo(scarti) -> base_del_seme(zona)(basi)  SE scende_stesso_seme  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(scarti)  SE nessuna_altra_mossa  PAR 1  EFF nessuno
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

    def _mosse_riempi_scarti(self, stato) -> list:
        """Mosse legali: riempi_scarti - cima(zona)(scarti) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.scarti, 1)] if self.scarti else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_scarti', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_scarti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.scarti
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_tallone(self, stato) -> list:
        """Mosse legali: riempi_tallone - cima(zona)(tallone) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_coppia_reale(self, stato) -> list:
        """Mosse legali: coppia_reale - coppia(riserva, scarti) fuori dal gioco se stesso_seme"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.riserva):
            if _p:
                _libere.append((('riserva', _i, -1), _p[-1]))
        if self.scarti:
            _libere.append((('scarti', None, -1), self.scarti[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][1], []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if len({_c[1] for _c in _g}) == 1:
                        mosse.append(('coppia_reale', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_reale(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.udienze.append(_pila.pop(_pos))
        return stato

    def _ammesse_coppia_reale(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _valore(_z, _i, _pos):
            _p = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            return _p[_pos][0]

        return [_m for _m in mosse
                if all(_valore(*_p) in ('Q', 'K') for _p in _m[1])]

    def _mosse_coppia_base(self, stato) -> list:
        """Mosse legali: coppia_base - coppia(riserva, scarti) fuori dal gioco se stesso_seme"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.riserva):
            if _p:
                _libere.append((('riserva', _i, -1), _p[-1]))
        if self.scarti:
            _libere.append((('scarti', None, -1), self.scarti[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][1], []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if len({_c[1] for _c in _g}) == 1:
                        mosse.append(('coppia_base', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_base(self, stato, mossa):
        # Le carte del gruppo aprono insieme la base in basi.
        _prese = []
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            _prese.append(_pila.pop(_pos))
        _prese.sort(key=self._rango)  # sotto la più bassa: in cima resta quella da cui si scende
        for _c in _prese:
            self.basi[_c[1]].append(_c)
        return stato

    def _ammesse_coppia_base(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _valore(_z, _i, _pos):
            _p = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            return _p[_pos][0]

        return [_m for _m in mosse
                if all(_valore(*_p) in ('J', '1') for _p in _m[1])]

    def _mosse_costruisci_base(self, stato) -> list:
        """Mosse legali: costruisci_base - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('costruisci_base', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_base_scarti(self, stato) -> list:
        """Mosse legali: costruisci_base_scarti - pozzo(scarti) -> base_del_seme(zona)(basi) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.scarti, 1)] if self.scarti else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('costruisci_base_scarti', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_base_scarti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.scarti
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a scarti; ribalta scarti quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.scarti.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.scarti[::-1]
            self.scarti.clear()
            self._giri_pesca += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi_scarti(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi_tallone(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_coppia_reale(self._mosse_coppia_reale(stato))
        mosse += self._ammesse_coppia_base(self._mosse_coppia_base(stato))
        mosse += self._mosse_costruisci_base(stato)
        mosse += self._mosse_costruisci_base_scarti(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_scarti':
            stato = self._applica_riempi_scarti(stato, mossa)
        elif tipo == 'riempi_tallone':
            stato = self._applica_riempi_tallone(stato, mossa)
        elif tipo == 'coppia_reale':
            stato = self._applica_coppia_reale(stato, mossa)
        elif tipo == 'coppia_base':
            stato = self._applica_coppia_base(stato, mossa)
        elif tipo == 'costruisci_base':
            stato = self._applica_costruisci_base(stato, mossa)
        elif tipo == 'costruisci_base_scarti':
            stato = self._applica_costruisci_base_scarti(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'riserva': [list(_p) for _p in self.riserva],
            'tallone': list(self.tallone),
            'scarti': list(self.scarti),
            'udienze': list(self.udienze),
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
        }

    def _ripristina(self, salvato: dict):
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.tallone = list(salvato['tallone'])
        self.scarti = list(salvato['scarti'])
        self.udienze = list(salvato['udienze'])
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.riserva)), tuple(self.tallone), tuple(self.scarti), tuple(self.udienze), tuple(tuple(_p) for _p in self.basi.values()),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi.values()) + len(self.udienze))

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
    engine = GameEngine(game_class=QueensAudienceWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Queens_Audience_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 248, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.53), max(_sc, 1.12)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((59 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(201 * _sc), int(356 * _sc)
    _riserva_nc = 4   # pile per riga
    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0
    _riserva_dr = max(_riserva_h // 4, CARD_H + 4)   # passo tra le righe
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    for _ci, (_x, _y) in enumerate([(1.0, 0.0), (2.0, 0.0), (3.0, 0.0), (4.0, 0.0), (5.0, 1.0), (5.0, 2.0), (5.0, 3.0), (5.0, 4.0), (4.0, 5.0), (3.0, 5.0), (2.0, 5.0), (1.0, 5.0), (0.0, 4.0), (0.0, 3.0), (0.0, 2.0), (0.0, 1.0)]):
        _pila = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _riserva_cop[_ci] if isinstance(_riserva_cop, list) and _ci < len(_riserva_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _riserva_x0 + int(_x * (CARD_W + GAP_X)),
            "y":          _riserva_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(64 * _sc)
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

    # ── scarti (pila) ──
    _scarti_x0 = margin_x + int((12 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((303 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(64 * _sc)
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

    # ── udienze (scarti) ──
    _udienze_x0 = margin_x + int((145 - BB_X) * _sx)
    _udienze_y0 = margin_y + int((197 - BB_Y) * _sy)
    _udienze_w, _udienze_h = int(40 * _sc), int(64 * _sc)
    _udienze_dx, _udienze_dy = max(_udienze_w // 5, CARD_W + 4), 0
    _udienze_nc, _udienze_dr = 5, 0   # una sola fila
    udienze_raw = data.get("udienze", [])
    _udienze_lst = [list(udienze_raw or [])]
    _udienze_cop = data.get("udienze_coperte", [0] * len(_udienze_lst))
    for _ci, (_x, _y) in enumerate([(2.5, 3.0)]):
        _pila = _udienze_lst[_ci] if _ci < len(_udienze_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _udienze_cop[_ci] if isinstance(_udienze_cop, list) and _ci < len(_udienze_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((59 - BB_X) * _sx) + int(_x * (CARD_W + GAP_X)),
            "y":          margin_y + int((12 - BB_Y) * _sy) + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((100 - BB_X) * _sx)
    _basi_y0 = margin_y + int((133 - BB_Y) * _sy)
    _basi_w, _basi_h = int(118 * _sc), int(64 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", {})
    _basi_lst = list(basi_raw.values()) if isinstance(basi_raw, dict) else list(basi_raw or [])
    _basi_cop = data.get("basi_coperte", [0] * len(_basi_lst))
    for _ci, (_x, _y) in enumerate([(1.0, 2.0), (2.0, 2.0), (3.0, 2.0), (4.0, 2.0)]):
        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi_cop[_ci] if isinstance(_basi_cop, list) and _ci < len(_basi_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((59 - BB_X) * _sx) + int(_x * (CARD_W + GAP_X)),
            "y":          margin_y + int((12 - BB_Y) * _sy) + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La riserva è rappresentata graficamente come una griglia 4×4, coerentemente con la disposizione quadrata descritta nella fonte.", "Le 36 carte non distribuite inizialmente nella riserva costituiscono il tallone.", "La camera delle udienze è rappresentata come zona separata di tipo scarti, destinata a contenere le coppie reali e le basi.", "La pagina indica dodici carte destinate alla camera delle udienze, ma le regole specificano quattro coppie Re-Donna e quattro coppie Fante-Asso, per un totale di sedici carte iniziali. Si considera prevalente la descrizione dettagliata delle combinazioni.", "Le coppie si formano con le carte dell'anticamera e la cima degli scarti; il giocatore sceglie quando formarle.", "I posti vuoti si riempiono subito, prima con la cima degli scarti e altrimenti con il tallone.", "La partita è persa quando il tallone è finito e non restano mosse."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dal Fante al 2 sulle basi; Asso e Fante, Re e Donna fanno coppia.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato, l'anticamera, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: scarti, camera delle udienze e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dell'anticamera e la cima degli scarti.\n- Eliminazioni: il Re e la Donna dello stesso seme, che vanno nella camera delle udienze.\n- Basi: una per seme, aperta dal Fante con l'Asso dello stesso seme, in discesa fino al 2; le carte non tornano indietro.\n- Spostamenti: nell'anticamera non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima degli scarti o, se sono vuoti, dal tallone.\n- Uso del tallone: si gira una carta alla volta sugli scarti, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sistemate: 4 coppie nella camera e 4 basi complete.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dal Fante al 2 sulle basi; Asso e Fante, Re e Donna fanno coppia.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato, l'anticamera, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: scarti, camera delle udienze e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dell'anticamera e la cima degli scarti.\n- Eliminazioni: il Re e la Donna dello stesso seme, che vanno nella camera delle udienze.\n- Basi: una per seme, aperta dal Fante con l'Asso dello stesso seme, in discesa fino al 2; le carte non tornano indietro.\n- Spostamenti: nell'anticamera non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima degli scarti o, se sono vuoti, dal tallone.\n- Uso del tallone: si gira una carta alla volta sugli scarti, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sistemate: 4 coppie nella camera e 4 basi complete.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Queen%27s_Audience", "regole_non_esprimibili": [], "titolo": "Queen's Audience", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "I posti vuoti si riempiono subito, prima con la cima degli scarti e altrimenti con il tallone.", "modifiche": [["m", "riempi_scarti", {"effetto": "nessuno"}], ["m", "riempi_tallone", {"effetto": "nessuno"}]], "frasi": [["I posti vuoti si riempiono subito, prima con la cima degli scarti e altrimenti con il tallone.", "Risposta «No»: riempire i posti vuoti è facoltativo."]]}], "note": ["La camera delle udienze è rappresentata come zona separata di tipo scarti, destinata a contenere le coppie reali e le basi.", "La riserva è rappresentata graficamente come una griglia 4×4, coerentemente con la disposizione quadrata descritta nella fonte.", "Le 36 carte non distribuite inizialmente nella riserva costituiscono il tallone."]}, "builder_originale": null, "designer": [{"h": 356, "label": "Anticamera", "nome": "riserva", "props": {"disposizione": "celle:1,0;2,0;3,0;4,0;5,1;5,2;5,3;5,4;4,5;3,5;2,5;1,5;0,4;0,3;0,2;0,1", "n": 16, "n_cols": 4, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 201, "x": 59, "y": 12}, {"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Scarti", "nome": "scarti", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 303}, {"h": 64, "label": "Camera delle udienze", "nome": "udienze", "props": {"disposizione": "celle:2.5,3", "tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 145, "y": 197}, {"h": 64, "label": "Basi per seme", "nome": "basi", "props": {"disposizione": "celle:1,2;2,2;3,2;4,2", "n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 100, "y": 133}], "distrib": [{"carte": 16, "coperte": "nessuna", "schema": "a_giro", "zona": "riserva"}, {"carte": 36, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dal Fante al 2 sulle basi; Asso e Fante, Re e Donna fanno coppia.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato, l'anticamera, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: scarti, camera delle udienze e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dell'anticamera e la cima degli scarti.\n- Eliminazioni: il Re e la Donna dello stesso seme, che vanno nella camera delle udienze.\n- Basi: una per seme, aperta dal Fante con l'Asso dello stesso seme, in discesa fino al 2; le carte non tornano indietro.\n- Spostamenti: nell'anticamera non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima degli scarti o, se sono vuoti, dal tallone.\n- Uso del tallone: si gira una carta alla volta sugli scarti, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sistemate: 4 coppie nella camera e 4 basi complete.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Queens_Audience_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "scarti", "effetto": "obbligatoria", "nome": "riempi_scarti", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_tallone", "op": "", "param": ""}, {"a": "fuori_gioco", "a_zona": "udienze", "condizione": "stesso_seme", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "riserva,scarti", "effetto": "nessuno", "nome": "coppia_reale", "op": "", "param": "| solo:Q+K"}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "riserva,scarti", "effetto": "nessuno", "nome": "coppia_base", "op": "", "param": "| solo:J+1"}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "costruisci_base", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "pozzo", "da_zona": "scarti", "effetto": "nessuno", "nome": "costruisci_base_scarti", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "scarti", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "celle:1,0;2,0;3,0;4,0;5,1;5,2;5,3;5,4;4,5;3,5;2,5;1,5;0,4;0,3;0,2;0,1", "etichetta": "Anticamera", "n": 16, "nome": "riserva", "tipo": "griglia"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Scarti", "nome": "scarti", "tipo": "pila"}, {"disposizione": "celle:2.5,3", "etichetta": "Camera delle udienze", "nome": "udienze", "tipo": "scarti"}, {"disposizione": "celle:1,2;2,2;3,2;4,2", "etichetta": "Basi per seme", "nome": "basi", "tipo": "basi_seme"}]}
