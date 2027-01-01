from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Croce_di_Lorena_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 18 posti con una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 82 carte coperte.\n"
        "- Altre zone: 4 basi con un Asso per seme; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle dei 18 posti e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: cuori, quadri e fiori dall'Asso al Re per seme; quella di picche in salita con qualsiasi seme, dopo il Re l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sui 18 posti non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto vuoto va qualsiasi carta, dal pozzo o dal tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: la disposizione a croce, che è solo grafica, e il limite di 65 carte sulla base di picche."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ribaltamenti del pozzo", "tipo": "intero", "min": 0, "max": 5, "default": 2},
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
                "nome": "croce",
                "tipo": "griglia",
                "etichetta": "Croce",
                "n": 18
            },
            {
                "nome": "basi_semi",
                "tipo": "griglia",
                "etichetta": "Basi per seme (cuori, quadri, fiori)",
                "n": 3,
                "sistemate": True
            },
            {
                "nome": "onnivora",
                "tipo": "pila",
                "etichetta": "Base onnivora (Asso di picche)",
                "sistemate": True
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
    "id": "analizzatore/S_Croce_di_Lorena_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CroceDiLorenaWiz:
    """Logica di una singola partita a S_Croce_di_Lorena_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.croce: list = [[] for _ in range(18)]  # 18 pile
        self.basi_semi: list = [[] for _ in range(3)]  # 3 pile
        self.onnivora: list = []  # pila singola
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_semi: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('1', 'c', False), ('1', 'q', False), ('1', 'f', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_semi[_i % len(self.basi_semi)].append(_c)
        # onnivora: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('1', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        self.onnivora.extend(_scelte)
        # croce: per_pila (1)
        for _i in range(len(self.croce)):
            self.croce[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_croce_di_lorena_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "croce": [list(c) for c in getattr(self, "croce", [])],
                        "basi_semi": [list(c) for c in getattr(self, "basi_semi", [])],
                        "onnivora": list(getattr(self, "onnivora", [])),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA croce_a_basi_semi    ogni_pila(zona)(croce) -> ogni_pila(zona)(basi_semi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_a_basi_semi    pozzo(pozzo) -> ogni_pila(zona)(basi_semi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA croce_a_onnivora     ogni_pila(zona)(croce) -> cima(zona)(onnivora)  SE costruzione  PAR sale,giro  EFF nessuno
    # MOSSA pozzo_a_onnivora     pozzo(pozzo) -> cima(zona)(onnivora)  SE costruzione  PAR sale,giro  EFF nessuno
    # MOSSA riempi_da_tallone    cima(zona)(tallone) -> ogni_pila(zona)(croce)  SE zona_vuota  EFF nessuno
    # MOSSA riempi_da_pozzo      pozzo(pozzo) -> ogni_pila(zona)(croce)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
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

    def _mosse_croce_a_basi_semi(self, stato) -> list:
        """Mosse legali: croce_a_basi_semi - ogni_pila(zona)(croce) -> ogni_pila(zona)(basi_semi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.croce) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_semi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('croce_a_basi_semi', _i_da, _k, _i_a))
        return mosse

    def _applica_croce_a_basi_semi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.croce[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_semi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_a_basi_semi(self, stato) -> list:
        """Mosse legali: pozzo_a_basi_semi - pozzo(pozzo) -> ogni_pila(zona)(basi_semi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_semi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pozzo_a_basi_semi', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_a_basi_semi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_semi[_i_a].extend(_carte)
        return stato

    def _mosse_croce_a_onnivora(self, stato) -> list:
        """Mosse legali: croce_a_onnivora - ogni_pila(zona)(croce) -> cima(zona)(onnivora) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.croce) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.onnivora)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1:
                    mosse.append(('croce_a_onnivora', _i_da, _k, _i_a))
        return mosse

    def _applica_croce_a_onnivora(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.croce[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.onnivora.extend(_carte)
        return stato

    def _mosse_pozzo_a_onnivora(self, stato) -> list:
        """Mosse legali: pozzo_a_onnivora - pozzo(pozzo) -> cima(zona)(onnivora) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.onnivora)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1:
                    mosse.append(('pozzo_a_onnivora', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_a_onnivora(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.onnivora.extend(_carte)
        return stato

    def _mosse_riempi_da_tallone(self, stato) -> list:
        """Mosse legali: riempi_da_tallone - cima(zona)(tallone) -> ogni_pila(zona)(croce) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.croce))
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
        self.croce[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_da_pozzo(self, stato) -> list:
        """Mosse legali: riempi_da_pozzo - pozzo(pozzo) -> ogni_pila(zona)(croce) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.croce))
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
        self.croce[_i_a].extend(_carte)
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
        mosse += self._mosse_croce_a_basi_semi(stato)
        mosse += self._mosse_pozzo_a_basi_semi(stato)
        mosse += self._mosse_croce_a_onnivora(stato)
        mosse += self._mosse_pozzo_a_onnivora(stato)
        mosse += self._mosse_riempi_da_tallone(stato)
        mosse += self._mosse_riempi_da_pozzo(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'croce_a_basi_semi':
            stato = self._applica_croce_a_basi_semi(stato, mossa)
        elif tipo == 'pozzo_a_basi_semi':
            stato = self._applica_pozzo_a_basi_semi(stato, mossa)
        elif tipo == 'croce_a_onnivora':
            stato = self._applica_croce_a_onnivora(stato, mossa)
        elif tipo == 'pozzo_a_onnivora':
            stato = self._applica_pozzo_a_onnivora(stato, mossa)
        elif tipo == 'riempi_da_tallone':
            stato = self._applica_riempi_da_tallone(stato, mossa)
        elif tipo == 'riempi_da_pozzo':
            stato = self._applica_riempi_da_pozzo(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'croce': [list(_p) for _p in self.croce],
            'basi_semi': [list(_p) for _p in self.basi_semi],
            'onnivora': list(self.onnivora),
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.croce = [list(_p) for _p in salvato['croce']]
        self.basi_semi = [list(_p) for _p in salvato['basi_semi']]
        self.onnivora = list(salvato['onnivora'])
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.croce)), tuple(map(tuple, self.basi_semi)), tuple(self.onnivora), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_semi) + len(self.onnivora))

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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=CroceDiLorenaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Croce_di_Lorena_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 280, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.05), max(_sc, 0.75)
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
    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)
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

    # ── croce (griglia) ──
    _croce_x0 = margin_x + int((86 - BB_X) * _sx)
    _croce_y0 = margin_y + int((12 - BB_Y) * _sy)
    _croce_w, _croce_h = int(148 * _sc), int(249 * _sc)
    _croce_nc = 6   # pile per riga
    _croce_dx, _croce_dy = max(_croce_w // _croce_nc, CARD_W + 4), 0
    _croce_dr = max(_croce_h // 3, CARD_H + 4)   # passo tra le righe
    croce_raw = data.get("croce", [])
    _croce_lst = croce_raw if isinstance(croce_raw, list) else []
    for _ci in range(18):
        _col = _croce_lst[_ci] if _ci < len(_croce_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _croce_x0 + (_ci % _croce_nc) * _croce_dx,
            "y":          _croce_y0 + (_ci // _croce_nc) * _croce_dr + _ci * _croce_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_semi (griglia) ──
    _basi_semi_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_semi_y0 = margin_y + int((279 - BB_Y) * _sy)
    _basi_semi_w, _basi_semi_h = int(118 * _sc), int(89 * _sc)
    _basi_semi_dx, _basi_semi_dy = max(_basi_semi_w // 3, CARD_W + 4), 0
    _basi_semi_nc, _basi_semi_dr = 3, 0   # una sola fila
    basi_semi_raw = data.get("basi_semi", [])
    _basi_semi_lst = basi_semi_raw if isinstance(basi_semi_raw, list) else []
    for _ci in range(3):
        _col = _basi_semi_lst[_ci] if _ci < len(_basi_semi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_semi_x0 + (_ci % _basi_semi_nc) * _basi_semi_dx,
            "y":          _basi_semi_y0 + (_ci // _basi_semi_nc) * _basi_semi_dr + _ci * _basi_semi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── onnivora (pila) ──
    _onnivora_x0 = margin_x + int((248 - BB_X) * _sx)
    _onnivora_y0 = margin_y + int((279 - BB_Y) * _sy)
    _onnivora_w, _onnivora_h = int(44 * _sc), int(89 * _sc)
    _onnivora_dx, _onnivora_dy = max(_onnivora_w // 5, CARD_W + 4), 0
    _onnivora_nc, _onnivora_dr = 5, 0   # una sola fila
    onnivora_raw = data.get("onnivora", [])
    _onnivora_lst = onnivora_raw if isinstance(onnivora_raw, list) else []
    _onnivora_top = _onnivora_lst[-1] if _onnivora_lst else None
    nodi.append({
        "carta":      _onnivora_top,
        "x":          _onnivora_x0,
        "y":          _onnivora_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _onnivora_top is None,
        "depth":      len(_onnivora_lst),
        "carte":      len(_onnivora_lst),   # numero di carte (opzione del tavolo)
    })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((248 - BB_X) * _sx)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina testuale non riporta il disegno della croce (fig. 20): le 18 carte sono messe in una griglia di 18 posti, senza la forma a croce.", "«Smazzate tre»: tallone percorso tre volte, cioè due ribaltamenti del pozzo senza rimescolare (n_round = 2), secondo la ripetizione indicata dalla pagina.", "I mazzi sono due da 52 (104 carte): le tre basi per seme prendono 13 carte ciascuna (39) e la base onnivora 65, cioè cinque sequenze Asso-Re (39 + 65 = 104).", "Sulla base onnivora si sale di un valore con qualsiasi seme; dopo il Re si riparte dall'Asso, per costruire le sequenze consecutive.", "Le basi di cuori, quadri e fiori partono dai rispettivi Assi tolti dal mazzo; le carte di quei semi, anche del secondo mazzo, possono andare sulla base per seme oppure sulla onnivora a scelta del giocatore (da cui la strategia con look-ahead).", "Le caselle vuote della croce si riempiono dal tallone e, in alternativa, dal pozzo, con priorità dopo le mosse verso le basi.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 18 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 82 carte coperte.\n- Altre zone: 4 basi con un Asso per seme; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dei 18 posti e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: cuori, quadri e fiori dall'Asso al Re per seme; quella di picche in salita con qualsiasi seme, dopo il Re l'Asso; le carte non tornano indietro.\n- Spostamenti: sui 18 posti non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: la disposizione a croce, che è solo grafica, e il limite di 65 carte sulla base di picche.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 18 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 82 carte coperte.\n- Altre zone: 4 basi con un Asso per seme; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dei 18 posti e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: cuori, quadri e fiori dall'Asso al Re per seme; quella di picche in salita con qualsiasi seme, dopo il Re l'Asso; le carte non tornano indietro.\n- Spostamenti: sui 18 posti non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: la disposizione a croce, che è solo grafica, e il limite di 65 carte sulla base di picche.", "fonte": "testo incollato a mano", "regole_non_esprimibili": ["Il disegno a croce delle 18 carte (fig. 20) e la posizione separata dell'Asso di picche.", "Il limite di 65 carte sulla base onnivora (cinque sequenze complete) non è imposto."], "titolo": "Croce di Lorena", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le caselle vuote della croce si riempiono dal tallone e, in alternativa, dal pozzo, con priorità dopo le mosse verso le basi.", "modifiche": [["-m", "riempi_da_pozzo"]], "frasi": [["Le caselle vuote della croce si riempiono dal tallone e, in alternativa, dal pozzo, con priorità dopo le mosse verso le basi.", "Risposta «No»: le caselle vuote della croce si riempiono solo dal tallone."]]}, {"assunzione": "«Smazzate tre»: tallone percorso tre volte, cioè due ribaltamenti del pozzo senza rimescolare (n_round = 2), secondo la ripetizione indicata dalla pagina.", "modifiche": [["p", "n_round", {"default": 0}]], "frasi": [["«Smazzate tre»: tallone percorso tre volte, cioè due ribaltamenti del pozzo senza rimescolare (n_round = 2), secondo la ripetizione indicata dalla pagina.", "Risposta «No»: un solo passaggio del tallone."]]}], "note": ["I mazzi sono due da 52 (104 carte): le tre basi per seme prendono 13 carte ciascuna (39) e la base onnivora 65, cioè cinque sequenze Asso-Re (39 + 65 = 104).", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 249, "label": "Croce", "nome": "croce", "props": {"n": 18, "n_cols": 6, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 148, "x": 86, "y": 12}, {"h": 89, "label": "Basi per seme (cuori, quadri, fiori)", "nome": "basi_semi", "props": {"n": 3, "tipo_zona": "griglia"}, "tipo": "riga", "w": 118, "x": 12, "y": 279}, {"h": 89, "label": "Base onnivora (Asso di picche)", "nome": "onnivora", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 44, "x": 248, "y": 279}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 248, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "A:c,A:q,A:f", "schema": "scelte", "zona": "basi_semi"}, {"carte": 1, "coperte": "nessuna", "scelte": "A:p", "schema": "scelte", "zona": "onnivora"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "croce"}, {"carte": 82, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 18 posti con una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 82 carte coperte.\n- Altre zone: 4 basi con un Asso per seme; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dei 18 posti e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: cuori, quadri e fiori dall'Asso al Re per seme; quella di picche in salita con qualsiasi seme, dopo il Re l'Asso; le carte non tornano indietro.\n- Spostamenti: sui 18 posti non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: la disposizione a croce, che è solo grafica, e il limite di 65 carte sulla base di picche.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Croce_di_Lorena_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_semi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "croce", "effetto": "nessuno", "nome": "croce_a_basi_semi", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_semi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_a_basi_semi", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "onnivora", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "croce", "effetto": "nessuno", "nome": "croce_a_onnivora", "op": "", "param": "sale,giro"}, {"a": "cima(zona)", "a_zona": "onnivora", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_a_onnivora", "op": "", "param": "sale,giro"}, {"a": "ogni_pila(zona)", "a_zona": "croce", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_da_tallone", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "croce", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "riempi_da_pozzo", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ribaltamenti del pozzo", "max": 5, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Croce", "n": 18, "nome": "croce", "tipo": "griglia"}, {"etichetta": "Basi per seme (cuori, quadri, fiori)", "n": 3, "nome": "basi_semi", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Base onnivora (Asso di picche)", "nome": "onnivora", "sistemate": true, "tipo": "pila"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
