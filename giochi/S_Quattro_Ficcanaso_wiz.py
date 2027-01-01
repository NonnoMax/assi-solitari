from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Quattro_Ficcanaso_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 pile di riserva da una carta (8 in tutto) e 4 pile operative da una carta (4 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 84 carte coperte.\n"
        "- Altre zone: 8 basi con gli Assi; 4 caselle dei ficcanaso, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila di riserva, di ogni pila operativa e di ogni casella.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile operative in discesa per seme, dalla riserva e dai ficcanaso, con una sola pila per ogni seme.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila operativa vuota va una carta della riserva o dei ficcanaso; in una casella vuota una carta della riserva.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni pila di riserva; le ultime 4 vanno nelle caselle dei ficcanaso.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: messi i ficcanaso, la riserva va sulle pile operative solo passando da una casella.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: fra le pile operative non si spostano carte; si può distribuire in qualsiasi momento.\n"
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
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "riserva",
                "tipo": "colonne",
                "etichetta": "Riserva",
                "n": 8
            },
            {
                "nome": "operative",
                "tipo": "colonne",
                "etichetta": "Operative",
                "n": 4
            },
            {
                "nome": "ficcanaso",
                "tipo": "griglia",
                "etichetta": "Ficcanaso",
                "n": 4
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Quattro_Ficcanaso_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class QuattroFiccanasoWiz:
    """Logica di una singola partita a S_Quattro_Ficcanaso_wiz."""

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
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.riserva: list = [[] for _ in range(8)]  # 8 pile
        self.operative: list = [[] for _ in range(4)]  # 4 pile
        self.ficcanaso: list = [[] for _ in range(4)]  # 4 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: assi (8)
        self._assi_aggiunti = 0  # assi che il mazzo non ha (mazzo senza assi)
        for _i, _p in enumerate(self.basi):  # un asso per pila, semi a giro
            _s = self.SEMI[_i % len(self.SEMI)]
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
            else:
                _asso = (self.VALORI[0], _s)  # mazzo senza assi: l'asso si aggiunge
                self._assi_aggiunti += 1
            _p.append(_asso)
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # operative: per_pila (1)
        for _i in range(len(self.operative)):
            self.operative[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_quattro_ficcanaso_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "operative": [list(c) for c in getattr(self, "operative", [])],
                        "ficcanaso": [list(c) for c in getattr(self, "ficcanaso", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_base         ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA operativa_base       ogni_pila(zona)(operative) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA ficcanaso_base       ogni_pila(zona)(ficcanaso) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_operativa    ogni_pila(zona)(riserva) -> ogni_pila(zona)(operative)  SE costruzione o zona_vuota  PAR scende,stesso_seme  EFF nessuno
    # MOSSA ficcanaso_operativa  ogni_pila(zona)(ficcanaso) -> ogni_pila(zona)(operative)  SE costruzione o zona_vuota  PAR scende,stesso_seme  EFF nessuno
    # MOSSA riserva_ficcanaso    ogni_pila(zona)(riserva) -> ogni_pila(zona)(ficcanaso)  SE zona_vuota  EFF nessuno
    # MOSSA ricarica_riserva     tallone(tallone) -> ogni_pila(zona)(riserva)  SE sempre  PAR lascia:4  EFF nessuno
    # MOSSA metti_ficcanaso      tallone(tallone) -> ogni_pila(zona)(ficcanaso)  SE zona_vuota  PAR ultime:4  EFF nessuno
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

    def _mosse_riserva_base(self, stato) -> list:
        """Mosse legali: riserva_base - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_operativa_base(self, stato) -> list:
        """Mosse legali: operativa_base - ogni_pila(zona)(operative) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.operative) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('operativa_base', _i_da, _k, _i_a))
        return mosse

    def _applica_operativa_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.operative[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_ficcanaso_base(self, stato) -> list:
        """Mosse legali: ficcanaso_base - ogni_pila(zona)(ficcanaso) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.ficcanaso) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('ficcanaso_base', _i_da, _k, _i_a))
        return mosse

    def _applica_ficcanaso_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.ficcanaso[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_operativa(self, stato) -> list:
        """Mosse legali: riserva_operativa - ogni_pila(zona)(riserva) -> ogni_pila(zona)(operative) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.operative))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1) or (_a_carta is None):
                    mosse.append(('riserva_operativa', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_operativa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.operative[_i_a].extend(_carte)
        return stato

    def _ammesse_riserva_operativa(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (any(self.ficcanaso)):
            return []
        return [_m for _m in mosse
                if (bool(self.operative[_m[3]]) or not any(_c[1] == self.riserva[_m[1]][-_m[2]][1] for _p in self.operative for _c in _p))]

    def _mosse_ficcanaso_operativa(self, stato) -> list:
        """Mosse legali: ficcanaso_operativa - ogni_pila(zona)(ficcanaso) -> ogni_pila(zona)(operative) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.ficcanaso) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.operative))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1) or (_a_carta is None):
                    mosse.append(('ficcanaso_operativa', _i_da, _k, _i_a))
        return mosse

    def _applica_ficcanaso_operativa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.ficcanaso[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.operative[_i_a].extend(_carte)
        return stato

    def _ammesse_ficcanaso_operativa(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.operative[_m[3]]) or not any(_c[1] == self.ficcanaso[_m[1]][-_m[2]][1] for _p in self.operative for _c in _p))]

    def _mosse_riserva_ficcanaso(self, stato) -> list:
        """Mosse legali: riserva_ficcanaso - ogni_pila(zona)(riserva) -> ogni_pila(zona)(ficcanaso) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.ficcanaso))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riserva_ficcanaso', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_ficcanaso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.ficcanaso[_i_a].extend(_carte)
        return stato

    def _mosse_ricarica_riserva(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di riserva, lasciandone 4 nel tallone."""
        if self.tallone and len(self.tallone) > 4:
            return [('ricarica_riserva', 'distribuisci', min(len(self.tallone) - 4, len(self.riserva)), None)]
        return []

    def _applica_ricarica_riserva(self, stato, mossa):
        for _i in range(mossa[2]):
            self.riserva[_i].append(self.tallone.pop())
        return stato

    def _mosse_metti_ficcanaso(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di ficcanaso; solo quando nel tallone restano al massimo 4 carte."""
        if self.tallone and not any(self.ficcanaso) and len(self.tallone) <= 4:
            return [('metti_ficcanaso', 'distribuisci', min(len(self.tallone), len(self.ficcanaso)), None)]
        return []

    def _applica_metti_ficcanaso(self, stato, mossa):
        for _i in range(mossa[2]):
            self.ficcanaso[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_riserva_base(stato)
        mosse += self._mosse_operativa_base(stato)
        mosse += self._mosse_ficcanaso_base(stato)
        mosse += self._ammesse_riserva_operativa(self._mosse_riserva_operativa(stato))
        mosse += self._ammesse_ficcanaso_operativa(self._mosse_ficcanaso_operativa(stato))
        mosse += self._mosse_riserva_ficcanaso(stato)
        mosse += self._mosse_ricarica_riserva(stato)
        mosse += self._mosse_metti_ficcanaso(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_base':
            stato = self._applica_riserva_base(stato, mossa)
        elif tipo == 'operativa_base':
            stato = self._applica_operativa_base(stato, mossa)
        elif tipo == 'ficcanaso_base':
            stato = self._applica_ficcanaso_base(stato, mossa)
        elif tipo == 'riserva_operativa':
            stato = self._applica_riserva_operativa(stato, mossa)
        elif tipo == 'ficcanaso_operativa':
            stato = self._applica_ficcanaso_operativa(stato, mossa)
        elif tipo == 'riserva_ficcanaso':
            stato = self._applica_riserva_ficcanaso(stato, mossa)
        elif tipo == 'ricarica_riserva':
            stato = self._applica_ricarica_riserva(stato, mossa)
        elif tipo == 'metti_ficcanaso':
            stato = self._applica_metti_ficcanaso(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi': [list(_p) for _p in self.basi],
            'riserva': [list(_p) for _p in self.riserva],
            'operative': [list(_p) for _p in self.operative],
            'ficcanaso': [list(_p) for _p in self.ficcanaso],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.operative = [list(_p) for _p in salvato['operative']]
        self.ficcanaso = [list(_p) for _p in salvato['ficcanaso']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.basi)), tuple(map(tuple, self.riserva)), tuple(map(tuple, self.operative)), tuple(map(tuple, self.ficcanaso)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi) - self._assi_aggiunti)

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

    engine = GameEngine(game_class=QuattroFiccanasoWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Quattro_Ficcanaso_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 16, 24, 240, 304
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 3.56), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((16 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((24 - BB_Y) * _sy)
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

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((80 - BB_X) * _sx)
    _basi_y0 = margin_y + int((24 - BB_Y) * _sy)
    _basi_w, _basi_h = int(128 * _sc), int(64 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 8, CARD_W + 4), 0
    _basi_nc, _basi_dr = 8, 0   # una sola fila
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(8):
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

    # ── riserva (colonne) ──
    _riserva_x0 = margin_x + int((80 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((64 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(128 * _sc), int(264 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 8, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 8, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    _riserva_sot = data.get("riserva_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _nc  = _riserva_cop[_ci] if _ci < len(_riserva_cop) else 0
        _ns  = _riserva_sot[_ci] if _ci < len(_riserva_sot) else 0
        _x   = _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr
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

    # ── operative (colonne) ──
    _operative_x0 = margin_x + int((16 - BB_X) * _sx)
    _operative_y0 = margin_y + int((64 - BB_Y) * _sy)
    _operative_w, _operative_h = int(48 * _sc), int(264 * _sc)
    _operative_dx, _operative_dy = max(_operative_w // 4, CARD_W + 4), 0
    _operative_nc, _operative_dr = 4, 0   # una sola fila
    operative_raw = data.get("operative", [])
    _operative_lst = operative_raw if isinstance(operative_raw, list) else []
    _operative_cop = data.get("operative_coperte", [0] * len(_operative_lst))
    _operative_sot = data.get("operative_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
        _col = _operative_lst[_ci] if _ci < len(_operative_lst) else []
        _nc  = _operative_cop[_ci] if _ci < len(_operative_cop) else 0
        _ns  = _operative_sot[_ci] if _ci < len(_operative_sot) else 0
        _x   = _operative_x0 + (_ci % _operative_nc) * _operative_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _operative_y0 + (_ci // _operative_nc) * _operative_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _operative_y0 + (_ci // _operative_nc) * _operative_dr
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

    # ── ficcanaso (griglia) ──
    _ficcanaso_x0 = margin_x + int((216 - BB_X) * _sx)
    _ficcanaso_y0 = margin_y + int((24 - BB_Y) * _sy)
    _ficcanaso_w, _ficcanaso_h = int(40 * _sc), int(267 * _sc)
    _ficcanaso_dx, _ficcanaso_dy = max(_ficcanaso_w // 4, CARD_W + 4), 0
    _ficcanaso_nc, _ficcanaso_dr = 4, 0   # una sola fila
    ficcanaso_raw = data.get("ficcanaso", [])
    _ficcanaso_lst = ficcanaso_raw if isinstance(ficcanaso_raw, list) else []
    for _ci in range(4):
        _col = _ficcanaso_lst[_ci] if _ci < len(_ficcanaso_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _ficcanaso_x0 + (_ci % _ficcanaso_nc) * _ficcanaso_dx,
            "y":          _ficcanaso_y0 + (_ci // _ficcanaso_nc) * _ficcanaso_dr + _ci * _ficcanaso_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le basi sono 8 pile senza distinzione di zona per seme, ognuna avviata da un Asso tolto dal mazzo; la regola stesso_seme_sale garantisce che salgano per seme.", "La pagina non dice se le operative possano spostarsi tra loro: qui non si spostano.", "La pagina non dice come si riempie un'operativa vuota: qui con qualsiasi carta della riserva (o dei Ficcanaso).", "Le operative si distribuiscono una carta per colonna (4 pile); la riserva è di 8 pile da una carta, di cui è libera solo la carta in fondo.", "Le ricariche dal tallone sono 10 da 8 carte (84 - 80 = 4 carte restano come Ficcanaso).", "La riserva smette di costruire sulle operative quando i Ficcanaso sono stati posati (vincolo vuote:ficcanaso). I Ficcanaso possono andare sulle operative, perché la pagina dice che le carte della riserva possono farlo dopo esservi passate.", "Sconfitta: nessuna mossa possibile (la pagina dice solo che il gioco è bloccato se non si creano vuoti fra i Ficcanaso)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile di riserva da una carta (8 in tutto) e 4 pile operative da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi con gli Assi; 4 caselle dei ficcanaso, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva, di ogni pila operativa e di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile operative in discesa per seme, dalla riserva e dai ficcanaso, con una sola pila per ogni seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila operativa vuota va una carta della riserva o dei ficcanaso; in una casella vuota una carta della riserva.\n- Uso del tallone: si dà una carta scoperta a ogni pila di riserva; le ultime 4 vanno nelle caselle dei ficcanaso.\n- Giri del tallone: uno solo.\n- Regole particolari: messi i ficcanaso, la riserva va sulle pile operative solo passando da una casella.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: fra le pile operative non si spostano carte; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile di riserva da una carta (8 in tutto) e 4 pile operative da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi con gli Assi; 4 caselle dei ficcanaso, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva, di ogni pila operativa e di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile operative in discesa per seme, dalla riserva e dai ficcanaso, con una sola pila per ogni seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila operativa vuota va una carta della riserva o dei ficcanaso; in una casella vuota una carta della riserva.\n- Uso del tallone: si dà una carta scoperta a ogni pila di riserva; le ultime 4 vanno nelle caselle dei ficcanaso.\n- Giri del tallone: uno solo.\n- Regole particolari: messi i ficcanaso, la riserva va sulle pile operative solo passando da una casella.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: fra le pile operative non si spostano carte; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Quattro Ficcanaso", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La pagina non dice se le operative possano spostarsi tra loro: qui non si spostano.", "modifiche": [["cp", "riserva_operativa", "riserva_operativa_tra_operative", {"da_zona": "operative", "param": ""}]], "frasi": [["La pagina non dice se le operative possano spostarsi tra loro: qui non si spostano.", "Risposta «No»: le operative si spostano anche tra loro."]]}, {"assunzione": "La riserva smette di costruire sulle operative quando i Ficcanaso sono stati posati (vincolo vuote:ficcanaso). I Ficcanaso possono andare sulle operative, perché la pagina dice che le carte della riserva possono farlo dopo esservi passate.", "modifiche": [["-v", "riserva_operativa", "vuote"]], "frasi": [["La riserva smette di costruire sulle operative quando i Ficcanaso sono stati posati (vincolo vuote:ficcanaso). I Ficcanaso possono andare sulle operative, perché la pagina dice che le carte della riserva possono farlo dopo esservi passate.", "Risposta «No»: la riserva continua a costruire sulle operative anche con i Ficcanaso."]]}], "note": ["Le basi sono 8 pile senza distinzione di zona per seme, ognuna avviata da un Asso tolto dal mazzo; la regola stesso_seme_sale garantisce che salgano per seme.", "Le ricariche dal tallone sono 10 da 8 carte (84 - 80 = 4 carte restano come Ficcanaso)."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 16, "y": 24}, {"h": 64, "label": "Basi", "nome": "basi", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 128, "x": 80, "y": 24}, {"h": 264, "label": "Riserva", "nome": "riserva", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 128, "x": 80, "y": 64}, {"h": 264, "label": "Operative", "nome": "operative", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 48, "x": 16, "y": 64}, {"h": 267, "label": "Ficcanaso", "nome": "ficcanaso", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "colonna", "w": 40, "x": 216, "y": 24}], "distrib": [{"carte": 8, "coperte": "nessuna", "schema": "assi", "zona": "basi"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "operative"}, {"carte": 84, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile di riserva da una carta (8 in tutto) e 4 pile operative da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 8 basi con gli Assi; 4 caselle dei ficcanaso, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva, di ogni pila operativa e di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile operative in discesa per seme, dalla riserva e dai ficcanaso, con una sola pila per ogni seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila operativa vuota va una carta della riserva o dei ficcanaso; in una casella vuota una carta della riserva.\n- Uso del tallone: si dà una carta scoperta a ogni pila di riserva; le ultime 4 vanno nelle caselle dei ficcanaso.\n- Giri del tallone: uno solo.\n- Regole particolari: messi i ficcanaso, la riserva va sulle pile operative solo passando da una casella.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: fra le pile operative non si spostano carte; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Quattro_Ficcanaso_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "operative", "effetto": "nessuno", "nome": "operativa_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "ficcanaso", "effetto": "nessuno", "nome": "ficcanaso_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "operative", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_operativa", "op": "o", "param": "scende,stesso_seme | vuote:ficcanaso, seme_unico"}, {"a": "ogni_pila(zona)", "a_zona": "operative", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "ficcanaso", "effetto": "nessuno", "nome": "ficcanaso_operativa", "op": "o", "param": "scende,stesso_seme | seme_unico"}, {"a": "ogni_pila(zona)", "a_zona": "ficcanaso", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_ficcanaso", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "ricarica_riserva", "op": "", "param": "lascia:4"}, {"a": "ogni_pila(zona)", "a_zona": "ficcanaso", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "metti_ficcanaso", "op": "", "param": "ultime:4"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi", "n": 8, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Riserva", "n": 8, "nome": "riserva", "tipo": "colonne"}, {"etichetta": "Operative", "n": 4, "nome": "operative", "tipo": "colonne"}, {"etichetta": "Ficcanaso", "n": 4, "nome": "ficcanaso", "tipo": "griglia"}]}
