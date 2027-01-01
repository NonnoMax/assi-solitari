from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Chessboard_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 10 file, 5 a sinistra e 5 a destra: una per lato da 6 carte, le altre da 5 (52 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 4 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni fila.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, in salita dal valore della prima carta portata su una base, fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle file in salita o in discesa per seme, con Asso e Re vicini.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una fila vuota va qualsiasi carta.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: il giocatore sceglie il valore da cui partono le basi: è quello della prima carta che ci mette.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta.\n"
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
                "nome": "sinistra",
                "tipo": "righe",
                "etichetta": "File di sinistra",
                "n": 5
            },
            {
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "destra",
                "tipo": "righe",
                "etichetta": "File di destra",
                "n": 5
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Chessboard_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ChessboardWiz:
    """Logica di una singola partita a S_Chessboard_wiz."""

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
        self.sinistra: list = [[] for _ in range(5)]  # 5 pile
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.destra: list = [[] for _ in range(5)]  # 5 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # sinistra: a_giro (26)
        for _i in range(26):  # una carta per pila, a giro
            self.sinistra[_i % len(self.sinistra)].append(_carte[_pos + _i])
        _pos += 26
        # destra: a_giro (26)
        for _i in range(26):  # una carta per pila, a giro
            self.destra[_i % len(self.destra)].append(_carte[_pos + _i])
        _pos += 26
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_chessboard_wiz",
                    "data": {
                        "sinistra": [list(c) for c in getattr(self, "sinistra", [])],
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "destra": [list(c) for c in getattr(self, "destra", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA sinistra_base        ogni_pila(zona)(sinistra) -> base_del_seme(zona)(basi)  SE valore_delle_basi o costruzione  PAR sale,stesso_seme,giro,massimo:13  EFF nessuno
    # MOSSA destra_base          ogni_pila(zona)(destra) -> base_del_seme(zona)(basi)  SE valore_delle_basi o costruzione  PAR sale,stesso_seme,giro,massimo:13  EFF nessuno
    # MOSSA sinistra_sinistra    ogni_pila(zona)(sinistra) -> ogni_pila(zona)(sinistra)  SE stesso_seme_adiacente_circolare o zona_vuota  EFF nessuno
    # MOSSA sinistra_destra      ogni_pila(zona)(sinistra) -> ogni_pila(zona)(destra)  SE stesso_seme_adiacente_circolare o zona_vuota  EFF nessuno
    # MOSSA destra_sinistra      ogni_pila(zona)(destra) -> ogni_pila(zona)(sinistra)  SE stesso_seme_adiacente_circolare o zona_vuota  EFF nessuno
    # MOSSA destra_destra        ogni_pila(zona)(destra) -> ogni_pila(zona)(destra)  SE stesso_seme_adiacente_circolare o zona_vuota  EFF nessuno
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

    def _mosse_sinistra_base(self, stato) -> list:
        """Mosse legali: sinistra_base - ogni_pila(zona)(sinistra) -> base_del_seme(zona)(basi) se valore_delle_basi o costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.sinistra) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi.values() if _p)) or (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13):
                    mosse.append(('sinistra_base', _i_da, _k, _i_a))
        return mosse

    def _applica_sinistra_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.sinistra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_destra_base(self, stato) -> list:
        """Mosse legali: destra_base - ogni_pila(zona)(destra) -> base_del_seme(zona)(basi) se valore_delle_basi o costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.destra) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi.values() if _p)) or (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13):
                    mosse.append(('destra_base', _i_da, _k, _i_a))
        return mosse

    def _applica_destra_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.destra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_sinistra_sinistra(self, stato) -> list:
        """Mosse legali: sinistra_sinistra - ogni_pila(zona)(sinistra) -> ogni_pila(zona)(sinistra) se stesso_seme_adiacente_circolare o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.sinistra) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.sinistra))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) or (_a_carta is None):
                    mosse.append(('sinistra_sinistra', _i_da, _k, _i_a))
        return mosse

    def _applica_sinistra_sinistra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.sinistra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.sinistra[_i_a].extend(_carte)
        return stato

    def _mosse_sinistra_destra(self, stato) -> list:
        """Mosse legali: sinistra_destra - ogni_pila(zona)(sinistra) -> ogni_pila(zona)(destra) se stesso_seme_adiacente_circolare o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.sinistra) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.destra))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) or (_a_carta is None):
                    mosse.append(('sinistra_destra', _i_da, _k, _i_a))
        return mosse

    def _applica_sinistra_destra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.sinistra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.destra[_i_a].extend(_carte)
        return stato

    def _mosse_destra_sinistra(self, stato) -> list:
        """Mosse legali: destra_sinistra - ogni_pila(zona)(destra) -> ogni_pila(zona)(sinistra) se stesso_seme_adiacente_circolare o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.destra) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.sinistra))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) or (_a_carta is None):
                    mosse.append(('destra_sinistra', _i_da, _k, _i_a))
        return mosse

    def _applica_destra_sinistra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.destra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.sinistra[_i_a].extend(_carte)
        return stato

    def _mosse_destra_destra(self, stato) -> list:
        """Mosse legali: destra_destra - ogni_pila(zona)(destra) -> ogni_pila(zona)(destra) se stesso_seme_adiacente_circolare o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.destra) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.destra))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) or (_a_carta is None):
                    mosse.append(('destra_destra', _i_da, _k, _i_a))
        return mosse

    def _applica_destra_destra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.destra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.destra[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_sinistra_base(stato)
        mosse += self._mosse_destra_base(stato)
        mosse += self._mosse_sinistra_sinistra(stato)
        mosse += self._mosse_sinistra_destra(stato)
        mosse += self._mosse_destra_sinistra(stato)
        mosse += self._mosse_destra_destra(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'sinistra_base':
            stato = self._applica_sinistra_base(stato, mossa)
        elif tipo == 'destra_base':
            stato = self._applica_destra_base(stato, mossa)
        elif tipo == 'sinistra_sinistra':
            stato = self._applica_sinistra_sinistra(stato, mossa)
        elif tipo == 'sinistra_destra':
            stato = self._applica_sinistra_destra(stato, mossa)
        elif tipo == 'destra_sinistra':
            stato = self._applica_destra_sinistra(stato, mossa)
        elif tipo == 'destra_destra':
            stato = self._applica_destra_destra(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'sinistra': [list(_p) for _p in self.sinistra],
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'destra': [list(_p) for _p in self.destra],
        }

    def _ripristina(self, salvato: dict):
        self.sinistra = [list(_p) for _p in salvato['sinistra']]
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.destra = [list(_p) for _p in salvato['destra']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.sinistra)), tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.destra)),)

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
        for p, c in ((p, 0) for p in self.sinistra):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and (self._rango(_su) - self._rango(_sotto)) % len(self.VALORI) in (1, len(self.VALORI) - 1):
                    n += 1
        for p, c in ((p, 0) for p in self.destra):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and (self._rango(_su) - self._rango(_sotto)) % len(self.VALORI) in (1, len(self.VALORI) - 1):
                    n += 1
        return n

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return 0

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
    engine = GameEngine(game_class=ChessboardWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Chessboard_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.53), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── sinistra (righe) ──
    _sinistra_x0 = margin_x + int((12 - BB_X) * _sx)
    _sinistra_y0 = margin_y + int((12 - BB_Y) * _sy)
    _sinistra_w, _sinistra_h = int(118 * _sc), int(356 * _sc)
    _sinistra_dx, _sinistra_dy = 0, max(_sinistra_h // 5, CARD_H // 2)
    _sinistra_nc, _sinistra_dr = 5, 0   # una sola fila
    sinistra_raw = data.get("sinistra", [])
    _sinistra_lst = sinistra_raw if isinstance(sinistra_raw, list) else []
    for _ci in range(5):
        _col = _sinistra_lst[_ci] if _ci < len(_sinistra_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _sinistra_x0 + (_ci % _sinistra_nc) * _sinistra_dx,
            "y":          _sinistra_y0 + (_ci // _sinistra_nc) * _sinistra_dr + _ci * _sinistra_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((142 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(40 * _sc), int(356 * _sc)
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

    # ── destra (righe) ──
    _destra_x0 = margin_x + int((189 - BB_X) * _sx)
    _destra_y0 = margin_y + int((12 - BB_Y) * _sy)
    _destra_w, _destra_h = int(118 * _sc), int(356 * _sc)
    _destra_dx, _destra_dy = 0, max(_destra_h // 5, CARD_H // 2)
    _destra_nc, _destra_dr = 5, 0   # una sola fila
    destra_raw = data.get("destra", [])
    _destra_lst = destra_raw if isinstance(destra_raw, list) else []
    for _ci in range(5):
        _col = _destra_lst[_ci] if _ci < len(_destra_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _destra_x0 + (_ci % _destra_nc) * _destra_dx,
            "y":          _destra_y0 + (_ci // _destra_nc) * _destra_dr + _ci * _destra_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Il valore di partenza delle basi non è scelto dal giocatore: la prima carta del mazzo mescolato va sulla sua base e fissa il valore per tutte e quattro. Restano quindi 51 carte nelle file: 26 a sinistra (6, 5, 5, 5, 5) e 25 a destra (5 per fila), invece di 26 per lato.", "Il valore scelto è uguale per tutte e quattro le basi: la pagina dice che si sceglie liberamente il valore di partenza di tutte le basi.", "La costruzione circolare vale sia sulle file sia sulle basi.", "Le basi salgono: il testo principale dice che si costruiscono per seme verso il Re, mentre il passo citato da Lady Cadogan dice «descend in sequence to kings», che è contraddittorio.", "La fila da 6 carte di ogni lato è la prima in alto: la pagina non dice quale sia.", "Le carte messe sulle basi non tornano nelle file: la pagina non lo prevede.", "Si sposta una sola carta alla volta, come dice il testo principale su Fortress."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 file, 5 a sinistra e 5 a destra: una per lato da 6 carte, le altre da 5 (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni fila.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, in salita dal valore della prima carta portata su una base, fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle file in salita o in discesa per seme, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una fila vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: il giocatore sceglie il valore da cui partono le basi: è quello della prima carta che ci mette.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 file, 5 a sinistra e 5 a destra: una per lato da 6 carte, le altre da 5 (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni fila.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, in salita dal valore della prima carta portata su una base, fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle file in salita o in discesa per seme, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una fila vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: il giocatore sceglie il valore da cui partono le basi: è quello della prima carta che ci mette.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Fortress_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Chessboard", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si sposta una sola carta alla volta, come dice il testo principale su Fortress.", "modifiche": [["m", "sinistra_sinistra", {"da": "sequenza(zona)"}], ["m", "destra_destra", {"da": "sequenza(zona)"}]], "frasi": [["Si sposta una sola carta alla volta, come dice il testo principale su Fortress.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Le carte messe sulle basi non tornano nelle file: la pagina non lo prevede.", "modifiche": [["cp", "sinistra_sinistra", "sinistra_sinistra_riporta", {"da": "base_del_seme(zona)", "da_zona": "basi"}]], "frasi": [["Le carte messe sulle basi non tornano nelle file: la pagina non lo prevede.", "Risposta «No»: la cima di una base può tornare in una fila."]]}], "note": ["La fila da 6 carte di ogni lato è la prima in alto: la pagina non dice quale sia."]}, "builder_originale": null, "designer": [{"h": 356, "label": "File di sinistra", "nome": "sinistra", "props": {"n": 5, "tipo_zona": "righe"}, "tipo": "colonna", "w": 118, "x": 12, "y": 12}, {"h": 356, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 142, "y": 12}, {"h": 356, "label": "File di destra", "nome": "destra", "props": {"n": 5, "tipo_zona": "righe"}, "tipo": "colonna", "w": 118, "x": 189, "y": 12}], "distrib": [{"carte": 26, "coperte": "nessuna", "schema": "a_giro", "zona": "sinistra"}, {"carte": 26, "coperte": "nessuna", "schema": "a_giro", "zona": "destra"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 file, 5 a sinistra e 5 a destra: una per lato da 6 carte, le altre da 5 (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni fila.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, in salita dal valore della prima carta portata su una base, fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle file in salita o in discesa per seme, con Asso e Re vicini.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una fila vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: il giocatore sceglie il valore da cui partono le basi: è quello della prima carta che ci mette.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Chessboard_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "valore_delle_basi", "condizione2": "costruzione", "da": "ogni_pila(zona)", "da_zona": "sinistra", "effetto": "nessuno", "nome": "sinistra_base", "op": "o", "param": "sale,stesso_seme,giro,massimo:13"}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "valore_delle_basi", "condizione2": "costruzione", "da": "ogni_pila(zona)", "da_zona": "destra", "effetto": "nessuno", "nome": "destra_base", "op": "o", "param": "sale,stesso_seme,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "sinistra", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "sinistra", "effetto": "nessuno", "nome": "sinistra_sinistra", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "destra", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "sinistra", "effetto": "nessuno", "nome": "sinistra_destra", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "sinistra", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "destra", "effetto": "nessuno", "nome": "destra_sinistra", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "destra", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "destra", "effetto": "nessuno", "nome": "destra_destra", "op": "o", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "File di sinistra", "n": 5, "nome": "sinistra", "tipo": "righe"}, {"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "File di destra", "n": 5, "nome": "destra", "tipo": "righe"}]}
