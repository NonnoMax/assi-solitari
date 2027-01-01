from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Udienze_Reali_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Fante; il Re va sulla Donna.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 posti in quadrato, l'anticamera, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 36 carte coperte.\n"
        "- Altre zone: 8 basi, 4 per gli Assi e 4 per le Donne, vuote; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle dell'anticamera e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Fante e una per seme con la Donna e poi il Re; le carte non tornano indietro.\n"
        "- Spostamenti: nell'anticamera non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto vuoto va una carta del tallone.\n"
        "- Uso del tallone: si gira una carta alla volta sul pozzo, solo quando non ci sono altre mosse.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: i posti vuoti si riempiono solo dal tallone, non dal pozzo.\n"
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
                "etichetta": "Pozzo (prigione)"
            },
            {
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Anticamera",
                "n": 16,
                "disposizione": "figura:-2.24,-3.78,0;-0.75,-3.78,0;0.75,-3.78,0;2.24,-3.78,0;3.79,-2.22,90;3.79,-0.73,90;3.79,0.76,90;3.79,2.22,90;2.27,3.81,0;0.78,3.81,0;-0.71,3.81,0;-2.21,3.81,0;-3.78,2.22,90;-3.78,0.76,90;-3.78,-0.73,90;-3.78,-2.22,90"
            },
            {
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi degli Assi",
                "disposizione": "figura:1.46,-1.43,45;1.48,1.43,-45;-1.44,1.43,45;-1.44,-1.43,-45"
            },
            {
                "nome": "regine",
                "tipo": "basi_seme",
                "etichetta": "Basi delle Donne",
                "disposizione": "figura:0.00,-2.03,0;2.08,0.00,90;0.03,2.03,0;-2.03,-0.02,90"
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
    "id": "analizzatore/S_Udienze_Reali_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class UdienzeRealiWiz:
    """Logica di una singola partita a S_Udienze_Reali_wiz."""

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
        self.riserva: list = [[] for _ in range(16)]  # 16 pile
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.regine: dict = {s: [] for s in semi}  # basi per seme
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_udienze_reali_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "regine": {s: list(v) for s, v in getattr(self, "regine", {}).items()},
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA asso_base            ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi)  SE costruzione o asso_su_vuota  PAR sale,stesso_seme,fino:J  EFF nessuno
    # MOSSA asso_base_pozzo      pozzo(pozzo) -> base_del_seme(zona)(basi)  SE costruzione o asso_su_vuota  PAR sale,stesso_seme,fino:J  EFF nessuno
    # MOSSA regina               ogni_pila(zona)(riserva) -> base_del_seme(zona)(regine)  SE valori_elenco e zona_vuota  PAR Q  EFF nessuno
    # MOSSA regina_pozzo         pozzo(pozzo) -> base_del_seme(zona)(regine)  SE valori_elenco e zona_vuota  PAR Q  EFF nessuno
    # MOSSA re                   ogni_pila(zona)(riserva) -> base_del_seme(zona)(regine)  SE valori_elenco e stesso_seme  PAR K  EFF nessuno
    # MOSSA re_pozzo             pozzo(pozzo) -> base_del_seme(zona)(regine)  SE valori_elenco e stesso_seme  PAR K  EFF nessuno
    # MOSSA riempi_riserva       cima(zona)(tallone) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF nessuno
    # MOSSA al_pozzo             tallone(tallone) -> pozzo(pozzo)  SE nessuna_altra_mossa  PAR 1  EFF nessuno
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

    def _mosse_asso_base(self, stato) -> list:
        """Mosse legali: asso_base - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi) se costruzione o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'J') or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('asso_base', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_asso_base_pozzo(self, stato) -> list:
        """Mosse legali: asso_base_pozzo - pozzo(pozzo) -> base_del_seme(zona)(basi) se costruzione o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'J') or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('asso_base_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_base_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_regina(self, stato) -> list:
        """Mosse legali: regina - ogni_pila(zona)(riserva) -> base_del_seme(zona)(regine) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.regine[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('Q',)) and (_a_carta is None):
                    mosse.append(('regina', _i_da, _k, _i_a))
        return mosse

    def _applica_regina(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.regine[_i_a].extend(_carte)
        return stato

    def _mosse_regina_pozzo(self, stato) -> list:
        """Mosse legali: regina_pozzo - pozzo(pozzo) -> base_del_seme(zona)(regine) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.regine[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('Q',)) and (_a_carta is None):
                    mosse.append(('regina_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_regina_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.regine[_i_a].extend(_carte)
        return stato

    def _mosse_re(self, stato) -> list:
        """Mosse legali: re - ogni_pila(zona)(riserva) -> base_del_seme(zona)(regine) se valori_elenco e stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.regine[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('K',)) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('re', _i_da, _k, _i_a))
        return mosse

    def _applica_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.regine[_i_a].extend(_carte)
        return stato

    def _mosse_re_pozzo(self, stato) -> list:
        """Mosse legali: re_pozzo - pozzo(pozzo) -> base_del_seme(zona)(regine) se valori_elenco e stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.regine[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('K',)) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('re_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_re_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.regine[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_riserva(self, stato) -> list:
        """Mosse legali: riempi_riserva - cima(zona)(tallone) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_al_pozzo(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('al_pozzo', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_al_pozzo(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            self._giri_al_pozzo += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_asso_base(stato)
        mosse += self._mosse_asso_base_pozzo(stato)
        mosse += self._mosse_regina(stato)
        mosse += self._mosse_regina_pozzo(stato)
        mosse += self._mosse_re(stato)
        mosse += self._mosse_re_pozzo(stato)
        mosse += self._mosse_riempi_riserva(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_al_pozzo(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'asso_base':
            stato = self._applica_asso_base(stato, mossa)
        elif tipo == 'asso_base_pozzo':
            stato = self._applica_asso_base_pozzo(stato, mossa)
        elif tipo == 'regina':
            stato = self._applica_regina(stato, mossa)
        elif tipo == 'regina_pozzo':
            stato = self._applica_regina_pozzo(stato, mossa)
        elif tipo == 're':
            stato = self._applica_re(stato, mossa)
        elif tipo == 're_pozzo':
            stato = self._applica_re_pozzo(stato, mossa)
        elif tipo == 'riempi_riserva':
            stato = self._applica_riempi_riserva(stato, mossa)
        elif tipo == 'al_pozzo':
            stato = self._applica_al_pozzo(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'riserva': [list(_p) for _p in self.riserva],
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'regine': {_s: list(_p) for _s, _p in self.regine.items()},
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.regine = {_s: list(_p) for _s, _p in salvato['regine'].items()}
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.riserva)), tuple(tuple(_p) for _p in self.basi.values()), tuple(tuple(_p) for _p in self.regine.values()), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi.values()) + sum(len(p) for p in self.regine.values()))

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
    engine = GameEngine(game_class=UdienzeRealiWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Udienze_Reali_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.24)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((272 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((296 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(64 * _sc)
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

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((53 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(216 * _sc), int(356 * _sc)
    _riserva_nc = 4   # pile per riga
    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0
    _riserva_dr = max(_riserva_h // 4, CARD_H + 4)   # passo tra le righe
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    _fig_x0 = margin_x + int((161.0 - BB_X) * _sx) - int(0.0050 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-4.4467 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-2.24, -3.78, 0.0), (-0.75, -3.78, 0.0), (0.75, -3.78, 0.0), (2.24, -3.78, 0.0), (3.79, -2.22, 90.0), (3.79, -0.73, 90.0), (3.79, 0.76, 90.0), (3.79, 2.22, 90.0), (2.27, 3.81, 0.0), (0.78, 3.81, 0.0), (-0.71, 3.81, 0.0), (-2.21, 3.81, 0.0), (-3.78, 2.22, 90.0), (-3.78, 0.76, 90.0), (-3.78, -0.73, 90.0), (-3.78, -2.22, 90.0)]):
        _pila = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _riserva_cop[_ci] if isinstance(_riserva_cop, list) and _ci < len(_riserva_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((53 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(216 * _sc), int(356 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", {})
    _basi_lst = list(basi_raw.values()) if isinstance(basi_raw, dict) else list(basi_raw or [])
    _basi_cop = data.get("basi_coperte", [0] * len(_basi_lst))
    _fig_x0 = margin_x + int((161.0 - BB_X) * _sx) - int(0.0050 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-4.4467 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(1.46, -1.43, 45.0), (1.48, 1.43, -45.0), (-1.44, 1.43, 45.0), (-1.44, -1.43, -45.0)]):
        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi_cop[_ci] if isinstance(_basi_cop, list) and _ci < len(_basi_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── regine (basi_seme) ──
    _regine_x0 = margin_x + int((53 - BB_X) * _sx)
    _regine_y0 = margin_y + int((12 - BB_Y) * _sy)
    _regine_w, _regine_h = int(216 * _sc), int(356 * _sc)
    _regine_dx, _regine_dy = max(_regine_w // 4, CARD_W + 4), 0
    _regine_nc, _regine_dr = 4, 0   # una sola fila
    regine_raw = data.get("regine", {})
    _regine_lst = list(regine_raw.values()) if isinstance(regine_raw, dict) else list(regine_raw or [])
    _regine_cop = data.get("regine_coperte", [0] * len(_regine_lst))
    _fig_x0 = margin_x + int((161.0 - BB_X) * _sx) - int(0.0050 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-4.4467 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(0.0, -2.03, 0.0), (2.08, 0.0, 90.0), (0.03, 2.03, 0.0), (-2.03, -0.02, 90.0)]):
        _pila = _regine_lst[_ci] if _ci < len(_regine_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _regine_cop[_ci] if isinstance(_regine_cop, list) and _ci < len(_regine_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((318 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = data.get("rimaste_detto") or (rimaste_raw if isinstance(rimaste_raw, int) else 0)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Nel testo «fino al I» è inteso come Fante (J): le basi degli Assi vanno da Asso a Fante (11 carte), così Donne e Re (8 carte) portano il totale a 52.", "Il testo non dice se le Donne si posano su basi fisse per seme: si usano 4 basi libere, su cui si posa una Donna su base vuota e il Re solo sulla Donna dello stesso seme.", "Le caselle vuote del quadrato si riempiono solo dal tallone (la pagina non dice se anche dal pozzo); finito il tallone restano vuote.", "Il tallone si usa una sola volta e la carta pescata va nel pozzo solo se non c'è altra mossa; la pesca diretta su una base si rende con pesca al pozzo e poi mossa dal pozzo.", "Il pozzo è una pila unica in cui è giocabile solo la carta in cima; la pagina dice che si prende una carta per volta quando necessario.", "Il limite delle basi degli Assi a Fante si esprime con costruzione «sale,stesso_seme,fino:J».", "La pagina non definisce la sconfitta: è quando non ci sono più mosse. La posizione delle zone sul tavolo è scelta liberamente."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Fante; il Re va sulla Donna.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato, l'anticamera, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: 8 basi, 4 per gli Assi e 4 per le Donne, vuote; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dell'anticamera e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Fante e una per seme con la Donna e poi il Re; le carte non tornano indietro.\n- Spostamenti: nell'anticamera non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va una carta del tallone.\n- Uso del tallone: si gira una carta alla volta sul pozzo, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i posti vuoti si riempiono solo dal tallone, non dal pozzo.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Fante; il Re va sulla Donna.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato, l'anticamera, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: 8 basi, 4 per gli Assi e 4 per le Donne, vuote; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dell'anticamera e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Fante e una per seme con la Donna e poi il Re; le carte non tornano indietro.\n- Spostamenti: nell'anticamera non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va una carta del tallone.\n- Uso del tallone: si gira una carta alla volta sul pozzo, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i posti vuoti si riempiono solo dal tallone, non dal pozzo.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Udienze Reali", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le caselle vuote del quadrato si riempiono solo dal tallone (la pagina non dice se anche dal pozzo); finito il tallone restano vuote.", "modifiche": [["cp", "riempi_riserva", "riempi_riserva_dal_pozzo", {"da": "pozzo(zona)", "da_zona": "pozzo"}]], "frasi": [["Le caselle vuote del quadrato si riempiono solo dal tallone (la pagina non dice se anche dal pozzo); finito il tallone restano vuote.", "Risposta «No»: le caselle vuote si riempiono anche dal pozzo."]]}, {"assunzione": "Il tallone si usa una sola volta e la carta pescata va nel pozzo solo se non c'è altra mossa; la pesca diretta su una base si rende con pesca al pozzo e poi mossa dal pozzo.", "modifiche": [["m", "al_pozzo", {"condizione": "sempre"}]], "frasi": [["Il tallone si usa una sola volta e la carta pescata va nel pozzo solo se non c'è altra mossa; la pesca diretta su una base si rende con pesca al pozzo e poi mossa dal pozzo.", "Risposta «No»: la carta si può mandare al pozzo anche se ci sono altre mosse."]]}], "note": ["Il limite delle basi degli Assi a Fante si esprime con costruzione «sale,stesso_seme,fino:J»."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Pozzo (prigione)", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 272, "y": 296}, {"h": 356, "label": "Anticamera", "nome": "riserva", "props": {"disposizione": "figura:-2.24,-3.78,0;-0.75,-3.78,0;0.75,-3.78,0;2.24,-3.78,0;3.79,-2.22,90;3.79,-0.73,90;3.79,0.76,90;3.79,2.22,90;2.27,3.81,0;0.78,3.81,0;-0.71,3.81,0;-2.21,3.81,0;-3.78,2.22,90;-3.78,0.76,90;-3.78,-0.73,90;-3.78,-2.22,90", "n": 16, "n_cols": 4, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 216, "x": 53, "y": 12}, {"h": 356, "label": "Basi degli Assi", "nome": "basi", "props": {"disposizione": "figura:1.46,-1.43,45;1.48,1.43,-45;-1.44,1.43,45;-1.44,-1.43,-45", "n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 216, "x": 53, "y": 12}, {"h": 356, "label": "Basi delle Donne", "nome": "regine", "props": {"disposizione": "figura:0.00,-2.03,0;2.08,0.00,90;0.03,2.03,0;-2.03,-0.02,90", "n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 216, "x": 53, "y": 12}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 318}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 36, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Fante; il Re va sulla Donna.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato, l'anticamera, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 36 carte coperte.\n- Altre zone: 8 basi, 4 per gli Assi e 4 per le Donne, vuote; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle dell'anticamera e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Fante e una per seme con la Donna e poi il Re; le carte non tornano indietro.\n- Spostamenti: nell'anticamera non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va una carta del tallone.\n- Uso del tallone: si gira una carta alla volta sul pozzo, solo quando non ci sono altre mosse.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i posti vuoti si riempiono solo dal tallone, non dal pozzo.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Udienze_Reali_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "asso_base", "op": "o", "param": "sale,stesso_seme,fino:J"}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "asso_base_pozzo", "op": "o", "param": "sale,stesso_seme,fino:J"}, {"a": "base_del_seme(zona)", "a_zona": "regine", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "regina", "op": "e", "param": "Q"}, {"a": "base_del_seme(zona)", "a_zona": "regine", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "regina_pozzo", "op": "e", "param": "Q"}, {"a": "base_del_seme(zona)", "a_zona": "regine", "condizione": "valori_elenco", "condizione2": "stesso_seme", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "re", "op": "e", "param": "K"}, {"a": "base_del_seme(zona)", "a_zona": "regine", "condizione": "valori_elenco", "condizione2": "stesso_seme", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "re_pozzo", "op": "e", "param": "K"}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_riserva", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "al_pozzo", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo (prigione)", "nome": "pozzo", "tipo": "pila"}, {"disposizione": "figura:-2.24,-3.78,0;-0.75,-3.78,0;0.75,-3.78,0;2.24,-3.78,0;3.79,-2.22,90;3.79,-0.73,90;3.79,0.76,90;3.79,2.22,90;2.27,3.81,0;0.78,3.81,0;-0.71,3.81,0;-2.21,3.81,0;-3.78,2.22,90;-3.78,0.76,90;-3.78,-0.73,90;-3.78,-2.22,90", "etichetta": "Anticamera", "n": 16, "nome": "riserva", "tipo": "griglia"}, {"disposizione": "figura:1.46,-1.43,45;1.48,1.43,-45;-1.44,1.43,45;-1.44,-1.43,-45", "etichetta": "Basi degli Assi", "nome": "basi", "tipo": "basi_seme"}, {"disposizione": "figura:0.00,-2.03,0;2.08,0.00,90;0.03,2.03,0;-2.03,-0.02,90", "etichetta": "Basi delle Donne", "nome": "regine", "tipo": "basi_seme"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
