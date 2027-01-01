from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Royal_Rendezvous_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re, di 1 in 1 o di 2 in 2 secondo la base.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 posti di riserva con una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 76 carte coperte.\n"
        "- Altre zone: 12 basi, con gli 8 Assi e un 2 per seme; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della riserva e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: tre per seme: una dall'Asso al Re di 1 in 1, una dall'Asso al Re di 2 in 2, una dal 2 alla Donna di 2 in 2; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto vuoto va la cima del pozzo o, se il pozzo è vuoto, una carta del tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: riempire un posto vuoto non è obbligatorio.\n"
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
                "nome": "assi_alti",
                "tipo": "griglia",
                "etichetta": "Assi alti",
                "n": 4,
                "disposizione": "celle:1,0;2,0;3,0;4,0",
                "sistemate": True
            },
            {
                "nome": "assi_bassi",
                "tipo": "griglia",
                "etichetta": "Assi bassi",
                "n": 4,
                "disposizione": "celle:1,1;2,1;3,1;4,1",
                "sistemate": True
            },
            {
                "nome": "due",
                "tipo": "griglia",
                "etichetta": "Due",
                "n": 4,
                "disposizione": "celle:0,0;0,1;5,0;5,1",
                "sistemate": True
            },
            {
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Riserva",
                "n": 16
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Royal_Rendezvous_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class RoyalRendezvousWiz:
    """Logica di una singola partita a S_Royal_Rendezvous_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.assi_alti: list = [[] for _ in range(4)]  # 4 pile
        self.assi_bassi: list = [[] for _ in range(4)]  # 4 pile
        self.due: list = [[] for _ in range(4)]  # 4 pile
        self.riserva: list = [[] for _ in range(16)]  # 16 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # assi_alti: scelte (1)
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
            self.assi_alti[_i % len(self.assi_alti)].append(_c)
        # assi_bassi: scelte (1)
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
            self.assi_bassi[_i % len(self.assi_bassi)].append(_c)
        # due: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('2', 'c', False), ('2', 'q', False), ('2', 'f', False), ('2', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.due[_i % len(self.due)].append(_c)
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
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
                    "type": "s_royal_rendezvous_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "assi_alti": [list(c) for c in getattr(self, "assi_alti", [])],
                        "assi_bassi": [list(c) for c in getattr(self, "assi_bassi", [])],
                        "due": [list(c) for c in getattr(self, "due", [])],
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_assi_alti    ogni_pila(zona)(riserva) -> ogni_pila(zona)(assi_alti)  SE costruzione  PAR sale,stesso_seme,fino:K  EFF nessuno
    # MOSSA riserva_assi_bassi   ogni_pila(zona)(riserva) -> ogni_pila(zona)(assi_bassi)  SE costruzione  PAR sale,stesso_seme,passo:2,fino:K  EFF nessuno
    # MOSSA riserva_due          ogni_pila(zona)(riserva) -> ogni_pila(zona)(due)  SE costruzione  PAR sale,stesso_seme,passo:2,fino:Q  EFF nessuno
    # MOSSA pozzo_assi_alti      pozzo(pozzo) -> ogni_pila(zona)(assi_alti)  SE costruzione  PAR sale,stesso_seme,fino:K  EFF nessuno
    # MOSSA pozzo_assi_bassi     pozzo(pozzo) -> ogni_pila(zona)(assi_bassi)  SE costruzione  PAR sale,stesso_seme,passo:2,fino:K  EFF nessuno
    # MOSSA pozzo_due            pozzo(pozzo) -> ogni_pila(zona)(due)  SE costruzione  PAR sale,stesso_seme,passo:2,fino:Q  EFF nessuno
    # MOSSA pozzo_riserva        pozzo(pozzo) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF nessuno
    # MOSSA tallone_riserva      cima(zona)(tallone) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF nessuno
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

    def _mosse_riserva_assi_alti(self, stato) -> list:
        """Mosse legali: riserva_assi_alti - ogni_pila(zona)(riserva) -> ogni_pila(zona)(assi_alti) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.assi_alti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'K':
                    mosse.append(('riserva_assi_alti', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_assi_alti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi_alti[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_assi_bassi(self, stato) -> list:
        """Mosse legali: riserva_assi_bassi - ogni_pila(zona)(riserva) -> ogni_pila(zona)(assi_bassi) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.assi_bassi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 2 and _a_carta[0] != 'K':
                    mosse.append(('riserva_assi_bassi', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_assi_bassi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi_bassi[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_due(self, stato) -> list:
        """Mosse legali: riserva_due - ogni_pila(zona)(riserva) -> ogni_pila(zona)(due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 2 and _a_carta[0] != 'Q':
                    mosse.append(('riserva_due', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.due[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_assi_alti(self, stato) -> list:
        """Mosse legali: pozzo_assi_alti - pozzo(pozzo) -> ogni_pila(zona)(assi_alti) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.assi_alti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'K':
                    mosse.append(('pozzo_assi_alti', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_assi_alti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi_alti[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_assi_bassi(self, stato) -> list:
        """Mosse legali: pozzo_assi_bassi - pozzo(pozzo) -> ogni_pila(zona)(assi_bassi) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.assi_bassi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 2 and _a_carta[0] != 'K':
                    mosse.append(('pozzo_assi_bassi', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_assi_bassi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi_bassi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_due(self, stato) -> list:
        """Mosse legali: pozzo_due - pozzo(pozzo) -> ogni_pila(zona)(due) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 2 and _a_carta[0] != 'Q':
                    mosse.append(('pozzo_due', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.due[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_riserva(self, stato) -> list:
        """Mosse legali: pozzo_riserva - pozzo(pozzo) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_riserva(self, stato) -> list:
        """Mosse legali: tallone_riserva - cima(zona)(tallone) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _ammesse_tallone_riserva(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.pozzo)):
            return []
        return mosse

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
        mosse += self._mosse_riserva_assi_alti(stato)
        mosse += self._mosse_riserva_assi_bassi(stato)
        mosse += self._mosse_riserva_due(stato)
        mosse += self._mosse_pozzo_assi_alti(stato)
        mosse += self._mosse_pozzo_assi_bassi(stato)
        mosse += self._mosse_pozzo_due(stato)
        mosse += self._mosse_pozzo_riserva(stato)
        mosse += self._ammesse_tallone_riserva(self._mosse_tallone_riserva(stato))
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_assi_alti':
            stato = self._applica_riserva_assi_alti(stato, mossa)
        elif tipo == 'riserva_assi_bassi':
            stato = self._applica_riserva_assi_bassi(stato, mossa)
        elif tipo == 'riserva_due':
            stato = self._applica_riserva_due(stato, mossa)
        elif tipo == 'pozzo_assi_alti':
            stato = self._applica_pozzo_assi_alti(stato, mossa)
        elif tipo == 'pozzo_assi_bassi':
            stato = self._applica_pozzo_assi_bassi(stato, mossa)
        elif tipo == 'pozzo_due':
            stato = self._applica_pozzo_due(stato, mossa)
        elif tipo == 'pozzo_riserva':
            stato = self._applica_pozzo_riserva(stato, mossa)
        elif tipo == 'tallone_riserva':
            stato = self._applica_tallone_riserva(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'assi_alti': [list(_p) for _p in self.assi_alti],
            'assi_bassi': [list(_p) for _p in self.assi_bassi],
            'due': [list(_p) for _p in self.due],
            'riserva': [list(_p) for _p in self.riserva],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.assi_alti = [list(_p) for _p in salvato['assi_alti']]
        self.assi_bassi = [list(_p) for _p in salvato['assi_bassi']]
        self.due = [list(_p) for _p in salvato['due']]
        self.riserva = [list(_p) for _p in salvato['riserva']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.assi_alti)), tuple(map(tuple, self.assi_bassi)), tuple(map(tuple, self.due)), tuple(map(tuple, self.riserva)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.assi_alti) + sum(len(p) for p in self.assi_bassi) + sum(len(p) for p in self.due))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pozzo,riserva)."""
        return len(self.tallone) + len(self.pozzo) + sum(len(_p) for _p in self.riserva)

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

    engine = GameEngine(game_class=RoyalRendezvousWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Royal_Rendezvous_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 1.01)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((53 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(64 * _sc)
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

    # ── assi_alti (griglia) ──
    _assi_alti_x0 = margin_x + int((62 - BB_X) * _sx)
    _assi_alti_y0 = margin_y + int((83 - BB_Y) * _sy)
    _assi_alti_w, _assi_alti_h = int(195 * _sc), int(64 * _sc)
    _assi_alti_dx, _assi_alti_dy = max(_assi_alti_w // 4, CARD_W + 4), 0
    _assi_alti_nc, _assi_alti_dr = 4, 0   # una sola fila
    assi_alti_raw = data.get("assi_alti", [])
    _assi_alti_lst = assi_alti_raw if isinstance(assi_alti_raw, list) else []
    _assi_alti_cop = data.get("assi_alti_coperte", [0] * len(_assi_alti_lst))
    for _ci, (_x, _y) in enumerate([(1.0, 0.0), (2.0, 0.0), (3.0, 0.0), (4.0, 0.0)]):
        _pila = _assi_alti_lst[_ci] if _ci < len(_assi_alti_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _assi_alti_cop[_ci] if isinstance(_assi_alti_cop, list) and _ci < len(_assi_alti_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((12 - BB_X) * _sx) + int(_x * (CARD_W + GAP_X)),
            "y":          margin_y + int((83 - BB_Y) * _sy) + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── assi_bassi (griglia) ──
    _assi_bassi_x0 = margin_x + int((62 - BB_X) * _sx)
    _assi_bassi_y0 = margin_y + int((154 - BB_Y) * _sy)
    _assi_bassi_w, _assi_bassi_h = int(195 * _sc), int(64 * _sc)
    _assi_bassi_dx, _assi_bassi_dy = max(_assi_bassi_w // 4, CARD_W + 4), 0
    _assi_bassi_nc, _assi_bassi_dr = 4, 0   # una sola fila
    assi_bassi_raw = data.get("assi_bassi", [])
    _assi_bassi_lst = assi_bassi_raw if isinstance(assi_bassi_raw, list) else []
    _assi_bassi_cop = data.get("assi_bassi_coperte", [0] * len(_assi_bassi_lst))
    for _ci, (_x, _y) in enumerate([(1.0, 1.0), (2.0, 1.0), (3.0, 1.0), (4.0, 1.0)]):
        _pila = _assi_bassi_lst[_ci] if _ci < len(_assi_bassi_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _assi_bassi_cop[_ci] if isinstance(_assi_bassi_cop, list) and _ci < len(_assi_bassi_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((12 - BB_X) * _sx) + int(_x * (CARD_W + GAP_X)),
            "y":          margin_y + int((83 - BB_Y) * _sy) + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── due (griglia) ──
    _due_x0 = margin_x + int((12 - BB_X) * _sx)
    _due_y0 = margin_y + int((83 - BB_Y) * _sy)
    _due_w, _due_h = int(296 * _sc), int(135 * _sc)
    _due_dx, _due_dy = max(_due_w // 4, CARD_W + 4), 0
    _due_nc, _due_dr = 4, 0   # una sola fila
    due_raw = data.get("due", [])
    _due_lst = due_raw if isinstance(due_raw, list) else []
    _due_cop = data.get("due_coperte", [0] * len(_due_lst))
    for _ci, (_x, _y) in enumerate([(0.0, 0.0), (0.0, 1.0), (5.0, 0.0), (5.0, 1.0)]):
        _pila = _due_lst[_ci] if _ci < len(_due_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _due_cop[_ci] if isinstance(_due_cop, list) and _ci < len(_due_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _due_x0 + int(_x * (CARD_W + GAP_X)),
            "y":          _due_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((232 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(296 * _sc), int(135 * _sc)
    _riserva_nc = 8   # pile per riga
    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0
    _riserva_dr = max(_riserva_h // 2, CARD_H + 4)   # passo tra le righe
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    for _ci in range(16):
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Gli otto Assi e i quattro 2 sono sulle basi dall'inizio."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re, di 1 in 1 o di 2 in 2 secondo la base.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti di riserva con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 76 carte coperte.\n- Altre zone: 12 basi, con gli 8 Assi e un 2 per seme; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: tre per seme: una dall'Asso al Re di 1 in 1, una dall'Asso al Re di 2 in 2, una dal 2 alla Donna di 2 in 2; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va la cima del pozzo o, se il pozzo è vuoto, una carta del tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re, di 1 in 1 o di 2 in 2 secondo la base.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti di riserva con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 76 carte coperte.\n- Altre zone: 12 basi, con gli 8 Assi e un 2 per seme; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: tre per seme: una dall'Asso al Re di 1 in 1, una dall'Asso al Re di 2 in 2, una dal 2 alla Donna di 2 in 2; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va la cima del pozzo o, se il pozzo è vuoto, una carta del tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Royal_Rendezvous", "regole_non_esprimibili": [], "titolo": "Royal Rendezvous", "verifiche": [{"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 53, "y": 12}, {"h": 64, "label": "Assi alti", "nome": "assi_alti", "props": {"disposizione": "celle:1,0;2,0;3,0;4,0", "n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 195, "x": 62, "y": 83}, {"h": 64, "label": "Assi bassi", "nome": "assi_bassi", "props": {"disposizione": "celle:1,1;2,1;3,1;4,1", "n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 195, "x": 62, "y": 154}, {"h": 135, "label": "Due", "nome": "due", "props": {"disposizione": "celle:0,0;0,1;5,0;5,1", "n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 83}, {"h": 135, "label": "Riserva", "nome": "riserva", "props": {"n": 16, "n_cols": 8, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 296, "x": 12, "y": 232}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "1:c,1:q,1:f,1:p", "schema": "scelte", "zona": "assi_alti"}, {"carte": 1, "coperte": "nessuna", "scelte": "1:c,1:q,1:f,1:p", "schema": "scelte", "zona": "assi_bassi"}, {"carte": 1, "coperte": "nessuna", "scelte": "2:c,2:q,2:f,2:p", "schema": "scelte", "zona": "due"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 76, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re, di 1 in 1 o di 2 in 2 secondo la base.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti di riserva con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 76 carte coperte.\n- Altre zone: 12 basi, con gli 8 Assi e un 2 per seme; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: tre per seme: una dall'Asso al Re di 1 in 1, una dall'Asso al Re di 2 in 2, una dal 2 alla Donna di 2 in 2; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va la cima del pozzo o, se il pozzo è vuoto, una carta del tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Royal_Rendezvous_wiz", "risultato": "carte_in(tallone,pozzo,riserva)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "assi_alti", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_assi_alti", "op": "", "param": "sale,stesso_seme,fino:K"}, {"a": "ogni_pila(zona)", "a_zona": "assi_bassi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_assi_bassi", "op": "", "param": "sale,stesso_seme,passo:2,fino:K"}, {"a": "ogni_pila(zona)", "a_zona": "due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_due", "op": "", "param": "sale,stesso_seme,passo:2,fino:Q"}, {"a": "ogni_pila(zona)", "a_zona": "assi_alti", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_assi_alti", "op": "", "param": "sale,stesso_seme,fino:K"}, {"a": "ogni_pila(zona)", "a_zona": "assi_bassi", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_assi_bassi", "op": "", "param": "sale,stesso_seme,passo:2,fino:K"}, {"a": "ogni_pila(zona)", "a_zona": "due", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_due", "op": "", "param": "sale,stesso_seme,passo:2,fino:Q"}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_riserva", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_riserva", "op": "", "param": "| vuote:pozzo"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"disposizione": "celle:1,0;2,0;3,0;4,0", "etichetta": "Assi alti", "n": 4, "nome": "assi_alti", "sistemate": true, "tipo": "griglia"}, {"disposizione": "celle:1,1;2,1;3,1;4,1", "etichetta": "Assi bassi", "n": 4, "nome": "assi_bassi", "sistemate": true, "tipo": "griglia"}, {"disposizione": "celle:0,0;0,1;5,0;5,1", "etichetta": "Due", "n": 4, "nome": "due", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Riserva", "n": 16, "nome": "riserva", "tipo": "griglia"}]}
