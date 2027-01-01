from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Six_By_Six_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 6 colonne da 6 carte (36 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 16 carte coperte.\n"
        "- Altre zone: 4 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle colonne in discesa per seme.\n"
        "- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n"
        "- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n"
        "- Uso del tallone: si dà una carta scoperta alla volta, sempre sulla prima colonna.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si può distribuire in qualsiasi momento.\n"
        "- Regole non applicate: mettere subito sulle basi gli Assi usciti nella prima distribuzione."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "prima",
                "tipo": "colonne",
                "etichetta": "Prima colonna",
                "n": 1
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 5
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Six_By_Six_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SixBySixWiz:
    """Logica di una singola partita a S_Six_By_Six_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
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
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.prima: list = [[] for _ in range(1)]  # 1 pile
        self.colonne: list = [[] for _ in range(5)]  # 5 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # prima: per_pila (6)
        for _i in range(len(self.prima)):
            self.prima[_i].extend(_carte[_pos:_pos + 6])
            _pos += 6
        # colonne: per_pila (6)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 6])
            _pos += 6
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
                    "type": "s_six_by_six_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "prima": [list(c) for c in getattr(self, "prima", [])],
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA prima_base           ogni_pila(zona)(prima) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA colonne_base         ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA colonne_colonne      sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE scende_stesso_seme o zona_vuota  PAR tutte  EFF nessuno
    # MOSSA prima_colonne        sequenza(zona)(prima) -> ogni_pila(zona)(colonne)  SE scende_stesso_seme o zona_vuota  PAR tutte  EFF nessuno
    # MOSSA colonne_prima        sequenza(zona)(colonne) -> ogni_pila(zona)(prima)  SE scende_stesso_seme o zona_vuota  PAR tutte  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(prima)  SE sempre  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se basi_complete(basi)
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

    def _mosse_prima_base(self, stato) -> list:
        """Mosse legali: prima_base - ogni_pila(zona)(prima) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.prima) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('prima_base', _i_da, _k, _i_a))
        return mosse

    def _applica_prima_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.prima[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_colonne_base(self, stato) -> list:
        """Mosse legali: colonne_base - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonne_base', _i_da, _k, _i_a))
        return mosse

    def _applica_colonne_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _ordinata_colonne_colonne(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) - 1) for _j in range(len(_s) - 1))

    def _mosse_colonne_colonne(self, stato) -> list:
        """Mosse legali: colonne_colonne - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se scende_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.colonne)
                     for _j in range(0, len(_p))
                     if self._ordinata_colonne_colonne(_p[_j:])]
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
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('colonne_colonne', _i_da, _k, _i_a))
        return mosse

    def _applica_colonne_colonne(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ordinata_prima_colonne(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) - 1) for _j in range(len(_s) - 1))

    def _mosse_prima_colonne(self, stato) -> list:
        """Mosse legali: prima_colonne - sequenza(zona)(prima) -> ogni_pila(zona)(colonne) se scende_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.prima)
                     for _j in range(0, len(_p))
                     if self._ordinata_prima_colonne(_p[_j:])]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('prima_colonne', _i_da, _k, _i_a))
        return mosse

    def _applica_prima_colonne(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.prima[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ordinata_colonne_prima(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) - 1) for _j in range(len(_s) - 1))

    def _mosse_colonne_prima(self, stato) -> list:
        """Mosse legali: colonne_prima - sequenza(zona)(colonne) -> ogni_pila(zona)(prima) se scende_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.colonne)
                     for _j in range(0, len(_p))
                     if self._ordinata_colonne_prima(_p[_j:])]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.prima))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('colonne_prima', _i_da, _k, _i_a))
        return mosse

    def _applica_colonne_prima(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.prima[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di prima."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.prima)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.prima[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_prima_base(stato)
        mosse += self._mosse_colonne_base(stato)
        mosse += self._mosse_colonne_colonne(stato)
        mosse += self._mosse_prima_colonne(stato)
        mosse += self._mosse_colonne_prima(stato)
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'prima_base':
            stato = self._applica_prima_base(stato, mossa)
        elif tipo == 'colonne_base':
            stato = self._applica_colonne_base(stato, mossa)
        elif tipo == 'colonne_colonne':
            stato = self._applica_colonne_colonne(stato, mossa)
        elif tipo == 'prima_colonne':
            stato = self._applica_prima_colonne(stato, mossa)
        elif tipo == 'colonne_prima':
            stato = self._applica_colonne_prima(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'prima': [list(_p) for _p in self.prima],
            'colonne': [list(_p) for _p in self.colonne],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.prima = [list(_p) for _p in salvato['prima']]
        self.colonne = [list(_p) for _p in salvato['colonne']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.prima)), tuple(map(tuple, self.colonne)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (all(len(b) == len(self.VALORI) for b in self.basi.values())) and not (not mosse_totali) and mosse_totali:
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
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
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
            if all(len(b) == len(self.VALORI) for b in self.basi.values()):  # vittoria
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
    engine = GameEngine(game_class=SixBySixWiz, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """Builder layout per S_Six_By_Six_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.47), max(_sc, 0.75)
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

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((145 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(162 * _sc), int(71 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", {})
    _semi_ord_basi = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi):
        _p = basi_raw.get(_s, []) if isinstance(basi_raw, dict) \
            else (basi_raw[_i] if _i < len(basi_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_x0 + (_i % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_i // _basi_nc) * _basi_dr + _i * _basi_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── prima (colonne) ──
    _prima_x0 = margin_x + int((12 - BB_X) * _sx)
    _prima_y0 = margin_y + int((108 - BB_Y) * _sy)
    _prima_w, _prima_h = int(49 * _sc), int(259 * _sc)
    _prima_dx, _prima_dy = max(_prima_w // 1, CARD_W + 4), 0
    _prima_nc, _prima_dr = 1, 0   # una sola fila
    prima_raw = data.get("prima", [])
    _prima_lst = prima_raw if isinstance(prima_raw, list) else []
    _prima_cop = data.get("prima_coperte", [0] * len(_prima_lst))
    _prima_sot = data.get("prima_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(1):
        _col = _prima_lst[_ci] if _ci < len(_prima_lst) else []
        _nc  = _prima_cop[_ci] if _ci < len(_prima_cop) else 0
        _ns  = _prima_sot[_ci] if _ci < len(_prima_sot) else 0
        _x   = _prima_x0 + (_ci % _prima_nc) * _prima_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _prima_y0 + (_ci // _prima_nc) * _prima_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _prima_y0 + (_ci // _prima_nc) * _prima_dr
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

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((61 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((108 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(246 * _sc), int(259 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 5, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 5, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(5):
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Gli Assi distribuiti nelle colonne restano dove sono e vanno sulle basi quando sono liberi. La pagina descrive anche la versione in cui vanno subito sulle basi e sono sostituiti dal tallone, ma avverte che non tutte le fonti la seguono.", "Il tallone si distribuisce una carta alla volta sulla prima colonna: la pagina non dice quante carte per volta.", "Si può distribuire in qualsiasi momento, anche con mosse disponibili o colonne vuote, e la carta va sulla prima colonna senza rispettare seme o ordine: la pagina non pone condizioni.", "Di una sequenza dello stesso seme si può spostare anche solo una parte, senza limite di carte.", "Le carte delle colonne sono tutte scoperte: la pagina non lo dice.", "Le carte sulle basi non tornano sulle colonne: la pagina non lo prevede.", "Sconfitta quando il tallone è finito e non ci sono più mosse utili: la pagina non la definisce."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 6 colonne da 6 carte (36 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 16 carte coperte.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si dà una carta scoperta alla volta, sempre sulla prima colonna.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: mettere subito sulle basi gli Assi usciti nella prima distribuzione.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 6 colonne da 6 carte (36 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 16 carte coperte.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si dà una carta scoperta alla volta, sempre sulla prima colonna.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: mettere subito sulle basi gli Assi usciti nella prima distribuzione.", "fonte": "https://en.wikipedia.org/wiki/Six_By_Six", "regole_non_esprimibili": ["Variante facoltativa, non seguita da tutte le fonti: gli Assi usciti nella distribuzione iniziale vanno subito sulle basi e sono sostituiti da altre carte del tallone."], "titolo": "Six By Six", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte sulle basi non tornano sulle colonne: la pagina non lo prevede.", "modifiche": [["cp", "colonne_colonne", "riporta_basi", {"da": "base_del_seme(zona)", "da_zona": "basi", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non tornano sulle colonne: la pagina non lo prevede.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Si può distribuire in qualsiasi momento, anche con mosse disponibili o colonne vuote, e la carta va sulla prima colonna senza rispettare seme o ordine: la pagina non pone condizioni.", "modifiche": [["q", "distribuisci", "ripiego"]], "frasi": [["Si può distribuire in qualsiasi momento, anche con mosse disponibili o colonne vuote, e la carta va sulla prima colonna senza rispettare seme o ordine: la pagina non pone condizioni.", "Risposta «No»: si distribuisce solo quando non ci sono altre mosse."]]}, {"assunzione": "Di una sequenza dello stesso seme si può spostare anche solo una parte, senza limite di carte.", "modifiche": [["m", "colonne_colonne", {"da": "ogni_pila(zona)"}], ["m", "prima_colonne", {"da": "ogni_pila(zona)"}], ["m", "colonne_prima", {"da": "ogni_pila(zona)"}]], "frasi": [["Di una sequenza dello stesso seme si può spostare anche solo una parte, senza limite di carte.", "Risposta «No»: di una sequenza si sposta solo la carta in cima."]]}, {"assunzione": "Le carte delle colonne sono tutte scoperte: la pagina non lo dice.", "modifiche": [["d", "prima", {"coperte": "tranne_ultima"}], ["d", "colonne", {"coperte": "tranne_ultima"}]], "frasi": [["Le carte delle colonne sono tutte scoperte: la pagina non lo dice.", "Risposta «No»: solo l'ultima carta di ogni pila è scoperta."]]}], "note": ["Sconfitta quando il tallone è finito e non ci sono più mosse utili: la pagina non la definisce."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 162, "x": 145, "y": 12}, {"h": 259, "label": "Prima colonna", "nome": "prima", "props": {"n": 1, "tipo_zona": "colonne"}, "tipo": "riga", "w": 49, "x": 12, "y": 108}, {"h": 259, "label": "Colonne", "nome": "colonne", "props": {"n": 5, "tipo_zona": "colonne"}, "tipo": "riga", "w": 246, "x": 61, "y": 108}], "distrib": [{"carte": 6, "coperte": "nessuna", "schema": "per_pila", "zona": "prima"}, {"carte": 6, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 16, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 6 colonne da 6 carte (36 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 16 carte coperte.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si dà una carta scoperta alla volta, sempre sulla prima colonna.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: mettere subito sulle basi gli Assi usciti nella prima distribuzione.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Six_By_Six_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "prima", "effetto": "nessuno", "nome": "prima_base", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonne_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonne_colonne", "op": "o", "param": "tutte"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "sequenza(zona)", "da_zona": "prima", "effetto": "nessuno", "nome": "prima_colonne", "op": "o", "param": "tutte"}, {"a": "ogni_pila(zona)", "a_zona": "prima", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonne_prima", "op": "o", "param": "tutte"}, {"a": "ogni_pila(zona)", "a_zona": "prima", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "Prima colonna", "n": 1, "nome": "prima", "tipo": "colonne"}, {"etichetta": "Colonne", "n": 5, "nome": "colonne", "tipo": "colonne"}]}
