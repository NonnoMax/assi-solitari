from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Granada_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Ridistribuzioni (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 pile di riserva da 4 carte (32 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 64 carte coperte.\n"
        "- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re; 4 celle, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila di riserva e l'ultima di ogni cella.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle celle per seme, in salita o in discesa, con Asso e Re vicini.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una cella vuota va qualsiasi carta della riserva; le pile di riserva non si riempiono.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni cella, anche se è vuota.\n"
        "- Giri del tallone: tre: finito il tallone, le celle si raccolgono e si capovolgono senza mescolare, due volte.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; sulle pile di riserva non si costruisce.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "etichetta": "Tallone"
            },
            {
                "nome": "basi_su",
                "tipo": "griglia",
                "etichetta": "Basi in salita",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "basi_giu",
                "tipo": "griglia",
                "etichetta": "Basi in discesa",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "riserva",
                "tipo": "colonne",
                "etichetta": "Riserva",
                "n": 8
            },
            {
                "nome": "celle",
                "tipo": "griglia",
                "etichetta": "Celle",
                "n": 4
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Granada_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class GranadaWiz:
    """Logica di una singola partita a S_Granada_wiz."""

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
        self.basi_su: list = [[] for _ in range(4)]  # 4 pile
        self.basi_giu: list = [[] for _ in range(4)]  # 4 pile
        self.riserva: list = [[] for _ in range(8)]  # 8 pile
        self.celle: list = [[] for _ in range(4)]  # 4 pile
        self._giri_raccogli = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_su: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('1', 'c', False), ('1', 'q', False), ('1', 'f', False), ('1', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_su[_i % len(self.basi_su)].append(_c)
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
        # riserva: per_pila (4)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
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
                    "type": "s_granada_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_su": [list(c) for c in getattr(self, "basi_su", [])],
                        "basi_giu": [list(c) for c in getattr(self, "basi_giu", [])],
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "celle": [list(c) for c in getattr(self, "celle", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_basi_su      ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_seme  EFF nessuno
    # MOSSA riserva_basi_giu     ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA celle_basi_su        ogni_pila(zona)(celle) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_seme  EFF nessuno
    # MOSSA celle_basi_giu       ogni_pila(zona)(celle) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA riserva_celle        ogni_pila(zona)(riserva) -> ogni_pila(zona)(celle)  SE costruzione o zona_vuota  PAR su_o_giu,stesso_seme,giro  EFF nessuno
    # MOSSA celle_celle          ogni_pila(zona)(celle) -> ogni_pila(zona)(celle)  SE costruzione  PAR su_o_giu,stesso_seme,giro  EFF nessuno
    # MOSSA distribuisci_celle   tallone(tallone) -> ogni_pila(zona)(celle)  SE sempre  EFF nessuno
    # MOSSA raccogli             tutta(zona)(celle) -> cima(zona)(tallone)  SE sempre  PAR giri:2  EFF capovolgi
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

    def _mosse_riserva_basi_su(self, stato) -> list:
        """Mosse legali: riserva_basi_su - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('riserva_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_basi_giu(self, stato) -> list:
        """Mosse legali: riserva_basi_giu - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('riserva_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_celle_basi_su(self, stato) -> list:
        """Mosse legali: celle_basi_su - ogni_pila(zona)(celle) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('celle_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_celle_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_celle_basi_giu(self, stato) -> list:
        """Mosse legali: celle_basi_giu - ogni_pila(zona)(celle) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('celle_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_celle_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_celle(self, stato) -> list:
        """Mosse legali: riserva_celle - ogni_pila(zona)(riserva) -> ogni_pila(zona)(celle) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) or (_a_carta is None):
                    mosse.append(('riserva_celle', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_celle(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle[_i_a].extend(_carte)
        return stato

    def _mosse_celle_celle(self, stato) -> list:
        """Mosse legali: celle_celle - ogni_pila(zona)(celle) -> ogni_pila(zona)(celle) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1):
                    mosse.append(('celle_celle', _i_da, _k, _i_a))
        return mosse

    def _applica_celle_celle(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci_celle(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di celle."""
        if self.tallone:
            return [('distribuisci_celle', 'distribuisci', min(len(self.tallone), len(self.celle)), None)]
        return []

    def _applica_distribuisci_celle(self, stato, mossa):
        for _i in range(mossa[2]):
            self.celle[_i].append(self.tallone.pop())
        return stato

    def _mosse_raccogli(self, stato) -> list:
        """Mosse legali: raccogli - tutte le carte di celle -> cima(zona)(tallone)"""
        _carte = [_c for _p in self.celle for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if (True) and self._giri_raccogli < self.N_ROUND:
                mosse.append(('raccogli', None, len(_carte), _i_a))
        return mosse

    def _applica_raccogli(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.celle:
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        self._giri_raccogli += 1
        return stato

    def _ammesse_raccogli(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_riserva_basi_su(stato)
        mosse += self._mosse_riserva_basi_giu(stato)
        mosse += self._mosse_celle_basi_su(stato)
        mosse += self._mosse_celle_basi_giu(stato)
        mosse += self._mosse_riserva_celle(stato)
        mosse += self._mosse_celle_celle(stato)
        mosse += self._mosse_distribuisci_celle(stato)
        mosse += self._ammesse_raccogli(self._mosse_raccogli(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_basi_su':
            stato = self._applica_riserva_basi_su(stato, mossa)
        elif tipo == 'riserva_basi_giu':
            stato = self._applica_riserva_basi_giu(stato, mossa)
        elif tipo == 'celle_basi_su':
            stato = self._applica_celle_basi_su(stato, mossa)
        elif tipo == 'celle_basi_giu':
            stato = self._applica_celle_basi_giu(stato, mossa)
        elif tipo == 'riserva_celle':
            stato = self._applica_riserva_celle(stato, mossa)
        elif tipo == 'celle_celle':
            stato = self._applica_celle_celle(stato, mossa)
        elif tipo == 'distribuisci_celle':
            stato = self._applica_distribuisci_celle(stato, mossa)
        elif tipo == 'raccogli':
            stato = self._applica_raccogli(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_su': [list(_p) for _p in self.basi_su],
            'basi_giu': [list(_p) for _p in self.basi_giu],
            'riserva': [list(_p) for _p in self.riserva],
            'celle': [list(_p) for _p in self.celle],
            '_giri_raccogli': self._giri_raccogli,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_su = [list(_p) for _p in salvato['basi_su']]
        self.basi_giu = [list(_p) for _p in salvato['basi_giu']]
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.celle = [list(_p) for _p in salvato['celle']]
        self._giri_raccogli = salvato['_giri_raccogli']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.basi_su)), tuple(map(tuple, self.basi_giu)), tuple(map(tuple, self.riserva)), tuple(map(tuple, self.celle)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su) + sum(len(p) for p in self.basi_giu))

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
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.celle):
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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=GranadaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Granada_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 26, 29, 266, 321
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - (CARD_H + 24) * 1) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.67)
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

    # ── basi_su (griglia) ──
    _basi_su_x0, _basi_su_y0 = margin_x + 1 * col_w, _y_auto
    _basi_su_w, _basi_su_h = 4 * col_w, CARD_H
    _basi_su_dx, _basi_su_dy = col_w, 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", [])
    _basi_su_lst = basi_su_raw if isinstance(basi_su_raw, list) else []
    for _ci in range(4):
        _col = _basi_su_lst[_ci] if _ci < len(_basi_su_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_su_x0 + (_ci % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_ci // _basi_su_nc) * _basi_su_dr + _ci * _basi_su_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_giu (griglia) ──
    _basi_giu_x0, _basi_giu_y0 = margin_x + 5 * col_w, _y_auto
    _basi_giu_w, _basi_giu_h = 4 * col_w, CARD_H
    _basi_giu_dx, _basi_giu_dy = col_w, 0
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

    # ── riserva (colonne) ──
    _riserva_x0 = margin_x + int((26 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((136 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(266 * _sc), int(124 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 8, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 8, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    _riserva_sot = data.get("riserva_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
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

    # ── celle (griglia) ──
    _celle_x0 = margin_x + int((86 - BB_X) * _sx)
    _celle_y0 = margin_y + int((279 - BB_Y) * _sy)
    _celle_w, _celle_h = int(148 * _sc), int(71 * _sc)
    _celle_dx, _celle_dy = max(_celle_w // 4, CARD_W + 4), 0
    _celle_nc, _celle_dr = 4, 0   # una sola fila
    celle_raw = data.get("celle", [])
    _celle_lst = celle_raw if isinstance(celle_raw, list) else []
    for _ci in range(4):
        _col = _celle_lst[_ci] if _ci < len(_celle_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _celle_x0 + (_ci % _celle_nc) * _celle_dx,
            "y":          _celle_y0 + (_ci // _celle_nc) * _celle_dr + _ci * _celle_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La carta in cima a una cella può andare sulle basi e su un'altra cella.", "La ridistribuzione raccoglie le celle e le capovolge nel tallone, senza mescolare, a tallone finito: la fonte indica due ridistribuzioni ma non come si raccolgono le carte."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re; 4 celle, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e l'ultima di ogni cella.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle celle per seme, in salita o in discesa, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota va qualsiasi carta della riserva; le pile di riserva non si riempiono.\n- Uso del tallone: si dà una carta scoperta a ogni cella, anche se è vuota.\n- Giri del tallone: tre: finito il tallone, le celle si raccolgono e si capovolgono senza mescolare, due volte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; sulle pile di riserva non si costruisce.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re; 4 celle, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e l'ultima di ogni cella.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle celle per seme, in salita o in discesa, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota va qualsiasi carta della riserva; le pile di riserva non si riempiono.\n- Uso del tallone: si dà una carta scoperta a ogni cella, anche se è vuota.\n- Giri del tallone: tre: finito il tallone, le celle si raccolgono e si capovolgono senza mescolare, due volte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; sulle pile di riserva non si costruisce.\n- Regole non applicate: non applicabile.", "fonte": "https://www.goodsol.com/games/granada.html", "regole_non_esprimibili": [], "titolo": "Granada", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La carta in cima a una cella può andare sulle basi e su un'altra cella.", "modifiche": [["-m", "celle_celle"]], "frasi": [["La carta in cima a una cella può andare sulle basi e su un'altra cella.", "Risposta «No»: la carta di una cella non si sposta su un'altra cella."]]}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 26, "y": 29}, {"h": 124, "label": "Riserva", "nome": "riserva", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 266, "x": 26, "y": 136}, {"h": 71, "label": "Celle", "nome": "celle", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 148, "x": 86, "y": 279}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "1:c,1:q,1:f,1:p", "schema": "scelte", "zona": "basi_su"}, {"carte": 1, "coperte": "nessuna", "scelte": "K:c,K:q,K:f,K:p", "schema": "scelte", "zona": "basi_giu"}, {"carte": 4, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 64, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 64 carte coperte.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re; 4 celle, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e l'ultima di ogni cella.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle celle per seme, in salita o in discesa, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota va qualsiasi carta della riserva; le pile di riserva non si riempiono.\n- Uso del tallone: si dà una carta scoperta a ogni cella, anche se è vuota.\n- Giri del tallone: tre: finito il tallone, le celle si raccolgono e si capovolgono senza mescolare, due volte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; sulle pile di riserva non si costruisce.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Granada_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_basi_su", "op": "", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_basi_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "celle_basi_su", "op": "", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "celle_basi_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_celle", "op": "o", "param": "su_o_giu,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "celle_celle", "op": "", "param": "su_o_giu,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci_celle", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "celle", "effetto": "capovolgi", "nome": "raccogli", "op": "", "param": "giri:2 | vuote:tallone"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi in salita", "n": 4, "nome": "basi_su", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi in discesa", "n": 4, "nome": "basi_giu", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Riserva", "n": 8, "nome": "riserva", "tipo": "colonne"}, {"etichetta": "Celle", "n": 4, "nome": "celle", "tipo": "griglia"}]}
