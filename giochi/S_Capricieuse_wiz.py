from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Capricieuse_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ridistribuzioni (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 mazzetti, su cui si dà tutto il mazzo a giro (96 carte).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sui mazzetti per seme, in salita o in discesa, a distribuzione finita.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un mazzetto vuoto va qualsiasi carta.\n"
        "- Uso del tallone: si dà una carta alla volta a ogni mazzetto; quella che può andare su una base ci va subito e non lascia mazzetti saltati.\n"
        "- Giri del tallone: due ridistribuzioni: finite le mosse, i mazzetti si raccolgono in ordine inverso senza mescolare.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste nei mazzetti (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; l'Asso non va sul Re né il Re sull'Asso.\n"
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
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Mazzo"
            },
            {
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti"
            },
            {
                "nome": "basi_giu",
                "tipo": "griglia",
                "etichetta": "Basi decrescenti",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "mazzetti",
                "tipo": "griglia",
                "etichetta": "Mazzetti",
                "n": 12
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Capricieuse_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CapricieuseWiz:
    """Logica di una singola partita a S_Capricieuse_wiz."""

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
        self.tallone: list = []  # pila singola
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: list = [[] for _ in range(4)]  # 4 pile
        self.mazzetti: list = [[] for _ in range(12)]  # 12 pile
        self._giri_ridistribuisci = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_su: assi (1)
        for _s in self.basi_su:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_su[_s].append(_asso)
        # basi_giu: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('K', 'c', False), ('K', 'q', False), ('K', 'f', False), ('K', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_giu[_i % len(self.basi_giu)].append(_c)
        # tallone: resto
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_capricieuse_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": [list(c) for c in getattr(self, "basi_giu", [])],
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA su_base_crescente    ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF obbligatoria
    # MOSSA su_base_decrescente  ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi_giu)  SE scende_stesso_seme  EFF obbligatoria
    # MOSSA base_crescente       ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA base_decrescente     ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA dai_carta            cima(zona)(tallone) -> ogni_pila(zona)(mazzetti)  SE a_turno  EFF obbligatoria
    # MOSSA tra_mazzetti         ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti)  SE costruzione e tallone_vuoto  PAR su_o_giu,stesso_seme  EFF nessuno
    # MOSSA in_mazzetto_vuoto    ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti)  SE zona_vuota e tallone_vuoto  EFF nessuno
    # MOSSA ridistribuisci       tutta(zona)(mazzetti) -> cima(zona)(tallone)  SE tallone_vuoto e nessuna_altra_mossa  PAR giri:2,inverso  EFF capovolgi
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

    def _mosse_su_base_crescente(self, stato) -> list:
        """Mosse legali: su_base_crescente - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su_base_crescente', _i_da, _k, _i_a))
        return mosse

    def _applica_su_base_crescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _ammesse_su_base_crescente(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (bool(self.tallone)):
            return []
        return mosse

    def _mosse_su_base_decrescente(self, stato) -> list:
        """Mosse legali: su_base_decrescente - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su_base_decrescente', _i_da, _k, _i_a))
        return mosse

    def _applica_su_base_decrescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_su_base_decrescente(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (bool(self.tallone)):
            return []
        return mosse

    def _mosse_base_crescente(self, stato) -> list:
        """Mosse legali: base_crescente - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('base_crescente', _i_da, _k, _i_a))
        return mosse

    def _applica_base_crescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _ammesse_base_crescente(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_base_decrescente(self, stato) -> list:
        """Mosse legali: base_decrescente - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('base_decrescente', _i_da, _k, _i_a))
        return mosse

    def _applica_base_decrescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_base_decrescente(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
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

    def _mosse_tra_mazzetti(self, stato) -> list:
        """Mosse legali: tra_mazzetti - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti) se costruzione e tallone_vuoto"""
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
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (not self.tallone):
                    mosse.append(('tra_mazzetti', _i_da, _k, _i_a))
        return mosse

    def _applica_tra_mazzetti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _mosse_in_mazzetto_vuoto(self, stato) -> list:
        """Mosse legali: in_mazzetto_vuoto - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti) se zona_vuota e tallone_vuoto"""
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
                if (_a_carta is None) and (not self.tallone):
                    mosse.append(('in_mazzetto_vuoto', _i_da, _k, _i_a))
        return mosse

    def _applica_in_mazzetto_vuoto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _mosse_ridistribuisci(self, stato) -> list:
        """Mosse legali: ridistribuisci - tutte le carte di mazzetti -> cima(zona)(tallone)"""
        _carte = [_c for _p in reversed(self.mazzetti) for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if ((not self.tallone) and (True)) and self._giri_ridistribuisci < self.N_ROUND:
                mosse.append(('ridistribuisci', None, len(_carte), _i_a))
        return mosse

    def _applica_ridistribuisci(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in reversed(self.mazzetti):
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        self._giri_ridistribuisci += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._ammesse_su_base_crescente(self._mosse_su_base_crescente(stato))
        _obbligate += self._ammesse_su_base_decrescente(self._mosse_su_base_decrescente(stato))  # a scelta
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_base_crescente(self._mosse_base_crescente(stato))
        mosse += self._ammesse_base_decrescente(self._mosse_base_decrescente(stato))
        _obbligate = self._mosse_dai_carta(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_tra_mazzetti(stato)
        mosse += self._mosse_in_mazzetto_vuoto(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ridistribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'su_base_crescente':
            stato = self._applica_su_base_crescente(stato, mossa)
        elif tipo == 'su_base_decrescente':
            stato = self._applica_su_base_decrescente(stato, mossa)
        elif tipo == 'base_crescente':
            stato = self._applica_base_crescente(stato, mossa)
        elif tipo == 'base_decrescente':
            stato = self._applica_base_decrescente(stato, mossa)
        elif tipo == 'dai_carta':
            stato = self._applica_dai_carta(stato, mossa)
        elif tipo == 'tra_mazzetti':
            stato = self._applica_tra_mazzetti(stato, mossa)
        elif tipo == 'in_mazzetto_vuoto':
            stato = self._applica_in_mazzetto_vuoto(stato, mossa)
        elif tipo == 'ridistribuisci':
            stato = self._applica_ridistribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': [list(_p) for _p in self.basi_giu],
            'mazzetti': [list(_p) for _p in self.mazzetti],
            '_giri_ridistribuisci': self._giri_ridistribuisci,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = [list(_p) for _p in salvato['basi_giu']]
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]
        self._giri_ridistribuisci = salvato['_giri_ridistribuisci']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.basi_su.values()), tuple(map(tuple, self.basi_giu)), tuple(map(tuple, self.mazzetti)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su.values()) + sum(len(p) for p in self.basi_giu))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,mazzetti)."""
        return len(self.tallone) + sum(len(_p) for _p in self.mazzetti)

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
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.mazzetti):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and abs(self._rango(_su) - self._rango(_sotto)) == 1:
                    n += 1
        return n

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

    engine = GameEngine(game_class=CapricieuseWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Capricieuse_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - (CARD_H + 24) * 1) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.43), max(_sc, 0.68)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0, _tallone_y0 = margin_x + 0 * col_w, _y_auto
    _tallone_w, _tallone_h = 5 * col_w, CARD_H
    _tallone_dx, _tallone_dy = col_w, 0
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

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(136 * _sc), int(78 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", {})
    _semi_ord_basi_su = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_su):
        _p = basi_su_raw.get(_s, []) if isinstance(basi_su_raw, dict) \
            else (basi_su_raw[_i] if _i < len(basi_su_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_su_x0 + (_i % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_i // _basi_su_nc) * _basi_su_dr + _i * _basi_su_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_giu (griglia) ──
    _basi_giu_x0 = margin_x + int((171 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(136 * _sc), int(78 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", [])
    _basi_giu_lst = basi_giu_raw if isinstance(basi_giu_raw, list) else []
    for _ci in range(4):
        _col = _basi_giu_lst[_ci] if _ci < len(_basi_giu_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_giu_x0 + (_ci % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_ci // _basi_giu_nc) * _basi_giu_dr + _ci * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── mazzetti (griglia) ──
    _mazzetti_x0 = margin_x + int((12 - BB_X) * _sx)
    _mazzetti_y0 = margin_y + int((118 - BB_Y) * _sy)
    _mazzetti_w, _mazzetti_h = int(296 * _sc), int(249 * _sc)
    _mazzetti_nc = 6   # pile per riga
    _mazzetti_dx, _mazzetti_dy = max(_mazzetti_w // _mazzetti_nc, CARD_W + 4), 0
    _mazzetti_dr = max(_mazzetti_h // 2, CARD_H + 4)   # passo tra le righe
    mazzetti_raw = data.get("mazzetti", [])
    _mazzetti_lst = mazzetti_raw if isinstance(mazzetti_raw, list) else []
    for _ci in range(12):
        _col = _mazzetti_lst[_ci] if _ci < len(_mazzetti_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _mazzetti_x0 + (_ci % _mazzetti_nc) * _mazzetti_dx,
            "y":          _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr + _ci * _mazzetti_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Gli 8 Assi e Re di partenza si tolgono prima di distribuire, e le 96 carte restanti vanno una per mazzetto a giro (8 per mazzetto).", "La pagina dice sia che durante la distribuzione le carte adatte vanno obbligatoriamente sulle basi, sia che non si costruisce finché tutte le carte non sono distribuite. Si intende che durante la distribuzione sono ammesse solo le mosse dirette sulle basi, e che i mazzetti si usano dopo.", "La ridistribuzione è approssimata mescolando le carte dei mazzetti, invece di raccoglierli in ordine inverso senza mescolare.", "Il giocatore può ridistribuire quando vuole, entro le 2 volte: la pagina dice di farlo dopo tutte le mosse possibili, ma gli spostamenti reversibili tra mazzetti possono non finire mai.", "Le carte già sulle basi non si spostano più, né sui mazzetti né tra una base e l'altra (la pagina non lo prevede)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti, su cui si dà tutto il mazzo a giro (96 carte).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sui mazzetti per seme, in salita o in discesa, a distribuzione finita.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un mazzetto vuoto va qualsiasi carta.\n- Uso del tallone: si dà una carta alla volta a ogni mazzetto; quella che può andare su una base ci va subito e non lascia mazzetti saltati.\n- Giri del tallone: due ridistribuzioni: finite le mosse, i mazzetti si raccolgono in ordine inverso senza mescolare.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei mazzetti (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; l'Asso non va sul Re né il Re sull'Asso.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti, su cui si dà tutto il mazzo a giro (96 carte).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sui mazzetti per seme, in salita o in discesa, a distribuzione finita.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un mazzetto vuoto va qualsiasi carta.\n- Uso del tallone: si dà una carta alla volta a ogni mazzetto; quella che può andare su una base ci va subito e non lascia mazzetti saltati.\n- Giri del tallone: due ridistribuzioni: finite le mosse, i mazzetti si raccolgono in ordine inverso senza mescolare.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei mazzetti (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; l'Asso non va sul Re né il Re sull'Asso.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Capricieuse", "regole_non_esprimibili": [], "titolo": "Capricieuse", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte già sulle basi non si spostano più, né sui mazzetti né tra una base e l'altra (la pagina non lo prevede).", "modifiche": [["cp", "tra_mazzetti", "riporta_basi_su", {"da": "base_del_seme(zona)", "da_zona": "basi_su", "effetto": "nessuno"}], ["cp", "riporta_basi_su", "riporta_basi_giu", {"da": "base_del_seme(zona)", "da_zona": "basi_giu", "effetto": "nessuno"}]], "frasi": [["Le carte già sulle basi non si spostano più, né sui mazzetti né tra una base e l'altra (la pagina non lo prevede).", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}], "note": ["Gli 8 Assi e Re di partenza si tolgono prima di distribuire, e le 96 carte restanti vanno una per mazzetto a giro (8 per mazzetto)."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Basi crescenti", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 136, "x": 12, "y": 12}, {"h": 78, "label": "Basi decrescenti", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 136, "x": 171, "y": 12}, {"h": 249, "label": "Mazzetti", "nome": "mazzetti", "props": {"n": 12, "n_cols": 6, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 296, "x": 12, "y": 118}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_su"}, {"carte": 1, "coperte": "nessuna", "scelte": "K:c,K:q,K:f,K:p", "schema": "scelte", "zona": "basi_giu"}, {"carte": 96, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti, su cui si dà tutto il mazzo a giro (96 carte).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sui mazzetti per seme, in salita o in discesa, a distribuzione finita.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un mazzetto vuoto va qualsiasi carta.\n- Uso del tallone: si dà una carta alla volta a ogni mazzetto; quella che può andare su una base ci va subito e non lascia mazzetti saltati.\n- Giri del tallone: due ridistribuzioni: finite le mosse, i mazzetti si raccolgono in ordine inverso senza mescolare.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei mazzetti (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; l'Asso non va sul Re né il Re sull'Asso.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Capricieuse_wiz", "risultato": "carte_in(tallone,mazzetti)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "obbligatoria", "nome": "su_base_crescente", "op": "", "param": "|in_alternativa,restano:tallone"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "obbligatoria", "nome": "su_base_decrescente", "op": "", "param": "| restano:tallone"}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "base_crescente", "op": "", "param": "| vuote:tallone"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "base_decrescente", "op": "", "param": "| vuote:tallone"}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "a_turno", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "dai_carta", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "costruzione", "condizione2": "tallone_vuoto", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "tra_mazzetti", "op": "e", "param": "su_o_giu,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "zona_vuota", "condizione2": "tallone_vuoto", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "in_mazzetto_vuoto", "op": "e", "param": ""}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "tallone_vuoto", "condizione2": "nessuna_altra_mossa", "da": "tutta(zona)", "da_zona": "mazzetti", "effetto": "capovolgi", "nome": "ridistribuisci", "op": "e", "param": "giri:2,inverso"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Mazzo", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi crescenti", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti", "n": 4, "nome": "basi_giu", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Mazzetti", "n": 12, "nome": "mazzetti", "tipo": "griglia"}]}
