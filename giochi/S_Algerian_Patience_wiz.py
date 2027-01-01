from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Algerian_Patience_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 colonne da una carta e 6 pile di riserva da 4 carte (32 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 64 carte coperte.\n"
        "- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna e di ogni pila di riserva, e la cima delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme.\n"
        "- Spostamenti: sulle colonne in salita o in discesa per seme, con Asso e Re vicini.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una colonna vuota va qualsiasi carta; le pile di riserva ne ricevono solo dal tallone.\n"
        "- Uso del tallone: si danno 2 carte a ogni pila di riserva; le ultime 8 vanno una per colonna.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si può distribuire in qualsiasi momento; la carta di partenza di una base non si sposta.\n"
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
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 8
            },
            {
                "nome": "riserva",
                "tipo": "colonne",
                "etichetta": "Riserva",
                "n": 6
            },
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
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Algerian_Patience_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class AlgerianPatienceWiz:
    """Logica di una singola partita a S_Algerian_Patience_wiz."""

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
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(8)]  # 8 pile
        self.riserva: list = [[] for _ in range(6)]  # 6 pile
        self.tallone: list = []  # pila singola
        self.rimaste: int = 0  # contatore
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
        # colonne: per_pila (1)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riserva: per_pila (4)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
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
                    "type": "s_algerian_patience_wiz",
                    "data": {
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base_crescente ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA colonna_base_decrescente ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riserva_base_crescente ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_base_decrescente ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riserva_colonna      ogni_pila(zona)(riserva) -> ogni_pila(zona)(colonne)  SE stesso_seme_adiacente_circolare o zona_vuota  EFF nessuno
    # MOSSA colonna_colonna      ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE stesso_seme_adiacente_circolare o zona_vuota  EFF nessuno
    # MOSSA base_crescente_a_decrescente base_del_seme(zona)(basi_su) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme e non_carta_di_partenza  EFF nessuno
    # MOSSA base_decrescente_a_crescente base_del_seme(zona)(basi_giu) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale e non_carta_di_partenza  EFF nessuno
    # MOSSA distribuisci_riserva tallone(tallone) -> ogni_pila(zona)(riserva)  SE sempre  PAR per_pila:2,lascia:8  EFF nessuno
    # MOSSA distribuisci_colonne tallone(tallone) -> ogni_pila(zona)(colonne)  SE sempre  PAR ultime:8  EFF nessuno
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

    def _mosse_colonna_base_crescente(self, stato) -> list:
        """Mosse legali: colonna_base_crescente - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('colonna_base_crescente', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_crescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base_decrescente(self, stato) -> list:
        """Mosse legali: colonna_base_decrescente - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('colonna_base_decrescente', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_decrescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_crescente(self, stato) -> list:
        """Mosse legali: riserva_base_crescente - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base_crescente', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_crescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_decrescente(self, stato) -> list:
        """Mosse legali: riserva_base_decrescente - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('riserva_base_decrescente', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_decrescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_colonna(self, stato) -> list:
        """Mosse legali: riserva_colonna - ogni_pila(zona)(riserva) -> ogni_pila(zona)(colonne) se stesso_seme_adiacente_circolare o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) or (_a_carta is None):
                    mosse.append(('riserva_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_colonna(self, stato) -> list:
        """Mosse legali: colonna_colonna - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se stesso_seme_adiacente_circolare o zona_vuota"""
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
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) or (_a_carta is None):
                    mosse.append(('colonna_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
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

    def _mosse_distribuisci_riserva(self, stato) -> list:
        """Distribuisce dal tallone 2 carte scoperte su ogni pila di riserva, lasciandone 8 nel tallone."""
        if self.tallone and len(self.tallone) > 8:
            return [('distribuisci_riserva', 'distribuisci', min(len(self.tallone) - 8, 2 * len(self.riserva)), None)]
        return []

    def _applica_distribuisci_riserva(self, stato, mossa):
        for _k in range(mossa[2]):  # una carta per pila, a giro
            _i = _k % len(self.riserva)
            self.riserva[_i].append(self.tallone.pop())
        return stato

    def _mosse_distribuisci_colonne(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di colonne; solo quando nel tallone restano al massimo 8 carte."""
        if self.tallone and len(self.tallone) <= 8:
            return [('distribuisci_colonne', 'distribuisci', min(len(self.tallone), len(self.colonne)), None)]
        return []

    def _applica_distribuisci_colonne(self, stato, mossa):
        for _i in range(mossa[2]):
            self.colonne[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_colonna_base_crescente(stato)
        mosse += self._mosse_colonna_base_decrescente(stato)
        mosse += self._mosse_riserva_base_crescente(stato)
        mosse += self._mosse_riserva_base_decrescente(stato)
        mosse += self._mosse_riserva_colonna(stato)
        mosse += self._mosse_colonna_colonna(stato)
        mosse += self._mosse_base_crescente_a_decrescente(stato)
        mosse += self._mosse_base_decrescente_a_crescente(stato)
        mosse += self._mosse_distribuisci_riserva(stato)
        mosse += self._mosse_distribuisci_colonne(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base_crescente':
            stato = self._applica_colonna_base_crescente(stato, mossa)
        elif tipo == 'colonna_base_decrescente':
            stato = self._applica_colonna_base_decrescente(stato, mossa)
        elif tipo == 'riserva_base_crescente':
            stato = self._applica_riserva_base_crescente(stato, mossa)
        elif tipo == 'riserva_base_decrescente':
            stato = self._applica_riserva_base_decrescente(stato, mossa)
        elif tipo == 'riserva_colonna':
            stato = self._applica_riserva_colonna(stato, mossa)
        elif tipo == 'colonna_colonna':
            stato = self._applica_colonna_colonna(stato, mossa)
        elif tipo == 'base_crescente_a_decrescente':
            stato = self._applica_base_crescente_a_decrescente(stato, mossa)
        elif tipo == 'base_decrescente_a_crescente':
            stato = self._applica_base_decrescente_a_crescente(stato, mossa)
        elif tipo == 'distribuisci_riserva':
            stato = self._applica_distribuisci_riserva(stato, mossa)
        elif tipo == 'distribuisci_colonne':
            stato = self._applica_distribuisci_colonne(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'colonne': [list(_p) for _p in self.colonne],
            'riserva': [list(_p) for _p in self.riserva],
            'tallone': list(self.tallone),
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.tallone = list(salvato['tallone'])
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.colonne)), tuple(map(tuple, self.riserva)), tuple(self.tallone), self.rimaste,)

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

    engine = GameEngine(game_class=AlgerianPatienceWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Algerian_Patience_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.97)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(139 * _sc), int(60 * _sc)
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
    _basi_giu_x0 = margin_x + int((168 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(139 * _sc), int(60 * _sc)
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

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((86 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(296 * _sc), int(153 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 8, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 8, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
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

    # ── riserva (colonne) ──
    _riserva_x0 = margin_x + int((53 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((250 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(213 * _sc), int(117 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 6, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 6, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    _riserva_sot = data.get("riserva_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(6):
        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _nc  = _riserva_cop[_ci] if _ci < len(_riserva_cop) else 0
        _ns  = _riserva_sot[_ci] if _ci < len(_riserva_sot) else 0
        _x   = _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr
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

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((250 - BB_Y) * _sy)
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((272 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((250 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Forma classica: 1 carta in ciascuna delle 8 colonne e 6 pile di riserva da 4 carte (le regole citano anche 4 colonne da 1 e 4 da 2, e riserve da 6: non usate).", "Gli 8 Assi e Re di partenza si tolgono dal mazzo prima di distribuire: restano 64 carte nel tallone.", "Le carte della riserva sono tutte scoperte; si muove solo quella in cima.", "Distribuzione dal tallone: 64 carte non si dividono in giri da 12 più un ultimo giro da 8. Si fanno 4 giri da 12 (2 per pila di riserva), un giro da 8 sulla riserva (2 alle prime due pile, 1 alle altre) e l'ultimo da 8, una per colonna.", "Dal tallone si può distribuire in qualsiasi momento, anche con colonne o pile di riserva vuote. Le pile di riserva vuote si riempiono solo con le distribuzioni.", "Passaggio tra le basi dello stesso seme (indicato come variante): ammesso in qualsiasi momento, una carta alla volta, tranne la carta di partenza.", "Le carte sulle basi non tornano sulle colonne.", "Ordine di priorità: basi, poi dalla riserva alle colonne, tra colonne, tra basi e infine il tallone. Strategia (look-ahead 2), numero di partite (100) e posizione delle zone sono scelte dell'analisi."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta e 6 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e di ogni pila di riserva, e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme.\n- Spostamenti: sulle colonne in salita o in discesa per seme, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta; le pile di riserva ne ricevono solo dal tallone.\n- Uso del tallone: si danno 2 carte a ogni pila di riserva; le ultime 8 vanno una per colonna.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento; la carta di partenza di una base non si sposta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta e 6 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e di ogni pila di riserva, e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme.\n- Spostamenti: sulle colonne in salita o in discesa per seme, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta; le pile di riserva ne ricevono solo dal tallone.\n- Uso del tallone: si danno 2 carte a ogni pila di riserva; le ultime 8 vanno una per colonna.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento; la carta di partenza di una base non si sposta.\n- Regole non applicate: non applicabile.", "fonte": "", "regole_non_esprimibili": [], "titolo": "Algerian Patience", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte sulle basi non tornano sulle colonne.", "modifiche": [["cp", "colonna_colonna", "riporta_basi_su", {"da": "base_del_seme(zona)", "da_zona": "basi_su", "effetto": "nessuno"}], ["cp", "riporta_basi_su", "riporta_basi_giu", {"da": "base_del_seme(zona)", "da_zona": "basi_giu", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non tornano sulle colonne.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Dal tallone si può distribuire in qualsiasi momento, anche con colonne o pile di riserva vuote. Le pile di riserva vuote si riempiono solo con le distribuzioni.", "modifiche": [["q", "distribuisci_riserva", "ripiego"], ["q", "distribuisci_colonne", "ripiego"]], "frasi": [["Dal tallone si può distribuire in qualsiasi momento, anche con colonne o pile di riserva vuote. Le pile di riserva vuote si riempiono solo con le distribuzioni.", "Risposta «No»: dal tallone si distribuisce solo quando non ci sono altre mosse."]]}, {"assunzione": "Passaggio tra le basi dello stesso seme (indicato come variante): ammesso in qualsiasi momento, una carta alla volta, tranne la carta di partenza.", "modifiche": [["-m", "base_crescente_a_decrescente"], ["-m", "base_decrescente_a_crescente"]], "frasi": [["Passaggio tra le basi dello stesso seme (indicato come variante): ammesso in qualsiasi momento, una carta alla volta, tranne la carta di partenza.", "Risposta «No»: tra le basi non si passano carte."]]}, {"assunzione": "Gli 8 Assi e Re di partenza si tolgono dal mazzo prima di distribuire: restano 64 carte nel tallone.", "modifiche": [["d", "basi_su", {"carte": 0}], ["d", "basi_giu", {"carte": 0}], ["m", "colonna_base_crescente", {"condizione2": "asso_su_vuota", "op": "o"}], ["m", "riserva_base_crescente", {"condizione2": "asso_su_vuota", "op": "o"}], ["m", "base_decrescente_a_crescente", {"condizione2": "asso_su_vuota", "op": "o"}], ["m", "colonna_base_decrescente", {"condizione2": "re_su_vuota", "op": "o"}], ["m", "riserva_base_decrescente", {"condizione2": "re_su_vuota", "op": "o"}], ["m", "base_crescente_a_decrescente", {"condizione2": "re_su_vuota", "op": "o"}]], "frasi": [["Gli 8 Assi e Re di partenza si tolgono dal mazzo prima di distribuire: restano 64 carte nel tallone.", "Risposta «No»: le carte di partenza delle basi sono mescolate nel mazzo e ci vanno quando escono."]]}, {"assunzione": "Forma classica: 1 carta in ciascuna delle 8 colonne e 6 pile di riserva da 4 carte (le regole citano anche 4 colonne da 1 e 4 da 2, e riserve da 6: non usate).", "modifiche": [["d", "riserva", {"carte": 6}]], "frasi": [["Forma classica: 1 carta in ciascuna delle 8 colonne e 6 pile di riserva da 4 carte (le regole citano anche 4 colonne da 1 e 4 da 2, e riserve da 6: non usate).", "Risposta «No»: le pile di riserva hanno 6 carte."]]}], "note": ["Le carte della riserva sono tutte scoperte; si muove solo quella in cima.", "Ordine di priorità: basi, poi dalla riserva alle colonne, tra colonne, tra basi e infine il tallone. Strategia (look-ahead 2), numero di partite (100) e posizione delle zone sono scelte dell'analisi."]}, "builder_originale": null, "designer": [{"h": 60, "label": "Basi crescenti (Asso → Re)", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 139, "x": 12, "y": 12}, {"h": 60, "label": "Basi decrescenti (Re → Asso)", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 139, "x": 168, "y": 12}, {"h": 153, "label": "Colonne", "nome": "colonne", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 86}, {"h": 117, "label": "Riserva", "nome": "riserva", "props": {"n": 6, "tipo_zona": "colonne"}, "tipo": "riga", "w": 213, "x": 53, "y": 250}, {"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 250}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 272, "y": 250}], "distrib": [{"carte": 4, "coperte": "nessuna", "schema": "assi", "zona": "basi_su"}, {"carte": 4, "coperte": "nessuna", "schema": "re", "zona": "basi_giu"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 4, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 64, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta e 6 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e di ogni pila di riserva, e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme.\n- Spostamenti: sulle colonne in salita o in discesa per seme, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta; le pile di riserva ne ricevono solo dal tallone.\n- Uso del tallone: si danno 2 carte a ogni pila di riserva; le ultime 8 vanno una per colonna.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento; la carta di partenza di una base non si sposta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Algerian_Patience_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_crescente", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_decrescente", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_crescente", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_decrescente", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_colonna", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_colonna", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_su", "effetto": "nessuno", "nome": "base_crescente_a_decrescente", "op": "e", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_giu", "effetto": "nessuno", "nome": "base_decrescente_a_crescente", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci_riserva", "op": "", "param": "per_pila:2,lascia:8"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci_colonne", "op": "", "param": "ultime:8"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi crescenti (Asso → Re)", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti (Re → Asso)", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Colonne", "n": 8, "nome": "colonne", "tipo": "colonne"}, {"etichetta": "Riserva", "n": 6, "nome": "riserva", "tipo": "colonne"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
