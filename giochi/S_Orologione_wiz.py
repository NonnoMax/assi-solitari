from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Orologione_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 ventagli da 3 carte (36 in tutto), attorno al quadrante.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 56 carte coperte.\n"
        "- Altre zone: quadrante di 12 basi, una per ora, ognuna con la sua carta di partenza, dal 2 al Re; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni ventaglio e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 12, in salita per seme, con l'Asso dopo il Re, finché la cima ha il valore della sua ora; le carte non tornano indietro.\n"
        "- Spostamenti: sui ventagli in discesa per seme; la cima del pozzo va solo sulle basi.\n"
        "- Gruppi di carte: sequenze ordinate, intere o in parte, da un ventaglio all'altro.\n"
        "- Posti vuoti: ricevono carte solo dal tallone.\n"
        "- Uso del tallone: quando non ci sono altre mosse, o quelle rimaste girano solo in tondo, si riportano a 3 carte i ventagli che ne hanno meno, oppure si girano sul pozzo tante carte quante ne indica «Carte per pescata».\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sul quadrante.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sul quadrante (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: Asso e Re non sono vicini sui ventagli.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ribaltamenti del pozzo", "tipo": "intero", "min": 0, "max": 9, "default": 2},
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
                "nome": "quadrante",
                "tipo": "circolare",
                "etichetta": "Quadrante",
                "n": 12,
                "disposizione": "ore",
                "sistemate": True
            },
            {
                "nome": "ventagli",
                "tipo": "colonne",
                "etichetta": "Ventaglietti",
                "n": 12
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Orologione_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class OrologioneWiz:
    """Logica di una singola partita a S_Orologione_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.quadrante: list = [[] for _ in range(12)]  # 12 pile
        self.ventagli: list = [[] for _ in range(12)]  # 12 pile
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # quadrante: scelte (12)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('6', 'c', False), ('7', 'q', False), ('8', 'f', False), ('9', 'p', False), ('10', 'c', False), ('J', 'q', False), ('Q', 'f', False), ('K', 'p', False), ('2', 'c', False), ('3', 'q', False), ('4', 'f', False), ('5', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.quadrante[_i % len(self.quadrante)].append(_c)
        # ventagli: per_pila (3)
        for _i in range(len(self.ventagli)):
            self.ventagli[_i].extend(_carte[_pos:_pos + 3])
            _pos += 3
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
                    "type": "s_orologione_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "quadrante": [list(c) for c in getattr(self, "quadrante", [])],
                        "ventagli": [list(c) for c in getattr(self, "ventagli", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA ventaglio_base       ogni_pila(zona)(ventagli) -> ogni_pila(zona)(quadrante)  SE costruzione  PAR sale,stesso_seme,giro,fino_posto  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> ogni_pila(zona)(quadrante)  SE costruzione  PAR sale,stesso_seme,giro,fino_posto  EFF nessuno
    # MOSSA ventaglio_ventaglio  sequenza(zona)(ventagli) -> ogni_pila(zona)(ventagli)  SE scende_stesso_seme  PAR tutte  EFF nessuno
    # MOSSA ricarica             tallone(tallone) -> ogni_pila(zona)(ventagli)  SE nessuna_altra_mossa  PAR porta:3  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE nessuna_altra_mossa  PAR 1  EFF ricicla_tallone_n
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se basi_complete(quadrante)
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

    def _mosse_ventaglio_base(self, stato) -> list:
        """Mosse legali: ventaglio_base - ogni_pila(zona)(ventagli) -> ogni_pila(zona)(quadrante) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.ventagli) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.quadrante))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and self._rango(_a_carta) != _i_a + 1:
                    mosse.append(('ventaglio_base', _i_da, _k, _i_a))
        return mosse

    def _applica_ventaglio_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.ventagli[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.quadrante[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> ogni_pila(zona)(quadrante) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.quadrante))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and self._rango(_a_carta) != _i_a + 1:
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.quadrante[_i_a].extend(_carte)
        return stato

    def _ordinata_ventaglio_ventaglio(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) - 1) for _j in range(len(_s) - 1))

    def _mosse_ventaglio_ventaglio(self, stato) -> list:
        """Mosse legali: ventaglio_ventaglio - sequenza(zona)(ventagli) -> ogni_pila(zona)(ventagli) se scende_stesso_seme"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.ventagli)
                     for _j in range(0, len(_p))
                     if self._ordinata_ventaglio_ventaglio(_p[_j:])]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.ventagli))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('ventaglio_ventaglio', _i_da, _k, _i_a))
        return mosse

    def _applica_ventaglio_ventaglio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.ventagli[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.ventagli[_i_a].extend(_carte)
        return stato

    def _mosse_ricarica(self, stato) -> list:
        """Riporta a 3 carte, dal tallone, le pile di ventagli che ne hanno meno."""
        _mancano = sum(max(3 - len(_p), 0) for _p in self.ventagli)
        if _mancano and self.tallone:
            return [('ricarica', 'distribuisci', min(len(self.tallone), _mancano), None)]
        return []

    def _applica_ricarica(self, stato, mossa):
        _restano = mossa[2]
        for _p in self.ventagli:
            while _restano and len(_p) < 3:
                _p.append(self.tallone.pop())
                _restano -= 1
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        if self.pozzo and self._giri_pesca < self.N_ROUND:
            return [('pesca', 'ricicla', 0, None)]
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
            if self.RIMESCOLA:  # «Con rimescolamento»
                self._rng.shuffle(self.tallone)  # il nuovo tallone si rimescola
            self._giri_pesca += 1
        return stato

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return (self.RIMESCOLA and mossa[0] in ('pesca',) and mossa[1] == 'ricicla')

    def _mosse_ordinarie(self, stato) -> list:
        mosse = []
        mosse += self._mosse_ventaglio_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_ventaglio_ventaglio(stato)
        return mosse

    def _solo_in_tondo(self, mosse, massimo: int = 200) -> bool:
        """True se si possono solo fare spostamenti che girano in tondo: da questa
        posizione e da quelle che ne seguono nessuna mossa migliora il risultato e ognuna
        si può rifare al contrario. Oltre `massimo` posizioni si risponde False."""
        inizio, risultato = self._salva(), self._risultato()
        viste, da_fare = {self._chiave_posizione()}, [inizio]
        try:
            while da_fare:
                posizione = da_fare.pop()
                self._ripristina(posizione)
                chiave = self._chiave_posizione()
                for _m in self._mosse_ordinarie(None):
                    self._applica_mossa(None, _m)
                    if self._risultato() < risultato:
                        return False  # si progredisce
                    nuova, dopo = self._chiave_posizione(), self._salva()
                    for _r in self._mosse_ordinarie(None):
                        self._applica_mossa(None, _r)
                        torna = self._chiave_posizione() == chiave
                        self._ripristina(dopo)
                        if torna:
                            break
                    else:
                        return False  # mossa senza ritorno: non è un giro a vuoto
                    if nuova not in viste:
                        if len(viste) >= massimo:
                            return False
                        viste.add(nuova)
                        da_fare.append(dopo)
                    self._ripristina(posizione)
            return True
        finally:
            self._ripristina(inizio)

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = self._mosse_ordinarie(stato)
        _dopo = self._mosse_ricarica(stato)
        _dopo += self._mosse_pesca(stato)  # a scelta
        if _dopo and (not mosse or self._solo_in_tondo(mosse)):
            mosse += _dopo
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'ventaglio_base':
            stato = self._applica_ventaglio_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'ventaglio_ventaglio':
            stato = self._applica_ventaglio_ventaglio(stato, mossa)
        elif tipo == 'ricarica':
            stato = self._applica_ricarica(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'quadrante': [list(_p) for _p in self.quadrante],
            'ventagli': [list(_p) for _p in self.ventagli],
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.quadrante = [list(_p) for _p in salvato['quadrante']]
        self.ventagli = [list(_p) for _p in salvato['ventagli']]
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.quadrante)), tuple(map(tuple, self.ventagli)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.quadrante))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() == 0) and not (not mosse_totali) and mosse_totali:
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
        for p, c in ((p, 0) for p in self.ventagli):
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
                if self._casuale(mossa):
                    continue  # mossa a caso: il look-ahead non la esplora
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
            if self._casuale(mossa):
                continue  # mossa a caso: il suo esito non si conosce prima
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
            if self._carte_rimaste() == 0:  # vittoria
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
                    # l'esito di una mossa a caso non si conosce prima: vale
                    # la posizione di partenza (il look-ahead non la esplora)
                    if self._casuale(mossa):
                        v = attuale
                    else:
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

    engine = GameEngine(game_class=OrologioneWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Orologione_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 8, 257, 359
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.58)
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
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((72 - BB_Y) * _sy)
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

    # ── quadrante (circolare) ──
    _quadrante_x0 = margin_x + int((24 - BB_X) * _sx)
    _quadrante_y0 = margin_y + int((8 - BB_Y) * _sy)
    _quadrante_w, _quadrante_h = int(207 * _sc), int(178 * _sc)
    _quadrante_dx, _quadrante_dy = max(_quadrante_w // 12, CARD_W + 4), 0
    _quadrante_nc, _quadrante_dr = 12, 0   # una sola fila
    quadrante_raw = data.get("quadrante", [])
    import math as _math
    from core.geometria import posto_in_cerchio as _posto_cerchio
    _quadrante_lst  = quadrante_raw if isinstance(quadrante_raw, list) else []
    _cx_quadrante   = _quadrante_x0 + _quadrante_w // 2
    _cy_quadrante   = _quadrante_y0 + _quadrante_h // 2
    _raggio_quadrante = max(min(_quadrante_w, _quadrante_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(12):
        _cs, _sn = _posto_cerchio(_ci, 12, "ore")   # le ore: la prima è l'una
        _pila = _quadrante_lst[_ci] if _ci < len(_quadrante_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_quadrante + _raggio_quadrante * _cs) - 24,
            "y":        int(_cy_quadrante + _raggio_quadrante * _sn) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    # ── ventagli (colonne) ──
    _ventagli_x0 = margin_x + int((12 - BB_X) * _sx)
    _ventagli_y0 = margin_y + int((197 - BB_Y) * _sy)
    _ventagli_w, _ventagli_h = int(257 * _sc), int(170 * _sc)
    _ventagli_dx, _ventagli_dy = max(_ventagli_w // 12, CARD_W + 4), 0
    _ventagli_nc, _ventagli_dr = 12, 0   # una sola fila
    ventagli_raw = data.get("ventagli", [])
    _ventagli_lst = ventagli_raw if isinstance(ventagli_raw, list) else []
    _ventagli_cop = data.get("ventagli_coperte", [0] * len(_ventagli_lst))
    _ventagli_sot = data.get("ventagli_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(12):
        _col = _ventagli_lst[_ci] if _ci < len(_ventagli_lst) else []
        _nc  = _ventagli_cop[_ci] if _ci < len(_ventagli_cop) else 0
        _ns  = _ventagli_sot[_ci] if _ci < len(_ventagli_sot) else 0
        _x   = _ventagli_x0 + (_ci % _ventagli_nc) * _ventagli_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _ventagli_y0 + (_ci // _ventagli_nc) * _ventagli_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _ventagli_y0 + (_ci // _ventagli_nc) * _ventagli_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le 12 carte del quadrante sono messe in ordine orario partendo dall'ora 1 (6♥ all'ora 1, 5♠ all'ora 12): la pagina dà l'elenco e dice che ogni sequenza si ferma al valore dell'ora. Con questo ordine le lunghezze tornano: 8 sequenze da 9 carte e 4 da 8, in tutto 104.", "Sui ventaglietti si scende per seme senza passare dall'Asso al Re; la pagina non parla di giro. Un ventaglietto vuoto non accetta carte dai ventaglietti, ma solo dalla ricarica.", "Dai ventaglietti verso il quadrante si muove una carta sola per volta: la pagina parla anche di «sequenze», ma le basi salgono di una carta alla volta.", "La ricarica e la pesca dal tallone vengono dopo tutte le altre mosse (condizione nessuna_altra_mossa), come dice la pagina («esauriti gli spostamenti»). Si assume che la ricarica a «porta:3» non faccia nulla sui ventaglietti che hanno già tre o più carte.", "La carta pescata che può andare sul quadrante è resa come pescata nel pozzo e poi giocata dal pozzo; il risultato è lo stesso.", "I ribaltamenti del pozzo sono 2 (le «tre smazzate» della pagina), senza mescolare; il parametro n_round permette di cambiarli.", "Il pozzo è in basso a destra, il tallone in alto a sinistra e il quadrante al centro; la pagina indica solo il pozzo.", "La sconfitta è «nessuna mossa»: la pagina non la definisce."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 ventagli da 3 carte (36 in tutto), attorno al quadrante.\n- Carte coperte: nessuna.\n- Tallone: 56 carte coperte.\n- Altre zone: quadrante di 12 basi, una per ora, ognuna con la sua carta di partenza, dal 2 al Re; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni ventaglio e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 12, in salita per seme, con l'Asso dopo il Re, finché la cima ha il valore della sua ora; le carte non tornano indietro.\n- Spostamenti: sui ventagli in discesa per seme; la cima del pozzo va solo sulle basi.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da un ventaglio all'altro.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: quando non ci sono altre mosse, o quelle rimaste girano solo in tondo, si riportano a 3 carte i ventagli che ne hanno meno, oppure si girano sul pozzo tante carte quante ne indica «Carte per pescata».\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sul quadrante.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sul quadrante (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini sui ventagli.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 ventagli da 3 carte (36 in tutto), attorno al quadrante.\n- Carte coperte: nessuna.\n- Tallone: 56 carte coperte.\n- Altre zone: quadrante di 12 basi, una per ora, ognuna con la sua carta di partenza, dal 2 al Re; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni ventaglio e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 12, in salita per seme, con l'Asso dopo il Re, finché la cima ha il valore della sua ora; le carte non tornano indietro.\n- Spostamenti: sui ventagli in discesa per seme; la cima del pozzo va solo sulle basi.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da un ventaglio all'altro.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: quando non ci sono altre mosse, o quelle rimaste girano solo in tondo, si riportano a 3 carte i ventagli che ne hanno meno, oppure si girano sul pozzo tante carte quante ne indica «Carte per pescata».\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sul quadrante.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sul quadrante (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini sui ventagli.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Orologione", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La ricarica e la pesca dal tallone vengono dopo tutte le altre mosse (condizione nessuna_altra_mossa), come dice la pagina («esauriti gli spostamenti»). Si assume che la ricarica a «porta:3» non faccia nulla sui ventaglietti che hanno già tre o più carte.", "modifiche": [["q", "ricarica", "scelta"], ["q", "pesca", "scelta"]], "frasi": [["La ricarica e la pesca dal tallone vengono dopo tutte le altre mosse (condizione nessuna_altra_mossa), come dice la pagina («esauriti gli spostamenti»). Si assume che la ricarica a «porta:3» non faccia nulla sui ventaglietti che hanno già tre o più carte.", "Risposta «No»: la ricarica e la pesca si possono fare in qualsiasi momento."]]}, {"assunzione": "I ribaltamenti del pozzo sono 2 (le «tre smazzate» della pagina), senza mescolare; il parametro n_round permette di cambiarli.", "modifiche": [["p", "n_round", {"default": 1}]], "frasi": [["I ribaltamenti del pozzo sono 2 (le «tre smazzate» della pagina), senza mescolare; il parametro n_round permette di cambiarli.", "Risposta «No»: un solo ribaltamento (due passaggi in tutto)."]]}], "note": ["Il pozzo è in basso a destra, il tallone in alto a sinistra e il quadrante al centro; la pagina indica solo il pozzo.", "La carta pescata che può andare sul quadrante è resa come pescata nel pozzo e poi giocata dal pozzo; il risultato è lo stesso.", "La sconfitta è «nessuna mossa»: la pagina non la definisce.", "Le 12 carte del quadrante sono messe in ordine orario partendo dall'ora 1 (6♥ all'ora 1, 5♠ all'ora 12): la pagina dà l'elenco e dice che ogni sequenza si ferma al valore dell'ora. Con questo ordine le lunghezze tornano: 8 sequenze da 9 carte e 4 da 8, in tutto 104."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 72}, {"h": 178, "label": "Quadrante", "nome": "quadrante", "props": {"disposizione": "ore", "n": 12, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 207, "x": 24, "y": 8}, {"h": 170, "label": "Ventaglietti", "nome": "ventagli", "props": {"n": 12, "tipo_zona": "colonne"}, "tipo": "riga", "w": 257, "x": 12, "y": 197}], "distrib": [{"carte": 12, "coperte": "nessuna", "scelte": "6:c,7:q,8:f,9:p,10:c,J:q,Q:f,K:p,2:c,3:q,4:f,5:p", "schema": "scelte", "zona": "quadrante"}, {"carte": 3, "coperte": "nessuna", "schema": "per_pila", "zona": "ventagli"}, {"carte": 56, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "quadrante"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 ventagli da 3 carte (36 in tutto), attorno al quadrante.\n- Carte coperte: nessuna.\n- Tallone: 56 carte coperte.\n- Altre zone: quadrante di 12 basi, una per ora, ognuna con la sua carta di partenza, dal 2 al Re; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni ventaglio e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 12, in salita per seme, con l'Asso dopo il Re, finché la cima ha il valore della sua ora; le carte non tornano indietro.\n- Spostamenti: sui ventagli in discesa per seme; la cima del pozzo va solo sulle basi.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da un ventaglio all'altro.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: quando non ci sono altre mosse, o quelle rimaste girano solo in tondo, si riportano a 3 carte i ventagli che ne hanno meno, oppure si girano sul pozzo tante carte quante ne indica «Carte per pescata».\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sul quadrante.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sul quadrante (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini sui ventagli.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Orologione_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "quadrante", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "ventagli", "effetto": "nessuno", "nome": "ventaglio_base", "op": "", "param": "sale,stesso_seme,giro,fino_posto"}, {"a": "ogni_pila(zona)", "a_zona": "quadrante", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "", "param": "sale,stesso_seme,giro,fino_posto"}, {"a": "ogni_pila(zona)", "a_zona": "ventagli", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "sequenza(zona)", "da_zona": "ventagli", "effetto": "nessuno", "nome": "ventaglio_ventaglio", "op": "", "param": "tutte"}, {"a": "ogni_pila(zona)", "a_zona": "ventagli", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "ricarica", "op": "", "param": "porta:3 |in_tondo,in_alternativa"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1 |in_tondo"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ribaltamenti del pozzo", "max": 9, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"disposizione": "ore", "etichetta": "Quadrante", "n": 12, "nome": "quadrante", "sistemate": true, "tipo": "circolare"}, {"etichetta": "Ventaglietti", "n": 12, "nome": "ventagli", "tipo": "colonne"}]}
