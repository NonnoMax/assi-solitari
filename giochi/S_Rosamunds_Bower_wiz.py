from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Rosamunds_Bower_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Ridistribuzioni (3).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 bracci da 2 guardie (8 in tutto), attorno alla Donna di cuori.\n"
        "- Carte coperte: la riserva.\n"
        "- Tallone: 34 carte coperte.\n"
        "- Altre zone: riserva di 7 carte; una base, con il Fante di picche; Donna di cuori e Re di fiori, da parte; posto per la carta girata e 3 pile di scarto, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la guardia esterna di ogni braccio, la carta girata e la cima di ogni pila di scarto; quella interna quando la riserva è finita.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una sola, dal Fante, in discesa, di qualsiasi seme, con il Re sull'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alla base.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: il posto di una guardia si riempie subito dalla riserva.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: quattro: finito il tallone, le pile di scarto si raccolgono e si capovolgono senza mescolare, tre volte.\n"
        "- Regole particolari: una guardia che può andare sulla base ha la precedenza sulle altre mosse.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulla base, tranne la Donna di cuori e il Re di fiori.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulla base (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: le pile di scarto si raccolgono sempre nello stesso ordine.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 99, "default": 3},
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
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Carta girata"
            },
            {
                "nome": "base",
                "tipo": "scarti",
                "etichetta": "Base"
            },
            {
                "nome": "riserva",
                "tipo": "pila_coperta",
                "etichetta": "Riserva"
            },
            {
                "nome": "guardie",
                "tipo": "griglia",
                "etichetta": "Guardie",
                "n": 4,
                "disposizione": "celle:1,0;2,1;1,2;0,1"
            },
            {
                "nome": "rifiuti",
                "tipo": "griglia",
                "etichetta": "Pozzi",
                "n": 3
            },
            {
                "nome": "ritratti",
                "tipo": "griglia",
                "etichetta": "Rosamund e Henry",
                "n": 2,
                "disposizione": "celle:1,1;2,0",
                "sistemate": True
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Rosamunds_Bower_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class RosamundsBowerWiz:
    """Logica di una singola partita a S_Rosamunds_Bower_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=3, carte_pescate=1, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pescata: list = []  # pila singola
        self.base: list = []  # pila singola (carte uscite dal gioco)
        self.riserva: list = []  # pila singola
        self.guardie: list = [[] for _ in range(4)]  # 4 pile
        self.rifiuti: list = [[] for _ in range(3)]  # 3 pile
        self.ritratti: list = [[] for _ in range(2)]  # 2 pile
        self._giri_raccogli = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # base: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('J', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        self.base.extend(_scelte)
        # ritratti: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('Q', 'c', False), ('K', 'f', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.ritratti[_i % len(self.ritratti)].append(_c)
        # guardie: per_pila (2)
        for _i in range(len(self.guardie)):
            self.guardie[_i].extend(_carte[_pos:_pos + 2])
            _pos += 2
        # riserva: n_carte (7), coperte: tutte
        self.riserva.extend(_carte[_pos:_pos + 7])
        _pos += 7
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
                    "type": "s_rosamunds_bower_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pescata": list(getattr(self, "pescata", [])),
                        "base": list(getattr(self, "base", [])),
                        "riserva": list(getattr(self, "riserva", [])),
                        "guardie": [list(c) for c in getattr(self, "guardie", [])],
                        "rifiuti": [list(c) for c in getattr(self, "rifiuti", [])],
                        "ritratti": [list(c) for c in getattr(self, "ritratti", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_guardia       cima(zona)(riserva) -> ogni_pila(zona)(guardie)  SE solo_carta_di_partenza o zona_vuota  EFF obbligatoria
    # MOSSA guardia_base         ogni_pila(zona)(guardie) -> cima(zona)(base)  SE costruzione  PAR scende,giro  EFF obbligatoria
    # MOSSA pescata_base         cima(zona)(pescata) -> cima(zona)(base)  SE costruzione  PAR scende,giro  EFF nessuno
    # MOSSA rifiuto_base         ogni_pila(zona)(rifiuti) -> cima(zona)(base)  SE costruzione  PAR scende,giro  EFF nessuno
    # MOSSA scarta               cima(zona)(pescata) -> ogni_pila(zona)(rifiuti)  SE sempre  EFF nessuno
    # MOSSA gira                 tallone(tallone) -> pozzo(pescata)  SE zona_vuota  EFF nessuno
    # MOSSA raccogli             tutta(zona)(rifiuti) -> cima(zona)(tallone)  SE zona_vuota  PAR giri:3  EFF capovolgi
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

    def _mosse_riempi_guardia(self, stato) -> list:
        """Mosse legali: riempi_guardia - cima(zona)(riserva) -> ogni_pila(zona)(guardie) se solo_carta_di_partenza o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.guardie))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and len(_pila_a) == 1) or (_a_carta is None):
                    mosse.append(('riempi_guardia', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_guardia(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.guardie[_i_a].extend(_carte)
        return stato

    def _mosse_guardia_base(self, stato) -> list:
        """Mosse legali: guardia_base - ogni_pila(zona)(guardie) -> cima(zona)(base) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.guardie) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('guardia_base', _i_da, _k, _i_a))
        return mosse

    def _applica_guardia_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.guardie[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base.extend(_carte)
        return stato

    def _mosse_pescata_base(self, stato) -> list:
        """Mosse legali: pescata_base - cima(zona)(pescata) -> cima(zona)(base) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('pescata_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base.extend(_carte)
        return stato

    def _mosse_rifiuto_base(self, stato) -> list:
        """Mosse legali: rifiuto_base - ogni_pila(zona)(rifiuti) -> cima(zona)(base) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.rifiuti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('rifiuto_base', _i_da, _k, _i_a))
        return mosse

    def _applica_rifiuto_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.rifiuti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base.extend(_carte)
        return stato

    def _mosse_scarta(self, stato) -> list:
        """Mosse legali: scarta - cima(zona)(pescata) -> ogni_pila(zona)(rifiuti) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.rifiuti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('scarta', _i_da, _k, _i_a))
        return mosse

    def _applica_scarta(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.rifiuti[_i_a].extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pescata; ribalta pescata quando tallone è vuoto."""
        if self.tallone and not self.pescata:
            return [('gira', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_gira(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pescata.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pescata[::-1]
            self.pescata.clear()
            self._giri_gira += 1
        return stato

    def _mosse_raccogli(self, stato) -> list:
        """Mosse legali: raccogli - tutte le carte di rifiuti -> cima(zona)(tallone)"""
        _carte = [_c for _p in self.rifiuti for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if (_a_carta is None) and self._giri_raccogli < self.N_ROUND:
                mosse.append(('raccogli', None, len(_carte), _i_a))
        return mosse

    def _applica_raccogli(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.rifiuti:
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        self._giri_raccogli += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi_guardia(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_guardia_base(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_pescata_base(stato)
        mosse += self._mosse_rifiuto_base(stato)
        mosse += self._mosse_scarta(stato)
        mosse += self._mosse_gira(stato)
        mosse += self._mosse_raccogli(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_guardia':
            stato = self._applica_riempi_guardia(stato, mossa)
        elif tipo == 'guardia_base':
            stato = self._applica_guardia_base(stato, mossa)
        elif tipo == 'pescata_base':
            stato = self._applica_pescata_base(stato, mossa)
        elif tipo == 'rifiuto_base':
            stato = self._applica_rifiuto_base(stato, mossa)
        elif tipo == 'scarta':
            stato = self._applica_scarta(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        elif tipo == 'raccogli':
            stato = self._applica_raccogli(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pescata': list(self.pescata),
            'base': list(self.base),
            'riserva': list(self.riserva),
            'guardie': [list(_p) for _p in self.guardie],
            'rifiuti': [list(_p) for _p in self.rifiuti],
            'ritratti': [list(_p) for _p in self.ritratti],
            '_giri_raccogli': self._giri_raccogli,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pescata = list(salvato['pescata'])
        self.base = list(salvato['base'])
        self.riserva = list(salvato['riserva'])
        self.guardie = [list(_p) for _p in salvato['guardie']]
        self.rifiuti = [list(_p) for _p in salvato['rifiuti']]
        self.ritratti = [list(_p) for _p in salvato['ritratti']]
        self._giri_raccogli = salvato['_giri_raccogli']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pescata), tuple(self.base), tuple(self.riserva), tuple(map(tuple, self.guardie)), tuple(map(tuple, self.rifiuti)), tuple(map(tuple, self.ritratti)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.base) + sum(len(p) for p in self.ritratti))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pescata,riserva,guardie,rifiuti)."""
        return len(self.tallone) + len(self.pescata) + len(self.riserva) + sum(len(_p) for _p in self.guardie) + sum(len(_p) for _p in self.rifiuti)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato()

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return len(self.tallone) + len(self.riserva)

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
    engine = GameEngine(game_class=RosamundsBowerWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Rosamunds_Bower_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 294, 345
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.61)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((266 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((147 - BB_Y) * _sy)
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

    # ── pescata (pila) ──
    _pescata_x0 = margin_x + int((231 - BB_X) * _sx)
    _pescata_y0 = margin_y + int((147 - BB_Y) * _sy)
    _pescata_w, _pescata_h = int(40 * _sc), int(78 * _sc)
    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0
    _pescata_nc, _pescata_dr = 5, 0   # una sola fila
    pescata_raw = data.get("pescata", [])
    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []
    _pescata_top = _pescata_lst[-1] if _pescata_lst else None
    nodi.append({
        "carta":      _pescata_top,
        "x":          _pescata_x0,
        "y":          _pescata_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pescata_top is None,
        "depth":      len(_pescata_lst),
        "carte":      len(_pescata_lst),   # numero di carte (opzione del tavolo)
    })

    # ── base (scarti) ──
    _base_x0 = margin_x + int((266 - BB_X) * _sx)
    _base_y0 = margin_y + int((268 - BB_Y) * _sy)
    _base_w, _base_h = int(40 * _sc), int(78 * _sc)
    _base_dx, _base_dy = max(_base_w // 5, CARD_W + 4), 0
    _base_nc, _base_dr = 5, 0   # una sola fila
    base_raw = data.get("base", [])
    _base_lst = base_raw if isinstance(base_raw, list) else []
    _base_top = _base_lst[-1] if _base_lst else None
    nodi.append({
        "carta":      _base_top,
        "x":          _base_x0,
        "y":          _base_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _base_top is None,
        "depth":      len(_base_lst),
        "carte":      len(_base_lst),   # numero di carte (opzione del tavolo)
    })

    # ── riserva (pila_coperta) ──
    _riserva_x0 = margin_x + int((266 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((29 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(40 * _sc), int(78 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 5, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_top = _riserva_lst[-1] if _riserva_lst else None
    nodi.append({
        "carta":      "##" if _riserva_lst else None,
        "x":          _riserva_x0,
        "y":          _riserva_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _riserva_top is None,
        "depth":      len(_riserva_lst),
        "carte":      len(_riserva_lst),   # numero di carte (opzione del tavolo)
    })

    # ── guardie (griglia) ──
    _guardie_x0 = margin_x + int((71 - BB_X) * _sx)
    _guardie_y0 = margin_y + int((12 - BB_Y) * _sy)
    _guardie_w, _guardie_h = int(133 * _sc), int(242 * _sc)
    _guardie_dx, _guardie_dy = max(_guardie_w // 4, CARD_W + 4), 0
    _guardie_nc, _guardie_dr = 4, 0   # una sola fila
    guardie_raw = data.get("guardie", [])
    _guardie_lst = guardie_raw if isinstance(guardie_raw, list) else []
    _guardie_cop = data.get("guardie_coperte", [0] * len(_guardie_lst))
    for _ci, (_x, _y) in enumerate([(1.0, 0.0), (2.0, 1.0), (1.0, 2.0), (0.0, 1.0)]):
        _pila = _guardie_lst[_ci] if _ci < len(_guardie_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _guardie_cop[_ci] if isinstance(_guardie_cop, list) and _ci < len(_guardie_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _guardie_x0 + int(_x * (CARD_W + GAP_X)),
            "y":          _guardie_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── rifiuti (griglia) ──
    _rifiuti_x0 = margin_x + int((12 - BB_X) * _sx)
    _rifiuti_y0 = margin_y + int((268 - BB_Y) * _sy)
    _rifiuti_w, _rifiuti_h = int(118 * _sc), int(89 * _sc)
    _rifiuti_dx, _rifiuti_dy = max(_rifiuti_w // 3, CARD_W + 4), 0
    _rifiuti_nc, _rifiuti_dr = 3, 0   # una sola fila
    rifiuti_raw = data.get("rifiuti", [])
    _rifiuti_lst = rifiuti_raw if isinstance(rifiuti_raw, list) else []
    for _ci in range(3):
        _col = _rifiuti_lst[_ci] if _ci < len(_rifiuti_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _rifiuti_x0 + (_ci % _rifiuti_nc) * _rifiuti_dx,
            "y":          _rifiuti_y0 + (_ci // _rifiuti_nc) * _rifiuti_dr + _ci * _rifiuti_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── ritratti (griglia) ──
    _ritratti_x0 = margin_x + int((115 - BB_X) * _sx)
    _ritratti_y0 = margin_y + int((19 - BB_Y) * _sy)
    _ritratti_w, _ritratti_h = int(82 * _sc), int(156 * _sc)
    _ritratti_dx, _ritratti_dy = max(_ritratti_w // 2, CARD_W + 4), 0
    _ritratti_nc, _ritratti_dr = 2, 0   # una sola fila
    ritratti_raw = data.get("ritratti", [])
    _ritratti_lst = ritratti_raw if isinstance(ritratti_raw, list) else []
    _ritratti_cop = data.get("ritratti_coperte", [0] * len(_ritratti_lst))
    for _ci, (_x, _y) in enumerate([(1.0, 1.0), (2.0, 0.0)]):
        _pila = _ritratti_lst[_ci] if _ci < len(_ritratti_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _ritratti_cop[_ci] if isinstance(_ritratti_cop, list) and _ci < len(_ritratti_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((71 - BB_X) * _sx) + int(_x * (CARD_W + GAP_X)),
            "y":          margin_y + int((12 - BB_Y) * _sy) + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Mazzo intero da 52: la base parte vuota e accetta come prima carta un Fante qualsiasi (nelle regole è il Fante di picche, messo in partenza). Re di fiori e Donna di cuori non sono tolti: si giocano come le altre carte, e il conteggio finisce comunque con un Re e una Donna.", "La croce è resa con 4 pile da 2 carte (in cima l'esterna): la riserva riempie un braccio solo quando è vuoto, non appena si toglie l'esterna.", "La precedenza della guardia sui pozzi è resa come mossa obbligatoria, quindi vale anche rispetto alla carta appena girata.", "I pozzi si raccolgono in ordine fisso, dal primo al terzo, capovolti.", "Rosamund e Henry restano da parte: la vittoria si ha con tutte le altre carte sulla base.", "I pozzi si raccolgono in un ordine fisso, il primo in cima."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Ridistribuzioni (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 bracci da 2 guardie (8 in tutto), attorno alla Donna di cuori.\n- Carte coperte: la riserva.\n- Tallone: 34 carte coperte.\n- Altre zone: riserva di 7 carte; una base, con il Fante di picche; Donna di cuori e Re di fiori, da parte; posto per la carta girata e 3 pile di scarto, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la guardia esterna di ogni braccio, la carta girata e la cima di ogni pila di scarto; quella interna quando la riserva è finita.\n- Eliminazioni: non applicabile.\n- Basi: una sola, dal Fante, in discesa, di qualsiasi seme, con il Re sull'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alla base.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il posto di una guardia si riempie subito dalla riserva.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: quattro: finito il tallone, le pile di scarto si raccolgono e si capovolgono senza mescolare, tre volte.\n- Regole particolari: una guardia che può andare sulla base ha la precedenza sulle altre mosse.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulla base, tranne la Donna di cuori e il Re di fiori.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulla base (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le pile di scarto si raccolgono sempre nello stesso ordine.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Ridistribuzioni (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 bracci da 2 guardie (8 in tutto), attorno alla Donna di cuori.\n- Carte coperte: la riserva.\n- Tallone: 34 carte coperte.\n- Altre zone: riserva di 7 carte; una base, con il Fante di picche; Donna di cuori e Re di fiori, da parte; posto per la carta girata e 3 pile di scarto, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la guardia esterna di ogni braccio, la carta girata e la cima di ogni pila di scarto; quella interna quando la riserva è finita.\n- Eliminazioni: non applicabile.\n- Basi: una sola, dal Fante, in discesa, di qualsiasi seme, con il Re sull'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alla base.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il posto di una guardia si riempie subito dalla riserva.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: quattro: finito il tallone, le pile di scarto si raccolgono e si capovolgono senza mescolare, tre volte.\n- Regole particolari: una guardia che può andare sulla base ha la precedenza sulle altre mosse.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulla base, tranne la Donna di cuori e il Re di fiori.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulla base (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le pile di scarto si raccolgono sempre nello stesso ordine.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Rosamund%27s_Bower", "regole_non_esprimibili": [], "titolo": "Rosamund's Bower", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La croce è resa con 4 pile da 2 carte (in cima l'esterna): la riserva riempie un braccio solo quando è vuoto, non appena si toglie l'esterna."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 266, "y": 147}, {"h": 78, "label": "Carta girata", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 231, "y": 147}, {"h": 78, "label": "Base", "nome": "base", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 266, "y": 268}, {"h": 78, "label": "Riserva", "nome": "riserva", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 266, "y": 29}, {"h": 242, "label": "Guardie", "nome": "guardie", "props": {"disposizione": "celle:1,0;2,1;1,2;0,1", "n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 133, "x": 71, "y": 12}, {"h": 89, "label": "Pozzi", "nome": "rifiuti", "props": {"n": 3, "tipo_zona": "griglia"}, "tipo": "riga", "w": 118, "x": 12, "y": 268}, {"h": 156, "label": "Rosamund e Henry", "nome": "ritratti", "props": {"disposizione": "celle:1,1;2,0", "n": 2, "tipo_zona": "griglia"}, "tipo": "riga", "w": 82, "x": 115, "y": 19}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "J:p", "schema": "scelte", "zona": "base"}, {"carte": 1, "coperte": "nessuna", "scelte": "Q:c,K:f", "schema": "scelte", "zona": "ritratti"}, {"carte": 2, "coperte": "nessuna", "schema": "per_pila", "zona": "guardie"}, {"carte": 7, "coperte": "tutte", "schema": "n_carte", "zona": "riserva"}, {"carte": 34, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Ridistribuzioni (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 bracci da 2 guardie (8 in tutto), attorno alla Donna di cuori.\n- Carte coperte: la riserva.\n- Tallone: 34 carte coperte.\n- Altre zone: riserva di 7 carte; una base, con il Fante di picche; Donna di cuori e Re di fiori, da parte; posto per la carta girata e 3 pile di scarto, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la guardia esterna di ogni braccio, la carta girata e la cima di ogni pila di scarto; quella interna quando la riserva è finita.\n- Eliminazioni: non applicabile.\n- Basi: una sola, dal Fante, in discesa, di qualsiasi seme, con il Re sull'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alla base.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il posto di una guardia si riempie subito dalla riserva.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: quattro: finito il tallone, le pile di scarto si raccolgono e si capovolgono senza mescolare, tre volte.\n- Regole particolari: una guardia che può andare sulla base ha la precedenza sulle altre mosse.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulla base, tranne la Donna di cuori e il Re di fiori.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulla base (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le pile di scarto si raccolgono sempre nello stesso ordine.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Rosamunds_Bower_wiz", "risultato": "carte_in(tallone,pescata,riserva,guardie,rifiuti)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "guardie", "condizione": "solo_carta_di_partenza", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "riserva", "effetto": "obbligatoria", "nome": "riempi_guardia", "op": "o", "param": ""}, {"a": "cima(zona)", "a_zona": "base", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "guardie", "effetto": "obbligatoria", "nome": "guardia_base", "op": "", "param": "scende,giro"}, {"a": "cima(zona)", "a_zona": "base", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_base", "op": "", "param": "scende,giro"}, {"a": "cima(zona)", "a_zona": "base", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "rifiuti", "effetto": "nessuno", "nome": "rifiuto_base", "op": "", "param": "scende,giro"}, {"a": "ogni_pila(zona)", "a_zona": "rifiuti", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "scarta", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "rifiuti", "effetto": "capovolgi", "nome": "raccogli", "op": "", "param": "giri:3"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 3, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta girata", "nome": "pescata", "tipo": "pila"}, {"etichetta": "Base", "nome": "base", "tipo": "scarti"}, {"etichetta": "Riserva", "nome": "riserva", "tipo": "pila_coperta"}, {"disposizione": "celle:1,0;2,1;1,2;0,1", "etichetta": "Guardie", "n": 4, "nome": "guardie", "tipo": "griglia"}, {"etichetta": "Pozzi", "n": 3, "nome": "rifiuti", "tipo": "griglia"}, {"disposizione": "celle:1,1;2,0", "etichetta": "Rosamund e Henry", "n": 2, "nome": "ritratti", "sistemate": true, "tipo": "griglia"}]}
