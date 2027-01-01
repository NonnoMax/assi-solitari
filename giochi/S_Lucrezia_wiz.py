from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Lucrezia_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ridistribuzioni (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 13 mazzetti, uno per valore, su cui si danno a giro 96 carte.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re; riserva delle carte messe da parte.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto e la cima della riserva.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: la cima della riserva va sotto il mazzetto del suo valore, la carta che era in cima va sotto il proprio, e così via finché ne esce una che va sulle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: alla distribuzione, una carta che cadrebbe sul mazzetto del suo valore va nella riserva e un'altra prende il suo posto; finite le mosse i mazzetti si raccolgono in ordine e si ridistribuiscono senza mescolare, fino a «Ridistribuzioni» volte.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: la riserva non va mai direttamente sulle basi.\n"
        "- Regole non applicate: mettere un Re sotto il tredicesimo mazzetto, e cominciare una catena che non porta a nessuna base."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 5, "default": 2},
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
                "etichetta": "Basi in salita (Assi)"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi in discesa (Re)"
            },
            {
                "nome": "mazzetti",
                "tipo": "griglia",
                "etichetta": "Mazzetti (Asso ... Donna)",
                "n": 12
            },
            {
                "nome": "tredicesima",
                "tipo": "pila",
                "etichetta": "Tredicesimo mazzetto (Re)"
            },
            {
                "nome": "esiliate",
                "tipo": "pila",
                "etichetta": "Riserva"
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
    "id": "analizzatore/S_Lucrezia_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class LucreziaWiz:
    """Logica di una singola partita a S_Lucrezia_wiz."""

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
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.mazzetti: list = [[] for _ in range(12)]  # 12 pile
        self.tredicesima: list = []  # pila singola
        self.esiliate: list = []  # pila singola
        self.rimaste: int = 0  # contatore
        self._giri_ridistribuisci = 0  # ribaltamenti del pozzo o ridistribuzioni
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
        # mazzetti: esilio (96)
        self._con_esilio(_carte[_pos:])
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_lucrezia_wiz",
                    "data": {
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                        "tredicesima": list(getattr(self, "tredicesima", [])),
                        "esiliate": list(getattr(self, "esiliate", [])),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA mazzetto_base_su     ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA mazzetto_base_giu    ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA tredicesima_base_su  cima(zona)(tredicesima) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA tredicesima_base_giu cima(zona)(tredicesima) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riserva_sotto_pacchetto cima(zona)(esiliate) -> posto_della_carta(zona)(mazzetti)  SE sempre  EFF scambia_cima
    # MOSSA ridistribuisci       tutta(zona)(mazzetti,tredicesima) -> ogni_pila(zona)(mazzetti)  SE nessuna_altra_mossa  EFF esilio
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

    def _mosse_mazzetto_base_su(self, stato) -> list:
        """Mosse legali: mazzetto_base_su - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('mazzetto_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_mazzetto_base_giu(self, stato) -> list:
        """Mosse legali: mazzetto_base_giu - ogni_pila(zona)(mazzetti) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('mazzetto_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_tredicesima_base_su(self, stato) -> list:
        """Mosse legali: tredicesima_base_su - cima(zona)(tredicesima) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.tredicesima, 1)] if self.tredicesima else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('tredicesima_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_tredicesima_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tredicesima
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_tredicesima_base_giu(self, stato) -> list:
        """Mosse legali: tredicesima_base_giu - cima(zona)(tredicesima) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.tredicesima, 1)] if self.tredicesima else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('tredicesima_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_tredicesima_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tredicesima
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_sotto_pacchetto(self, stato) -> list:
        """Mosse legali: riserva_sotto_pacchetto - cima(zona)(esiliate) -> posto_della_carta(zona)(mazzetti) se sempre"""
        mosse = []
        _sorgenti = [(None, self.esiliate, 1)] if self.esiliate else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _posto = self._posto_della_carta(_da_carta, len(self.mazzetti))
            _destinazioni = [(_posto, self.mazzetti[_posto])] if _posto is not None else []
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('riserva_sotto_pacchetto', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_sotto_pacchetto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.esiliate
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.mazzetti[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        return stato

    def _ammesse_riserva_sotto_pacchetto(self, mosse) -> list:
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
                su, giu = self.basi_su[c[1]], self.basi_giu[c[1]]
                if self._rango(c) in (self._rango(su[-1]) + 1 if su else 1,
                                      self._rango(giu[-1]) - 1 if giu else len(self.VALORI)):
                    return True
                chiave = (c, tuple(map(tuple, pile)))
                if chiave in visti:
                    return False
                visti.add(chiave)
        return [_m for _m in mosse
                if _catena_utile(self.esiliate[-_m[2]])]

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
        self._con_esilio(_carte)
        self._giri_ridistribuisci += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_mazzetto_base_su(stato)
        mosse += self._mosse_mazzetto_base_giu(stato)
        mosse += self._mosse_tredicesima_base_su(stato)
        mosse += self._mosse_tredicesima_base_giu(stato)
        mosse += self._ammesse_riserva_sotto_pacchetto(self._mosse_riserva_sotto_pacchetto(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ridistribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'mazzetto_base_su':
            stato = self._applica_mazzetto_base_su(stato, mossa)
        elif tipo == 'mazzetto_base_giu':
            stato = self._applica_mazzetto_base_giu(stato, mossa)
        elif tipo == 'tredicesima_base_su':
            stato = self._applica_tredicesima_base_su(stato, mossa)
        elif tipo == 'tredicesima_base_giu':
            stato = self._applica_tredicesima_base_giu(stato, mossa)
        elif tipo == 'riserva_sotto_pacchetto':
            stato = self._applica_riserva_sotto_pacchetto(stato, mossa)
        elif tipo == 'ridistribuisci':
            stato = self._applica_ridistribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'mazzetti': [list(_p) for _p in self.mazzetti],
            'tredicesima': list(self.tredicesima),
            'esiliate': list(self.esiliate),
            'rimaste': self.rimaste,
            '_giri_ridistribuisci': self._giri_ridistribuisci,
        }

    def _ripristina(self, salvato: dict):
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]
        self.tredicesima = list(salvato['tredicesima'])
        self.esiliate = list(salvato['esiliate'])
        self.rimaste = salvato['rimaste']
        self._giri_ridistribuisci = salvato['_giri_ridistribuisci']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.mazzetti)), tuple(self.tredicesima), tuple(self.esiliate), self.rimaste,)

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
        return -100 * self._risultato()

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

    engine = GameEngine(game_class=LucreziaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Lucrezia_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 318
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.41), max(_sc, 0.95)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(133 * _sc), int(64 * _sc)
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
    _basi_giu_x0 = margin_x + int((174 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(133 * _sc), int(64 * _sc)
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

    # ── mazzetti (griglia) ──
    _mazzetti_x0 = margin_x + int((12 - BB_X) * _sx)
    _mazzetti_y0 = margin_y + int((90 - BB_Y) * _sy)
    _mazzetti_w, _mazzetti_h = int(236 * _sc), int(195 * _sc)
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
    _tredicesima_x0 = margin_x + int((256 - BB_X) * _sx)
    _tredicesima_y0 = margin_y + int((88 - BB_Y) * _sy)
    _tredicesima_w, _tredicesima_h = int(40 * _sc), int(89 * _sc)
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

    # ── esiliate (pila) ──
    _esiliate_x0 = margin_x + int((256 - BB_X) * _sx)
    _esiliate_y0 = margin_y + int((208 - BB_Y) * _sy)
    _esiliate_w, _esiliate_h = int(40 * _sc), int(78 * _sc)
    _esiliate_dx, _esiliate_dy = max(_esiliate_w // 5, CARD_W + 4), 0
    _esiliate_nc, _esiliate_dr = 5, 0   # una sola fila
    esiliate_raw = data.get("esiliate", [])
    _esiliate_lst = esiliate_raw if isinstance(esiliate_raw, list) else []
    _esiliate_top = _esiliate_lst[-1] if _esiliate_lst else None
    nodi.append({
        "carta":      _esiliate_top,
        "x":          _esiliate_x0,
        "y":          _esiliate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _esiliate_top is None,
        "depth":      len(_esiliate_lst),
        "carte":      len(_esiliate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((16 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((288 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Mazzo: due mazzi da 52 (come indica la pagina). Le basi sono 8: 4 Assi di semi diversi e 4 Re degli stessi semi, tolti dal mazzo prima della distribuzione (la pagina non dice come si scelgano le due serie di semi: un'A e un K per seme, ne resta una copia di ciascuno nel mazzo).", "La distribuzione della prima fase si fa tutta all'inizio con lo schema «esilio» (12 mazzetti più il tredicesimo in una zona a parte), con la carta di valore uguale al mazzetto che va nella riserva e il mazzetto che riceve subito un'altra carta; la pagina chiama i mazzetti «pacchetti» e la riserva «pacchetto di riserva».", "Sulle basi vanno solo le cime dei 13 mazzetti (la pagina parla delle carte in cima ai 13 mazzetti e poi di quelle che si scoprono sotto); non si passano carte da una base all'altra e non c'è ventaglio giocabile del tredicesimo mazzetto, a differenza di Leoni's Own.", "Le carte delle basi si giocano appena possibile, in ordine di priorità prima dei passaggi della riserva (seconda fase prima della terza).", "Il passaggio della riserva sotto il mazzetto del suo valore (terza fase) è reso con «scambia_cima» e il vincolo di catena sulle basi, come in Edvige e in Leoni's Own: la catena si interrompe quando arriva una carta giocabile sulle basi. La pagina dice solo che i passaggi si interrompono in quel caso.", "La ridistribuzione (settima fase) avviene solo a riserva esaurita e senza altre mosse (condizione «nessuna_altra_mossa»); si fa due volte (n_round = 2), cioè tre smazzate in tutto, e non si mescola. Le carte sono raccolte dal tredicesimo mazzetto sul dodicesimo e così via, capovolte, e ridistribuite con la stessa regola dell'esilio della prima fase.", "Sconfitta: nessuna mossa possibile dopo l'ultima ridistribuzione (la pagina non definisce la sconfitta).", "Disposizione sul tavolo: la figura della pagina non è leggibile; basi in alto, mazzetti al centro, riserva in basso a destra come descritto nel testo (5 + 5 + 3 caselle)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 13 mazzetti, uno per valore, su cui si danno a giro 96 carte.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re; riserva delle carte messe da parte.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e la cima della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la cima della riserva va sotto il mazzetto del suo valore, la carta che era in cima va sotto il proprio, e così via finché ne esce una che va sulle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: alla distribuzione, una carta che cadrebbe sul mazzetto del suo valore va nella riserva e un'altra prende il suo posto; finite le mosse i mazzetti si raccolgono in ordine e si ridistribuiscono senza mescolare, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva non va mai direttamente sulle basi.\n- Regole non applicate: mettere un Re sotto il tredicesimo mazzetto, e cominciare una catena che non porta a nessuna base.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 13 mazzetti, uno per valore, su cui si danno a giro 96 carte.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re; riserva delle carte messe da parte.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e la cima della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la cima della riserva va sotto il mazzetto del suo valore, la carta che era in cima va sotto il proprio, e così via finché ne esce una che va sulle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: alla distribuzione, una carta che cadrebbe sul mazzetto del suo valore va nella riserva e un'altra prende il suo posto; finite le mosse i mazzetti si raccolgono in ordine e si ridistribuiscono senza mescolare, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva non va mai direttamente sulle basi.\n- Regole non applicate: mettere un Re sotto il tredicesimo mazzetto, e cominciare una catena che non porta a nessuna base.", "fonte": "testo incollato a mano", "regole_non_esprimibili": ["Il K nel passaggio della riserva va sotto il tredicesimo mazzetto, che è una zona a parte: il formato posiziona le carte per valore solo sui 12 mazzetti della zona principale, quindi il caso del K va completato a mano.", "La catena della riserva è legale solo se arriva a una carta giocabile sulle basi: la pagina permette anche di infilare la carta senza che la catena arrivi a una base, e il formato non sa esprimerlo in modo identico."], "titolo": "Lucrezia", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Disposizione sul tavolo: la figura della pagina non è leggibile; basi in alto, mazzetti al centro, riserva in basso a destra come descritto nel testo (5 + 5 + 3 caselle).", "Mazzo: due mazzi da 52 (come indica la pagina). Le basi sono 8: 4 Assi di semi diversi e 4 Re degli stessi semi, tolti dal mazzo prima della distribuzione (la pagina non dice come si scelgano le due serie di semi: un'A e un K per seme, ne resta una copia di ciascuno nel mazzo).", "Sconfitta: nessuna mossa possibile dopo l'ultima ridistribuzione (la pagina non definisce la sconfitta)."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Basi in salita (Assi)", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 133, "x": 12, "y": 12}, {"h": 64, "label": "Basi in discesa (Re)", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 133, "x": 174, "y": 12}, {"h": 195, "label": "Mazzetti (Asso ... Donna)", "nome": "mazzetti", "props": {"n": 12, "n_cols": 6, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 236, "x": 12, "y": 90}, {"h": 89, "label": "Tredicesimo mazzetto (Re)", "nome": "tredicesima", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 256, "y": 88}, {"h": 78, "label": "Riserva", "nome": "esiliate", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 256, "y": 208}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 16, "y": 288}, {"h": 32, "label": "Ridistribuisci", "nome": "pulsante_ridistribuisci", "props": {"azione": "ridistribuisci", "libero": true}, "tipo": "pulsante", "w": 96, "x": 97, "y": 288}], "distrib": [{"carte": 4, "coperte": "nessuna", "schema": "assi", "zona": "basi_su"}, {"carte": 4, "coperte": "nessuna", "schema": "re", "zona": "basi_giu"}, {"carte": 96, "coperte": "nessuna", "scelte": "tredicesima>esiliate", "schema": "esilio", "zona": "mazzetti"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 13 mazzetti, uno per valore, su cui si danno a giro 96 carte.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re; riserva delle carte messe da parte.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e la cima della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la cima della riserva va sotto il mazzetto del suo valore, la carta che era in cima va sotto il proprio, e così via finché ne esce una che va sulle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: alla distribuzione, una carta che cadrebbe sul mazzetto del suo valore va nella riserva e un'altra prende il suo posto; finite le mosse i mazzetti si raccolgono in ordine e si ridistribuiscono senza mescolare, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva non va mai direttamente sulle basi.\n- Regole non applicate: mettere un Re sotto il tredicesimo mazzetto, e cominciare una catena che non porta a nessuna base.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Lucrezia_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "mazzetto_base_su", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "mazzetto_base_giu", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tredicesima", "effetto": "nessuno", "nome": "tredicesima_base_su", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tredicesima", "effetto": "nessuno", "nome": "tredicesima_base_giu", "op": "", "param": ""}, {"a": "posto_della_carta(zona)", "a_zona": "mazzetti", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "esiliate", "effetto": "scambia_cima", "nome": "riserva_sotto_pacchetto", "op": "", "param": "| catena:basi_su+basi_giu"}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "mazzetti,tredicesima", "effetto": "esilio", "nome": "ridistribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 5, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Basi in salita (Assi)", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi in discesa (Re)", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Mazzetti (Asso ... Donna)", "n": 12, "nome": "mazzetti", "tipo": "griglia"}, {"etichetta": "Tredicesimo mazzetto (Re)", "nome": "tredicesima", "tipo": "pila"}, {"etichetta": "Riserva", "nome": "esiliate", "tipo": "pila"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
