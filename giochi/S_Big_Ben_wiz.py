from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Big_Ben_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 pile da 3 carte (36 in tutto), in cerchio attorno all'orologio.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 56 carte coperte.\n"
        "- Altre zone: 12 basi in cerchio come le ore, dal 2 di fiori alle 9 al Re di quadri alle 8; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 12, in salita per seme fino al valore dell'ora in cui si trovano; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile in discesa per seme, con il Re sull'Asso, solo se la pila ha almeno 3 carte.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: le pile con meno di 3 carte si riempiono dal tallone, fino ad averne 3.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata», oppure si riempiono le pile con meno di 3 carte.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: ogni base mostra il valore della sua ora: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; le carte del pozzo non servono a riempire le pile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "nome": "colonne",
                "tipo": "circolare",
                "etichetta": "Cerchio esterno",
                "n": 12,
                "disposizione": "ore"
            },
            {
                "nome": "basi",
                "tipo": "circolare",
                "etichetta": "Orologio (basi)",
                "n": 12,
                "disposizione": "ore",
                "sistemate": True
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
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
    "id": "analizzatore/S_Big_Ben_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BigBenWiz:
    """Logica di una singola partita a S_Big_Ben_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.colonne: list = [[] for _ in range(12)]  # 12 pile
        self.basi: list = [[] for _ in range(12)]  # 12 pile
        self.pozzo: list = []  # pila singola
        self.tallone: list = []  # pila singola
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('6', 'f', False), ('7', 'c', False), ('8', 'p', False), ('9', 'q', False), ('10', 'f', False), ('J', 'c', False), ('Q', 'p', False), ('K', 'q', False), ('2', 'f', False), ('3', 'c', False), ('4', 'p', False), ('5', 'q', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi[_i % len(self.basi)].append(_c)
        # colonne: per_pila (3)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 3])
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
                    "type": "s_big_ben_wiz",
                    "data": {
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "tallone": list(getattr(self, "tallone", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base         ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,stesso_seme,giro,fino_posto  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,stesso_seme,giro,fino_posto  EFF nessuno
    # MOSSA colonna_colonna      ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE costruzione  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA pozzo_colonna        pozzo(pozzo) -> ogni_pila(zona)(colonne)  SE costruzione  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA riempi_vuota         cima(zona)(tallone) -> ogni_pila(zona)(colonne)  SE sempre  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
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

    def _mosse_colonna_base(self, stato) -> list:
        """Mosse legali: colonna_base - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and self._rango(_a_carta) != _i_a + 1:
                    mosse.append(('colonna_base', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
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
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_colonna(self, stato) -> list:
        """Mosse legali: colonna_colonna - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se costruzione"""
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
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('colonna_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ammesse_colonna_colonna(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.colonne[_m[3]]) >= 3]

    def _mosse_pozzo_colonna(self, stato) -> list:
        """Mosse legali: pozzo_colonna - pozzo(pozzo) -> ogni_pila(zona)(colonne) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('pozzo_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_colonna(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.colonne[_m[3]]) >= 3]

    def _mosse_riempi_vuota(self, stato) -> list:
        """Mosse legali: riempi_vuota - cima(zona)(tallone) -> ogni_pila(zona)(colonne) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('riempi_vuota', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_vuota(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi_vuota(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.colonne[_m[3]]) + _m[2] <= 3]

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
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
            self._giri_pesca += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_colonna_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._ammesse_colonna_colonna(self._mosse_colonna_colonna(stato))
        mosse += self._ammesse_pozzo_colonna(self._mosse_pozzo_colonna(stato))
        mosse += self._ammesse_riempi_vuota(self._mosse_riempi_vuota(stato))
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base':
            stato = self._applica_colonna_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'colonna_colonna':
            stato = self._applica_colonna_colonna(stato, mossa)
        elif tipo == 'pozzo_colonna':
            stato = self._applica_pozzo_colonna(stato, mossa)
        elif tipo == 'riempi_vuota':
            stato = self._applica_riempi_vuota(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'colonne': [list(_p) for _p in self.colonne],
            'basi': [list(_p) for _p in self.basi],
            'pozzo': list(self.pozzo),
            'tallone': list(self.tallone),
        }

    def _ripristina(self, salvato: dict):
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.basi = [list(_p) for _p in salvato['basi']]
        self.pozzo = list(salvato['pozzo'])
        self.tallone = list(salvato['tallone'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.colonne)), tuple(map(tuple, self.basi)), tuple(self.pozzo), tuple(self.tallone),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pozzo,colonne)."""
        return len(self.tallone) + len(self.pozzo) + sum(len(_p) for _p in self.colonne)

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
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.colonne):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and (self._rango(_sotto) - self._rango(_su)) % len(self.VALORI) == 1:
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

    engine = GameEngine(game_class=BigBenWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Big_Ben_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 250, 249
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.44), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── colonne (circolare) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((12 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(250 * _sc), int(249 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 12, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 12, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    import math as _math
    from core.geometria import posto_in_cerchio as _posto_cerchio
    _colonne_lst  = colonne_raw if isinstance(colonne_raw, list) else []
    _cx_colonne   = _colonne_x0 + _colonne_w // 2
    _cy_colonne   = _colonne_y0 + _colonne_h // 2
    _raggio_colonne = max(min(_colonne_w, _colonne_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(12):
        _cs, _sn = _posto_cerchio(_ci, 12, "ore")   # le ore: la prima è l'una
        _pila = _colonne_lst[_ci] if _ci < len(_colonne_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_colonne + _raggio_colonne * _cs) - 24,
            "y":        int(_cy_colonne + _raggio_colonne * _sn) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    # ── basi (circolare) ──
    _basi_x0 = margin_x + int((46 - BB_X) * _sx)
    _basi_y0 = margin_y + int((46 - BB_Y) * _sy)
    _basi_w, _basi_h = int(179 * _sc), int(179 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 12, CARD_W + 4), 0
    _basi_nc, _basi_dr = 12, 0   # una sola fila
    basi_raw = data.get("basi", [])
    import math as _math
    from core.geometria import posto_in_cerchio as _posto_cerchio
    _basi_lst  = basi_raw if isinstance(basi_raw, list) else []
    _cx_basi   = _basi_x0 + _basi_w // 2
    _cy_basi   = _basi_y0 + _basi_h // 2
    _raggio_basi = max(min(_basi_w, _basi_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(12):
        _cs, _sn = _posto_cerchio(_ci, 12, "ore")   # le ore: la prima è l'una
        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_basi + _raggio_basi * _cs) - 24,
            "y":        int(_cy_basi + _raggio_basi * _sn) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((142 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((112 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(48 * _sc)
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

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((92 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((112 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(48 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La carta in cima al pozzo resta giocabile sulle basi e sulle pile esterne: la pagina dice solo che le carte non giocabili vanno nel pozzo e che il pozzo non può colmare i vuoti.", "La carta girata dal tallone passa sempre dal pozzo, da cui può essere giocata subito.", "Si sposta una sola carta alla volta: la pagina parla solo delle carte in cima alle pile.", "Il tallone si può girare in qualsiasi momento: la pagina lo presenta come rimedio quando non ci sono mosse.", "La continuità («Aces placed over Kings in the inner circle and vice versa in the outer circle») è intesa così: sulle basi l'Asso va sul Re, sulle pile esterne il Re va sull'Asso.", "Approssimazione: sulle basi si usa la salita per seme senza il passaggio dal Re all'Asso, e sulle pile esterne la discesa per seme senza il passaggio dall'Asso al Re.", "Approssimazione: dal tallone si riempie solo una pila completamente vuota, con una carta.", "Approssimazione: le basi ricevono una carta casuale ciascuna invece delle 12 carte prescritte."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da 3 carte (36 in tutto), in cerchio attorno all'orologio.\n- Carte coperte: nessuna.\n- Tallone: 56 carte coperte.\n- Altre zone: 12 basi in cerchio come le ore, dal 2 di fiori alle 9 al Re di quadri alle 8; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 12, in salita per seme fino al valore dell'ora in cui si trovano; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa per seme, con il Re sull'Asso, solo se la pila ha almeno 3 carte.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: le pile con meno di 3 carte si riempiono dal tallone, fino ad averne 3.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata», oppure si riempiono le pile con meno di 3 carte.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: ogni base mostra il valore della sua ora: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; le carte del pozzo non servono a riempire le pile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da 3 carte (36 in tutto), in cerchio attorno all'orologio.\n- Carte coperte: nessuna.\n- Tallone: 56 carte coperte.\n- Altre zone: 12 basi in cerchio come le ore, dal 2 di fiori alle 9 al Re di quadri alle 8; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 12, in salita per seme fino al valore dell'ora in cui si trovano; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa per seme, con il Re sull'Asso, solo se la pila ha almeno 3 carte.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: le pile con meno di 3 carte si riempiono dal tallone, fino ad averne 3.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata», oppure si riempiono le pile con meno di 3 carte.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: ogni base mostra il valore della sua ora: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; le carte del pozzo non servono a riempire le pile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Big_Ben_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Big Ben", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si sposta una sola carta alla volta: la pagina parla solo delle carte in cima alle pile.", "modifiche": [["m", "colonna_colonna", {"da": "sequenza(zona)"}]], "frasi": [["Si sposta una sola carta alla volta: la pagina parla solo delle carte in cima alle pile.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "La carta in cima al pozzo resta giocabile sulle basi e sulle pile esterne: la pagina dice solo che le carte non giocabili vanno nel pozzo e che il pozzo non può colmare i vuoti.", "modifiche": [["cp", "pozzo_colonna", "pozzo_colonna_vuota", {"condizione": "zona_vuota", "param": ""}]], "frasi": [["La carta in cima al pozzo resta giocabile sulle basi e sulle pile esterne: la pagina dice solo che le carte non giocabili vanno nel pozzo e che il pozzo non può colmare i vuoti.", "Risposta «No»: il pozzo può colmare i vuoti."]]}, {"assunzione": "Il tallone si può girare in qualsiasi momento: la pagina lo presenta come rimedio quando non ci sono mosse.", "modifiche": [["q", "pesca", "ripiego"]], "frasi": [["Il tallone si può girare in qualsiasi momento: la pagina lo presenta come rimedio quando non ci sono mosse.", "Risposta «No»: il tallone si gira solo quando non ci sono altre mosse."]]}], "note": ["La carta girata dal tallone passa sempre dal pozzo, da cui può essere giocata subito.", "La continuità («Aces placed over Kings in the inner circle and vice versa in the outer circle») è intesa così: sulle basi l'Asso va sul Re, sulle pile esterne il Re va sull'Asso."]}, "builder_originale": null, "designer": [{"h": 249, "label": "Cerchio esterno", "nome": "colonne", "props": {"disposizione": "ore", "n": 12, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 250, "x": 12, "y": 12}, {"h": 179, "label": "Orologio (basi)", "nome": "basi", "props": {"disposizione": "ore", "n": 12, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 179, "x": 46, "y": 46}, {"h": 48, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 142, "y": 112}, {"h": 48, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 92, "y": 112}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "6:f,7:c,8:p,9:q,10:f,J:c,Q:p,K:q,2:f,3:c,4:p,5:q", "schema": "scelte", "zona": "basi"}, {"carte": 3, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 56, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da 3 carte (36 in tutto), in cerchio attorno all'orologio.\n- Carte coperte: nessuna.\n- Tallone: 56 carte coperte.\n- Altre zone: 12 basi in cerchio come le ore, dal 2 di fiori alle 9 al Re di quadri alle 8; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 12, in salita per seme fino al valore dell'ora in cui si trovano; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa per seme, con il Re sull'Asso, solo se la pila ha almeno 3 carte.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: le pile con meno di 3 carte si riempiono dal tallone, fino ad averne 3.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata», oppure si riempiono le pile con meno di 3 carte.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: ogni base mostra il valore della sua ora: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; le carte del pozzo non servono a riempire le pile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Big_Ben_wiz", "risultato": "carte_in(tallone,pozzo,colonne)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base", "op": "", "param": "sale,stesso_seme,giro,fino_posto"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "", "param": "sale,stesso_seme,giro,fino_posto"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_colonna", "op": "", "param": "scende,stesso_seme,giro | min:3"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_colonna", "op": "", "param": "scende,stesso_seme,giro | min:3"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_vuota", "op": "", "param": "| max:3"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "ore", "etichetta": "Cerchio esterno", "n": 12, "nome": "colonne", "tipo": "circolare"}, {"disposizione": "ore", "etichetta": "Orologio (basi)", "n": 12, "nome": "basi", "sistemate": true, "tipo": "circolare"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}]}
