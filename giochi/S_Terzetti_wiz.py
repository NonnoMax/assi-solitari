from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Terzetti_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dal 6 in salita fino al Fante; dal 5 in discesa fino all'Asso e poi al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una pila aperta da una Donna; ogni altra Donna ne apre una nuova, fino a 8.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 103 carte coperte.\n"
        "- Altre zone: 16 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata e, finito il tallone, l'ultima di ogni pila.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 16, di qualsiasi seme: 8 dal 6 in salita fino al Fante e 8 dal 5 in discesa fino al Re; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata, se non va su una base, va in fondo all'ultima pila aperta.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: finito il tallone, su una Donna rimasta sola va l'ultima carta di un'altra pila.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 16 basi sono complete e restano solo le 8 Donne.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi, senza contare le Donne (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: portare una carta sulle basi non è obbligatorio.\n"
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
                "nome": "basi6",
                "tipo": "griglia",
                "etichetta": "Basi dei 6 (salgono fino al J)",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "basi5",
                "tipo": "griglia",
                "etichetta": "Basi dei 5 (scendono fino al K)",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "pile_q",
                "tipo": "colonne",
                "etichetta": "Donne e pile di scarto",
                "n": 8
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
    "id": "analizzatore/S_Terzetti_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class TerzettiWiz:
    """Logica di una singola partita a S_Terzetti_wiz."""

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
        self.basi6: list = [[] for _ in range(8)]  # 8 pile
        self.basi5: list = [[] for _ in range(8)]  # 8 pile
        self.pile_q: list = [[] for _ in range(8)]  # 8 pile
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # pile_q: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('Q', '', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.pile_q[_i % len(self.pile_q)].append(_c)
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
                    "type": "s_terzetti_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi6": [list(c) for c in getattr(self, "basi6", [])],
                        "basi5": [list(c) for c in getattr(self, "basi5", [])],
                        "pile_q": [list(c) for c in getattr(self, "pile_q", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tallone_base6        cima(zona)(tallone) -> ogni_pila(zona)(basi6)  SE costruzione o prima_pila_vuota  PAR sale,base:6,fino:J  EFF nessuno
    # MOSSA tallone_base5        cima(zona)(tallone) -> ogni_pila(zona)(basi5)  SE costruzione o prima_pila_vuota  PAR scende,giro,base:5,fino:K  EFF nessuno
    # MOSSA pila_base6           ogni_pila(zona)(pile_q) -> ogni_pila(zona)(basi6)  SE costruzione o prima_pila_vuota  PAR sale,base:6,fino:J  EFF nessuno
    # MOSSA pila_base5           ogni_pila(zona)(pile_q) -> ogni_pila(zona)(basi5)  SE costruzione o prima_pila_vuota  PAR scende,giro,base:5,fino:K  EFF nessuno
    # MOSSA tallone_pile         cima(zona)(tallone) -> ogni_pila(zona)(pile_q)  SE apre_o_continua  PAR Q  EFF nessuno
    # MOSSA sposta_su_q_libera   ogni_pila(zona)(pile_q) -> ogni_pila(zona)(pile_q)  SE solo_carta_di_partenza  EFF nessuno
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

    def _mosse_tallone_base6(self, stato) -> list:
        """Mosse legali: tallone_base6 - cima(zona)(tallone) -> ogni_pila(zona)(basi6) se costruzione o prima_pila_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi6))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'J' and _pila_a[0][0] == '6') or (_a_carta is None and all(self.basi6[:_i_a])):
                    mosse.append(('tallone_base6', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_base6(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi6[_i_a].extend(_carte)
        return stato

    def _ammesse_tallone_base6(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.basi6[_m[3]]) or self.tallone[-_m[2]][0] == '6')]

    def _mosse_tallone_base5(self, stato) -> list:
        """Mosse legali: tallone_base5 - cima(zona)(tallone) -> ogni_pila(zona)(basi5) se costruzione o prima_pila_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi5))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1 and _a_carta[0] != 'K' and _pila_a[0][0] == '5') or (_a_carta is None and all(self.basi5[:_i_a])):
                    mosse.append(('tallone_base5', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_base5(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi5[_i_a].extend(_carte)
        return stato

    def _ammesse_tallone_base5(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.basi5[_m[3]]) or self.tallone[-_m[2]][0] == '5')]

    def _mosse_pila_base6(self, stato) -> list:
        """Mosse legali: pila_base6 - ogni_pila(zona)(pile_q) -> ogni_pila(zona)(basi6) se costruzione o prima_pila_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile_q) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi6))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'J' and _pila_a[0][0] == '6') or (_a_carta is None and all(self.basi6[:_i_a])):
                    mosse.append(('pila_base6', _i_da, _k, _i_a))
        return mosse

    def _applica_pila_base6(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile_q[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi6[_i_a].extend(_carte)
        return stato

    def _ammesse_pila_base6(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return [_m for _m in mosse
                if (bool(self.basi6[_m[3]]) or self.pile_q[_m[1]][-_m[2]][0] == '6')]

    def _mosse_pila_base5(self, stato) -> list:
        """Mosse legali: pila_base5 - ogni_pila(zona)(pile_q) -> ogni_pila(zona)(basi5) se costruzione o prima_pila_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile_q) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi5))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1 and _a_carta[0] != 'K' and _pila_a[0][0] == '5') or (_a_carta is None and all(self.basi5[:_i_a])):
                    mosse.append(('pila_base5', _i_da, _k, _i_a))
        return mosse

    def _applica_pila_base5(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile_q[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi5[_i_a].extend(_carte)
        return stato

    def _ammesse_pila_base5(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return [_m for _m in mosse
                if (bool(self.basi5[_m[3]]) or self.pile_q[_m[1]][-_m[2]][0] == '5')]

    def _mosse_tallone_pile(self, stato) -> list:
        """Mosse legali: tallone_pile - cima(zona)(tallone) -> ogni_pila(zona)(pile_q) se apre_o_continua"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pile_q))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if ((all(self.pile_q[:_i_a]) if _a_carta is None else False) if _da_carta[0] == 'Q' else (_a_carta is not None and not any(self.pile_q[_i_a + 1:]))):
                    mosse.append(('tallone_pile', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_pile(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pile_q[_i_a].extend(_carte)
        return stato

    def _mosse_sposta_su_q_libera(self, stato) -> list:
        """Mosse legali: sposta_su_q_libera - ogni_pila(zona)(pile_q) -> ogni_pila(zona)(pile_q) se solo_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile_q) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pile_q))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and len(_pila_a) == 1:
                    mosse.append(('sposta_su_q_libera', _i_da, _k, _i_a))
        return mosse

    def _applica_sposta_su_q_libera(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile_q[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pile_q[_i_a].extend(_carte)
        return stato

    def _ammesse_sposta_su_q_libera(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return [_m for _m in mosse
                if len(self.pile_q[_m[1]]) >= 2]

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_tallone_base6(self._mosse_tallone_base6(stato))
        mosse += self._ammesse_tallone_base5(self._mosse_tallone_base5(stato))
        mosse += self._ammesse_pila_base6(self._mosse_pila_base6(stato))
        mosse += self._ammesse_pila_base5(self._mosse_pila_base5(stato))
        mosse += self._mosse_tallone_pile(stato)
        mosse += self._ammesse_sposta_su_q_libera(self._mosse_sposta_su_q_libera(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tallone_base6':
            stato = self._applica_tallone_base6(stato, mossa)
        elif tipo == 'tallone_base5':
            stato = self._applica_tallone_base5(stato, mossa)
        elif tipo == 'pila_base6':
            stato = self._applica_pila_base6(stato, mossa)
        elif tipo == 'pila_base5':
            stato = self._applica_pila_base5(stato, mossa)
        elif tipo == 'tallone_pile':
            stato = self._applica_tallone_pile(stato, mossa)
        elif tipo == 'sposta_su_q_libera':
            stato = self._applica_sposta_su_q_libera(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi6': [list(_p) for _p in self.basi6],
            'basi5': [list(_p) for _p in self.basi5],
            'pile_q': [list(_p) for _p in self.pile_q],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi6 = [list(_p) for _p in salvato['basi6']]
        self.basi5 = [list(_p) for _p in salvato['basi5']]
        self.pile_q = [list(_p) for _p in salvato['pile_q']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.basi6)), tuple(map(tuple, self.basi5)), tuple(map(tuple, self.pile_q)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi6) + sum(len(p) for p in self.basi5))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste - 8."""
        return max(0, self._carte_rimaste() - 8)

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

    engine = GameEngine(game_class=TerzettiWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Terzetti_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 16, 8, 296, 298
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.8), max(_sc, 0.6)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((16 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((8 - BB_Y) * _sy)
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

    # ── basi6 (griglia) ──
    _basi6_x0 = margin_x + int((56 - BB_X) * _sx)
    _basi6_y0 = margin_y + int((8 - BB_Y) * _sy)
    _basi6_w, _basi6_h = int(207 * _sc), int(71 * _sc)
    _basi6_dx, _basi6_dy = max(_basi6_w // 8, CARD_W + 4), 0
    _basi6_nc, _basi6_dr = 8, 0   # una sola fila
    basi6_raw = data.get("basi6", [])
    _basi6_lst = basi6_raw if isinstance(basi6_raw, list) else []
    for _ci in range(8):
        _col = _basi6_lst[_ci] if _ci < len(_basi6_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi6_x0 + (_ci % _basi6_nc) * _basi6_dx,
            "y":          _basi6_y0 + (_ci // _basi6_nc) * _basi6_dr + _ci * _basi6_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi5 (griglia) ──
    _basi5_x0 = margin_x + int((56 - BB_X) * _sx)
    _basi5_y0 = margin_y + int((64 - BB_Y) * _sy)
    _basi5_w, _basi5_h = int(207 * _sc), int(71 * _sc)
    _basi5_dx, _basi5_dy = max(_basi5_w // 8, CARD_W + 4), 0
    _basi5_nc, _basi5_dr = 8, 0   # una sola fila
    basi5_raw = data.get("basi5", [])
    _basi5_lst = basi5_raw if isinstance(basi5_raw, list) else []
    for _ci in range(8):
        _col = _basi5_lst[_ci] if _ci < len(_basi5_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi5_x0 + (_ci % _basi5_nc) * _basi5_dx,
            "y":          _basi5_y0 + (_ci // _basi5_nc) * _basi5_dr + _ci * _basi5_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── pile_q (colonne) ──
    _pile_q_x0 = margin_x + int((16 - BB_X) * _sx)
    _pile_q_y0 = margin_y + int((128 - BB_Y) * _sy)
    _pile_q_w, _pile_q_h = int(296 * _sc), int(178 * _sc)
    _pile_q_dx, _pile_q_dy = max(_pile_q_w // 8, CARD_W + 4), 0
    _pile_q_nc, _pile_q_dr = 8, 0   # una sola fila
    pile_q_raw = data.get("pile_q", [])
    _pile_q_lst = pile_q_raw if isinstance(pile_q_raw, list) else []
    _pile_q_cop = data.get("pile_q_coperte", [0] * len(_pile_q_lst))
    _pile_q_sot = data.get("pile_q_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _pile_q_lst[_ci] if _ci < len(_pile_q_lst) else []
        _nc  = _pile_q_cop[_ci] if _ci < len(_pile_q_cop) else 0
        _ns  = _pile_q_sot[_ci] if _ci < len(_pile_q_sot) else 0
        _x   = _pile_q_x0 + (_ci % _pile_q_nc) * _pile_q_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _pile_q_y0 + (_ci // _pile_q_nc) * _pile_q_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _pile_q_y0 + (_ci // _pile_q_nc) * _pile_q_dr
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
    _rimaste_x0 = margin_x + int((272 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((8 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(24 * _sc), int(40 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le 8 Donne restano sul tavolo anche a partita vinta: il risultato è «carte_rimaste - 8» e la vittoria è risultato zero. La pagina dice solo «sequenze completate».", "Le basi dei 6 e dei 5 sono due zone da 8 posti, senza distinzione di seme. Una base si apre solo con un 6 (o un 5), qualunque sia il seme, e la 'costruzione' con 'base:6' / 'base:5' è l'approssimazione più vicina.", "Le basi dei 6 si chiudono al J e quelle dei 5 al K, mai alla Donna, perché le Donne sono le pile di scarto (la pagina indica 6…J e 5…K).", "Le carte delle pile possono salire sulle basi solo a tallone finito, perché la pagina fa riprendere il gioco a tallone esaurito. Durante la pesca contano solo la carta girata e le basi.", "Nella mossa verso una Donna libera la sorgente può essere anche una Donna sola (inutile e innocua), perché il formato non distingue la carta sovrastante da una Donna ferma sulla sua pila.", "Il testo non dice se una carta girata che può andare su una base debba andarci per forza: la pagina dice 'immediatamente', quindi la mossa verso le basi viene prima di quella verso le Donne.", "Sconfitta: nessuna mossa possibile (per la pagina, quando le Donne sono coperte con le sequenze ancora incomplete)."], "avvisi": ["«apre_o_continua» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE.", "«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 6 in salita fino al Fante; dal 5 in discesa fino all'Asso e poi al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una pila aperta da una Donna; ogni altra Donna ne apre una nuova, fino a 8.\n- Carte coperte: nessuna.\n- Tallone: 103 carte coperte.\n- Altre zone: 16 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e, finito il tallone, l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 16, di qualsiasi seme: 8 dal 6 in salita fino al Fante e 8 dal 5 in discesa fino al Re; le carte non tornano indietro.\n- Spostamenti: la carta girata, se non va su una base, va in fondo all'ultima pila aperta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: finito il tallone, su una Donna rimasta sola va l'ultima carta di un'altra pila.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 16 basi sono complete e restano solo le 8 Donne.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi, senza contare le Donne (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 6 in salita fino al Fante; dal 5 in discesa fino all'Asso e poi al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una pila aperta da una Donna; ogni altra Donna ne apre una nuova, fino a 8.\n- Carte coperte: nessuna.\n- Tallone: 103 carte coperte.\n- Altre zone: 16 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e, finito il tallone, l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 16, di qualsiasi seme: 8 dal 6 in salita fino al Fante e 8 dal 5 in discesa fino al Re; le carte non tornano indietro.\n- Spostamenti: la carta girata, se non va su una base, va in fondo all'ultima pila aperta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: finito il tallone, su una Donna rimasta sola va l'ultima carta di un'altra pila.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 16 basi sono complete e restano solo le 8 Donne.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi, senza contare le Donne (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Terzetti", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte delle pile possono salire sulle basi solo a tallone finito, perché la pagina fa riprendere il gioco a tallone esaurito. Durante la pesca contano solo la carta girata e le basi.", "modifiche": [["-v", "pila_base6", "vuote"], ["-v", "pila_base5", "vuote"]], "frasi": [["Le carte delle pile possono salire sulle basi solo a tallone finito, perché la pagina fa riprendere il gioco a tallone esaurito. Durante la pesca contano solo la carta girata e le basi.", "Risposta «No»: le carte delle pile salgono sulle basi anche durante la pesca."]]}], "note": ["Nella mossa verso una Donna libera la sorgente può essere anche una Donna sola (inutile e innocua), perché il formato non distingue la carta sovrastante da una Donna ferma sulla sua pila."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 16, "y": 8}, {"h": 71, "label": "Basi dei 6 (salgono fino al J)", "nome": "basi6", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 207, "x": 56, "y": 8}, {"h": 71, "label": "Basi dei 5 (scendono fino al K)", "nome": "basi5", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 207, "x": 56, "y": 64}, {"h": 178, "label": "Donne e pile di scarto", "nome": "pile_q", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 16, "y": 128}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 24, "x": 272, "y": 8}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "Q:*", "schema": "scelte", "zona": "pile_q"}, {"carte": 103, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 6 in salita fino al Fante; dal 5 in discesa fino all'Asso e poi al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una pila aperta da una Donna; ogni altra Donna ne apre una nuova, fino a 8.\n- Carte coperte: nessuna.\n- Tallone: 103 carte coperte.\n- Altre zone: 16 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e, finito il tallone, l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 16, di qualsiasi seme: 8 dal 6 in salita fino al Fante e 8 dal 5 in discesa fino al Re; le carte non tornano indietro.\n- Spostamenti: la carta girata, se non va su una base, va in fondo all'ultima pila aperta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: finito il tallone, su una Donna rimasta sola va l'ultima carta di un'altra pila.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 16 basi sono complete e restano solo le 8 Donne.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi, senza contare le Donne (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Terzetti_wiz", "risultato": "carte_rimaste - 8", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi6", "condizione": "costruzione", "condizione2": "prima_pila_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_base6", "op": "o", "param": "sale,base:6,fino:J | apre_con:6"}, {"a": "ogni_pila(zona)", "a_zona": "basi5", "condizione": "costruzione", "condizione2": "prima_pila_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_base5", "op": "o", "param": "scende,giro,base:5,fino:K | apre_con:5"}, {"a": "ogni_pila(zona)", "a_zona": "basi6", "condizione": "costruzione", "condizione2": "prima_pila_vuota", "da": "ogni_pila(zona)", "da_zona": "pile_q", "effetto": "nessuno", "nome": "pila_base6", "op": "o", "param": "sale,base:6,fino:J | vuote:tallone, apre_con:6"}, {"a": "ogni_pila(zona)", "a_zona": "basi5", "condizione": "costruzione", "condizione2": "prima_pila_vuota", "da": "ogni_pila(zona)", "da_zona": "pile_q", "effetto": "nessuno", "nome": "pila_base5", "op": "o", "param": "scende,giro,base:5,fino:K | vuote:tallone, apre_con:5"}, {"a": "ogni_pila(zona)", "a_zona": "pile_q", "condizione": "apre_o_continua", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_pile", "op": "", "param": "Q"}, {"a": "ogni_pila(zona)", "a_zona": "pile_q", "condizione": "solo_carta_di_partenza", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile_q", "effetto": "nessuno", "nome": "sposta_su_q_libera", "op": "", "param": "| vuote:tallone, da_min:2"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi dei 6 (salgono fino al J)", "n": 8, "nome": "basi6", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi dei 5 (scendono fino al K)", "n": 8, "nome": "basi5", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Donne e pile di scarto", "n": 8, "nome": "pile_q", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
