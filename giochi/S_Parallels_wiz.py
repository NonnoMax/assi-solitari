from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Parallels_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una fila di 10 carte (10 in tutto), fra la colonna delle basi con gli Assi e quella con i Re.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 86 carte coperte.\n"
        "- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la prima e l'ultima di ogni colonna e la cima delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si possono riempire dal tallone quando si vuole; la carta va in fondo alla colonna accorciata.\n"
        "- Uso del tallone: quando non ci sono altre mosse si aggiunge una fila di 10 carte scoperte sotto le altre.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: da quando ci sono tre file, le carte in mezzo a una colonna sono bloccate finché non si toglie una delle estreme.\n"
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
                "nome": "basi_asso",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti (Assi)"
            },
            {
                "nome": "tavolo",
                "tipo": "colonne",
                "etichetta": "Tavolo",
                "n": 10
            },
            {
                "nome": "basi_re",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti (Re)"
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
    "id": "analizzatore/S_Parallels_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ParallelsWiz:
    """Logica di una singola partita a S_Parallels_wiz."""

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
        self.basi_asso: dict = {s: [] for s in semi}  # basi per seme
        self.tavolo: list = [[] for _ in range(10)]  # 10 pile
        self.basi_re: dict = {s: [] for s in semi}  # basi per seme
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_asso: assi (1)
        for _s in self.basi_asso:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_asso[_s].append(_asso)
        # basi_re: re (1)
        for _s in self.basi_re:  # il re di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[-1], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_re[_s].append(_asso)
        # tavolo: per_pila (1)
        for _i in range(len(self.tavolo)):
            self.tavolo[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_parallels_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_asso": {s: list(v) for s, v in getattr(self, "basi_asso", {}).items()},
                        "tavolo": [list(c) for c in getattr(self, "tavolo", [])],
                        "basi_re": {s: list(v) for s, v in getattr(self, "basi_re", {}).items()},
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tavolo_base_asso     ogni_carta(zona)(tavolo) -> base_del_seme(zona)(basi_asso)  SE stesso_seme_sale  EFF nessuno
    # MOSSA tavolo_base_re       ogni_carta(zona)(tavolo) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riempi_vuoto         cima(zona)(tallone) -> ogni_pila(zona)(tavolo)  SE sempre  EFF nessuno
    # MOSSA inversione_re_asso   base_del_seme(zona)(basi_re) -> base_del_seme(zona)(basi_asso)  SE stesso_seme_sale e non_carta_di_partenza  EFF nessuno
    # MOSSA inversione_asso_re   base_del_seme(zona)(basi_asso) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme e non_carta_di_partenza  EFF nessuno
    # MOSSA distribuisci_fila    tallone(tallone) -> ogni_pila(zona)(tavolo)  SE nessuna_altra_mossa  EFF nessuno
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

    def _mosse_tavolo_base_asso(self, stato) -> list:
        """Mosse legali: tavolo_base_asso - ogni_carta(zona)(tavolo) -> base_del_seme(zona)(basi_asso)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.tavolo)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(_da_carta[1], self.basi_asso[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('tavolo_base_asso', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_tavolo_base_asso(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.basi_asso[_i_a].extend(_carte)
        return stato

    def _ammesse_tavolo_base_asso(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[1][1] in (0, len(self.tavolo[_m[1][0]]) - 1)]

    def _mosse_tavolo_base_re(self, stato) -> list:
        """Mosse legali: tavolo_base_re - ogni_carta(zona)(tavolo) -> base_del_seme(zona)(basi_re)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.tavolo)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('tavolo_base_re', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_tavolo_base_re(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _ammesse_tavolo_base_re(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[1][1] in (0, len(self.tavolo[_m[1][0]]) - 1)]

    def _mosse_riempi_vuoto(self, stato) -> list:
        """Mosse legali: riempi_vuoto - cima(zona)(tallone) -> ogni_pila(zona)(tavolo) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('riempi_vuoto', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_vuoto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi_vuoto(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.tavolo[_m[3]]) < max(map(len, self.tavolo))]

    def _mosse_inversione_re_asso(self, stato) -> list:
        """Mosse legali: inversione_re_asso - base_del_seme(zona)(basi_re) -> base_del_seme(zona)(basi_asso) se stesso_seme_sale e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_re.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_asso[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) and (len(_pila_da) > 1):
                    mosse.append(('inversione_re_asso', _i_da, _k, _i_a))
        return mosse

    def _applica_inversione_re_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_re[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_asso[_i_a].extend(_carte)
        return stato

    def _mosse_inversione_asso_re(self, stato) -> list:
        """Mosse legali: inversione_asso_re - base_del_seme(zona)(basi_asso) -> base_del_seme(zona)(basi_re) se scende_stesso_seme e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_asso.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) and (len(_pila_da) > 1):
                    mosse.append(('inversione_asso_re', _i_da, _k, _i_a))
        return mosse

    def _applica_inversione_asso_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_asso[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci_fila(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di tavolo."""
        if self.tallone:
            return [('distribuisci_fila', 'distribuisci', min(len(self.tallone), len(self.tavolo)), None)]
        return []

    def _applica_distribuisci_fila(self, stato, mossa):
        for _i in range(mossa[2]):
            self.tavolo[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_tavolo_base_asso(self._mosse_tavolo_base_asso(stato))
        mosse += self._ammesse_tavolo_base_re(self._mosse_tavolo_base_re(stato))
        mosse += self._ammesse_riempi_vuoto(self._mosse_riempi_vuoto(stato))
        mosse += self._mosse_inversione_re_asso(stato)
        mosse += self._mosse_inversione_asso_re(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_distribuisci_fila(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tavolo_base_asso':
            stato = self._applica_tavolo_base_asso(stato, mossa)
        elif tipo == 'tavolo_base_re':
            stato = self._applica_tavolo_base_re(stato, mossa)
        elif tipo == 'riempi_vuoto':
            stato = self._applica_riempi_vuoto(stato, mossa)
        elif tipo == 'inversione_re_asso':
            stato = self._applica_inversione_re_asso(stato, mossa)
        elif tipo == 'inversione_asso_re':
            stato = self._applica_inversione_asso_re(stato, mossa)
        elif tipo == 'distribuisci_fila':
            stato = self._applica_distribuisci_fila(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_asso': {_s: list(_p) for _s, _p in self.basi_asso.items()},
            'tavolo': [list(_p) for _p in self.tavolo],
            'basi_re': {_s: list(_p) for _s, _p in self.basi_re.items()},
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_asso = {_s: list(_p) for _s, _p in salvato['basi_asso'].items()}
        self.tavolo = [list(_p) for _p in salvato['tavolo']]
        self.basi_re = {_s: list(_p) for _s, _p in salvato['basi_re'].items()}
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.basi_asso.values()), tuple(map(tuple, self.tavolo)), tuple(tuple(_p) for _p in self.basi_re.values()), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_asso.values()) + sum(len(p) for p in self.basi_re.values()))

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

    engine = GameEngine(game_class=ParallelsWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Parallels_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 309, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.28), max(_sc, 0.92)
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

    # ── basi_asso (basi_seme) ──
    _basi_asso_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_asso_y0 = margin_y + int((90 - BB_Y) * _sy)
    _basi_asso_w, _basi_asso_h = int(40 * _sc), int(277 * _sc)
    _basi_asso_dx, _basi_asso_dy = max(_basi_asso_w // 4, CARD_W + 4), 0
    _basi_asso_nc, _basi_asso_dr = 4, 0   # una sola fila
    basi_asso_raw = data.get("basi_asso", {})
    _semi_ord_basi_asso = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_asso):
        _p = basi_asso_raw.get(_s, []) if isinstance(basi_asso_raw, dict) \
            else (basi_asso_raw[_i] if _i < len(basi_asso_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_asso_x0 + (_i % _basi_asso_nc) * _basi_asso_dx,
            "y":          _basi_asso_y0 + (_i // _basi_asso_nc) * _basi_asso_dr + _i * _basi_asso_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── tavolo (colonne) ──
    _tavolo_x0 = margin_x + int((44 - BB_X) * _sx)
    _tavolo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tavolo_w, _tavolo_h = int(230 * _sc), int(356 * _sc)
    _tavolo_dx, _tavolo_dy = max(_tavolo_w // 10, CARD_W + 4), 0
    _tavolo_nc, _tavolo_dr = 10, 0   # una sola fila
    tavolo_raw = data.get("tavolo", [])
    _tavolo_lst = tavolo_raw if isinstance(tavolo_raw, list) else []
    _tavolo_cop = data.get("tavolo_coperte", [0] * len(_tavolo_lst))
    _tavolo_sot = data.get("tavolo_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(10):
        _col = _tavolo_lst[_ci] if _ci < len(_tavolo_lst) else []
        _nc  = _tavolo_cop[_ci] if _ci < len(_tavolo_cop) else 0
        _ns  = _tavolo_sot[_ci] if _ci < len(_tavolo_sot) else 0
        _x   = _tavolo_x0 + (_ci % _tavolo_nc) * _tavolo_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _tavolo_y0 + (_ci // _tavolo_nc) * _tavolo_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _tavolo_y0 + (_ci // _tavolo_nc) * _tavolo_dr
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

    # ── basi_re (basi_seme) ──
    _basi_re_x0 = margin_x + int((281 - BB_X) * _sx)
    _basi_re_y0 = margin_y + int((90 - BB_Y) * _sy)
    _basi_re_w, _basi_re_h = int(40 * _sc), int(277 * _sc)
    _basi_re_dx, _basi_re_dy = max(_basi_re_w // 4, CARD_W + 4), 0
    _basi_re_nc, _basi_re_dr = 4, 0   # una sola fila
    basi_re_raw = data.get("basi_re", {})
    _semi_ord_basi_re = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_re):
        _p = basi_re_raw.get(_s, []) if isinstance(basi_re_raw, dict) \
            else (basi_re_raw[_i] if _i < len(basi_re_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_re_x0 + (_i % _basi_re_nc) * _basi_re_dx,
            "y":          _basi_re_y0 + (_i // _basi_re_nc) * _basi_re_dr + _i * _basi_re_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((281 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Di ogni colonna si giocano la carta più in alto e quella più in basso.", "Un posto liberato si riempie quando si vuole, in fondo alla colonna accorciata; la fila nuova si distribuisce solo quando non resta altro da fare, quindi a posti riempiti."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila di 10 carte (10 in tutto), fra la colonna delle basi con gli Assi e quella con i Re.\n- Carte coperte: nessuna.\n- Tallone: 86 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: la prima e l'ultima di ogni colonna e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si possono riempire dal tallone quando si vuole; la carta va in fondo alla colonna accorciata.\n- Uso del tallone: quando non ci sono altre mosse si aggiunge una fila di 10 carte scoperte sotto le altre.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: da quando ci sono tre file, le carte in mezzo a una colonna sono bloccate finché non si toglie una delle estreme.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila di 10 carte (10 in tutto), fra la colonna delle basi con gli Assi e quella con i Re.\n- Carte coperte: nessuna.\n- Tallone: 86 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: la prima e l'ultima di ogni colonna e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si possono riempire dal tallone quando si vuole; la carta va in fondo alla colonna accorciata.\n- Uso del tallone: quando non ci sono altre mosse si aggiunge una fila di 10 carte scoperte sotto le altre.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: da quando ci sono tre file, le carte in mezzo a una colonna sono bloccate finché non si toglie una delle estreme.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/British_Blockade", "regole_non_esprimibili": [], "titolo": "Parallels (British Blockade)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Un posto liberato si riempie quando si vuole, in fondo alla colonna accorciata; la fila nuova si distribuisce solo quando non resta altro da fare, quindi a posti riempiti.", "modifiche": [["q", "distribuisci_fila", "scelta"]], "frasi": [["Un posto liberato si riempie quando si vuole, in fondo alla colonna accorciata; la fila nuova si distribuisce solo quando non resta altro da fare, quindi a posti riempiti.", "Risposta «No»: la nuova fila si può distribuire in qualsiasi momento."]]}]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 277, "label": "Basi crescenti (Assi)", "nome": "basi_asso", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 12, "y": 90}, {"h": 356, "label": "Tavolo", "nome": "tavolo", "props": {"n": 10, "tipo_zona": "colonne"}, "tipo": "riga", "w": 230, "x": 44, "y": 12}, {"h": 277, "label": "Basi decrescenti (Re)", "nome": "basi_re", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 281, "y": 90}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 281, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_asso"}, {"carte": 1, "coperte": "nessuna", "schema": "re", "zona": "basi_re"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tavolo"}, {"carte": 86, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila di 10 carte (10 in tutto), fra la colonna delle basi con gli Assi e quella con i Re.\n- Carte coperte: nessuna.\n- Tallone: 86 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: la prima e l'ultima di ogni colonna e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si possono riempire dal tallone quando si vuole; la carta va in fondo alla colonna accorciata.\n- Uso del tallone: quando non ci sono altre mosse si aggiunge una fila di 10 carte scoperte sotto le altre.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: da quando ci sono tre file, le carte in mezzo a una colonna sono bloccate finché non si toglie una delle estreme.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Parallels_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_asso", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_base_asso", "op": "", "param": "| estremi"}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_base_re", "op": "", "param": "| estremi"}, {"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_vuoto", "op": "", "param": "| corta"}, {"a": "base_del_seme(zona)", "a_zona": "basi_asso", "condizione": "stesso_seme_sale", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_re", "effetto": "nessuno", "nome": "inversione_re_asso", "op": "e", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_asso", "effetto": "nessuno", "nome": "inversione_asso_re", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci_fila", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi crescenti (Assi)", "nome": "basi_asso", "tipo": "basi_seme"}, {"etichetta": "Tavolo", "n": 10, "nome": "tavolo", "tipo": "colonne"}, {"etichetta": "Basi decrescenti (Re)", "nome": "basi_re", "tipo": "basi_seme"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
