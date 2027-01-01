from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Royal_Flush_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: contano solo le carte del poker reale: Asso, 10, Fante, Donna e Re di un seme.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 5 pile, due da 11 e tre da 10 carte (52 in tutto).\n"
        "- Carte coperte: tutte.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: carte messe da parte, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: si guardano le pile dalla cima, una dopo l'altra.\n"
        "- Eliminazioni: le carte sopra la prima del poker reale trovata in una pila; se in una pila non ce n'è, tutta la pila.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: la prima carta del poker reale trovata decide il seme; poi le pile si raccolgono in ordine inverso e si ridistribuiscono senza mescolare in 4 pile, poi 3, 2 e infine 1, ripetendo ogni volta la ricerca.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: nell'ultima pila restano solo le 5 carte del poker reale.\n"
        "- Sconfitta: nell'ultima pila restano altre carte.\n"
        "- Risultato: carte rimaste oltre le 5 del poker reale (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie.\n"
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
                "nome": "pile",
                "tipo": "colonne",
                "etichetta": "Pile",
                "n": 5
            },
            {
                "nome": "scartate",
                "tipo": "scarti",
                "etichetta": "Carte messe da parte"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Royal_Flush_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class RoyalFlushWiz:
    """Logica di una singola partita a D_Royal_Flush_wiz."""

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
        self.pile: list = [[] for _ in range(5)]  # 5 pile
        self.scartate: list = []  # pila singola (carte uscite dal gioco)
        self._tolte = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._reale = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._cercata = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # pile: a_giro (52)
        for _i in range(52):  # una carta per pila, a giro
            self.pile[_i % len(self.pile)].append(_carte[_pos + _i])
        _pos += 52
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "d_royal_flush_wiz",
                    "data": {
                        "pile": [list(c) for c in getattr(self, "pile", [])],
                        "scartate": list(getattr(self, "scartate", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA cerca                tutta(zona)(pile) -> fuori_gioco(scartate)  SE sempre  PAR 1+10+J+Q+K  EFF cerca_reale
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

    def _mosse_cerca(self, stato) -> list:
        """Mosse legali: cerca - la ricerca nella prossima pila di pile"""
        return [('cerca', None, 0, self._cercata)] if self._tolte < len(self.pile) else []

    def _applica_cerca(self, stato, mossa):
        quante = len(self.pile) - self._tolte
        while True:
            p = self.pile[self._cercata]  # girata la pila, in cima c'è la prima carta data (indice 0)
            j = next((k for k, c in enumerate(p) if c[0] in ('1', '10', 'J', 'Q', 'K')
                      and self._reale in (0, c[1])), len(p))
            if j < len(p):
                self._reale = p[j][1]  # la prima trovata fissa il seme
            self.scartate += p[:j]
            del p[:j]
            self._cercata += 1
            if self._cercata == quante:  # finito il giro
                self._cercata = 0
                self._tolte += 1
                if quante > 1:  # raccolte le pile (l'ultima sopra), si ridanno dall'alto in una di meno
                    mazzo = [c for p in self.pile for c in p]
                    for p in self.pile:
                        p.clear()
                    for k, c in enumerate(reversed(mazzo)):
                        self.pile[k % (quante - 1)].append(c)
                break
            if j:  # questa pila ha scartato carte: la mossa finisce qui
                break
        return stato

    def _suggerimento(self) -> str:
        """Che cosa fa la prossima mossa (riga di stato della partita a mano)."""
        if self._tolte >= len(self.pile):
            return ''
        quante = len(self.pile) - self._tolte
        reale, i = self._reale, self._cercata
        while i < quante:  # la pila che scarterà davvero: quelle senza scarti si saltano
            p = self.pile[i]
            j = next((k for k, c in enumerate(p) if c[0] in ('1', '10', 'J', 'Q', 'K')
                      and reale in (0, c[1])), len(p))
            if j < len(p):
                reale = p[j][1]
            if j:
                break
            i += 1
        seme = ({'c': '♥', 'q': '♦', 'f': '♣', 'p': '♠'}.get(self._reale, self._reale)
                if self._reale else 'non ancora scelto (lo fissa la prima carta trovata)')
        if i == quante:
            fa = ('si raccolgono le pile e si ridanno in ' + str(quante - 1)) if quante > 1 \
                else 'la ricerca è finita'
            return (f'Giro con {quante} {"pile" if quante > 1 else "pila"}: nelle pile rimaste non c\'è niente da scartare, '
                    f'{fa} (doppio clic o pulsante). Seme del poker reale: {seme}.')
        return (f'Giro con {quante} {"pile" if quante > 1 else "pila"}: tocca alla pila {i + 1} da sinistra, si scartano '
                f'dall\'alto le carte prima della prima tra A, 10, J, Q, K del seme del poker '
                f'reale (doppio clic sulla pila o pulsante). Seme del poker reale: {seme}.')

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_cerca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'cerca':
            stato = self._applica_cerca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'pile': [list(_p) for _p in self.pile],
            'scartate': list(self.scartate),
            '_tolte': self._tolte,
            '_reale': self._reale,
            '_cercata': self._cercata,
        }

    def _ripristina(self, salvato: dict):
        self.pile = [list(_p) for _p in salvato['pile']]
        self.scartate = list(salvato['scartate'])
        self._tolte = salvato['_tolte']
        self._reale = salvato['_reale']
        self._cercata = salvato['_cercata']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.pile)), tuple(self.scartate),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scartate))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(pile) - 5."""
        return max(0, sum(len(_p) for _p in self.pile) - 5)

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
    engine = GameEngine(game_class=RoyalFlushWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Royal_Flush_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 101, 296, 249
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - (CARD_H + 24) * 1) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── pile (colonne) ──
    _pile_x0 = margin_x + int((12 - BB_X) * _sx)
    _pile_y0 = margin_y + int((101 - BB_Y) * _sy)
    _pile_w, _pile_h = int(296 * _sc), int(249 * _sc)
    _pile_dx, _pile_dy = max(_pile_w // 5, CARD_W + 4), 0
    _pile_nc, _pile_dr = 5, 0   # una sola fila
    pile_raw = data.get("pile", [])
    _pile_lst = pile_raw if isinstance(pile_raw, list) else []
    _pile_cop = data.get("pile_coperte", [0] * len(_pile_lst))
    _pile_sot = data.get("pile_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(5):
        _col = _pile_lst[_ci] if _ci < len(_pile_lst) else []
        _nc  = _pile_cop[_ci] if _ci < len(_pile_cop) else 0
        _ns  = _pile_sot[_ci] if _ci < len(_pile_sot) else 0
        _x   = _pile_x0 + (_ci % _pile_nc) * _pile_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _pile_y0 + (_ci // _pile_nc) * _pile_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _pile_y0 + (_ci // _pile_nc) * _pile_dr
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

    # ── scartate (scarti) ──
    _scartate_x0, _scartate_y0 = margin_x + 0 * col_w, _y_auto
    _scartate_w, _scartate_h = 5 * col_w, CARD_H
    _scartate_dx, _scartate_dy = col_w, 0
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La prima distribuzione (5 pile: 11, 11, 10, 10, 10) è codificata con lo schema «a_giro», che dà esattamente questi conteggi.", "Risultato «carte rimaste - 5»: la pagina non dice che cosa misura il risultato; si usa il numero di carte oltre le 5 del poker reale.", "La pila girata ha in cima la prima carta che vi è stata data; dopo la ricerca si rigira coperta.", "Raccolte le pile, l'ultima finisce sopra le altre e si ridistribuisce dall'alto, una carta per pila."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: contano solo le carte del poker reale: Asso, 10, Fante, Donna e Re di un seme.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile, due da 11 e tre da 10 carte (52 in tutto).\n- Carte coperte: tutte.\n- Tallone: non applicabile.\n- Altre zone: carte messe da parte, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: si guardano le pile dalla cima, una dopo l'altra.\n- Eliminazioni: le carte sopra la prima del poker reale trovata in una pila; se in una pila non ce n'è, tutta la pila.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la prima carta del poker reale trovata decide il seme; poi le pile si raccolgono in ordine inverso e si ridistribuiscono senza mescolare in 4 pile, poi 3, 2 e infine 1, ripetendo ogni volta la ricerca.\n\n4. Condizione di vittoria\n- Vittoria: nell'ultima pila restano solo le 5 carte del poker reale.\n- Sconfitta: nell'ultima pila restano altre carte.\n- Risultato: carte rimaste oltre le 5 del poker reale (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: contano solo le carte del poker reale: Asso, 10, Fante, Donna e Re di un seme.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile, due da 11 e tre da 10 carte (52 in tutto).\n- Carte coperte: tutte.\n- Tallone: non applicabile.\n- Altre zone: carte messe da parte, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: si guardano le pile dalla cima, una dopo l'altra.\n- Eliminazioni: le carte sopra la prima del poker reale trovata in una pila; se in una pila non ce n'è, tutta la pila.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la prima carta del poker reale trovata decide il seme; poi le pile si raccolgono in ordine inverso e si ridistribuiscono senza mescolare in 4 pile, poi 3, 2 e infine 1, ripetendo ogni volta la ricerca.\n\n4. Condizione di vittoria\n- Vittoria: nell'ultima pila restano solo le 5 carte del poker reale.\n- Sconfitta: nell'ultima pila restano altre carte.\n- Risultato: carte rimaste oltre le 5 del poker reale (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Royal_Flush_%28game%29", "regole_non_esprimibili": [], "titolo": "Royal Flush", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La pila girata ha in cima la prima carta che vi è stata data; dopo la ricerca si rigira coperta.", "La prima distribuzione (5 pile: 11, 11, 10, 10, 10) è codificata con lo schema «a_giro», che dà esattamente questi conteggi.", "Risultato «carte rimaste - 5»: la pagina non dice che cosa misura il risultato; si usa il numero di carte oltre le 5 del poker reale."]}, "builder_originale": {"codice": "def build_d_royal_flush_wiz(zona, width, height):\n    \"\"\"Builder layout per D_Royal_Flush_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 101, 296, 249\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - (CARD_H + 24) * 1) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.0), max(_sc, 0.0)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── pile (colonne) ──\n    _pile_x0 = margin_x + int((12 - BB_X) * _sx)\n    _pile_y0 = margin_y + int((101 - BB_Y) * _sy)\n    _pile_w, _pile_h = int(296 * _sc), int(249 * _sc)\n    _pile_dx, _pile_dy = max(_pile_w // 5, CARD_W + 4), 0\n    _pile_nc, _pile_dr = 5, 0   # una sola fila\n    pile_raw = data.get(\"pile\", [])\n    _pile_lst = pile_raw if isinstance(pile_raw, list) else []\n    _pile_cop = data.get(\"pile_coperte\", [0] * len(_pile_lst))\n    _pile_sot = data.get(\"pile_scoperte_sotto\", [])   # scoperte posate sotto le coperte\n    for _ci in range(5):\n        _col = _pile_lst[_ci] if _ci < len(_pile_lst) else []\n        _nc  = _pile_cop[_ci] if _ci < len(_pile_cop) else 0\n        _ns  = _pile_sot[_ci] if _ci < len(_pile_sot) else 0\n        _x   = _pile_x0 + (_ci % _pile_nc) * _pile_dx\n        if not _col:\n            nodi.append({\"carta\": None, \"x\": _x, \"y\": _pile_y0 + (_ci // _pile_nc) * _pile_dr, \"visibile\": True,\n                         \"cliccabile\": False, \"vuoto\": True, \"depth\": 0})\n        _y = _pile_y0 + (_ci // _pile_nc) * _pile_dr\n        for _k, _carta in enumerate(_col):\n            _coperta = _ns <= _k < _nc\n            nodi.append({\n                \"carta\":      \"##\" if _coperta else _carta,\n                \"x\":          _x,\n                \"y\":          _y,\n                \"visibile\":   True,\n                \"cliccabile\": True,\n                \"vuoto\":      False,\n                \"depth\":      _k,\n                \"carte\":      len(_col) if _k == len(_col) - 1 else 0,\n            })\n            _y += 8 if _coperta else 40   # il valore della carta resta leggibile\n\n    # ── scartate (scarti) ──\n    _scartate_x0, _scartate_y0 = margin_x + 0 * col_w, _y_auto\n    _scartate_w, _scartate_h = 5 * col_w, CARD_H\n    _scartate_dx, _scartate_dy = col_w, 0\n    _scartate_nc, _scartate_dr = 5, 0   # una sola fila\n    scartate_raw = data.get(\"scartate\", [])\n    _scartate_lst = scartate_raw if isinstance(scartate_raw, list) else []\n    _scartate_top = _scartate_lst[-1] if _scartate_lst else None\n    nodi.append({\n        \"carta\":      _scartate_top,\n        \"x\":          _scartate_x0,\n        \"y\":          _scartate_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _scartate_top is None,\n        \"depth\":      len(_scartate_lst),\n        \"carte\":      len(_scartate_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_d_royal_flush_wiz"}, "designer": [{"h": 249, "label": "Pile", "nome": "pile", "props": {"n": 5, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 101}], "distrib": [{"carte": 52, "coperte": "nessuna", "schema": "a_giro", "zona": "pile"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: contano solo le carte del poker reale: Asso, 10, Fante, Donna e Re di un seme.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile, due da 11 e tre da 10 carte (52 in tutto).\n- Carte coperte: tutte.\n- Tallone: non applicabile.\n- Altre zone: carte messe da parte, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: si guardano le pile dalla cima, una dopo l'altra.\n- Eliminazioni: le carte sopra la prima del poker reale trovata in una pila; se in una pila non ce n'è, tutta la pila.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la prima carta del poker reale trovata decide il seme; poi le pile si raccolgono in ordine inverso e si ridistribuiscono senza mescolare in 4 pile, poi 3, 2 e infine 1, ripetendo ogni volta la ricerca.\n\n4. Condizione di vittoria\n- Vittoria: nell'ultima pila restano solo le 5 carte del poker reale.\n- Sconfitta: nell'ultima pila restano altre carte.\n- Risultato: carte rimaste oltre le 5 del poker reale (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Royal_Flush_wiz", "risultato": "carte_in(pile) - 5", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scartate", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "pile", "effetto": "cerca_reale", "nome": "cerca", "op": "", "param": "1+10+J+Q+K"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Pile", "n": 5, "nome": "pile", "tipo": "colonne"}, {"etichetta": "Carte messe da parte", "nome": "scartate", "tipo": "scarti"}]}
