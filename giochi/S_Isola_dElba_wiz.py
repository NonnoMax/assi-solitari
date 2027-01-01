from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Isola_dElba_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 caselle da una carta attorno alle basi, numerate in senso orario.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 84 carte coperte.\n"
        "- Altre zone: 8 basi: un Re e un Asso per seme.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni casella.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: sugli Assi si sale, sui Re si scende, dello stesso seme.\n"
        "- Spostamenti: sulle caselle in salita o in discesa, dello stesso seme.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono solo con le ricariche.\n"
        "- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni casella.\n"
        "- Giri del tallone: tre: le caselle si raccolgono due volte, senza mescolare.\n"
        "- Regole particolari: le caselle da 1 a 4 danno carte solo ai Re, quelle da 7 a 10 solo agli Assi, le altre a entrambi; la prima raccolta segue l'ordine delle caselle, nella seconda l'ordine si sceglie.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; con più di 4 caselle piene il programma prova solo gli ordini che partono da una casella qualsiasi e girano in un verso o nell'altro.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "n_round", "etichetta": "Ribaltamenti del tallone", "tipo": "intero", "min": 0, "max": 99, "default": 2},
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
                "nome": "basi_desc",
                "tipo": "basi_seme",
                "etichetta": "Basi dei Re (scendono)"
            },
            {
                "nome": "basi_asc",
                "tipo": "basi_seme",
                "etichetta": "Basi degli Assi (salgono)"
            },
            {
                "nome": "pile",
                "tipo": "cornice",
                "etichetta": "Pile",
                "n": 12,
                "lati": "alto:4,destra:2,basso:4,sinistra:2"
            },
            {
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte rimaste",
                "conta": "carte_rimaste"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Isola_dElba_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class IsolaDElbaWiz:
    """Logica di una singola partita a S_Isola_dElba_wiz."""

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
        self.basi_desc: dict = {s: [] for s in semi}  # basi per seme
        self.basi_asc: dict = {s: [] for s in semi}  # basi per seme
        self.pile: list = [[] for _ in range(12)]  # 12 pile
        self.rimaste: int = 0  # contatore
        self.tallone: list = []  # pila singola
        self._giri_raccogli = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_desc: re (1)
        for _s in self.basi_desc:  # il re di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[-1], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_desc[_s].append(_asso)
        # basi_asc: assi (1)
        for _s in self.basi_asc:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_asc[_s].append(_asso)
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
                    "type": "s_isola_delba_wiz",
                    "data": {
                        "basi_desc": {s: list(v) for s, v in getattr(self, "basi_desc", {}).items()},
                        "basi_asc": {s: list(v) for s, v in getattr(self, "basi_asc", {}).items()},
                        "pile": [list(c) for c in getattr(self, "pile", [])],
                        "rimaste": self._carte_rimaste(),
                        "tallone": list(getattr(self, "tallone", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA su_asso              ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_asc)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su_re                ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_desc)  SE scende_stesso_seme  EFF nessuno
    # MOSSA tra_pile             ogni_pila(zona)(pile) -> ogni_pila(zona)(pile)  SE costruzione  PAR su_o_giu,stesso_seme  EFF nessuno
    # MOSSA ricarica             tallone(tallone) -> ogni_pila(zona)(pile)  SE nessuna_altra_mossa  EFF nessuno
    # MOSSA raccogli             tutta(zona)(pile) -> cima(zona)(tallone)  SE nessuna_altra_mossa  PAR ordine_libero:2,giri:2  EFF capovolgi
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

    def _mosse_su_asso(self, stato) -> list:
        """Mosse legali: su_asso - ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_asc) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_asc[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su_asso', _i_da, _k, _i_a))
        return mosse

    def _applica_su_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_asc[_i_a].extend(_carte)
        return stato

    def _ammesse_su_asso(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[1] in {4, 5, 6, 7, 8, 9, 10, 11}]

    def _mosse_su_re(self, stato) -> list:
        """Mosse legali: su_re - ogni_pila(zona)(pile) -> base_del_seme(zona)(basi_desc) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_desc[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('su_re', _i_da, _k, _i_a))
        return mosse

    def _applica_su_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_desc[_i_a].extend(_carte)
        return stato

    def _ammesse_su_re(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[1] in {0, 1, 2, 3, 4, 5, 10, 11}]

    def _mosse_tra_pile(self, stato) -> list:
        """Mosse legali: tra_pile - ogni_pila(zona)(pile) -> ogni_pila(zona)(pile) se costruzione"""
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
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1:
                    mosse.append(('tra_pile', _i_da, _k, _i_a))
        return mosse

    def _applica_tra_pile(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pile[_i_a].extend(_carte)
        return stato

    def _mosse_ricarica(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di pile."""
        if self.tallone:
            return [('ricarica', 'distribuisci', min(len(self.tallone), len(self.pile)), None)]
        return []

    def _applica_ricarica(self, stato, mossa):
        for _i in range(mossa[2]):
            self.pile[_i].append(self.tallone.pop())
        return stato

    def _mosse_raccogli(self, stato) -> list:
        """Mosse legali: raccogli - tutte le carte di pile -> cima(zona)(tallone)"""
        _carte = [_c for _p in self.pile for _c in _p]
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
        if self._giri_raccogli + 1 < 2:
            return mosse  # ordine fisso
        _piene = [_i for _i in range(len(self.pile)) if self.pile[_i]]
        if len(_piene) <= 4:
            _ordini = list(itertools.permutations(_piene))
        else:  # troppi ordini per provarli tutti: si comincia da una pila qualsiasi, nei due versi
            _ordini = [tuple(_v[_k:] + _v[:_k]) for _v in (_piene, _piene[::-1]) for _k in range(len(_v))]
        mosse = [('raccogli', _o, _m[2], _m[3]) for _m in mosse for _o in _ordini]
        return mosse

    def _applica_raccogli(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        # mossa[1] = l'ordine scelto per raccogliere le pile
        for _p in ([self.pile[_i] for _i in mossa[1]] if mossa[1] else self.pile):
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
        mosse += self._ammesse_su_asso(self._mosse_su_asso(stato))
        mosse += self._ammesse_su_re(self._mosse_su_re(stato))
        mosse += self._mosse_tra_pile(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ricarica(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_raccogli(self._mosse_raccogli(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'su_asso':
            stato = self._applica_su_asso(stato, mossa)
        elif tipo == 'su_re':
            stato = self._applica_su_re(stato, mossa)
        elif tipo == 'tra_pile':
            stato = self._applica_tra_pile(stato, mossa)
        elif tipo == 'ricarica':
            stato = self._applica_ricarica(stato, mossa)
        elif tipo == 'raccogli':
            stato = self._applica_raccogli(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_desc': {_s: list(_p) for _s, _p in self.basi_desc.items()},
            'basi_asc': {_s: list(_p) for _s, _p in self.basi_asc.items()},
            'pile': [list(_p) for _p in self.pile],
            'rimaste': self.rimaste,
            'tallone': list(self.tallone),
            '_giri_raccogli': self._giri_raccogli,
        }

    def _ripristina(self, salvato: dict):
        self.basi_desc = {_s: list(_p) for _s, _p in salvato['basi_desc'].items()}
        self.basi_asc = {_s: list(_p) for _s, _p in salvato['basi_asc'].items()}
        self.pile = [list(_p) for _p in salvato['pile']]
        self.rimaste = salvato['rimaste']
        self.tallone = list(salvato['tallone'])
        self._giri_raccogli = salvato['_giri_raccogli']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_desc.values()), tuple(tuple(_p) for _p in self.basi_asc.values()), tuple(map(tuple, self.pile)), self.rimaste, tuple(self.tallone),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_desc.values()) + sum(len(p) for p in self.basi_asc.values()))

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
                if _sotto is not None and _su[1] == _sotto[1] and abs(self._rango(_su) - self._rango(_sotto)) == 1:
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

    engine = GameEngine(game_class=IsolaDElbaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Isola_dElba_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 283, 448
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.84)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_desc (basi_seme) ──
    _basi_desc_x0 = margin_x + int((100 - BB_X) * _sx)
    _basi_desc_y0 = margin_y + int((111 - BB_Y) * _sy)
    _basi_desc_w, _basi_desc_h = int(148 * _sc), int(71 * _sc)
    _basi_desc_dx, _basi_desc_dy = max(_basi_desc_w // 4, CARD_W + 4), 0
    _basi_desc_nc, _basi_desc_dr = 4, 0   # una sola fila
    basi_desc_raw = data.get("basi_desc", {})
    _semi_ord_basi_desc = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_desc):
        _p = basi_desc_raw.get(_s, []) if isinstance(basi_desc_raw, dict) \
            else (basi_desc_raw[_i] if _i < len(basi_desc_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_desc_x0 + (_i % _basi_desc_nc) * _basi_desc_dx,
            "y":          _basi_desc_y0 + (_i // _basi_desc_nc) * _basi_desc_dr + _i * _basi_desc_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_asc (basi_seme) ──
    _basi_asc_x0 = margin_x + int((100 - BB_X) * _sx)
    _basi_asc_y0 = margin_y + int((197 - BB_Y) * _sy)
    _basi_asc_w, _basi_asc_h = int(148 * _sc), int(71 * _sc)
    _basi_asc_dx, _basi_asc_dy = max(_basi_asc_w // 4, CARD_W + 4), 0
    _basi_asc_nc, _basi_asc_dr = 4, 0   # una sola fila
    basi_asc_raw = data.get("basi_asc", {})
    _semi_ord_basi_asc = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_asc):
        _p = basi_asc_raw.get(_s, []) if isinstance(basi_asc_raw, dict) \
            else (basi_asc_raw[_i] if _i < len(basi_asc_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_asc_x0 + (_i % _basi_asc_nc) * _basi_asc_dx,
            "y":          _basi_asc_y0 + (_i // _basi_asc_nc) * _basi_asc_dr + _i * _basi_asc_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── pile (cornice) ──
    _pile_x0 = margin_x + int((53 - BB_X) * _sx)
    _pile_y0 = margin_y + int((19 - BB_Y) * _sy)
    _pile_w, _pile_h = int(242 * _sc), int(341 * _sc)
    _pile_dx, _pile_dy = max(_pile_w // 12, CARD_W + 4), 0
    _pile_nc, _pile_dr = 12, 0   # una sola fila
    pile_raw = data.get("pile", [])
    from core.geometria import cornice_in_rettangolo as _cornice
    _pile_lati = [('alto', 4), ('destra', 2), ('basso', 4), ('sinistra', 2)]   # lati e pile di ciascuno, nell'ordine delle pile
    _pile_lst = pile_raw if isinstance(pile_raw, list) else []
    _pile_cop = data.get("pile_coperte", [0] * len(_pile_lst))
    for _ci, (_x, _y) in enumerate(_cornice(_pile_lati, _pile_x0, _pile_y0, _pile_w, _pile_h,
                                            CARD_W, CARD_H)):
        _pila = _pile_lst[_ci] if _ci < len(_pile_lst) else []
        _nc   = _pile_cop[_ci] if _ci < len(_pile_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)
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

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((372 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(64 * _sc), int(88 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si muove una carta alla volta.", "Con più di 4 caselle piene il programma prova solo gli ordini che partono da una casella qualsiasi e girano in un verso o nell'altro."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 caselle da una carta attorno alle basi, numerate in senso orario.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi: un Re e un Asso per seme.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: sugli Assi si sale, sui Re si scende, dello stesso seme.\n- Spostamenti: sulle caselle in salita o in discesa, dello stesso seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono solo con le ricariche.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni casella.\n- Giri del tallone: tre: le caselle si raccolgono due volte, senza mescolare.\n- Regole particolari: le caselle da 1 a 4 danno carte solo ai Re, quelle da 7 a 10 solo agli Assi, le altre a entrambi; la prima raccolta segue l'ordine delle caselle, nella seconda l'ordine si sceglie.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; con più di 4 caselle piene il programma prova solo gli ordini che partono da una casella qualsiasi e girano in un verso o nell'altro.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 caselle da una carta attorno alle basi, numerate in senso orario.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi: un Re e un Asso per seme.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: sugli Assi si sale, sui Re si scende, dello stesso seme.\n- Spostamenti: sulle caselle in salita o in discesa, dello stesso seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono solo con le ricariche.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni casella.\n- Giri del tallone: tre: le caselle si raccolgono due volte, senza mescolare.\n- Regole particolari: le caselle da 1 a 4 danno carte solo ai Re, quelle da 7 a 10 solo agli Assi, le altre a entrambi; la prima raccolta segue l'ordine delle caselle, nella seconda l'ordine si sceglie.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; con più di 4 caselle piene il programma prova solo gli ordini che partono da una casella qualsiasi e girano in un verso o nell'altro.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Isola d'Elba", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si muove una carta alla volta.", "modifiche": [["m", "tra_pile", {"da": "sequenza(zona)"}]], "frasi": [["Si muove una carta alla volta.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Basi dei Re (scendono)", "nome": "basi_desc", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 148, "x": 100, "y": 111}, {"h": 71, "label": "Basi degli Assi (salgono)", "nome": "basi_asc", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 148, "x": 100, "y": 197}, {"h": 341, "label": "Pile", "nome": "pile", "props": {"lati": "alto:4,destra:2,basso:4,sinistra:2", "n": 12, "tipo_zona": "cornice"}, "tipo": "cornice", "w": 242, "x": 53, "y": 19}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 12}, {"h": 88, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 64, "x": 12, "y": 372}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "re", "zona": "basi_desc"}, {"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_asc"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "pile"}, {"carte": 84, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 caselle da una carta attorno alle basi, numerate in senso orario.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi: un Re e un Asso per seme.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: sugli Assi si sale, sui Re si scende, dello stesso seme.\n- Spostamenti: sulle caselle in salita o in discesa, dello stesso seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono solo con le ricariche.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni casella.\n- Giri del tallone: tre: le caselle si raccolgono due volte, senza mescolare.\n- Regole particolari: le caselle da 1 a 4 danno carte solo ai Re, quelle da 7 a 10 solo agli Assi, le altre a entrambi; la prima raccolta segue l'ordine delle caselle, nella seconda l'ordine si sceglie.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; con più di 4 caselle piene il programma prova solo gli ordini che partono da una casella qualsiasi e girano in un verso o nell'altro.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Isola_dElba_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_asc", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "su_asso", "op": "", "param": "| posti:5+6+7+8+9+10+11+12"}, {"a": "base_del_seme(zona)", "a_zona": "basi_desc", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "su_re", "op": "", "param": "| posti:1+2+3+4+5+6+11+12"}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "tra_pile", "op": "", "param": "su_o_giu,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "ricarica", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "pile", "effetto": "capovolgi", "nome": "raccogli", "op": "", "param": "ordine_libero:2,giri:2 | vuote:tallone"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi dei Re (scendono)", "nome": "basi_desc", "tipo": "basi_seme"}, {"etichetta": "Basi degli Assi (salgono)", "nome": "basi_asc", "tipo": "basi_seme"}, {"etichetta": "Pile", "lati": "alto:4,destra:2,basso:4,sinistra:2", "n": 12, "nome": "pile", "tipo": "cornice"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}]}
