from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40

import copy
import itertools
import random
SENZA = ('6', '7', 'J', 'Q', 'K')  # valori tolti dal mazzo

GIOCO_INFO = {
    "nome": "D_Sirene_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 20, dall'Asso al 5 dei quattro semi.\n"
        "- Ordine dei valori: dall'Asso (basso) al 5.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile da una carta.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 16 carte coperte.\n"
        "- Altre zone: 4 basi, vuote, una sopra ogni pila.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4, dall'Asso al 5 dello stesso seme; gli Assi vanno nella prima base vuota da sinistra.\n"
        "- Spostamenti: dal 2 in su una carta va sulla base solo dalla pila che le sta sotto; tra le pile non ci si sposta.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono con la distribuzione dopo.\n"
        "- Uso del tallone: si dà una carta a ogni pila, ma non a quelle sotto una base già completa.\n"
        "- Giri del tallone: illimitati, ma solo se dall'ultima raccolta sono andate sulle basi almeno 2 carte.\n"
        "- Regole particolari: le pile si raccolgono dalla quarta alla prima e si ribaltano, senza mescolare.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si gioca con 20 carte, quelle dall'Asso al 5; anche nel primo giro servono 2 carte sulle basi per poter raccogliere.\n"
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
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi (Assi)",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Caselle",
                "n": 4
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Sirene_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SireneWiz:
    """Logica di una singola partita a D_Sirene_wiz."""

    def __init__(self, semi, valori, mazzo_fisso=None):
        valori = [v for v in valori if v not in SENZA]  # mazzo ridotto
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
        self.basi: list = [[] for _ in range(4)]  # 4 pile
        self.colonne: list = [[] for _ in range(4)]  # 4 pile
        self._da_sistemare_raccogli = 0  # ribaltamenti del pozzo o ridistribuzioni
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
        self._da_sistemare_raccogli = self._carte_rimaste()

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "d_sirene_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA asso_su_base         ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi)  SE asso_su_vuota e prima_pila_vuota  EFF nessuno
    # MOSSA sale_su_base         ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,stesso_seme,stessa_posizione  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(colonne)  SE sempre  PAR salta:basi=5  EFF nessuno
    # MOSSA raccogli             tutta(zona)(colonne) -> cima(zona)(tallone)  SE nessuna_altra_mossa  PAR inverso  EFF capovolgi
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

    def _mosse_asso_su_base(self, stato) -> list:
        """Mosse legali: asso_su_base - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi) se asso_su_vuota e prima_pila_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and _da_carta[0] == self.VALORI[0]) and (_a_carta is None and all(self.basi[:_i_a])):
                    mosse.append(('asso_su_base', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_su_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_sale_su_base(self, stato) -> list:
        """Mosse legali: sale_su_base - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _i_a == _i_da:
                    mosse.append(('sale_su_base', _i_da, _k, _i_a))
        return mosse

    def _applica_sale_su_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di colonne; non sulle pile il cui posto in basi ha già 5 carte."""
        if self.tallone and any(len(_p) < 5 for _p in self.basi):
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len([_j for _j, _p in enumerate(self.basi) if len(_p) < 5])), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in [_j for _j, _p in enumerate(self.basi) if len(_p) < 5][:mossa[2]]:
            self.colonne[_i].append(self.tallone.pop())
        return stato

    def _mosse_raccogli(self, stato) -> list:
        """Mosse legali: raccogli - tutte le carte di colonne -> cima(zona)(tallone)"""
        _carte = [_c for _p in reversed(self.colonne) for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if True:
                mosse.append(('raccogli', None, len(_carte), _i_a))
        return mosse

    def _applica_raccogli(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in reversed(self.colonne):
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        return stato

    def _ammesse_raccogli(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (not (bool(self.tallone)) and self._da_sistemare_raccogli - self._carte_rimaste() >= 2):
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_asso_su_base(stato)
        mosse += self._mosse_sale_su_base(stato)
        mosse += self._mosse_distribuisci(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_raccogli(self._mosse_raccogli(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'asso_su_base':
            stato = self._applica_asso_su_base(stato, mossa)
        elif tipo == 'sale_su_base':
            stato = self._applica_sale_su_base(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        elif tipo == 'raccogli':
            stato = self._applica_raccogli(stato, mossa)
            self._da_sistemare_raccogli = self._carte_rimaste()
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi': [list(_p) for _p in self.basi],
            'colonne': [list(_p) for _p in self.colonne],
            '_da_sistemare_raccogli': self._da_sistemare_raccogli,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self._da_sistemare_raccogli = salvato['_da_sistemare_raccogli']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.basi)), tuple(map(tuple, self.colonne)), self._da_sistemare_raccogli,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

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
    valori = VALORI40
    valori = [v for v in valori if v not in SENZA]
    engine = GameEngine(game_class=SireneWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Sirene_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 236, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.22), max(_sc, 0.0)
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

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((71 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(177 * _sc), int(71 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(4):
        _col = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_x0 + (_ci % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_ci // _basi_nc) * _basi_dr + _ci * _basi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si gioca con 20 carte, quelle dall'Asso al 5.", "Anche nel primo giro servono 2 carte sulle basi per poter raccogliere."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 20, dall'Asso al 5 dei quattro semi.\n- Ordine dei valori: dall'Asso (basso) al 5.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta.\n- Carte coperte: nessuna.\n- Tallone: 16 carte coperte.\n- Altre zone: 4 basi, vuote, una sopra ogni pila.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4, dall'Asso al 5 dello stesso seme; gli Assi vanno nella prima base vuota da sinistra.\n- Spostamenti: dal 2 in su una carta va sulla base solo dalla pila che le sta sotto; tra le pile non ci si sposta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono con la distribuzione dopo.\n- Uso del tallone: si dà una carta a ogni pila, ma non a quelle sotto una base già completa.\n- Giri del tallone: illimitati, ma solo se dall'ultima raccolta sono andate sulle basi almeno 2 carte.\n- Regole particolari: le pile si raccolgono dalla quarta alla prima e si ribaltano, senza mescolare.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si gioca con 20 carte, quelle dall'Asso al 5; anche nel primo giro servono 2 carte sulle basi per poter raccogliere.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 20, dall'Asso al 5 dei quattro semi.\n- Ordine dei valori: dall'Asso (basso) al 5.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta.\n- Carte coperte: nessuna.\n- Tallone: 16 carte coperte.\n- Altre zone: 4 basi, vuote, una sopra ogni pila.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4, dall'Asso al 5 dello stesso seme; gli Assi vanno nella prima base vuota da sinistra.\n- Spostamenti: dal 2 in su una carta va sulla base solo dalla pila che le sta sotto; tra le pile non ci si sposta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono con la distribuzione dopo.\n- Uso del tallone: si dà una carta a ogni pila, ma non a quelle sotto una base già completa.\n- Giri del tallone: illimitati, ma solo se dall'ultima raccolta sono andate sulle basi almeno 2 carte.\n- Regole particolari: le pile si raccolgono dalla quarta alla prima e si ribaltano, senza mescolare.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si gioca con 20 carte, quelle dall'Asso al 5; anche nel primo giro servono 2 carte sulle basi per poter raccogliere.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Sirene", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Si gioca con 20 carte, quelle dall'Asso al 5."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Basi (Assi)", "nome": "basi", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 177, "x": 71, "y": 12}, {"h": 249, "label": "Caselle", "nome": "colonne", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 177, "x": 71, "y": 118}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 16, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 20, dall'Asso al 5 dei quattro semi.\n- Ordine dei valori: dall'Asso (basso) al 5.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta.\n- Carte coperte: nessuna.\n- Tallone: 16 carte coperte.\n- Altre zone: 4 basi, vuote, una sopra ogni pila.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4, dall'Asso al 5 dello stesso seme; gli Assi vanno nella prima base vuota da sinistra.\n- Spostamenti: dal 2 in su una carta va sulla base solo dalla pila che le sta sotto; tra le pile non ci si sposta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono con la distribuzione dopo.\n- Uso del tallone: si dà una carta a ogni pila, ma non a quelle sotto una base già completa.\n- Giri del tallone: illimitati, ma solo se dall'ultima raccolta sono andate sulle basi almeno 2 carte.\n- Regole particolari: le pile si raccolgono dalla quarta alla prima e si ribaltano, senza mescolare.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si gioca con 20 carte, quelle dall'Asso al 5; anche nel primo giro servono 2 carte sulle basi per poter raccogliere.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": false, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Sirene_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "senza": "6,7,J,Q,K", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "asso_su_vuota", "condizione2": "prima_pila_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "asso_su_base", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "sale_su_base", "op": "", "param": "sale,stesso_seme,stessa_posizione"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": "salta:basi=5"}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "colonne", "effetto": "capovolgi", "nome": "raccogli", "op": "", "param": "inverso | progresso:2,vuote:tallone"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi (Assi)", "n": 4, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Caselle", "n": 4, "nome": "colonne", "tipo": "colonne"}]}
