from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c']  # semi delle carte del mazzo
N_MAZZI = 8  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Windmill_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 posti di riserva a croce, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 95 carte coperte.\n"
        "- Altre zone: base principale al centro, con un Asso; 4 basi secondarie e pozzo, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della riserva, la cima del pozzo e la cima delle basi secondarie.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: la principale in salita, dall'Asso, fino a 52 carte, con l'Asso dopo il Re; le 4 secondarie dal Re all'Asso; tutte di qualsiasi seme.\n"
        "- Spostamenti: sulla riserva non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito con la cima del pozzo o, se il pozzo è vuoto, dal tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: la cima di una base secondaria può passare sulla principale, ma mai due volte di fila.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n"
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
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "principale",
                "tipo": "basi_seme",
                "etichetta": "Base principale",
                "disposizione": "celle:2,2"
            },
            {
                "nome": "secondarie",
                "tipo": "griglia",
                "etichetta": "Basi dei Re",
                "n": 4,
                "disposizione": "celle:0.5,0.5;3.5,0.5;3.5,3.5;0.5,3.5"
            },
            {
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Riserva",
                "n": 8,
                "disposizione": "celle:2,0;2,1;3,2;4,2;2,3;2,4;0,2;1,2"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Windmill_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class WindmillWiz:
    """Logica di una singola partita a S_Windmill_wiz."""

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
        self.principale: dict = {s: [] for s in semi}  # basi per seme
        self.secondarie: list = [[] for _ in range(4)]  # 4 pile
        self.riserva: list = [[] for _ in range(8)]  # 8 pile
        self._ultima_principale = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._valore_base = 1  # valore da cui partono le basi (prima_carta)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # principale: assi (1)
        for _s in self.principale:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.principale[_s].append(_asso)
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_windmill_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "principale": {s: list(v) for s, v in getattr(self, "principale", {}).items()},
                        "secondarie": [list(c) for c in getattr(self, "secondarie", [])],
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_da_pozzo      pozzo(pozzo) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_da_tallone    cima(zona)(tallone) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF obbligatoria
    # MOSSA riserva_principale   ogni_pila(zona)(riserva) -> base_del_seme(zona)(principale)  SE sale_dalla_base  EFF nessuno
    # MOSSA pozzo_principale     pozzo(pozzo) -> base_del_seme(zona)(principale)  SE sale_dalla_base  EFF nessuno
    # MOSSA secondaria_principale ogni_pila(zona)(secondarie) -> base_del_seme(zona)(principale)  SE sale_dalla_base  EFF nessuno
    # MOSSA riserva_secondarie   ogni_pila(zona)(riserva) -> ogni_pila(zona)(secondarie)  SE scende o re_su_vuota  EFF nessuno
    # MOSSA pozzo_secondarie     pozzo(pozzo) -> ogni_pila(zona)(secondarie)  SE scende o re_su_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(riserva)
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

    def _mosse_riempi_da_pozzo(self, stato) -> list:
        """Mosse legali: riempi_da_pozzo - pozzo(pozzo) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_da_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_da_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_da_tallone(self, stato) -> list:
        """Mosse legali: riempi_da_tallone - cima(zona)(tallone) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_da_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_da_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_principale(self, stato) -> list:
        """Mosse legali: riserva_principale - ogni_pila(zona)(riserva) -> base_del_seme(zona)(principale) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.principale[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('riserva_principale', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_principale(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.principale[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_principale(self, stato) -> list:
        """Mosse legali: pozzo_principale - pozzo(pozzo) -> base_del_seme(zona)(principale) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.principale[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('pozzo_principale', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_principale(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.principale[_i_a].extend(_carte)
        return stato

    def _mosse_secondaria_principale(self, stato) -> list:
        """Mosse legali: secondaria_principale - ogni_pila(zona)(secondarie) -> base_del_seme(zona)(principale) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.secondarie) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.principale[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('secondaria_principale', _i_da, _k, _i_a))
        return mosse

    def _applica_secondaria_principale(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.secondarie[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.principale[_i_a].extend(_carte)
        return stato

    def _ammesse_secondaria_principale(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._ultima_principale != 'secondaria_principale':
            return []
        return mosse

    def _mosse_riserva_secondarie(self, stato) -> list:
        """Mosse legali: riserva_secondarie - ogni_pila(zona)(riserva) -> ogni_pila(zona)(secondarie) se scende o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.secondarie))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('riserva_secondarie', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_secondarie(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.secondarie[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_secondarie(self, stato) -> list:
        """Mosse legali: pozzo_secondarie - pozzo(pozzo) -> ogni_pila(zona)(secondarie) se scende o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.secondarie))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pozzo_secondarie', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_secondarie(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.secondarie[_i_a].extend(_carte)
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
        _obbligate = self._mosse_riempi_da_pozzo(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi_da_tallone(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_riserva_principale(stato)
        mosse += self._mosse_pozzo_principale(stato)
        mosse += self._ammesse_secondaria_principale(self._mosse_secondaria_principale(stato))
        mosse += self._mosse_riserva_secondarie(stato)
        mosse += self._mosse_pozzo_secondarie(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_da_pozzo':
            stato = self._applica_riempi_da_pozzo(stato, mossa)
        elif tipo == 'riempi_da_tallone':
            stato = self._applica_riempi_da_tallone(stato, mossa)
        elif tipo == 'riserva_principale':
            stato = self._applica_riserva_principale(stato, mossa)
            self._ultima_principale = 'riserva_principale'
        elif tipo == 'pozzo_principale':
            stato = self._applica_pozzo_principale(stato, mossa)
            self._ultima_principale = 'pozzo_principale'
        elif tipo == 'secondaria_principale':
            stato = self._applica_secondaria_principale(stato, mossa)
            self._ultima_principale = 'secondaria_principale'
        elif tipo == 'riserva_secondarie':
            stato = self._applica_riserva_secondarie(stato, mossa)
        elif tipo == 'pozzo_secondarie':
            stato = self._applica_pozzo_secondarie(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'principale': {_s: list(_p) for _s, _p in self.principale.items()},
            'secondarie': [list(_p) for _p in self.secondarie],
            'riserva': [list(_p) for _p in self.riserva],
            '_ultima_principale': self._ultima_principale,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.principale = {_s: list(_p) for _s, _p in salvato['principale'].items()}
        self.secondarie = [list(_p) for _p in salvato['secondarie']]
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self._ultima_principale = salvato['_ultima_principale']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(tuple(_p) for _p in self.principale.values()), tuple(map(tuple, self.secondarie)), tuple(map(tuple, self.riserva)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.principale.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pozzo,riserva)."""
        return len(self.tallone) + len(self.pozzo) + sum(len(_p) for _p in self.riserva)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (not any(self.riserva)) and not (not mosse_totali) and mosse_totali:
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
            if not any(self.riserva):  # vittoria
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

    engine = GameEngine(game_class=WindmillWiz, semi=SEMI_USATI, valori=valori)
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
    """Builder layout per S_Windmill_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 272, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.36), max(_sc, 0.92)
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
    _pozzo_y0 = margin_y + int((90 - BB_Y) * _sy)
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

    # ── principale (basi_seme) ──
    _principale_x0 = margin_x + int((160 - BB_X) * _sx)
    _principale_y0 = margin_y + int((154 - BB_Y) * _sy)
    _principale_w, _principale_h = int(40 * _sc), int(64 * _sc)
    _principale_dx, _principale_dy = max(_principale_w // 4, CARD_W + 4), 0
    _principale_nc, _principale_dr = 4, 0   # una sola fila
    principale_raw = data.get("principale", {})
    _principale_lst = list(principale_raw.values()) if isinstance(principale_raw, dict) else list(principale_raw or [])
    _principale_cop = data.get("principale_coperte", [0] * len(_principale_lst))
    for _ci, (_x, _y) in enumerate([(2.0, 2.0)]):
        _pila = _principale_lst[_ci] if _ci < len(_principale_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _principale_cop[_ci] if isinstance(_principale_cop, list) and _ci < len(_principale_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((65 - BB_X) * _sx) + int(_x * (CARD_W + GAP_X)),
            "y":          margin_y + int((12 - BB_Y) * _sy) + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── secondarie (griglia) ──
    _secondarie_x0 = margin_x + int((83 - BB_X) * _sx)
    _secondarie_y0 = margin_y + int((47 - BB_Y) * _sy)
    _secondarie_w, _secondarie_h = int(183 * _sc), int(284 * _sc)
    _secondarie_dx, _secondarie_dy = max(_secondarie_w // 4, CARD_W + 4), 0
    _secondarie_nc, _secondarie_dr = 4, 0   # una sola fila
    secondarie_raw = data.get("secondarie", [])
    _secondarie_lst = secondarie_raw if isinstance(secondarie_raw, list) else []
    _secondarie_cop = data.get("secondarie_coperte", [0] * len(_secondarie_lst))
    for _ci, (_x, _y) in enumerate([(0.5, 0.5), (3.5, 0.5), (3.5, 3.5), (0.5, 3.5)]):
        _pila = _secondarie_lst[_ci] if _ci < len(_secondarie_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _secondarie_cop[_ci] if isinstance(_secondarie_cop, list) and _ci < len(_secondarie_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((65 - BB_X) * _sx) + int(_x * (CARD_W + GAP_X)),
            "y":          margin_y + int((12 - BB_Y) * _sy) + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((65 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(219 * _sc), int(356 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 8, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 8, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    for _ci, (_x, _y) in enumerate([(2.0, 0.0), (2.0, 1.0), (3.0, 2.0), (4.0, 2.0), (2.0, 3.0), (2.0, 4.0), (0.0, 2.0), (1.0, 2.0)]):
        _pila = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _riserva_cop[_ci] if isinstance(_riserva_cop, list) and _ci < len(_riserva_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _riserva_x0 + int(_x * (CARD_W + GAP_X)),
            "y":          _riserva_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["I semi non contano nelle basi: per esprimerlo si usano 8 serie di soli cuori.", "La base principale usa «sale_dalla_base» partendo dall'Asso distribuito con lo schema «assi»: si assume che la condizione riparta dall'Asso dopo il Re anche oltre le prime 13 carte, fino a 52. Va verificato nel gioco generato.", "La pagina dice che la partita inizia muovendo le carte della riserva, ma parla anche di carte giocate dal pozzo: la cima del pozzo può andare direttamente sulla base principale e sulle basi dei Re.", "Il riempimento della riserva è obbligatorio e immediato, prima dal pozzo e solo se è vuoto dal tallone, come dice la pagina.", "Vittoria quando la riserva è tutta vuota: per il riempimento immediato succede solo se anche tallone e pozzo sono finiti.", "Le carte sulle basi dei Re non stanno in una zona «basi»: il risultato conta quindi le carte rimaste in tallone, pozzo e riserva. La strategia potrebbe valutare poco le mosse verso le basi dei Re.", "Una carta si può giocare sulle basi anche quando si preferirebbe aspettare: la scelta è lasciata alla strategia. La pesca ha la priorità più bassa.", "Sconfitta: tallone finito e nessuna mossa possibile (la pagina dice solo che il pozzo non si ridistribuisce).", "La disposizione a croce con i Re negli angoli è resa in modo approssimato: riserva lungo i lati di un rettangolo, basi al centro.", "Si segue la versione principale, non la variante con la base centrale dal Re a scendere."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti di riserva a croce, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 95 carte coperte.\n- Altre zone: base principale al centro, con un Asso; 4 basi secondarie e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva, la cima del pozzo e la cima delle basi secondarie.\n- Eliminazioni: non applicabile.\n- Basi: la principale in salita, dall'Asso, fino a 52 carte, con l'Asso dopo il Re; le 4 secondarie dal Re all'Asso; tutte di qualsiasi seme.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima del pozzo o, se il pozzo è vuoto, dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la cima di una base secondaria può passare sulla principale, ma mai due volte di fila.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti di riserva a croce, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 95 carte coperte.\n- Altre zone: base principale al centro, con un Asso; 4 basi secondarie e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva, la cima del pozzo e la cima delle basi secondarie.\n- Eliminazioni: non applicabile.\n- Basi: la principale in salita, dall'Asso, fino a 52 carte, con l'Asso dopo il Re; le 4 secondarie dal Re all'Asso; tutte di qualsiasi seme.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima del pozzo o, se il pozzo è vuoto, dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la cima di una base secondaria può passare sulla principale, ma mai due volte di fila.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Windmill_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Windmill (Mulino a vento)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il riempimento della riserva è obbligatorio e immediato, prima dal pozzo e solo se è vuoto dal tallone, come dice la pagina.", "modifiche": [["m", "riempi_da_pozzo", {"effetto": "nessuno"}], ["m", "riempi_da_tallone", {"effetto": "nessuno"}]], "frasi": [["Il riempimento della riserva è obbligatorio e immediato, prima dal pozzo e solo se è vuoto dal tallone, come dice la pagina.", "Risposta «No»: il riempimento della riserva è facoltativo."]]}], "note": ["I semi non contano nelle basi: per esprimerlo si usano 8 serie di soli cuori."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 90}, {"h": 64, "label": "Base principale", "nome": "principale", "props": {"disposizione": "celle:2,2", "n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 160, "y": 154}, {"h": 284, "label": "Basi dei Re", "nome": "secondarie", "props": {"disposizione": "celle:0.5,0.5;3.5,0.5;3.5,3.5;0.5,3.5", "n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 183, "x": 83, "y": 47}, {"h": 356, "label": "Riserva", "nome": "riserva", "props": {"disposizione": "celle:2,0;2,1;3,2;4,2;2,3;2,4;0,2;1,2", "n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 219, "x": 65, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "principale"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 95, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "riserva"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 posti di riserva a croce, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 95 carte coperte.\n- Altre zone: base principale al centro, con un Asso; 4 basi secondarie e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva, la cima del pozzo e la cima delle basi secondarie.\n- Eliminazioni: non applicabile.\n- Basi: la principale in salita, dall'Asso, fino a 52 carte, con l'Asso dopo il Re; le 4 secondarie dal Re all'Asso; tutte di qualsiasi seme.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima del pozzo o, se il pozzo è vuoto, dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la cima di una base secondaria può passare sulla principale, ma mai due volte di fila.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 8, "nome": "S_Windmill_wiz", "risultato": "carte_in(tallone,pozzo,riserva)", "semi": "c", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "obbligatoria", "nome": "riempi_da_pozzo", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_da_tallone", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "principale", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_principale", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "principale", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_principale", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "principale", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "secondarie", "effetto": "nessuno", "nome": "secondaria_principale", "op": "", "param": "| mai_di_fila"}, {"a": "ogni_pila(zona)", "a_zona": "secondarie", "condizione": "scende", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_secondarie", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "secondarie", "condizione": "scende", "condizione2": "re_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_secondarie", "op": "o", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"disposizione": "celle:2,2", "etichetta": "Base principale", "nome": "principale", "tipo": "basi_seme"}, {"disposizione": "celle:0.5,0.5;3.5,0.5;3.5,3.5;0.5,3.5", "etichetta": "Basi dei Re", "n": 4, "nome": "secondarie", "tipo": "griglia"}, {"disposizione": "celle:2,0;2,1;3,2;4,2;2,3;2,4;0,2;1,2", "etichetta": "Riserva", "n": 8, "nome": "riserva", "tipo": "griglia"}]}
