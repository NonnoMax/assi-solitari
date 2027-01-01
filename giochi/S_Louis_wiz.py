from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Louis_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ridistribuzioni (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 mazzetti da una carta (12 in tutto), attorno alle basi.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 84 carte coperte.\n"
        "- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: a tallone finito, sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito dal tallone, finché ce n'è; poi restano vuoti.\n"
        "- Uso del tallone: si dà una carta alla volta ai mazzetti, a giro; finché si distribuisce, le carte che possono andare sulle basi ci vanno subito.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: quando non ci sono più mosse, i mazzetti si raccolgono in ordine e si ridistribuiscono senza mescolare, due volte.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 99, "default": 2},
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
                "nome": "mazzetti",
                "tipo": "cornice",
                "etichetta": "Mazzetti",
                "n": 12,
                "lati": "alto:4,destra:2,basso:4,sinistra:2"
            },
            {
                "nome": "basi_re",
                "tipo": "basi_seme",
                "etichetta": "Basi dai Re (scendono)"
            },
            {
                "nome": "basi_assi",
                "tipo": "basi_seme",
                "etichetta": "Basi dagli Assi (salgono)"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Louis_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class LouisWiz:
    """Logica di una singola partita a S_Louis_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.mazzetti: list = [[] for _ in range(12)]  # 12 pile
        self.basi_re: dict = {s: [] for s in semi}  # basi per seme
        self.basi_assi: dict = {s: [] for s in semi}  # basi per seme
        self.tallone: list = []  # pila singola
        self._giri_ridistribuisci = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_re: re (1)
        for _s in self.basi_re:  # il re di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[-1], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_re[_s].append(_asso)
        # basi_assi: assi (1)
        for _s in self.basi_assi:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_assi[_s].append(_asso)
        # mazzetti: per_pila (1)
        for _i in range(len(self.mazzetti)):
            self.mazzetti[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_louis_wiz",
                    "data": {
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                        "basi_re": {s: list(v) for s, v in getattr(self, "basi_re", {}).items()},
                        "basi_assi": {s: list(v) for s, v in getattr(self, "basi_assi", {}).items()},
                        "tallone": list(getattr(self, "tallone", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA base_assi_distribuendo ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_assi)  SE stesso_seme_sale  EFF obbligatoria
    # MOSSA base_re_distribuendo ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme  EFF obbligatoria
    # MOSSA dai_carta            cima(zona)(tallone) -> ogni_pila(zona)(mazzetti)  SE a_turno  EFF obbligatoria
    # MOSSA riempi               cima(zona)(tallone) -> ogni_pila(zona)(mazzetti)  SE zona_vuota  EFF obbligatoria
    # MOSSA base_assi            ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_assi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA base_re              ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme  EFF nessuno
    # MOSSA tra_mazzetti         ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti)  SE adiacente_rango e stesso_seme  EFF nessuno
    # MOSSA ridistribuisci       tutta(zona)(mazzetti) -> ogni_pila(zona)(mazzetti)  SE nessuna_altra_mossa  PAR ordine,inverso,giri:2  EFF ridistribuisci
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

    def _mosse_base_assi_distribuendo(self, stato) -> list:
        """Mosse legali: base_assi_distribuendo - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_assi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_assi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('base_assi_distribuendo', _i_da, _k, _i_a))
        return mosse

    def _applica_base_assi_distribuendo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_assi[_i_a].extend(_carte)
        return stato

    def _ammesse_base_assi_distribuendo(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (bool(self.tallone)):
            return []
        return mosse

    def _mosse_base_re_distribuendo(self, stato) -> list:
        """Mosse legali: base_re_distribuendo - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_re) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('base_re_distribuendo', _i_da, _k, _i_a))
        return mosse

    def _applica_base_re_distribuendo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _ammesse_base_re_distribuendo(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (bool(self.tallone)):
            return []
        return mosse

    def _mosse_dai_carta(self, stato) -> list:
        """Mosse legali: dai_carta - cima(zona)(tallone) -> ogni_pila(zona)(mazzetti) se a_turno"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.mazzetti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if len(_pila_a) == min(map(len, self.mazzetti)) and all(len(_p) > len(_pila_a) for _p in self.mazzetti[:_i_a]):
                    mosse.append(('dai_carta', _i_da, _k, _i_a))
        return mosse

    def _applica_dai_carta(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _mosse_riempi(self, stato) -> list:
        """Mosse legali: riempi - cima(zona)(tallone) -> ogni_pila(zona)(mazzetti) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.mazzetti))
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
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _mosse_base_assi(self, stato) -> list:
        """Mosse legali: base_assi - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_assi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_assi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('base_assi', _i_da, _k, _i_a))
        return mosse

    def _applica_base_assi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_assi[_i_a].extend(_carte)
        return stato

    def _ammesse_base_assi(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_base_re(self, stato) -> list:
        """Mosse legali: base_re - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_re) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('base_re', _i_da, _k, _i_a))
        return mosse

    def _applica_base_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _ammesse_base_re(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_tra_mazzetti(self, stato) -> list:
        """Mosse legali: tra_mazzetti - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti) se adiacente_rango e stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.mazzetti))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('tra_mazzetti', _i_da, _k, _i_a))
        return mosse

    def _applica_tra_mazzetti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _ammesse_tra_mazzetti(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_ridistribuisci(self, stato) -> list:
        """Mosse legali: ridistribuisci - tutte le carte di mazzetti -> ogni_pila(zona)(mazzetti)"""
        _carte = [_c for _p in reversed(self.mazzetti) for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, None)]  # una sola mossa: tutte le pile
        for _i_a, _pila_a in _destinazioni:
            _a_carta = None
            if (True) and self._giri_ridistribuisci < self.N_ROUND:
                mosse.append(('ridistribuisci', None, len(_carte), _i_a))
        return mosse

    def _applica_ridistribuisci(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in reversed(self.mazzetti):
            _carte += _p
            _p.clear()
        for _p in self.mazzetti:
            _p.clear()
        for _i, _c in enumerate(_carte):  # una carta per pila, a giro
            self.mazzetti[_i % len(self.mazzetti)].append(_c)
        self._giri_ridistribuisci += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._ammesse_base_assi_distribuendo(self._mosse_base_assi_distribuendo(stato))
        _obbligate += self._ammesse_base_re_distribuendo(self._mosse_base_re_distribuendo(stato))  # a scelta
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_dai_carta(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_base_assi(self._mosse_base_assi(stato))
        mosse += self._ammesse_base_re(self._mosse_base_re(stato))
        mosse += self._ammesse_tra_mazzetti(self._mosse_tra_mazzetti(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ridistribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'base_assi_distribuendo':
            stato = self._applica_base_assi_distribuendo(stato, mossa)
        elif tipo == 'base_re_distribuendo':
            stato = self._applica_base_re_distribuendo(stato, mossa)
        elif tipo == 'dai_carta':
            stato = self._applica_dai_carta(stato, mossa)
        elif tipo == 'riempi':
            stato = self._applica_riempi(stato, mossa)
        elif tipo == 'base_assi':
            stato = self._applica_base_assi(stato, mossa)
        elif tipo == 'base_re':
            stato = self._applica_base_re(stato, mossa)
        elif tipo == 'tra_mazzetti':
            stato = self._applica_tra_mazzetti(stato, mossa)
        elif tipo == 'ridistribuisci':
            stato = self._applica_ridistribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'mazzetti': [list(_p) for _p in self.mazzetti],
            'basi_re': {_s: list(_p) for _s, _p in self.basi_re.items()},
            'basi_assi': {_s: list(_p) for _s, _p in self.basi_assi.items()},
            'tallone': list(self.tallone),
            '_giri_ridistribuisci': self._giri_ridistribuisci,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]
        self.basi_re = {_s: list(_p) for _s, _p in salvato['basi_re'].items()}
        self.basi_assi = {_s: list(_p) for _s, _p in salvato['basi_assi'].items()}
        self.tallone = list(salvato['tallone'])
        self._giri_ridistribuisci = salvato['_giri_ridistribuisci']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.mazzetti)), tuple(tuple(_p) for _p in self.basi_re.values()), tuple(tuple(_p) for _p in self.basi_assi.values()), tuple(self.tallone),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_re.values()) + sum(len(p) for p in self.basi_assi.values()))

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
                if mossa[0] in ('ridistribuisci',):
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
            if mossa[0] in ('ridistribuisci',):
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
                    # l'esito di una mossa a caso non si conosce prima: vale
                    # la posizione di partenza (il look-ahead non la esplora)
                    if mossa[0] in ('ridistribuisci',):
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

    engine = GameEngine(game_class=LouisWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Louis_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 259, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.81)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── mazzetti (cornice) ──
    _mazzetti_x0 = margin_x + int((47 - BB_X) * _sx)
    _mazzetti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _mazzetti_w, _mazzetti_h = int(224 * _sc), int(356 * _sc)
    _mazzetti_dx, _mazzetti_dy = max(_mazzetti_w // 12, CARD_W + 4), 0
    _mazzetti_nc, _mazzetti_dr = 12, 0   # una sola fila
    mazzetti_raw = data.get("mazzetti", [])
    from core.geometria import cornice_in_rettangolo as _cornice
    _mazzetti_lati = [('alto', 4), ('destra', 2), ('basso', 4), ('sinistra', 2)]   # lati e pile di ciascuno, nell'ordine delle pile
    _mazzetti_lst = mazzetti_raw if isinstance(mazzetti_raw, list) else []
    _mazzetti_cop = data.get("mazzetti_coperte", [0] * len(_mazzetti_lst))
    for _ci, (_x, _y) in enumerate(_cornice(_mazzetti_lati, _mazzetti_x0, _mazzetti_y0, _mazzetti_w, _mazzetti_h,
                                            CARD_W, CARD_H)):
        _pila = _mazzetti_lst[_ci] if _ci < len(_mazzetti_lst) else []
        _nc   = _mazzetti_cop[_ci] if _ci < len(_mazzetti_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    # ── basi_re (basi_seme) ──
    _basi_re_x0 = margin_x + int((94 - BB_X) * _sx)
    _basi_re_y0 = margin_y + int((108 - BB_Y) * _sy)
    _basi_re_w, _basi_re_h = int(130 * _sc), int(74 * _sc)
    _basi_re_dx, _basi_re_dy = max(_basi_re_w // 4, CARD_W + 4), 0
    _basi_re_nc, _basi_re_dr = 4, 0   # una sola fila
    basi_re_raw = data.get("basi_re", {})
    _semi_ord_basi_re = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_re):
        _p = basi_re_raw.get(_s, []) if isinstance(basi_re_raw, dict) \
            else (basi_re_raw[_i] if _i < len(basi_re_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_re_x0 + (_i % _basi_re_nc) * _basi_re_dx,
            "y":          _basi_re_y0 + (_i // _basi_re_nc) * _basi_re_dr + _i * _basi_re_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_assi (basi_seme) ──
    _basi_assi_x0 = margin_x + int((94 - BB_X) * _sx)
    _basi_assi_y0 = margin_y + int((197 - BB_Y) * _sy)
    _basi_assi_w, _basi_assi_h = int(130 * _sc), int(74 * _sc)
    _basi_assi_dx, _basi_assi_dy = max(_basi_assi_w // 4, CARD_W + 4), 0
    _basi_assi_nc, _basi_assi_dr = 4, 0   # una sola fila
    basi_assi_raw = data.get("basi_assi", {})
    _semi_ord_basi_assi = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_assi):
        _p = basi_assi_raw.get(_s, []) if isinstance(basi_assi_raw, dict) \
            else (basi_assi_raw[_i] if _i < len(basi_assi_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_assi_x0 + (_i % _basi_assi_nc) * _basi_assi_dx,
            "y":          _basi_assi_y0 + (_i // _basi_assi_nc) * _basi_assi_dr + _i * _basi_assi_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Spazi vuoti dopo la distribuzione completa: la pagina riporta due regole (qualsiasi carta può riempirli, oppure restano vuoti); si è scelto che restino vuoti.", "Ridistribuzioni: sono due, come in St. Helena, perché Louis si gioca allo stesso modo salvo le differenze elencate; la pagina le accenna con «This goes for after the second redeal».", "Nella prima fase le carte vanno solo sulle basi, senza spostamenti tra i mazzetti: la pagina parla solo di giocate sulle basi.", "Il resto del mazzo si distribuisce una carta alla volta in senso orario a partire dal mazzetto 1, come la distribuzione di St. Helena.", "Nella ridistribuzione il mazzo raccolto si capovolge e si distribuisce dalla carta di sopra: la pagina dice solo di non mescolare.", "Costruzione sui mazzetti senza passare tra Re e Asso, come in St. Helena; il verso (su o giù) può cambiare sullo stesso mazzetto.", "Le carte sulle basi non si spostano più."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da una carta (12 in tutto), attorno alle basi.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: a tallone finito, sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, finché ce n'è; poi restano vuoti.\n- Uso del tallone: si dà una carta alla volta ai mazzetti, a giro; finché si distribuisce, le carte che possono andare sulle basi ci vanno subito.\n- Giri del tallone: non applicabile.\n- Regole particolari: quando non ci sono più mosse, i mazzetti si raccolgono in ordine e si ridistribuiscono senza mescolare, due volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da una carta (12 in tutto), attorno alle basi.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: a tallone finito, sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, finché ce n'è; poi restano vuoti.\n- Uso del tallone: si dà una carta alla volta ai mazzetti, a giro; finché si distribuisce, le carte che possono andare sulle basi ci vanno subito.\n- Giri del tallone: non applicabile.\n- Regole particolari: quando non ci sono più mosse, i mazzetti si raccolgono in ordine e si ridistribuiscono senza mescolare, due volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/St._Helena_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Louis (variante di St. Helena)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte sulle basi non si spostano più.", "modifiche": [["cp", "tra_mazzetti", "riporta_basi_assi", {"da": "base_del_seme(zona)", "da_zona": "basi_assi", "effetto": "nessuno"}], ["cp", "riporta_basi_assi", "riporta_basi_re", {"da": "base_del_seme(zona)", "da_zona": "basi_re", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non si spostano più.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Spazi vuoti dopo la distribuzione completa: la pagina riporta due regole (qualsiasi carta può riempirli, oppure restano vuoti); si è scelto che restino vuoti.", "modifiche": [["cp", "tra_mazzetti", "tra_mazzetti_vuoto", {"condizione": "zona_vuota", "param": ""}]], "frasi": [["Spazi vuoti dopo la distribuzione completa: la pagina riporta due regole (qualsiasi carta può riempirli, oppure restano vuoti); si è scelto che restino vuoti.", "Risposta «No»: gli spazi vuoti si riempiono con qualsiasi carta."]]}, {"assunzione": "Ridistribuzioni: sono due, come in St. Helena, perché Louis si gioca allo stesso modo salvo le differenze elencate; la pagina le accenna con «This goes for after the second redeal».", "modifiche": [["p", "n_round", {"default": 1}]], "frasi": [["Ridistribuzioni: sono due, come in St. Helena, perché Louis si gioca allo stesso modo salvo le differenze elencate; la pagina le accenna con «This goes for after the second redeal».", "Risposta «No»: una sola ridistribuzione."]]}, {"assunzione": "Costruzione sui mazzetti senza passare tra Re e Asso, come in St. Helena; il verso (su o giù) può cambiare sullo stesso mazzetto.", "modifiche": [["m", "tra_mazzetti", {"condizione": "adiacente_rango_circolare"}]], "frasi": [["Costruzione sui mazzetti senza passare tra Re e Asso, come in St. Helena; il verso (su o giù) può cambiare sullo stesso mazzetto.", "Risposta «No»: fra Re e Asso si può girare."]]}]}, "builder_originale": null, "designer": [{"h": 356, "label": "Mazzetti", "nome": "mazzetti", "props": {"lati": "alto:4,destra:2,basso:4,sinistra:2", "n": 12, "tipo_zona": "cornice"}, "tipo": "cornice", "w": 224, "x": 47, "y": 12}, {"h": 74, "label": "Basi dai Re (scendono)", "nome": "basi_re", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 130, "x": 94, "y": 108}, {"h": 74, "label": "Basi dagli Assi (salgono)", "nome": "basi_assi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 130, "x": 94, "y": 197}, {"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "re", "zona": "basi_re"}, {"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_assi"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "mazzetti"}, {"carte": 84, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da una carta (12 in tutto), attorno alle basi.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: a tallone finito, sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, finché ce n'è; poi restano vuoti.\n- Uso del tallone: si dà una carta alla volta ai mazzetti, a giro; finché si distribuisce, le carte che possono andare sulle basi ci vanno subito.\n- Giri del tallone: non applicabile.\n- Regole particolari: quando non ci sono più mosse, i mazzetti si raccolgono in ordine e si ridistribuiscono senza mescolare, due volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Louis_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_assi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "obbligatoria", "nome": "base_assi_distribuendo", "op": "", "param": "| restano:tallone,in_alternativa"}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "obbligatoria", "nome": "base_re_distribuendo", "op": "", "param": "| restano:tallone"}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "a_turno", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "dai_carta", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_assi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "base_assi", "op": "", "param": "| vuote:tallone"}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "base_re", "op": "", "param": "| vuote:tallone"}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "adiacente_rango", "condizione2": "stesso_seme", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "tra_mazzetti", "op": "e", "param": "| vuote:tallone"}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "mazzetti", "effetto": "ridistribuisci", "nome": "ridistribuisci", "op": "", "param": "ordine,inverso,giri:2"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Mazzetti", "lati": "alto:4,destra:2,basso:4,sinistra:2", "n": 12, "nome": "mazzetti", "tipo": "cornice"}, {"etichetta": "Basi dai Re (scendono)", "nome": "basi_re", "tipo": "basi_seme"}, {"etichetta": "Basi dagli Assi (salgono)", "nome": "basi_assi", "tipo": "basi_seme"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}]}
