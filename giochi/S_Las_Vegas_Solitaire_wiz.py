from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Las_Vegas_Solitaire_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 7 colonne, da 1 a 7 carte (28 in tutto).\n"
        "- Carte coperte: tutte tranne l'ultima di ogni colonna.\n"
        "- Tallone: 24 carte coperte.\n"
        "- Altre zone: pozzo e 4 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna, la cima del pozzo e la cima delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re.\n"
        "- Spostamenti: sulle colonne in discesa a colori alterni.\n"
        "- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n"
        "- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: una carta può tornare dalle basi alle colonne.\n"
        "- Regole non applicate: il punteggio in denaro, che non cambia le mosse."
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
                "nome": "scarti_pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 7
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Las_Vegas_Solitaire_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class LasVegasSolitaireWiz:
    """Logica di una singola partita a S_Las_Vegas_Solitaire_wiz."""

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
        self.scarti_pozzo: list = []  # pila singola
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(7)]  # 7 pile
        self.colonne_coperte: list = [0] * len(self.colonne)  # quante carte coperte in fondo a ogni pila
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: scala (1), coperte: tranne_ultima
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1 + _i])
            _pos += 1 + _i
        self.colonne_coperte = [max(len(_p) - 1, 0) for _p in self.colonne]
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
                    "type": "s_las_vegas_solitaire_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "scarti_pozzo": list(getattr(self, "scarti_pozzo", [])),
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "colonne_coperte": list(self.colonne_coperte),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base         ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF scopri_sotto
    # MOSSA pozzo_base           pozzo(scarti_pozzo) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA sequenza             sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE colore_alterno_scende o re_su_vuota  PAR tutte  EFF scopri_sotto
    # MOSSA pozzo_colonna        pozzo(scarti_pozzo) -> ogni_pila(zona)(colonne)  SE colore_alterno_scende o re_su_vuota  EFF nessuno
    # MOSSA base_colonna         base_del_seme(zona)(basi) -> ogni_pila(zona)(colonne)  SE colore_alterno_scende o re_su_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(scarti_pozzo)  SE sempre  PAR 1  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se basi_complete(basi)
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

    def _mosse_colonna_base(self, stato) -> list:
        """Mosse legali: colonna_base - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p and len(_p) > self.colonne_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.colonne_coperte[_i_da] = min(self.colonne_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(scarti_pozzo) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.scarti_pozzo, 1)] if self.scarti_pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.scarti_pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _ordinata_sequenza(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and self._colore_alterno_e_scende(_s[_j + 1], _s[_j])) for _j in range(len(_s) - 1))

    def _mosse_sequenza(self, stato) -> list:
        """Mosse legali: sequenza - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se colore_alterno_scende o re_su_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.colonne)
                     for _j in range(self.colonne_coperte[_i], len(_p))
                     if self._ordinata_sequenza(_p[_j:])]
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
                if (_a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta)) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('sequenza', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.colonne_coperte[_i_da] = min(self.colonne_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_pozzo_colonna(self, stato) -> list:
        """Mosse legali: pozzo_colonna - pozzo(scarti_pozzo) -> ogni_pila(zona)(colonne) se colore_alterno_scende o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.scarti_pozzo, 1)] if self.scarti_pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta)) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pozzo_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.scarti_pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_base_colonna(self, stato) -> list:
        """Mosse legali: base_colonna - base_del_seme(zona)(basi) -> ogni_pila(zona)(colonne) se colore_alterno_scende o re_su_vuota"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta)) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('base_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_base_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a scarti_pozzo; ribalta scarti_pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.scarti_pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.scarti_pozzo[::-1]
            self.scarti_pozzo.clear()
            self._giri_pesca += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_colonna_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_sequenza(stato)
        mosse += self._mosse_pozzo_colonna(stato)
        mosse += self._mosse_base_colonna(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base':
            stato = self._applica_colonna_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'sequenza':
            stato = self._applica_sequenza(stato, mossa)
        elif tipo == 'pozzo_colonna':
            stato = self._applica_pozzo_colonna(stato, mossa)
        elif tipo == 'base_colonna':
            stato = self._applica_base_colonna(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'scarti_pozzo': list(self.scarti_pozzo),
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'colonne': [list(_p) for _p in self.colonne],
            'colonne_coperte': list(self.colonne_coperte),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.scarti_pozzo = list(salvato['scarti_pozzo'])
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.colonne_coperte = list(salvato['colonne_coperte'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.scarti_pozzo), tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.colonne)), tuple(self.colonne_coperte),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (all(len(b) == len(self.VALORI) for b in self.basi.values())) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.colonne_coperte) + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in zip(self.colonne, self.colonne_coperte):
            for i in range(max(c, 0) + 1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and self._colore_alterno_e_scende(_su, _sotto):
                    n += 1
        return n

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
            if all(len(b) == len(self.VALORI) for b in self.basi.values()):  # vittoria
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
    engine = GameEngine(game_class=LasVegasSolitaireWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Las_Vegas_Solitaire_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.73)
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

    # ── scarti_pozzo (pila) ──
    _scarti_pozzo_x0 = margin_x + int((53 - BB_X) * _sx)
    _scarti_pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _scarti_pozzo_w, _scarti_pozzo_h = int(40 * _sc), int(78 * _sc)
    _scarti_pozzo_dx, _scarti_pozzo_dy = max(_scarti_pozzo_w // 5, CARD_W + 4), 0
    _scarti_pozzo_nc, _scarti_pozzo_dr = 5, 0   # una sola fila
    scarti_pozzo_raw = data.get("scarti_pozzo", [])
    _scarti_pozzo_lst = scarti_pozzo_raw if isinstance(scarti_pozzo_raw, list) else []
    _scarti_pozzo_top = _scarti_pozzo_lst[-1] if _scarti_pozzo_lst else None
    nodi.append({
        "carta":      _scarti_pozzo_top,
        "x":          _scarti_pozzo_x0,
        "y":          _scarti_pozzo_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scarti_pozzo_top is None,
        "depth":      len(_scarti_pozzo_lst),
        "carte":      len(_scarti_pozzo_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((142 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(165 * _sc), int(78 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", {})
    _semi_ord_basi = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi):
        _p = basi_raw.get(_s, []) if isinstance(basi_raw, dict) \
            else (basi_raw[_i] if _i < len(basi_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_x0 + (_i % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_i // _basi_nc) * _basi_dr + _i * _basi_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((111 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(296 * _sc), int(256 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 7, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 7, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(7):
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La sezione sulla variante dice solo che si gira una carta alla volta, che il tallone si percorre una volta e come si paga: preparazione, costruzione e vittoria sono quelle del Klondike descritto nella stessa pagina.", "La carta in cima a una base può tornare su una colonna: le regole non lo dicono, ma la pagina lo cita come mossa nella didascalia di una partita persa.", "Un Re (o una sequenza che inizia con un Re) è l'unica cosa che può occupare una colonna vuota, come nel Klondike classico.", "La partita è vinta solo con tutte le 52 carte sulle basi; il risultato sono le carte rimaste fuori dalle basi, da cui si ricava l'incasso (5 $ × carte sulle basi)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne, da 1 a 7 carte (28 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni colonna.\n- Tallone: 24 carte coperte.\n- Altre zone: pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna, la cima del pozzo e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re.\n- Spostamenti: sulle colonne in discesa a colori alterni.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: una carta può tornare dalle basi alle colonne.\n- Regole non applicate: il punteggio in denaro, che non cambia le mosse.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne, da 1 a 7 carte (28 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni colonna.\n- Tallone: 24 carte coperte.\n- Altre zone: pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna, la cima del pozzo e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re.\n- Spostamenti: sulle colonne in discesa a colori alterni.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: una carta può tornare dalle basi alle colonne.\n- Regole non applicate: il punteggio in denaro, che non cambia le mosse.", "fonte": "https://en.wikipedia.org/wiki/Klondike_%28solitaire%29", "regole_non_esprimibili": ["Punteggio in denaro: posta di 50 $ per partita e 5 $ incassati per ogni carta portata sulle basi (non cambia le mosse possibili)."], "titolo": "Las Vegas Solitaire", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La carta in cima a una base può tornare su una colonna: le regole non lo dicono, ma la pagina lo cita come mossa nella didascalia di una partita persa.", "modifiche": [["-m", "base_colonna"]], "frasi": [["La carta in cima a una base può tornare su una colonna: le regole non lo dicono, ma la pagina lo cita come mossa nella didascalia di una partita persa.", "Risposta «No»: le carte delle basi non tornano sulle colonne."]]}, {"assunzione": "Un Re (o una sequenza che inizia con un Re) è l'unica cosa che può occupare una colonna vuota, come nel Klondike classico.", "modifiche": [["m", "sequenza", {"condizione2": "zona_vuota", "op": "o"}], ["m", "pozzo_colonna", {"condizione2": "zona_vuota", "op": "o"}]], "frasi": [["Un Re (o una sequenza che inizia con un Re) è l'unica cosa che può occupare una colonna vuota, come nel Klondike classico.", "Risposta «No»: in una colonna vuota va qualsiasi carta."]]}], "note": ["La partita è vinta solo con tutte le 52 carte sulle basi; il risultato sono le carte rimaste fuori dalle basi, da cui si ricava l'incasso (5 $ × carte sulle basi).", "La sezione sulla variante dice solo che si gira una carta alla volta, che il tallone si percorre una volta e come si paga: preparazione, costruzione e vittoria sono quelle del Klondike descritto nella stessa pagina."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Pozzo", "nome": "scarti_pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 53, "y": 12}, {"h": 78, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 165, "x": 142, "y": 12}, {"h": 256, "label": "Colonne", "nome": "colonne", "props": {"n": 7, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 111}], "distrib": [{"carte": 1, "coperte": "tranne_ultima", "schema": "scala", "zona": "colonne"}, {"carte": 24, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne, da 1 a 7 carte (28 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni colonna.\n- Tallone: 24 carte coperte.\n- Altre zone: pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna, la cima del pozzo e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re.\n- Spostamenti: sulle colonne in discesa a colori alterni.\n- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: una carta può tornare dalle basi alle colonne.\n- Regole non applicate: il punteggio in denaro, che non cambia le mosse.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Las_Vegas_Solitaire_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "scopri_sotto", "nome": "colonna_base", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "scarti_pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "colore_alterno_scende", "condizione2": "re_su_vuota", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "scopri_sotto", "nome": "sequenza", "op": "o", "param": "tutte"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "colore_alterno_scende", "condizione2": "re_su_vuota", "da": "pozzo", "da_zona": "scarti_pozzo", "effetto": "nessuno", "nome": "pozzo_colonna", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "colore_alterno_scende", "condizione2": "re_su_vuota", "da": "base_del_seme(zona)", "da_zona": "basi", "effetto": "nessuno", "nome": "base_colonna", "op": "o", "param": ""}, {"a": "pozzo", "a_zona": "scarti_pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "scarti_pozzo", "tipo": "pila"}, {"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "Colonne", "n": 7, "nome": "colonne", "tipo": "colonne"}]}
