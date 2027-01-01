from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "D_Contradance_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; sulle basi in discesa, dopo l'Asso viene il Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 basi già aperte: gli otto 5 e gli otto 6.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 88 carte coperte.\n"
        "- Altre zone: pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme dal 5 in discesa, 4, 3, 2, Asso, Re; due per seme dal 6 in salita fino alla Donna; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tallone e pozzo sono vuoti: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa possibile.\n"
        "- Risultato: carte rimaste nel tallone e nel pozzo (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto dove andare.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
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
                "nome": "basi_cinque",
                "tipo": "griglia",
                "etichetta": "Basi dei 5 (scendono)",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "basi_sei",
                "tipo": "griglia",
                "etichetta": "Basi dei 6 (salgono)",
                "n": 8,
                "sistemate": True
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
    "id": "analizzatore/D_Contradance_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ContradanceWiz:
    """Logica di una singola partita a D_Contradance_wiz."""

    def __init__(self, semi, valori, carte_pescate=1, rimescola=False, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi_cinque: list = [[] for _ in range(8)]  # 8 pile
        self.basi_sei: list = [[] for _ in range(8)]  # 8 pile
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_cinque: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('5', '', True)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_cinque[_i % len(self.basi_cinque)].append(_c)
        # basi_sei: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('6', '', True)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_sei[_i % len(self.basi_sei)].append(_c)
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
                    "type": "d_contradance_wiz",
                    "data": {
                        "basi_cinque": [list(c) for c in getattr(self, "basi_cinque", [])],
                        "basi_sei": [list(c) for c in getattr(self, "basi_sei", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA scendi_base_cinque   pozzo(pozzo) -> ogni_pila(zona)(basi_cinque)  SE costruzione  PAR scende,stesso_seme,giro,fino:K  EFF nessuno
    # MOSSA sali_base_sei        pozzo(pozzo) -> ogni_pila(zona)(basi_sei)  SE costruzione  PAR sale,stesso_seme,fino:Q  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone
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

    def _mosse_scendi_base_cinque(self, stato) -> list:
        """Mosse legali: scendi_base_cinque - pozzo(pozzo) -> ogni_pila(zona)(basi_cinque) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_cinque))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1 and _a_carta[0] != 'K':
                    mosse.append(('scendi_base_cinque', _i_da, _k, _i_a))
        return mosse

    def _applica_scendi_base_cinque(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_cinque[_i_a].extend(_carte)
        return stato

    def _mosse_sali_base_sei(self, stato) -> list:
        """Mosse legali: sali_base_sei - pozzo(pozzo) -> ogni_pila(zona)(basi_sei) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_sei))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'Q':
                    mosse.append(('sali_base_sei', _i_da, _k, _i_a))
        return mosse

    def _applica_sali_base_sei(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sei[_i_a].extend(_carte)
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
        mosse += self._mosse_scendi_base_cinque(stato)
        mosse += self._mosse_sali_base_sei(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'scendi_base_cinque':
            stato = self._applica_scendi_base_cinque(stato, mossa)
        elif tipo == 'sali_base_sei':
            stato = self._applica_sali_base_sei(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_cinque': [list(_p) for _p in self.basi_cinque],
            'basi_sei': [list(_p) for _p in self.basi_sei],
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.basi_cinque = [list(_p) for _p in salvato['basi_cinque']]
        self.basi_sei = [list(_p) for _p in salvato['basi_sei']]
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.basi_cinque)), tuple(map(tuple, self.basi_sei)), tuple(self.tallone), tuple(self.pozzo),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_cinque) + sum(len(p) for p in self.basi_sei))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pozzo)."""
        return len(self.tallone) + len(self.pozzo)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not (not mosse_totali) and mosse_totali:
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
            if self._risultato() == 0:  # vittoria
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

    engine = GameEngine(game_class=ContradanceWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Contradance_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 345
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.97), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_cinque (griglia) ──
    _basi_cinque_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_cinque_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_cinque_w, _basi_cinque_h = int(296 * _sc), int(106 * _sc)
    _basi_cinque_dx, _basi_cinque_dy = max(_basi_cinque_w // 8, CARD_W + 4), 0
    _basi_cinque_nc, _basi_cinque_dr = 8, 0   # una sola fila
    basi_cinque_raw = data.get("basi_cinque", [])
    _basi_cinque_lst = basi_cinque_raw if isinstance(basi_cinque_raw, list) else []
    for _ci in range(8):
        _col = _basi_cinque_lst[_ci] if _ci < len(_basi_cinque_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_cinque_x0 + (_ci % _basi_cinque_nc) * _basi_cinque_dx,
            "y":          _basi_cinque_y0 + (_ci // _basi_cinque_nc) * _basi_cinque_dr + _ci * _basi_cinque_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_sei (griglia) ──
    _basi_sei_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_sei_y0 = margin_y + int((133 - BB_Y) * _sy)
    _basi_sei_w, _basi_sei_h = int(296 * _sc), int(106 * _sc)
    _basi_sei_dx, _basi_sei_dy = max(_basi_sei_w // 8, CARD_W + 4), 0
    _basi_sei_nc, _basi_sei_dr = 8, 0   # una sola fila
    basi_sei_raw = data.get("basi_sei", [])
    _basi_sei_lst = basi_sei_raw if isinstance(basi_sei_raw, list) else []
    for _ci in range(8):
        _col = _basi_sei_lst[_ci] if _ci < len(_basi_sei_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_sei_x0 + (_ci % _basi_sei_nc) * _basi_sei_dx,
            "y":          _basi_sei_y0 + (_ci // _basi_sei_nc) * _basi_sei_dr + _ci * _basi_sei_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((100 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((268 - BB_Y) * _sy)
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
    _pozzo_x0 = margin_x + int((174 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((268 - BB_Y) * _sy)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Un solo ridistribuzione del pozzo: la pagina dice che è la regola prevalente.", "La carta girata passa sempre dal pozzo e da lì va sulle basi: equivale a giocarla direttamente dal tallone.", "Le carte sulle basi non si spostano più: la pagina non prevede mosse tra le basi.", "Gioco senza scelte: ogni valore va solo sulle basi dei 5 o solo su quelle dei 6, e le due basi uguali dello stesso seme sono intercambiabili.", "Approssimazione: i 5 e i 6 non sono disposti all'inizio, ma aprono una base vuota quando compaiono in cima al pozzo."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; sulle basi in discesa, dopo l'Asso viene il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 16 basi già aperte: gli otto 5 e gli otto 6.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dal 5 in discesa, 4, 3, 2, Asso, Re; due per seme dal 6 in salita fino alla Donna; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tallone e pozzo sono vuoti: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte rimaste nel tallone e nel pozzo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto dove andare.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; sulle basi in discesa, dopo l'Asso viene il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 16 basi già aperte: gli otto 5 e gli otto 6.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dal 5 in discesa, 4, 3, 2, Asso, Re; due per seme dal 6 in salita fino alla Donna; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tallone e pozzo sono vuoti: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte rimaste nel tallone e nel pozzo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto dove andare.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Contradance_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Contradance (Cotillion)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Un solo ridistribuzione del pozzo: la pagina dice che è la regola prevalente.", "modifiche": [["m", "pesca", {"effetto": "nessuno"}]], "frasi": [["Un solo ridistribuzione del pozzo: la pagina dice che è la regola prevalente.", "Risposta «No»: il pozzo non si ridistribuisce."]]}], "note": ["Gioco senza scelte: ogni valore va solo sulle basi dei 5 o solo su quelle dei 6, e le due basi uguali dello stesso seme sono intercambiabili.", "La carta girata passa sempre dal pozzo e da lì va sulle basi: equivale a giocarla direttamente dal tallone.", "Le carte sulle basi non si spostano più: la pagina non prevede mosse tra le basi."]}, "builder_originale": {"codice": "def build_d_contradance_wiz(zona, width, height):\n    \"\"\"Builder layout per D_Contradance_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 345\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.97), max(_sc, 0.0)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── basi_cinque (griglia) ──\n    _basi_cinque_x0 = margin_x + int((12 - BB_X) * _sx)\n    _basi_cinque_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_cinque_w, _basi_cinque_h = int(296 * _sc), int(106 * _sc)\n    _basi_cinque_dx, _basi_cinque_dy = max(_basi_cinque_w // 8, CARD_W + 4), 0\n    _basi_cinque_nc, _basi_cinque_dr = 8, 0   # una sola fila\n    basi_cinque_raw = data.get(\"basi_cinque\", [])\n    _basi_cinque_lst = basi_cinque_raw if isinstance(basi_cinque_raw, list) else []\n    for _ci in range(8):\n        _col = _basi_cinque_lst[_ci] if _ci < len(_basi_cinque_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _basi_cinque_x0 + (_ci % _basi_cinque_nc) * _basi_cinque_dx,\n            \"y\":          _basi_cinque_y0 + (_ci // _basi_cinque_nc) * _basi_cinque_dr + _ci * _basi_cinque_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── basi_sei (griglia) ──\n    _basi_sei_x0 = margin_x + int((12 - BB_X) * _sx)\n    _basi_sei_y0 = margin_y + int((133 - BB_Y) * _sy)\n    _basi_sei_w, _basi_sei_h = int(296 * _sc), int(106 * _sc)\n    _basi_sei_dx, _basi_sei_dy = max(_basi_sei_w // 8, CARD_W + 4), 0\n    _basi_sei_nc, _basi_sei_dr = 8, 0   # una sola fila\n    basi_sei_raw = data.get(\"basi_sei\", [])\n    _basi_sei_lst = basi_sei_raw if isinstance(basi_sei_raw, list) else []\n    for _ci in range(8):\n        _col = _basi_sei_lst[_ci] if _ci < len(_basi_sei_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _basi_sei_x0 + (_ci % _basi_sei_nc) * _basi_sei_dx,\n            \"y\":          _basi_sei_y0 + (_ci // _basi_sei_nc) * _basi_sei_dr + _ci * _basi_sei_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((100 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((268 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(89 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((174 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((268 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(89 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_d_contradance_wiz"}, "designer": [{"h": 106, "label": "Basi dei 5 (scendono)", "nome": "basi_cinque", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 12}, {"h": 106, "label": "Basi dei 6 (salgono)", "nome": "basi_sei", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 133}, {"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 100, "y": 268}, {"h": 89, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 174, "y": 268}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "5", "schema": "scelte", "zona": "basi_cinque"}, {"carte": 1, "coperte": "nessuna", "scelte": "6", "schema": "scelte", "zona": "basi_sei"}, {"carte": 88, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; sulle basi in discesa, dopo l'Asso viene il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 16 basi già aperte: gli otto 5 e gli otto 6.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dal 5 in discesa, 4, 3, 2, Asso, Re; due per seme dal 6 in salita fino alla Donna; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tallone e pozzo sono vuoti: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte rimaste nel tallone e nel pozzo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto dove andare.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "D_Contradance_wiz", "risultato": "carte_in(tallone,pozzo)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_cinque", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "scendi_base_cinque", "op": "", "param": "scende,stesso_seme,giro,fino:K"}, {"a": "ogni_pila(zona)", "a_zona": "basi_sei", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "sali_base_sei", "op": "", "param": "sale,stesso_seme,fino:Q"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi dei 5 (scendono)", "n": 8, "nome": "basi_cinque", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi dei 6 (salgono)", "n": 8, "nome": "basi_sei", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}]}
