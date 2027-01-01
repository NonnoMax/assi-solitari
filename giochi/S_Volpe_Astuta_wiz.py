from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Volpe_Astuta_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 20 pile da una carta, in 2 righe da 10.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 84 carte coperte.\n"
        "- Altre zone: 4 basi degli Assi e 4 basi dei Re, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4 dall'Asso al Re e 4 dal Re all'Asso, dello stesso seme.\n"
        "- Spostamenti: sulle pile in salita o in discesa, dello stesso seme.\n"
        "- Gruppi di carte: sequenze in salita o in discesa dello stesso seme.\n"
        "- Posti vuoti: in una pila vuota va qualsiasi carta o sequenza.\n"
        "- Uso del tallone: si danno 20 carte, una per pila, scegliendo ogni volta su quale pila metterla.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: durante la ricarica non si fanno altre mosse; ogni pila riceve una sola carta, anche quelle vuote; l'ultima ricarica ha solo 4 carte.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si può ricaricare in qualsiasi momento, anche se ci sono altre mosse.\n"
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
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti (Assi)"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti (Re)"
            },
            {
                "nome": "banco",
                "tipo": "griglia",
                "etichetta": "Caselle",
                "n": 20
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
    "id": "analizzatore/S_Volpe_Astuta_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class VolpeAstutaWiz:
    """Logica di una singola partita a S_Volpe_Astuta_wiz."""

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
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.banco: list = [[] for _ in range(20)]  # 20 pile
        self.rimaste: int = 0  # contatore
        self._turno_ricarica = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._serviti_ricarica = ()  # pile che hanno già avuto la carta di questo giro
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # banco: per_pila (1)
        for _i in range(len(self.banco)):
            self.banco[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_volpe_astuta_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "banco": [list(c) for c in getattr(self, "banco", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA banco_base_su        ogni_pila(zona)(banco) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA banco_base_giu       ogni_pila(zona)(banco) -> base_del_seme(zona)(basi_giu)  SE costruzione o re_su_vuota  PAR scende,stesso_seme  EFF nessuno
    # MOSSA carta_su_banco       ogni_pila(zona)(banco) -> ogni_pila(zona)(banco)  SE costruzione o zona_vuota  PAR su_o_giu,stesso_seme  EFF nessuno
    # MOSSA sequenza_su_banco    sequenza(zona)(banco) -> ogni_pila(zona)(banco)  SE costruzione o zona_vuota  PAR su_o_giu,stesso_seme  EFF nessuno
    # MOSSA ricarica             cima(zona)(tallone) -> ogni_pila(zona)(banco)  SE sempre  EFF nessuno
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

    def _mosse_banco_base_su(self, stato) -> list:
        """Mosse legali: banco_base_su - ogni_pila(zona)(banco) -> base_del_seme(zona)(basi_su) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.banco) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('banco_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_banco_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.banco[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _ammesse_banco_base_su(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._turno_ricarica == 0 or not self.tallone):
            return []
        return mosse

    def _mosse_banco_base_giu(self, stato) -> list:
        """Mosse legali: banco_base_giu - ogni_pila(zona)(banco) -> base_del_seme(zona)(basi_giu) se costruzione o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.banco) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('banco_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_banco_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.banco[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_banco_base_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._turno_ricarica == 0 or not self.tallone):
            return []
        return mosse

    def _mosse_carta_su_banco(self, stato) -> list:
        """Mosse legali: carta_su_banco - ogni_pila(zona)(banco) -> ogni_pila(zona)(banco) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.banco) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.banco))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) or (_a_carta is None):
                    mosse.append(('carta_su_banco', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_su_banco(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.banco[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.banco[_i_a].extend(_carte)
        return stato

    def _ammesse_carta_su_banco(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._turno_ricarica == 0 or not self.tallone):
            return []
        return mosse

    def _ordinata_sequenza_su_banco(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and abs(self._rango(_s[_j + 1]) - self._rango(_s[_j])) == 1) for _j in range(len(_s) - 1))

    def _mosse_sequenza_su_banco(self, stato) -> list:
        """Mosse legali: sequenza_su_banco - sequenza(zona)(banco) -> ogni_pila(zona)(banco) se costruzione o zona_vuota"""
        mosse = []
        # Strategia: si sposta la sequenza ordinata più lunga in fondo a ogni pila
        # (così si scopre una carta o si svuota la pila). Per provare anche le
        # sequenze più corte: for _j in range(0, len(_p)) if self._ordinata_sequenza_su_banco(_p[_j:])
        _sorgenti = []
        for _i, _p in enumerate(self.banco):
            _j = next((_j for _j in range(0, len(_p))
                       if self._ordinata_sequenza_su_banco(_p[_j:])), None)
            if _j is not None:
                _sorgenti.append((_i, _p, len(_p) - _j))
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.banco))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) or (_a_carta is None):
                    mosse.append(('sequenza_su_banco', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza_su_banco(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.banco[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.banco[_i_a].extend(_carte)
        return stato

    def _ammesse_sequenza_su_banco(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._turno_ricarica == 0 or not self.tallone):
            return []
        return mosse

    def _mosse_ricarica(self, stato) -> list:
        """Mosse legali: ricarica - cima(zona)(tallone) -> ogni_pila(zona)(banco) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.banco))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('ricarica', _i_da, _k, _i_a))
        return mosse

    def _applica_ricarica(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.banco[_i_a].extend(_carte)
        return stato

    def _ammesse_ricarica(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[3] not in self._serviti_ricarica]

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_banco_base_su(self._mosse_banco_base_su(stato))
        mosse += self._ammesse_banco_base_giu(self._mosse_banco_base_giu(stato))
        mosse += self._ammesse_carta_su_banco(self._mosse_carta_su_banco(stato))
        mosse += self._ammesse_sequenza_su_banco(self._mosse_sequenza_su_banco(stato))
        mosse += self._ammesse_ricarica(self._mosse_ricarica(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'banco_base_su':
            stato = self._applica_banco_base_su(stato, mossa)
        elif tipo == 'banco_base_giu':
            stato = self._applica_banco_base_giu(stato, mossa)
        elif tipo == 'carta_su_banco':
            stato = self._applica_carta_su_banco(stato, mossa)
        elif tipo == 'sequenza_su_banco':
            stato = self._applica_sequenza_su_banco(stato, mossa)
        elif tipo == 'ricarica':
            stato = self._applica_ricarica(stato, mossa)
            self._turno_ricarica = (self._turno_ricarica + 1) % 20
            self._serviti_ricarica = tuple(sorted((*self._serviti_ricarica, mossa[3])))
            if len(self._serviti_ricarica) == len(self.banco):
                self._serviti_ricarica = ()  # tutte servite: comincia un altro giro
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'banco': [list(_p) for _p in self.banco],
            'rimaste': self.rimaste,
            '_turno_ricarica': self._turno_ricarica,
            '_serviti_ricarica': self._serviti_ricarica,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.banco = [list(_p) for _p in salvato['banco']]
        self.rimaste = salvato['rimaste']
        self._turno_ricarica = salvato['_turno_ricarica']
        self._serviti_ricarica = salvato['_serviti_ricarica']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.banco)), self.rimaste, self._serviti_ricarica,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su.values()) + sum(len(p) for p in self.basi_giu.values()))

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
        for p, c in ((p, 0) for p in self.banco):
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

    engine = GameEngine(game_class=VolpeAstutaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Volpe_Astuta_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 303, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.09), max(_sc, 0.81)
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

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((56 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(100 * _sc), int(64 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", {})
    _semi_ord_basi_su = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_su):
        _p = basi_su_raw.get(_s, []) if isinstance(basi_su_raw, dict) \
            else (basi_su_raw[_i] if _i < len(basi_su_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_su_x0 + (_i % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_i // _basi_su_nc) * _basi_su_dr + _i * _basi_su_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_giu (basi_seme) ──
    _basi_giu_x0 = margin_x + int((165 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(100 * _sc), int(64 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", {})
    _semi_ord_basi_giu = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_giu):
        _p = basi_giu_raw.get(_s, []) if isinstance(basi_giu_raw, dict) \
            else (basi_giu_raw[_i] if _i < len(basi_giu_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_giu_x0 + (_i % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_i // _basi_giu_nc) * _basi_giu_dr + _i * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── banco (griglia) ──
    _banco_x0 = margin_x + int((12 - BB_X) * _sx)
    _banco_y0 = margin_y + int((101 - BB_Y) * _sy)
    _banco_w, _banco_h = int(296 * _sc), int(267 * _sc)
    _banco_nc = 10   # pile per riga
    _banco_dx, _banco_dy = max(_banco_w // _banco_nc, CARD_W + 4), 0
    _banco_dr = max(_banco_h // 2, CARD_H + 4)   # passo tra le righe
    banco_raw = data.get("banco", [])
    _banco_lst = banco_raw if isinstance(banco_raw, list) else []
    for _ci in range(20):
        _col = _banco_lst[_ci] if _ci < len(_banco_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _banco_x0 + (_ci % _banco_nc) * _banco_dx,
            "y":          _banco_y0 + (_ci // _banco_nc) * _banco_dr + _ci * _banco_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((275 - BB_X) * _sx)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si può ricaricare in qualsiasi momento, anche se ci sono altre mosse."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile da una carta, in 2 righe da 10.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 4 basi degli Assi e 4 basi dei Re, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re e 4 dal Re all'Asso, dello stesso seme.\n- Spostamenti: sulle pile in salita o in discesa, dello stesso seme.\n- Gruppi di carte: sequenze in salita o in discesa dello stesso seme.\n- Posti vuoti: in una pila vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si danno 20 carte, una per pila, scegliendo ogni volta su quale pila metterla.\n- Giri del tallone: uno solo.\n- Regole particolari: durante la ricarica non si fanno altre mosse; ogni pila riceve una sola carta, anche quelle vuote; l'ultima ricarica ha solo 4 carte.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può ricaricare in qualsiasi momento, anche se ci sono altre mosse.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile da una carta, in 2 righe da 10.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 4 basi degli Assi e 4 basi dei Re, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re e 4 dal Re all'Asso, dello stesso seme.\n- Spostamenti: sulle pile in salita o in discesa, dello stesso seme.\n- Gruppi di carte: sequenze in salita o in discesa dello stesso seme.\n- Posti vuoti: in una pila vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si danno 20 carte, una per pila, scegliendo ogni volta su quale pila metterla.\n- Giri del tallone: uno solo.\n- Regole particolari: durante la ricarica non si fanno altre mosse; ogni pila riceve una sola carta, anche quelle vuote; l'ultima ricarica ha solo 4 carte.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può ricaricare in qualsiasi momento, anche se ci sono altre mosse.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Volpe Astuta", "verifiche": [{"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si può ricaricare in qualsiasi momento, anche se ci sono altre mosse.", "modifiche": [["q", "ricarica", "ripiego"]], "frasi": [["Si può ricaricare in qualsiasi momento, anche se ci sono altre mosse.", "Risposta «No»: si ricarica solo quando non ci sono altre mosse."]]}]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Basi crescenti (Assi)", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 100, "x": 56, "y": 12}, {"h": 64, "label": "Basi decrescenti (Re)", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 100, "x": 165, "y": 12}, {"h": 267, "label": "Caselle", "nome": "banco", "props": {"n": 20, "n_cols": 10, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 296, "x": 12, "y": 101}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 275, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "banco"}, {"carte": 84, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile da una carta, in 2 righe da 10.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: 4 basi degli Assi e 4 basi dei Re, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re e 4 dal Re all'Asso, dello stesso seme.\n- Spostamenti: sulle pile in salita o in discesa, dello stesso seme.\n- Gruppi di carte: sequenze in salita o in discesa dello stesso seme.\n- Posti vuoti: in una pila vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si danno 20 carte, una per pila, scegliendo ogni volta su quale pila metterla.\n- Giri del tallone: uno solo.\n- Regole particolari: durante la ricarica non si fanno altre mosse; ogni pila riceve una sola carta, anche quelle vuote; l'ultima ricarica ha solo 4 carte.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può ricaricare in qualsiasi momento, anche se ci sono altre mosse.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Volpe_Astuta_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "banco", "effetto": "nessuno", "nome": "banco_base_su", "op": "o", "param": "| fine_turno:ricarica"}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "banco", "effetto": "nessuno", "nome": "banco_base_giu", "op": "o", "param": "scende,stesso_seme | fine_turno:ricarica"}, {"a": "ogni_pila(zona)", "a_zona": "banco", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "banco", "effetto": "nessuno", "nome": "carta_su_banco", "op": "o", "param": "su_o_giu,stesso_seme | fine_turno:ricarica"}, {"a": "ogni_pila(zona)", "a_zona": "banco", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "sequenza(zona)", "da_zona": "banco", "effetto": "nessuno", "nome": "sequenza_su_banco", "op": "o", "param": "su_o_giu,stesso_seme | fine_turno:ricarica"}, {"a": "ogni_pila(zona)", "a_zona": "banco", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "ricarica", "op": "", "param": "| turno:20,una_per_giro"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi crescenti (Assi)", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti (Re)", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Caselle", "n": 20, "nome": "banco", "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
