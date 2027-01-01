from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Carcerato_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re, poi si ricomincia dall'Asso.\n"
        "- Opzioni: Tipo mazzo (40 carte).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: vuoto.\n"
        "- Carte coperte: non applicabile.\n"
        "- Tallone: tutto il mazzo, coperto.\n"
        "- Altre zone: il mucchio delle carte girate, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: non applicabile.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si gira una carta alla volta sul mucchio.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: a ogni carta girata si dice a voce un valore, in ordine: Asso, 2, 3 e così via fino al Re; con 40 carte dopo il 7 viene il J.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: si gira tutto il mazzo senza che una carta abbia il valore detto.\n"
        "- Sconfitta: la carta girata ha il valore appena detto.\n"
        "- Risultato: carte rimaste nel tallone (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non ha scelte; se la coincidenza capita sull'ultima carta la partita vale come vinta.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "mazzo", "etichetta": "Tipo mazzo", "tipo": "scelta", "opzioni": ["40 carte", "52 carte"], "default": "40 carte"},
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
                "nome": "girate",
                "tipo": "scarti",
                "etichetta": "Girate"
            },
            {
                "nome": "detto",
                "tipo": "contatore",
                "etichetta": "Detto a voce",
                "conta": "mosse(gira)"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Carcerato_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CarceratoWiz:
    """Logica di una singola partita a D_Carcerato_wiz."""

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
        self.girate: list = []  # pila singola (carte uscite dal gioco)
        self.detto: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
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
                    "type": "d_carcerato_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "girate": list(getattr(self, "girate", [])),
                        "detto": getattr(self, "detto", 0),
                        "detto_detto": ({"1": "Asso"}.get(_v := self.VALORI[(self.detto - 1) % len(self.VALORI)], _v) if self.detto else ""),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA gira                 cima(zona)(tallone) -> cima(zona)(girate)  SE sempre  PAR 1  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(tallone)
    # SCONFITTA    se coincidenza(girate)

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

    def _mosse_gira(self, stato) -> list:
        """Mosse legali: gira - cima(zona)(tallone) -> cima(zona)(girate) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.girate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('gira', _i_da, _k, _i_a))
        return mosse

    def _applica_gira(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.girate.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_gira(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
            self.detto += 1  # contatore mosse(gira)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'girate': list(self.girate),
            'detto': self.detto,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.girate = list(salvato['girate'])
        self.detto = salvato['detto']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.girate), self.detto,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.girate))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone)."""
        return len(self.tallone)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (not self.tallone) and not ((bool(self.girate) and self.girate[-1][0] == self.VALORI[(self.detto - 1) % len(self.VALORI)])) and mosse_totali:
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
            if not self.tallone:  # vittoria
                break
            if (bool(self.girate) and self.girate[-1][0] == self.VALORI[(self.detto - 1) % len(self.VALORI)]):  # sconfitta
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
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=CarceratoWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Carcerato_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 146, 106
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.36), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(106 * _sc)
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

    # ── girate (scarti) ──
    _girate_x0 = margin_x + int((65 - BB_X) * _sx)
    _girate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _girate_w, _girate_h = int(40 * _sc), int(106 * _sc)
    _girate_dx, _girate_dy = max(_girate_w // 5, CARD_W + 4), 0
    _girate_nc, _girate_dr = 5, 0   # una sola fila
    girate_raw = data.get("girate", [])
    _girate_lst = girate_raw if isinstance(girate_raw, list) else []
    _girate_top = _girate_lst[-1] if _girate_lst else None
    nodi.append({
        "carta":      _girate_top,
        "x":          _girate_x0,
        "y":          _girate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _girate_top is None,
        "depth":      len(_girate_lst),
        "carte":      len(_girate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── detto (contatore) ──
    _detto_x0 = margin_x + int((118 - BB_X) * _sx)
    _detto_y0 = margin_y + int((12 - BB_Y) * _sy)
    _detto_w, _detto_h = int(40 * _sc), int(53 * _sc)
    _detto_dx, _detto_dy = max(_detto_w // 5, CARD_W + 4), 0
    _detto_nc, _detto_dr = 5, 0   # una sola fila
    detto_raw = data.get("detto", [])
    _detto_v = data.get("detto_detto") or (detto_raw if isinstance(detto_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Detto a voce",
        "valore":     _detto_v,
        "x":          _detto_x0,
        "y":          _detto_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Il numero detto a voce è il contatore delle carte girate: il valore detto è quello di posto (contatore - 1) modulo le carte per seme, come nell'originale.", "Se la coincidenza avviene sull'ultima carta il tallone è vuoto e la partita vale come vinta (risultato 0), come nell'originale."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re, poi si ricomincia dall'Asso.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: vuoto.\n- Carte coperte: non applicabile.\n- Tallone: tutto il mazzo, coperto.\n- Altre zone: il mucchio delle carte girate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: non applicabile.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira una carta alla volta sul mucchio.\n- Giri del tallone: uno solo.\n- Regole particolari: a ogni carta girata si dice a voce un valore, in ordine: Asso, 2, 3 e così via fino al Re; con 40 carte dopo il 7 viene il J.\n\n4. Condizione di vittoria\n- Vittoria: si gira tutto il mazzo senza che una carta abbia il valore detto.\n- Sconfitta: la carta girata ha il valore appena detto.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non ha scelte; se la coincidenza capita sull'ultima carta la partita vale come vinta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re, poi si ricomincia dall'Asso.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: vuoto.\n- Carte coperte: non applicabile.\n- Tallone: tutto il mazzo, coperto.\n- Altre zone: il mucchio delle carte girate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: non applicabile.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira una carta alla volta sul mucchio.\n- Giri del tallone: uno solo.\n- Regole particolari: a ogni carta girata si dice a voce un valore, in ordine: Asso, 2, 3 e così via fino al Re; con 40 carte dopo il 7 viene il J.\n\n4. Condizione di vittoria\n- Vittoria: si gira tutto il mazzo senza che una carta abbia il valore detto.\n- Sconfitta: la carta girata ha il valore appena detto.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non ha scelte; se la coincidenza capita sull'ultima carta la partita vale come vinta.\n- Regole non applicate: non applicabile.", "fonte": "giochi/D_Carcerato.py", "regole_non_esprimibili": [], "titolo": "Carcerato (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il numero detto a voce è il contatore delle carte girate: il valore detto è quello di posto (contatore - 1) modulo le carte per seme, come nell'originale.", "Se la coincidenza avviene sull'ultima carta il tallone è vuoto e la partita vale come vinta (risultato 0), come nell'originale."]}, "builder_originale": {"codice": "def build_d_carcerato_wiz(zona, width, height):\n    \"\"\"Builder layout per D_Carcerato_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 146, 106\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sc)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sc)\n    _tallone_w, _tallone_h = int(40 * _sc), int(106 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── girate (scarti) ──\n    _girate_x0 = margin_x + int((65 - BB_X) * _sc)\n    _girate_y0 = margin_y + int((12 - BB_Y) * _sc)\n    _girate_w, _girate_h = int(40 * _sc), int(106 * _sc)\n    _girate_dx, _girate_dy = max(_girate_w // 5, CARD_W + 4), 0\n    _girate_nc, _girate_dr = 5, 0   # una sola fila\n    girate_raw = data.get(\"girate\", [])\n    _girate_lst = girate_raw if isinstance(girate_raw, list) else []\n    _girate_top = _girate_lst[-1] if _girate_lst else None\n    nodi.append({\n        \"carta\":      _girate_top,\n        \"x\":          _girate_x0,\n        \"y\":          _girate_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _girate_top is None,\n        \"depth\":      len(_girate_lst),\n        \"carte\":      len(_girate_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── detto (contatore) ──\n    _detto_x0 = margin_x + int((118 - BB_X) * _sc)\n    _detto_y0 = margin_y + int((12 - BB_Y) * _sc)\n    _detto_w, _detto_h = int(40 * _sc), int(53 * _sc)\n    _detto_dx, _detto_dy = max(_detto_w // 5, CARD_W + 4), 0\n    _detto_nc, _detto_dr = 5, 0   # una sola fila\n    detto_raw = data.get(\"detto\", [])\n    _detto_v = detto_raw if isinstance(detto_raw, int) else 0\n    nodi.append({\n        \"tipo\":       \"contatore\",\n        \"label\":      \"Detto a voce\",\n        \"valore\":     _detto_v,\n        \"x\":          _detto_x0,\n        \"y\":          _detto_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n    })\n\n    return nodi", "nome": "build_d_carcerato_wiz"}, "designer": [{"h": 106, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 106, "label": "Girate", "nome": "girate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 65, "y": 12}, {"h": 53, "label": "Detto a voce", "nome": "detto", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 118, "y": 12}], "distrib": [{"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "tallone"}, {"esito": "sconfitta", "tipo": "coincidenza", "zona": "girate"}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re, poi si ricomincia dall'Asso.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: vuoto.\n- Carte coperte: non applicabile.\n- Tallone: tutto il mazzo, coperto.\n- Altre zone: il mucchio delle carte girate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: non applicabile.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira una carta alla volta sul mucchio.\n- Giri del tallone: uno solo.\n- Regole particolari: a ogni carta girata si dice a voce un valore, in ordine: Asso, 2, 3 e così via fino al Re; con 40 carte dopo il 7 viene il J.\n\n4. Condizione di vittoria\n- Vittoria: si gira tutto il mazzo senza che una carta abbia il valore detto.\n- Sconfitta: la carta girata ha il valore appena detto.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non ha scelte; se la coincidenza capita sull'ultima carta la partita vale come vinta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": true, "mazzo_def": "40 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Carcerato_wiz", "risultato": "carte_in(tallone)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "girate", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Girate", "nome": "girate", "tipo": "scarti"}, {"conta": "mosse(gira)", "etichetta": "Detto a voce", "nome": "detto", "tipo": "contatore"}]}
