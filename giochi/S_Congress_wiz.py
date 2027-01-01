from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Congress_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 pile da una carta (8 in tutto), in due file da 4.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 96 carte coperte.\n"
        "- Altre zone: pozzo e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile in discesa, di qualsiasi seme.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila vuota va qualsiasi carta, dal pozzo o dal tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; riempire una pila vuota non è obbligatorio.\n"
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
                "nome": "basi1",
                "tipo": "basi_seme",
                "etichetta": "Basi (primo mazzo)"
            },
            {
                "nome": "basi2",
                "tipo": "basi_seme",
                "etichetta": "Basi (secondo mazzo)"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Tavolo",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Congress_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CongressWiz:
    """Logica di una singola partita a S_Congress_wiz."""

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
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.basi1: dict = {s: [] for s in semi}  # basi per seme
        self.basi2: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: per_pila (1)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_congress_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi1": {s: list(v) for s, v in getattr(self, "basi1", {}).items()},
                        "basi2": {s: list(v) for s, v in getattr(self, "basi2", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base1        ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA colonna_base2        ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base1          pozzo(pozzo) -> base_del_seme(zona)(basi1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base2          pozzo(pozzo) -> base_del_seme(zona)(basi2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA colonna_colonna      ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE scende  EFF nessuno
    # MOSSA pozzo_colonna        pozzo(pozzo) -> ogni_pila(zona)(colonne)  SE scende o zona_vuota  EFF nessuno
    # MOSSA tallone_spazio       cima(zona)(tallone) -> ogni_pila(zona)(colonne)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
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

    def _mosse_colonna_base1(self, stato) -> list:
        """Mosse legali: colonna_base1 - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base1', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi1[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base2(self, stato) -> list:
        """Mosse legali: colonna_base2 - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi2[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base1(self, stato) -> list:
        """Mosse legali: pozzo_base1 - pozzo(pozzo) -> base_del_seme(zona)(basi1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_base1', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi1[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base2(self, stato) -> list:
        """Mosse legali: pozzo_base2 - pozzo(pozzo) -> base_del_seme(zona)(basi2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi2[_i_a].extend(_carte)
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

    def _mosse_pozzo_colonna(self, stato) -> list:
        """Mosse legali: pozzo_colonna - pozzo(pozzo) -> ogni_pila(zona)(colonne) se scende o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('pozzo_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_spazio(self, stato) -> list:
        """Mosse legali: tallone_spazio - cima(zona)(tallone) -> ogni_pila(zona)(colonne) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_spazio', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_spazio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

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
        mosse += self._mosse_colonna_base1(stato)
        mosse += self._mosse_colonna_base2(stato)
        mosse += self._mosse_pozzo_base1(stato)
        mosse += self._mosse_pozzo_base2(stato)
        mosse += self._mosse_colonna_colonna(stato)
        mosse += self._mosse_pozzo_colonna(stato)
        mosse += self._mosse_tallone_spazio(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base1':
            stato = self._applica_colonna_base1(stato, mossa)
        elif tipo == 'colonna_base2':
            stato = self._applica_colonna_base2(stato, mossa)
        elif tipo == 'pozzo_base1':
            stato = self._applica_pozzo_base1(stato, mossa)
        elif tipo == 'pozzo_base2':
            stato = self._applica_pozzo_base2(stato, mossa)
        elif tipo == 'colonna_colonna':
            stato = self._applica_colonna_colonna(stato, mossa)
        elif tipo == 'pozzo_colonna':
            stato = self._applica_pozzo_colonna(stato, mossa)
        elif tipo == 'tallone_spazio':
            stato = self._applica_tallone_spazio(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi1': {_s: list(_p) for _s, _p in self.basi1.items()},
            'basi2': {_s: list(_p) for _s, _p in self.basi2.items()},
            'colonne': [list(_p) for _p in self.colonne],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi1 = {_s: list(_p) for _s, _p in salvato['basi1'].items()}
        self.basi2 = {_s: list(_p) for _s, _p in salvato['basi2'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(tuple(_p) for _p in self.basi1.values()), tuple(tuple(_p) for _p in self.basi2.values()), tuple(map(tuple, self.colonne)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi1.values()) + sum(len(p) for p in self.basi2.values()))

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

    engine = GameEngine(game_class=CongressWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Congress_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.93), max(_sc, 0.75)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((41 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)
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

    # ── basi1 (basi_seme) ──
    _basi1_x0 = margin_x + int((77 - BB_X) * _sx)
    _basi1_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi1_w, _basi1_h = int(112 * _sc), int(71 * _sc)
    _basi1_dx, _basi1_dy = max(_basi1_w // 4, CARD_W + 4), 0
    _basi1_nc, _basi1_dr = 4, 0   # una sola fila
    basi1_raw = data.get("basi1", {})
    _semi_ord_basi1 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi1):
        _p = basi1_raw.get(_s, []) if isinstance(basi1_raw, dict) \
            else (basi1_raw[_i] if _i < len(basi1_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi1_x0 + (_i % _basi1_nc) * _basi1_dx,
            "y":          _basi1_y0 + (_i // _basi1_nc) * _basi1_dr + _i * _basi1_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi2 (basi_seme) ──
    _basi2_x0 = margin_x + int((195 - BB_X) * _sx)
    _basi2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi2_w, _basi2_h = int(112 * _sc), int(71 * _sc)
    _basi2_dx, _basi2_dy = max(_basi2_w // 4, CARD_W + 4), 0
    _basi2_nc, _basi2_dr = 4, 0   # una sola fila
    basi2_raw = data.get("basi2", {})
    _semi_ord_basi2 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi2):
        _p = basi2_raw.get(_s, []) if isinstance(basi2_raw, dict) \
            else (basi2_raw[_i] if _i < len(basi2_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi2_x0 + (_i % _basi2_nc) * _basi2_dx,
            "y":          _basi2_y0 + (_i // _basi2_nc) * _basi2_dr + _i * _basi2_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((108 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(296 * _sc), int(259 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le due colonne da 4 carte sono 8 pile del tavolo con una carta scoperta ciascuna, su cui si costruisce separatamente.", "Le basi sono 8, due per seme (la pagina non ne dice il numero, ma servono per le 104 carte). Gli Assi non sono distribuiti in partenza: quella è la variante Parliament.", "Un posto vuoto si riempie solo con la cima del tallone o del pozzo, non con una carta di un'altra pila del tavolo.", "Il riempimento di un posto vuoto non è obbligatorio né immediato: il giocatore sceglie quando farlo e da dove prendere la carta (la pagina non lo precisa).", "La carta in cima al pozzo può andare sia sulle basi sia sulle pile del tavolo.", "Si può girare una carta dal tallone anche se restano mosse sul tavolo: la pagina dice di farlo quando non se ne possono fare, qui è solo l'ultima per priorità.", "«Si distribuisce una sola volta» significa che il pozzo non si ribalta mai per tornare tallone.", "Le carte sulle basi non tornano sul tavolo.", "Sul tavolo non si va dall'Asso al Re: su un Asso non si può mettere nulla.", "Disposizione sullo schermo: le 8 pile del tavolo sono in un'unica riga sotto le basi, invece che in due colonne ai lati; le regole non cambiano."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile da una carta (8 in tutto), in due file da 4.\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; riempire una pila vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile da una carta (8 in tutto), in due file da 4.\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; riempire una pila vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Congress_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Congress", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte sulle basi non tornano sul tavolo.", "modifiche": [["cp", "colonna_colonna", "riporta_basi1", {"da": "base_del_seme(zona)", "da_zona": "basi1", "effetto": "nessuno"}], ["cp", "riporta_basi1", "riporta_basi2", {"da": "base_del_seme(zona)", "da_zona": "basi2", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non tornano sul tavolo.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Un posto vuoto si riempie solo con la cima del tallone o del pozzo, non con una carta di un'altra pila del tavolo.", "modifiche": [["m", "colonna_colonna", {"condizione2": "zona_vuota", "op": "o"}]], "frasi": [["Un posto vuoto si riempie solo con la cima del tallone o del pozzo, non con una carta di un'altra pila del tavolo.", "Risposta «No»: un posto vuoto accetta anche la carta di un'altra pila."]]}, {"assunzione": "Il riempimento di un posto vuoto non è obbligatorio né immediato: il giocatore sceglie quando farlo e da dove prendere la carta (la pagina non lo precisa).", "modifiche": [["q", "tallone_spazio", "obbligatoria"]], "frasi": [["Il riempimento di un posto vuoto non è obbligatorio né immediato: il giocatore sceglie quando farlo e da dove prendere la carta (la pagina non lo precisa).", "Risposta «No»: riempire un posto vuoto è obbligatorio."]]}, {"assunzione": "Si può girare una carta dal tallone anche se restano mosse sul tavolo: la pagina dice di farlo quando non se ne possono fare, qui è solo l'ultima per priorità.", "modifiche": [["q", "pesca", "ripiego"]], "frasi": [["Si può girare una carta dal tallone anche se restano mosse sul tavolo: la pagina dice di farlo quando non se ne possono fare, qui è solo l'ultima per priorità.", "Risposta «No»: si gira dal tallone solo quando non ci sono altre mosse."]]}, {"assunzione": "Disposizione sullo schermo: le 8 pile del tavolo sono in un'unica riga sotto le basi, invece che in due colonne ai lati; le regole non cambiano.", "modifiche": [["z", "colonne", {"tipo": "righe", "disposizione": "specchio"}], ["t", "colonne", {"tipo": "colonna", "x": 12, "y": 12, "w": 296, "h": 330, "props": {"tipo_zona": "righe", "disposizione": "specchio"}}], ["t", "basi1", {"tipo": "colonna", "x": 140, "y": 14, "w": 40, "h": 160}], ["t", "basi2", {"tipo": "colonna", "x": 140, "y": 178, "w": 40, "h": 160}], ["t", "tallone", {"x": 12, "y": 352}], ["t", "pozzo", {"x": 56, "y": 352}]], "frasi": [["Disposizione sullo schermo: le 8 pile del tavolo sono in un'unica riga sotto le basi, invece che in due colonne ai lati; le regole non cambiano.", "Risposta «No»: le 8 pile stanno in due colonne ai lati delle basi."]]}, {"assunzione": "Sul tavolo non si va dall'Asso al Re: su un Asso non si può mettere nulla.", "modifiche": [["m", "colonna_colonna", {"condizione": "scende_circolare"}], ["m", "pozzo_colonna", {"condizione": "scende_circolare"}]], "frasi": [["Sul tavolo non si va dall'Asso al Re: su un Asso non si può mettere nulla.", "Risposta «No»: sull'Asso si può posare il Re."]]}], "note": ["Disposizione sullo schermo: le 8 pile del tavolo sono in un'unica riga sotto le basi, invece che in due colonne ai lati; le regole non cambiano.", "La carta in cima al pozzo può andare sia sulle basi sia sulle pile del tavolo.", "Le basi sono 8, due per seme (la pagina non ne dice il numero, ma servono per le 104 carte). Gli Assi non sono distribuiti in partenza: quella è la variante Parliament.", "Le due colonne da 4 carte sono 8 pile del tavolo con una carta scoperta ciascuna, su cui si costruisce separatamente.", "«Si distribuisce una sola volta» significa che il pozzo non si ribalta mai per tornare tallone."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 41, "y": 12}, {"h": 71, "label": "Basi (primo mazzo)", "nome": "basi1", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 112, "x": 77, "y": 12}, {"h": 71, "label": "Basi (secondo mazzo)", "nome": "basi2", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 112, "x": 195, "y": 12}, {"h": 259, "label": "Tavolo", "nome": "colonne", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 108}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 96, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile da una carta (8 in tutto), in due file da 4.\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; riempire una pila vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Congress_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base2", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_colonna", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_colonna", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_spazio", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi (primo mazzo)", "nome": "basi1", "tipo": "basi_seme"}, {"etichetta": "Basi (secondo mazzo)", "nome": "basi2", "tipo": "basi_seme"}, {"etichetta": "Tavolo", "n": 8, "nome": "colonne", "tipo": "colonne"}]}
