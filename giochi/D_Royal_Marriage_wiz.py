from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Royal_Marriage_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che valori o semi siano uguali.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una fila che comincia con la Donna di cuori.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 51 carte coperte, con il Re di cuori in fondo.\n"
        "- Altre zone: scarti, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della fila.\n"
        "- Eliminazioni: una o due carte vicine, se si trovano fra due carte dello stesso valore o dello stesso seme.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: la fila si stringe.\n"
        "- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: la Donna e il Re di cuori restano vicini, senza altre carte.\n"
        "- Sconfitta: fra la Donna e il Re restano carte che non si possono eliminare.\n"
        "- Risultato: carte rimaste oltre alla Donna e al Re (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: gli sposi sono sempre quelli di cuori; ogni eliminazione possibile si fa subito.\n"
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
                "nome": "regina",
                "tipo": "pila",
                "etichetta": "Donna"
            },
            {
                "nome": "fila",
                "tipo": "file_aperte",
                "etichetta": "Fila",
                "n": 1
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "scarti",
                "tipo": "scarti",
                "etichetta": "Scarti"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Royal_Marriage_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class RoyalMarriageWiz:
    """Logica di una singola partita a D_Royal_Marriage_wiz."""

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
        self.regina: list = []  # pila singola
        self.fila: list = [[] for _ in range(1)]  # 1 pile
        self.tallone: list = []  # pila singola
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # regina: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('Q', 'c', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        self.regina.extend(_scelte)
        # tallone: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('K', 'c', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        self.tallone.extend(_scelte)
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
                    "type": "d_royal_marriage_wiz",
                    "data": {
                        "regina": list(getattr(self, "regina", [])),
                        "fila": [list(c) for c in getattr(self, "fila", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA sposa                ogni_carta(zona)(fila) -> fuori_gioco(scarti)  SE tra_uguali  PAR regina  EFF obbligatoria
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(fila)  SE sempre  EFF nessuno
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

    def _mosse_sposa(self, stato) -> list:
        """Mosse legali: sposa - carte tra due dello stesso valore o seme in fila"""
        mosse = []
        for _i, _p in enumerate(self.fila):
            for _j in range(len(_p)):
                _a = (self.regina[-1:] if _j == 0 else [_p[_j - 1]])
                for _k in (1, 2):
                    if _a and _j + _k < len(_p):
                        _b = _p[_j + _k]
                        if _a[0][0] == _b[0] or _a[0][1] == _b[1]:
                            mosse.append(('sposa', (_i, _j), _k, None))
        return mosse

    def _applica_sposa(self, stato, mossa):
        _, (_i, _j), _k, _ = mossa
        self.scarti.extend(self.fila[_i][_j:_j + _k])
        del self.fila[_i][_j:_j + _k]
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di fila."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.fila)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.fila[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_sposa(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'sposa':
            stato = self._applica_sposa(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'regina': list(self.regina),
            'fila': [list(_p) for _p in self.fila],
            'tallone': list(self.tallone),
            'scarti': list(self.scarti),
        }

    def _ripristina(self, salvato: dict):
        self.regina = list(salvato['regina'])
        self.fila = [list(_p) for _p in salvato['fila']]
        self.tallone = list(salvato['tallone'])
        self.scarti = list(salvato['scarti'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.regina), tuple(map(tuple, self.fila)), tuple(self.tallone), tuple(self.scarti),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste - 2."""
        return max(0, self._carte_rimaste() - 2)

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
    engine = GameEngine(game_class=RoyalMarriageWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Royal_Marriage_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 177
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.64), max(_sc, 0.68)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── regina (pila) ──
    _regina_x0 = margin_x + int((12 - BB_X) * _sx)
    _regina_y0 = margin_y + int((118 - BB_Y) * _sy)
    _regina_w, _regina_h = int(40 * _sc), int(71 * _sc)
    _regina_dx, _regina_dy = max(_regina_w // 5, CARD_W + 4), 0
    _regina_nc, _regina_dr = 5, 0   # una sola fila
    regina_raw = data.get("regina", [])
    _regina_lst = regina_raw if isinstance(regina_raw, list) else []
    _regina_top = _regina_lst[-1] if _regina_lst else None
    nodi.append({
        "carta":      _regina_top,
        "x":          _regina_x0,
        "y":          _regina_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _regina_top is None,
        "depth":      len(_regina_lst),
        "carte":      len(_regina_lst),   # numero di carte (opzione del tavolo)
    })

    # ── fila (file_aperte) ──
    _fila_x0 = margin_x + int((56 - BB_X) * _sx)
    _fila_y0 = margin_y + int((118 - BB_Y) * _sy)
    _fila_w, _fila_h = int(251 * _sc), int(71 * _sc)
    _fila_dx, _fila_dy = 0, max(_fila_h // 1, CARD_H // 2)
    _fila_nc, _fila_dr = 1, 0   # una sola fila
    fila_raw = data.get("fila", [])
    _fila_lst = fila_raw if isinstance(fila_raw, list) else []
    for _fi in range(1):
        _fila = _fila_lst[_fi] if _fi < len(_fila_lst) else []
        _yf = _fila_y0 + _fi * max(_fila_dy, CARD_H + 8)
        _px = min(col_w, max(8, (max(_fila_w, CARD_W) - CARD_W) // max(1, len(_fila) - 1)))
        if not _fila:
            nodi.append({"carta": None, "x": _fila_x0, "y": _yf, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        for _k, _carta in enumerate(_fila):
            nodi.append({
                "carta":      _carta,
                "x":          _fila_x0 + _k * _px,
                "y":          _yf,
                "visibile":   True,
                "cliccabile": True,
                "vuoto":      False,
                "depth":      _k,
                "carte":      len(_fila) if _k == len(_fila) - 1 else 0,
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

    # ── scarti (scarti) ──
    _scarti_x0 = margin_x + int((272 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(64 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La coppia reale è quella di cuori."], "avvisi": ["«tra_uguali» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila che comincia con la Donna di cuori.\n- Carte coperte: nessuna.\n- Tallone: 51 carte coperte, con il Re di cuori in fondo.\n- Altre zone: scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una o due carte vicine, se si trovano fra due carte dello stesso valore o dello stesso seme.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la Donna e il Re di cuori restano vicini, senza altre carte.\n- Sconfitta: fra la Donna e il Re restano carte che non si possono eliminare.\n- Risultato: carte rimaste oltre alla Donna e al Re (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: gli sposi sono sempre quelli di cuori; ogni eliminazione possibile si fa subito.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila che comincia con la Donna di cuori.\n- Carte coperte: nessuna.\n- Tallone: 51 carte coperte, con il Re di cuori in fondo.\n- Altre zone: scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una o due carte vicine, se si trovano fra due carte dello stesso valore o dello stesso seme.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la Donna e il Re di cuori restano vicini, senza altre carte.\n- Sconfitta: fra la Donna e il Re restano carte che non si possono eliminare.\n- Risultato: carte rimaste oltre alla Donna e al Re (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: gli sposi sono sempre quelli di cuori; ogni eliminazione possibile si fa subito.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Royal_Marriage", "regole_non_esprimibili": [], "titolo": "Royal Marriage", "verifiche": [{"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Donna", "nome": "regina", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 118}, {"h": 71, "label": "Fila", "nome": "fila", "props": {"n": 1, "tipo_zona": "file_aperte"}, "tipo": "colonna", "w": 251, "x": 56, "y": 118}, {"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Scarti", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 272, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "Q:c", "schema": "scelte", "zona": "regina"}, {"carte": 1, "coperte": "nessuna", "scelte": "K:c", "schema": "scelte", "zona": "tallone"}, {"carte": 50, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila che comincia con la Donna di cuori.\n- Carte coperte: nessuna.\n- Tallone: 51 carte coperte, con il Re di cuori in fondo.\n- Altre zone: scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una o due carte vicine, se si trovano fra due carte dello stesso valore o dello stesso seme.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la Donna e il Re di cuori restano vicini, senza altre carte.\n- Sconfitta: fra la Donna e il Re restano carte che non si possono eliminare.\n- Risultato: carte rimaste oltre alla Donna e al Re (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: gli sposi sono sempre quelli di cuori; ogni eliminazione possibile si fa subito.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Royal_Marriage_wiz", "risultato": "carte_rimaste - 2", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scarti", "condizione": "tra_uguali", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "fila", "effetto": "obbligatoria", "nome": "sposa", "op": "", "param": "regina"}, {"a": "ogni_pila(zona)", "a_zona": "fila", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Donna", "nome": "regina", "tipo": "pila"}, {"etichetta": "Fila", "n": 1, "nome": "fila", "tipo": "file_aperte"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Scarti", "nome": "scarti", "tipo": "scarti"}]}
