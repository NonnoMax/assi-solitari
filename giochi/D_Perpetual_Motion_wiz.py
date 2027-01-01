from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Perpetual_Motion_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che i valori siano uguali.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile da una carta (4 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 48 carte coperte.\n"
        "- Altre zone: carte scartate, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila.\n"
        "- Eliminazioni: le 4 carte appena date, se hanno tutte lo stesso valore.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: una carta in cima va su quella dello stesso valore più a sinistra.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: ricevono una carta alla distribuzione successiva.\n"
        "- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni pila, anche a quelle vuote.\n"
        "- Giri del tallone: senza limite: finito il tallone si raccolgono le pile da destra a sinistra, senza cambiare l'ordine delle carte, e si riparte.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono scartate.\n"
        "- Sconfitta: la partita torna a una situazione già vista.\n"
        "- Risultato: carte non scartate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie; anche le carte che si scoprono con gli spostamenti si riuniscono prima di distribuire.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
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
                "nome": "scartate",
                "tipo": "scarti",
                "etichetta": "Scartate"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Pile",
                "n": 4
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
    "id": "analizzatore/D_Perpetual_Motion_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PerpetualMotionWiz:
    """Logica di una singola partita a D_Perpetual_Motion_wiz."""

    def __init__(self, semi, valori, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.scartate: list = []  # pila singola (carte uscite dal gioco)
        self.colonne: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: per_pila (1)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "d_perpetual_motion_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "scartate": list(getattr(self, "scartate", [])),
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA scarta_uguali        gruppo(zona)(colonne) -> fuori_gioco(scartate)  SE stesso_valore  EFF nessuno
    # MOSSA riunisci             ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE stesso_valore  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(colonne)  SE sempre  EFF nessuno
    # MOSSA raccogli             tutta(zona)(colonne) -> cima(zona)(tallone)  SE zona_vuota  EFF capovolgi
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

    def _mosse_scarta_uguali(self, stato) -> list:
        """Mosse legali: scarta_uguali - gruppo(colonne) fuori dal gioco se stesso_valore"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.colonne):
            if _p:
                _libere.append((('colonne', _i, -1), _p[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][0], []).append(_x)
        mosse = []
        # Con sole condizioni di valore o seme il gruppo è formato da tutte
        # le carte libere uguali.
        for _parte in _parti.values():
            for _n in (len(_parte),) if len(_parte) >= 2 else ():
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if len({_c[0] for _c in _g}) == 1:
                        mosse.append(('scarta_uguali', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_scarta_uguali(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.scartate.append(_pila.pop(_pos))
        return stato

    def _ammesse_scarta_uguali(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[2] == 4]

    def _mosse_riunisci(self, stato) -> list:
        """Mosse legali: riunisci - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se stesso_valore"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[0] == _a_carta[0]:
                    mosse.append(('riunisci', _i_da, _k, _i_a))
        return mosse

    def _applica_riunisci(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ammesse_riunisci(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[3] < _m[1]]

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di colonne."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.colonne)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.colonne[_i].append(self.tallone.pop())
        return stato

    def _mosse_raccogli(self, stato) -> list:
        """Mosse legali: raccogli - tutte le carte di colonne -> cima(zona)(tallone)"""
        _carte = [_c for _p in self.colonne for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if _a_carta is None:
                mosse.append(('raccogli', None, len(_carte), _i_a))
        return mosse

    def _applica_raccogli(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.colonne:
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_scarta_uguali(self._mosse_scarta_uguali(stato))
        mosse += self._ammesse_riunisci(self._mosse_riunisci(stato))
        mosse += self._mosse_distribuisci(stato)
        mosse += self._mosse_raccogli(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'scarta_uguali':
            stato = self._applica_scarta_uguali(stato, mossa)
        elif tipo == 'riunisci':
            stato = self._applica_riunisci(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        elif tipo == 'raccogli':
            stato = self._applica_raccogli(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'scartate': list(self.scartate),
            'colonne': [list(_p) for _p in self.colonne],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.scartate = list(salvato['scartate'])
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.scartate), tuple(map(tuple, self.colonne)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scartate))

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
    engine = GameEngine(game_class=PerpetualMotionWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Perpetual_Motion_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 294, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.55), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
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

    # ── scartate (scarti) ──
    _scartate_x0 = margin_x + int((266 - BB_X) * _sx)
    _scartate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _scartate_w, _scartate_h = int(40 * _sc), int(78 * _sc)
    _scartate_dx, _scartate_dy = max(_scartate_w // 5, CARD_W + 4), 0
    _scartate_nc, _scartate_dr = 5, 0   # una sola fila
    scartate_raw = data.get("scartate", [])
    _scartate_lst = scartate_raw if isinstance(scartate_raw, list) else []
    _scartate_top = _scartate_lst[-1] if _scartate_lst else None
    nodi.append({
        "carta":      _scartate_top,
        "x":          _scartate_x0,
        "y":          _scartate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scartate_top is None,
        "depth":      len(_scartate_lst),
        "carte":      len(_scartate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((71 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((118 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(177 * _sc), int(249 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 4, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 4, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _nc  = _colonne_cop[_ci] if _ci < len(_colonne_cop) else 0
        _ns  = _colonne_sot[_ci] if _ci < len(_colonne_sot) else 0
        _x   = _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr
        for _k, _carta in enumerate(_col):
            _coperta = _ns <= _k < _nc
            nodi.append({
                "carta":      "##" if _coperta else _carta,
                "x":          _x,
                "y":          _y,
                "visibile":   True,
                "cliccabile": True,
                "vuoto":      False,
                "depth":      _k,
                "carte":      len(_col) if _k == len(_col) - 1 else 0,
            })
            _y += 8 if _coperta else 40   # il valore della carta resta leggibile

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((142 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Raccolta delle pile: la pagina dice solo di partire da quella più a destra e sovrapporle. Si è deciso di mettere la quarta pila sulla terza, il blocco sulla seconda e poi sulla prima, e di capovolgere tutto: la prima carta ridistribuita è quella in fondo alla pila più a sinistra.", "Dopo uno spostamento, anche le carte appena scoperte che hanno lo stesso valore di un'altra carta in cima vanno riunite prima di distribuire.", "Lo scarto di quattro carte uguali si controlla subito dopo la distribuzione, prima di ogni spostamento, e vale per le quattro carte appena distribuite.", "Un ciclo (ritorno a una posizione già vista) conta come sconfitta: la pagina dice solo che in quel caso non sempre si può finire.", "Si usa la regola principale, non le varianti che scartano coppie dello stesso valore o la carta più bassa dello stesso seme.", "La pagina riporta percentuali di riuscita molto diverse (54% e 8,67%) a seconda delle regole esatte: l'ordine di raccolta delle pile influisce sull'esito."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: carte scartate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: le 4 carte appena date, se hanno tutte lo stesso valore.\n- Basi: non applicabile.\n- Spostamenti: una carta in cima va su quella dello stesso valore più a sinistra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta alla distribuzione successiva.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni pila, anche a quelle vuote.\n- Giri del tallone: senza limite: finito il tallone si raccolgono le pile da destra a sinistra, senza cambiare l'ordine delle carte, e si riparte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scartate.\n- Sconfitta: la partita torna a una situazione già vista.\n- Risultato: carte non scartate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; anche le carte che si scoprono con gli spostamenti si riuniscono prima di distribuire.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: carte scartate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: le 4 carte appena date, se hanno tutte lo stesso valore.\n- Basi: non applicabile.\n- Spostamenti: una carta in cima va su quella dello stesso valore più a sinistra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta alla distribuzione successiva.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni pila, anche a quelle vuote.\n- Giri del tallone: senza limite: finito il tallone si raccolgono le pile da destra a sinistra, senza cambiare l'ordine delle carte, e si riparte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scartate.\n- Sconfitta: la partita torna a una situazione già vista.\n- Risultato: carte non scartate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; anche le carte che si scoprono con gli spostamenti si riuniscono prima di distribuire.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Perpetual_Motion_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Perpetual Motion (Moto perpetuo)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La pagina riporta percentuali di riuscita molto diverse (54% e 8,67%) a seconda delle regole esatte: l'ordine di raccolta delle pile influisce sull'esito.", "Si usa la regola principale, non le varianti che scartano coppie dello stesso valore o la carta più bassa dello stesso seme.", "Un ciclo (ritorno a una posizione già vista) conta come sconfitta: la pagina dice solo che in quel caso non sempre si può finire."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Scartate", "nome": "scartate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 266, "y": 12}, {"h": 249, "label": "Pile", "nome": "colonne", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 177, "x": 71, "y": 118}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 142, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 48, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: carte scartate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: le 4 carte appena date, se hanno tutte lo stesso valore.\n- Basi: non applicabile.\n- Spostamenti: una carta in cima va su quella dello stesso valore più a sinistra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta alla distribuzione successiva.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni pila, anche a quelle vuote.\n- Giri del tallone: senza limite: finito il tallone si raccolgono le pile da destra a sinistra, senza cambiare l'ordine delle carte, e si riparte.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scartate.\n- Sconfitta: la partita torna a una situazione già vista.\n- Risultato: carte non scartate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; anche le carte che si scoprono con gli spostamenti si riuniscono prima di distribuire.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Perpetual_Motion_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scartate", "condizione": "stesso_valore", "condizione2": "sempre", "da": "gruppo(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "scarta_uguali", "op": "", "param": "| carte:4"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "stesso_valore", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "riunisci", "op": "", "param": "| a_sinistra"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "colonne", "effetto": "capovolgi", "nome": "raccogli", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Scartate", "nome": "scartate", "tipo": "scarti"}, {"etichetta": "Pile", "n": 4, "nome": "colonne", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
