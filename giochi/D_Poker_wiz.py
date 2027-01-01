from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Poker_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: quello del poker.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 25 posti in quadrato 5×5, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 27 carte, che non si usano.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: nessuna: conta solo la distribuzione.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: si valutano come mani di poker le 5 righe, le 5 colonne e le 2 diagonali; scala reale massima 100 punti, scala reale 75, poker 50, full 25, colore 20, scala 15, tris 10, doppia coppia 5, coppia 2.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 12 mani danno almeno 200 punti.\n"
        "- Sconfitta: i punti sono meno di 200.\n"
        "- Risultato: punti che mancano a 200 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si usa il punteggio americano; la soglia di 200 punti è scelta dal programma.\n"
        "- Regole non applicate: il punteggio all'inglese e il confronto dei punti fra più giocatori."
    ),
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Obiettivo raggiunto")
        .istogramma("Punti mancanti", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "griglia",
                "tipo": "griglia",
                "etichetta": "Griglia 5×5",
                "n": 25,
                "sistemate": True
            },
            {
                "nome": "scarti",
                "tipo": "pila_coperta",
                "etichetta": "Scarti"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Poker_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PokerWiz:
    """Logica di una singola partita a D_Poker_wiz."""

    SOGLIA = 200  # punti che servono per vincere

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
        self.griglia: list = [[] for _ in range(25)]  # 25 pile
        self.scarti: list = []  # pila singola
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # griglia: per_pila (1)
        for _i in range(len(self.griglia)):
            self.griglia[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # scarti: resto, coperte: tutte
        self.scarti.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "d_poker_wiz",
                    "data": {
                        "griglia": [list(c) for c in getattr(self, "griglia", [])],
                        "scarti": list(getattr(self, "scarti", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)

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

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'griglia': [list(_p) for _p in self.griglia],
            'scarti': list(self.scarti),
        }

    def _ripristina(self, salvato: dict):
        self.griglia = [list(_p) for _p in salvato['griglia']]
        self.scarti = list(salvato['scarti'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.griglia)), tuple(self.scarti),)

    def _linee(self, griglia) -> list:
        """Carte di ogni riga e di ogni colonna della griglia quadrata."""
        n = round(len(griglia) ** 0.5)
        posti = [range(r * n, r * n + n) for r in range(n)] + [range(c, n * n, n) for c in range(n)]
        posti += [range(0, n * n, n + 1), range(n - 1, n * n - 1, n - 1)]  # le due diagonali
        return [[griglia[i][-1] for i in linea if griglia[i]] for linea in posti]

    def _punti_poker(self, griglia) -> int:
        """Punti americani delle mani di poker di righe e colonne (l'Asso chiude anche le scale)."""
        totale = 0
        for mano in self._linee(griglia):
            quante = sorted((sum(c[0] == v for c in mano) for v in {c[0] for c in mano}), reverse=True)
            ranghi = sorted(self._rango(c) for c in mano)
            colore = len(mano) == 5 and len({c[1] for c in mano}) == 1
            reale = ranghi == [1, 10, 11, 12, 13]
            scala = len(mano) == 5 and len(set(ranghi)) == 5 and (ranghi[4] - ranghi[0] == 4 or reale)
            if scala and colore:
                totale += 100 if reale else 75
            elif quante[:1] == [4]:
                totale += 50
            elif quante[:2] == [3, 2]:
                totale += 25
            elif colore:
                totale += 20
            elif scala:
                totale += 15
            elif quante[:1] == [3]:
                totale += 10
            elif quante[:2] == [2, 2]:
                totale += 5
            elif quante[:1] == [2]:
                totale += 2
        return totale

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.griglia))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: punti_poker(griglia:200d)."""
        return max(0, self.SOGLIA - self._punti_poker(self.griglia))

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
    engine = GameEngine(game_class=PokerWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Poker_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 265, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 1.09)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── griglia (griglia) ──
    _griglia_x0 = margin_x + int((41 - BB_X) * _sx)
    _griglia_y0 = margin_y + int((12 - BB_Y) * _sy)
    _griglia_w, _griglia_h = int(236 * _sc), int(284 * _sc)
    _griglia_nc = 5   # pile per riga
    _griglia_dx, _griglia_dy = max(_griglia_w // _griglia_nc, CARD_W + 4), 0
    _griglia_dr = max(_griglia_h // 5, CARD_H + 4)   # passo tra le righe
    griglia_raw = data.get("griglia", [])
    _griglia_lst = griglia_raw if isinstance(griglia_raw, list) else []
    for _ci in range(25):
        _col = _griglia_lst[_ci] if _ci < len(_griglia_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _griglia_x0 + (_ci % _griglia_nc) * _griglia_dx,
            "y":          _griglia_y0 + (_ci // _griglia_nc) * _griglia_dr + _ci * _griglia_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── scarti (pila_coperta) ──
    _scarti_x0 = margin_x + int((12 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((314 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(53 * _sc)
    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0
    _scarti_nc, _scarti_dr = 5, 0   # una sola fila
    scarti_raw = data.get("scarti", [])
    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []
    _scarti_top = _scarti_lst[-1] if _scarti_lst else None
    nodi.append({
        "carta":      "##" if _scarti_lst else None,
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina prevede 5 colonne da 5 carte e combinazioni lasciate al caso: si intende che le 25 carte vengano distribuite nell'ordine del mazzo, senza scelta del posto (a differenza di Poker Squares). Il gioco è quindi deterministico (D_) e senza mosse.", "Le carte rimanenti vanno in una pila di scarti fuori dal gioco, non contata tra le carte del tavolo.", "La pagina dà due tabelle di punteggio (inglese e americana) senza sceglierne una: si assume l'americana. La soglia 200 di punti_poker è presa dal gioco esistente Poker Squares, perché la pagina non indica una soglia di vittoria.", "La pagina non dice se «scala reale massima» (con Asso alto) e «scala reale» abbiano valori diversi nel punteggio all'inglese (30 e 30) e in quello all'americana (100 e 75); si assume la tabella così com'è."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del poker.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 25 posti in quadrato 5×5, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 27 carte, che non si usano.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: nessuna: conta solo la distribuzione.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: si valutano come mani di poker le 5 righe, le 5 colonne e le 2 diagonali; scala reale massima 100 punti, scala reale 75, poker 50, full 25, colore 20, scala 15, tris 10, doppia coppia 5, coppia 2.\n\n4. Condizione di vittoria\n- Vittoria: le 12 mani danno almeno 200 punti.\n- Sconfitta: i punti sono meno di 200.\n- Risultato: punti che mancano a 200 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si usa il punteggio americano; la soglia di 200 punti è scelta dal programma.\n- Regole non applicate: il punteggio all'inglese e il confronto dei punti fra più giocatori.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del poker.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 25 posti in quadrato 5×5, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 27 carte, che non si usano.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: nessuna: conta solo la distribuzione.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: si valutano come mani di poker le 5 righe, le 5 colonne e le 2 diagonali; scala reale massima 100 punti, scala reale 75, poker 50, full 25, colore 20, scala 15, tris 10, doppia coppia 5, coppia 2.\n\n4. Condizione di vittoria\n- Vittoria: le 12 mani danno almeno 200 punti.\n- Sconfitta: i punti sono meno di 200.\n- Risultato: punti che mancano a 200 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si usa il punteggio americano; la soglia di 200 punti è scelta dal programma.\n- Regole non applicate: il punteggio all'inglese e il confronto dei punti fra più giocatori.", "fonte": "testo incollato a mano", "regole_non_esprimibili": ["La scelta tra punteggio all'inglese e all'americana: il formato usa una sola tabella.", "Il confronto dei punti tra più giocatori o più mazzi, citato nelle osservazioni, non è simulato."], "titolo": "Poker (Dossena)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La pagina non dice se «scala reale massima» (con Asso alto) e «scala reale» abbiano valori diversi nel punteggio all'inglese (30 e 30) e in quello all'americana (100 e 75); si assume la tabella così com'è.", "La pagina prevede 5 colonne da 5 carte e combinazioni lasciate al caso: si intende che le 25 carte vengano distribuite nell'ordine del mazzo, senza scelta del posto (a differenza di Poker Squares). Il gioco è quindi deterministico (D_) e senza mosse.", "Le carte rimanenti vanno in una pila di scarti fuori dal gioco, non contata tra le carte del tavolo."]}, "builder_originale": null, "designer": [{"h": 284, "label": "Griglia 5×5", "nome": "griglia", "props": {"n": 25, "n_cols": 5, "n_rows": 5, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 236, "x": 41, "y": 12}, {"h": 53, "label": "Scarti", "nome": "scarti", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 314}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "griglia"}, {"carte": 27, "coperte": "tutte", "schema": "resto", "zona": "scarti"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Punti mancanti", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: quello del poker.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 25 posti in quadrato 5×5, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 27 carte, che non si usano.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: nessuna: conta solo la distribuzione.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: si valutano come mani di poker le 5 righe, le 5 colonne e le 2 diagonali; scala reale massima 100 punti, scala reale 75, poker 50, full 25, colore 20, scala 15, tris 10, doppia coppia 5, coppia 2.\n\n4. Condizione di vittoria\n- Vittoria: le 12 mani danno almeno 200 punti.\n- Sconfitta: i punti sono meno di 200.\n- Risultato: punti che mancano a 200 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si usa il punteggio americano; la soglia di 200 punti è scelta dal programma.\n- Regole non applicate: il punteggio all'inglese e il confronto dei punti fra più giocatori.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Poker_wiz", "risultato": "punti_poker(griglia:200d)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Obiettivo raggiunto", "vit_val": "0"}, "mosse": [], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Griglia 5×5", "n": 25, "nome": "griglia", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Scarti", "nome": "scarti", "tipo": "pila_coperta"}]}
