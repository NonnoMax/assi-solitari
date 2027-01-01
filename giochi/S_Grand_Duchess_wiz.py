from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Grand_Duchess_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ridistribuzioni (3).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile da una carta (4 in tutto).\n"
        "- Carte coperte: la riserva.\n"
        "- Tallone: 98 carte coperte.\n"
        "- Altre zone: riserva di 2 carte; 8 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila; a tallone finito, anche tutte le carte della riserva.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: ricevono carte solo dal tallone.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni pila e se ne mettono 2 coperte nella riserva; finito il tallone, la riserva si scopre.\n"
        "- Giri del tallone: finite le mosse, pile e riserva si raccolgono senza mescolare e tornano tallone, 3 volte; dopo l'ultima non si danno più carte alla riserva.\n"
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
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 99, "default": 3},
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
                "nome": "riserva",
                "tipo": "pila_coperta",
                "etichetta": "Riserva"
            },
            {
                "nome": "basi_crescenti",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti (A->K)"
            },
            {
                "nome": "basi_decrescenti",
                "tipo": "griglia",
                "etichetta": "Basi decrescenti (K->A)",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "tableau",
                "tipo": "colonne",
                "etichetta": "Tableau",
                "n": 4
            },
            {
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte rimaste",
                "conta": "carte_rimaste"
            },
            {
                "nome": "scoperta",
                "tipo": "pila",
                "etichetta": "Riserva scoperta"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Grand_Duchess_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class GrandDuchessWiz:
    """Logica di una singola partita a S_Grand_Duchess_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=3, mazzo_fisso=None):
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
        self.riserva: list = []  # pila singola
        self.basi_crescenti: dict = {s: [] for s in semi}  # basi per seme
        self.basi_decrescenti: list = [[] for _ in range(4)]  # 4 pile
        self.tableau: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        self.scoperta: list = []  # pila singola
        self._giri_raccogli = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # tableau: per_pila (1)
        for _i in range(len(self.tableau)):
            self.tableau[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riserva: n_carte (2), coperte: tutte
        self.riserva.extend(_carte[_pos:_pos + 2])
        _pos += 2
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
                    "type": "s_grand_duchess_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "riserva": list(getattr(self, "riserva", [])),
                        "basi_crescenti": {s: list(v) for s, v in getattr(self, "basi_crescenti", {}).items()},
                        "basi_decrescenti": [list(c) for c in getattr(self, "basi_decrescenti", [])],
                        "tableau": [list(c) for c in getattr(self, "tableau", [])],
                        "rimaste": self._carte_rimaste(),
                        "scoperta": list(getattr(self, "scoperta", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tableau_a_base_crescente ogni_pila(zona)(tableau) -> base_del_seme(zona)(basi_crescenti)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA tableau_a_base_decrescente ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_decrescenti)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA riserva_a_base_crescente ogni_carta(zona)(scoperta) -> base_del_seme(zona)(basi_crescenti)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riserva_a_base_decrescente ogni_carta(zona)(scoperta) -> ogni_pila(zona)(basi_decrescenti)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA tableau_a_avvio      ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_decrescenti)  SE base_unica e valori_elenco  PAR K  EFF nessuno
    # MOSSA riserva_a_avvio      ogni_carta(zona)(scoperta) -> ogni_pila(zona)(basi_decrescenti)  SE base_unica e valori_elenco  PAR K  EFF nessuno
    # MOSSA scopri_riserva       tutta(zona)(riserva) -> cima(zona)(scoperta)  SE tallone_vuoto  EFF obbligatoria
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(tableau)  SE sempre  PAR extra:2>riserva,salvo_ultimo  EFF nessuno
    # MOSSA raccogli             tutta(zona)(tableau,riserva,scoperta) -> cima(zona)(tallone)  SE tallone_vuoto e nessuna_altra_mossa  PAR giri:3,inverso  EFF capovolgi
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

    def _mosse_tableau_a_base_crescente(self, stato) -> list:
        """Mosse legali: tableau_a_base_crescente - ogni_pila(zona)(tableau) -> base_del_seme(zona)(basi_crescenti) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_crescenti[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('tableau_a_base_crescente', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_a_base_crescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_crescenti[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_a_base_decrescente(self, stato) -> list:
        """Mosse legali: tableau_a_base_decrescente - ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_decrescenti) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_decrescenti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('tableau_a_base_decrescente', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_a_base_decrescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_decrescenti[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_a_base_crescente(self, stato) -> list:
        """Mosse legali: riserva_a_base_crescente - ogni_carta(zona)(scoperta) -> base_del_seme(zona)(basi_crescenti)"""
        mosse = []
        _sorgenti = [(None, self.scoperta, _j) for _j in range(len(self.scoperta))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(_da_carta[1], self.basi_crescenti[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riserva_a_base_crescente', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_riserva_a_base_crescente(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.scoperta
        _carte = [_pila_da.pop(_j)]
        self.basi_crescenti[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_a_base_decrescente(self, stato) -> list:
        """Mosse legali: riserva_a_base_decrescente - ogni_carta(zona)(scoperta) -> ogni_pila(zona)(basi_decrescenti)"""
        mosse = []
        _sorgenti = [(None, self.scoperta, _j) for _j in range(len(self.scoperta))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.basi_decrescenti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('riserva_a_base_decrescente', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_riserva_a_base_decrescente(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.scoperta
        _carte = [_pila_da.pop(_j)]
        self.basi_decrescenti[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_a_avvio(self, stato) -> list:
        """Mosse legali: tableau_a_avvio - ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_decrescenti) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_decrescenti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_decrescenti if _p)) and (_da_carta[0] in ('K',)):
                    mosse.append(('tableau_a_avvio', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_a_avvio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_decrescenti[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_a_avvio(self, stato) -> list:
        """Mosse legali: riserva_a_avvio - ogni_carta(zona)(scoperta) -> ogni_pila(zona)(basi_decrescenti)"""
        mosse = []
        _sorgenti = [(None, self.scoperta, _j) for _j in range(len(self.scoperta))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.basi_decrescenti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_decrescenti if _p)) and (_da_carta[0] in ('K',)):
                    mosse.append(('riserva_a_avvio', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_riserva_a_avvio(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.scoperta
        _carte = [_pila_da.pop(_j)]
        self.basi_decrescenti[_i_a].extend(_carte)
        return stato

    def _mosse_scopri_riserva(self, stato) -> list:
        """Mosse legali: scopri_riserva - tutte le carte di riserva -> cima(zona)(scoperta)"""
        _carte = list(self.riserva)
        if not _carte:
            return []
        _pila_da = self.riserva
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.scoperta)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if not self.tallone:
                mosse.append(('scopri_riserva', None, len(_carte), _i_a))
        return mosse

    def _applica_scopri_riserva(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        _carte += self.riserva
        self.riserva.clear()
        self.scoperta.extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di tableau."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.tableau)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.tableau[_i].append(self.tallone.pop())
        if self._giri_raccogli < self.N_ROUND:  # non nell'ultimo giro
            for _ in range(min(2, len(self.tallone))):
                self.riserva.append(self.tallone.pop())
        return stato

    def _mosse_raccogli(self, stato) -> list:
        """Mosse legali: raccogli - tutte le carte di tableau, riserva, scoperta -> cima(zona)(tallone)"""
        _carte = [_c for _p in reversed(self.tableau) for _c in _p] + list(self.riserva) + list(self.scoperta)
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if ((not self.tallone) and (True)) and self._giri_raccogli < self.N_ROUND:
                mosse.append(('raccogli', None, len(_carte), _i_a))
        return mosse

    def _applica_raccogli(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in reversed(self.tableau):
            _carte += _p
            _p.clear()
        _carte += self.riserva
        self.riserva.clear()
        _carte += self.scoperta
        self.scoperta.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        self._giri_raccogli += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_tableau_a_base_crescente(stato)
        mosse += self._mosse_tableau_a_base_decrescente(stato)
        mosse += self._mosse_riserva_a_base_crescente(stato)
        mosse += self._mosse_riserva_a_base_decrescente(stato)
        mosse += self._mosse_tableau_a_avvio(stato)
        mosse += self._mosse_riserva_a_avvio(stato)
        _obbligate = self._mosse_scopri_riserva(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_distribuisci(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_raccogli(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tableau_a_base_crescente':
            stato = self._applica_tableau_a_base_crescente(stato, mossa)
        elif tipo == 'tableau_a_base_decrescente':
            stato = self._applica_tableau_a_base_decrescente(stato, mossa)
        elif tipo == 'riserva_a_base_crescente':
            stato = self._applica_riserva_a_base_crescente(stato, mossa)
        elif tipo == 'riserva_a_base_decrescente':
            stato = self._applica_riserva_a_base_decrescente(stato, mossa)
        elif tipo == 'tableau_a_avvio':
            stato = self._applica_tableau_a_avvio(stato, mossa)
        elif tipo == 'riserva_a_avvio':
            stato = self._applica_riserva_a_avvio(stato, mossa)
        elif tipo == 'scopri_riserva':
            stato = self._applica_scopri_riserva(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        elif tipo == 'raccogli':
            stato = self._applica_raccogli(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'riserva': list(self.riserva),
            'basi_crescenti': {_s: list(_p) for _s, _p in self.basi_crescenti.items()},
            'basi_decrescenti': [list(_p) for _p in self.basi_decrescenti],
            'tableau': [list(_p) for _p in self.tableau],
            'rimaste': self.rimaste,
            'scoperta': list(self.scoperta),
            '_giri_raccogli': self._giri_raccogli,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.riserva = list(salvato['riserva'])
        self.basi_crescenti = {_s: list(_p) for _s, _p in salvato['basi_crescenti'].items()}
        self.basi_decrescenti = [list(_p) for _p in salvato['basi_decrescenti']]
        self.tableau = [list(_p) for _p in salvato['tableau']]
        self.rimaste = salvato['rimaste']
        self.scoperta = list(salvato['scoperta'])
        self._giri_raccogli = salvato['_giri_raccogli']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.riserva), tuple(tuple(_p) for _p in self.basi_crescenti.values()), tuple(map(tuple, self.basi_decrescenti)), tuple(map(tuple, self.tableau)), self.rimaste, tuple(self.scoperta),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_crescenti.values()) + sum(len(p) for p in self.basi_decrescenti))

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
        return len(self.tallone) + len(self.riserva)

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

    engine = GameEngine(game_class=GrandDuchessWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Grand_Duchess_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 26, 29, 267, 409
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.6), max(_sc, 0.87)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((26 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((29 - BB_Y) * _sy)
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

    # ── riserva (pila_coperta) ──
    _riserva_x0 = margin_x + int((71 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((29 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(40 * _sc), int(71 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 5, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_top = _riserva_lst[-1] if _riserva_lst else None
    nodi.append({
        "carta":      "##" if _riserva_lst else None,
        "x":          _riserva_x0,
        "y":          _riserva_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _riserva_top is None,
        "depth":      len(_riserva_lst),
        "carte":      len(_riserva_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi_crescenti (basi_seme) ──
    _basi_crescenti_x0 = margin_x + int((145 - BB_X) * _sx)
    _basi_crescenti_y0 = margin_y + int((29 - BB_Y) * _sy)
    _basi_crescenti_w, _basi_crescenti_h = int(148 * _sc), int(71 * _sc)
    _basi_crescenti_dx, _basi_crescenti_dy = max(_basi_crescenti_w // 4, CARD_W + 4), 0
    _basi_crescenti_nc, _basi_crescenti_dr = 4, 0   # una sola fila
    basi_crescenti_raw = data.get("basi_crescenti", {})
    _semi_ord_basi_crescenti = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_crescenti):
        _p = basi_crescenti_raw.get(_s, []) if isinstance(basi_crescenti_raw, dict) \
            else (basi_crescenti_raw[_i] if _i < len(basi_crescenti_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_crescenti_x0 + (_i % _basi_crescenti_nc) * _basi_crescenti_dx,
            "y":          _basi_crescenti_y0 + (_i // _basi_crescenti_nc) * _basi_crescenti_dr + _i * _basi_crescenti_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_decrescenti (griglia) ──
    _basi_decrescenti_x0 = margin_x + int((145 - BB_X) * _sx)
    _basi_decrescenti_y0 = margin_y + int((118 - BB_Y) * _sy)
    _basi_decrescenti_w, _basi_decrescenti_h = int(148 * _sc), int(71 * _sc)
    _basi_decrescenti_dx, _basi_decrescenti_dy = max(_basi_decrescenti_w // 4, CARD_W + 4), 0
    _basi_decrescenti_nc, _basi_decrescenti_dr = 4, 0   # una sola fila
    basi_decrescenti_raw = data.get("basi_decrescenti", [])
    _basi_decrescenti_lst = basi_decrescenti_raw if isinstance(basi_decrescenti_raw, list) else []
    for _ci in range(4):
        _col = _basi_decrescenti_lst[_ci] if _ci < len(_basi_decrescenti_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_decrescenti_x0 + (_ci % _basi_decrescenti_nc) * _basi_decrescenti_dx,
            "y":          _basi_decrescenti_y0 + (_ci // _basi_decrescenti_nc) * _basi_decrescenti_dr + _ci * _basi_decrescenti_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── tableau (colonne) ──
    _tableau_x0 = margin_x + int((56 - BB_X) * _sx)
    _tableau_y0 = margin_y + int((296 - BB_Y) * _sy)
    _tableau_w, _tableau_h = int(207 * _sc), int(142 * _sc)
    _tableau_dx, _tableau_dy = max(_tableau_w // 4, CARD_W + 4), 0
    _tableau_nc, _tableau_dr = 4, 0   # una sola fila
    tableau_raw = data.get("tableau", [])
    _tableau_lst = tableau_raw if isinstance(tableau_raw, list) else []
    _tableau_cop = data.get("tableau_coperte", [0] * len(_tableau_lst))
    _tableau_sot = data.get("tableau_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
        _col = _tableau_lst[_ci] if _ci < len(_tableau_lst) else []
        _nc  = _tableau_cop[_ci] if _ci < len(_tableau_cop) else 0
        _ns  = _tableau_sot[_ci] if _ci < len(_tableau_sot) else 0
        _x   = _tableau_x0 + (_ci % _tableau_nc) * _tableau_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((88 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((120 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = data.get("rimaste_detto") or (rimaste_raw if isinstance(rimaste_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte rimaste",
        "valore":     _rimaste_v,
        "x":          _rimaste_x0,
        "y":          _rimaste_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    # ── scoperta (pila) ──
    _scoperta_x0 = margin_x + int((26 - BB_X) * _sx)
    _scoperta_y0 = margin_y + int((207 - BB_Y) * _sy)
    _scoperta_w, _scoperta_h = int(64 * _sc), int(88 * _sc)
    _scoperta_dx, _scoperta_dy = max(_scoperta_w // 5, CARD_W + 4), 0
    _scoperta_nc, _scoperta_dr = 5, 0   # una sola fila
    scoperta_raw = data.get("scoperta", [])
    _scoperta_lst = scoperta_raw if isinstance(scoperta_raw, list) else []
    _scoperta_top = _scoperta_lst[-1] if _scoperta_lst else None
    nodi.append({
        "carta":      _scoperta_top,
        "x":          _scoperta_x0,
        "y":          _scoperta_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scoperta_top is None,
        "depth":      len(_scoperta_lst),
        "carte":      len(_scoperta_lst),   # numero di carte (opzione del tavolo)
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le basi decrescenti sono state modellate come 4 colonne che accettano un Re su colonna vuota e poi scendono per seme, per distinguerle dalle 4 basi_seme crescenti.", "Sconfitta dichiarata quando non ci sono più mosse giocabili e non sono rimasti redeal disponibili."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: la riserva.\n- Tallone: 98 carte coperte.\n- Altre zone: riserva di 2 carte; 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila; a tallone finito, anche tutte le carte della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila e se ne mettono 2 coperte nella riserva; finito il tallone, la riserva si scopre.\n- Giri del tallone: finite le mosse, pile e riserva si raccolgono senza mescolare e tornano tallone, 3 volte; dopo l'ultima non si danno più carte alla riserva.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: la riserva.\n- Tallone: 98 carte coperte.\n- Altre zone: riserva di 2 carte; 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila; a tallone finito, anche tutte le carte della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila e se ne mettono 2 coperte nella riserva; finito il tallone, la riserva si scopre.\n- Giri del tallone: finite le mosse, pile e riserva si raccolgono senza mescolare e tornano tallone, 3 volte; dopo l'ultima non si danno più carte alla riserva.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Duchess_of_Luynes", "regole_non_esprimibili": [], "titolo": "Grand Duchess", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Le basi decrescenti sono state modellate come 4 colonne che accettano un Re su colonna vuota e poi scendono per seme, per distinguerle dalle 4 basi_seme crescenti.", "Sconfitta dichiarata quando non ci sono più mosse giocabili e non sono rimasti redeal disponibili."]}, "builder_originale": {"codice": "def build_s_grand_duchess_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Grand_Duchess_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 17, 29, 276, 325\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - (CARD_H + 24) * 1) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.6), max(_sc, 0.81)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((26 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((29 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── riserva (pila_coperta) ──\n    _riserva_x0 = margin_x + int((71 - BB_X) * _sx)\n    _riserva_y0 = margin_y + int((29 - BB_Y) * _sy)\n    _riserva_w, _riserva_h = int(40 * _sc), int(71 * _sc)\n    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0\n    _riserva_nc, _riserva_dr = 5, 0   # una sola fila\n    riserva_raw = data.get(\"riserva\", [])\n    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []\n    _riserva_top = _riserva_lst[-1] if _riserva_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _riserva_lst else None,\n        \"x\":          _riserva_x0,\n        \"y\":          _riserva_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _riserva_top is None,\n        \"depth\":      len(_riserva_lst),\n        \"carte\":      len(_riserva_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── basi_crescenti (basi_seme) ──\n    _basi_crescenti_x0 = margin_x + int((145 - BB_X) * _sx)\n    _basi_crescenti_y0 = margin_y + int((29 - BB_Y) * _sy)\n    _basi_crescenti_w, _basi_crescenti_h = int(148 * _sc), int(71 * _sc)\n    _basi_crescenti_dx, _basi_crescenti_dy = max(_basi_crescenti_w // 4, CARD_W + 4), 0\n    _basi_crescenti_nc, _basi_crescenti_dr = 4, 0   # una sola fila\n    basi_crescenti_raw = data.get(\"basi_crescenti\", {})\n    _semi_ord_basi_crescenti = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_crescenti):\n        _p = basi_crescenti_raw.get(_s, []) if isinstance(basi_crescenti_raw, dict) \\\n            else (basi_crescenti_raw[_i] if _i < len(basi_crescenti_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_crescenti_x0 + (_i % _basi_crescenti_nc) * _basi_crescenti_dx,\n            \"y\":          _basi_crescenti_y0 + (_i // _basi_crescenti_nc) * _basi_crescenti_dr + _i * _basi_crescenti_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── basi_decrescenti (griglia) ──\n    _basi_decrescenti_x0 = margin_x + int((145 - BB_X) * _sx)\n    _basi_decrescenti_y0 = margin_y + int((118 - BB_Y) * _sy)\n    _basi_decrescenti_w, _basi_decrescenti_h = int(148 * _sc), int(71 * _sc)\n    _basi_decrescenti_dx, _basi_decrescenti_dy = max(_basi_decrescenti_w // 4, CARD_W + 4), 0\n    _basi_decrescenti_nc, _basi_decrescenti_dr = 4, 0   # una sola fila\n    basi_decrescenti_raw = data.get(\"basi_decrescenti\", [])\n    _basi_decrescenti_lst = basi_decrescenti_raw if isinstance(basi_decrescenti_raw, list) else []\n    for _ci in range(4):\n        _col = _basi_decrescenti_lst[_ci] if _ci < len(_basi_decrescenti_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _basi_decrescenti_x0 + (_ci % _basi_decrescenti_nc) * _basi_decrescenti_dx,\n            \"y\":          _basi_decrescenti_y0 + (_ci // _basi_decrescenti_nc) * _basi_decrescenti_dr + _ci * _basi_decrescenti_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── tableau (colonne) ──\n    _tableau_x0 = margin_x + int((56 - BB_X) * _sx)\n    _tableau_y0 = margin_y + int((207 - BB_Y) * _sy)\n    _tableau_w, _tableau_h = int(207 * _sc), int(142 * _sc)\n    _tableau_dx, _tableau_dy = max(_tableau_w // 4, CARD_W + 4), 0\n    _tableau_nc, _tableau_dr = 4, 0   # una sola fila\n    tableau_raw = data.get(\"tableau\", [])\n    _tableau_lst = tableau_raw if isinstance(tableau_raw, list) else []\n    _tableau_cop = data.get(\"tableau_coperte\", [0] * len(_tableau_lst))\n    _tableau_sot = data.get(\"tableau_scoperte_sotto\", [])   # scoperte posate sotto le coperte\n    for _ci in range(4):\n        _col = _tableau_lst[_ci] if _ci < len(_tableau_lst) else []\n        _nc  = _tableau_cop[_ci] if _ci < len(_tableau_cop) else 0\n        _ns  = _tableau_sot[_ci] if _ci < len(_tableau_sot) else 0\n        _x   = _tableau_x0 + (_ci % _tableau_nc) * _tableau_dx\n        if not _col:\n            nodi.append({\"carta\": None, \"x\": _x, \"y\": _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr, \"visibile\": True,\n                         \"cliccabile\": False, \"vuoto\": True, \"depth\": 0})\n        _y = _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr\n        for _k, _carta in enumerate(_col):\n            _coperta = _ns <= _k < _nc\n            nodi.append({\n                \"carta\":      \"##\" if _coperta else _carta,\n                \"x\":          _x,\n                \"y\":          _y,\n                \"visibile\":   True,\n                \"cliccabile\": True,\n                \"vuoto\":      False,\n                \"depth\":      _k,\n                \"carte\":      len(_col) if _k == len(_col) - 1 else 0,\n            })\n            _y += 8 if _coperta else 40   # il valore della carta resta leggibile\n\n    # ── rimaste (contatore) ──\n    _rimaste_x0 = margin_x + int((17 - BB_X) * _sx)\n    _rimaste_y0 = margin_y + int((314 - BB_Y) * _sy)\n    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)\n    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0\n    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila\n    rimaste_raw = data.get(\"rimaste\", [])\n    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0\n    nodi.append({\n        \"tipo\":       \"contatore\",\n        \"label\":      \"Carte rimaste\",\n        \"valore\":     _rimaste_v,\n        \"x\":          _rimaste_x0,\n        \"y\":          _rimaste_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n    })\n\n    # ── scoperta (pila) ──\n    _scoperta_x0, _scoperta_y0 = margin_x + 11 * col_w, _y_auto\n    _scoperta_w, _scoperta_h = 5 * col_w, CARD_H\n    _scoperta_dx, _scoperta_dy = col_w, 0\n    _scoperta_nc, _scoperta_dr = 5, 0   # una sola fila\n    scoperta_raw = data.get(\"scoperta\", [])\n    _scoperta_lst = scoperta_raw if isinstance(scoperta_raw, list) else []\n    _scoperta_top = _scoperta_lst[-1] if _scoperta_lst else None\n    nodi.append({\n        \"carta\":      _scoperta_top,\n        \"x\":          _scoperta_x0,\n        \"y\":          _scoperta_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _scoperta_top is None,\n        \"depth\":      len(_scoperta_lst),\n        \"carte\":      len(_scoperta_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_s_grand_duchess_wiz"}, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 26, "y": 29}, {"h": 71, "label": "Riserva", "nome": "riserva", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 71, "y": 29}, {"h": 71, "label": "Basi crescenti (A->K)", "nome": "basi_crescenti", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 148, "x": 145, "y": 29}, {"h": 71, "label": "Basi decrescenti (K->A)", "nome": "basi_decrescenti", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 148, "x": 145, "y": 118}, {"h": 142, "label": "Tableau", "nome": "tableau", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 207, "x": 56, "y": 296}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 88, "y": 120}, {"h": 88, "label": "Riserva scoperta", "nome": "scoperta", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 64, "x": 26, "y": 207}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tableau"}, {"carte": 2, "coperte": "tutte", "schema": "n_carte", "zona": "riserva"}, {"carte": 98, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: la riserva.\n- Tallone: 98 carte coperte.\n- Altre zone: riserva di 2 carte; 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila; a tallone finito, anche tutte le carte della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila e se ne mettono 2 coperte nella riserva; finito il tallone, la riserva si scopre.\n- Giri del tallone: finite le mosse, pile e riserva si raccolgono senza mescolare e tornano tallone, 3 volte; dopo l'ultima non si danno più carte alla riserva.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Grand_Duchess_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_crescenti", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_a_base_crescente", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_decrescenti", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_a_base_decrescente", "op": "", "param": "scende,stesso_seme"}, {"a": "base_del_seme(zona)", "a_zona": "basi_crescenti", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_carta(zona)", "da_zona": "scoperta", "effetto": "nessuno", "nome": "riserva_a_base_crescente", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_decrescenti", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "scoperta", "effetto": "nessuno", "nome": "riserva_a_base_decrescente", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_decrescenti", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_a_avvio", "op": "e", "param": "K"}, {"a": "ogni_pila(zona)", "a_zona": "basi_decrescenti", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "ogni_carta(zona)", "da_zona": "scoperta", "effetto": "nessuno", "nome": "riserva_a_avvio", "op": "e", "param": "K"}, {"a": "cima(zona)", "a_zona": "scoperta", "condizione": "tallone_vuoto", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "riserva", "effetto": "obbligatoria", "nome": "scopri_riserva", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": "extra:2>riserva,salvo_ultimo"}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "tallone_vuoto", "condizione2": "nessuna_altra_mossa", "da": "tutta(zona)", "da_zona": "tableau,riserva,scoperta", "effetto": "capovolgi", "nome": "raccogli", "op": "e", "param": "giri:3,inverso"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 3, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Riserva", "nome": "riserva", "tipo": "pila_coperta"}, {"etichetta": "Basi crescenti (A->K)", "nome": "basi_crescenti", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti (K->A)", "n": 4, "nome": "basi_decrescenti", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Tableau", "n": 4, "nome": "tableau", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}, {"etichetta": "Riserva scoperta", "nome": "scoperta", "tipo": "pila"}]}
