from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Florentine_Patience_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 5 pile a croce, una carta ciascuna: 4 bracci e un centro.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 46 carte coperte.\n"
        "- Altre zone: centro: una carta; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni braccio, la carta del centro e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sui bracci in discesa, di qualsiasi seme, con il Re sull'Asso.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un braccio vuoto o nel centro vuoto va qualsiasi carta.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: al centro sta una carta sola, su cui non si costruisce.\n"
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
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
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
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi",
                "disposizione": "angoli"
            },
            {
                "nome": "tableau",
                "tipo": "colonne",
                "etichetta": "Bracci",
                "n": 4,
                "disposizione": "croce"
            },
            {
                "nome": "centro",
                "tipo": "pila",
                "etichetta": "Centro",
                "disposizione": "stella:0"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Florentine_Patience_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FlorentinePatienceWiz:
    """Logica di una singola partita a S_Florentine_Patience_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.tableau: list = [[] for _ in range(4)]  # 4 pile
        self.centro: list = []  # pila singola
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        self._valore_base = 1  # valore da cui partono le basi (prima_carta)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: prima_carta (1)
        _c = _carte[_pos]  # la prima carta va sulla base del suo seme
        _pos += 1
        self.basi[_c[1]].append(_c)
        self._valore_base = self._rango(_c)  # le basi partono da questo valore
        # tableau: per_pila (1)
        for _i in range(len(self.tableau)):
            self.tableau[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # centro: n_carte (1)
        self.centro.extend(_carte[_pos:_pos + 1])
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
                    "type": "s_florentine_patience_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "tableau": [list(c) for c in getattr(self, "tableau", [])],
                        "centro": list(getattr(self, "centro", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tableau_base         ogni_pila(zona)(tableau) -> base_del_seme(zona)(basi)  SE sale_dalla_base o valore_delle_basi  EFF nessuno
    # MOSSA centro_base          cima(zona)(centro) -> base_del_seme(zona)(basi)  SE sale_dalla_base o valore_delle_basi  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> base_del_seme(zona)(basi)  SE sale_dalla_base o valore_delle_basi  EFF nessuno
    # MOSSA tableau_tableau      ogni_pila(zona)(tableau) -> ogni_pila(zona)(tableau)  SE costruzione o zona_vuota  PAR scende,giro  EFF nessuno
    # MOSSA centro_tableau       cima(zona)(centro) -> ogni_pila(zona)(tableau)  SE costruzione o zona_vuota  PAR scende,giro  EFF nessuno
    # MOSSA pozzo_tableau        pozzo(pozzo) -> ogni_pila(zona)(tableau)  SE costruzione o zona_vuota  PAR scende,giro  EFF nessuno
    # MOSSA tableau_centro       ogni_pila(zona)(tableau) -> cima(zona)(centro)  SE zona_vuota  EFF nessuno
    # MOSSA pozzo_centro         pozzo(pozzo) -> cima(zona)(centro)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone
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

    def _mosse_tableau_base(self, stato) -> list:
        """Mosse legali: tableau_base - ogni_pila(zona)(tableau) -> base_del_seme(zona)(basi) se sale_dalla_base o valore_delle_basi"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if ((self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1))) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi.values() if _p)):
                    mosse.append(('tableau_base', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_centro_base(self, stato) -> list:
        """Mosse legali: centro_base - cima(zona)(centro) -> base_del_seme(zona)(basi) se sale_dalla_base o valore_delle_basi"""
        mosse = []
        _sorgenti = [(None, self.centro, 1)] if self.centro else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if ((self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1))) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi.values() if _p)):
                    mosse.append(('centro_base', _i_da, _k, _i_a))
        return mosse

    def _applica_centro_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.centro
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> base_del_seme(zona)(basi) se sale_dalla_base o valore_delle_basi"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if ((self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1))) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi.values() if _p)):
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_tableau(self, stato) -> list:
        """Mosse legali: tableau_tableau - ogni_pila(zona)(tableau) -> ogni_pila(zona)(tableau) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1) or (_a_carta is None):
                    mosse.append(('tableau_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_centro_tableau(self, stato) -> list:
        """Mosse legali: centro_tableau - cima(zona)(centro) -> ogni_pila(zona)(tableau) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.centro, 1)] if self.centro else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1) or (_a_carta is None):
                    mosse.append(('centro_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_centro_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.centro
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_tableau(self, stato) -> list:
        """Mosse legali: pozzo_tableau - pozzo(pozzo) -> ogni_pila(zona)(tableau) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1) or (_a_carta is None):
                    mosse.append(('pozzo_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_centro(self, stato) -> list:
        """Mosse legali: tableau_centro - ogni_pila(zona)(tableau) -> cima(zona)(centro) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.centro)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tableau_centro', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_centro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro.extend(_carte)
        return stato

    def _mosse_pozzo_centro(self, stato) -> list:
        """Mosse legali: pozzo_centro - pozzo(pozzo) -> cima(zona)(centro) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.centro)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_centro', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_centro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro.extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        if self.pozzo and self._giri_pesca < 1:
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
        mosse += self._mosse_tableau_base(stato)
        mosse += self._mosse_centro_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_tableau_tableau(stato)
        mosse += self._mosse_centro_tableau(stato)
        mosse += self._mosse_pozzo_tableau(stato)
        mosse += self._mosse_tableau_centro(stato)
        mosse += self._mosse_pozzo_centro(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tableau_base':
            stato = self._applica_tableau_base(stato, mossa)
        elif tipo == 'centro_base':
            stato = self._applica_centro_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'tableau_tableau':
            stato = self._applica_tableau_tableau(stato, mossa)
        elif tipo == 'centro_tableau':
            stato = self._applica_centro_tableau(stato, mossa)
        elif tipo == 'pozzo_tableau':
            stato = self._applica_pozzo_tableau(stato, mossa)
        elif tipo == 'tableau_centro':
            stato = self._applica_tableau_centro(stato, mossa)
        elif tipo == 'pozzo_centro':
            stato = self._applica_pozzo_centro(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'tableau': [list(_p) for _p in self.tableau],
            'centro': list(self.centro),
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.tableau = [list(_p) for _p in salvato['tableau']]
        self.centro = list(salvato['centro'])
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.tableau)), tuple(self.centro),)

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
        for p, c in ((p, 0) for p in self.tableau):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and (self._rango(_sotto) - self._rango(_su)) % len(self.VALORI) == 1:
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
    engine = GameEngine(game_class=FlorentinePatienceWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Florentine_Patience_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.29), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── stella: anelli concentrici fino all'anello 'angoli' (core/geometria.py) ──
    from core.geometria import stella_in_rettangolo as _stella, misura_stella as _misura_stella
    _stella_x0 = margin_x + int((136 - BB_X) * _sx)
    _stella_y0 = margin_y + int((12 - BB_Y) * _sy)
    _stella_w, _stella_h = int(171 * _sc), int(356 * _sc)
    # la stella non si schiaccia: almeno le carte affiancate con il loro spazio
    _stella_w, _stella_h = (max(_stella_w, int(_misura_stella('angoli', CARD_W, CARD_H)[0])),
                            max(_stella_h, int(_misura_stella('angoli', CARD_W, CARD_H)[1])))

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((147 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(85 * _sc)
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
    _pozzo_x0 = margin_x + int((68 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((147 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(85 * _sc)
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

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((136 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(171 * _sc), int(356 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", {})
    if isinstance(basi_raw, dict):
        basi_raw = [basi_raw.get(_s, []) for _s in ("c", "q", "f", "p")]
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    _basi_cop = data.get("basi_coperte", [0] * len(_basi_lst))
    for _ci, (_x, _y) in enumerate(_stella('angoli', 4, 'angoli',
                                           _stella_x0, _stella_y0, _stella_w, _stella_h,
                                           CARD_W, CARD_H)):
        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _nc   = _basi_cop[_ci] if isinstance(_basi_cop, list) and _ci < len(_basi_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    # ── tableau (colonne) ──
    _tableau_x0 = margin_x + int((136 - BB_X) * _sx)
    _tableau_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tableau_w, _tableau_h = int(171 * _sc), int(356 * _sc)
    _tableau_dx, _tableau_dy = max(_tableau_w // 4, CARD_W + 4), 0
    _tableau_nc, _tableau_dr = 4, 0   # una sola fila
    tableau_raw = data.get("tableau", [])
    _tableau_lst = tableau_raw if isinstance(tableau_raw, list) else []
    _tableau_cop = data.get("tableau_coperte", [0] * len(_tableau_lst))
    for _ci, (_x, _y) in enumerate(_stella('croce', 4, 'angoli',
                                           _stella_x0, _stella_y0, _stella_w, _stella_h,
                                           CARD_W, CARD_H)):
        _pila = _tableau_lst[_ci] if _ci < len(_tableau_lst) else []
        _nc   = _tableau_cop[_ci] if isinstance(_tableau_cop, list) and _ci < len(_tableau_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    # ── centro (pila) ──
    _centro_x0 = margin_x + int((136 - BB_X) * _sx)
    _centro_y0 = margin_y + int((12 - BB_Y) * _sy)
    _centro_w, _centro_h = int(171 * _sc), int(356 * _sc)
    _centro_dx, _centro_dy = max(_centro_w // 5, CARD_W + 4), 0
    _centro_nc, _centro_dr = 5, 0   # una sola fila
    centro_raw = data.get("centro", [])
    _centro_lst = [centro_raw if isinstance(centro_raw, list) else []]
    _centro_cop = data.get("centro_coperte", [0] * len(_centro_lst))
    for _ci, (_x, _y) in enumerate(_stella(0, 1, 'angoli',
                                           _stella_x0, _stella_y0, _stella_w, _stella_h,
                                           CARD_W, CARD_H)):
        _pila = _centro_lst[_ci] if _ci < len(_centro_lst) else []
        _nc   = _centro_cop[_ci] if isinstance(_centro_cop, list) and _ci < len(_centro_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La prima carta delle basi fissa il valore da cui partono tutte, con giro dal Re all'Asso."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile a croce, una carta ciascuna: 4 bracci e un centro.\n- Carte coperte: nessuna.\n- Tallone: 46 carte coperte.\n- Altre zone: centro: una carta; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni braccio, la carta del centro e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sui bracci in discesa, di qualsiasi seme, con il Re sull'Asso.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un braccio vuoto o nel centro vuoto va qualsiasi carta.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: al centro sta una carta sola, su cui non si costruisce.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile a croce, una carta ciascuna: 4 bracci e un centro.\n- Carte coperte: nessuna.\n- Tallone: 46 carte coperte.\n- Altre zone: centro: una carta; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni braccio, la carta del centro e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sui bracci in discesa, di qualsiasi seme, con il Re sull'Asso.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un braccio vuoto o nel centro vuoto va qualsiasi carta.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: al centro sta una carta sola, su cui non si costruisce.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "https://www.semicolon.com/Solitaire/Rules/FlorentineSolitaire.html", "regole_non_esprimibili": [], "titolo": "Florentine Patience", "verifiche": [{"accettata": true, "nota": ""}], "note": ["La prima carta delle basi fissa il valore da cui partono tutte, con giro dal Re all'Asso."]}, "builder_originale": null, "designer": [{"h": 85, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 147}, {"h": 85, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 68, "y": 147}, {"h": 356, "label": "Basi", "nome": "basi", "props": {"disposizione": "angoli", "n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 171, "x": 136, "y": 12}, {"h": 356, "label": "Bracci", "nome": "tableau", "props": {"disposizione": "croce", "n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 171, "x": 136, "y": 12}, {"h": 356, "label": "Centro", "nome": "centro", "props": {"disposizione": "stella:0", "tipo_zona": "pila"}, "tipo": "pila", "w": 171, "x": 136, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "prima_carta", "zona": "basi"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tableau"}, {"carte": 1, "coperte": "nessuna", "schema": "n_carte", "zona": "centro"}, {"carte": 46, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile a croce, una carta ciascuna: 4 bracci e un centro.\n- Carte coperte: nessuna.\n- Tallone: 46 carte coperte.\n- Altre zone: centro: una carta; 4 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni braccio, la carta del centro e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sui bracci in discesa, di qualsiasi seme, con il Re sull'Asso.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un braccio vuoto o nel centro vuoto va qualsiasi carta.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: al centro sta una carta sola, su cui non si costruisce.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Florentine_Patience_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "sale_dalla_base", "condizione2": "valore_delle_basi", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_base", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "sale_dalla_base", "condizione2": "valore_delle_basi", "da": "cima(zona)", "da_zona": "centro", "effetto": "nessuno", "nome": "centro_base", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "sale_dalla_base", "condizione2": "valore_delle_basi", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_tableau", "op": "o", "param": "scende,giro"}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "centro", "effetto": "nessuno", "nome": "centro_tableau", "op": "o", "param": "scende,giro"}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_tableau", "op": "o", "param": "scende,giro"}, {"a": "cima(zona)", "a_zona": "centro", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_centro", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "centro", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_centro", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"disposizione": "angoli", "etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"disposizione": "croce", "etichetta": "Bracci", "n": 4, "nome": "tableau", "tipo": "colonne"}, {"disposizione": "stella:0", "etichetta": "Centro", "nome": "centro", "tipo": "pila"}]}
