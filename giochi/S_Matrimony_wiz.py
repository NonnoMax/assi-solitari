from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Matrimony_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 mazzetti da una carta (16 in tutto), in due file da 8.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 86 carte coperte, una in meno per ogni carta andata sulle basi nella distribuzione.\n"
        "- Altre zone: 8 basi, una con la Donna di quadri, una con il Fante di quadri e 6 vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: dalla Donna di quadri in salita fino al Fante; dal Fante di quadri, dai due Fanti di cuori e dai quattro 10 neri in discesa; tutte per seme, con Asso e Re vicini, fino a 13 carte; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: ricevono carte solo dal tallone o dalla ridistribuzione.\n"
        "- Uso del tallone: quando non ci sono altre mosse si dà una carta scoperta a ogni mazzetto, anche se è vuoto.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: i Fanti di cuori e i 10 neri che escono vanno subito ad aprire una base; finito il tallone, quando si è bloccati si raccoglie un mazzetto alla volta, dall'ultimo al primo, e se ne danno le carte a giro a partire dal suo posto.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "nome": "basi_su",
                "tipo": "griglia",
                "etichetta": "Base della Q di quadri",
                "n": 1,
                "sistemate": True
            },
            {
                "nome": "basi_giu",
                "tipo": "griglia",
                "etichetta": "Basi in discesa",
                "n": 7,
                "sistemate": True
            },
            {
                "nome": "colonne",
                "tipo": "griglia",
                "etichetta": "Mazzetti",
                "n": 16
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
    "id": "analizzatore/S_Matrimony_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class MatrimonyWiz:
    """Logica di una singola partita a S_Matrimony_wiz."""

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
        self.basi_su: list = [[] for _ in range(1)]  # 1 pile
        self.basi_giu: list = [[] for _ in range(7)]  # 7 pile
        self.colonne: list = [[] for _ in range(16)]  # 16 pile
        self.tallone: list = []  # pila singola
        self._semina = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_su: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('Q', 'q', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_su[_i % len(self.basi_su)].append(_c)
        # basi_giu: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('J', 'q', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_giu[_i % len(self.basi_giu)].append(_c)
        # colonne: per_pila (1)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # colonne: in_base (1)
        for _p in self.colonne:  # le carte di partenza vanno subito sulle basi
            while _p and _p[-1] in (('10', 'f'), ('10', 'p'), ('J', 'c')):
                next(_b for _b in self.basi_giu if not _b).append(_p.pop())
                if _pos < len(_carte):
                    _p.append(_carte[_pos])
                    _pos += 1
        # tallone: resto
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_matrimony_wiz",
                    "data": {
                        "basi_su": [list(c) for c in getattr(self, "basi_su", [])],
                        "basi_giu": [list(c) for c in getattr(self, "basi_giu", [])],
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA apri_fante           ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_giu)  SE zona_vuota e valori_elenco  PAR J  EFF obbligatoria
    # MOSSA apri_dieci           ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_giu)  SE zona_vuota e valori_elenco  PAR 10  EFF obbligatoria
    # MOSSA mazzetto_su          ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_seme,giro  EFF nessuno
    # MOSSA mazzetto_giu         ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(colonne)  SE nessuna_altra_mossa  EFF nessuno
    # MOSSA ridistribuisci       tutta(zona)(colonne) -> ogni_pila(zona)(colonne)  SE nessuna_altra_mossa  EFF semina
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

    def _mosse_apri_fante(self, stato) -> list:
        """Mosse legali: apri_fante - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_giu) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('J',)):
                    mosse.append(('apri_fante', _i_da, _k, _i_a))
        return mosse

    def _applica_apri_fante(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_apri_fante(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self.colonne[_m[1]][-_m[2]][1] in 'c']

    def _mosse_apri_dieci(self, stato) -> list:
        """Mosse legali: apri_dieci - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_giu) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('10',)):
                    mosse.append(('apri_dieci', _i_da, _k, _i_a))
        return mosse

    def _applica_apri_dieci(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_apri_dieci(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self.colonne[_m[1]][-_m[2]][1] in 'fp']

    def _mosse_mazzetto_su(self, stato) -> list:
        """Mosse legali: mazzetto_su - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1:
                    mosse.append(('mazzetto_su', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _ammesse_mazzetto_su(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.basi_su[_m[3]]) + _m[2] <= 13]

    def _mosse_mazzetto_giu(self, stato) -> list:
        """Mosse legali: mazzetto_giu - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('mazzetto_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_mazzetto_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.basi_giu[_m[3]]) + _m[2] <= 13]

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di colonne."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.colonne)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.colonne[_i].append(self.tallone.pop())
        return stato

    def _mosse_ridistribuisci(self, stato) -> list:
        """Mosse legali: ridistribuisci - ridistribuisce il prossimo mazzetto di colonne"""
        for _i in range(len(self.colonne) - 1 - self._semina, -1, -1):
            if len(self.colonne[_i]) > 1:  # un mazzetto di una carta resta dov'è
                return [('ridistribuisci', _i, len(self.colonne[_i]), 0)]
        return []

    def _applica_ridistribuisci(self, stato, mossa):
        _i = mossa[1]
        self._semina = len(self.colonne) - _i
        _carte = self.colonne[_i][::-1]  # dalla cima
        self.colonne[_i].clear()
        for _k, _c in enumerate(_carte):
            self.colonne[(_i + _k) % len(self.colonne)].append(_c)
        return stato

    def _ammesse_ridistribuisci(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._ammesse_apri_fante(self._mosse_apri_fante(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._ammesse_apri_dieci(self._mosse_apri_dieci(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_mazzetto_su(self._mosse_mazzetto_su(stato))
        mosse += self._ammesse_mazzetto_giu(self._mosse_mazzetto_giu(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_distribuisci(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_ridistribuisci(self._mosse_ridistribuisci(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'apri_fante':
            stato = self._applica_apri_fante(stato, mossa)
        elif tipo == 'apri_dieci':
            stato = self._applica_apri_dieci(stato, mossa)
        elif tipo == 'mazzetto_su':
            stato = self._applica_mazzetto_su(stato, mossa)
        elif tipo == 'mazzetto_giu':
            stato = self._applica_mazzetto_giu(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        elif tipo == 'ridistribuisci':
            stato = self._applica_ridistribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_su': [list(_p) for _p in self.basi_su],
            'basi_giu': [list(_p) for _p in self.basi_giu],
            'colonne': [list(_p) for _p in self.colonne],
            'tallone': list(self.tallone),
            '_semina': self._semina,
        }

    def _ripristina(self, salvato: dict):
        self.basi_su = [list(_p) for _p in salvato['basi_su']]
        self.basi_giu = [list(_p) for _p in salvato['basi_giu']]
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.tallone = list(salvato['tallone'])
        self._semina = salvato['_semina']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.basi_su)), tuple(map(tuple, self.basi_giu)), tuple(map(tuple, self.colonne)), tuple(self.tallone),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su) + sum(len(p) for p in self.basi_giu))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(colonne,tallone)."""
        return sum(len(_p) for _p in self.colonne) + len(self.tallone)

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

    engine = GameEngine(game_class=MatrimonyWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Matrimony_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 647
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 1.04)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_su (griglia) ──
    _basi_su_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((379 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(220 * _sc), int(180 * _sc)
    _basi_su_nc = 4   # pile per riga
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // _basi_su_nc, CARD_W + 4), 0
    _basi_su_dr = max(_basi_su_h // 3, CARD_H + 4)   # passo tra le righe
    basi_su_raw = data.get("basi_su", [])
    _basi_su_lst = basi_su_raw if isinstance(basi_su_raw, list) else []
    for _ci in range(1):
        _col = _basi_su_lst[_ci] if _ci < len(_basi_su_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_su_x0 + (_ci % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_ci // _basi_su_nc) * _basi_su_dr + _ci * _basi_su_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_giu (griglia) ──
    _basi_giu_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((571 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(220 * _sc), int(88 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 7, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 7, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", [])
    _basi_giu_lst = basi_giu_raw if isinstance(basi_giu_raw, list) else []
    for _ci in range(7):
        _col = _basi_giu_lst[_ci] if _ci < len(_basi_giu_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_giu_x0 + (_ci % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_ci // _basi_giu_nc) * _basi_giu_dr + _ci * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── colonne (griglia) ──
    _colonne_x0 = margin_x + int((47 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((125 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(260 * _sc), int(242 * _sc)
    _colonne_nc = 8   # pile per riga
    _colonne_dx, _colonne_dy = max(_colonne_w // _colonne_nc, CARD_W + 4), 0
    _colonne_dr = max(_colonne_h // 2, CARD_H + 4)   # passo tra le righe
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    for _ci in range(16):
        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx,
            "y":          _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr + _ci * _colonne_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(89 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Una carta di partenza che esce nella prima distribuzione va subito sulla base e il mazzetto riceve la carta successiva.", "La ridistribuzione finale si fa una volta, dal mazzetto 16 al mazzetto 1; ogni mazzetto raccolto si dà dalla cima, cominciando dal proprio posto."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 mazzetti da una carta (16 in tutto), in due file da 8.\n- Carte coperte: nessuna.\n- Tallone: 86 carte coperte, una in meno per ogni carta andata sulle basi nella distribuzione.\n- Altre zone: 8 basi, una con la Donna di quadri, una con il Fante di quadri e 6 vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: dalla Donna di quadri in salita fino al Fante; dal Fante di quadri, dai due Fanti di cuori e dai quattro 10 neri in discesa; tutte per seme, con Asso e Re vicini, fino a 13 carte; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone o dalla ridistribuzione.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta scoperta a ogni mazzetto, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: i Fanti di cuori e i 10 neri che escono vanno subito ad aprire una base; finito il tallone, quando si è bloccati si raccoglie un mazzetto alla volta, dall'ultimo al primo, e se ne danno le carte a giro a partire dal suo posto.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 mazzetti da una carta (16 in tutto), in due file da 8.\n- Carte coperte: nessuna.\n- Tallone: 86 carte coperte, una in meno per ogni carta andata sulle basi nella distribuzione.\n- Altre zone: 8 basi, una con la Donna di quadri, una con il Fante di quadri e 6 vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: dalla Donna di quadri in salita fino al Fante; dal Fante di quadri, dai due Fanti di cuori e dai quattro 10 neri in discesa; tutte per seme, con Asso e Re vicini, fino a 13 carte; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone o dalla ridistribuzione.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta scoperta a ogni mazzetto, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: i Fanti di cuori e i 10 neri che escono vanno subito ad aprire una base; finito il tallone, quando si è bloccati si raccoglie un mazzetto alla volta, dall'ultimo al primo, e se ne danno le carte a giro a partire dal suo posto.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Matrimony_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Matrimony", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Una carta di partenza che esce nella prima distribuzione va subito sulla base e il mazzetto riceve la carta successiva."]}, "builder_originale": {"codice": "def build_s_matrimony_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Matrimony_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 355\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - (CARD_H + 24) * 1) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.0), max(_sc, 0.64)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── basi_su (griglia) ──\n    _basi_su_x0, _basi_su_y0 = margin_x + 0 * col_w, _y_auto\n    _basi_su_w, _basi_su_h = 1 * col_w, CARD_H\n    _basi_su_dx, _basi_su_dy = col_w, 0\n    _basi_su_nc, _basi_su_dr = 1, 0   # una sola fila\n    basi_su_raw = data.get(\"basi_su\", [])\n    _basi_su_lst = basi_su_raw if isinstance(basi_su_raw, list) else []\n    for _ci in range(1):\n        _col = _basi_su_lst[_ci] if _ci < len(_basi_su_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _basi_su_x0 + (_ci % _basi_su_nc) * _basi_su_dx,\n            \"y\":          _basi_su_y0 + (_ci // _basi_su_nc) * _basi_su_dr + _ci * _basi_su_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── basi_giu (griglia) ──\n    _basi_giu_x0, _basi_giu_y0 = margin_x + 1 * col_w, _y_auto\n    _basi_giu_w, _basi_giu_h = 7 * col_w, CARD_H\n    _basi_giu_dx, _basi_giu_dy = col_w, 0\n    _basi_giu_nc, _basi_giu_dr = 7, 0   # una sola fila\n    basi_giu_raw = data.get(\"basi_giu\", [])\n    _basi_giu_lst = basi_giu_raw if isinstance(basi_giu_raw, list) else []\n    for _ci in range(7):\n        _col = _basi_giu_lst[_ci] if _ci < len(_basi_giu_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _basi_giu_x0 + (_ci % _basi_giu_nc) * _basi_giu_dx,\n            \"y\":          _basi_giu_y0 + (_ci // _basi_giu_nc) * _basi_giu_dr + _ci * _basi_giu_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── colonne (griglia) ──\n    _colonne_x0 = margin_x + int((47 - BB_X) * _sx)\n    _colonne_y0 = margin_y + int((125 - BB_Y) * _sy)\n    _colonne_w, _colonne_h = int(260 * _sc), int(242 * _sc)\n    _colonne_nc = 8   # pile per riga\n    _colonne_dx, _colonne_dy = max(_colonne_w // _colonne_nc, CARD_W + 4), 0\n    _colonne_dr = max(_colonne_h // 2, CARD_H + 4)   # passo tra le righe\n    colonne_raw = data.get(\"colonne\", [])\n    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []\n    for _ci in range(16):\n        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx,\n            \"y\":          _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr + _ci * _colonne_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(89 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_s_matrimony_wiz"}, "designer": [{"h": 242, "label": "Mazzetti", "nome": "colonne", "props": {"n": 16, "n_cols": 8, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 260, "x": 47, "y": 125}, {"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 180, "label": "Base della Q di quadri", "nome": "basi_su", "props": {"n": 1, "n_cols": 4, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 220, "x": 12, "y": 379}, {"h": 88, "label": "Basi in discesa", "nome": "basi_giu", "props": {"n": 7, "tipo_zona": "griglia"}, "tipo": "riga", "w": 220, "x": 12, "y": 571}, {"h": 32, "label": "Ridistribuisci", "nome": "pulsante_ridistribuisci", "props": {"azione": "ridistribuisci"}, "tipo": "pulsante", "w": 96, "x": 136, "y": 16}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "Q:q", "schema": "scelte", "zona": "basi_su"}, {"carte": 1, "coperte": "nessuna", "scelte": "J:q", "schema": "scelte", "zona": "basi_giu"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 1, "coperte": "nessuna", "scelte": "J:c,10:f,10:p>basi_giu", "schema": "in_base", "zona": "colonne"}, {"carte": 86, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 mazzetti da una carta (16 in tutto), in due file da 8.\n- Carte coperte: nessuna.\n- Tallone: 86 carte coperte, una in meno per ogni carta andata sulle basi nella distribuzione.\n- Altre zone: 8 basi, una con la Donna di quadri, una con il Fante di quadri e 6 vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto.\n- Eliminazioni: non applicabile.\n- Basi: dalla Donna di quadri in salita fino al Fante; dal Fante di quadri, dai due Fanti di cuori e dai quattro 10 neri in discesa; tutte per seme, con Asso e Re vicini, fino a 13 carte; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono carte solo dal tallone o dalla ridistribuzione.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta scoperta a ogni mazzetto, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: i Fanti di cuori e i 10 neri che escono vanno subito ad aprire una base; finito il tallone, quando si è bloccati si raccoglie un mazzetto alla volta, dall'ultimo al primo, e se ne danno le carte a giro a partire dal suo posto.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Matrimony_wiz", "risultato": "carte_in(colonne,tallone)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "obbligatoria", "nome": "apri_fante", "op": "e", "param": "J | semi:c"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "obbligatoria", "nome": "apri_dieci", "op": "e", "param": "10 | semi:fp"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "mazzetto_su", "op": "", "param": "sale,stesso_seme,giro | max:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "mazzetto_giu", "op": "", "param": "scende,stesso_seme,giro | max:13"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "colonne", "effetto": "semina", "nome": "ridistribuisci", "op": "", "param": "| vuote:tallone"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Base della Q di quadri", "n": 1, "nome": "basi_su", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi in discesa", "n": 7, "nome": "basi_giu", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Mazzetti", "n": 16, "nome": "colonne", "tipo": "griglia"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}]}
