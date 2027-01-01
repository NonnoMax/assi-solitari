from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Triangle_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una piramide rovesciata di 7 file, da 7 carte in alto a una in basso (28 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 24 carte coperte.\n"
        "- Altre zone: posto per la carta girata e pozzo, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle della piramide non coperte da carte della fila sotto, la carta girata e la cima del pozzo.\n"
        "- Eliminazioni: un Re da solo o due carte che insieme fanno 13.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta girata, se non serve, va sul pozzo.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: si gira una carta alla volta, che va eliminata o messa sul pozzo prima di girare la successiva.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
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
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Carta pescata"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "eliminate",
                "tipo": "scarti",
                "etichetta": "Carte eliminate"
            },
            {
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte rimaste",
                "conta": "carte_rimaste"
            },
            {
                "nome": "piramide",
                "tipo": "griglia",
                "etichetta": "Piramide rovesciata",
                "n": 28,
                "disposizione": "celle:0,0;1,0;2,0;3,0;4,0;5,0;6,0;0.5,0.5;1.5,0.5;2.5,0.5;3.5,0.5;4.5,0.5;5.5,0.5;1,1;2,1;3,1;4,1;5,1;1.5,1.5;2.5,1.5;3.5,1.5;4.5,1.5;2,2;3,2;4,2;2.5,2.5;3.5,2.5;3,3"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Triangle_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class TriangleWiz:
    """Logica di una singola partita a S_Triangle_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pescata: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.eliminate: list = []  # pila singola (carte uscite dal gioco)
        self.rimaste: int = 0  # contatore
        self.piramide: list = [[] for _ in range(28)]  # 28 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # piramide: per_pila (1)
        for _i in range(len(self.piramide)):
            self.piramide[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_triangle_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pescata": list(getattr(self, "pescata", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "eliminate": list(getattr(self, "eliminate", [])),
                        "rimaste": self._carte_rimaste(),
                        "piramide": [list(c) for c in getattr(self, "piramide", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA re_piramide          ogni_pila(zona)(piramide) -> fuori_gioco(eliminate)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA re_pescata           cima(zona)(pescata) -> fuori_gioco(eliminate)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA re_pozzo             pozzo(pozzo) -> fuori_gioco(eliminate)  SE valori_elenco  PAR K  EFF nessuno
    # MOSSA coppia               coppia(zona)(piramide,pescata,pozzo) -> fuori_gioco(eliminate)  SE somma_target  PAR 13  EFF nessuno
    # MOSSA scarta               cima(zona)(pescata) -> pozzo(pozzo)  SE sempre  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> cima(zona)(pescata)  SE zona_vuota  PAR 1  EFF nessuno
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

    def _mosse_re_piramide(self, stato) -> list:
        """Mosse legali: re_piramide - ogni_pila(zona)(piramide) -> fuori_gioco(eliminate) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.piramide) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.eliminate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('K',):
                    mosse.append(('re_piramide', _i_da, _k, _i_a))
        return mosse

    def _applica_re_piramide(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.piramide[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.eliminate.extend(_carte)
        return stato

    def _ammesse_re_piramide(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _libera(_i):  # piramide con la punta in basso: file di 7, 6, …, 1
            _n, _primo = next(_k for _k in range(1, 20) if _k * (_k + 1) // 2 >= len(self.piramide)), 0
            while _i >= _primo + _n:
                _primo, _n = _primo + _n, _n - 1
            _c, _sotto = _i - _primo, _primo + _n
            return not any(self.piramide[_sotto + _k] for _k in (_c - 1, _c) if 0 <= _k < _n - 1)

        return [_m for _m in mosse
                if _libera(_m[1])]

    def _mosse_re_pescata(self, stato) -> list:
        """Mosse legali: re_pescata - cima(zona)(pescata) -> fuori_gioco(eliminate) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.eliminate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('K',):
                    mosse.append(('re_pescata', _i_da, _k, _i_a))
        return mosse

    def _applica_re_pescata(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.eliminate.extend(_carte)
        return stato

    def _mosse_re_pozzo(self, stato) -> list:
        """Mosse legali: re_pozzo - pozzo(pozzo) -> fuori_gioco(eliminate) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.eliminate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('K',):
                    mosse.append(('re_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_re_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.eliminate.extend(_carte)
        return stato

    def _mosse_coppia(self, stato) -> list:
        """Mosse legali: coppia - coppia(piramide, pescata, pozzo) fuori dal gioco se somma_target"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.piramide):
            if _p:
                _libere.append((('piramide', _i, -1), _p[-1]))
        if self.pescata:
            _libere.append((('pescata', None, -1), self.pescata[-1]))
        if self.pozzo:
            _libere.append((('pozzo', None, -1), self.pozzo[-1]))
        _libere = [_x for _x in _libere if self._rango(_x[1]) < 13]
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if sum(self._rango(_c) for _c in _g) == 13:
                        mosse.append(('coppia', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.eliminate.append(_pila.pop(_pos))
        return stato

    def _ammesse_coppia(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _libera(_i):  # piramide con la punta in basso: file di 7, 6, …, 1
            _n, _primo = next(_k for _k in range(1, 20) if _k * (_k + 1) // 2 >= len(self.piramide)), 0
            while _i >= _primo + _n:
                _primo, _n = _primo + _n, _n - 1
            _c, _sotto = _i - _primo, _primo + _n
            return not any(self.piramide[_sotto + _k] for _k in (_c - 1, _c) if 0 <= _k < _n - 1)

        return [_m for _m in mosse
                if all(_libera(_p[1]) for _p in _m[1] if _p[0] == 'piramide')]

    def _mosse_scarta(self, stato) -> list:
        """Mosse legali: scarta - cima(zona)(pescata) -> pozzo(pozzo) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pozzo)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('scarta', _i_da, _k, _i_a))
        return mosse

    def _applica_scarta(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzo.extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pescata; ribalta pescata quando tallone è vuoto."""
        if self.tallone and not self.pescata:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pescata.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pescata[::-1]
            self.pescata.clear()
            self._giri_pesca += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_re_piramide(self._mosse_re_piramide(stato))
        mosse += self._mosse_re_pescata(stato)
        mosse += self._mosse_re_pozzo(stato)
        mosse += self._ammesse_coppia(self._mosse_coppia(stato))
        mosse += self._mosse_scarta(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 're_piramide':
            stato = self._applica_re_piramide(stato, mossa)
        elif tipo == 're_pescata':
            stato = self._applica_re_pescata(stato, mossa)
        elif tipo == 're_pozzo':
            stato = self._applica_re_pozzo(stato, mossa)
        elif tipo == 'coppia':
            stato = self._applica_coppia(stato, mossa)
        elif tipo == 'scarta':
            stato = self._applica_scarta(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pescata': list(self.pescata),
            'pozzo': list(self.pozzo),
            'eliminate': list(self.eliminate),
            'rimaste': self.rimaste,
            'piramide': [list(_p) for _p in self.piramide],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pescata = list(salvato['pescata'])
        self.pozzo = list(salvato['pozzo'])
        self.eliminate = list(salvato['eliminate'])
        self.rimaste = salvato['rimaste']
        self.piramide = [list(_p) for _p in salvato['piramide']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pescata), tuple(self.pozzo), tuple(self.eliminate), self.rimaste, tuple(map(tuple, self.piramide)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.eliminate))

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
    engine = GameEngine(game_class=TriangleWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Triangle_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.01), max(_sc, 1.01)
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

    # ── pescata (pila) ──
    _pescata_x0 = margin_x + int((47 - BB_X) * _sx)
    _pescata_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pescata_w, _pescata_h = int(40 * _sc), int(64 * _sc)
    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0
    _pescata_nc, _pescata_dr = 5, 0   # una sola fila
    pescata_raw = data.get("pescata", [])
    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []
    _pescata_top = _pescata_lst[-1] if _pescata_lst else None
    nodi.append({
        "carta":      _pescata_top,
        "x":          _pescata_x0,
        "y":          _pescata_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pescata_top is None,
        "depth":      len(_pescata_lst),
        "carte":      len(_pescata_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((83 - BB_X) * _sx)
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

    # ── eliminate (scarti) ──
    _eliminate_x0 = margin_x + int((272 - BB_X) * _sx)
    _eliminate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _eliminate_w, _eliminate_h = int(40 * _sc), int(64 * _sc)
    _eliminate_dx, _eliminate_dy = max(_eliminate_w // 5, CARD_W + 4), 0
    _eliminate_nc, _eliminate_dr = 5, 0   # una sola fila
    eliminate_raw = data.get("eliminate", [])
    _eliminate_lst = eliminate_raw if isinstance(eliminate_raw, list) else []
    _eliminate_top = _eliminate_lst[-1] if _eliminate_lst else None
    nodi.append({
        "carta":      _eliminate_top,
        "x":          _eliminate_x0,
        "y":          _eliminate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _eliminate_top is None,
        "depth":      len(_eliminate_lst),
        "carte":      len(_eliminate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((195 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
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

    # ── piramide (griglia) ──
    _piramide_x0 = margin_x + int((41 - BB_X) * _sx)
    _piramide_y0 = margin_y + int((83 - BB_Y) * _sy)
    _piramide_w, _piramide_h = int(236 * _sc), int(284 * _sc)
    _piramide_nc = 6   # pile per riga
    _piramide_dx, _piramide_dy = max(_piramide_w // _piramide_nc, CARD_W + 4), 0
    _piramide_dr = max(_piramide_h // 5, CARD_H + 4)   # passo tra le righe
    piramide_raw = data.get("piramide", [])
    _piramide_lst = piramide_raw if isinstance(piramide_raw, list) else []
    _piramide_cop = data.get("piramide_coperte", [0] * len(_piramide_lst))
    for _ci, (_x, _y) in enumerate([(0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (3.0, 0.0), (4.0, 0.0), (5.0, 0.0), (6.0, 0.0), (0.5, 0.5), (1.5, 0.5), (2.5, 0.5), (3.5, 0.5), (4.5, 0.5), (5.5, 0.5), (1.0, 1.0), (2.0, 1.0), (3.0, 1.0), (4.0, 1.0), (5.0, 1.0), (1.5, 1.5), (2.5, 1.5), (3.5, 1.5), (4.5, 1.5), (2.0, 2.0), (3.0, 2.0), (4.0, 2.0), (2.5, 2.5), (3.5, 2.5), (3.0, 3.0)]):
        _pila = _piramide_lst[_ci] if _ci < len(_piramide_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _piramide_cop[_ci] if isinstance(_piramide_cop, list) and _ci < len(_piramide_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _piramide_x0 + int(_x * (CARD_W + GAP_X)),
            "y":          _piramide_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice solo che la distribuzione iniziale è una piramide rovesciata e rimanda a un sito esterno, non consultato. Tutte le altre regole sono quelle della Piramide base descritta nella sezione «Rules».", "«Rovesciata» è intesa come file da 7, 6, 5, 4, 3, 2 e 1 carte dall'alto, ognuna sovrapposta alla precedente, con la sola punta libera all'inizio. Se si capovolgesse solo il disegno, lasciando libere le 7 carte della fila lunga, il gioco coinciderebbe con la Piramide.", "Vittoria: la pagina dà il punteggio come carte rimaste nella piramide (0 = perfetto), ma dice anche che per vincere vanno eliminate tutte le carte, comprese quelle del tallone. Si è scelta la seconda regola, e il risultato conta tutte le carte non eliminate.", "Il tallone si scorre una volta sola: i giri supplementari compaiono solo come varianti (Par Pyramid ne concede due).", "Si eliminano solo carte completamente libere: non si può abbinare una carta a quella che essa stessa copre, cosa ammessa solo da alcune varianti.", "La carta appena pescata ha un posto suo, per poterla abbinare alla cima del pozzo; se non si usa, passa nel pozzo.", "Mazzo da 52 carte con somma 13; il mazzo spagnolo da 48 carte con somma 12 non è considerato.", "La piramide rovesciata è disegnata come una griglia: le file sono di 7, 6, 5… carte, una di seguito all'altra."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide rovesciata di 7 file, da 7 carte in alto a una in basso (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: posto per la carta girata e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto, la carta girata e la cima del pozzo.\n- Eliminazioni: un Re da solo o due carte che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: la carta girata, se non serve, va sul pozzo.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si gira una carta alla volta, che va eliminata o messa sul pozzo prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide rovesciata di 7 file, da 7 carte in alto a una in basso (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: posto per la carta girata e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto, la carta girata e la cima del pozzo.\n- Eliminazioni: un Re da solo o due carte che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: la carta girata, se non serve, va sul pozzo.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si gira una carta alla volta, che va eliminata o messa sul pozzo prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Pyramid_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Triangle (Piramide rovesciata)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La piramide rovesciata è disegnata come una griglia: le file sono di 7, 6, 5… carte, una di seguito all'altra."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Carta pescata", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 83, "y": 12}, {"h": 64, "label": "Carte eliminate", "nome": "eliminate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 272, "y": 12}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 195, "y": 12}, {"h": 284, "label": "Piramide rovesciata", "nome": "piramide", "props": {"disposizione": "celle:0,0;1,0;2,0;3,0;4,0;5,0;6,0;0.5,0.5;1.5,0.5;2.5,0.5;3.5,0.5;4.5,0.5;5.5,0.5;1,1;2,1;3,1;4,1;5,1;1.5,1.5;2.5,1.5;3.5,1.5;4.5,1.5;2,2;3,2;4,2;2.5,2.5;3.5,2.5;3,3", "n": 28, "n_cols": 6, "n_rows": 5, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 236, "x": 41, "y": 83}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "piramide"}, {"carte": 24, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante 11, Donna 12, Re 13.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide rovesciata di 7 file, da 7 carte in alto a una in basso (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 24 carte coperte.\n- Altre zone: posto per la carta girata e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto, la carta girata e la cima del pozzo.\n- Eliminazioni: un Re da solo o due carte che insieme fanno 13.\n- Basi: non applicabile.\n- Spostamenti: la carta girata, se non serve, va sul pozzo.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si gira una carta alla volta, che va eliminata o messa sul pozzo prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Triangle_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "piramide", "effetto": "nessuno", "nome": "re_piramide", "op": "", "param": "K | rovesciata:piramide"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "re_pescata", "op": "", "param": "K"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "valori_elenco", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "re_pozzo", "op": "", "param": "K"}, {"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "somma_target", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "piramide,pescata,pozzo", "effetto": "nessuno", "nome": "coppia", "op": "", "param": "13 | rovesciata:piramide"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "scarta", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta pescata", "nome": "pescata", "tipo": "pila"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Carte eliminate", "nome": "eliminate", "tipo": "scarti"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}, {"disposizione": "celle:0,0;1,0;2,0;3,0;4,0;5,0;6,0;0.5,0.5;1.5,0.5;2.5,0.5;3.5,0.5;4.5,0.5;5.5,0.5;1,1;2,1;3,1;4,1;5,1;1.5,1.5;2.5,1.5;3.5,1.5;4.5,1.5;2,2;3,2;4,2;2.5,2.5;3.5,2.5;3,3", "etichetta": "Piramide rovesciata", "n": 28, "nome": "piramide", "tipo": "griglia"}]}
