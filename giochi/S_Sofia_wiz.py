from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Sofia_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dal 2 all'Asso, che è la carta più alta.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: griglia di 4 righe da 8 carte: ogni colonna ha il suo valore, da 7 ad Asso.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 72 carte coperte.\n"
        "- Altre zone: pozzo e scarti, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della griglia e la cima del pozzo.\n"
        "- Eliminazioni: due carte uguali per valore e seme dal 2 al 6, nella griglia, tra griglia e pozzo o tra tallone e pozzo; dal 7 all'Asso si scarta la carta uguale a una già a posto.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: in un posto vuoto va solo la carta giusta: il valore della colonna e il seme della riga; può venire dalla griglia o dal pozzo.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: all'inizio, finite le altre mosse, i vuoti si riempiono dal tallone in ordine, da sinistra a destra; quando la griglia è piena si comincia il pozzo e dal tallone non si riempie più.\n"
        "- Uso del tallone: una carta alla volta sul pozzo, quando non ci sono altre mosse.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: il seme di una riga lo sceglie la prima carta che ci si mette, e ogni riga ha un seme diverso; una carta è a posto quando sta nella colonna del suo valore e nella riga del suo seme, e da lì non si muove più.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 4 righe vanno dal 7 all'Asso, ognuna del suo seme.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: posti della griglia senza la loro carta (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: prima di prendere dal tallone si scartano sempre le carte uguali e si mettono a posto le carte che possono andarci; il seme di una riga lo sceglie anche la carta già al suo posto quando si scarta la sua uguale.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Caselle fuori posto", "Frequenza")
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
                "etichetta": "Scarti"
            },
            {
                "nome": "schieramento",
                "tipo": "griglia",
                "etichetta": "Schieramento",
                "n": 32
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Sofia_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SofiaWiz:
    """Logica di una singola partita a S_Sofia_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        self.schieramento: list = [[] for _ in range(32)]  # 32 pile
        self._semi_riga = ()  # seme scelto per ogni riga
        self._usi_comincia_il_pozzo = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # schieramento: per_pila (1)
        for _i in range(len(self.schieramento)):
            self.schieramento[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # tallone: resto, coperte: tutte
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)
        self._semi_riga = ('',) * (len(self.schieramento) // 8)  # ancora da scegliere

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_sofia_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                        "schieramento": [list(c) for c in getattr(self, "schieramento", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA elimina_doppie       coppia(zona)(schieramento,pozzo) -> fuori_gioco()  SE stesso_valore e stesso_seme  EFF elimina_coppia
    # MOSSA togli_doppia         ogni_pila(zona)(schieramento) -> fuori_gioco()  SE sempre  EFF nessuno
    # MOSSA pozzo_doppia         cima(zona)(pozzo) -> fuori_gioco()  SE sempre  EFF nessuno
    # MOSSA metti_a_posto        ogni_pila(zona)(schieramento) -> ogni_pila(zona)(schieramento)  SE zona_vuota  EFF nessuno
    # MOSSA riempi_dal_tallone   cima(zona)(tallone) -> ogni_pila(zona)(schieramento)  SE nessuna_altra_mossa e prima_pila_vuota  EFF nessuno
    # MOSSA pozzo_a_posto        cima(zona)(pozzo) -> ogni_pila(zona)(schieramento)  SE zona_vuota  EFF nessuno
    # MOSSA doppia_nel_pozzo     cima(zona)(tallone) -> cima(zona)(pozzo)  SE stesso_valore e stesso_seme  EFF elimina_coppia
    # MOSSA comincia_il_pozzo    cima(zona)(tallone) -> cima(zona)(pozzo)  SE nessuna_altra_mossa  EFF nessuno
    # MOSSA pesca                cima(zona)(tallone) -> cima(zona)(pozzo)  SE nessuna_altra_mossa  EFF nessuno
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

    def _mosse_elimina_doppie(self, stato) -> list:
        """Mosse legali: elimina_doppie - coppia(schieramento, pozzo) fuori dal gioco se stesso_valore e stesso_seme"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.schieramento):
            if _p:
                _libere.append((('schieramento', _i, -1), _p[-1]))
        if self.pozzo:
            _libere.append((('pozzo', None, -1), self.pozzo[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][0], []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if (len({_c[0] for _c in _g}) == 1) and (len({_c[1] for _c in _g}) == 1):
                        mosse.append(('elimina_doppie', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_elimina_doppie(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.scarti.append(_pila.pop(_pos))
        return stato

    def _ammesse_elimina_doppie(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _valore(_z, _i, _pos):
            _p = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            return _p[_pos][0]

        return [_m for _m in mosse
                if all(_valore(*_p) in ('2', '3', '4', '5', '6') for _p in _m[1])]

    def _mosse_togli_doppia(self, stato) -> list:
        """Mosse legali: togli_doppia - ogni_pila(zona)(schieramento) -> fuori_gioco(zona_a) se sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.schieramento) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if True:
                    mosse.append(('togli_doppia', _i_da, _k, _i_a))
        return mosse

    def _applica_togli_doppia(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.schieramento[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti.extend(_carte)
        return stato

    def _ammesse_togli_doppia(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if any(_j != _m[1] and _p and _p[-1] == self.schieramento[_m[1]][-_m[2]] and self._suo_posto(_p[-1], _j) for _j, _p in enumerate(self.schieramento))]

    def _mosse_pozzo_doppia(self, stato) -> list:
        """Mosse legali: pozzo_doppia - cima(zona)(pozzo) -> fuori_gioco(zona_a) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if True:
                    mosse.append(('pozzo_doppia', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_doppia(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti.extend(_carte)
        return stato

    def _ammesse_pozzo_doppia(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if any(_p and _p[-1] == self.pozzo[-_m[2]] and self._suo_posto(_p[-1], _j) for _j, _p in enumerate(self.schieramento))]

    def _mosse_metti_a_posto(self, stato) -> list:
        """Mosse legali: metti_a_posto - ogni_pila(zona)(schieramento) -> ogni_pila(zona)(schieramento) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.schieramento) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.schieramento))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('metti_a_posto', _i_da, _k, _i_a))
        return mosse

    def _applica_metti_a_posto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.schieramento[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.schieramento[_i_a].extend(_carte)
        return stato

    def _ammesse_metti_a_posto(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self._suo_posto(self.schieramento[_m[1]][-_m[2]], _m[3])
                and not self._a_posto(_m[1])]

    def _mosse_riempi_dal_tallone(self, stato) -> list:
        """Mosse legali: riempi_dal_tallone - cima(zona)(tallone) -> ogni_pila(zona)(schieramento) se nessuna_altra_mossa e prima_pila_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.schieramento))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (True) and (_a_carta is None and all(self.schieramento[:_i_a])):
                    mosse.append(('riempi_dal_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_dal_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.schieramento[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi_dal_tallone(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._usi_comincia_il_pozzo == 0:
            return []
        return mosse

    def _mosse_pozzo_a_posto(self, stato) -> list:
        """Mosse legali: pozzo_a_posto - cima(zona)(pozzo) -> ogni_pila(zona)(schieramento) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.schieramento))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_a_posto', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_a_posto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.schieramento[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_a_posto(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self._suo_posto(self.pozzo[-_m[2]], _m[3])]

    def _mosse_doppia_nel_pozzo(self, stato) -> list:
        """Mosse legali: doppia_nel_pozzo - cima(zona)(tallone) -> cima(zona)(pozzo) se stesso_valore e stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pozzo)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[0] == _a_carta[0]) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('doppia_nel_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_doppia_nel_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.pozzo
        _carte.append(_pila_a.pop())   # esce anche la carta su cui va
        self.scarti.extend(_carte)
        return stato

    def _ammesse_doppia_nel_pozzo(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self.tallone[-_m[2]][0] in ('2', '3', '4', '5', '6')]

    def _mosse_comincia_il_pozzo(self, stato) -> list:
        """Mosse legali: comincia_il_pozzo - cima(zona)(tallone) -> cima(zona)(pozzo) se nessuna_altra_mossa"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pozzo)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('comincia_il_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_comincia_il_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzo.extend(_carte)
        return stato

    def _ammesse_comincia_il_pozzo(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._usi_comincia_il_pozzo < 1 and (all(self.schieramento))):
            return []
        return mosse

    def _mosse_pesca(self, stato) -> list:
        """Mosse legali: pesca - cima(zona)(tallone) -> cima(zona)(pozzo) se nessuna_altra_mossa"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pozzo)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('pesca', _i_da, _k, _i_a))
        return mosse

    def _applica_pesca(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzo.extend(_carte)
        return stato

    def _ammesse_pesca(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._usi_comincia_il_pozzo >= 1:
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_elimina_doppie(self._mosse_elimina_doppie(stato))
        mosse += self._ammesse_togli_doppia(self._mosse_togli_doppia(stato))
        mosse += self._ammesse_pozzo_doppia(self._mosse_pozzo_doppia(stato))
        mosse += self._ammesse_metti_a_posto(self._mosse_metti_a_posto(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_riempi_dal_tallone(self._mosse_riempi_dal_tallone(stato))
        mosse += self._ammesse_pozzo_a_posto(self._mosse_pozzo_a_posto(stato))
        mosse += self._ammesse_doppia_nel_pozzo(self._mosse_doppia_nel_pozzo(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_comincia_il_pozzo(self._mosse_comincia_il_pozzo(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_pesca(self._mosse_pesca(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'elimina_doppie':
            stato = self._applica_elimina_doppie(stato, mossa)
        elif tipo == 'togli_doppia':
            stato = self._applica_togli_doppia(stato, mossa)
            _c = self.scarti[-1]  # la riga della carta uguale, se era libera, prende il suo seme
            _r = next(_i for _i, _p in enumerate(self.schieramento) if _p and _p[-1] == _c and self._suo_posto(_c, _i)) // 8
            self._semi_riga = (*self._semi_riga[:_r], _c[1], *self._semi_riga[_r + 1:])
        elif tipo == 'pozzo_doppia':
            stato = self._applica_pozzo_doppia(stato, mossa)
            _c = self.scarti[-1]  # la riga della carta uguale, se era libera, prende il suo seme
            _r = next(_i for _i, _p in enumerate(self.schieramento) if _p and _p[-1] == _c and self._suo_posto(_c, _i)) // 8
            self._semi_riga = (*self._semi_riga[:_r], _c[1], *self._semi_riga[_r + 1:])
        elif tipo == 'metti_a_posto':
            stato = self._applica_metti_a_posto(stato, mossa)
            _r = mossa[3] // 8  # la carta messa a posto sceglie il seme della riga
            self._semi_riga = (*self._semi_riga[:_r], self.schieramento[mossa[3]][-1][1], *self._semi_riga[_r + 1:])
        elif tipo == 'riempi_dal_tallone':
            stato = self._applica_riempi_dal_tallone(stato, mossa)
        elif tipo == 'pozzo_a_posto':
            stato = self._applica_pozzo_a_posto(stato, mossa)
            _r = mossa[3] // 8  # la carta messa a posto sceglie il seme della riga
            self._semi_riga = (*self._semi_riga[:_r], self.schieramento[mossa[3]][-1][1], *self._semi_riga[_r + 1:])
        elif tipo == 'doppia_nel_pozzo':
            stato = self._applica_doppia_nel_pozzo(stato, mossa)
        elif tipo == 'comincia_il_pozzo':
            stato = self._applica_comincia_il_pozzo(stato, mossa)
            self._usi_comincia_il_pozzo += 1
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'scarti': list(self.scarti),
            'schieramento': [list(_p) for _p in self.schieramento],
            '_semi_riga': self._semi_riga,
            '_usi_comincia_il_pozzo': self._usi_comincia_il_pozzo,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.scarti = list(salvato['scarti'])
        self.schieramento = [list(_p) for _p in salvato['schieramento']]
        self._semi_riga = salvato['_semi_riga']
        self._usi_comincia_il_pozzo = salvato['_usi_comincia_il_pozzo']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(self.scarti), tuple(map(tuple, self.schieramento)), self._semi_riga,)

    def _a_posto(self, i) -> bool:
        """La carta in cima alla pila i di schieramento è nella colonna del suo valore e nella riga
        del suo seme (il seme di ogni riga si sceglie giocando)."""
        p = self.schieramento[i]
        return bool(p) and p[-1][0] == ('7', '8', '9', '10', 'J', 'Q', 'K', '1')[i % 8] and p[-1][1] == self._semi_riga[i // 8]

    def _suo_posto(self, c, i) -> bool:
        """La pila i è nella colonna del valore di c, in una riga del suo seme o che può prenderlo."""
        r, k = divmod(i, 8)
        return ('7', '8', '9', '10', 'J', 'Q', 'K', '1')[k] == c[0] and (self._semi_riga[r] == c[1] or
                                       not self._semi_riga[r] and c[1] not in self._semi_riga)

    def _fuori_riga(self) -> int:
        """Posti di schieramento senza la loro carta, con i semi migliori per le righe ancora libere."""
        giuste = [{s: sum(bool(p) and p[-1] == (v, s) for p, v in zip(self.schieramento[r * 8:(r + 1) * 8], ('7', '8', '9', '10', 'J', 'Q', 'K', '1')))
                   for s in self.SEMI} for r in range(len(self._semi_riga))]
        return len(self.schieramento) - max(sum(g[s] for g, s in zip(giuste, semi))
                                      for semi in itertools.permutations(self.SEMI, len(giuste))
                                      if all(not f or f == s for f, s in zip(self._semi_riga, semi)))

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: fuori_riga(schieramento)."""
        return self._fuori_riga()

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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=SofiaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Sofia_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.31), max(_sc, 0.68)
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
    _scarti_x0 = margin_x + int((278 - BB_X) * _sx)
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

    # ── schieramento (griglia) ──
    _schieramento_x0 = margin_x + int((12 - BB_X) * _sx)
    _schieramento_y0 = margin_y + int((118 - BB_Y) * _sy)
    _schieramento_w, _schieramento_h = int(296 * _sc), int(249 * _sc)
    _schieramento_nc = 8   # pile per riga
    _schieramento_dx, _schieramento_dy = max(_schieramento_w // _schieramento_nc, CARD_W + 4), 0
    _schieramento_dr = max(_schieramento_h // 4, CARD_H + 4)   # passo tra le righe
    schieramento_raw = data.get("schieramento", [])
    _schieramento_lst = schieramento_raw if isinstance(schieramento_raw, list) else []
    for _ci in range(32):
        _col = _schieramento_lst[_ci] if _ci < len(_schieramento_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _schieramento_x0 + (_ci % _schieramento_nc) * _schieramento_dx,
            "y":          _schieramento_y0 + (_ci // _schieramento_nc) * _schieramento_dr + _ci * _schieramento_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Prima di prendere dal tallone si scartano sempre le carte uguali e si mettono a posto le carte che possono andarci.", "Il seme di una riga lo sceglie anche la carta già al suo posto quando si scarta la sua uguale."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 2 all'Asso, che è la carta più alta.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: griglia di 4 righe da 8 carte: ogni colonna ha il suo valore, da 7 ad Asso.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: pozzo e scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della griglia e la cima del pozzo.\n- Eliminazioni: due carte uguali per valore e seme dal 2 al 6, nella griglia, tra griglia e pozzo o tra tallone e pozzo; dal 7 all'Asso si scarta la carta uguale a una già a posto.\n- Basi: non applicabile.\n- Spostamenti: in un posto vuoto va solo la carta giusta: il valore della colonna e il seme della riga; può venire dalla griglia o dal pozzo.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: all'inizio, finite le altre mosse, i vuoti si riempiono dal tallone in ordine, da sinistra a destra; quando la griglia è piena si comincia il pozzo e dal tallone non si riempie più.\n- Uso del tallone: una carta alla volta sul pozzo, quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: il seme di una riga lo sceglie la prima carta che ci si mette, e ogni riga ha un seme diverso; una carta è a posto quando sta nella colonna del suo valore e nella riga del suo seme, e da lì non si muove più.\n\n4. Condizione di vittoria\n- Vittoria: le 4 righe vanno dal 7 all'Asso, ognuna del suo seme.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: posti della griglia senza la loro carta (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: prima di prendere dal tallone si scartano sempre le carte uguali e si mettono a posto le carte che possono andarci; il seme di una riga lo sceglie anche la carta già al suo posto quando si scarta la sua uguale.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 2 all'Asso, che è la carta più alta.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: griglia di 4 righe da 8 carte: ogni colonna ha il suo valore, da 7 ad Asso.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: pozzo e scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della griglia e la cima del pozzo.\n- Eliminazioni: due carte uguali per valore e seme dal 2 al 6, nella griglia, tra griglia e pozzo o tra tallone e pozzo; dal 7 all'Asso si scarta la carta uguale a una già a posto.\n- Basi: non applicabile.\n- Spostamenti: in un posto vuoto va solo la carta giusta: il valore della colonna e il seme della riga; può venire dalla griglia o dal pozzo.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: all'inizio, finite le altre mosse, i vuoti si riempiono dal tallone in ordine, da sinistra a destra; quando la griglia è piena si comincia il pozzo e dal tallone non si riempie più.\n- Uso del tallone: una carta alla volta sul pozzo, quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: il seme di una riga lo sceglie la prima carta che ci si mette, e ogni riga ha un seme diverso; una carta è a posto quando sta nella colonna del suo valore e nella riga del suo seme, e da lì non si muove più.\n\n4. Condizione di vittoria\n- Vittoria: le 4 righe vanno dal 7 all'Asso, ognuna del suo seme.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: posti della griglia senza la loro carta (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: prima di prendere dal tallone si scartano sempre le carte uguali e si mettono a posto le carte che possono andarci; il seme di una riga lo sceglie anche la carta già al suo posto quando si scarta la sua uguale.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Sofia", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 71, "label": "Scarti", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 278, "y": 12}, {"h": 249, "label": "Schieramento", "nome": "schieramento", "props": {"n": 32, "n_cols": 8, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 296, "x": 12, "y": 118}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "schieramento"}, {"carte": 72, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Caselle fuori posto", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 2 all'Asso, che è la carta più alta.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: griglia di 4 righe da 8 carte: ogni colonna ha il suo valore, da 7 ad Asso.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: pozzo e scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della griglia e la cima del pozzo.\n- Eliminazioni: due carte uguali per valore e seme dal 2 al 6, nella griglia, tra griglia e pozzo o tra tallone e pozzo; dal 7 all'Asso si scarta la carta uguale a una già a posto.\n- Basi: non applicabile.\n- Spostamenti: in un posto vuoto va solo la carta giusta: il valore della colonna e il seme della riga; può venire dalla griglia o dal pozzo.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: all'inizio, finite le altre mosse, i vuoti si riempiono dal tallone in ordine, da sinistra a destra; quando la griglia è piena si comincia il pozzo e dal tallone non si riempie più.\n- Uso del tallone: una carta alla volta sul pozzo, quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: il seme di una riga lo sceglie la prima carta che ci si mette, e ogni riga ha un seme diverso; una carta è a posto quando sta nella colonna del suo valore e nella riga del suo seme, e da lì non si muove più.\n\n4. Condizione di vittoria\n- Vittoria: le 4 righe vanno dal 7 all'Asso, ognuna del suo seme.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: posti della griglia senza la loro carta (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: prima di prendere dal tallone si scartano sempre le carte uguali e si mettono a posto le carte che possono andarci; il seme di una riga lo sceglie anche la carta già al suo posto quando si scarta la sua uguale.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Sofia_wiz", "risultato": "fuori_riga(schieramento)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "", "condizione": "stesso_valore", "condizione2": "stesso_seme", "da": "coppia(zona)", "da_zona": "schieramento,pozzo", "effetto": "elimina_coppia", "nome": "elimina_doppie", "op": "e", "param": "| solo:2+3+4+5+6"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "schieramento", "effetto": "nessuno", "nome": "togli_doppia", "op": "", "param": "| doppia_a_posto:schieramento"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_doppia", "op": "", "param": "| doppia_a_posto:schieramento"}, {"a": "ogni_pila(zona)", "a_zona": "schieramento", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "schieramento", "effetto": "nessuno", "nome": "metti_a_posto", "op": "", "param": "| riga_del_seme:7.8.9.10.J.Q.K.A"}, {"a": "ogni_pila(zona)", "a_zona": "schieramento", "condizione": "nessuna_altra_mossa", "condizione2": "prima_pila_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_dal_tallone", "op": "e", "param": "| mai:comincia_il_pozzo"}, {"a": "ogni_pila(zona)", "a_zona": "schieramento", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_a_posto", "op": "", "param": "| riga_del_seme:7.8.9.10.J.Q.K.A"}, {"a": "cima(zona)", "a_zona": "pozzo", "condizione": "stesso_valore", "condizione2": "stesso_seme", "da": "cima(zona)", "da_zona": "tallone", "effetto": "elimina_coppia", "nome": "doppia_nel_pozzo", "op": "e", "param": "| valori:2+3+4+5+6"}, {"a": "cima(zona)", "a_zona": "pozzo", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "comincia_il_pozzo", "op": "", "param": "| volte:1,buchi:schieramento"}, {"a": "cima(zona)", "a_zona": "pozzo", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "| dopo:comincia_il_pozzo=1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Scarti", "nome": "scarti", "tipo": "scarti"}, {"etichetta": "Schieramento", "n": 32, "nome": "schieramento", "tipo": "griglia"}]}
