from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Aldebaran_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: non conta, conta solo che i valori siano uguali.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: due cerchi da 8 posti, uno interno e uno esterno, con una carta per posto (16 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 36 carte coperte.\n"
        "- Altre zone: il posto della carta pescata e gli scarti, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta pescata e tutte quelle dei due cerchi.\n"
        "- Eliminazioni: la carta pescata con una carta dei cerchi dello stesso valore.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: solo per riempire i posti vuoti.\n"
        "- Gruppi di carte: no, una carta alla volta.\n"
        "- Posti vuoti: quelli interni si riempiono subito con una carta del cerchio esterno; quelli esterni con la carta pescata che non trova una compagna.\n"
        "- Uso del tallone: si girano tante carte quante ne indica «Carte per pescata», solo quando la precedente è stata sistemata.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: due carte uguali già sul tavolo si eliminano fra loro solo a tallone finito.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: la carta pescata non ha una compagna e non c'è un posto vuoto.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: se le carte adatte sono più di una si prende la prima, cominciando dal cerchio interno; un posto interno si riempie con una carta esterna qualsiasi, non per forza quella dello stesso raggio.\n"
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
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Carta pescata"
            },
            {
                "nome": "scarti",
                "tipo": "scarti",
                "etichetta": "Scarti"
            },
            {
                "nome": "interno",
                "tipo": "circolare",
                "etichetta": "Cerchio interno (a stella)",
                "n": 8,
                "disposizione": "cerchio"
            },
            {
                "nome": "esterno",
                "tipo": "circolare",
                "etichetta": "Cerchio esterno (sui raggi)",
                "n": 8,
                "disposizione": "cerchio"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Aldebaran_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class AldebaranWiz:
    """Logica di una singola partita a D_Aldebaran_wiz."""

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
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        self.interno: list = [[] for _ in range(8)]  # 8 pile
        self.esterno: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # interno: per_pila (1)
        for _i in range(len(self.interno)):
            self.interno[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # esterno: per_pila (1)
        for _i in range(len(self.esterno)):
            self.esterno[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "d_aldebaran_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                        "interno": [list(c) for c in getattr(self, "interno", [])],
                        "esterno": [list(c) for c in getattr(self, "esterno", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_interno       ogni_pila(zona)(esterno) -> ogni_pila(zona)(interno)  SE zona_vuota e sempre  EFF obbligatoria
    # MOSSA elimina_interno      ogni_pila(zona)(interno) -> cima(zona)(pozzo)  SE stesso_valore e sempre  EFF elimina_coppia
    # MOSSA elimina_esterno      ogni_pila(zona)(esterno) -> cima(zona)(pozzo)  SE stesso_valore e sempre  EFF elimina_coppia
    # MOSSA riempi_esterno       cima(zona)(pozzo) -> ogni_pila(zona)(esterno)  SE zona_vuota e sempre  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre e sempre  PAR 1  EFF nessuno
    # MOSSA coppie_finali        coppia(zona)(interno,esterno) -> fuori_gioco()  SE stesso_valore e sempre  EFF nessuno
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

    def _mosse_riempi_interno(self, stato) -> list:
        """Mosse legali: riempi_interno - ogni_pila(zona)(esterno) -> ogni_pila(zona)(interno) se zona_vuota e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.esterno) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.interno))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (True):
                    mosse.append(('riempi_interno', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_interno(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.esterno[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.interno[_i_a].extend(_carte)
        return stato

    def _mosse_elimina_interno(self, stato) -> list:
        """Mosse legali: elimina_interno - ogni_pila(zona)(interno) -> cima(zona)(pozzo) se stesso_valore e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.interno) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pozzo)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[0] == _a_carta[0]) and (True):
                    mosse.append(('elimina_interno', _i_da, _k, _i_a))
        return mosse

    def _applica_elimina_interno(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.interno[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.pozzo
        _carte.append(_pila_a.pop())   # esce anche la carta su cui va
        self.scarti.extend(_carte)
        return stato

    def _mosse_elimina_esterno(self, stato) -> list:
        """Mosse legali: elimina_esterno - ogni_pila(zona)(esterno) -> cima(zona)(pozzo) se stesso_valore e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.esterno) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pozzo)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[0] == _a_carta[0]) and (True):
                    mosse.append(('elimina_esterno', _i_da, _k, _i_a))
        return mosse

    def _applica_elimina_esterno(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.esterno[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.pozzo
        _carte.append(_pila_a.pop())   # esce anche la carta su cui va
        self.scarti.extend(_carte)
        return stato

    def _mosse_riempi_esterno(self, stato) -> list:
        """Mosse legali: riempi_esterno - cima(zona)(pozzo) -> ogni_pila(zona)(esterno) se zona_vuota e sempre"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.esterno))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (True):
                    mosse.append(('riempi_esterno', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_esterno(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.esterno[_i_a].extend(_carte)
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

    def _ammesse_pesca(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.pozzo)):
            return []
        return mosse

    def _mosse_coppie_finali(self, stato) -> list:
        """Mosse legali: coppie_finali - coppia(interno, esterno) fuori dal gioco se stesso_valore e sempre"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.interno):
            if _p:
                _libere.append((('interno', _i, -1), _p[-1]))
        for _i, _p in enumerate(self.esterno):
            if _p:
                _libere.append((('esterno', _i, -1), _p[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][0], []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if (len({_c[0] for _c in _g}) == 1) and (True):
                        mosse.append(('coppie_finali', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppie_finali(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.scarti.append(_pila.pop(_pos))
        return stato

    def _ammesse_coppie_finali(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi_interno(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_elimina_interno(stato)
        mosse += self._mosse_elimina_esterno(stato)
        mosse += self._mosse_riempi_esterno(stato)
        mosse += self._ammesse_pesca(self._mosse_pesca(stato))
        mosse += self._ammesse_coppie_finali(self._mosse_coppie_finali(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_interno':
            stato = self._applica_riempi_interno(stato, mossa)
        elif tipo == 'elimina_interno':
            stato = self._applica_elimina_interno(stato, mossa)
        elif tipo == 'elimina_esterno':
            stato = self._applica_elimina_esterno(stato, mossa)
        elif tipo == 'riempi_esterno':
            stato = self._applica_riempi_esterno(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        elif tipo == 'coppie_finali':
            stato = self._applica_coppie_finali(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'scarti': list(self.scarti),
            'interno': [list(_p) for _p in self.interno],
            'esterno': [list(_p) for _p in self.esterno],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.scarti = list(salvato['scarti'])
        self.interno = [list(_p) for _p in salvato['interno']]
        self.esterno = [list(_p) for _p in salvato['esterno']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(self.scarti), tuple(map(tuple, self.interno)), tuple(map(tuple, self.esterno)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti))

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
            if self._carte_rimaste() <= 0:  # vittoria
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
    engine = GameEngine(game_class=AldebaranWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Aldebaran_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 308, 299
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.95), max(_sc, 0.41)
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
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((64 - BB_Y) * _sy)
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

    # ── scarti (scarti) ──
    _scarti_x0 = margin_x + int((12 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((240 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(71 * _sc)
    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0
    _scarti_nc, _scarti_dr = 5, 0   # una sola fila
    scarti_raw = data.get("scarti", [])
    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []
    _scarti_top = _scarti_lst[-1] if _scarti_lst else None
    nodi.append({
        "carta":      _scarti_top,
        "x":          _scarti_x0,
        "y":          _scarti_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scarti_top is None,
        "depth":      len(_scarti_lst),
        "carte":      len(_scarti_lst),   # numero di carte (opzione del tavolo)
    })

    # ── interno (circolare) ──
    _interno_x0 = margin_x + int((88 - BB_X) * _sx)
    _interno_y0 = margin_y + int((56 - BB_Y) * _sy)
    _interno_w, _interno_h = int(176 * _sc), int(200 * _sc)
    _interno_dx, _interno_dy = max(_interno_w // 8, CARD_W + 4), 0
    _interno_nc, _interno_dr = 8, 0   # una sola fila
    interno_raw = data.get("interno", [])
    import math as _math
    _interno_lst  = interno_raw if isinstance(interno_raw, list) else []
    _cx_interno   = _interno_x0 + _interno_w // 2
    _cy_interno   = _interno_y0 + _interno_h // 2
    _raggio_interno = max(min(_interno_w, _interno_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(8):
        _ang  = 2 * _math.pi * _ci / 8 - _math.pi / 2
        _pila = _interno_lst[_ci] if _ci < len(_interno_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_interno + _raggio_interno * _math.cos(_ang)) - 24,
            "y":        int(_cy_interno + _raggio_interno * _math.sin(_ang)) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    # ── esterno (circolare) ──
    _esterno_x0 = margin_x + int((32 - BB_X) * _sx)
    _esterno_y0 = margin_y + int((16 - BB_Y) * _sy)
    _esterno_w, _esterno_h = int(288 * _sc), int(280 * _sc)
    _esterno_dx, _esterno_dy = max(_esterno_w // 8, CARD_W + 4), 0
    _esterno_nc, _esterno_dr = 8, 0   # una sola fila
    esterno_raw = data.get("esterno", [])
    import math as _math
    _esterno_lst  = esterno_raw if isinstance(esterno_raw, list) else []
    _cx_esterno   = _esterno_x0 + _esterno_w // 2
    _cy_esterno   = _esterno_y0 + _esterno_h // 2
    _raggio_esterno = max(min(_esterno_w, _esterno_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(8):
        _ang  = 2 * _math.pi * _ci / 8 - _math.pi / 2
        _pila = _esterno_lst[_ci] if _ci < len(_esterno_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_esterno + _raggio_esterno * _math.cos(_ang)) - 24,
            "y":        int(_cy_esterno + _raggio_esterno * _math.sin(_ang)) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina non dice dove va la carta pescata che non ha compagna mentre c'è un posto vuoto nel cerchio esterno: si assume che vi vada, e che prima si controlli la corrispondenza con le carte dello schieramento (regola classica).", "Il pozzo funge da posto d'appoggio per la carta appena presa dal tallone: si pesca solo a pozzo vuoto, quindi una carta alla volta.", "Quando c'è un posto vuoto nel cerchio interno, lo si riempie prima di ogni altra mossa, dal cerchio esterno.", "Il riempimento del cerchio interno dal cerchio esterno non rispetta il raggio: va in un posto interno vuoto una carta esterna qualsiasi. Il formato non sa dire la corrispondenza fra raggi, e le coppie eliminabili dipendono solo dai valori.", "Se lo schieramento iniziale contiene due carte dello stesso valore, la pagina non dice quale usare con la carta pescata; si usa la prima mossa legale, per questo il gioco è D_.", "Il divieto di eliminare due carte dello stesso valore dentro lo schieramento è rispettato non prevedendo coppie fra carte del tavolo finché il tallone non è esaurito.", "A tallone e pozzo vuoti, le carte rimaste si eliminano a coppie dello stesso valore; la pagina dice che sono tutte eliminabili.", "Sconfitta: nessuna mossa possibile (nessun posto vuoto e carta pescata senza compagna), come dice la pagina."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: non conta, conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: due cerchi da 8 posti, uno interno e uno esterno, con una carta per posto (16 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: il posto della carta pescata e gli scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta pescata e tutte quelle dei due cerchi.\n- Eliminazioni: la carta pescata con una carta dei cerchi dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: solo per riempire i posti vuoti.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: quelli interni si riempiono subito con una carta del cerchio esterno; quelli esterni con la carta pescata che non trova una compagna.\n- Uso del tallone: si girano tante carte quante ne indica «Carte per pescata», solo quando la precedente è stata sistemata.\n- Giri del tallone: uno solo.\n- Regole particolari: due carte uguali già sul tavolo si eliminano fra loro solo a tallone finito.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: la carta pescata non ha una compagna e non c'è un posto vuoto.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: se le carte adatte sono più di una si prende la prima, cominciando dal cerchio interno; un posto interno si riempie con una carta esterna qualsiasi, non per forza quella dello stesso raggio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: non conta, conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: due cerchi da 8 posti, uno interno e uno esterno, con una carta per posto (16 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: il posto della carta pescata e gli scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta pescata e tutte quelle dei due cerchi.\n- Eliminazioni: la carta pescata con una carta dei cerchi dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: solo per riempire i posti vuoti.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: quelli interni si riempiono subito con una carta del cerchio esterno; quelli esterni con la carta pescata che non trova una compagna.\n- Uso del tallone: si girano tante carte quante ne indica «Carte per pescata», solo quando la precedente è stata sistemata.\n- Giri del tallone: uno solo.\n- Regole particolari: due carte uguali già sul tavolo si eliminano fra loro solo a tallone finito.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: la carta pescata non ha una compagna e non c'è un posto vuoto.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: se le carte adatte sono più di una si prende la prima, cominciando dal cerchio interno; un posto interno si riempie con una carta esterna qualsiasi, non per forza quella dello stesso raggio.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Aldebaran", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il pozzo funge da posto d'appoggio per la carta appena presa dal tallone: si pesca solo a pozzo vuoto, quindi una carta alla volta.", "modifiche": [["-v", "pesca", "vuote"]], "frasi": [["Il pozzo funge da posto d'appoggio per la carta appena presa dal tallone: si pesca solo a pozzo vuoto, quindi una carta alla volta.", "Risposta «No»: si può pescare anche col pozzo occupato."]]}, {"assunzione": "Quando c'è un posto vuoto nel cerchio interno, lo si riempie prima di ogni altra mossa, dal cerchio esterno.", "modifiche": [["q", "riempi_interno", "scelta"]], "frasi": [["Quando c'è un posto vuoto nel cerchio interno, lo si riempie prima di ogni altra mossa, dal cerchio esterno.", "Risposta «No»: riempire il cerchio interno è facoltativo."]]}, {"assunzione": "Il divieto di eliminare due carte dello stesso valore dentro lo schieramento è rispettato non prevedendo coppie fra carte del tavolo finché il tallone non è esaurito.", "modifiche": [["-v", "coppie_finali", "vuote"]], "frasi": [["Il divieto di eliminare due carte dello stesso valore dentro lo schieramento è rispettato non prevedendo coppie fra carte del tavolo finché il tallone non è esaurito.", "Risposta «No»: le coppie dentro lo schieramento si eliminano sempre."]]}], "note": ["A tallone e pozzo vuoti, le carte rimaste si eliminano a coppie dello stesso valore; la pagina dice che sono tutte eliminabili.", "Sconfitta: nessuna mossa possibile (nessun posto vuoto e carta pescata senza compagna), come dice la pagina.", "Se lo schieramento iniziale contiene due carte dello stesso valore, la pagina non dice quale usare con la carta pescata; si usa la prima mossa legale, per questo il gioco è D_."]}, "builder_originale": {"codice": "def build_d_aldebaran_wiz(zona, width, height):\n    \"\"\"Builder layout per D_Aldebaran_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 327\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.3), max(_sc, 0.92)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((35 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── scarti (scarti) ──\n    _scarti_x0 = margin_x + int((278 - BB_X) * _sx)\n    _scarti_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _scarti_w, _scarti_h = int(40 * _sc), int(71 * _sc)\n    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0\n    _scarti_nc, _scarti_dr = 5, 0   # una sola fila\n    scarti_raw = data.get(\"scarti\", [])\n    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []\n    _scarti_top = _scarti_lst[-1] if _scarti_lst else None\n    nodi.append({\n        \"carta\":      _scarti_top,\n        \"x\":          _scarti_x0,\n        \"y\":          _scarti_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _scarti_top is None,\n        \"depth\":      len(_scarti_lst),\n        \"carte\":      len(_scarti_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── interno (circolare) ──\n    _interno_x0 = margin_x + int((94 - BB_X) * _sx)\n    _interno_y0 = margin_y + int((149 - BB_Y) * _sy)\n    _interno_w, _interno_h = int(130 * _sc), int(129 * _sc)\n    _interno_dx, _interno_dy = max(_interno_w // 8, CARD_W + 4), 0\n    _interno_nc, _interno_dr = 8, 0   # una sola fila\n    interno_raw = data.get(\"interno\", [])\n    import math as _math\n    _interno_lst  = interno_raw if isinstance(interno_raw, list) else []\n    _cx_interno   = _interno_x0 + _interno_w // 2\n    _cy_interno   = _interno_y0 + _interno_h // 2\n    _raggio_interno = max(min(_interno_w, _interno_h) // 2 - CARD_H // 2, CARD_H)\n    for _ci in range(8):\n        _ang  = 2 * _math.pi * _ci / 8 - _math.pi / 2\n        _pila = _interno_lst[_ci] if _ci < len(_interno_lst) else None\n        # pila (lista di carte, se ne vede la cima) o carta sola\n        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila\n        nodi.append({\n            \"carta\":    _carta,\n            \"x\":        int(_cx_interno + _raggio_interno * _math.cos(_ang)) - 24,\n            \"y\":        int(_cy_interno + _raggio_interno * _math.sin(_ang)) - 32,\n            \"visibile\": True,\n            \"vuoto\":    _carta is None,\n            \"depth\":    len(_pila) if isinstance(_pila, list) else 0,\n            \"carte\":    len(_pila) if isinstance(_pila, list) else 0,\n        })\n\n    # ── esterno (circolare) ──\n    _esterno_x0 = margin_x + int((34 - BB_X) * _sx)\n    _esterno_y0 = margin_y + int((90 - BB_Y) * _sy)\n    _esterno_w, _esterno_h = int(250 * _sc), int(249 * _sc)\n    _esterno_dx, _esterno_dy = max(_esterno_w // 8, CARD_W + 4), 0\n    _esterno_nc, _esterno_dr = 8, 0   # una sola fila\n    esterno_raw = data.get(\"esterno\", [])\n    import math as _math\n    _esterno_lst  = esterno_raw if isinstance(esterno_raw, list) else []\n    _cx_esterno   = _esterno_x0 + _esterno_w // 2\n    _cy_esterno   = _esterno_y0 + _esterno_h // 2\n    _raggio_esterno = max(min(_esterno_w, _esterno_h) // 2 - CARD_H // 2, CARD_H)\n    for _ci in range(8):\n        _ang  = 2 * _math.pi * _ci / 8 - _math.pi / 2\n        _pila = _esterno_lst[_ci] if _ci < len(_esterno_lst) else None\n        # pila (lista di carte, se ne vede la cima) o carta sola\n        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila\n        nodi.append({\n            \"carta\":    _carta,\n            \"x\":        int(_cx_esterno + _raggio_esterno * _math.cos(_ang)) - 24,\n            \"y\":        int(_cy_esterno + _raggio_esterno * _math.sin(_ang)) - 32,\n            \"visibile\": True,\n            \"vuoto\":    _carta is None,\n            \"depth\":    len(_pila) if isinstance(_pila, list) else 0,\n            \"carte\":    len(_pila) if isinstance(_pila, list) else 0,\n        })\n\n    return nodi", "nome": "build_d_aldebaran_wiz"}, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Carta pescata", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 64}, {"h": 71, "label": "Scarti", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 12, "y": 240}, {"h": 200, "label": "Cerchio interno (a stella)", "nome": "interno", "props": {"disposizione": "cerchio", "n": 8, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 176, "x": 88, "y": 56}, {"h": 280, "label": "Cerchio esterno (sui raggi)", "nome": "esterno", "props": {"disposizione": "cerchio", "n": 8, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 288, "x": 32, "y": 16}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "interno"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "esterno"}, {"carte": 36, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: non conta, conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: due cerchi da 8 posti, uno interno e uno esterno, con una carta per posto (16 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: il posto della carta pescata e gli scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta pescata e tutte quelle dei due cerchi.\n- Eliminazioni: la carta pescata con una carta dei cerchi dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: solo per riempire i posti vuoti.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: quelli interni si riempiono subito con una carta del cerchio esterno; quelli esterni con la carta pescata che non trova una compagna.\n- Uso del tallone: si girano tante carte quante ne indica «Carte per pescata», solo quando la precedente è stata sistemata.\n- Giri del tallone: uno solo.\n- Regole particolari: due carte uguali già sul tavolo si eliminano fra loro solo a tallone finito.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: la carta pescata non ha una compagna e non c'è un posto vuoto.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: se le carte adatte sono più di una si prende la prima, cominciando dal cerchio interno; un posto interno si riempie con una carta esterna qualsiasi, non per forza quella dello stesso raggio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Aldebaran_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "interno", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "esterno", "effetto": "obbligatoria", "nome": "riempi_interno", "op": "e", "param": ""}, {"a": "cima(zona)", "a_zona": "pozzo", "condizione": "stesso_valore", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "interno", "effetto": "elimina_coppia", "nome": "elimina_interno", "op": "e", "param": ""}, {"a": "cima(zona)", "a_zona": "pozzo", "condizione": "stesso_valore", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "esterno", "effetto": "elimina_coppia", "nome": "elimina_esterno", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "esterno", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "riempi_esterno", "op": "e", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "e", "param": "1 | vuote:pozzo"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "stesso_valore", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "interno,esterno", "effetto": "nessuno", "nome": "coppie_finali", "op": "e", "param": "| vuote:tallone+pozzo"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta pescata", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Scarti", "nome": "scarti", "tipo": "scarti"}, {"disposizione": "cerchio", "etichetta": "Cerchio interno (a stella)", "n": 8, "nome": "interno", "tipo": "circolare"}, {"disposizione": "cerchio", "etichetta": "Cerchio esterno (sui raggi)", "n": 8, "nome": "esterno", "tipo": "circolare"}]}
