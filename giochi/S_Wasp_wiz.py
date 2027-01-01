from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Wasp_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 7 colonne da 7 carte (49 in tutto).\n"
        "- Carte coperte: le prime 3 delle prime 4 colonne.\n"
        "- Tallone: 3 carte coperte.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle scoperte.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: sulle colonne in discesa per seme.\n"
        "- Gruppi di carte: una carta scoperta con tutte quelle che ha sopra, anche non in ordine, da una colonna all'altra.\n"
        "- Posti vuoti: in una colonna vuota va qualsiasi carta, con quelle che ha sopra.\n"
        "- Uso del tallone: le 3 carte si danno scoperte alle prime 3 colonne.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le colonne contengono 4 sequenze complete per seme, dal Re all'Asso.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte fuori dalle 4 sequenze complete (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si può distribuire in qualsiasi momento.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "etichetta": "Carte da parte"
            },
            {
                "nome": "sinistra",
                "tipo": "colonne",
                "etichetta": "Colonne 1-4",
                "n": 4
            },
            {
                "nome": "destra",
                "tipo": "colonne",
                "etichetta": "Colonne 5-7",
                "n": 3
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Wasp_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class WaspWiz:
    """Logica di una singola partita a S_Wasp_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.sinistra: list = [[] for _ in range(4)]  # 4 pile
        self.sinistra_coperte: list = [0] * len(self.sinistra)  # quante carte coperte in fondo a ogni pila
        self.destra: list = [[] for _ in range(3)]  # 3 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # sinistra: per_pila (3), coperte: tutte
        for _i in range(len(self.sinistra)):
            self.sinistra[_i].extend(_carte[_pos:_pos + 3])
            _pos += 3
        self.sinistra_coperte = [max(len(_p), 0) for _p in self.sinistra]
        # sinistra: per_pila (4)
        for _i in range(len(self.sinistra)):
            self.sinistra[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
        # destra: per_pila (7)
        for _i in range(len(self.destra)):
            self.destra[_i].extend(_carte[_pos:_pos + 7])
            _pos += 7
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
                    "type": "s_wasp_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "sinistra": [list(c) for c in getattr(self, "sinistra", [])],
                        "sinistra_coperte": list(self.sinistra_coperte),
                        "destra": [list(c) for c in getattr(self, "destra", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA sinistra_sinistra    carta_e_sopra(zona)(sinistra) -> ogni_pila(zona)(sinistra)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA destra_sinistra      carta_e_sopra(zona)(destra) -> ogni_pila(zona)(sinistra)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA sinistra_destra      carta_e_sopra(zona)(sinistra) -> ogni_pila(zona)(destra)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA destra_destra        carta_e_sopra(zona)(destra) -> ogni_pila(zona)(destra)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(sinistra)  SE sempre  EFF nessuno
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

    def _mosse_sinistra_sinistra(self, stato) -> list:
        """Mosse legali: sinistra_sinistra - carta_e_sopra(zona)(sinistra) -> ogni_pila(zona)(sinistra) se scende_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni carta scoperta si muove con tutte quelle che la coprono
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.sinistra)
                     for _j in range(self.sinistra_coperte[_i], len(_p))]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.sinistra))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('sinistra_sinistra', _i_da, _k, _i_a))
        return mosse

    def _applica_sinistra_sinistra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.sinistra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.sinistra[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.sinistra_coperte[_i_da] = min(self.sinistra_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_destra_sinistra(self, stato) -> list:
        """Mosse legali: destra_sinistra - carta_e_sopra(zona)(destra) -> ogni_pila(zona)(sinistra) se scende_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni carta scoperta si muove con tutte quelle che la coprono
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.destra)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.sinistra))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('destra_sinistra', _i_da, _k, _i_a))
        return mosse

    def _applica_destra_sinistra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.destra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.sinistra[_i_a].extend(_carte)
        return stato

    def _mosse_sinistra_destra(self, stato) -> list:
        """Mosse legali: sinistra_destra - carta_e_sopra(zona)(sinistra) -> ogni_pila(zona)(destra) se scende_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni carta scoperta si muove con tutte quelle che la coprono
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.sinistra)
                     for _j in range(self.sinistra_coperte[_i], len(_p))]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.destra))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('sinistra_destra', _i_da, _k, _i_a))
        return mosse

    def _applica_sinistra_destra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.sinistra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.destra[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.sinistra_coperte[_i_da] = min(self.sinistra_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_destra_destra(self, stato) -> list:
        """Mosse legali: destra_destra - carta_e_sopra(zona)(destra) -> ogni_pila(zona)(destra) se scende_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni carta scoperta si muove con tutte quelle che la coprono
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.destra)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.destra))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('destra_destra', _i_da, _k, _i_a))
        return mosse

    def _applica_destra_destra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.destra[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.destra[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di sinistra."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.sinistra)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.sinistra[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_sinistra_sinistra(stato)
        mosse += self._mosse_destra_sinistra(stato)
        mosse += self._mosse_sinistra_destra(stato)
        mosse += self._mosse_destra_destra(stato)
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'sinistra_sinistra':
            stato = self._applica_sinistra_sinistra(stato, mossa)
        elif tipo == 'destra_sinistra':
            stato = self._applica_destra_sinistra(stato, mossa)
        elif tipo == 'sinistra_destra':
            stato = self._applica_sinistra_destra(stato, mossa)
        elif tipo == 'destra_destra':
            stato = self._applica_destra_destra(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'sinistra': [list(_p) for _p in self.sinistra],
            'destra': [list(_p) for _p in self.destra],
            'sinistra_coperte': list(self.sinistra_coperte),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.sinistra = [list(_p) for _p in salvato['sinistra']]
        self.destra = [list(_p) for _p in salvato['destra']]
        self.sinistra_coperte = list(salvato['sinistra_coperte'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.sinistra)), tuple(map(tuple, self.destra)), tuple(self.sinistra_coperte),)

    def _fuori_serie(self, pile) -> int:
        """Carte fuori da una serie completa Re→Asso scoperta e dello stesso seme."""
        coperte, n, fuori = self.sinistra_coperte + [0] * len(self.destra), len(self.VALORI), 0
        for p, inizio in zip(pile, coperte):
            i = inizio
            while i < len(p):
                s = p[i:i + n]
                if len(s) == n and all(c[1] == s[0][1] and self._rango(c) == n - j
                                       for j, c in enumerate(s)):
                    i += n
                else:
                    i, fuori = i + 1, fuori + 1
            fuori += inizio
        return fuori

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: fuori_serie(sinistra,destra)."""
        return self._fuori_serie(self.sinistra + self.destra)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.sinistra_coperte) + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in zip(self.sinistra, self.sinistra_coperte):
            for i in range(max(c, 0) + 1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
                    n += 1
        for p, c in ((p, 0) for p in self.destra):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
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
            if self._risultato() == 0:  # vittoria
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
    engine = GameEngine(game_class=WaspWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Wasp_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.36), max(_sc, 0.81)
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

    # ── sinistra (colonne) ──
    _sinistra_x0 = margin_x + int((12 - BB_X) * _sx)
    _sinistra_y0 = margin_y + int((101 - BB_Y) * _sy)
    _sinistra_w, _sinistra_h = int(168 * _sc), int(267 * _sc)
    _sinistra_dx, _sinistra_dy = max(_sinistra_w // 4, CARD_W + 4), 0
    _sinistra_nc, _sinistra_dr = 4, 0   # una sola fila
    sinistra_raw = data.get("sinistra", [])
    _sinistra_lst = sinistra_raw if isinstance(sinistra_raw, list) else []
    _sinistra_cop = data.get("sinistra_coperte", [0] * len(_sinistra_lst))
    _sinistra_sot = data.get("sinistra_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
        _col = _sinistra_lst[_ci] if _ci < len(_sinistra_lst) else []
        _nc  = _sinistra_cop[_ci] if _ci < len(_sinistra_cop) else 0
        _ns  = _sinistra_sot[_ci] if _ci < len(_sinistra_sot) else 0
        _x   = _sinistra_x0 + (_ci % _sinistra_nc) * _sinistra_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _sinistra_y0 + (_ci // _sinistra_nc) * _sinistra_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _sinistra_y0 + (_ci // _sinistra_nc) * _sinistra_dr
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

    # ── destra (colonne) ──
    _destra_x0 = margin_x + int((180 - BB_X) * _sx)
    _destra_y0 = margin_y + int((101 - BB_Y) * _sy)
    _destra_w, _destra_h = int(127 * _sc), int(267 * _sc)
    _destra_dx, _destra_dy = max(_destra_w // 3, CARD_W + 4), 0
    _destra_nc, _destra_dr = 3, 0   # una sola fila
    destra_raw = data.get("destra", [])
    _destra_lst = destra_raw if isinstance(destra_raw, list) else []
    _destra_cop = data.get("destra_coperte", [0] * len(_destra_lst))
    _destra_sot = data.get("destra_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(3):
        _col = _destra_lst[_ci] if _ci < len(_destra_lst) else []
        _nc  = _destra_cop[_ci] if _ci < len(_destra_cop) else 0
        _ns  = _destra_sot[_ci] if _ci < len(_destra_sot) else 0
        _x   = _destra_x0 + (_ci % _destra_nc) * _destra_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _destra_y0 + (_ci // _destra_nc) * _destra_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _destra_y0 + (_ci // _destra_nc) * _destra_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Wasp è descritto solo come differenza da Scorpion: preparazione, costruzione, distribuzione finale e vittoria sono quelle di Scorpion; cambia solo che una colonna vuota accetta qualsiasi carta o gruppo.", "La pagina distribuisce le 3 carte quando non ci sono più mosse, ma con una colonna vuota può restare sempre possibile uno spostamento inutile. La distribuzione è quindi permessa in ogni momento, con la priorità più bassa.", "Le 7 colonne sono divise in due zone (4 e 3) per avere le carte coperte solo nelle prime quattro; le mosse valgono tra tutte le colonne.", "Le 3 carte da parte si distribuiscono scoperte, una sola volta, sulle prime 3 colonne.", "Sconfitta: nessuna mossa possibile e nessuna carta da distribuire (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne da 7 carte (49 in tutto).\n- Carte coperte: le prime 3 delle prime 4 colonne.\n- Tallone: 3 carte coperte.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle scoperte.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: una carta scoperta con tutte quelle che ha sopra, anche non in ordine, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta, con quelle che ha sopra.\n- Uso del tallone: le 3 carte si danno scoperte alle prime 3 colonne.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le colonne contengono 4 sequenze complete per seme, dal Re all'Asso.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte fuori dalle 4 sequenze complete (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne da 7 carte (49 in tutto).\n- Carte coperte: le prime 3 delle prime 4 colonne.\n- Tallone: 3 carte coperte.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle scoperte.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: una carta scoperta con tutte quelle che ha sopra, anche non in ordine, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta, con quelle che ha sopra.\n- Uso del tallone: le 3 carte si danno scoperte alle prime 3 colonne.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le colonne contengono 4 sequenze complete per seme, dal Re all'Asso.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte fuori dalle 4 sequenze complete (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Scorpion_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Wasp", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La pagina distribuisce le 3 carte quando non ci sono più mosse, ma con una colonna vuota può restare sempre possibile uno spostamento inutile. La distribuzione è quindi permessa in ogni momento, con la priorità più bassa.", "modifiche": [["q", "distribuisci", "ripiego"]], "frasi": [["La pagina distribuisce le 3 carte quando non ci sono più mosse, ma con una colonna vuota può restare sempre possibile uno spostamento inutile. La distribuzione è quindi permessa in ogni momento, con la priorità più bassa.", "Risposta «No»: si distribuisce solo quando non ci sono altre mosse."]]}], "note": ["Sconfitta: nessuna mossa possibile e nessuna carta da distribuire (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Carte da parte", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 267, "label": "Colonne 1-4", "nome": "sinistra", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 168, "x": 12, "y": 101}, {"h": 267, "label": "Colonne 5-7", "nome": "destra", "props": {"n": 3, "tipo_zona": "colonne"}, "tipo": "riga", "w": 127, "x": 180, "y": 101}], "distrib": [{"carte": 3, "coperte": "tutte", "schema": "per_pila", "zona": "sinistra"}, {"carte": 4, "coperte": "nessuna", "schema": "per_pila", "zona": "sinistra"}, {"carte": 7, "coperte": "nessuna", "schema": "per_pila", "zona": "destra"}, {"carte": 3, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne da 7 carte (49 in tutto).\n- Carte coperte: le prime 3 delle prime 4 colonne.\n- Tallone: 3 carte coperte.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle scoperte.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: una carta scoperta con tutte quelle che ha sopra, anche non in ordine, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta, con quelle che ha sopra.\n- Uso del tallone: le 3 carte si danno scoperte alle prime 3 colonne.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le colonne contengono 4 sequenze complete per seme, dal Re all'Asso.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte fuori dalle 4 sequenze complete (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Wasp_wiz", "risultato": "fuori_serie(sinistra,destra)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "sinistra", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "carta_e_sopra(zona)", "da_zona": "sinistra", "effetto": "nessuno", "nome": "sinistra_sinistra", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "sinistra", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "carta_e_sopra(zona)", "da_zona": "destra", "effetto": "nessuno", "nome": "destra_sinistra", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "destra", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "carta_e_sopra(zona)", "da_zona": "sinistra", "effetto": "nessuno", "nome": "sinistra_destra", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "destra", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "carta_e_sopra(zona)", "da_zona": "destra", "effetto": "nessuno", "nome": "destra_destra", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "sinistra", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Carte da parte", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Colonne 1-4", "n": 4, "nome": "sinistra", "tipo": "colonne"}, {"etichetta": "Colonne 5-7", "n": 3, "nome": "destra", "tipo": "colonne"}]}
