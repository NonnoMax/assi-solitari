from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Weavers_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ridistribuzioni, da 0 a 99 (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 mazzetti, uno per valore dall'Asso alla Donna, più il tredicesimo dei Re.\n"
        "- Carte coperte: tutte tranne l'ultima di ogni mazzetto; il tredicesimo è scoperto.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi con un Asso e un Re per seme; pila coperta delle carte esiliate; la mano, per la carta esiliata in gioco.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto, tutte quelle del tredicesimo e la carta in mano.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: dall'Asso al Re e dal Re all'Asso, dello stesso colore.\n"
        "- Spostamenti: l'ultima carta passa tra la base che sale e quella che scende dello stesso posto, mai la carta di partenza.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: le carte si distribuiscono a giro sui 13 mazzetti e quella che cade nel mazzetto del suo valore va tra le esiliate; una carta esiliata va su una base oppure in fondo al mazzetto del suo valore, e al suo posto si prende la carta in cima; un Re va nel tredicesimo; quando non ci sono altre mosse si raccoglie e si ridistribuisce tutto.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: lo scambio con il mazzetto è permesso solo se porta, anche dopo altri scambi, a una carta da mettere su una base.\n"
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
                "nome": "basi_su",
                "tipo": "griglia",
                "etichetta": "Basi crescenti",
                "n": 4,
                "sistemate": True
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
                "etichetta": "Mazzetti dall'Asso alla Donna",
                "n": 12
            },
            {
                "nome": "tredicesima",
                "tipo": "pila",
                "etichetta": "Tredicesimo mazzetto (Re)"
            },
            {
                "nome": "esiliate",
                "tipo": "pila_coperta",
                "etichetta": "Esiliate"
            },
            {
                "nome": "mano",
                "tipo": "pila",
                "etichetta": "Carta in mano"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Weavers_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class WeaversWiz:
    """Logica di una singola partita a S_Weavers_wiz."""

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
        self.basi_su: list = [[] for _ in range(4)]  # 4 pile
        self.basi_giu: list = [[] for _ in range(4)]  # 4 pile
        self.mazzetti: list = [[] for _ in range(12)]  # 12 pile
        self.mazzetti_coperte: list = [0] * len(self.mazzetti)  # quante carte coperte in fondo a ogni pila
        self.mazzetti_scoperte_sotto: list = [0] * len(self.mazzetti)  # delle prime _coperte, quante sono scoperte (posate sotto)
        self.tredicesima: list = []  # pila singola
        self.esiliate: list = []  # pila singola
        self.mano: list = []  # pila singola
        self._giri_ridistribuisci = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_su: scelte (4)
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
        # basi_giu: scelte (4)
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
        # mazzetti: esilio (96), coperte: tranne_ultima
        self._con_esilio(_carte[_pos:])
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_weavers_wiz",
                    "data": {
                        "basi_su": [list(c) for c in getattr(self, "basi_su", [])],
                        "basi_giu": [list(c) for c in getattr(self, "basi_giu", [])],
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                        "mazzetti_coperte": list(self.mazzetti_coperte),
                        "mazzetti_scoperte_sotto": list(self.mazzetti_scoperte_sotto),
                        "tredicesima": list(getattr(self, "tredicesima", [])),
                        "esiliate": list(getattr(self, "esiliate", [])),
                        "mano": list(getattr(self, "mano", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA mano_su              cima(zona)(mano) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_colore  EFF nessuno
    # MOSSA mano_giu             cima(zona)(mano) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_colore  EFF nessuno
    # MOSSA mazzetto_su          ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_colore  EFF scopri_sotto
    # MOSSA mazzetto_giu         ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_colore  EFF scopri_sotto
    # MOSSA tredicesima_su       ogni_carta(zona)(tredicesima) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_colore  EFF nessuno
    # MOSSA tredicesima_giu      ogni_carta(zona)(tredicesima) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_colore  EFF nessuno
    # MOSSA re_in_tredicesima    cima(zona)(mano) -> cima(zona)(tredicesima)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA intreccia            cima(zona)(mano) -> posto_della_carta(zona)(mazzetti)  SE sempre  EFF scambia_cima
    # MOSSA prendi_esiliata      cima(zona)(esiliate) -> cima(zona)(mano)  SE zona_vuota  EFF nessuno
    # MOSSA ridistribuisci       tutta(zona)(mazzetti,tredicesima,esiliate,mano) -> ogni_pila(zona)(mazzetti)  SE nessuna_altra_mossa  EFF esilio
    # MOSSA da_su_a_giu          ogni_pila(zona)(basi_su) -> ogni_pila(zona)(basi_giu)  SE costruzione e non_carta_di_partenza  PAR scende,stesso_colore,stessa_posizione  EFF nessuno
    # MOSSA da_giu_a_su          ogni_pila(zona)(basi_giu) -> ogni_pila(zona)(basi_su)  SE costruzione e non_carta_di_partenza  PAR sale,stesso_colore,stessa_posizione  EFF nessuno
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

    def _con_esilio(self, carte) -> None:
        """Una carta per mazzetto a giro; quella col valore del mazzetto va tra le esiliate."""
        pile = self.mazzetti + [self.tredicesima]
        k = 0
        for c in carte:
            if self._rango(c) == k % len(pile) + 1:
                self.esiliate.append(c)  # il mazzetto riceve la carta successiva
            else:
                pile[k % len(pile)].append(c)
                k += 1
        self.mazzetti_coperte = [max(len(p) - 1, 0) for p in self.mazzetti]

    def _posto_della_carta(self, carta, n_pile):
        # Pila che spetta alla carta: con una pila per seme e valore i semi sono in
        # fila (pile 0..k-1 il primo seme…); altrimenti la pila i è del valore i+1.
        r = self._rango(carta) - 1
        if n_pile >= len(self.SEMI) * (len(self.VALORI) - 1):
            k = n_pile // len(self.SEMI)
            return self.SEMI.index(carta[1]) * k + r if r < k else None
        return r if r < n_pile else None

    def _mosse_mano_su(self, stato) -> list:
        """Mosse legali: mano_su - cima(zona)(mano) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('mano_su', _i_da, _k, _i_a))
        return mosse

    def _applica_mano_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_mano_giu(self, stato) -> list:
        """Mosse legali: mano_giu - cima(zona)(mano) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('mano_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_mano_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_mazzetto_su(self, stato) -> list:
        """Mosse legali: mazzetto_su - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('mazzetto_su', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_mazzetto_giu(self, stato) -> list:
        """Mosse legali: mazzetto_giu - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('mazzetto_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_tredicesima_su(self, stato) -> list:
        """Mosse legali: tredicesima_su - ogni_carta(zona)(tredicesima) -> ogni_pila(zona)(basi_su)"""
        mosse = []
        _sorgenti = [(None, self.tredicesima, _j) for _j in range(len(self.tredicesima))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('tredicesima_su', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_tredicesima_su(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.tredicesima
        _carte = [_pila_da.pop(_j)]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_tredicesima_giu(self, stato) -> list:
        """Mosse legali: tredicesima_giu - ogni_carta(zona)(tredicesima) -> ogni_pila(zona)(basi_giu)"""
        mosse = []
        _sorgenti = [(None, self.tredicesima, _j) for _j in range(len(self.tredicesima))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('tredicesima_giu', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_tredicesima_giu(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.tredicesima
        _carte = [_pila_da.pop(_j)]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_re_in_tredicesima(self, stato) -> list:
        """Mosse legali: re_in_tredicesima - cima(zona)(mano) -> cima(zona)(tredicesima) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.tredicesima)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _da_carta[0] in ('K',):
                    mosse.append(('re_in_tredicesima', _i_da, _k, _i_a))
        return mosse

    def _applica_re_in_tredicesima(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tredicesima.extend(_carte)
        return stato

    def _mosse_intreccia(self, stato) -> list:
        """Mosse legali: intreccia - cima(zona)(mano) -> posto_della_carta(zona)(mazzetti) se sempre"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _posto = self._posto_della_carta(_da_carta, len(self.mazzetti))
            _destinazioni = [(_posto, self.mazzetti[_posto])] if _posto is not None else []
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('intreccia', _i_da, _k, _i_a))
        return mosse

    def _applica_intreccia(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.mazzetti[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        if len(_pila_a) == len(_carte): self.mazzetti_coperte[_i_a] = 0
        self.mazzetti_scoperte_sotto[_i_a] = min(self.mazzetti_scoperte_sotto[_i_a] + len(_carte), self.mazzetti_coperte[_i_a])  # scoperte, sotto le coperte
        return stato

    def _ammesse_intreccia(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _catena_utile(c):  # segue l'intreccio: arriva a una carta da giocare?
            pile = [list(_p) for _p in self.mazzetti]
            visti = set()
            while True:
                j = self._posto_della_carta(c, len(pile))
                if j is None:  # per questa carta non c'è un mazzetto (il Re)
                    return True
                pile[j].insert(0, c)
                c = pile[j].pop()
                if any(p and (p[-1][1] in 'cq') == (c[1] in 'cq') and self._rango(c) == self._rango(p[-1]) + 1
                       for p in self.basi_su) or \
                        any(p and (p[-1][1] in 'cq') == (c[1] in 'cq') and self._rango(c) == self._rango(p[-1]) - 1
                            for p in self.basi_giu):
                    return True
                chiave = (c, tuple(map(tuple, pile)))
                if chiave in visti:
                    return False
                visti.add(chiave)
        return [_m for _m in mosse
                if _catena_utile(self.mano[-_m[2]])]

    def _mosse_prendi_esiliata(self, stato) -> list:
        """Mosse legali: prendi_esiliata - cima(zona)(esiliate) -> cima(zona)(mano) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.esiliate, 1)] if self.esiliate else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.mano)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('prendi_esiliata', _i_da, _k, _i_a))
        return mosse

    def _applica_prendi_esiliata(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.esiliate
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mano.extend(_carte)
        return stato

    def _mosse_ridistribuisci(self, stato) -> list:
        """Mosse legali: ridistribuisci - nuova distribuzione di mazzetti e tredicesima"""
        return [('ridistribuisci', None, 0, 0)] if self._giri_ridistribuisci < self.N_ROUND else []

    def _applica_ridistribuisci(self, stato, mossa):
        # Si raccolgono i mazzetti e si capovolge: prima il tredicesimo, poi a ritroso
        _carte = list(self.tredicesima)
        for _p in reversed(self.mazzetti):
            _carte += _p
            _p.clear()
        self.tredicesima.clear()
        _carte += self.esiliate
        self.esiliate.clear()
        _carte += self.mano
        self.mano.clear()
        self._con_esilio(_carte)
        self._giri_ridistribuisci += 1
        return stato

    def _mosse_da_su_a_giu(self, stato) -> list:
        """Mosse legali: da_su_a_giu - ogni_pila(zona)(basi_su) -> ogni_pila(zona)(basi_giu) se costruzione e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.basi_su) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and self._rango(_a_carta) - self._rango(_da_carta) == 1 and _i_a == _i_da) and (len(_pila_da) > 1):
                    mosse.append(('da_su_a_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_da_su_a_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_su[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_da_giu_a_su(self, stato) -> list:
        """Mosse legali: da_giu_a_su - ogni_pila(zona)(basi_giu) -> ogni_pila(zona)(basi_su) se costruzione e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.basi_giu) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _i_a == _i_da) and (len(_pila_da) > 1):
                    mosse.append(('da_giu_a_su', _i_da, _k, _i_a))
        return mosse

    def _applica_da_giu_a_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_giu[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_mano_su(stato)
        mosse += self._mosse_mano_giu(stato)
        mosse += self._mosse_mazzetto_su(stato)
        mosse += self._mosse_mazzetto_giu(stato)
        mosse += self._mosse_tredicesima_su(stato)
        mosse += self._mosse_tredicesima_giu(stato)
        mosse += self._mosse_re_in_tredicesima(stato)
        mosse += self._ammesse_intreccia(self._mosse_intreccia(stato))
        mosse += self._mosse_prendi_esiliata(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ridistribuisci(stato)
        mosse += self._mosse_da_su_a_giu(stato)
        mosse += self._mosse_da_giu_a_su(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'mano_su':
            stato = self._applica_mano_su(stato, mossa)
        elif tipo == 'mano_giu':
            stato = self._applica_mano_giu(stato, mossa)
        elif tipo == 'mazzetto_su':
            stato = self._applica_mazzetto_su(stato, mossa)
        elif tipo == 'mazzetto_giu':
            stato = self._applica_mazzetto_giu(stato, mossa)
        elif tipo == 'tredicesima_su':
            stato = self._applica_tredicesima_su(stato, mossa)
        elif tipo == 'tredicesima_giu':
            stato = self._applica_tredicesima_giu(stato, mossa)
        elif tipo == 're_in_tredicesima':
            stato = self._applica_re_in_tredicesima(stato, mossa)
        elif tipo == 'intreccia':
            stato = self._applica_intreccia(stato, mossa)
        elif tipo == 'prendi_esiliata':
            stato = self._applica_prendi_esiliata(stato, mossa)
        elif tipo == 'ridistribuisci':
            stato = self._applica_ridistribuisci(stato, mossa)
        elif tipo == 'da_su_a_giu':
            stato = self._applica_da_su_a_giu(stato, mossa)
        elif tipo == 'da_giu_a_su':
            stato = self._applica_da_giu_a_su(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_su': [list(_p) for _p in self.basi_su],
            'basi_giu': [list(_p) for _p in self.basi_giu],
            'mazzetti': [list(_p) for _p in self.mazzetti],
            'tredicesima': list(self.tredicesima),
            'esiliate': list(self.esiliate),
            'mano': list(self.mano),
            'mazzetti_coperte': list(self.mazzetti_coperte),
            'mazzetti_scoperte_sotto': list(self.mazzetti_scoperte_sotto),
            '_giri_ridistribuisci': self._giri_ridistribuisci,
        }

    def _ripristina(self, salvato: dict):
        self.basi_su = [list(_p) for _p in salvato['basi_su']]
        self.basi_giu = [list(_p) for _p in salvato['basi_giu']]
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]
        self.tredicesima = list(salvato['tredicesima'])
        self.esiliate = list(salvato['esiliate'])
        self.mano = list(salvato['mano'])
        self.mazzetti_coperte = list(salvato['mazzetti_coperte'])
        self.mazzetti_scoperte_sotto = list(salvato['mazzetti_scoperte_sotto'])
        self._giri_ridistribuisci = salvato['_giri_ridistribuisci']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.basi_su)), tuple(map(tuple, self.basi_giu)), tuple(map(tuple, self.mazzetti)), tuple(self.tredicesima), tuple(self.esiliate), tuple(self.mano), tuple(self.mazzetti_coperte), tuple(self.mazzetti_scoperte_sotto),)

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
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.mazzetti_coperte)

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return len(self.esiliate)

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

    engine = GameEngine(game_class=WeaversWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Weavers_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.42), max(_sc, 0.76)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_su (griglia) ──
    _basi_su_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(112 * _sc), int(71 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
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
    _basi_giu_x0 = margin_x + int((195 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(112 * _sc), int(71 * _sc)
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
    _mazzetti_y0 = margin_y + int((93 - BB_Y) * _sy)
    _mazzetti_w, _mazzetti_h = int(222 * _sc), int(163 * _sc)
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

    # ── tredicesima (pila) ──
    _tredicesima_x0 = margin_x + int((12 - BB_X) * _sx)
    _tredicesima_y0 = margin_y + int((271 - BB_Y) * _sy)
    _tredicesima_w, _tredicesima_h = int(296 * _sc), int(96 * _sc)
    _tredicesima_dx, _tredicesima_dy = max(_tredicesima_w // 5, CARD_W + 4), 0
    _tredicesima_nc, _tredicesima_dr = 5, 0   # una sola fila
    tredicesima_raw = data.get("tredicesima", [])
    _tredicesima_lst = tredicesima_raw if isinstance(tredicesima_raw, list) else []
    _tredicesima_top = _tredicesima_lst[-1] if _tredicesima_lst else None
    nodi.append({
        "carta":      _tredicesima_top,
        "x":          _tredicesima_x0,
        "y":          _tredicesima_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _tredicesima_top is None,
        "depth":      len(_tredicesima_lst),
        "carte":      len(_tredicesima_lst),   # numero di carte (opzione del tavolo)
    })

    # ── esiliate (pila_coperta) ──
    _esiliate_x0 = margin_x + int((245 - BB_X) * _sx)
    _esiliate_y0 = margin_y + int((111 - BB_Y) * _sy)
    _esiliate_w, _esiliate_h = int(40 * _sc), int(64 * _sc)
    _esiliate_dx, _esiliate_dy = max(_esiliate_w // 5, CARD_W + 4), 0
    _esiliate_nc, _esiliate_dr = 5, 0   # una sola fila
    esiliate_raw = data.get("esiliate", [])
    _esiliate_lst = esiliate_raw if isinstance(esiliate_raw, list) else []
    _esiliate_top = _esiliate_lst[-1] if _esiliate_lst else None
    nodi.append({
        "carta":      "##" if _esiliate_lst else None,
        "x":          _esiliate_x0,
        "y":          _esiliate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _esiliate_top is None,
        "depth":      len(_esiliate_lst),
        "carte":      len(_esiliate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── mano (pila) ──
    _mano_x0 = margin_x + int((278 - BB_X) * _sx)
    _mano_y0 = margin_y + int((111 - BB_Y) * _sy)
    _mano_w, _mano_h = int(40 * _sc), int(64 * _sc)
    _mano_dx, _mano_dy = max(_mano_w // 5, CARD_W + 4), 0
    _mano_nc, _mano_dr = 5, 0   # una sola fila
    mano_raw = data.get("mano", [])
    _mano_lst = mano_raw if isinstance(mano_raw, list) else []
    _mano_top = _mano_lst[-1] if _mano_lst else None
    nodi.append({
        "carta":      _mano_top,
        "x":          _mano_x0,
        "y":          _mano_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _mano_top is None,
        "depth":      len(_mano_lst),
        "carte":      len(_mano_lst),   # numero di carte (opzione del tavolo)
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Lo scambio con il mazzetto è permesso solo se porta, anche dopo altri scambi, a una carta da mettere su una base."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti, uno per valore dall'Asso alla Donna, più il tredicesimo dei Re.\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto; il tredicesimo è scoperto.\n- Tallone: non applicabile.\n- Altre zone: 8 basi con un Asso e un Re per seme; pila coperta delle carte esiliate; la mano, per la carta esiliata in gioco.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, tutte quelle del tredicesimo e la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: dall'Asso al Re e dal Re all'Asso, dello stesso colore.\n- Spostamenti: l'ultima carta passa tra la base che sale e quella che scende dello stesso posto, mai la carta di partenza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: le carte si distribuiscono a giro sui 13 mazzetti e quella che cade nel mazzetto del suo valore va tra le esiliate; una carta esiliata va su una base oppure in fondo al mazzetto del suo valore, e al suo posto si prende la carta in cima; un Re va nel tredicesimo; quando non ci sono altre mosse si raccoglie e si ridistribuisce tutto.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: lo scambio con il mazzetto è permesso solo se porta, anche dopo altri scambi, a una carta da mettere su una base.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti, uno per valore dall'Asso alla Donna, più il tredicesimo dei Re.\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto; il tredicesimo è scoperto.\n- Tallone: non applicabile.\n- Altre zone: 8 basi con un Asso e un Re per seme; pila coperta delle carte esiliate; la mano, per la carta esiliata in gioco.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, tutte quelle del tredicesimo e la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: dall'Asso al Re e dal Re all'Asso, dello stesso colore.\n- Spostamenti: l'ultima carta passa tra la base che sale e quella che scende dello stesso posto, mai la carta di partenza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: le carte si distribuiscono a giro sui 13 mazzetti e quella che cade nel mazzetto del suo valore va tra le esiliate; una carta esiliata va su una base oppure in fondo al mazzetto del suo valore, e al suo posto si prende la carta in cima; un Re va nel tredicesimo; quando non ci sono altre mosse si raccoglie e si ridistribuisce tutto.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: lo scambio con il mazzetto è permesso solo se porta, anche dopo altri scambi, a una carta da mettere su una base.\n- Regole non applicate: non applicabile.", "fonte": "https://www.solsuite.com/games/weavers.htm", "regole_non_esprimibili": [], "titolo": "Weavers", "verifiche": [{"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Basi crescenti", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 112, "x": 12, "y": 12}, {"h": 71, "label": "Basi decrescenti", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 112, "x": 195, "y": 12}, {"h": 163, "label": "Mazzetti dall'Asso alla Donna", "nome": "mazzetti", "props": {"n": 12, "n_cols": 6, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 222, "x": 12, "y": 93}, {"h": 96, "label": "Tredicesimo mazzetto (Re)", "nome": "tredicesima", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 296, "x": 12, "y": 271}, {"h": 64, "label": "Esiliate", "nome": "esiliate", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 245, "y": 111}, {"h": 64, "label": "Carta in mano", "nome": "mano", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 278, "y": 111}, {"h": 32, "label": "Ridistribuisci", "nome": "pulsante_ridistribuisci", "props": {"azione": "ridistribuisci"}, "tipo": "pulsante", "w": 96, "x": 12, "y": 379}], "distrib": [{"carte": 4, "coperte": "nessuna", "scelte": "A:c,A:q,A:f,A:p", "schema": "scelte", "zona": "basi_su"}, {"carte": 4, "coperte": "nessuna", "scelte": "K:c,K:q,K:f,K:p", "schema": "scelte", "zona": "basi_giu"}, {"carte": 96, "coperte": "tranne_ultima", "scelte": "tredicesima>esiliate", "schema": "esilio", "zona": "mazzetti"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti, uno per valore dall'Asso alla Donna, più il tredicesimo dei Re.\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto; il tredicesimo è scoperto.\n- Tallone: non applicabile.\n- Altre zone: 8 basi con un Asso e un Re per seme; pila coperta delle carte esiliate; la mano, per la carta esiliata in gioco.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, tutte quelle del tredicesimo e la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: dall'Asso al Re e dal Re all'Asso, dello stesso colore.\n- Spostamenti: l'ultima carta passa tra la base che sale e quella che scende dello stesso posto, mai la carta di partenza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: le carte si distribuiscono a giro sui 13 mazzetti e quella che cade nel mazzetto del suo valore va tra le esiliate; una carta esiliata va su una base oppure in fondo al mazzetto del suo valore, e al suo posto si prende la carta in cima; un Re va nel tredicesimo; quando non ci sono altre mosse si raccoglie e si ridistribuisce tutto.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: lo scambio con il mazzetto è permesso solo se porta, anche dopo altri scambi, a una carta da mettere su una base.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Weavers_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "nessuno", "nome": "mano_su", "op": "", "param": "sale,stesso_colore"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "nessuno", "nome": "mano_giu", "op": "", "param": "scende,stesso_colore"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "scopri_sotto", "nome": "mazzetto_su", "op": "", "param": "sale,stesso_colore"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "scopri_sotto", "nome": "mazzetto_giu", "op": "", "param": "scende,stesso_colore"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "tredicesima", "effetto": "nessuno", "nome": "tredicesima_su", "op": "", "param": "sale,stesso_colore"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "tredicesima", "effetto": "nessuno", "nome": "tredicesima_giu", "op": "", "param": "scende,stesso_colore"}, {"a": "cima(zona)", "a_zona": "tredicesima", "condizione": "valori_elenco", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "nessuno", "nome": "re_in_tredicesima", "op": "", "param": "K"}, {"a": "posto_della_carta(zona)", "a_zona": "mazzetti", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "scambia_cima", "nome": "intreccia", "op": "", "param": "| catena:basi_su+basi_giu+colore"}, {"a": "cima(zona)", "a_zona": "mano", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "esiliate", "effetto": "nessuno", "nome": "prendi_esiliata", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "mazzetti,tredicesima,esiliate,mano", "effetto": "esilio", "nome": "ridistribuisci", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "non_carta_di_partenza", "da": "ogni_pila(zona)", "da_zona": "basi_su", "effetto": "nessuno", "nome": "da_su_a_giu", "op": "e", "param": "scende,stesso_colore,stessa_posizione"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "non_carta_di_partenza", "da": "ogni_pila(zona)", "da_zona": "basi_giu", "effetto": "nessuno", "nome": "da_giu_a_su", "op": "e", "param": "sale,stesso_colore,stessa_posizione"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Basi crescenti", "n": 4, "nome": "basi_su", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi decrescenti", "n": 4, "nome": "basi_giu", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Mazzetti dall'Asso alla Donna", "n": 12, "nome": "mazzetti", "tipo": "griglia"}, {"etichetta": "Tredicesimo mazzetto (Re)", "nome": "tredicesima", "tipo": "pila"}, {"etichetta": "Esiliate", "nome": "esiliate", "tipo": "pila_coperta"}, {"etichetta": "Carta in mano", "nome": "mano", "tipo": "pila"}]}
