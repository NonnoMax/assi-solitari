from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
VALORI_NO_ASSI = [v for v in VALORI52 if v != '1']

GIOCO_INFO = {
    "nome": "S_Devils_Grip_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 96, due mazzi da 52 senza gli Assi.\n"
        "- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 3 righe da 8 posti, una carta ciascuno (24 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 72 carte coperte.\n"
        "- Altre zone: pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni posto e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: per seme, di 3 in 3, sui posti che cominciano con il valore della riga: 2 nella prima, 3 nella seconda, 4 nella terza.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto vuoto va qualsiasi carta del pozzo o del tallone; dalle altre righe solo la carta che apre quella riga.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non sistemate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "nome": "riga_due",
                "tipo": "griglia",
                "etichetta": "Riga del 2 (2-5-8-J)",
                "n": 8
            },
            {
                "nome": "riga_tre",
                "tipo": "griglia",
                "etichetta": "Riga del 3 (3-6-9-Q)",
                "n": 8
            },
            {
                "nome": "riga_quattro",
                "tipo": "griglia",
                "etichetta": "Riga del 4 (4-7-10-K)",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Devils_Grip_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class DevilsGripWiz:
    """Logica di una singola partita a S_Devils_Grip_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(VALORI_NO_ASSI, semi)) * 2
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
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.riga_due: list = [[] for _ in range(8)]  # 8 pile
        self.riga_tre: list = [[] for _ in range(8)]  # 8 pile
        self.riga_quattro: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riga_due: per_pila (1)
        for _i in range(len(self.riga_due)):
            self.riga_due[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riga_tre: per_pila (1)
        for _i in range(len(self.riga_tre)):
            self.riga_tre[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riga_quattro: per_pila (1)
        for _i in range(len(self.riga_quattro)):
            self.riga_quattro[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_devils_grip_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "riga_due": [list(c) for c in getattr(self, "riga_due", [])],
                        "riga_tre": [list(c) for c in getattr(self, "riga_tre", [])],
                        "riga_quattro": [list(c) for c in getattr(self, "riga_quattro", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA base_due_da_tre      ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_due)  SE zona_vuota e valori_elenco  PAR 2  EFF nessuno
    # MOSSA base_due_da_quattro  ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_due)  SE zona_vuota e valori_elenco  PAR 2  EFF nessuno
    # MOSSA base_tre_da_due      ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_tre)  SE zona_vuota e valori_elenco  PAR 3  EFF nessuno
    # MOSSA base_tre_da_quattro  ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_tre)  SE zona_vuota e valori_elenco  PAR 3  EFF nessuno
    # MOSSA base_quattro_da_due  ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_quattro)  SE zona_vuota e valori_elenco  PAR 4  EFF nessuno
    # MOSSA base_quattro_da_tre  ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_quattro)  SE zona_vuota e valori_elenco  PAR 4  EFF nessuno
    # MOSSA costruisci_due_da_due ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_due)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA costruisci_due_da_tre ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_due)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA costruisci_due_da_quattro ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_due)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA costruisci_tre_da_due ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_tre)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA costruisci_tre_da_tre ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_tre)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA costruisci_tre_da_quattro ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_tre)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA costruisci_quattro_da_due ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_quattro)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA costruisci_quattro_da_tre ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_quattro)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA costruisci_quattro_da_quattro ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_quattro)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA pozzo_su_due         pozzo(pozzo) -> ogni_pila(zona)(riga_due)  SE costruzione o zona_vuota  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA pozzo_su_tre         pozzo(pozzo) -> ogni_pila(zona)(riga_tre)  SE costruzione o zona_vuota  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA pozzo_su_quattro     pozzo(pozzo) -> ogni_pila(zona)(riga_quattro)  SE costruzione o zona_vuota  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA riempi_due           cima(zona)(tallone) -> ogni_pila(zona)(riga_due)  SE zona_vuota  EFF nessuno
    # MOSSA riempi_tre           cima(zona)(tallone) -> ogni_pila(zona)(riga_tre)  SE zona_vuota  EFF nessuno
    # MOSSA riempi_quattro       cima(zona)(tallone) -> ogni_pila(zona)(riga_quattro)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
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

    def _mosse_base_due_da_tre(self, stato) -> list:
        """Mosse legali: base_due_da_tre - ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_due) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('2',)):
                    mosse.append(('base_due_da_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_base_due_da_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_due[_i_a].extend(_carte)
        return stato

    def _mosse_base_due_da_quattro(self, stato) -> list:
        """Mosse legali: base_due_da_quattro - ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_due) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('2',)):
                    mosse.append(('base_due_da_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_base_due_da_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_due[_i_a].extend(_carte)
        return stato

    def _mosse_base_tre_da_due(self, stato) -> list:
        """Mosse legali: base_tre_da_due - ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_tre) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('3',)):
                    mosse.append(('base_tre_da_due', _i_da, _k, _i_a))
        return mosse

    def _applica_base_tre_da_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_tre[_i_a].extend(_carte)
        return stato

    def _mosse_base_tre_da_quattro(self, stato) -> list:
        """Mosse legali: base_tre_da_quattro - ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_tre) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('3',)):
                    mosse.append(('base_tre_da_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_base_tre_da_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_tre[_i_a].extend(_carte)
        return stato

    def _mosse_base_quattro_da_due(self, stato) -> list:
        """Mosse legali: base_quattro_da_due - ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_quattro) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('4',)):
                    mosse.append(('base_quattro_da_due', _i_da, _k, _i_a))
        return mosse

    def _applica_base_quattro_da_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_base_quattro_da_tre(self, stato) -> list:
        """Mosse legali: base_quattro_da_tre - ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_quattro) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('4',)):
                    mosse.append(('base_quattro_da_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_base_quattro_da_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_due_da_due(self, stato) -> list:
        """Mosse legali: costruisci_due_da_due - ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_due))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('costruisci_due_da_due', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_due_da_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_due[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_due_da_tre(self, stato) -> list:
        """Mosse legali: costruisci_due_da_tre - ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('costruisci_due_da_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_due_da_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_due[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_due_da_quattro(self, stato) -> list:
        """Mosse legali: costruisci_due_da_quattro - ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('costruisci_due_da_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_due_da_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_due[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_tre_da_due(self, stato) -> list:
        """Mosse legali: costruisci_tre_da_due - ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_tre) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('costruisci_tre_da_due', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_tre_da_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_tre[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_tre_da_tre(self, stato) -> list:
        """Mosse legali: costruisci_tre_da_tre - ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_tre) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_tre))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('costruisci_tre_da_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_tre_da_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_tre[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_tre_da_quattro(self, stato) -> list:
        """Mosse legali: costruisci_tre_da_quattro - ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_tre) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('costruisci_tre_da_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_tre_da_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_tre[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_quattro_da_due(self, stato) -> list:
        """Mosse legali: costruisci_quattro_da_due - ogni_pila(zona)(riga_due) -> ogni_pila(zona)(riga_quattro) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('costruisci_quattro_da_due', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_quattro_da_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_quattro_da_tre(self, stato) -> list:
        """Mosse legali: costruisci_quattro_da_tre - ogni_pila(zona)(riga_tre) -> ogni_pila(zona)(riga_quattro) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('costruisci_quattro_da_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_quattro_da_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_costruisci_quattro_da_quattro(self, stato) -> list:
        """Mosse legali: costruisci_quattro_da_quattro - ogni_pila(zona)(riga_quattro) -> ogni_pila(zona)(riga_quattro) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_quattro))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('costruisci_quattro_da_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_costruisci_quattro_da_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su_due(self, stato) -> list:
        """Mosse legali: pozzo_su_due - pozzo(pozzo) -> ogni_pila(zona)(riga_due) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2') or (_a_carta is None):
                    mosse.append(('pozzo_su_due', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_due[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su_tre(self, stato) -> list:
        """Mosse legali: pozzo_su_tre - pozzo(pozzo) -> ogni_pila(zona)(riga_tre) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3') or (_a_carta is None):
                    mosse.append(('pozzo_su_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_tre[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su_quattro(self, stato) -> list:
        """Mosse legali: pozzo_su_quattro - pozzo(pozzo) -> ogni_pila(zona)(riga_quattro) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4') or (_a_carta is None):
                    mosse.append(('pozzo_su_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_due(self, stato) -> list:
        """Mosse legali: riempi_due - cima(zona)(tallone) -> ogni_pila(zona)(riga_due) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_due', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_due[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_tre(self, stato) -> list:
        """Mosse legali: riempi_tre - cima(zona)(tallone) -> ogni_pila(zona)(riga_tre) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_tre[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_quattro(self, stato) -> list:
        """Mosse legali: riempi_quattro - cima(zona)(tallone) -> ogni_pila(zona)(riga_quattro) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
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
            self._giri_pesca += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_base_due_da_tre(stato)
        mosse += self._mosse_base_due_da_quattro(stato)
        mosse += self._mosse_base_tre_da_due(stato)
        mosse += self._mosse_base_tre_da_quattro(stato)
        mosse += self._mosse_base_quattro_da_due(stato)
        mosse += self._mosse_base_quattro_da_tre(stato)
        mosse += self._mosse_costruisci_due_da_due(stato)
        mosse += self._mosse_costruisci_due_da_tre(stato)
        mosse += self._mosse_costruisci_due_da_quattro(stato)
        mosse += self._mosse_costruisci_tre_da_due(stato)
        mosse += self._mosse_costruisci_tre_da_tre(stato)
        mosse += self._mosse_costruisci_tre_da_quattro(stato)
        mosse += self._mosse_costruisci_quattro_da_due(stato)
        mosse += self._mosse_costruisci_quattro_da_tre(stato)
        mosse += self._mosse_costruisci_quattro_da_quattro(stato)
        mosse += self._mosse_pozzo_su_due(stato)
        mosse += self._mosse_pozzo_su_tre(stato)
        mosse += self._mosse_pozzo_su_quattro(stato)
        mosse += self._mosse_riempi_due(stato)
        mosse += self._mosse_riempi_tre(stato)
        mosse += self._mosse_riempi_quattro(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'base_due_da_tre':
            stato = self._applica_base_due_da_tre(stato, mossa)
        elif tipo == 'base_due_da_quattro':
            stato = self._applica_base_due_da_quattro(stato, mossa)
        elif tipo == 'base_tre_da_due':
            stato = self._applica_base_tre_da_due(stato, mossa)
        elif tipo == 'base_tre_da_quattro':
            stato = self._applica_base_tre_da_quattro(stato, mossa)
        elif tipo == 'base_quattro_da_due':
            stato = self._applica_base_quattro_da_due(stato, mossa)
        elif tipo == 'base_quattro_da_tre':
            stato = self._applica_base_quattro_da_tre(stato, mossa)
        elif tipo == 'costruisci_due_da_due':
            stato = self._applica_costruisci_due_da_due(stato, mossa)
        elif tipo == 'costruisci_due_da_tre':
            stato = self._applica_costruisci_due_da_tre(stato, mossa)
        elif tipo == 'costruisci_due_da_quattro':
            stato = self._applica_costruisci_due_da_quattro(stato, mossa)
        elif tipo == 'costruisci_tre_da_due':
            stato = self._applica_costruisci_tre_da_due(stato, mossa)
        elif tipo == 'costruisci_tre_da_tre':
            stato = self._applica_costruisci_tre_da_tre(stato, mossa)
        elif tipo == 'costruisci_tre_da_quattro':
            stato = self._applica_costruisci_tre_da_quattro(stato, mossa)
        elif tipo == 'costruisci_quattro_da_due':
            stato = self._applica_costruisci_quattro_da_due(stato, mossa)
        elif tipo == 'costruisci_quattro_da_tre':
            stato = self._applica_costruisci_quattro_da_tre(stato, mossa)
        elif tipo == 'costruisci_quattro_da_quattro':
            stato = self._applica_costruisci_quattro_da_quattro(stato, mossa)
        elif tipo == 'pozzo_su_due':
            stato = self._applica_pozzo_su_due(stato, mossa)
        elif tipo == 'pozzo_su_tre':
            stato = self._applica_pozzo_su_tre(stato, mossa)
        elif tipo == 'pozzo_su_quattro':
            stato = self._applica_pozzo_su_quattro(stato, mossa)
        elif tipo == 'riempi_due':
            stato = self._applica_riempi_due(stato, mossa)
        elif tipo == 'riempi_tre':
            stato = self._applica_riempi_tre(stato, mossa)
        elif tipo == 'riempi_quattro':
            stato = self._applica_riempi_quattro(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'riga_due': [list(_p) for _p in self.riga_due],
            'riga_tre': [list(_p) for _p in self.riga_tre],
            'riga_quattro': [list(_p) for _p in self.riga_quattro],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.riga_due = [list(_p) for _p in salvato['riga_due']]
        self.riga_tre = [list(_p) for _p in salvato['riga_tre']]
        self.riga_quattro = [list(_p) for _p in salvato['riga_quattro']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.riga_due)), tuple(map(tuple, self.riga_tre)), tuple(map(tuple, self.riga_quattro)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: fuori_base(riga_due:2,riga_tre:3,riga_quattro:4)."""
        return len(self._mazzo_orig) - sum(len(_p) for _p in self.riga_due if _p and _p[0][0] == '2') - sum(len(_p) for _p in self.riga_tre if _p and _p[0][0] == '3') - sum(len(_p) for _p in self.riga_quattro if _p and _p[0][0] == '4')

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
        for p, c in ((p, 0) for p in self.riga_due):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
                    n += 1
        for p, c in ((p, 0) for p in self.riga_tre):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
                    n += 1
        for p, c in ((p, 0) for p in self.riga_quattro):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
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
        m = list(itertools.product(VALORI_NO_ASSI, SEMI)) * 2
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=DevilsGripWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Devils_Grip_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 352
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.78)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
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
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((104 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(78 * _sc)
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

    # ── riga_due (griglia) ──
    _riga_due_x0 = margin_x + int((53 - BB_X) * _sx)
    _riga_due_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riga_due_w, _riga_due_h = int(254 * _sc), int(110 * _sc)
    _riga_due_dx, _riga_due_dy = max(_riga_due_w // 8, CARD_W + 4), 0
    _riga_due_nc, _riga_due_dr = 8, 0   # una sola fila
    riga_due_raw = data.get("riga_due", [])
    _riga_due_lst = riga_due_raw if isinstance(riga_due_raw, list) else []
    for _ci in range(8):
        _col = _riga_due_lst[_ci] if _ci < len(_riga_due_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riga_due_x0 + (_ci % _riga_due_nc) * _riga_due_dx,
            "y":          _riga_due_y0 + (_ci // _riga_due_nc) * _riga_due_dr + _ci * _riga_due_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── riga_tre (griglia) ──
    _riga_tre_x0 = margin_x + int((53 - BB_X) * _sx)
    _riga_tre_y0 = margin_y + int((133 - BB_Y) * _sy)
    _riga_tre_w, _riga_tre_h = int(254 * _sc), int(110 * _sc)
    _riga_tre_dx, _riga_tre_dy = max(_riga_tre_w // 8, CARD_W + 4), 0
    _riga_tre_nc, _riga_tre_dr = 8, 0   # una sola fila
    riga_tre_raw = data.get("riga_tre", [])
    _riga_tre_lst = riga_tre_raw if isinstance(riga_tre_raw, list) else []
    for _ci in range(8):
        _col = _riga_tre_lst[_ci] if _ci < len(_riga_tre_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riga_tre_x0 + (_ci % _riga_tre_nc) * _riga_tre_dx,
            "y":          _riga_tre_y0 + (_ci // _riga_tre_nc) * _riga_tre_dr + _ci * _riga_tre_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── riga_quattro (griglia) ──
    _riga_quattro_x0 = margin_x + int((53 - BB_X) * _sx)
    _riga_quattro_y0 = margin_y + int((254 - BB_Y) * _sy)
    _riga_quattro_w, _riga_quattro_h = int(254 * _sc), int(110 * _sc)
    _riga_quattro_dx, _riga_quattro_dy = max(_riga_quattro_w // 8, CARD_W + 4), 0
    _riga_quattro_nc, _riga_quattro_dr = 8, 0   # una sola fila
    riga_quattro_raw = data.get("riga_quattro", [])
    _riga_quattro_lst = riga_quattro_raw if isinstance(riga_quattro_raw, list) else []
    for _ci in range(8):
        _col = _riga_quattro_lst[_ci] if _ci < len(_riga_quattro_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riga_quattro_x0 + (_ci % _riga_quattro_nc) * _riga_quattro_dx,
            "y":          _riga_quattro_y0 + (_ci // _riga_quattro_nc) * _riga_quattro_dr + _ci * _riga_quattro_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice solo che si usano due mazzi senza Assi, una griglia 3×8 e una costruzione che sale di tre ranghi, con un gioco simile a Calculation. Il resto segue la versione classica del Devil's Grip.", "Le righe sono assegnate così: 2-5-8-J in alto, 3-6-9-Q al centro, 4-7-10-K in basso.", "La costruzione è per seme (versione classica; la pagina non parla di semi).", "La griglia si riempie all'inizio con 24 carte scoperte e le altre 72 formano il tallone.", "Si muove solo la carta in cima a una pila, non pile intere.", "Un posto vuoto accetta qualsiasi carta dal pozzo o dal tallone; da un'altra riga vi si sposta solo la carta base della riga di arrivo.", "Il tallone si gira una carta alla volta nel pozzo e si usa una volta sola (la pagina non parla di ridistribuzioni)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 96, due mazzi da 52 senza gli Assi.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 3 righe da 8 posti, una carta ciascuno (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni posto e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: per seme, di 3 in 3, sui posti che cominciano con il valore della riga: 2 nella prima, 3 nella seconda, 4 nella terza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va qualsiasi carta del pozzo o del tallone; dalle altre righe solo la carta che apre quella riga.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 96, due mazzi da 52 senza gli Assi.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 3 righe da 8 posti, una carta ciascuno (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni posto e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: per seme, di 3 in 3, sui posti che cominciano con il valore della riga: 2 nella prima, 3 nella seconda, 4 nella terza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va qualsiasi carta del pozzo o del tallone; dalle altre righe solo la carta che apre quella riga.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Calculation_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Devil's Grip", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si muove solo la carta in cima a una pila, non pile intere.", "modifiche": [["m", "costruisci_due_da_due", {"da": "sequenza(zona)"}], ["m", "costruisci_tre_da_tre", {"da": "sequenza(zona)"}], ["m", "costruisci_quattro_da_quattro", {"da": "sequenza(zona)"}]], "frasi": [["Si muove solo la carta in cima a una pila, non pile intere.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Il tallone si gira una carta alla volta nel pozzo e si usa una volta sola (la pagina non parla di ridistribuzioni).", "modifiche": [["m", "pesca", {"effetto": "ricicla_tallone"}]], "frasi": [["Il tallone si gira una carta alla volta nel pozzo e si usa una volta sola (la pagina non parla di ridistribuzioni).", "Risposta «No»: il pozzo si ribalta una volta."]]}], "note": ["La pagina dice solo che si usano due mazzi senza Assi, una griglia 3×8 e una costruzione che sale di tre ranghi, con un gioco simile a Calculation. Il resto segue la versione classica del Devil's Grip.", "Le righe sono assegnate così: 2-5-8-J in alto, 3-6-9-Q al centro, 4-7-10-K in basso."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 104}, {"h": 110, "label": "Riga del 2 (2-5-8-J)", "nome": "riga_due", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 12}, {"h": 110, "label": "Riga del 3 (3-6-9-Q)", "nome": "riga_tre", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 133}, {"h": 110, "label": "Riga del 4 (4-7-10-K)", "nome": "riga_quattro", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 254}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riga_due"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riga_tre"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riga_quattro"}, {"carte": 72, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 96, due mazzi da 52 senza gli Assi.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 3 righe da 8 posti, una carta ciascuno (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni posto e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: per seme, di 3 in 3, sui posti che cominciano con il valore della riga: 2 nella prima, 3 nella seconda, 4 nella terza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va qualsiasi carta del pozzo o del tallone; dalle altre righe solo la carta che apre quella riga.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": true, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Devils_Grip_wiz", "risultato": "fuori_base(riga_due:2,riga_tre:3,riga_quattro:4)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "riga_due", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "riga_tre", "effetto": "nessuno", "nome": "base_due_da_tre", "op": "e", "param": "2"}, {"a": "ogni_pila(zona)", "a_zona": "riga_due", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "riga_quattro", "effetto": "nessuno", "nome": "base_due_da_quattro", "op": "e", "param": "2"}, {"a": "ogni_pila(zona)", "a_zona": "riga_tre", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "riga_due", "effetto": "nessuno", "nome": "base_tre_da_due", "op": "e", "param": "3"}, {"a": "ogni_pila(zona)", "a_zona": "riga_tre", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "riga_quattro", "effetto": "nessuno", "nome": "base_tre_da_quattro", "op": "e", "param": "3"}, {"a": "ogni_pila(zona)", "a_zona": "riga_quattro", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "riga_due", "effetto": "nessuno", "nome": "base_quattro_da_due", "op": "e", "param": "4"}, {"a": "ogni_pila(zona)", "a_zona": "riga_quattro", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "riga_tre", "effetto": "nessuno", "nome": "base_quattro_da_tre", "op": "e", "param": "4"}, {"a": "ogni_pila(zona)", "a_zona": "riga_due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_due", "effetto": "nessuno", "nome": "costruisci_due_da_due", "op": "", "param": "sale,stesso_seme,passo:3,base:2"}, {"a": "ogni_pila(zona)", "a_zona": "riga_due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_tre", "effetto": "nessuno", "nome": "costruisci_due_da_tre", "op": "", "param": "sale,stesso_seme,passo:3,base:2"}, {"a": "ogni_pila(zona)", "a_zona": "riga_due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_quattro", "effetto": "nessuno", "nome": "costruisci_due_da_quattro", "op": "", "param": "sale,stesso_seme,passo:3,base:2"}, {"a": "ogni_pila(zona)", "a_zona": "riga_tre", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_due", "effetto": "nessuno", "nome": "costruisci_tre_da_due", "op": "", "param": "sale,stesso_seme,passo:3,base:3"}, {"a": "ogni_pila(zona)", "a_zona": "riga_tre", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_tre", "effetto": "nessuno", "nome": "costruisci_tre_da_tre", "op": "", "param": "sale,stesso_seme,passo:3,base:3"}, {"a": "ogni_pila(zona)", "a_zona": "riga_tre", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_quattro", "effetto": "nessuno", "nome": "costruisci_tre_da_quattro", "op": "", "param": "sale,stesso_seme,passo:3,base:3"}, {"a": "ogni_pila(zona)", "a_zona": "riga_quattro", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_due", "effetto": "nessuno", "nome": "costruisci_quattro_da_due", "op": "", "param": "sale,stesso_seme,passo:3,base:4"}, {"a": "ogni_pila(zona)", "a_zona": "riga_quattro", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_tre", "effetto": "nessuno", "nome": "costruisci_quattro_da_tre", "op": "", "param": "sale,stesso_seme,passo:3,base:4"}, {"a": "ogni_pila(zona)", "a_zona": "riga_quattro", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga_quattro", "effetto": "nessuno", "nome": "costruisci_quattro_da_quattro", "op": "", "param": "sale,stesso_seme,passo:3,base:4"}, {"a": "ogni_pila(zona)", "a_zona": "riga_due", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_due", "op": "o", "param": "sale,stesso_seme,passo:3,base:2"}, {"a": "ogni_pila(zona)", "a_zona": "riga_tre", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_tre", "op": "o", "param": "sale,stesso_seme,passo:3,base:3"}, {"a": "ogni_pila(zona)", "a_zona": "riga_quattro", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_quattro", "op": "o", "param": "sale,stesso_seme,passo:3,base:4"}, {"a": "ogni_pila(zona)", "a_zona": "riga_due", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_due", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riga_tre", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_tre", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riga_quattro", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_quattro", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Riga del 2 (2-5-8-J)", "n": 8, "nome": "riga_due", "tipo": "griglia"}, {"etichetta": "Riga del 3 (3-6-9-Q)", "n": 8, "nome": "riga_tre", "tipo": "griglia"}, {"etichetta": "Riga del 4 (4-7-10-K)", "n": 8, "nome": "riga_quattro", "tipo": "griglia"}]}
