from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Cicely_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 mazzetti da 4 carte (32 in tutto) e 8 posti di riserva, una carta ciascuno.\n"
        "- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n"
        "- Tallone: 64 carte coperte.\n"
        "- Altre zone: 8 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto, le carte della riserva e la cima delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme.\n"
        "- Spostamenti: sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: un mazzetto vuoto riceve subito 4 carte dal tallone; in un posto vuoto della riserva può andare l'ultima di un mazzetto.\n"
        "- Uso del tallone: si danno 4 carte a ogni mazzetto.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; si può distribuire in qualsiasi momento.\n"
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
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti (dall'Asso)"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti (dal Re)"
            },
            {
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Riserva",
                "n": 8
            },
            {
                "nome": "mazzetti",
                "tipo": "colonne",
                "etichetta": "Mazzetti",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Cicely_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CicelyWiz:
    """Logica di una singola partita a S_Cicely_wiz."""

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
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.riserva: list = [[] for _ in range(8)]  # 8 pile
        self.mazzetti: list = [[] for _ in range(8)]  # 8 pile
        self.mazzetti_coperte: list = [0] * len(self.mazzetti)  # quante carte coperte in fondo a ogni pila
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # mazzetti: per_pila (4), coperte: tranne_ultima
        for _i in range(len(self.mazzetti)):
            self.mazzetti[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
        self.mazzetti_coperte = [max(len(_p) - 1, 0) for _p in self.mazzetti]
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
                    "type": "s_cicely_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                        "mazzetti_coperte": list(self.mazzetti_coperte),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_mazzetto      cima(zona)(tallone) -> ogni_pila(zona)(mazzetti)  SE zona_vuota  EFF obbligatoria
    # MOSSA riserva_base_su      ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riserva_base_giu     ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA mazzetto_base_su     ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale o asso_su_vuota  EFF scopri_sotto
    # MOSSA mazzetto_base_giu    ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme o re_su_vuota  EFF scopri_sotto
    # MOSSA mazzetto_mazzetto    ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti)  SE stesso_seme e adiacente_rango  EFF scopri_sotto
    # MOSSA riserva_mazzetto     ogni_pila(zona)(riserva) -> ogni_pila(zona)(mazzetti)  SE stesso_seme e adiacente_rango  EFF nessuno
    # MOSSA mazzetto_riserva     ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF scopri_sotto
    # MOSSA base_su_base_giu     base_del_seme(zona)(basi_su) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme e non_carta_di_partenza  EFF nessuno
    # MOSSA base_giu_base_su     base_del_seme(zona)(basi_giu) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale e non_carta_di_partenza  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(mazzetti)  SE sempre  PAR per_pila:4  EFF nessuno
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

    def _mosse_riempi_mazzetto(self, stato) -> list:
        """Mosse legali: riempi_mazzetto - cima(zona)(tallone) -> ogni_pila(zona)(mazzetti) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.mazzetti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_mazzetto', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_mazzetto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_su(self, stato) -> list:
        """Mosse legali: riserva_base_su - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_su) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riserva_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_giu(self, stato) -> list:
        """Mosse legali: riserva_base_giu - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riserva_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_mazzetto_base_su(self, stato) -> list:
        """Mosse legali: mazzetto_base_su - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_su) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('mazzetto_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_mazzetto_base_giu(self, stato) -> list:
        """Mosse legali: mazzetto_base_giu - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('mazzetto_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_mazzetto_mazzetto(self, stato) -> list:
        """Mosse legali: mazzetto_mazzetto - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(mazzetti) se stesso_seme e adiacente_rango"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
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
                if (_a_carta is not None and _da_carta[1] == _a_carta[1]) and (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1):
                    mosse.append(('mazzetto_mazzetto', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_mazzetto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_riserva_mazzetto(self, stato) -> list:
        """Mosse legali: riserva_mazzetto - ogni_pila(zona)(riserva) -> ogni_pila(zona)(mazzetti) se stesso_seme e adiacente_rango"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.mazzetti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1]) and (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1):
                    mosse.append(('riserva_mazzetto', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_mazzetto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _mosse_mazzetto_riserva(self, stato) -> list:
        """Mosse legali: mazzetto_riserva - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('mazzetto_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_base_su_base_giu(self, stato) -> list:
        """Mosse legali: base_su_base_giu - base_del_seme(zona)(basi_su) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_su.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) and (len(_pila_da) > 1):
                    mosse.append(('base_su_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_base_su_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_su[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_base_giu_base_su(self, stato) -> list:
        """Mosse legali: base_giu_base_su - base_del_seme(zona)(basi_giu) -> base_del_seme(zona)(basi_su) se stesso_seme_sale e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_giu.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) and (len(_pila_da) > 1):
                    mosse.append(('base_giu_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_base_giu_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_giu[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone 4 carte scoperte su ogni pila di mazzetti."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), 4 * len(self.mazzetti)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _k in range(mossa[2]):  # una carta per pila, a giro
            _i = _k % len(self.mazzetti)
            self.mazzetti[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi_mazzetto(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_riserva_base_su(stato)
        mosse += self._mosse_riserva_base_giu(stato)
        mosse += self._mosse_mazzetto_base_su(stato)
        mosse += self._mosse_mazzetto_base_giu(stato)
        mosse += self._mosse_mazzetto_mazzetto(stato)
        mosse += self._mosse_riserva_mazzetto(stato)
        mosse += self._mosse_mazzetto_riserva(stato)
        mosse += self._mosse_base_su_base_giu(stato)
        mosse += self._mosse_base_giu_base_su(stato)
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_mazzetto':
            stato = self._applica_riempi_mazzetto(stato, mossa)
            while len(self.mazzetti[mossa[3]]) < 4 and self.tallone:
                self.mazzetti[mossa[3]].append(self.tallone.pop())
        elif tipo == 'riserva_base_su':
            stato = self._applica_riserva_base_su(stato, mossa)
        elif tipo == 'riserva_base_giu':
            stato = self._applica_riserva_base_giu(stato, mossa)
        elif tipo == 'mazzetto_base_su':
            stato = self._applica_mazzetto_base_su(stato, mossa)
        elif tipo == 'mazzetto_base_giu':
            stato = self._applica_mazzetto_base_giu(stato, mossa)
        elif tipo == 'mazzetto_mazzetto':
            stato = self._applica_mazzetto_mazzetto(stato, mossa)
        elif tipo == 'riserva_mazzetto':
            stato = self._applica_riserva_mazzetto(stato, mossa)
        elif tipo == 'mazzetto_riserva':
            stato = self._applica_mazzetto_riserva(stato, mossa)
        elif tipo == 'base_su_base_giu':
            stato = self._applica_base_su_base_giu(stato, mossa)
        elif tipo == 'base_giu_base_su':
            stato = self._applica_base_giu_base_su(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'riserva': [list(_p) for _p in self.riserva],
            'mazzetti': [list(_p) for _p in self.mazzetti],
            'mazzetti_coperte': list(self.mazzetti_coperte),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]
        self.mazzetti_coperte = list(salvato['mazzetti_coperte'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.riserva)), tuple(map(tuple, self.mazzetti)), tuple(self.mazzetti_coperte),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su.values()) + sum(len(p) for p in self.basi_giu.values()))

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
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.mazzetti_coperte)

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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=CicelyWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Cicely_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.75), max(_sc, 0.81)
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

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((50 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(118 * _sc), int(71 * _sc)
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

    # ── basi_giu (basi_seme) ──
    _basi_giu_x0 = margin_x + int((183 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(118 * _sc), int(71 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", {})
    _semi_ord_basi_giu = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_giu):
        _p = basi_giu_raw.get(_s, []) if isinstance(basi_giu_raw, dict) \
            else (basi_giu_raw[_i] if _i < len(basi_giu_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_giu_x0 + (_i % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_i // _basi_giu_nc) * _basi_giu_dr + _i * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((101 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(59 * _sc), int(267 * _sc)
    _riserva_nc = 2   # pile per riga
    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0
    _riserva_dr = max(_riserva_h // 4, CARD_H + 4)   # passo tra le righe
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    for _ci in range(8):
        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx,
            "y":          _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr + _ci * _riserva_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── mazzetti (colonne) ──
    _mazzetti_x0 = margin_x + int((83 - BB_X) * _sx)
    _mazzetti_y0 = margin_y + int((101 - BB_Y) * _sy)
    _mazzetti_w, _mazzetti_h = int(224 * _sc), int(267 * _sc)
    _mazzetti_dx, _mazzetti_dy = max(_mazzetti_w // 8, CARD_W + 4), 0
    _mazzetti_nc, _mazzetti_dr = 8, 0   # una sola fila
    mazzetti_raw = data.get("mazzetti", [])
    _mazzetti_lst = mazzetti_raw if isinstance(mazzetti_raw, list) else []
    _mazzetti_cop = data.get("mazzetti_coperte", [0] * len(_mazzetti_lst))
    _mazzetti_sot = data.get("mazzetti_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _mazzetti_lst[_ci] if _ci < len(_mazzetti_lst) else []
        _nc  = _mazzetti_cop[_ci] if _ci < len(_mazzetti_cop) else 0
        _ns  = _mazzetti_sot[_ci] if _ci < len(_mazzetti_sot) else 0
        _x   = _mazzetti_x0 + (_ci % _mazzetti_nc) * _mazzetti_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina descrive Cicely solo per differenza: variante di Nivernaise con 8 mazzetti invece di 6, senza ridistribuzioni e con la possibilità di costruire. Tutte le altre regole sono prese da Nivernaise, cioè da Tournament con i mazzetti di cui si vede solo la carta in cima.", "La pagina dice solo che «è permesso costruire»: si è deciso che si costruisce sui mazzetti per seme, di un valore in su o in giù, senza passare tra Re e Asso, con carte singole prese dai mazzetti o dalla riserva.", "Ogni mazzetto iniziale ha 4 carte, come in Tournament.", "La distribuzione dal tallone dà quattro carte a ogni mazzetto (le 64 carte bastano per due distribuzioni complete). Si può fare in qualsiasi momento, perché il giocatore decide quando ha finito le sue mosse.", "L'obbligo di Tournament di rimescolare se tra le 8 carte della riserva non c'è né un Re né un Asso non è applicato: la pagina non dice se vale per Cicely.", "Un mazzetto svuotato si riempie subito, come in Tournament; qui, per i limiti del formato, con una sola carta. Finito il tallone resta vuoto e non vi si possono spostare carte.", "La carta in cima a una base può passare sull'altra base dello stesso seme, esclusa la carta di partenza.", "La sconfitta avviene quando non è più possibile alcuna mossa (la pagina non la definisce oltre)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 4 carte (32 in tutto) e 8 posti di riserva, una carta ciascuno.\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, le carte della riserva e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme.\n- Spostamenti: sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un mazzetto vuoto riceve subito 4 carte dal tallone; in un posto vuoto della riserva può andare l'ultima di un mazzetto.\n- Uso del tallone: si danno 4 carte a ogni mazzetto.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 4 carte (32 in tutto) e 8 posti di riserva, una carta ciascuno.\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, le carte della riserva e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme.\n- Spostamenti: sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un mazzetto vuoto riceve subito 4 carte dal tallone; in un posto vuoto della riserva può andare l'ultima di un mazzetto.\n- Uso del tallone: si danno 4 carte a ogni mazzetto.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Tournament_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Cicely", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La pagina dice solo che «è permesso costruire»: si è deciso che si costruisce sui mazzetti per seme, di un valore in su o in giù, senza passare tra Re e Asso, con carte singole prese dai mazzetti o dalla riserva.", "modifiche": [["-m", "mazzetto_mazzetto"], ["-m", "riserva_mazzetto"]], "frasi": [["La pagina dice solo che «è permesso costruire»: si è deciso che si costruisce sui mazzetti per seme, di un valore in su o in giù, senza passare tra Re e Asso, con carte singole prese dai mazzetti o dalla riserva.", "Risposta «No»: sui mazzetti non si costruisce."]]}, {"assunzione": "La distribuzione dal tallone dà quattro carte a ogni mazzetto (le 64 carte bastano per due distribuzioni complete). Si può fare in qualsiasi momento, perché il giocatore decide quando ha finito le sue mosse.", "modifiche": [["q", "distribuisci", "ripiego"]], "frasi": [["La distribuzione dal tallone dà quattro carte a ogni mazzetto (le 64 carte bastano per due distribuzioni complete). Si può fare in qualsiasi momento, perché il giocatore decide quando ha finito le sue mosse.", "Risposta «No»: si distribuisce solo quando non ci sono altre mosse."]]}, {"assunzione": "La carta in cima a una base può passare sull'altra base dello stesso seme, esclusa la carta di partenza.", "modifiche": [["-m", "base_su_base_giu"], ["-m", "base_giu_base_su"]], "frasi": [["La carta in cima a una base può passare sull'altra base dello stesso seme, esclusa la carta di partenza.", "Risposta «No»: tra le basi non si passano carte."]]}], "note": ["La pagina descrive Cicely solo per differenza: variante di Nivernaise con 8 mazzetti invece di 6, senza ridistribuzioni e con la possibilità di costruire. Tutte le altre regole sono prese da Nivernaise, cioè da Tournament con i mazzetti di cui si vede solo la carta in cima.", "La sconfitta avviene quando non è più possibile alcuna mossa (la pagina non la definisce oltre).", "Ogni mazzetto iniziale ha 4 carte, come in Tournament."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Basi crescenti (dall'Asso)", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 50, "y": 12}, {"h": 71, "label": "Basi decrescenti (dal Re)", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 183, "y": 12}, {"h": 267, "label": "Riserva", "nome": "riserva", "props": {"n": 8, "n_cols": 2, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 59, "x": 12, "y": 101}, {"h": 267, "label": "Mazzetti", "nome": "mazzetti", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 224, "x": 83, "y": 101}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 4, "coperte": "tranne_ultima", "schema": "per_pila", "zona": "mazzetti"}, {"carte": 64, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 4 carte (32 in tutto) e 8 posti di riserva, una carta ciascuno.\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, le carte della riserva e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme.\n- Spostamenti: sui mazzetti su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un mazzetto vuoto riceve subito 4 carte dal tallone; in un posto vuoto della riserva può andare l'ultima di un mazzetto.\n- Uso del tallone: si danno 4 carte a ogni mazzetto.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Cicely_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_mazzetto", "op": "", "param": "| porta:4"}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_su", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_giu", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "scopri_sotto", "nome": "mazzetto_base_su", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "scopri_sotto", "nome": "mazzetto_base_giu", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "stesso_seme", "condizione2": "adiacente_rango", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "scopri_sotto", "nome": "mazzetto_mazzetto", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "stesso_seme", "condizione2": "adiacente_rango", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_mazzetto", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "scopri_sotto", "nome": "mazzetto_riserva", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_su", "effetto": "nessuno", "nome": "base_su_base_giu", "op": "e", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_giu", "effetto": "nessuno", "nome": "base_giu_base_su", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": "per_pila:4"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi crescenti (dall'Asso)", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti (dal Re)", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Riserva", "n": 8, "nome": "riserva", "tipo": "griglia"}, {"etichetta": "Mazzetti", "n": 8, "nome": "mazzetti", "tipo": "colonne"}]}
