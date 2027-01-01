from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Eagle_Wing_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 posti con una carta ciascuno, le ali: 4 a sinistra e 4 a destra del tronco.\n"
        "- Carte coperte: il tronco.\n"
        "- Tallone: 30 carte coperte.\n"
        "- Altre zone: tronco di 13 carte; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle delle ali e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle ali non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: un posto vuoto delle ali si riempie subito dal tronco; finito il tronco, dal pozzo o dal tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: l'ultima carta del tronco può andare direttamente sulle basi.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: finito il tronco, riempire un posto vuoto non è obbligatorio.\n"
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
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "ali",
                "tipo": "griglia",
                "etichetta": "Ali",
                "n": 8
            },
            {
                "nome": "tronco",
                "tipo": "pila_coperta",
                "etichetta": "Tronco (riserva)"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Eagle_Wing_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class EagleWingWiz:
    """Logica di una singola partita a S_Eagle_Wing_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.ali: list = [[] for _ in range(8)]  # 8 pile
        self.tronco: list = []  # pila singola
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        self._valore_base = 1  # valore da cui partono le basi (prima_carta)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # tronco: n_carte (13), coperte: tutte
        self.tronco.extend(_carte[_pos:_pos + 13])
        _pos += 13
        # ali: per_pila (1)
        for _i in range(len(self.ali)):
            self.ali[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # basi: prima_carta (1)
        _c = _carte[_pos]  # la prima carta va sulla base del suo seme
        _pos += 1
        self.basi[_c[1]].append(_c)
        self._valore_base = self._rango(_c)  # le basi partono da questo valore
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
                    "type": "s_eagle_wing_wiz",
                    "data": {
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "ali": [list(c) for c in getattr(self, "ali", [])],
                        "tronco": list(getattr(self, "tronco", [])),
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_da_tronco     cima(zona)(tronco) -> ogni_pila(zona)(ali)  SE zona_vuota  EFF obbligatoria
    # MOSSA tronco_base          cima(zona)(tronco) -> base_del_seme(zona)(basi)  SE sale_dalla_base  EFF nessuno
    # MOSSA ala_base             ogni_pila(zona)(ali) -> base_del_seme(zona)(basi)  SE sale_dalla_base  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> base_del_seme(zona)(basi)  SE sale_dalla_base  EFF nessuno
    # MOSSA pozzo_ala            pozzo(pozzo) -> ogni_pila(zona)(ali)  SE zona_vuota  EFF nessuno
    # MOSSA tallone_ala          cima(zona)(tallone) -> ogni_pila(zona)(ali)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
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

    def _mosse_riempi_da_tronco(self, stato) -> list:
        """Mosse legali: riempi_da_tronco - cima(zona)(tronco) -> ogni_pila(zona)(ali) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tronco, 1)] if self.tronco else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.ali))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_da_tronco', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_da_tronco(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tronco
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.ali[_i_a].extend(_carte)
        return stato

    def _mosse_tronco_base(self, stato) -> list:
        """Mosse legali: tronco_base - cima(zona)(tronco) -> base_del_seme(zona)(basi) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.tronco, 1)] if self.tronco else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('tronco_base', _i_da, _k, _i_a))
        return mosse

    def _applica_tronco_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tronco
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _ammesse_tronco_base(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.tronco) <= 1]

    def _mosse_ala_base(self, stato) -> list:
        """Mosse legali: ala_base - ogni_pila(zona)(ali) -> base_del_seme(zona)(basi) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.ali) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('ala_base', _i_da, _k, _i_a))
        return mosse

    def _applica_ala_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.ali[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> base_del_seme(zona)(basi) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_ala(self, stato) -> list:
        """Mosse legali: pozzo_ala - pozzo(pozzo) -> ogni_pila(zona)(ali) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.ali))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_ala', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_ala(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.ali[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_ala(self, stato) -> list:
        """Mosse legali: tallone_ala - cima(zona)(tallone) -> ogni_pila(zona)(ali) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.ali))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_ala', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_ala(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.ali[_i_a].extend(_carte)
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

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi_da_tronco(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_tronco_base(self._mosse_tronco_base(stato))
        mosse += self._mosse_ala_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_pozzo_ala(stato)
        mosse += self._mosse_tallone_ala(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_da_tronco':
            stato = self._applica_riempi_da_tronco(stato, mossa)
        elif tipo == 'tronco_base':
            stato = self._applica_tronco_base(stato, mossa)
        elif tipo == 'ala_base':
            stato = self._applica_ala_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'pozzo_ala':
            stato = self._applica_pozzo_ala(stato, mossa)
        elif tipo == 'tallone_ala':
            stato = self._applica_tallone_ala(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'ali': [list(_p) for _p in self.ali],
            'tronco': list(self.tronco),
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.ali = [list(_p) for _p in salvato['ali']]
        self.tronco = list(salvato['tronco'])
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.ali)), tuple(self.tronco), tuple(self.tallone), tuple(self.pozzo),)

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
        return -100 * self._risultato()

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return len(self.tronco) + len(self.tallone)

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
    engine = GameEngine(game_class=EagleWingWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Eagle_Wing_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 323
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.53), max(_sc, 0.64)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((94 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(130 * _sc), int(89 * _sc)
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

    # ── ali (griglia) ──
    _ali_x0 = margin_x + int((12 - BB_X) * _sx)
    _ali_y0 = margin_y + int((125 - BB_Y) * _sy)
    _ali_w, _ali_h = int(296 * _sc), int(99 * _sc)
    _ali_dx, _ali_dy = max(_ali_w // 8, CARD_W + 4), 0
    _ali_nc, _ali_dr = 8, 0   # una sola fila
    ali_raw = data.get("ali", [])
    _ali_lst = ali_raw if isinstance(ali_raw, list) else []
    for _ci in range(8):
        _col = _ali_lst[_ci] if _ci < len(_ali_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _ali_x0 + (_ci % _ali_nc) * _ali_dx,
            "y":          _ali_y0 + (_ci // _ali_nc) * _ali_dr + _ci * _ali_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── tronco (pila_coperta) ──
    _tronco_x0 = margin_x + int((145 - BB_X) * _sx)
    _tronco_y0 = margin_y + int((246 - BB_Y) * _sy)
    _tronco_w, _tronco_h = int(40 * _sc), int(89 * _sc)
    _tronco_dx, _tronco_dy = max(_tronco_w // 5, CARD_W + 4), 0
    _tronco_nc, _tronco_dr = 5, 0   # una sola fila
    tronco_raw = data.get("tronco", [])
    _tronco_lst = tronco_raw if isinstance(tronco_raw, list) else []
    _tronco_top = _tronco_lst[-1] if _tronco_lst else None
    nodi.append({
        "carta":      "##" if _tronco_lst else None,
        "x":          _tronco_x0,
        "y":          _tronco_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _tronco_top is None,
        "depth":      len(_tronco_lst),
        "carte":      len(_tronco_lst),   # numero di carte (opzione del tavolo)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(89 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si segue la regola principale della pagina, senza costruzioni sulle ali. La variante di Helen L. Coops (si scende per seme, al massimo tre carte per posto), usata da molti programmi, non è inclusa.", "Il riempimento di un posto vuoto dal tronco è obbligatorio e immediato, come dice la pagina («immediately filled»).", "Finito il tronco, riempire un posto vuoto è facoltativo (la pagina dice «may be filled»), con la cima del pozzo o la prima carta del tallone.", "Una carta presa dal tallone per riempire un posto vuoto va direttamente sull'ala, senza passare dal pozzo.", "La pagina dice di girare il tallone quando dalle ali non ci sono più mosse: la pesca ha la priorità più bassa, ma la strategia può sceglierla anche se restano altre mosse.", "Le carte già sulle basi non si possono riprendere.", "La posizione delle zone è scelta qui: le ali sono su un'unica fila, con il tronco sotto al centro, e tallone e pozzo in alto a sinistra."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti con una carta ciascuno, le ali: 4 a sinistra e 4 a destra del tronco.\n- Carte coperte: il tronco.\n- Tallone: 30 carte coperte.\n- Altre zone: tronco di 13 carte; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle ali e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle ali non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un posto vuoto delle ali si riempie subito dal tronco; finito il tronco, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: l'ultima carta del tronco può andare direttamente sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: finito il tronco, riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti con una carta ciascuno, le ali: 4 a sinistra e 4 a destra del tronco.\n- Carte coperte: il tronco.\n- Tallone: 30 carte coperte.\n- Altre zone: tronco di 13 carte; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle ali e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle ali non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un posto vuoto delle ali si riempie subito dal tronco; finito il tronco, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: l'ultima carta del tronco può andare direttamente sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: finito il tronco, riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Eagle_Wing", "regole_non_esprimibili": [], "titolo": "Eagle Wing (Thirteen Down)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il riempimento di un posto vuoto dal tronco è obbligatorio e immediato, come dice la pagina («immediately filled»).", "modifiche": [["m", "riempi_da_tronco", {"effetto": "nessuno"}]], "frasi": [["Il riempimento di un posto vuoto dal tronco è obbligatorio e immediato, come dice la pagina («immediately filled»).", "Risposta «No»: riempire un posto vuoto dal tronco è facoltativo."]]}, {"assunzione": "Finito il tronco, riempire un posto vuoto è facoltativo (la pagina dice «may be filled»), con la cima del pozzo o la prima carta del tallone.", "modifiche": [["q", "pozzo_ala", "obbligatoria"], ["q", "tallone_ala", "obbligatoria"]], "frasi": [["Finito il tronco, riempire un posto vuoto è facoltativo (la pagina dice «may be filled»), con la cima del pozzo o la prima carta del tallone.", "Risposta «No»: finito il tronco, riempire un posto vuoto è obbligatorio."]]}, {"assunzione": "La pagina dice di girare il tallone quando dalle ali non ci sono più mosse: la pesca ha la priorità più bassa, ma la strategia può sceglierla anche se restano altre mosse.", "modifiche": [["q", "pesca", "ripiego"]], "frasi": [["La pagina dice di girare il tallone quando dalle ali non ci sono più mosse: la pesca ha la priorità più bassa, ma la strategia può sceglierla anche se restano altre mosse.", "Risposta «No»: si gira il tallone solo quando non ci sono altre mosse."]]}, {"assunzione": "Le carte già sulle basi non si possono riprendere.", "modifiche": [["cp", "riempi_da_tronco", "riempi_da_tronco_riporta_basi", {"da": "base_del_seme(zona)", "da_zona": "basi", "effetto": "nessuno", "param": ""}]], "frasi": [["Le carte già sulle basi non si possono riprendere.", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}], "note": ["La posizione delle zone è scelta qui: le ali sono su un'unica fila, con il tronco sotto al centro, e tallone e pozzo in alto a sinistra.", "Si segue la regola principale della pagina, senza costruzioni sulle ali. La variante di Helen L. Coops (si scende per seme, al massimo tre carte per posto), usata da molti programmi, non è inclusa."]}, "builder_originale": {"codice": "def build_s_eagle_wing_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Eagle_Wing_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 323\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.53), max(_sc, 0.64)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── basi (basi_seme) ──\n    _basi_x0 = margin_x + int((94 - BB_X) * _sx)\n    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_w, _basi_h = int(130 * _sc), int(89 * _sc)\n    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0\n    _basi_nc, _basi_dr = 4, 0   # una sola fila\n    basi_raw = data.get(\"basi\", {})\n    _semi_ord_basi = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi):\n        _p = basi_raw.get(_s, []) if isinstance(basi_raw, dict) \\\n            else (basi_raw[_i] if _i < len(basi_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_x0 + (_i % _basi_nc) * _basi_dx,\n            \"y\":          _basi_y0 + (_i // _basi_nc) * _basi_dr + _i * _basi_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── ali (griglia) ──\n    _ali_x0 = margin_x + int((12 - BB_X) * _sx)\n    _ali_y0 = margin_y + int((125 - BB_Y) * _sy)\n    _ali_w, _ali_h = int(296 * _sc), int(99 * _sc)\n    _ali_dx, _ali_dy = max(_ali_w // 8, CARD_W + 4), 0\n    _ali_nc, _ali_dr = 8, 0   # una sola fila\n    ali_raw = data.get(\"ali\", [])\n    _ali_lst = ali_raw if isinstance(ali_raw, list) else []\n    for _ci in range(8):\n        _col = _ali_lst[_ci] if _ci < len(_ali_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _ali_x0 + (_ci % _ali_nc) * _ali_dx,\n            \"y\":          _ali_y0 + (_ci // _ali_nc) * _ali_dr + _ci * _ali_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── tronco (pila_coperta) ──\n    _tronco_x0 = margin_x + int((145 - BB_X) * _sx)\n    _tronco_y0 = margin_y + int((246 - BB_Y) * _sy)\n    _tronco_w, _tronco_h = int(40 * _sc), int(89 * _sc)\n    _tronco_dx, _tronco_dy = max(_tronco_w // 5, CARD_W + 4), 0\n    _tronco_nc, _tronco_dr = 5, 0   # una sola fila\n    tronco_raw = data.get(\"tronco\", [])\n    _tronco_lst = tronco_raw if isinstance(tronco_raw, list) else []\n    _tronco_top = _tronco_lst[-1] if _tronco_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tronco_lst else None,\n        \"x\":          _tronco_x0,\n        \"y\":          _tronco_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tronco_top is None,\n        \"depth\":      len(_tronco_lst),\n        \"carte\":      len(_tronco_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(89 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(89 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_s_eagle_wing_wiz"}, "designer": [{"h": 89, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 130, "x": 94, "y": 12}, {"h": 99, "label": "Ali", "nome": "ali", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 125}, {"h": 89, "label": "Tronco (riserva)", "nome": "tronco", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 145, "y": 246}, {"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 89, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}], "distrib": [{"carte": 13, "coperte": "tutte", "schema": "n_carte", "zona": "tronco"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "ali"}, {"carte": 1, "coperte": "nessuna", "schema": "prima_carta", "zona": "basi"}, {"carte": 30, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti con una carta ciascuno, le ali: 4 a sinistra e 4 a destra del tronco.\n- Carte coperte: il tronco.\n- Tallone: 30 carte coperte.\n- Altre zone: tronco di 13 carte; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle ali e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle ali non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un posto vuoto delle ali si riempie subito dal tronco; finito il tronco, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: l'ultima carta del tronco può andare direttamente sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: finito il tronco, riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Eagle_Wing_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "ali", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tronco", "effetto": "obbligatoria", "nome": "riempi_da_tronco", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tronco", "effetto": "nessuno", "nome": "tronco_base", "op": "", "param": "| da_max:1"}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "ali", "effetto": "nessuno", "nome": "ala_base", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "ali", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_ala", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "ali", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_ala", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ribaltamenti del pozzo", "max": 9, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "Ali", "n": 8, "nome": "ali", "tipo": "griglia"}, {"etichetta": "Tronco (riserva)", "nome": "tronco", "tipo": "pila_coperta"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}]}
