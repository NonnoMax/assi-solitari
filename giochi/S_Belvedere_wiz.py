from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c']  # semi delle carte del mazzo
N_MAZZI = 4  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Belvedere_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 mazzetti da 3 carte (24 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 24 carte coperte.\n"
        "- Altre zone: 3 pile di riserva da una carta; 4 basi, la prima con un Asso.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto e l'ultima di ogni pila di riserva.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n"
        "- Spostamenti: sui mazzetti in discesa, di qualsiasi seme, dagli altri mazzetti e dalla riserva.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: i mazzetti vuoti non si riempiono; le pile di riserva ricevono carte solo dal tallone.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni pila di riserva, anche se è vuoto.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: prima di cominciare, i Re vanno in fondo al loro mazzetto.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; i semi non contano, quindi il programma usa solo carte di cuori.\n"
        "- Regole non applicate: non applicabile."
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
                "nome": "riserve",
                "tipo": "griglia",
                "etichetta": "Riserve",
                "n": 3
            },
            {
                "nome": "base_iniziale",
                "tipo": "griglia",
                "etichetta": "Prima base",
                "n": 1
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 3
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Mazzetti",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Belvedere_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BelvedereWiz:
    """Logica di una singola partita a S_Belvedere_wiz."""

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
        self.riserve: list = [[] for _ in range(3)]  # 3 pile
        self.base_iniziale: list = [[] for _ in range(1)]  # 1 pile
        self.basi: list = [[] for _ in range(3)]  # 3 pile
        self.colonne: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # base_iniziale: assi (1)
        self._assi_aggiunti = 0  # assi che il mazzo non ha (mazzo senza assi)
        for _i, _p in enumerate(self.base_iniziale):  # un asso per pila, semi a giro
            _s = self.SEMI[_i % len(self.SEMI)]
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
            else:
                _asso = (self.VALORI[0], _s)  # mazzo senza assi: l'asso si aggiunge
                self._assi_aggiunti += 1
            _p.append(_asso)
        # colonne: per_pila (3)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 3])
            _pos += 3
        # colonne: in_fondo (1)
        for _p in self.colonne:  # ordinamento stabile: False viene prima
            _p.sort(key=lambda _c: _c[0] not in ('K',))
        # riserve: per_pila (1)
        for _i in range(len(self.riserve)):
            self.riserve[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_belvedere_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "riserve": [list(c) for c in getattr(self, "riserve", [])],
                        "base_iniziale": [list(c) for c in getattr(self, "base_iniziale", [])],
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_prima_base   ogni_pila(zona)(colonne) -> ogni_pila(zona)(base_iniziale)  SE stesso_seme_sale  EFF nessuno
    # MOSSA colonna_base         ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riserva_prima_base   ogni_pila(zona)(riserve) -> ogni_pila(zona)(base_iniziale)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_base         ogni_pila(zona)(riserve) -> ogni_pila(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riserva_colonna      ogni_pila(zona)(riserve) -> ogni_pila(zona)(colonne)  SE scende  EFF nessuno
    # MOSSA colonna_colonna      ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE scende  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(riserve)  SE sempre  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se tutte_zone_vuote()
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

    def _mosse_colonna_prima_base(self, stato) -> list:
        """Mosse legali: colonna_prima_base - ogni_pila(zona)(colonne) -> ogni_pila(zona)(base_iniziale) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.base_iniziale))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('colonna_prima_base', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_prima_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base_iniziale[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base(self, stato) -> list:
        """Mosse legali: colonna_base - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_prima_base(self, stato) -> list:
        """Mosse legali: riserva_prima_base - ogni_pila(zona)(riserve) -> ogni_pila(zona)(base_iniziale) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.base_iniziale))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_prima_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_prima_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base_iniziale[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base(self, stato) -> list:
        """Mosse legali: riserva_base - ogni_pila(zona)(riserve) -> ogni_pila(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riserva_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_colonna(self, stato) -> list:
        """Mosse legali: riserva_colonna - ogni_pila(zona)(riserve) -> ogni_pila(zona)(colonne) se scende"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('riserva_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_colonna(self, stato) -> list:
        """Mosse legali: colonna_colonna - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se scende"""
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
                if _a_carta is not None and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('colonna_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di riserve."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.riserve)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.riserve[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_colonna_prima_base(stato)
        mosse += self._mosse_colonna_base(stato)
        mosse += self._mosse_riserva_prima_base(stato)
        mosse += self._mosse_riserva_base(stato)
        mosse += self._mosse_riserva_colonna(stato)
        mosse += self._mosse_colonna_colonna(stato)
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_prima_base':
            stato = self._applica_colonna_prima_base(stato, mossa)
        elif tipo == 'colonna_base':
            stato = self._applica_colonna_base(stato, mossa)
        elif tipo == 'riserva_prima_base':
            stato = self._applica_riserva_prima_base(stato, mossa)
        elif tipo == 'riserva_base':
            stato = self._applica_riserva_base(stato, mossa)
        elif tipo == 'riserva_colonna':
            stato = self._applica_riserva_colonna(stato, mossa)
        elif tipo == 'colonna_colonna':
            stato = self._applica_colonna_colonna(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'riserve': [list(_p) for _p in self.riserve],
            'base_iniziale': [list(_p) for _p in self.base_iniziale],
            'basi': [list(_p) for _p in self.basi],
            'colonne': [list(_p) for _p in self.colonne],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.riserve = [list(_p) for _p in salvato['riserve']]
        self.base_iniziale = [list(_p) for _p in salvato['base_iniziale']]
        self.basi = [list(_p) for _p in salvato['basi']]
        self.colonne = [list(_p) for _p in salvato['colonne']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.riserve)), tuple(map(tuple, self.base_iniziale)), tuple(map(tuple, self.basi)), tuple(map(tuple, self.colonne)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.base_iniziale) - self._assi_aggiunti)

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(colonne,riserve,tallone)."""
        return sum(len(_p) for _p in self.colonne) + sum(len(_p) for _p in self.riserve) + len(self.tallone)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not ((not self.tallone and not any(self.riserve) and not any(self.base_iniziale) and not any(self.basi) and not any(self.colonne))) and not (not mosse_totali) and mosse_totali:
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
                if _sotto is not None and self._rango(_su) == self._rango(_sotto) - 1:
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
            if (not self.tallone and not any(self.riserve) and not any(self.base_iniziale) and not any(self.basi) and not any(self.colonne)):  # vittoria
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

    engine = GameEngine(game_class=BelvedereWiz, semi=SEMI_USATI, valori=valori)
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
    """Builder layout per S_Belvedere_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 337
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.49), max(_sc, 2.27)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(77 * _sc)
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

    # ── riserve (griglia) ──
    _riserve_x0 = margin_x + int((49 - BB_X) * _sx)
    _riserve_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserve_w, _riserve_h = int(111 * _sc), int(77 * _sc)
    _riserve_dx, _riserve_dy = max(_riserve_w // 3, CARD_W + 4), 0
    _riserve_nc, _riserve_dr = 3, 0   # una sola fila
    riserve_raw = data.get("riserve", [])
    _riserve_lst = riserve_raw if isinstance(riserve_raw, list) else []
    for _ci in range(3):
        _col = _riserve_lst[_ci] if _ci < len(_riserve_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riserve_x0 + (_ci % _riserve_nc) * _riserve_dx,
            "y":          _riserve_y0 + (_ci // _riserve_nc) * _riserve_dr + _ci * _riserve_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── base_iniziale (griglia) ──
    _base_iniziale_x0 = margin_x + int((160 - BB_X) * _sx)
    _base_iniziale_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base_iniziale_w, _base_iniziale_h = int(40 * _sc), int(77 * _sc)
    _base_iniziale_nc = 4   # pile per riga
    _base_iniziale_dx, _base_iniziale_dy = max(_base_iniziale_w // _base_iniziale_nc, CARD_W + 4), 0
    _base_iniziale_dr = max(_base_iniziale_h // 3, CARD_H + 4)   # passo tra le righe
    base_iniziale_raw = data.get("base_iniziale", [])
    _base_iniziale_lst = base_iniziale_raw if isinstance(base_iniziale_raw, list) else []
    for _ci in range(1):
        _col = _base_iniziale_lst[_ci] if _ci < len(_base_iniziale_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _base_iniziale_x0 + (_ci % _base_iniziale_nc) * _base_iniziale_dx,
            "y":          _base_iniziale_y0 + (_ci // _base_iniziale_nc) * _base_iniziale_dr + _ci * _base_iniziale_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((197 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(111 * _sc), int(77 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 3, CARD_W + 4), 0
    _basi_nc, _basi_dr = 3, 0   # una sola fila
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(3):
        _col = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_x0 + (_ci % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_ci // _basi_nc) * _basi_dr + _ci * _basi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((100 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(296 * _sc), int(249 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Poiché i semi non contano né sulle basi né sui mazzetti, il mazzo è reso con 4 serie di cuori: così «stesso_seme_sale» equivale a salire con qualsiasi seme.", "Le basi sono zone a griglia, divise in «prima base» (con l'Asso iniziale) e altre 3 basi, per distribuire un solo Asso all'inizio.", "L'Asso iniziale si toglie prima di distribuire; restano 24 carte nei mazzetti, 3 nelle riserve e 24 nel tallone.", "Le 3 carte sotto i mazzetti che l'articolo chiama basi delle riserve sono la prima carta scoperta di ciascuna pila di riserva.", "Sulle pile di riserva non si possono spostare carte: ricevono solo quelle del tallone.", "Le carte sulle basi non tornano in gioco.", "Il tallone si usa una volta sola: l'articolo non prevede di ridistribuirlo.", "La vittoria richiede che mazzetti, riserve e tallone siano vuoti."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 3 carte (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: 3 pile di riserva da una carta; 4 basi, la prima con un Asso.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: sui mazzetti in discesa, di qualsiasi seme, dagli altri mazzetti e dalla riserva.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i mazzetti vuoti non si riempiono; le pile di riserva ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila di riserva, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: prima di cominciare, i Re vanno in fondo al loro mazzetto.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 3 carte (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: 3 pile di riserva da una carta; 4 basi, la prima con un Asso.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: sui mazzetti in discesa, di qualsiasi seme, dagli altri mazzetti e dalla riserva.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i mazzetti vuoti non si riempiono; le pile di riserva ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila di riserva, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: prima di cominciare, i Re vanno in fondo al loro mazzetto.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Bristol_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Belvedere", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte sulle basi non tornano in gioco.", "modifiche": [["cp", "colonna_colonna", "riporta_base_iniziale", {"da": "base_del_seme(zona)", "da_zona": "base_iniziale", "effetto": "nessuno"}], ["cp", "riporta_base_iniziale", "riporta_basi", {"da": "base_del_seme(zona)", "da_zona": "basi", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non tornano in gioco.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Sulle pile di riserva non si possono spostare carte: ricevono solo quelle del tallone.", "modifiche": [["cp", "colonna_colonna", "colonna_colonna_su_riserva", {"a_zona": "riserve"}]], "frasi": [["Sulle pile di riserva non si possono spostare carte: ricevono solo quelle del tallone.", "Risposta «No»: sulle pile di riserva si possono posare carte in discesa."]]}], "note": ["Il tallone si usa una volta sola: l'articolo non prevede di ridistribuirlo.", "L'Asso iniziale si toglie prima di distribuire; restano 24 carte nei mazzetti, 3 nelle riserve e 24 nel tallone.", "La vittoria richiede che mazzetti, riserve e tallone siano vuoti.", "Le 3 carte sotto i mazzetti che l'articolo chiama basi delle riserve sono la prima carta scoperta di ciascuna pila di riserva.", "Le basi sono zone a griglia, divise in «prima base» (con l'Asso iniziale) e altre 3 basi, per distribuire un solo Asso all'inizio.", "Poiché i semi non contano né sulle basi né sui mazzetti, il mazzo è reso con 4 serie di cuori: così «stesso_seme_sale» equivale a salire con qualsiasi seme."]}, "builder_originale": null, "designer": [{"h": 77, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 77, "label": "Riserve", "nome": "riserve", "props": {"n": 3, "tipo_zona": "griglia"}, "tipo": "riga", "w": 111, "x": 49, "y": 12}, {"h": 77, "label": "Prima base", "nome": "base_iniziale", "props": {"n": 1, "n_cols": 4, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 40, "x": 160, "y": 12}, {"h": 77, "label": "Basi", "nome": "basi", "props": {"n": 3, "tipo_zona": "griglia"}, "tipo": "riga", "w": 111, "x": 197, "y": 12}, {"h": 249, "label": "Mazzetti", "nome": "colonne", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 100}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "base_iniziale"}, {"carte": 3, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 1, "coperte": "nessuna", "scelte": "K", "schema": "in_fondo", "zona": "colonne"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserve"}, {"carte": 24, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "tutte_zone_vuote", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 3 carte (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: 3 pile di riserva da una carta; 4 basi, la prima con un Asso.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: sui mazzetti in discesa, di qualsiasi seme, dagli altri mazzetti e dalla riserva.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i mazzetti vuoti non si riempiono; le pile di riserva ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila di riserva, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: prima di cominciare, i Re vanno in fondo al loro mazzetto.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 4, "nome": "S_Belvedere_wiz", "risultato": "carte_in(colonne,riserve,tallone)", "semi": "c", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "base_iniziale", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_prima_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "base_iniziale", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "nessuno", "nome": "riserva_prima_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "nessuno", "nome": "riserva_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "nessuno", "nome": "riserva_colonna", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_colonna", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserve", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Riserve", "n": 3, "nome": "riserve", "tipo": "griglia"}, {"etichetta": "Prima base", "n": 1, "nome": "base_iniziale", "tipo": "griglia"}, {"etichetta": "Basi", "n": 3, "nome": "basi", "tipo": "griglia"}, {"etichetta": "Mazzetti", "n": 8, "nome": "colonne", "tipo": "colonne"}]}
