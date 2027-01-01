from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Four_Winds_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 posti da una carta, in quattro gruppi da 4 attorno alle basi: Nord, Ovest, Est e Sud.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 32 carte coperte.\n"
        "- Altre zone: 4 basi con gli Assi; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle dei 16 posti e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sui 16 posti non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono con la cima del pozzo.\n"
        "- Uso del tallone: quando non ci sono altre mosse si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa possibile.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: prima le carte vanno sulle basi, poi si riempiono i posti vuoti, infine si pesca.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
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
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "nord",
                "tipo": "griglia",
                "etichetta": "Nord",
                "n": 4
            },
            {
                "nome": "ovest",
                "tipo": "griglia",
                "etichetta": "Ovest",
                "n": 4
            },
            {
                "nome": "est",
                "tipo": "griglia",
                "etichetta": "Est",
                "n": 4
            },
            {
                "nome": "sud",
                "tipo": "griglia",
                "etichetta": "Sud",
                "n": 4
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
    "id": "analizzatore/D_Four_Winds_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FourWindsWiz:
    """Logica di una singola partita a D_Four_Winds_wiz."""

    def __init__(self, semi, valori, carte_pescate=1, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.nord: list = [[] for _ in range(4)]  # 4 pile
        self.ovest: list = [[] for _ in range(4)]  # 4 pile
        self.est: list = [[] for _ in range(4)]  # 4 pile
        self.sud: list = [[] for _ in range(4)]  # 4 pile
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: assi (1)
        for _s in self.basi:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi[_s].append(_asso)
        # nord: per_pila (1)
        for _i in range(len(self.nord)):
            self.nord[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # ovest: per_pila (1)
        for _i in range(len(self.ovest)):
            self.ovest[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # est: per_pila (1)
        for _i in range(len(self.est)):
            self.est[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # sud: per_pila (1)
        for _i in range(len(self.sud)):
            self.sud[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "d_four_winds_wiz",
                    "data": {
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "nord": [list(c) for c in getattr(self, "nord", [])],
                        "ovest": [list(c) for c in getattr(self, "ovest", [])],
                        "est": [list(c) for c in getattr(self, "est", [])],
                        "sud": [list(c) for c in getattr(self, "sud", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA nord_base            ogni_pila(zona)(nord) -> base_del_seme(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA ovest_base           ogni_pila(zona)(ovest) -> base_del_seme(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA est_base             ogni_pila(zona)(est) -> base_del_seme(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA sud_base             ogni_pila(zona)(sud) -> base_del_seme(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> base_del_seme(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_nord           pozzo(pozzo) -> ogni_pila(zona)(nord)  SE zona_vuota  EFF nessuno
    # MOSSA pozzo_ovest          pozzo(pozzo) -> ogni_pila(zona)(ovest)  SE zona_vuota  EFF nessuno
    # MOSSA pozzo_est            pozzo(pozzo) -> ogni_pila(zona)(est)  SE zona_vuota  EFF nessuno
    # MOSSA pozzo_sud            pozzo(pozzo) -> ogni_pila(zona)(sud)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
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

    def _mosse_nord_base(self, stato) -> list:
        """Mosse legali: nord_base - ogni_pila(zona)(nord) -> base_del_seme(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.nord) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('nord_base', _i_da, _k, _i_a))
        return mosse

    def _applica_nord_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.nord[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_ovest_base(self, stato) -> list:
        """Mosse legali: ovest_base - ogni_pila(zona)(ovest) -> base_del_seme(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.ovest) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('ovest_base', _i_da, _k, _i_a))
        return mosse

    def _applica_ovest_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.ovest[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_est_base(self, stato) -> list:
        """Mosse legali: est_base - ogni_pila(zona)(est) -> base_del_seme(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.est) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('est_base', _i_da, _k, _i_a))
        return mosse

    def _applica_est_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.est[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_sud_base(self, stato) -> list:
        """Mosse legali: sud_base - ogni_pila(zona)(sud) -> base_del_seme(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.sud) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('sud_base', _i_da, _k, _i_a))
        return mosse

    def _applica_sud_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.sud[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> base_del_seme(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_nord(self, stato) -> list:
        """Mosse legali: pozzo_nord - pozzo(pozzo) -> ogni_pila(zona)(nord) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.nord))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_nord', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_nord(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.nord[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_ovest(self, stato) -> list:
        """Mosse legali: pozzo_ovest - pozzo(pozzo) -> ogni_pila(zona)(ovest) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.ovest))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_ovest', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_ovest(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.ovest[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_est(self, stato) -> list:
        """Mosse legali: pozzo_est - pozzo(pozzo) -> ogni_pila(zona)(est) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.est))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_est', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_est(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.est[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_sud(self, stato) -> list:
        """Mosse legali: pozzo_sud - pozzo(pozzo) -> ogni_pila(zona)(sud) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.sud))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_sud', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_sud(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.sud[_i_a].extend(_carte)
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
        mosse += self._mosse_nord_base(stato)
        mosse += self._mosse_ovest_base(stato)
        mosse += self._mosse_est_base(stato)
        mosse += self._mosse_sud_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_pozzo_nord(stato)
        mosse += self._mosse_pozzo_ovest(stato)
        mosse += self._mosse_pozzo_est(stato)
        mosse += self._mosse_pozzo_sud(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'nord_base':
            stato = self._applica_nord_base(stato, mossa)
        elif tipo == 'ovest_base':
            stato = self._applica_ovest_base(stato, mossa)
        elif tipo == 'est_base':
            stato = self._applica_est_base(stato, mossa)
        elif tipo == 'sud_base':
            stato = self._applica_sud_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'pozzo_nord':
            stato = self._applica_pozzo_nord(stato, mossa)
        elif tipo == 'pozzo_ovest':
            stato = self._applica_pozzo_ovest(stato, mossa)
        elif tipo == 'pozzo_est':
            stato = self._applica_pozzo_est(stato, mossa)
        elif tipo == 'pozzo_sud':
            stato = self._applica_pozzo_sud(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'nord': [list(_p) for _p in self.nord],
            'ovest': [list(_p) for _p in self.ovest],
            'est': [list(_p) for _p in self.est],
            'sud': [list(_p) for _p in self.sud],
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
        }

    def _ripristina(self, salvato: dict):
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.nord = [list(_p) for _p in salvato['nord']]
        self.ovest = [list(_p) for _p in salvato['ovest']]
        self.est = [list(_p) for _p in salvato['est']]
        self.sud = [list(_p) for _p in salvato['sud']]
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.nord)), tuple(map(tuple, self.ovest)), tuple(map(tuple, self.est)), tuple(map(tuple, self.sud)), tuple(self.tallone), tuple(self.pozzo),)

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

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if all(len(b) == len(self.VALORI) for b in self.basi.values()):  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta: la prima mossa, in ordine di priorità, che porta a una
            # posizione mai vista. Così la partita non gira a vuoto: un giro del
            # tallone senza progressi riporta a una posizione già vista e finisce.
            scelta = None
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    viste.add(chiave)
                    scelta = mossa
                    break
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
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
    engine = GameEngine(game_class=FourWindsWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Four_Winds_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 272, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.56), max(_sc, 1.1)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((124 - BB_X) * _sx)
    _basi_y0 = margin_y + int((136 - BB_Y) * _sy)
    _basi_w, _basi_h = int(71 * _sc), int(106 * _sc)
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

    # ── nord (griglia) ──
    _nord_x0 = margin_x + int((124 - BB_X) * _sx)
    _nord_y0 = margin_y + int((12 - BB_Y) * _sy)
    _nord_w, _nord_h = int(71 * _sc), int(106 * _sc)
    _nord_nc = 2   # pile per riga
    _nord_dx, _nord_dy = max(_nord_w // _nord_nc, CARD_W + 4), 0
    _nord_dr = max(_nord_h // 2, CARD_H + 4)   # passo tra le righe
    nord_raw = data.get("nord", [])
    _nord_lst = nord_raw if isinstance(nord_raw, list) else []
    for _ci in range(4):
        _col = _nord_lst[_ci] if _ci < len(_nord_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _nord_x0 + (_ci % _nord_nc) * _nord_dx,
            "y":          _nord_y0 + (_ci // _nord_nc) * _nord_dr + _ci * _nord_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── ovest (griglia) ──
    _ovest_x0 = margin_x + int((35 - BB_X) * _sx)
    _ovest_y0 = margin_y + int((136 - BB_Y) * _sy)
    _ovest_w, _ovest_h = int(71 * _sc), int(106 * _sc)
    _ovest_nc = 2   # pile per riga
    _ovest_dx, _ovest_dy = max(_ovest_w // _ovest_nc, CARD_W + 4), 0
    _ovest_dr = max(_ovest_h // 2, CARD_H + 4)   # passo tra le righe
    ovest_raw = data.get("ovest", [])
    _ovest_lst = ovest_raw if isinstance(ovest_raw, list) else []
    for _ci in range(4):
        _col = _ovest_lst[_ci] if _ci < len(_ovest_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _ovest_x0 + (_ci % _ovest_nc) * _ovest_dx,
            "y":          _ovest_y0 + (_ci // _ovest_nc) * _ovest_dr + _ci * _ovest_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── est (griglia) ──
    _est_x0 = margin_x + int((213 - BB_X) * _sx)
    _est_y0 = margin_y + int((136 - BB_Y) * _sy)
    _est_w, _est_h = int(71 * _sc), int(106 * _sc)
    _est_nc = 2   # pile per riga
    _est_dx, _est_dy = max(_est_w // _est_nc, CARD_W + 4), 0
    _est_dr = max(_est_h // 2, CARD_H + 4)   # passo tra le righe
    est_raw = data.get("est", [])
    _est_lst = est_raw if isinstance(est_raw, list) else []
    for _ci in range(4):
        _col = _est_lst[_ci] if _ci < len(_est_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _est_x0 + (_ci % _est_nc) * _est_dx,
            "y":          _est_y0 + (_ci // _est_nc) * _est_dr + _ci * _est_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── sud (griglia) ──
    _sud_x0 = margin_x + int((124 - BB_X) * _sx)
    _sud_y0 = margin_y + int((261 - BB_Y) * _sy)
    _sud_w, _sud_h = int(71 * _sc), int(106 * _sc)
    _sud_nc = 2   # pile per riga
    _sud_dx, _sud_dy = max(_sud_w // _sud_nc, CARD_W + 4), 0
    _sud_dr = max(_sud_h // 2, CARD_H + 4)   # passo tra le righe
    sud_raw = data.get("sud", [])
    _sud_lst = sud_raw if isinstance(sud_raw, list) else []
    for _ci in range(4):
        _col = _sud_lst[_ci] if _ci < len(_sud_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _sud_x0 + (_ci % _sud_nc) * _sud_dx,
            "y":          _sud_y0 + (_ci // _sud_nc) * _sud_dr + _ci * _sud_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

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
    _pozzo_x0 = margin_x + int((50 - BB_X) * _sx)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice solo che Four Winds è nello stile di Carpet e ha 16 pile di tableau a forma dei quattro punti cardinali (affermazione senza fonte): mazzo, basi, mosse, tallone e fine partita sono presi dalle regole di Carpet.", "Un solo mazzo da 52 carte, con i 4 Assi messi sulle basi all'inizio, come nel Carpet principale.", "Ognuna delle 16 pile riceve una sola carta scoperta e funziona come un posto del tappeto: non vi si costruisce sopra. Restano 32 carte nel tallone.", "Le 16 pile sono divise in quattro gruppi da 4 (Nord, Ovest, Est, Sud), disegnati come blocchi 2×2 attorno alle basi: la pagina non descrive la forma nel dettaglio.", "I posti vuoti accettano qualsiasi carta dal pozzo, in qualunque gruppo, e si riempiono appena possibile. Se il pozzo è vuoto, la carta del tallone passa prima dal pozzo.", "Le carte non si spostano da un posto all'altro e non tornano dalle basi.", "Il tallone si usa una volta sola.", "Gioco trattato come deterministico: prima le mosse verso le basi, poi il riempimento dei posti (Nord, Ovest, Est, Sud), infine la pesca."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti da una carta, in quattro gruppi da 4 attorno alle basi: Nord, Ovest, Est e Sud.\n- Carte coperte: nessuna.\n- Tallone: 32 carte coperte.\n- Altre zone: 4 basi con gli Assi; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dei 16 posti e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui 16 posti non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono con la cima del pozzo.\n- Uso del tallone: quando non ci sono altre mosse si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: prima le carte vanno sulle basi, poi si riempiono i posti vuoti, infine si pesca.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti da una carta, in quattro gruppi da 4 attorno alle basi: Nord, Ovest, Est e Sud.\n- Carte coperte: nessuna.\n- Tallone: 32 carte coperte.\n- Altre zone: 4 basi con gli Assi; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dei 16 posti e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui 16 posti non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono con la cima del pozzo.\n- Uso del tallone: quando non ci sono altre mosse si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: prima le carte vanno sulle basi, poi si riempiono i posti vuoti, infine si pesca.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Carpet_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Four Winds", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Gioco trattato come deterministico: prima le mosse verso le basi, poi il riempimento dei posti (Nord, Ovest, Est, Sud), infine la pesca.", "La pagina dice solo che Four Winds è nello stile di Carpet e ha 16 pile di tableau a forma dei quattro punti cardinali (affermazione senza fonte): mazzo, basi, mosse, tallone e fine partita sono presi dalle regole di Carpet.", "Le 16 pile sono divise in quattro gruppi da 4 (Nord, Ovest, Est, Sud), disegnati come blocchi 2×2 attorno alle basi: la pagina non descrive la forma nel dettaglio.", "Un solo mazzo da 52 carte, con i 4 Assi messi sulle basi all'inizio, come nel Carpet principale."], "alternative": [{"assunzione": "Il tallone si usa una volta sola.", "modifiche": [["m", "pesca", {"effetto": "ricicla_tallone_n"}]], "frasi": [["Il tallone si usa una volta sola.", "Risposta «No»: il pozzo si ribalta due volte."]]}, {"assunzione": "Le carte non si spostano da un posto all'altro e non tornano dalle basi.", "modifiche": [["cp", "pozzo_nord", "pozzo_nord_riporta_basi", {"da": "base_del_seme(zona)", "da_zona": "basi", "effetto": "nessuno", "param": ""}]], "frasi": [["Le carte non si spostano da un posto all'altro e non tornano dalle basi.", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}]}, "builder_originale": null, "designer": [{"h": 106, "label": "Basi", "nome": "basi", "props": {"n": 2, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 71, "x": 124, "y": 136}, {"h": 106, "label": "Nord", "nome": "nord", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 71, "x": 124, "y": 12}, {"h": 106, "label": "Ovest", "nome": "ovest", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 71, "x": 35, "y": 136}, {"h": 106, "label": "Est", "nome": "est", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 71, "x": 213, "y": 136}, {"h": 106, "label": "Sud", "nome": "sud", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 71, "x": 124, "y": 261}, {"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 50, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "nord"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "ovest"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "est"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "sud"}, {"carte": 32, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti da una carta, in quattro gruppi da 4 attorno alle basi: Nord, Ovest, Est e Sud.\n- Carte coperte: nessuna.\n- Tallone: 32 carte coperte.\n- Altre zone: 4 basi con gli Assi; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dei 16 posti e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sui 16 posti non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono con la cima del pozzo.\n- Uso del tallone: quando non ci sono altre mosse si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: prima le carte vanno sulle basi, poi si riempiono i posti vuoti, infine si pesca.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Four_Winds_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "nord", "effetto": "nessuno", "nome": "nord_base", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "ovest", "effetto": "nessuno", "nome": "ovest_base", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "est", "effetto": "nessuno", "nome": "est_base", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "sud", "effetto": "nessuno", "nome": "sud_base", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "nord", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_nord", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "ovest", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_ovest", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "est", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_est", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "sud", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_sud", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "Nord", "n": 4, "nome": "nord", "tipo": "griglia"}, {"etichetta": "Ovest", "n": 4, "nome": "ovest", "tipo": "griglia"}, {"etichetta": "Est", "n": 4, "nome": "est", "tipo": "griglia"}, {"etichetta": "Sud", "n": 4, "nome": "sud", "tipo": "griglia"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}]}
