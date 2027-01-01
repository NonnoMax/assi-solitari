from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Serpentone_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che valori o semi siano uguali.\n"
        "- Opzioni: Tipo mazzo (40 carte).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una fila, vuota all'inizio.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo, in mano.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della fila.\n"
        "- Eliminazioni: una carta dello stesso seme o valore di quella due posti più a destra.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: la fila si stringe.\n"
        "- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: finito il mazzo, restano solo 2 carte.\n"
        "- Sconfitta: finito il mazzo, restano più di 2 carte.\n"
        "- Risultato: carte rimaste oltre le 2 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: si elimina appena si può, a partire dalla sinistra della fila.\n"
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
                "etichetta": "Mazzo in mano"
            },
            {
                "nome": "fila",
                "tipo": "file_aperte",
                "etichetta": "Fila",
                "n": 1,
                "disposizione": "serpente"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Serpentone_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SerpentoneWiz:
    """Logica di una singola partita a D_Serpentone_wiz."""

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
        self.fila: list = [[] for _ in range(1)]  # 1 pile
        self._uscite: list = []  # carte uscite dal gioco (eliminate)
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
                    "type": "d_serpentone_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "fila": [list(c) for c in getattr(self, "fila", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA elimina              ogni_carta(zona)(fila) -> fuori_gioco()  SE seme_o_valore  PAR +2  EFF nessuno
    # MOSSA pesca                cima(zona)(tallone) -> ogni_pila(zona)(fila)  SE sempre  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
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
        """Mosse legali: elimina - ogni_carta(zona)(fila) -> fuori_gioco()"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.fila)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self._uscite)]
            for _i_a, _pila_a in _destinazioni:
                _jj = _j + (2)  # la carta da confrontare, nella stessa pila
                _a_carta = _pila_da[_jj] if 0 <= _jj < len(_pila_da) else None
                if _a_carta is not None and (_da_carta[1] == _a_carta[1] or _da_carta[0] == _a_carta[0]):
                    mosse.append(('elimina', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_elimina(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.fila[_i_da]
        _carte = [_pila_da.pop(_j)]
        self._uscite.extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Mosse legali: pesca - cima(zona)(tallone) -> ogni_pila(zona)(fila) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('pesca', _i_da, _k, _i_a))
        return mosse

    def _applica_pesca(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_elimina(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'elimina':
            stato = self._applica_elimina(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'fila': [list(_p) for _p in self.fila],
            '_uscite': list(self._uscite),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.fila = [list(_p) for _p in salvato['fila']]
        self._uscite = list(salvato['_uscite'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.fila)), tuple(self._uscite),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self._uscite))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(fila,tallone) - 2."""
        return max(0, sum(len(_p) for _p in self.fila) + len(self.tallone) - 2)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (False) and not (not mosse_totali) and mosse_totali:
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
            if False:  # vittoria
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
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=SerpentoneWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Serpentone_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 271
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sc)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sc)
    _tallone_w, _tallone_h = int(40 * _sc), int(53 * _sc)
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

    # ── fila (file_aperte) ──
    _fila_x0 = margin_x + int((12 - BB_X) * _sc)
    _fila_y0 = margin_y + int((83 - BB_Y) * _sc)
    _fila_w, _fila_h = int(296 * _sc), int(200 * _sc)
    _fila_dx, _fila_dy = 0, max(_fila_h // 1, CARD_H // 2)
    _fila_nc, _fila_dr = 1, 0   # una sola fila
    fila_raw = data.get("fila", [])
    from core.geometria import serpente as _serpente, altezza_serpente as _alt_serpente
    _fila_lst = fila_raw if isinstance(fila_raw, list) else []
    _fila_larga = max(_fila_w, width - _fila_x0 - margin_x, CARD_W)
    _yf = _fila_y0
    for _fi in range(1):
        _fila = _fila_lst[_fi] if _fi < len(_fila_lst) else []
        if not _fila:
            nodi.append({"carta": None, "x": _fila_x0, "y": _yf, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        for _k, (_carta, (_x, _y)) in enumerate(zip(_fila, _serpente(len(_fila), _fila_x0, _yf,
                                                                     _fila_larga, CARD_W, CARD_H))):
            nodi.append({
                "carta":      _carta,
                "x":          int(_x),
                "y":          int(_y),
                "visibile":   True,
                "cliccabile": True,
                "vuoto":      False,
                "depth":      _k,
                "carte":      len(_fila) if _k == len(_fila) - 1 else 0,
            })
        _yf += int(_alt_serpente(max(1, len(_fila)), _fila_larga, CARD_W, CARD_H)) + 12

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La carta eliminata è quella a sinistra (posizione j-2), confrontata con quella due posti più a destra, come nell'originale; si sceglie sempre la prima da sinistra.", "Si gira una carta alla volta e si elimina appena si può, come si gioca dal vero (indicazione dell'utente): l'originale invece stende tutto il mazzo e poi elimina, quindi su alcuni mazzi il risultato è diverso."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: una fila, vuota all'inizio.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo, in mano.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una carta dello stesso seme o valore di quella due posti più a destra.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: finito il mazzo, restano solo 2 carte.\n- Sconfitta: finito il mazzo, restano più di 2 carte.\n- Risultato: carte rimaste oltre le 2 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina appena si può, a partire dalla sinistra della fila.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: una fila, vuota all'inizio.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo, in mano.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una carta dello stesso seme o valore di quella due posti più a destra.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: finito il mazzo, restano solo 2 carte.\n- Sconfitta: finito il mazzo, restano più di 2 carte.\n- Risultato: carte rimaste oltre le 2 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina appena si può, a partire dalla sinistra della fila.\n- Regole non applicate: non applicabile.", "fonte": "giochi/D_Serpentone.py", "regole_non_esprimibili": [], "titolo": "Serpentone (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La carta eliminata è quella a sinistra (posizione j-2), confrontata con quella due posti più a destra, come nell'originale; si sceglie sempre la prima da sinistra.", "Si gira una carta alla volta e si elimina appena si può, come si gioca dal vero (indicazione dell'utente): l'originale invece stende tutto il mazzo e poi elimina, quindi su alcuni mazzi il risultato è diverso."]}, "builder_originale": null, "designer": [{"h": 53, "label": "Mazzo in mano", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 200, "label": "Fila", "nome": "fila", "props": {"disposizione": "serpente", "n": 1, "tipo_zona": "file_aperte"}, "tipo": "colonna", "w": 296, "x": 12, "y": 83}], "distrib": [{"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: una fila, vuota all'inizio.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo, in mano.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una carta dello stesso seme o valore di quella due posti più a destra.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: finito il mazzo, restano solo 2 carte.\n- Sconfitta: finito il mazzo, restano più di 2 carte.\n- Risultato: carte rimaste oltre le 2 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina appena si può, a partire dalla sinistra della fila.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": true, "mazzo_def": "40 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "n_mazzi": 1, "nome": "D_Serpentone_wiz", "risultato": "carte_in(fila,tallone) - 2", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "", "condizione": "seme_o_valore", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "fila", "effetto": "nessuno", "nome": "elimina", "op": "", "param": "+2"}, {"a": "ogni_pila(zona)", "a_zona": "fila", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Mazzo in mano", "nome": "tallone", "tipo": "pila_coperta"}, {"disposizione": "serpente", "etichetta": "Fila", "n": 1, "nome": "fila", "tipo": "file_aperte"}]}
