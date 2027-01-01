from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Pyramid_Golf_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 23 carte coperte.\n"
        "- Altre zone: pila degli scarti, con una carta.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle della piramide non coperte da carte della fila sotto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: sugli scarti, su una carta che vale uno in più o in meno, di qualsiasi seme; sul Re non va niente.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: si gira una carta alla volta sugli scarti, solo quando non ci sono altre mosse.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: la piramide è vuota.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste nella piramide (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: Asso e Re non sono vicini.\n"
        "- Regole non applicate: il punteggio su nove buche e quello negativo per le carte rimaste nel tallone; rimescolare quando la distribuzione è senza speranza."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "nome": "piramide",
                "tipo": "piramide",
                "etichetta": "Piramide"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Scarti"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Pyramid_Golf_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PyramidGolfWiz:
    """Logica di una singola partita a S_Pyramid_Golf_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi
        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone
        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.piramide: list = []  # lista di liste [piramide]
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # piramide: piramide (7)
        for _r in range(1, 7 + 1):  # riga _r con _r carte
            self.piramide.append(list(_carte[_pos:_pos + _r]))
            _pos += _r
        # pozzo: n_carte (1)
        self.pozzo.extend(_carte[_pos:_pos + 1])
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
                    "type": "s_pyramid_golf_wiz",
                    "data": {
                        "piramide": [list(riga) for riga in getattr(self, "piramide", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA gioca                esposta(zona)(piramide) -> cima(zona)(pozzo)  SE costruzione  PAR su_o_giu,non_su:K  EFF segna_vuoto
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE nessuna_altra_mossa  PAR 1  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(piramide)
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

    @staticmethod
    def _libera_piramide(piramide, r, c) -> bool:
        # Libera: nell'ultima riga, o con i due posti sotto (r+1, c) e (r+1, c+1) vuoti.
        if r + 1 >= len(piramide):
            return True
        sotto = piramide[r + 1]
        return sotto[c] is None and sotto[c + 1] is None

    def _mosse_gioca(self, stato) -> list:
        """Mosse legali: gioca - esposta(zona)(piramide) -> cima(zona)(pozzo)"""
        mosse = []
        _sorgenti = [(_r, _riga, _c) for _r, _riga in enumerate(self.piramide)
                     for _c in range(len(_riga))
                     if _riga[_c] is not None and self._libera_piramide(self.piramide, _r, _c)]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.pozzo)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1 and _a_carta[0] != 'K':
                    mosse.append(('gioca', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_gioca(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.piramide[_i_da]
        _carte = [_pila_da[_j]]
        _pila_da[_j] = None  # il posto resta vuoto: si liberano le carte sopra
        self.pozzo.extend(_carte)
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

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_gioca(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'gioca':
            stato = self._applica_gioca(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'piramide': [list(_p) for _p in self.piramide],
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
        }

    def _ripristina(self, salvato: dict):
        self.piramide = [list(_p) for _p in salvato['piramide']]
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.piramide)), tuple(self.tallone), tuple(self.pozzo),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(piramide)."""
        return sum(_c is not None for _r in self.piramide for _c in _r)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (all(_c is None for _r in self.piramide for _c in _r)) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato()

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return len(self.tallone)

    def _valuta(self, profondita: int, viste: set, memo: dict) -> int:
        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""
        chiave = (self._chiave_posizione(), profondita)
        if chiave in memo:
            return memo[chiave]
        migliore = self._punteggio()
        if profondita > 0 and self._risultato() > 0:
            salvato = self._salva()
            for mossa in self._mosse_da_stato(None):
                self._applica_mossa(None, mossa)
                k = self._chiave_posizione()
                if k not in viste:
                    viste.add(k)
                    migliore = max(migliore, self._valuta(profondita - 1, viste, memo))
                    viste.discard(k)
                self._ripristina(salvato)
        memo[chiave] = migliore
        return migliore

    def _piu_vicina(self, mosse: list, valore: int, viste: set, memo: dict):
        """Tra mosse che valgono `valore`, quella che lo raggiunge in meno mosse
        (a parità la prima). Senza, un miglioramento che resta a portata qualunque
        cosa si faccia viene rimandato per sempre: vince sempre la prima mossa."""
        salvato = self._salva()
        scelta, distanza = mosse[0], None
        for mossa in mosse:
            self._applica_mossa(None, mossa)
            chiave = self._chiave_posizione()
            viste.add(chiave)
            d = next((d for d in range(self.LOOKAHEAD)
                      if self._valuta(d, viste, memo) >= valore), self.LOOKAHEAD)
            viste.discard(chiave)
            self._ripristina(salvato)
            if distanza is None or d < distanza:
                scelta, distanza = mossa, d
        return scelta

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP
        memo = {}  # valutazioni del look-ahead, valide per tutta la partita
        record, stallo = self._punteggio(), 0  # miglior punteggio e mosse senza migliorarlo

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if all(_c is None for _r in self.piramide for _c in _r):  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta con look-ahead: per ogni mossa che porta a una posizione
            # mai vista, il miglior punteggio raggiungibile in LOOKAHEAD mosse.
            # A parità vince la prima nell'ordine delle regole. Se nessuna
            # mossa porta a una posizione nuova la partita è bloccata.
            # Da PESCA_DOPO mosse senza un nuovo record: se una mossa supera il
            # record ci si va per la strada più corta; se si è fermi si pesca dal
            # tallone (se si può) invece di spostare carte a vuoto.
            # Dopo STALLO mosse senza record la partita è bloccata.
            scelta, valore, pesca = None, None, None
            pari = []  # le mosse che valgono quanto la migliore
            attuale, tallone = self._punteggio(), self._carte_tallone()
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    if pesca is None and self._carte_tallone() != tallone:
                        pesca = mossa
                    viste.add(chiave)
                    v = self._valuta(self.LOOKAHEAD - 1, viste, memo)
                    viste.discard(chiave)
                    if valore is None or v > valore:
                        scelta, valore, pari = mossa, v, []
                    if v == valore:
                        pari.append(mossa)
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
            # fermo: nessuna mossa migliora la posizione o, dopo GIRO_A_VUOTO mosse,
            # nessuna supera il record (si gira tra posizioni che non portano avanti)
            fermo = stallo >= self.PESCA_DOPO and (valore <= attuale or
                                                   (stallo >= self.GIRO_A_VUOTO and valore <= record))
            if stallo >= self.PESCA_DOPO and valore > record and len(pari) > 1:
                scelta = self._piu_vicina(pari, valore, viste, memo)
            if fermo and pesca is not None:
                scelta = pesca
            stato = self._applica_mossa(stato, scelta)
            viste.add(self._chiave_posizione())
            if self._punteggio() > record:
                record, stallo = self._punteggio(), 0
            else:
                stallo += 1
                if stallo >= self.STALLO:
                    break  # si gira a vuoto: partita bloccata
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
    engine = GameEngine(game_class=PyramidGolfWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Pyramid_Golf_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 41, 12, 236, 345
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.6), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── piramide (piramide) ──
    _piramide_x0 = margin_x + int((41 - BB_X) * _sx)
    _piramide_y0 = margin_y + int((12 - BB_Y) * _sy)
    _piramide_w, _piramide_h = int(236 * _sc), int(231 * _sc)
    _piramide_dx, _piramide_dy = max(_piramide_w // 5, CARD_W + 4), 0
    _piramide_nc, _piramide_dr = 5, 0   # una sola fila
    piramide_raw = data.get("piramide", [])
    # -- piramide (piramide): struttura triangolare --
    _piramide_lst = piramide_raw if isinstance(piramide_raw, list) else []
    _piramide_nr = max((len(_r) for _r in _piramide_lst), default=1)   # carte della fila più larga
    _piramide_px = max(CARD_W // 2, min(col_w, (width - _piramide_x0 - margin_x - CARD_W) // max(1, _piramide_nr - 1)))
    _piramide_py = CARD_H // 2
    for _r, _riga in enumerate(_piramide_lst):
        _xr = _piramide_x0 + (_piramide_nr - len(_riga)) * _piramide_px // 2   # fila centrata
        for _c, _carta in enumerate(_riga):
            nodi.append({
                "carta":    _carta if _carta is not None else None,
                "x":        _xr + _c * _piramide_px,
                "y":        _piramide_y0 + _r * _piramide_py,
                "visibile": _carta is not None,
                "vuoto":    _carta is None,
                "riga":     _r,
                "col":      _c,
                "depth":    0,
            })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((100 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((279 - BB_Y) * _sy)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((145 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((279 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(78 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina cita Pyramid Golf (o Escalator) solo nella sezione «Variations», come variante con lo stesso tipo di gioco del Golf e una disposizione iniziale diversa, senza descriverla. Si è scelta la piramide classica di 7 file (28 carte).", "Tutte le carte della piramide sono scoperte, come nel tableau del Golf; la pagina non lo dice per questa variante.", "Come nel Golf, una carta avvia gli scarti: restano 23 carte nel tallone (la pagina non dà i numeri per questa variante).", "Una carta si libera quando sono state tolte entrambe le carte che la coprono (regola usuale delle disposizioni a piramide).", "Valgono le regole base del Golf, senza le varianti facilitanti: niente giro tra Re e Asso, nessun jolly, scarti non vuoti all'inizio e un solo passaggio del tallone.", "Si pesca solo quando nessuna carta della piramide è giocabile, come dice la pagina per il Golf.", "Il risultato conta solo le carte rimaste nella piramide."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 23 carte coperte.\n- Altre zone: pila degli scarti, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sugli scarti, su una carta che vale uno in più o in meno, di qualsiasi seme; sul Re non va niente.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si gira una carta alla volta sugli scarti, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la piramide è vuota.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nella piramide (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini.\n- Regole non applicate: il punteggio su nove buche e quello negativo per le carte rimaste nel tallone; rimescolare quando la distribuzione è senza speranza.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 23 carte coperte.\n- Altre zone: pila degli scarti, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sugli scarti, su una carta che vale uno in più o in meno, di qualsiasi seme; sul Re non va niente.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si gira una carta alla volta sugli scarti, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la piramide è vuota.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nella piramide (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini.\n- Regole non applicate: il punteggio su nove buche e quello negativo per le carte rimaste nel tallone; rimescolare quando la distribuzione è senza speranza.", "fonte": "https://en.wikipedia.org/wiki/Golf_%28patience%29", "regole_non_esprimibili": ["Punteggio negativo per le carte avanzate nel tallone quando la piramide è svuotata.", "Partita su nove distribuzioni («buche») con par di 45 punti.", "Facoltà di rimescolare e ridistribuire se la disposizione iniziale rende impossibile la vittoria."], "titolo": "Pyramid Golf (Escalator)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si pesca solo quando nessuna carta della piramide è giocabile, come dice la pagina per il Golf.", "modifiche": [["m", "pesca", {"condizione": "sempre"}]], "frasi": [["Si pesca solo quando nessuna carta della piramide è giocabile, come dice la pagina per il Golf.", "Risposta «No»: si può pescare in qualsiasi momento."]]}, {"assunzione": "Valgono le regole base del Golf, senza le varianti facilitanti: niente giro tra Re e Asso, nessun jolly, scarti non vuoti all'inizio e un solo passaggio del tallone.", "modifiche": [["m", "pesca", {"effetto": "ricicla_tallone_n"}]], "frasi": [["Valgono le regole base del Golf, senza le varianti facilitanti: niente giro tra Re e Asso, nessun jolly, scarti non vuoti all'inizio e un solo passaggio del tallone.", "Risposta «No»: il pozzo si ribalta due volte."]]}]}, "builder_originale": null, "designer": [{"h": 231, "label": "Piramide", "nome": "piramide", "props": {"n_righe": 4, "tipo_zona": "piramide"}, "tipo": "piramide", "w": 236, "x": 41, "y": 12}, {"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 100, "y": 279}, {"h": 78, "label": "Scarti", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 145, "y": 279}], "distrib": [{"carte": 7, "coperte": "nessuna", "schema": "piramide", "zona": "piramide"}, {"carte": 1, "coperte": "nessuna", "schema": "n_carte", "zona": "pozzo"}, {"carte": 23, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "piramide"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una piramide di 7 file, da 1 a 7 carte (28 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 23 carte coperte.\n- Altre zone: pila degli scarti, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: quelle della piramide non coperte da carte della fila sotto.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sugli scarti, su una carta che vale uno in più o in meno, di qualsiasi seme; sul Re non va niente.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si gira una carta alla volta sugli scarti, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: la piramide è vuota.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nella piramide (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini.\n- Regole non applicate: il punteggio su nove buche e quello negativo per le carte rimaste nel tallone; rimescolare quando la distribuzione è senza speranza.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Pyramid_Golf_wiz", "risultato": "carte_in(piramide)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "pozzo", "condizione": "costruzione", "condizione2": "sempre", "da": "esposta(zona)", "da_zona": "piramide", "effetto": "segna_vuoto", "nome": "gioca", "op": "", "param": "su_o_giu,non_su:K"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Piramide", "nome": "piramide", "tipo": "piramide"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Scarti", "nome": "pozzo", "tipo": "pila"}]}
