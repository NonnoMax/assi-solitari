from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Orologio_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che i valori siano uguali.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (2); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 posti in cerchio, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 40 carte coperte.\n"
        "- Altre zone: carte pescate e scarti del giro, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: le due carte pescate.\n"
        "- Eliminazioni: una carta dell'orologio dello stesso valore di una carta pescata.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: si pescano due carte: se almeno una elimina una carta dell'orologio escono tutte e due dal gioco, altrimenti vanno negli scarti.\n"
        "- Giri del tallone: senza limite: finito il tallone gli scarti tornano tallone nello stesso ordine.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 12 carte dell'orologio sono tutte eliminate.\n"
        "- Sconfitta: un giro intero del tallone non elimina niente.\n"
        "- Risultato: carte rimaste nell'orologio (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: si elimina la prima carta uguale dell'orologio.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 2},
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
                "nome": "orologio",
                "tipo": "circolare",
                "etichetta": "Orologio",
                "n": 12
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Pescate"
            },
            {
                "nome": "scarti",
                "tipo": "pila",
                "etichetta": "Scarti del giro"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Orologio_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class OrologioWiz:
    """Logica di una singola partita a D_Orologio_wiz."""

    def __init__(self, semi, valori, carte_pescate=2, rimescola=False, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.orologio: list = [[] for _ in range(12)]  # 12 pile
        self.tallone: list = []  # pila singola
        self.pescata: list = []  # pila singola
        self.scarti: list = []  # pila singola
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        self._ultima_pescata = ()  # carte dell'ultima pescata
        self._uscite: list = []  # carte uscite dal gioco (eliminate)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # orologio: per_pila (1)
        for _i in range(len(self.orologio)):
            self.orologio[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "d_orologio_wiz",
                    "data": {
                        "orologio": [list(c) for c in getattr(self, "orologio", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "pescata": list(getattr(self, "pescata", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA elimina              ogni_carta(zona)(pescata) -> ogni_pila(zona)(orologio)  SE stesso_valore  EFF elimina_coppia
    # MOSSA nessuna_eliminata    tutta(zona)(pescata) -> cima(zona)(scarti)  SE pescata_intera  EFF automatica
    # MOSSA fuori                tutta(zona)(pescata) -> fuori_gioco()  SE sempre  EFF automatica
    # MOSSA pesca                tallone(tallone) -> pozzo(pescata)  SE zona_vuota  PAR 2  EFF nessuno
    # MOSSA ricicla              tutta(zona)(scarti) -> cima(zona)(tallone)  SE zona_vuota  EFF capovolgi
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(orologio)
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

    def _mosse_elimina(self, stato) -> list:
        """Mosse legali: elimina - ogni_carta(zona)(pescata) -> ogni_pila(zona)(orologio)"""
        mosse = []
        _sorgenti = [(None, self.pescata, _j) for _j in range(len(self.pescata))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.orologio))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[0] == _a_carta[0]:
                    mosse.append(('elimina', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_elimina(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = [_pila_da.pop(_j)]
        _carte.append(self.orologio[_i_a].pop())   # esce anche la carta su cui va
        self._uscite.extend(_carte)
        return stato

    def _mosse_nessuna_eliminata(self, stato) -> list:
        """Mosse legali: nessuna_eliminata - tutte le carte di pescata -> cima(zona)(scarti)"""
        _carte = list(self.pescata)
        if not _carte:
            return []
        _pila_da = self.pescata
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.scarti)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if bool(self._ultima_pescata) and tuple(_pila_da) == self._ultima_pescata:
                mosse.append(('nessuna_eliminata', None, len(_carte), _i_a))
        return mosse

    def _applica_nessuna_eliminata(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        _carte += self.pescata
        self.pescata.clear()
        self.scarti.extend(_carte)
        return stato

    def _mosse_fuori(self, stato) -> list:
        """Mosse legali: fuori - tutte le carte di pescata -> fuori_gioco()"""
        _carte = list(self.pescata)
        if not _carte:
            return []
        _pila_da = self.pescata
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self._uscite)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = None
            if True:
                mosse.append(('fuori', None, len(_carte), _i_a))
        return mosse

    def _applica_fuori(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        _carte += self.pescata
        self.pescata.clear()
        self._uscite.extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pescata; ribalta pescata quando tallone è vuoto."""
        if self.tallone and not self.pescata:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pescata.append(self.tallone.pop())
            self._ultima_pescata = tuple(self.pescata[-mossa[2]:])
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pescata[::-1]
            self.pescata.clear()
            self._giri_pesca += 1
        return stato

    def _mosse_ricicla(self, stato) -> list:
        """Mosse legali: ricicla - tutte le carte di scarti -> cima(zona)(tallone)"""
        _carte = list(self.scarti)
        if not _carte:
            return []
        _pila_da = self.scarti
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if _a_carta is None:
                mosse.append(('ricicla', None, len(_carte), _i_a))
        return mosse

    def _applica_ricicla(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        _carte += self.scarti
        self.scarti.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        if self.RIMESCOLA:  # «Con rimescolamento»
            self._rng.shuffle(_carte)  # il nuovo tallone si rimescola
        self.tallone.extend(_carte)
        return stato

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return (self.RIMESCOLA and mossa[0] in ('ricicla',))

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_elimina(stato)
        mosse += self._mosse_nessuna_eliminata(stato)
        mosse += self._mosse_fuori(stato)
        mosse += self._mosse_pesca(stato)
        mosse += self._mosse_ricicla(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'elimina':
            stato = self._applica_elimina(stato, mossa)
        elif tipo == 'nessuna_eliminata':
            stato = self._applica_nessuna_eliminata(stato, mossa)
        elif tipo == 'fuori':
            stato = self._applica_fuori(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        elif tipo == 'ricicla':
            stato = self._applica_ricicla(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'orologio': [list(_p) for _p in self.orologio],
            'tallone': list(self.tallone),
            'pescata': list(self.pescata),
            'scarti': list(self.scarti),
            '_uscite': list(self._uscite),
            '_ultima_pescata': self._ultima_pescata,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.orologio = [list(_p) for _p in salvato['orologio']]
        self.tallone = list(salvato['tallone'])
        self.pescata = list(salvato['pescata'])
        self.scarti = list(salvato['scarti'])
        self._uscite = list(salvato['_uscite'])
        self._ultima_pescata = salvato['_ultima_pescata']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.orologio)), tuple(self.tallone), tuple(self.pescata), tuple(self.scarti), tuple(self._uscite), self._ultima_pescata,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self._uscite))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(orologio)."""
        return sum(len(_p) for _p in self.orologio)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (not any(self.orologio)) and not (not mosse_totali) and mosse_totali:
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
            if not any(self.orologio):  # vittoria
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
    engine = GameEngine(game_class=OrologioWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Orologio_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 247, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.58)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── orologio (circolare) ──
    _orologio_x0 = margin_x + int((12 - BB_X) * _sx)
    _orologio_y0 = margin_y + int((12 - BB_Y) * _sy)
    _orologio_w, _orologio_h = int(177 * _sc), int(356 * _sc)
    _orologio_dx, _orologio_dy = max(_orologio_w // 12, CARD_W + 4), 0
    _orologio_nc, _orologio_dr = 12, 0   # una sola fila
    orologio_raw = data.get("orologio", [])
    import math as _math
    _orologio_lst  = orologio_raw if isinstance(orologio_raw, list) else []
    _cx_orologio   = _orologio_x0 + _orologio_w // 2
    _cy_orologio   = _orologio_y0 + _orologio_h // 2
    _raggio_orologio = max(min(_orologio_w, _orologio_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(12):
        _ang  = 2 * _math.pi * _ci / 12 - _math.pi / 2
        _pila = _orologio_lst[_ci] if _ci < len(_orologio_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_orologio + _raggio_orologio * _math.cos(_ang)) - 24,
            "y":        int(_cy_orologio + _raggio_orologio * _math.sin(_ang)) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((219 - BB_X) * _sx)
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

    # ── pescata (pila) ──
    _pescata_x0 = margin_x + int((219 - BB_X) * _sx)
    _pescata_y0 = margin_y + int((136 - BB_Y) * _sy)
    _pescata_w, _pescata_h = int(40 * _sc), int(89 * _sc)
    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0
    _pescata_nc, _pescata_dr = 5, 0   # una sola fila
    pescata_raw = data.get("pescata", [])
    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []
    _pescata_top = _pescata_lst[-1] if _pescata_lst else None
    nodi.append({
        "carta":      _pescata_top,
        "x":          _pescata_x0,
        "y":          _pescata_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pescata_top is None,
        "depth":      len(_pescata_lst),
        "carte":      len(_pescata_lst),   # numero di carte (opzione del tavolo)
    })

    # ── scarti (pila) ──
    _scarti_x0 = margin_x + int((219 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((261 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(89 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Fine per un giro senza eliminazioni: il gioco generato si ferma quando nessuna mossa porta a una posizione nuova; un giro senza eliminazioni riporta tallone e orologio come al giro prima, quindi finisce nello stesso punto dell'originale.", "Le carte pescate escono dal gioco se almeno una delle due ha eliminato una carta (anche quella che non ha eliminato nulla), come nell'originale.", "Mosse obbligate: le carte pescate che non si eliminano vanno da sole negli scarti o fuori dal gioco (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (2); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 12 posti in cerchio, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: carte pescate e scarti del giro, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: le due carte pescate.\n- Eliminazioni: una carta dell'orologio dello stesso valore di una carta pescata.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si pescano due carte: se almeno una elimina una carta dell'orologio escono tutte e due dal gioco, altrimenti vanno negli scarti.\n- Giri del tallone: senza limite: finito il tallone gli scarti tornano tallone nello stesso ordine.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 12 carte dell'orologio sono tutte eliminate.\n- Sconfitta: un giro intero del tallone non elimina niente.\n- Risultato: carte rimaste nell'orologio (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima carta uguale dell'orologio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (2); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 12 posti in cerchio, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: carte pescate e scarti del giro, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: le due carte pescate.\n- Eliminazioni: una carta dell'orologio dello stesso valore di una carta pescata.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si pescano due carte: se almeno una elimina una carta dell'orologio escono tutte e due dal gioco, altrimenti vanno negli scarti.\n- Giri del tallone: senza limite: finito il tallone gli scarti tornano tallone nello stesso ordine.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 12 carte dell'orologio sono tutte eliminate.\n- Sconfitta: un giro intero del tallone non elimina niente.\n- Risultato: carte rimaste nell'orologio (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima carta uguale dell'orologio.\n- Regole non applicate: non applicabile.", "fonte": "giochi/D_Orologio.py", "regole_non_esprimibili": [], "titolo": "Orologio (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte pescate escono dal gioco se almeno una delle due ha eliminato una carta (anche quella che non ha eliminato nulla), come nell'originale.", "modifiche": [["m", "fuori", {"a": "scarti", "a_zona": "scarti", "da": "tutta(zona)"}]], "frasi": [["Le carte pescate escono dal gioco se almeno una delle due ha eliminato una carta (anche quella che non ha eliminato nulla), come nell'originale.", "Risposta «No»: delle due carte pescate esce solo quella che elimina; l'altra va negli scarti."]]}], "note": ["Fine per un giro senza eliminazioni: il gioco generato si ferma quando nessuna mossa porta a una posizione nuova; un giro senza eliminazioni riporta tallone e orologio come al giro prima, quindi finisce nello stesso punto dell'originale.", "Mosse obbligate: le carte pescate che non si eliminano vanno da sole negli scarti o fuori dal gioco (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico."]}, "builder_originale": {"codice": "def build_d_orologio_wiz(zona, width, height):\n    \"\"\"Builder layout per D_Orologio_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 247, 356\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate\n\n    # ── orologio (circolare) ──\n    _orologio_x0 = margin_x + int((12 - BB_X) * _sc)\n    _orologio_y0 = margin_y + int((12 - BB_Y) * _sc)\n    _orologio_w, _orologio_h = int(177 * _sc), int(356 * _sc)\n    _orologio_dx, _orologio_dy = max(_orologio_w // 12, CARD_W + 4), 0\n    _orologio_nc, _orologio_dr = 12, 0   # una sola fila\n    orologio_raw = data.get(\"orologio\", [])\n    import math as _math\n    _orologio_lst  = orologio_raw if isinstance(orologio_raw, list) else []\n    _cx_orologio   = _orologio_x0 + _orologio_w // 2\n    _cy_orologio   = _orologio_y0 + _orologio_h // 2\n    _raggio_orologio = max(min(_orologio_w, _orologio_h) // 2 - CARD_H // 2, CARD_H)\n    for _ci in range(12):\n        _ang  = 2 * _math.pi * _ci / 12 - _math.pi / 2\n        _pila = _orologio_lst[_ci] if _ci < len(_orologio_lst) else None\n        # pila (lista di carte, se ne vede la cima) o carta sola\n        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila\n        nodi.append({\n            \"carta\":    _carta,\n            \"x\":        int(_cx_orologio + _raggio_orologio * _math.cos(_ang)) - 24,\n            \"y\":        int(_cy_orologio + _raggio_orologio * _math.sin(_ang)) - 32,\n            \"visibile\": True,\n            \"vuoto\":    _carta is None,\n            \"depth\":    len(_pila) if isinstance(_pila, list) else 0,\n            \"carte\":    len(_pila) if isinstance(_pila, list) else 0,\n        })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((219 - BB_X) * _sc)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sc)\n    _tallone_w, _tallone_h = int(40 * _sc), int(89 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pescata (pila) ──\n    _pescata_x0 = margin_x + int((219 - BB_X) * _sc)\n    _pescata_y0 = margin_y + int((136 - BB_Y) * _sc)\n    _pescata_w, _pescata_h = int(40 * _sc), int(89 * _sc)\n    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0\n    _pescata_nc, _pescata_dr = 5, 0   # una sola fila\n    pescata_raw = data.get(\"pescata\", [])\n    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []\n    _pescata_top = _pescata_lst[-1] if _pescata_lst else None\n    nodi.append({\n        \"carta\":      _pescata_top,\n        \"x\":          _pescata_x0,\n        \"y\":          _pescata_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pescata_top is None,\n        \"depth\":      len(_pescata_lst),\n        \"carte\":      len(_pescata_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── scarti (pila) ──\n    _scarti_x0 = margin_x + int((219 - BB_X) * _sc)\n    _scarti_y0 = margin_y + int((261 - BB_Y) * _sc)\n    _scarti_w, _scarti_h = int(40 * _sc), int(89 * _sc)\n    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0\n    _scarti_nc, _scarti_dr = 5, 0   # una sola fila\n    scarti_raw = data.get(\"scarti\", [])\n    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []\n    _scarti_top = _scarti_lst[-1] if _scarti_lst else None\n    nodi.append({\n        \"carta\":      _scarti_top,\n        \"x\":          _scarti_x0,\n        \"y\":          _scarti_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _scarti_top is None,\n        \"depth\":      len(_scarti_lst),\n        \"carte\":      len(_scarti_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_d_orologio_wiz"}, "designer": [{"h": 356, "label": "Orologio", "nome": "orologio", "props": {"n": 12, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 177, "x": 12, "y": 12}, {"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 219, "y": 12}, {"h": 89, "label": "Pescate", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 219, "y": 136}, {"h": 89, "label": "Scarti del giro", "nome": "scarti", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 219, "y": 261}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "orologio"}, {"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "orologio"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (2); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 12 posti in cerchio, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: carte pescate e scarti del giro, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: le due carte pescate.\n- Eliminazioni: una carta dell'orologio dello stesso valore di una carta pescata.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si pescano due carte: se almeno una elimina una carta dell'orologio escono tutte e due dal gioco, altrimenti vanno negli scarti.\n- Giri del tallone: senza limite: finito il tallone gli scarti tornano tallone nello stesso ordine.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 12 carte dell'orologio sono tutte eliminate.\n- Sconfitta: un giro intero del tallone non elimina niente.\n- Risultato: carte rimaste nell'orologio (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima carta uguale dell'orologio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Orologio_wiz", "risultato": "carte_in(orologio)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "orologio", "condizione": "stesso_valore", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "pescata", "effetto": "elimina_coppia", "nome": "elimina", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "scarti", "condizione": "pescata_intera", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "pescata", "effetto": "automatica", "nome": "nessuna_eliminata", "op": "", "param": ""}, {"a": "fuori_gioco", "a_zona": "", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "pescata", "effetto": "automatica", "nome": "fuori", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "2"}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "scarti", "effetto": "capovolgi", "nome": "ricicla", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Orologio", "n": 12, "nome": "orologio", "tipo": "circolare"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pescate", "nome": "pescata", "tipo": "pila"}, {"etichetta": "Scarti del giro", "nome": "scarti", "tipo": "pila"}]}
