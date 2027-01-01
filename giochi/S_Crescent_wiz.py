from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Crescent_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Mescolate (Mescola) (9).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 pile da 6 carte (96 in tutto), attorno alle basi su tre lati.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila e la cima delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte possono tornare sulle pile o passare sull'altra base dello stesso seme.\n"
        "- Spostamenti: sulle pile per seme, in salita o in discesa, con Asso e Re vicini.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: la mescolata porta in cima la carta in fondo a ogni pila, fino a «Mescolate (Mescola)» volte.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; la carta di partenza di una base non si sposta.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Mescolate (Mescola)", "tipo": "intero", "min": 1, "max": 999999, "default": 9},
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
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti (Asso → Re)"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti (Re → Asso)"
            },
            {
                "nome": "colonne",
                "tipo": "cornice",
                "etichetta": "Tableau",
                "n": 16,
                "lati": "sinistra:3,alto:10,destra:3"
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
    "id": "analizzatore/S_Crescent_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CrescentWiz:
    """Logica di una singola partita a S_Crescent_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=9, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(16)]  # 16 pile
        self.rimaste: int = 0  # contatore
        self._giri_mescola = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_su: assi (4)
        for _s in self.basi_su:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_su[_s].append(_asso)
        # basi_giu: re (4)
        for _s in self.basi_giu:  # il re di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[-1], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_giu[_s].append(_asso)
        # colonne: a_giro (96)
        for _i in range(96):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_carte[_pos + _i])
        _pos += 96
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_crescent_wiz",
                    "data": {
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tableau_base_crescente ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA tableau_base_decrescente ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA tableau_tableau      ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE stesso_seme_adiacente_circolare  EFF nessuno
    # MOSSA base_crescente_tableau base_del_seme(zona)(basi_su) -> ogni_pila(zona)(colonne)  SE stesso_seme_adiacente_circolare e non_carta_di_partenza  EFF nessuno
    # MOSSA base_decrescente_tableau base_del_seme(zona)(basi_giu) -> ogni_pila(zona)(colonne)  SE stesso_seme_adiacente_circolare e non_carta_di_partenza  EFF nessuno
    # MOSSA base_crescente_a_decrescente base_del_seme(zona)(basi_su) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme e non_carta_di_partenza  EFF nessuno
    # MOSSA base_decrescente_a_crescente base_del_seme(zona)(basi_giu) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale e non_carta_di_partenza  EFF nessuno
    # MOSSA mescola              tutta(zona)(colonne) -> ogni_pila(zona)(colonne)  SE sempre  EFF ruota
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

    def _mosse_tableau_base_crescente(self, stato) -> list:
        """Mosse legali: tableau_base_crescente - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('tableau_base_crescente', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_base_crescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_base_decrescente(self, stato) -> list:
        """Mosse legali: tableau_base_decrescente - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('tableau_base_decrescente', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_base_decrescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_tableau(self, stato) -> list:
        """Mosse legali: tableau_tableau - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se stesso_seme_adiacente_circolare"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1):
                    mosse.append(('tableau_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_base_crescente_tableau(self, stato) -> list:
        """Mosse legali: base_crescente_tableau - base_del_seme(zona)(basi_su) -> ogni_pila(zona)(colonne) se stesso_seme_adiacente_circolare e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_su.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) and (len(_pila_da) > 1):
                    mosse.append(('base_crescente_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_base_crescente_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_su[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_base_decrescente_tableau(self, stato) -> list:
        """Mosse legali: base_decrescente_tableau - base_del_seme(zona)(basi_giu) -> ogni_pila(zona)(colonne) se stesso_seme_adiacente_circolare e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_giu.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) and (len(_pila_da) > 1):
                    mosse.append(('base_decrescente_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_base_decrescente_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_giu[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_base_crescente_a_decrescente(self, stato) -> list:
        """Mosse legali: base_crescente_a_decrescente - base_del_seme(zona)(basi_su) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_su.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) and (len(_pila_da) > 1):
                    mosse.append(('base_crescente_a_decrescente', _i_da, _k, _i_a))
        return mosse

    def _applica_base_crescente_a_decrescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_su[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_base_decrescente_a_crescente(self, stato) -> list:
        """Mosse legali: base_decrescente_a_crescente - base_del_seme(zona)(basi_giu) -> base_del_seme(zona)(basi_su) se stesso_seme_sale e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_giu.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) and (len(_pila_da) > 1):
                    mosse.append(('base_decrescente_a_crescente', _i_da, _k, _i_a))
        return mosse

    def _applica_base_decrescente_a_crescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_giu[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_mescola(self, stato) -> list:
        """Mosse legali: mescola - in ogni pila di colonne la carta in fondo va in cima"""
        if self._giri_mescola >= self.N_ROUND or not any(len(_p) > 1 for _p in self.colonne):
            return []
        _pila_da = None
        if True:
            return [('mescola', None, 0, None)]
        return []

    def _applica_mescola(self, stato, mossa):
        for _p in self.colonne:
            if len(_p) > 1:
                _p.append(_p.pop(0))  # la carta in fondo va in cima
        self._giri_mescola += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_tableau_base_crescente(stato)
        mosse += self._mosse_tableau_base_decrescente(stato)
        mosse += self._mosse_tableau_tableau(stato)
        mosse += self._mosse_base_crescente_tableau(stato)
        mosse += self._mosse_base_decrescente_tableau(stato)
        mosse += self._mosse_base_crescente_a_decrescente(stato)
        mosse += self._mosse_base_decrescente_a_crescente(stato)
        mosse += self._mosse_mescola(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tableau_base_crescente':
            stato = self._applica_tableau_base_crescente(stato, mossa)
        elif tipo == 'tableau_base_decrescente':
            stato = self._applica_tableau_base_decrescente(stato, mossa)
        elif tipo == 'tableau_tableau':
            stato = self._applica_tableau_tableau(stato, mossa)
        elif tipo == 'base_crescente_tableau':
            stato = self._applica_base_crescente_tableau(stato, mossa)
        elif tipo == 'base_decrescente_tableau':
            stato = self._applica_base_decrescente_tableau(stato, mossa)
        elif tipo == 'base_crescente_a_decrescente':
            stato = self._applica_base_crescente_a_decrescente(stato, mossa)
        elif tipo == 'base_decrescente_a_crescente':
            stato = self._applica_base_decrescente_a_crescente(stato, mossa)
        elif tipo == 'mescola':
            stato = self._applica_mescola(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'colonne': [list(_p) for _p in self.colonne],
            'rimaste': self.rimaste,
            '_giri_mescola': self._giri_mescola,
        }

    def _ripristina(self, salvato: dict):
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.rimaste = salvato['rimaste']
        self._giri_mescola = salvato['_giri_mescola']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.colonne)), self.rimaste,)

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
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.colonne):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and (self._rango(_su) - self._rango(_sotto)) % len(self.VALORI) in (1, len(self.VALORI) - 1):
                    n += 1
        return n

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return 0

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
            # Se da PESCA_DOPO mosse nessuna migliora il punteggio entro l'orizzonte
            # si pesca dal tallone (se si può) invece di spostare carte a vuoto;
            # dopo STALLO mosse senza migliorare il record la partita è bloccata.
            scelta, valore, pesca = None, None, None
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
                        scelta, valore = mossa, v
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
            if valore <= attuale and stallo >= self.PESCA_DOPO and pesca is not None:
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

    engine = GameEngine(game_class=CrescentWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Crescent_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 274
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((91 - BB_X) * _sc)
    _basi_su_y0 = margin_y + int((83 - BB_Y) * _sc)
    _basi_su_w, _basi_su_h = int(136 * _sc), int(60 * _sc)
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
    _basi_giu_x0 = margin_x + int((91 - BB_X) * _sc)
    _basi_giu_y0 = margin_y + int((154 - BB_Y) * _sc)
    _basi_giu_w, _basi_giu_h = int(136 * _sc), int(60 * _sc)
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

    # ── colonne (cornice) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sc)
    _colonne_y0 = margin_y + int((12 - BB_Y) * _sc)
    _colonne_w, _colonne_h = int(296 * _sc), int(220 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 16, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 16, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    from core.geometria import cornice_in_rettangolo as _cornice
    _colonne_lati = [('sinistra', 3), ('alto', 10), ('destra', 3)]   # lati e pile di ciascuno, nell'ordine delle pile
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    for _ci, (_x, _y) in enumerate(_cornice(_colonne_lati, _colonne_x0, _colonne_y0, _colonne_w, _colonne_h,
                                            CARD_W, CARD_H)):
        _pila = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _nc   = _colonne_cop[_ci] if _ci < len(_colonne_cop) else 0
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((139 - BB_X) * _sc)
    _rimaste_y0 = margin_y + int((246 - BB_Y) * _sc)
    _rimaste_w, _rimaste_h = int(41 * _sc), int(40 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina non dice esplicitamente come sono divise le otto basi per seme. Si assume una base crescente e una decrescente per ciascuno dei 4 semi, come suggerisce la sezione sulle strategie («ogni seme ha due pile di base»). I due mazzi danno così 26 carte per seme, 13 per base.", "Distribuzione: un Asso per seme sulle basi crescenti e un Re per seme sulle basi decrescenti, poi le altre 96 carte a giro sulle 16 pile (6 ciascuna), come dice la pagina; l'ordine con cui si danno le carte non è indicato.", "Tutte le carte del tableau sono scoperte: la pagina dice che si può guardare sotto la carta in cima (e le istruzioni dicono che solo la carta in cima si può spostare). Quindi «coperte: nessuna»; in gioco si muove solo la cima di ogni pila, e il tavolo (zona «cornice») mostra solo la cima e il numero di carte di ogni pila.", "Si sposta una carta alla volta: la pagina parla solo della «carta in cima», mai di sequenze mosse in blocco.", "Sul tableau si costruisce sullo stesso seme con rango ±1 e avvolgimento (Re su Asso, Asso su Re). Non è ammesso alcun movimento su una pila vuota, come dice la pagina.", "Mosse tra le basi: la pagina dice solo «tra le pile di base». Si interpreta come la carta in cima a una base che va sulla base dello stesso seme dell'altra direzione, con le regole delle basi (senza avvolgimento). Le mosse dalle basi al tableau usano la regola del tableau. La carta di partenza di una base non si sposta mai.", "«Mescola»: in ogni pila del tableau la carta in fondo va in cima, al massimo 9 volte. La pagina dice di usarlo quando si è bloccati; nel gioco generato è l'ultima regola in ordine di priorità e il look-ahead lo usa quando conviene.", "Ordine di priorità: prima le mosse verso le basi, poi gli spostamenti sul tableau, poi le mosse dalle basi (che di solito peggiorano la posizione), per ultimo «Mescola». La pagina non dà alcun ordine.", "Vittoria: tutte le carte sulle basi, resa con n_carte_rimaste = 0 perché ci sono due zone di basi e «basi_complete» ne controlla una sola. Sconfitta: nessuna mossa possibile (la pagina non la definisce).", "Posizione delle zone sul tavolo (le basi dentro la cornice, il contatore sotto, nel lato aperto), strategia (look-ahead 2) e numero di partite (100) sono scelte dell'analisi: la pagina non le indica."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Mescolate (Mescola) (9).\n\n2. Preparazione del tavolo\n- Tavolo: 16 pile da 6 carte (96 in tutto), attorno alle basi su tre lati.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte possono tornare sulle pile o passare sull'altra base dello stesso seme.\n- Spostamenti: sulle pile per seme, in salita o in discesa, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la mescolata porta in cima la carta in fondo a ogni pila, fino a «Mescolate (Mescola)» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta di partenza di una base non si sposta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Mescolate (Mescola) (9).\n\n2. Preparazione del tavolo\n- Tavolo: 16 pile da 6 carte (96 in tutto), attorno alle basi su tre lati.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte possono tornare sulle pile o passare sull'altra base dello stesso seme.\n- Spostamenti: sulle pile per seme, in salita o in discesa, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la mescolata porta in cima la carta in fondo a ogni pila, fino a «Mescolate (Mescola)» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta di partenza di una base non si sposta.\n- Regole non applicate: non applicabile.", "fonte": "https://www.solitalian.it/solitario-crescent", "regole_non_esprimibili": [], "titolo": "Solitario Crescent", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si sposta una carta alla volta: la pagina parla solo della «carta in cima», mai di sequenze mosse in blocco.", "modifiche": [["m", "tableau_tableau", {"da": "sequenza(zona)"}]], "frasi": [["Si sposta una carta alla volta: la pagina parla solo della «carta in cima», mai di sequenze mosse in blocco.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Mosse tra le basi: la pagina dice solo «tra le pile di base». Si interpreta come la carta in cima a una base che va sulla base dello stesso seme dell'altra direzione, con le regole delle basi (senza avvolgimento). Le mosse dalle basi al tableau usano la regola del tableau. La carta di partenza di una base non si sposta mai.", "modifiche": [["-m", "base_crescente_a_decrescente"], ["-m", "base_decrescente_a_crescente"]], "frasi": [["Mosse tra le basi: la pagina dice solo «tra le pile di base». Si interpreta come la carta in cima a una base che va sulla base dello stesso seme dell'altra direzione, con le regole delle basi (senza avvolgimento). Le mosse dalle basi al tableau usano la regola del tableau. La carta di partenza di una base non si sposta mai.", "Risposta «No»: tra le basi non si passano carte."]]}], "note": ["Distribuzione: un Asso per seme sulle basi crescenti e un Re per seme sulle basi decrescenti, poi le altre 96 carte a giro sulle 16 pile (6 ciascuna), come dice la pagina; l'ordine con cui si danno le carte non è indicato.", "La pagina non dice esplicitamente come sono divise le otto basi per seme. Si assume una base crescente e una decrescente per ciascuno dei 4 semi, come suggerisce la sezione sulle strategie («ogni seme ha due pile di base»). I due mazzi danno così 26 carte per seme, 13 per base.", "Ordine di priorità: prima le mosse verso le basi, poi gli spostamenti sul tableau, poi le mosse dalle basi (che di solito peggiorano la posizione), per ultimo «Mescola». La pagina non dà alcun ordine.", "Posizione delle zone sul tavolo (le basi dentro la cornice, il contatore sotto, nel lato aperto), strategia (look-ahead 2) e numero di partite (100) sono scelte dell'analisi: la pagina non le indica.", "Tutte le carte del tableau sono scoperte: la pagina dice che si può guardare sotto la carta in cima (e le istruzioni dicono che solo la carta in cima si può spostare). Quindi «coperte: nessuna»; in gioco si muove solo la cima di ogni pila, e il tavolo (zona «cornice») mostra solo la cima e il numero di carte di ogni pila.", "Vittoria: tutte le carte sulle basi, resa con n_carte_rimaste = 0 perché ci sono due zone di basi e «basi_complete» ne controlla una sola. Sconfitta: nessuna mossa possibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 60, "label": "Basi crescenti (Asso → Re)", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 136, "x": 91, "y": 83}, {"h": 60, "label": "Basi decrescenti (Re → Asso)", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 136, "x": 91, "y": 154}, {"h": 220, "label": "Tableau", "nome": "colonne", "props": {"lati": "sinistra:3,alto:10,destra:3", "n": 16, "tipo_zona": "cornice"}, "tipo": "cornice", "w": 296, "x": 12, "y": 12}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 41, "x": 139, "y": 246}], "distrib": [{"carte": 4, "coperte": "nessuna", "schema": "assi", "zona": "basi_su"}, {"carte": 4, "coperte": "nessuna", "schema": "re", "zona": "basi_giu"}, {"carte": 96, "coperte": "nessuna", "schema": "a_giro", "zona": "colonne"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Mescolate (Mescola) (9).\n\n2. Preparazione del tavolo\n- Tavolo: 16 pile da 6 carte (96 in tutto), attorno alle basi su tre lati.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte possono tornare sulle pile o passare sull'altra base dello stesso seme.\n- Spostamenti: sulle pile per seme, in salita o in discesa, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la mescolata porta in cima la carta in fondo a ogni pila, fino a «Mescolate (Mescola)» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta di partenza di una base non si sposta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "n_mazzi": 2, "nome": "S_Crescent_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "tableau_base_crescente", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "tableau_base_decrescente", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "tableau_tableau", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_su", "effetto": "nessuno", "nome": "base_crescente_tableau", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_giu", "effetto": "nessuno", "nome": "base_decrescente_tableau", "op": "e", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_su", "effetto": "nessuno", "nome": "base_crescente_a_decrescente", "op": "e", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_giu", "effetto": "nessuno", "nome": "base_decrescente_a_crescente", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "colonne", "effetto": "ruota", "nome": "mescola", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 9, "etichetta": "Mescolate (Mescola)", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi crescenti (Asso → Re)", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti (Re → Asso)", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Tableau", "lati": "sinistra:3,alto:10,destra:3", "n": 16, "nome": "colonne", "tipo": "cornice"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
