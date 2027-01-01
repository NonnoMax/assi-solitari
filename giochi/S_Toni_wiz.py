from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Toni_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 pile da una carta (12 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 84 carte coperte.\n"
        "- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile per seme, in salita o in discesa, solo a tallone finito.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila vuota va qualsiasi carta, solo a tallone finito.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni banco, anche se è vuoto.\n"
        "- Giri del tallone: tre: quando non ci sono più mosse, le pile si raccolgono senza mescolare e tornano tallone, due volte.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; si può distribuire in qualsiasi momento.\n"
        "- Regole non applicate: la variante «Ricevimento a Corte», con 20 carte in quadrato attorno alle basi."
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
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi dei Re (discendenti)",
                "disposizione": "celle:0,0;0,1;0,2;0,3"
            },
            {
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi degli Assi (ascendenti)",
                "disposizione": "celle:0,0;1,0;3,0;4,0"
            },
            {
                "nome": "pile",
                "tipo": "griglia",
                "etichetta": "Banco",
                "n": 12,
                "disposizione": "celle:0,0;1,0;2,0;3,0;4,0;5,0;0,1;1,1;2,1;3,1;4,1;5,1"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Toni_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ToniWiz:
    """Logica di una singola partita a S_Toni_wiz."""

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
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.pile: list = [[] for _ in range(12)]  # 12 pile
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
        for _c in _scelte:
            self.basi_su[_c[1]].append(_c)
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
        for _c in _scelte:
            self.basi_giu[_c[1]].append(_c)
        # pile: per_pila (1)
        for _i in range(len(self.pile)):
            self.pile[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_toni_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "pile": [list(c) for c in getattr(self, "pile", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA base_su              ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA base_giu             ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(pile)  SE sempre  EFF nessuno
    # MOSSA banco_su             ogni_pila(zona)(pile) -> ogni_pila(zona)(pile)  SE stesso_seme_sale  EFF nessuno
    # MOSSA banco_giu            ogni_pila(zona)(pile) -> ogni_pila(zona)(pile)  SE scende_stesso_seme  EFF nessuno
    # MOSSA banco_vuota          ogni_pila(zona)(pile) -> ogni_pila(zona)(pile)  SE zona_vuota  EFF nessuno
    # MOSSA raccogli             tutta(zona)(pile) -> sotto(zona)(tallone)  SE nessuna_altra_mossa  PAR giri:2  EFF nessuno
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

    def _mosse_base_su(self, stato) -> list:
        """Mosse legali: base_su - ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_base_giu(self, stato) -> list:
        """Mosse legali: base_giu - ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di pile."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.pile)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.pile[_i].append(self.tallone.pop())
        return stato

    def _mosse_banco_su(self, stato) -> list:
        """Mosse legali: banco_su - ogni_pila(zona)(pile) -> ogni_pila(zona)(pile) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pile))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('banco_su', _i_da, _k, _i_a))
        return mosse

    def _applica_banco_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pile[_i_a].extend(_carte)
        return stato

    def _ammesse_banco_su(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_banco_giu(self, stato) -> list:
        """Mosse legali: banco_giu - ogni_pila(zona)(pile) -> ogni_pila(zona)(pile) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pile))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('banco_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_banco_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pile[_i_a].extend(_carte)
        return stato

    def _ammesse_banco_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_banco_vuota(self, stato) -> list:
        """Mosse legali: banco_vuota - ogni_pila(zona)(pile) -> ogni_pila(zona)(pile) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pile))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('banco_vuota', _i_da, _k, _i_a))
        return mosse

    def _applica_banco_vuota(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pile[_i_a].extend(_carte)
        return stato

    def _ammesse_banco_vuota(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_raccogli(self, stato) -> list:
        """Mosse legali: raccogli - tutte le carte di pile -> sotto(zona)(tallone)"""
        _carte = [_c for _p in self.pile for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = None
            if True:
                mosse.append(('raccogli', None, len(_carte), _i_a))
        return mosse

    def _applica_raccogli(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.pile:
            _carte += _p
            _p.clear()
        self.tallone[0:0] = _carte  # sotto la pila
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_base_su(stato)
        mosse += self._mosse_base_giu(stato)
        mosse += self._mosse_distribuisci(stato)
        mosse += self._ammesse_banco_su(self._mosse_banco_su(stato))
        mosse += self._ammesse_banco_giu(self._mosse_banco_giu(stato))
        mosse += self._ammesse_banco_vuota(self._mosse_banco_vuota(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_raccogli(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'base_su':
            stato = self._applica_base_su(stato, mossa)
        elif tipo == 'base_giu':
            stato = self._applica_base_giu(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        elif tipo == 'banco_su':
            stato = self._applica_banco_su(stato, mossa)
        elif tipo == 'banco_giu':
            stato = self._applica_banco_giu(stato, mossa)
        elif tipo == 'banco_vuota':
            stato = self._applica_banco_vuota(stato, mossa)
        elif tipo == 'raccogli':
            stato = self._applica_raccogli(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'pile': [list(_p) for _p in self.pile],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.pile = [list(_p) for _p in salvato['pile']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(tuple(_p) for _p in self.basi_su.values()), tuple(map(tuple, self.pile)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_giu.values()) + sum(len(p) for p in self.basi_su.values()))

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
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.pile):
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

    engine = GameEngine(game_class=ToniWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Toni_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.59), max(_sc, 1.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((101 - BB_Y) * _sy)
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

    # ── basi_giu (basi_seme) ──
    _basi_giu_x0 = margin_x + int((135 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(50 * _sc), int(249 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", {})
    _basi_giu_lst = list(basi_giu_raw.values()) if isinstance(basi_giu_raw, dict) else list(basi_giu_raw or [])
    _basi_giu_cop = data.get("basi_giu_coperte", [0] * len(_basi_giu_lst))
    for _ci, (_x, _y) in enumerate([(0.0, 0.0), (0.0, 1.0), (0.0, 2.0), (0.0, 3.0)]):
        _pila = _basi_giu_lst[_ci] if _ci < len(_basi_giu_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi_giu_cop[_ci] if isinstance(_basi_giu_cop, list) and _ci < len(_basi_giu_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((160.0 - BB_X) * _sx) - int((0.0 * (CARD_W + GAP_X) + CARD_W) / 2) + int(_x * (CARD_W + GAP_X)),
            "y":          _basi_giu_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((36 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(245 * _sc), int(64 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", {})
    _basi_su_lst = list(basi_su_raw.values()) if isinstance(basi_su_raw, dict) else list(basi_su_raw or [])
    _basi_su_cop = data.get("basi_su_coperte", [0] * len(_basi_su_lst))
    for _ci, (_x, _y) in enumerate([(0.0, 0.0), (1.0, 0.0), (3.0, 0.0), (4.0, 0.0)]):
        _pila = _basi_su_lst[_ci] if _ci < len(_basi_su_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi_su_cop[_ci] if isinstance(_basi_su_cop, list) and _ci < len(_basi_su_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((158.5 - BB_X) * _sx) - int((4.0 * (CARD_W + GAP_X) + CARD_W) / 2) + int(_x * (CARD_W + GAP_X)),
            "y":          _basi_su_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── pile (griglia) ──
    _pile_x0 = margin_x + int((12 - BB_X) * _sx)
    _pile_y0 = margin_y + int((275 - BB_Y) * _sy)
    _pile_w, _pile_h = int(296 * _sc), int(92 * _sc)
    _pile_nc = 6   # pile per riga
    _pile_dx, _pile_dy = max(_pile_w // _pile_nc, CARD_W + 4), 0
    _pile_dr = max(_pile_h // 2, CARD_H + 4)   # passo tra le righe
    pile_raw = data.get("pile", [])
    _pile_lst = pile_raw if isinstance(pile_raw, list) else []
    _pile_cop = data.get("pile_coperte", [0] * len(_pile_lst))
    for _ci, (_x, _y) in enumerate([(0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (3.0, 0.0), (4.0, 0.0), (5.0, 0.0), (0.0, 1.0), (1.0, 1.0), (2.0, 1.0), (3.0, 1.0), (4.0, 1.0), (5.0, 1.0)]):
        _pila = _pile_lst[_ci] if _ci < len(_pile_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _pile_cop[_ci] if isinstance(_pile_cop, list) and _ci < len(_pile_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((160.0 - BB_X) * _sx) - int((5.0 * (CARD_W + GAP_X) + CARD_W) / 2) + int(_x * (CARD_W + GAP_X)),
            "y":          _pile_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le basi sono 8, ognuna completa a 13 carte (Assi fino al Re, Re fino all'Asso): la pagina dice «sequenze ascendenti/discendenti per seme» senza indicare il termine; con 104 carte è la scelta coerente (la variante Ricevimento a Corte si ferma invece alla Donna).", "Le 4 basi dei Re e le 4 degli Assi sono una per seme, quindi due carte di partenza dello stesso seme non stanno nella stessa zona; le carte di partenza escono dal mazzo mescolato (un Re e un Asso per seme).", "La pagina mette due Assi ai lati di un Re rialzato: l'esatta disposizione a T è solo grafica e non cambia le mosse; tallone e basi sono collocati in alto.", "Nelle pile del banco si spostano le carte una per volta (stesso seme, un valore in più o in meno); questi spostamenti sono ammessi solo a tallone finito, come dice la pagina.", "Le pile vuote si possono occupare a tallone finito con una carta qualsiasi (la pagina permette di riempire i posti rimasti liberi).", "Le ricariche dal tallone mettono una carta su ognuna delle 12 pile, vuote o no. Con 84 carte sono 7 ricariche esatte; nei giri successivi l'ultima può essere parziale.", "La raccolta dei pacchetti e il ribaltamento sono resi con 'tutta(pile)' verso 'sotto(tallone)', al massimo 2 volte (3 smazzate), solo quando non ci sono altre mosse. L'ordine esatto di raccolta delle pile non è specificato dalla pagina («ordinatamente»): si assume l'ordine delle pile.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da una carta (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile per seme, in salita o in discesa, solo a tallone finito.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, solo a tallone finito.\n- Uso del tallone: si dà una carta scoperta a ogni banco, anche se è vuoto.\n- Giri del tallone: tre: quando non ci sono più mosse, le pile si raccolgono senza mescolare e tornano tallone, due volte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; si può distribuire in qualsiasi momento.\n- Regole non applicate: la variante «Ricevimento a Corte», con 20 carte in quadrato attorno alle basi.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da una carta (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile per seme, in salita o in discesa, solo a tallone finito.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, solo a tallone finito.\n- Uso del tallone: si dà una carta scoperta a ogni banco, anche se è vuoto.\n- Giri del tallone: tre: quando non ci sono più mosse, le pile si raccolgono senza mescolare e tornano tallone, due volte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; si può distribuire in qualsiasi momento.\n- Regole non applicate: la variante «Ricevimento a Corte», con 20 carte in quadrato attorno alle basi.", "fonte": "testo incollato a mano", "regole_non_esprimibili": ["La variante «Ricevimento a Corte» (20 carte in quadrato attorno alle basi Aq, Jq, due 10c, due 10f, due 10p) non è simulata."], "titolo": "Toni", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Nelle pile del banco si spostano le carte una per volta (stesso seme, un valore in più o in meno); questi spostamenti sono ammessi solo a tallone finito, come dice la pagina.", "modifiche": [["-v", "banco_su", "vuote"], ["-v", "banco_giu", "vuote"], ["-v", "banco_vuota", "vuote"]], "frasi": [["Nelle pile del banco si spostano le carte una per volta (stesso seme, un valore in più o in meno); questi spostamenti sono ammessi solo a tallone finito, come dice la pagina.", "Risposta «No»: gli spostamenti tra le pile sono ammessi anche prima che il tallone sia finito."]]}], "note": ["La pagina mette due Assi ai lati di un Re rialzato: l'esatta disposizione a T è solo grafica e non cambia le mosse; tallone e basi sono collocati in alto.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 101}, {"h": 249, "label": "Basi dei Re (discendenti)", "nome": "basi_giu", "props": {"disposizione": "celle:0,0;0,1;0,2;0,3", "n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 50, "x": 135, "y": 12}, {"h": 64, "label": "Basi degli Assi (ascendenti)", "nome": "basi_su", "props": {"disposizione": "celle:0,0;1,0;3,0;4,0", "n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 245, "x": 36, "y": 12}, {"h": 92, "label": "Banco", "nome": "pile", "props": {"disposizione": "celle:0,0;1,0;2,0;3,0;4,0;5,0;0,1;1,1;2,1;3,1;4,1;5,1", "n": 12, "n_cols": 6, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 296, "x": 12, "y": 275}], "distrib": [{"carte": 4, "coperte": "nessuna", "scelte": "A:c,A:q,A:f,A:p", "schema": "scelte", "zona": "basi_su"}, {"carte": 4, "coperte": "nessuna", "scelte": "K:c,K:q,K:f,K:p", "schema": "scelte", "zona": "basi_giu"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "pile"}, {"carte": 84, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da una carta (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile per seme, in salita o in discesa, solo a tallone finito.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, solo a tallone finito.\n- Uso del tallone: si dà una carta scoperta a ogni banco, anche se è vuoto.\n- Giri del tallone: tre: quando non ci sono più mosse, le pile si raccolgono senza mescolare e tornano tallone, due volte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; si può distribuire in qualsiasi momento.\n- Regole non applicate: la variante «Ricevimento a Corte», con 20 carte in quadrato attorno alle basi.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Toni_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "base_su", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "base_giu", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "banco_su", "op": "", "param": "| vuote:tallone"}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "banco_giu", "op": "", "param": "| vuote:tallone"}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "banco_vuota", "op": "", "param": "| vuote:tallone"}, {"a": "sotto(zona)", "a_zona": "tallone", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "raccogli", "op": "", "param": "giri:2"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"disposizione": "celle:0,0;0,1;0,2;0,3", "etichetta": "Basi dei Re (discendenti)", "nome": "basi_giu", "tipo": "basi_seme"}, {"disposizione": "celle:0,0;1,0;3,0;4,0", "etichetta": "Basi degli Assi (ascendenti)", "nome": "basi_su", "tipo": "basi_seme"}, {"disposizione": "celle:0,0;1,0;2,0;3,0;4,0;5,0;0,1;1,1;2,1;3,1;4,1;5,1", "etichetta": "Banco", "n": 12, "nome": "pile", "tipo": "griglia"}]}
