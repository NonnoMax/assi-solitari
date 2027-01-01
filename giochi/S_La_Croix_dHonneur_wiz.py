from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_La_Croix_dHonneur_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che i valori siano uguali.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una croce di 8 raggi, con una carta interna e una esterna ciascuno (16 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 36 carte coperte.\n"
        "- Altre zone: scarti, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: le carte interne dei raggi e la cima degli scarti.\n"
        "- Eliminazioni: la cima degli scarti con una carta interna dello stesso valore; finiti tallone e scarti, anche due carte interne dello stesso valore.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: tolta la carta interna, quella esterna prende il suo posto; un raggio vuoto si può riempire con la cima degli scarti quando non ci sono altre mosse.\n"
        "- Uso del tallone: si girano sugli scarti tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: finito il tallone, riempire i raggi vuoti non è obbligatorio.\n"
        "- Regole non applicate: non applicabile."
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
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Scarti"
            },
            {
                "nome": "croce",
                "tipo": "griglia",
                "etichetta": "Croce",
                "n": 8,
                "disposizione": "stella:1"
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
    "id": "analizzatore/S_La_Croix_dHonneur_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class LaCroixDHonneurWiz:
    """Logica di una singola partita a S_La_Croix_dHonneur_wiz."""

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
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.croce: list = [[] for _ in range(8)]  # 8 pile
        self.rimaste: int = 0  # contatore
        self._uscite: list = []  # carte uscite dal gioco (eliminate)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # croce: per_pila (2)
        for _i in range(len(self.croce)):
            self.croce[_i].extend(_carte[_pos:_pos + 2])
            _pos += 2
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
                    "type": "s_la_croix_dhonneur_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "croce": [list(c) for c in getattr(self, "croce", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA coppia_scarti        pozzo(pozzo) -> ogni_pila(zona)(croce)  SE stesso_valore  EFF elimina_coppia
    # MOSSA gira                 tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
    # MOSSA riempi               pozzo(pozzo) -> ogni_pila(zona)(croce)  SE zona_vuota e nessuna_altra_mossa  EFF nessuno
    # MOSSA coppia_croce         coppia(zona)(croce) -> fuori_gioco()  SE stesso_valore  EFF nessuno
    # MOSSA riempi_finale        pozzo(pozzo) -> ogni_pila(zona)(croce)  SE zona_vuota  EFF nessuno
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

    def _mosse_coppia_scarti(self, stato) -> list:
        """Mosse legali: coppia_scarti - pozzo(pozzo) -> ogni_pila(zona)(croce) se stesso_valore"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.croce))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[0] == _a_carta[0]:
                    mosse.append(('coppia_scarti', _i_da, _k, _i_a))
        return mosse

    def _applica_coppia_scarti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.croce[_i_a]
        _carte.append(_pila_a.pop())   # esce anche la carta su cui va
        self._uscite.extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('gira', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_gira(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            self._giri_gira += 1
        return stato

    def _mosse_riempi(self, stato) -> list:
        """Mosse legali: riempi - pozzo(pozzo) -> ogni_pila(zona)(croce) se zona_vuota e nessuna_altra_mossa"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.croce))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (True):
                    mosse.append(('riempi', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.croce[_i_a].extend(_carte)
        return stato

    def _mosse_coppia_croce(self, stato) -> list:
        """Mosse legali: coppia_croce - coppia(croce) fuori dal gioco se stesso_valore"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.croce):
            if _p:
                _libere.append((('croce', _i, -1), _p[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][0], []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if len({_c[0] for _c in _g}) == 1:
                        mosse.append(('coppia_croce', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_croce(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self._uscite.append(_pila.pop(_pos))
        return stato

    def _ammesse_coppia_croce(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_riempi_finale(self, stato) -> list:
        """Mosse legali: riempi_finale - pozzo(pozzo) -> ogni_pila(zona)(croce) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.croce))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_finale', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_finale(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.croce[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi_finale(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_coppia_scarti(stato)
        mosse += self._mosse_gira(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_riempi(stato)
        mosse += self._ammesse_coppia_croce(self._mosse_coppia_croce(stato))
        mosse += self._ammesse_riempi_finale(self._mosse_riempi_finale(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'coppia_scarti':
            stato = self._applica_coppia_scarti(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        elif tipo == 'riempi':
            stato = self._applica_riempi(stato, mossa)
        elif tipo == 'coppia_croce':
            stato = self._applica_coppia_croce(stato, mossa)
        elif tipo == 'riempi_finale':
            stato = self._applica_riempi_finale(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'croce': [list(_p) for _p in self.croce],
            'rimaste': self.rimaste,
            '_uscite': list(self._uscite),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.croce = [list(_p) for _p in salvato['croce']]
        self.rimaste = salvato['rimaste']
        self._uscite = list(salvato['_uscite'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.croce)), self.rimaste, tuple(self._uscite),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self._uscite))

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
            if self._carte_rimaste() <= 0:  # vittoria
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
    engine = GameEngine(game_class=LaCroixDHonneurWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_La_Croix_dHonneur_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 297, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.22), max(_sc, 0.75)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── stella: anelli concentrici fino all'anello 1 (core/geometria.py) ──
    from core.geometria import stella_in_rettangolo as _stella, misura_stella as _misura_stella
    _stella_x0 = margin_x + int((71 - BB_X) * _sx)
    _stella_y0 = margin_y + int((12 - BB_Y) * _sy)
    _stella_w, _stella_h = int(192 * _sc), int(356 * _sc)
    # la stella non si schiaccia: almeno le carte affiancate con il loro spazio
    _stella_w, _stella_h = (max(_stella_w, int(_misura_stella(1, CARD_W, CARD_H)[0])),
                            max(_stella_h, int(_misura_stella(1, CARD_W, CARD_H)[1])))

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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((108 - BB_Y) * _sy)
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

    # ── croce (griglia) ──
    _croce_x0 = margin_x + int((71 - BB_X) * _sx)
    _croce_y0 = margin_y + int((12 - BB_Y) * _sy)
    _croce_w, _croce_h = int(192 * _sc), int(356 * _sc)
    _croce_nc = 4   # pile per riga
    _croce_dx, _croce_dy = max(_croce_w // _croce_nc, CARD_W + 4), 0
    _croce_dr = max(_croce_h // 3, CARD_H + 4)   # passo tra le righe
    croce_raw = data.get("croce", [])
    _croce_lst = croce_raw if isinstance(croce_raw, list) else []
    _croce_cop = data.get("croce_coperte", [0] * len(_croce_lst))
    for _ci, (_x, _y) in enumerate(_stella(1, 8, 1,
                                           _stella_x0, _stella_y0, _stella_w, _stella_h,
                                           CARD_W, CARD_H)):
        _pila = _croce_lst[_ci] if _ci < len(_croce_lst) else []
        _nc   = _croce_cop[_ci] if isinstance(_croce_cop, list) and _ci < len(_croce_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((269 - BB_X) * _sx)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Mazzo da 52 carte: la pagina dice solo «un mazzo», e la categoria è quella dei solitari a un mazzo.", "Ogni raggio è una pila di 2 carte: quella in cima è la carta interna, quella sotto la corrispondente esterna. Così la sostituzione è immediata e automatica.", "Anche le carte esterne sono scoperte (la pagina non lo dice).", "Dal tallone si gira una carta alla volta negli scarti, e si può girare anche se c'è una coppia disponibile (la pagina non lo dice).", "«Not all however» è inteso così: nella seconda fase non è obbligatorio riempire tutti i posti vuoti.", "Nella seconda fase un posto vuoto si riempie solo con la carta in cima agli scarti.", "Nella terza fase i posti vuoti restano vuoti e si accoppiano le carte in cima ai raggi.", "Sconfitta quando non ci sono più mosse (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una croce di 8 raggi, con una carta interna e una esterna ciascuno (16 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: scarti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: le carte interne dei raggi e la cima degli scarti.\n- Eliminazioni: la cima degli scarti con una carta interna dello stesso valore; finiti tallone e scarti, anche due carte interne dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: tolta la carta interna, quella esterna prende il suo posto; un raggio vuoto si può riempire con la cima degli scarti quando non ci sono altre mosse.\n- Uso del tallone: si girano sugli scarti tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: finito il tallone, riempire i raggi vuoti non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una croce di 8 raggi, con una carta interna e una esterna ciascuno (16 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: scarti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: le carte interne dei raggi e la cima degli scarti.\n- Eliminazioni: la cima degli scarti con una carta interna dello stesso valore; finiti tallone e scarti, anche due carte interne dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: tolta la carta interna, quella esterna prende il suo posto; un raggio vuoto si può riempire con la cima degli scarti quando non ci sono altre mosse.\n- Uso del tallone: si girano sugli scarti tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: finito il tallone, riempire i raggi vuoti non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/La_Croix_d%27Honneur", "regole_non_esprimibili": [], "titolo": "La Croix d'Honneur", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Nella seconda fase un posto vuoto si riempie solo con la carta in cima agli scarti.", "modifiche": [["cp", "riempi_finale", "riempi_finale_dal_tallone", {"da": "cima(zona)", "da_zona": "tallone"}]], "frasi": [["Nella seconda fase un posto vuoto si riempie solo con la carta in cima agli scarti.", "Risposta «No»: un posto vuoto si riempie anche dal tallone."]]}, {"assunzione": "Dal tallone si gira una carta alla volta negli scarti, e si può girare anche se c'è una coppia disponibile (la pagina non lo dice).", "modifiche": [["q", "gira", "ripiego"]], "frasi": [["Dal tallone si gira una carta alla volta negli scarti, e si può girare anche se c'è una coppia disponibile (la pagina non lo dice).", "Risposta «No»: non si gira dal tallone finché ci sono altre mosse."]]}, {"assunzione": "Anche le carte esterne sono scoperte (la pagina non lo dice).", "modifiche": [["d", "croce", {"coperte": "tranne_ultima"}]], "frasi": [["Anche le carte esterne sono scoperte (la pagina non lo dice).", "Risposta «No»: le carte esterne sono coperte."]]}], "note": ["Ogni raggio è una pila di 2 carte: quella in cima è la carta interna, quella sotto la corrispondente esterna. Così la sostituzione è immediata e automatica.", "Sconfitta quando non ci sono più mosse (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Scarti", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 108}, {"h": 356, "label": "Croce", "nome": "croce", "props": {"disposizione": "stella:1", "n": 8, "n_cols": 4, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 192, "x": 71, "y": 12}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 269, "y": 12}], "distrib": [{"carte": 2, "coperte": "nessuna", "schema": "per_pila", "zona": "croce"}, {"carte": 36, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una croce di 8 raggi, con una carta interna e una esterna ciascuno (16 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: scarti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: le carte interne dei raggi e la cima degli scarti.\n- Eliminazioni: la cima degli scarti con una carta interna dello stesso valore; finiti tallone e scarti, anche due carte interne dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: tolta la carta interna, quella esterna prende il suo posto; un raggio vuoto si può riempire con la cima degli scarti quando non ci sono altre mosse.\n- Uso del tallone: si girano sugli scarti tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: finito il tallone, riempire i raggi vuoti non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_La_Croix_dHonneur_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "croce", "condizione": "stesso_valore", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "elimina_coppia", "nome": "coppia_scarti", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": "1"}, {"a": "ogni_pila(zona)", "a_zona": "croce", "condizione": "zona_vuota", "condizione2": "nessuna_altra_mossa", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "riempi", "op": "e", "param": ""}, {"a": "fuori_gioco", "a_zona": "", "condizione": "stesso_valore", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "croce", "effetto": "nessuno", "nome": "coppia_croce", "op": "", "param": "| vuote:tallone+pozzo"}, {"a": "ogni_pila(zona)", "a_zona": "croce", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "riempi_finale", "op": "", "param": "| vuote:tallone"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Scarti", "nome": "pozzo", "tipo": "pila"}, {"disposizione": "stella:1", "etichetta": "Croce", "n": 8, "nome": "croce", "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
