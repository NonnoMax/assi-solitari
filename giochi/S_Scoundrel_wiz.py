from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52, nome_carta
from core.lingua import tr

import copy
import itertools
import random
SENZA_CARTE = (('J', 'c'), ('J', 'q'), ('Q', 'c'), ('Q', 'q'), ('K', 'c'), ('K', 'q'), ('1', 'c'), ('1', 'q'))  # carte tolte dal mazzo
FORZA = {'1': 14}  # valori in punti diversi dal rango
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 1  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Scoundrel_wiz",
    "genere": "avventura",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 44, un mazzo da 52 senza figure rosse e senza Assi rossi.\n"
        "- Ordine dei valori: dal 2 all'Asso; Fante 11, Donna 12, Re 13, Asso 14.\n"
        "- Opzioni: Arma già usata, vale anche contro mostri uguali all'ultimo: sì o no (sì).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: la stanza, 4 posti da una carta.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 40 carte coperte, il sotterraneo.\n"
        "- Altre zone: arma e scarti, vuoti; punti vita, 20.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: 3 delle 4 carte della stanza, nell'ordine che si vuole; la quarta resta per la stanza dopo.\n"
        "- Eliminazioni: le carte nere sono mostri. A mani nude il mostro va agli scarti e si perdono punti vita pari al suo valore; con l'arma va sopra l'arma e si perde solo la differenza (Donna, 12, contro un'arma da 9: 3 punti).\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: un quadri è un'arma e va al posto di quella vecchia, che si scarta con i mostri abbattuti; un cuori è una pozione, va agli scarti e ridà punti vita pari al suo valore, fino a 20.\n"
        "- Gruppi di carte: no, una carta alla volta.\n"
        "- Posti vuoti: giocate 3 carte, si riempiono dal tallone.\n"
        "- Uso del tallone: serve solo a riempire la stanza.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: un'arma già usata non vale contro mostri più forti dell'ultimo che ha abbattuto (con l'opzione accesa, dopo la Donna vale fino a 12, dopo un 5 solo fino a 5); in ogni stanza vale una sola pozione, le altre si scartano senza effetto; prima di giocare una stanza si può fuggire, cioè rimettere le 4 carte in fondo al tallone, ma mai due volte di seguito.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: il tallone e la stanza sono vuoti.\n"
        "- Sconfitta: i punti vita arrivano a 0.\n"
        "- Risultato: carte rimaste nel tallone e nella stanza, più il mostro che ha vinto (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: fuggendo, le carte vanno in fondo al tallone nell'ordine in cui sono nella stanza; finito il tallone si giocano tutte le carte rimaste e non si può più fuggire.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 6, "default": 3},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "pari", "etichetta": "Arma già usata, vale anche contro mostri uguali all'ultimo", "tipo": "booleano", "default": True},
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
                "etichetta": "Sotterraneo"
            },
            {
                "nome": "stanza",
                "tipo": "griglia",
                "etichetta": "Stanza",
                "n": 4
            },
            {
                "nome": "scarti",
                "tipo": "scarti",
                "etichetta": "Scarti"
            },
            {
                "nome": "arma",
                "tipo": "righe",
                "etichetta": "Arma",
                "n": 1,
                "sistemate": True
            },
            {
                "nome": "vita",
                "tipo": "contatore",
                "etichetta": "Punti vita",
                "conta": "punti(20:20)"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Scoundrel_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ScoundrelWiz:
    """Logica di una singola partita a S_Scoundrel_wiz."""

    def __init__(self, semi, valori, lookahead=2, pari=True, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = [c for c in itertools.product(valori, SEMI_USATI) if c not in SENZA_CARTE] * N_MAZZI
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        # le mosse sono obbligate e la partita finisce sempre: non serve arrendersi né forzare la pesca
        self.STALLO = self.PESCA_DOPO = self.GIRO_A_VUOTO = 10 ** 9
        self.PARI = bool(pari)  # la carta può valere quanto l'ultima della pila
        self._forza_massima = max(map(self._forza, m))

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.stanza: list = [[] for _ in range(4)]  # 4 pile
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        self.arma: list = [[] for _ in range(1)]  # 1 pile
        self.vita: int = 20  # contatore di punti
        self._usi_bevi = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._usi_fuggi = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._conosciute = 0  # carte in fondo al tallone che chi gioca ha già visto
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # stanza: per_pila (1)
        for _i in range(len(self.stanza)):
            self.stanza[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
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
                    "type": "s_scoundrel_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "stanza": [list(c) for c in getattr(self, "stanza", [])],
                        "scarti": list(getattr(self, "scarti", [])),
                        "arma": [list(c) for c in getattr(self, "arma", [])],
                        "vita": getattr(self, "vita", 0),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA scopri               tallone(tallone) -> ogni_pila(zona)(stanza)  SE sempre  PAR nei_vuoti:3  EFF automatica
    # MOSSA impugna              ogni_pila(zona)(stanza) -> ogni_pila(zona)(arma)  SE sempre  EFF sostituisce
    # MOSSA bevi                 ogni_pila(zona)(stanza) -> cima(zona)(scarti)  SE sempre  EFF nessuno
    # MOSSA usa_arma             ogni_pila(zona)(stanza) -> ogni_pila(zona)(arma)  SE sempre  EFF nessuno
    # MOSSA mani_nude            ogni_pila(zona)(stanza) -> cima(zona)(scarti)  SE sempre  EFF nessuno
    # MOSSA fuggi                tutta(zona)(stanza) -> sotto(zona)(tallone)  SE sempre  PAR inverso  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se n_carte_rimaste(0)
    # SCONFITTA    se punti_a_zero(vita)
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

    def _forza(self, carta) -> int:
        """Il valore in punti della carta: il suo rango, se non ne ha uno suo."""
        return FORZA.get(carta[0]) or self._rango(carta)

    def _arma(self) -> tuple:
        """(valore della prima carta di arma, la carta più alta contro cui vale ancora)."""
        pila = self.arma[0]
        if not pila:
            return 0, 0
        if len(pila) == 1:
            return self._forza(pila[0]), self._forza_massima
        return self._forza(pila[0]), self._forza(pila[-1]) - (not self.PARI)

    def _etichetta_zona(self, nome: str) -> str:
        """Il nome scritto sopra una zona («» = quello di sempre): l'arma dice quanto vale."""
        valore, limite = self._arma()
        if nome != 'arma' or not valore:
            return ""
        if limite == self._forza_massima:
            return tr("{zona}: {n}", zona=tr('Arma'), n=valore)
        return tr("{zona}: {n}, vale solo fino a {limite}", zona=tr('Arma'), n=valore, limite=limite)

    def _testo_mossa(self, mossa) -> str:
        """Che cosa fa una mossa permessa e con quanti punti si resta («» = nessun testo suo)."""
        zona = {'impugna': 'stanza', 'bevi': 'stanza', 'usa_arma': 'stanza', 'mani_nude': 'stanza'}.get(mossa[0])
        if zona is None:
            return ""
        carta, prima, salvato = getattr(self, zona)[mossa[1]][-1], self.vita, self._salva()
        self._applica_mossa(None, mossa)
        dopo = self.vita
        self._ripristina(salvato)
        cambio = f"{dopo - prima:+d}".replace("-", "−") if dopo != prima else "="
        return tr("{carta}: {regola}, {cambio}  →  {zona} {n}", carta=nome_carta(carta),
                  regola=tr(mossa[0].replace("_", " ")), cambio=cambio, zona=tr('Punti vita'), n=dopo)

    def _mosse_scopri(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di stanza; solo sulle pile vuote, quando sono almeno 3."""
        if self.tallone and sum(not _p for _p in self.stanza) >= 3:
            return [('scopri', 'distribuisci', min(len(self.tallone), len([_j for _j, _p in enumerate(self.stanza) if not _p])), None)]
        return []

    def _applica_scopri(self, stato, mossa):
        for _i in [_j for _j, _p in enumerate(self.stanza) if not _p][:mossa[2]]:
            self.stanza[_i].append(self.tallone.pop())
        return stato

    def _mosse_impugna(self, stato) -> list:
        """Mosse legali: impugna - ogni_pila(zona)(stanza) -> ogni_pila(zona)(arma) se sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.stanza) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.arma))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('impugna', _i_da, _k, _i_a))
        return mosse

    def _applica_impugna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.stanza[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti.extend(self.arma[_i_a])  # quello che c'era esce dal gioco
        self.arma[_i_a].clear()
        self.arma[_i_a].extend(_carte)
        return stato

    def _ammesse_impugna(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self.stanza[_m[1]][-_m[2]][1] in 'q']

    def _mosse_bevi(self, stato) -> list:
        """Mosse legali: bevi - ogni_pila(zona)(stanza) -> cima(zona)(scarti) se sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.stanza) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('bevi', _i_da, _k, _i_a))
        return mosse

    def _applica_bevi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.stanza[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti.extend(_carte)
        return stato

    def _ammesse_bevi(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self.stanza[_m[1]][-_m[2]][1] in 'c']

    def _mosse_usa_arma(self, stato) -> list:
        """Mosse legali: usa_arma - ogni_pila(zona)(stanza) -> ogni_pila(zona)(arma) se sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.stanza) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.arma))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('usa_arma', _i_da, _k, _i_a))
        return mosse

    def _applica_usa_arma(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.stanza[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.arma[_i_a].extend(_carte)
        return stato

    def _ammesse_usa_arma(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.arma[_m[3]]) >= 1
                and self.stanza[_m[1]][-_m[2]][1] in 'fp'
                and (len(self.arma[_m[3]]) < 2 or self._forza(self.stanza[_m[1]][-_m[2]]) <= self._forza(self.arma[_m[3]][-1]) - (not self.PARI))]

    def _mosse_mani_nude(self, stato) -> list:
        """Mosse legali: mani_nude - ogni_pila(zona)(stanza) -> cima(zona)(scarti) se sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.stanza) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('mani_nude', _i_da, _k, _i_a))
        return mosse

    def _applica_mani_nude(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.stanza[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti.extend(_carte)
        return stato

    def _ammesse_mani_nude(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if self.stanza[_m[1]][-_m[2]][1] in 'fp']

    def _mosse_fuggi(self, stato) -> list:
        """Mosse legali: fuggi - tutte le carte di stanza -> sotto(zona)(tallone)"""
        _carte = [_c for _p in reversed(self.stanza) for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = None
            if True:
                mosse.append(('fuggi', None, len(_carte), _i_a))
        return mosse

    def _applica_fuggi(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in reversed(self.stanza):
            _carte += _p
            _p.clear()
        self.tallone[0:0] = _carte  # sotto la pila
        return stato

    def _ammesse_fuggi(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not ((bool(self.tallone)) and self._usi_fuggi < 1 and (all(self.stanza))):
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        if self.vita <= 0:
            return []  # la partita è persa
        mosse = []
        _obbligate = self._mosse_scopri(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_impugna(self._mosse_impugna(stato))
        mosse += self._ammesse_bevi(self._mosse_bevi(stato))
        mosse += self._ammesse_usa_arma(self._mosse_usa_arma(stato))
        mosse += self._ammesse_mani_nude(self._mosse_mani_nude(stato))
        mosse += self._ammesse_fuggi(self._mosse_fuggi(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'scopri':
            stato = self._applica_scopri(stato, mossa)
            self._usi_bevi = 0
        elif tipo == 'impugna':
            stato = self._applica_impugna(stato, mossa)
            self._usi_fuggi = 0
        elif tipo == 'bevi':
            stato = self._applica_bevi(stato, mossa)
            self._usi_bevi += 1
            if self._usi_bevi <= 1:  # poi non ha più effetto
                self.vita = min(20, self.vita + self._forza(self.scarti[-1]))
            self._usi_fuggi = 0
        elif tipo == 'usa_arma':
            stato = self._applica_usa_arma(stato, mossa)
            self.vita = max(0, self.vita - max(0, self._forza(self.arma[mossa[3]][-1]) - self._forza(self.arma[mossa[3]][0])))
            self._usi_fuggi = 0
        elif tipo == 'mani_nude':
            stato = self._applica_mani_nude(stato, mossa)
            self.vita = max(0, self.vita - self._forza(self.scarti[-1]))
            self._usi_fuggi = 0
        elif tipo == 'fuggi':
            stato = self._applica_fuggi(stato, mossa)
            self._usi_fuggi += 1
            self._conosciute = min(len(self.tallone), self._conosciute + mossa[2])
        self._conosciute = min(self._conosciute, len(self.tallone))
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'stanza': [list(_p) for _p in self.stanza],
            'scarti': list(self.scarti),
            'arma': [list(_p) for _p in self.arma],
            'vita': self.vita,
            '_usi_bevi': self._usi_bevi,
            '_usi_fuggi': self._usi_fuggi,
            '_conosciute': self._conosciute,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.stanza = [list(_p) for _p in salvato['stanza']]
        self.scarti = list(salvato['scarti'])
        self.arma = [list(_p) for _p in salvato['arma']]
        self.vita = salvato['vita']
        self._usi_bevi = salvato['_usi_bevi']
        self._usi_fuggi = salvato['_usi_fuggi']
        self._conosciute = salvato['_conosciute']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.stanza)), tuple(map(tuple, self.arma)), self.vita, self._usi_bevi, self._usi_fuggi, self._conosciute,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti) + sum(len(p) for p in self.arma))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste() + (self.vita <= 0)  # chi perde conta anche la carta che lo ha battuto

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() <= 0) and not (self.vita <= 0 or not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    #: pesi di _punteggio: carta tolta, arma, quanto conta che sia già usata; poi le carte
    #: ancora da giocare: arma, cura, danno
    PESI = (5.0, 1.3, 0.8, 1.4, 1.1, 0.55)

    def _punteggio(self) -> float:
        """Quanto è buona la posizione per il look-ahead: i punti che restano, l'arma e quanto
        vale ancora, le carte scoperte da giocare. Una carta tolta vale poco: se valesse molto
        non converrebbe mai lasciare da parte le carte cattive."""
        if self.vita <= 0:
            return -1000 - self._risultato()
        if self._risultato() == 0:
            return 1000 + self.vita
        p_carta, p_arma, p_uso, p_armi, p_cure, p_danni = self.PESI
        arma, limite = self._arma()
        voto = (self.vita - p_carta * self._risultato()
                + p_arma * arma * (limite / self._forza_massima) ** p_uso)
        for p in self.stanza:
            if not p:
                continue
            v = self._forza(p[-1])
            if p[-1][1] in 'q':
                voto += p_armi * v
            elif p[-1][1] in 'c':
                voto += p_cure * v
            elif p[-1][1] in 'fp':
                voto -= p_danni * max(0, v - (arma if v <= limite else 0))
        return voto

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return max(0, len(self.tallone) - self._conosciute)

    def _valuta(self, profondita: int, viste: set, memo: dict) -> int:
        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""
        chiave = (self._chiave_posizione(), profondita)
        if chiave in memo:
            return memo[chiave]
        mosse = self._mosse_da_stato(None) if profondita > 0 else []
        # una mossa va fatta per forza: vale la posizione a cui si arriva, non quella di ora
        migliore = float('-inf') if mosse else self._punteggio()
        if mosse:
            salvato = self._salva()
            for mossa in mosse:
                self._applica_mossa(None, mossa)
                k = self._chiave_posizione()
                if k not in viste:
                    viste.add(k)
                    migliore = max(migliore, self._valuta(profondita - 1, viste, memo))
                    viste.discard(k)
                self._ripristina(salvato)
        if migliore == float('-inf'):  # solo mosse a caso o già viste
            migliore = self._punteggio()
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
            if self.vita <= 0 or not mosse_totali:  # sconfitta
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
    def _genera_mazzo():
        m = [c for c in itertools.product(valori, SEMI_USATI) if c not in SENZA_CARTE] * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=ScoundrelWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Scoundrel_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 299, 143
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.2), max(_sc, 0.8)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(59 * _sc)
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

    # ── stanza (griglia) ──
    _stanza_x0 = margin_x + int((72 - BB_X) * _sx)
    _stanza_y0 = margin_y + int((12 - BB_Y) * _sy)
    _stanza_w, _stanza_h = int(174 * _sc), int(59 * _sc)
    _stanza_dx, _stanza_dy = max(_stanza_w // 4, CARD_W + 4), 0
    _stanza_nc, _stanza_dr = 4, 0   # una sola fila
    stanza_raw = data.get("stanza", [])
    _stanza_lst = stanza_raw if isinstance(stanza_raw, list) else []
    for _ci in range(4):
        _col = _stanza_lst[_ci] if _ci < len(_stanza_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _stanza_x0 + (_ci % _stanza_nc) * _stanza_dx,
            "y":          _stanza_y0 + (_ci // _stanza_nc) * _stanza_dr + _ci * _stanza_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── scarti (scarti) ──
    _scarti_x0 = margin_x + int((271 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(59 * _sc)
    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0
    _scarti_nc, _scarti_dr = 5, 0   # una sola fila
    scarti_raw = data.get("scarti", [])
    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []
    _scarti_top = _scarti_lst[-1] if _scarti_lst else None
    nodi.append({
        "carta":      _scarti_top,
        "x":          _scarti_x0,
        "y":          _scarti_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scarti_top is None,
        "depth":      len(_scarti_lst),
        "carte":      len(_scarti_lst),   # numero di carte (opzione del tavolo)
    })

    # ── arma (righe) ──
    _arma_x0 = margin_x + int((72 - BB_X) * _sx)
    _arma_y0 = margin_y + int((96 - BB_Y) * _sy)
    _arma_w, _arma_h = int(174 * _sc), int(59 * _sc)
    _arma_dx, _arma_dy = 0, max(_arma_h // 1, CARD_H // 2)
    _arma_nc, _arma_dr = 1, 0   # una sola fila
    arma_raw = data.get("arma", [])
    _arma_lst = arma_raw if isinstance(arma_raw, list) else []
    for _ci in range(1):
        _col = _arma_lst[_ci] if _ci < len(_arma_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _arma_x0 + (_ci % _arma_nc) * _arma_dx,
            "y":          _arma_y0 + (_ci // _arma_nc) * _arma_dr + _ci * _arma_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── vita (contatore) ──
    _vita_x0 = margin_x + int((12 - BB_X) * _sx)
    _vita_y0 = margin_y + int((102 - BB_Y) * _sy)
    _vita_w, _vita_h = int(40 * _sc), int(40 * _sc)
    _vita_dx, _vita_dy = max(_vita_w // 5, CARD_W + 4), 0
    _vita_nc, _vita_dr = 5, 0   # una sola fila
    vita_raw = data.get("vita", [])
    _vita_v = data.get("vita_detto") or (vita_raw if isinstance(vita_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Punti vita",
        "valore":     _vita_v,
        "x":          _vita_x0,
        "y":          _vita_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Fuggendo, le carte vanno in fondo al tallone nell'ordine in cui sono nella stanza.", "Finito il tallone si giocano tutte le carte rimaste e non si può più fuggire."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 44, un mazzo da 52 senza figure rosse e senza Assi rossi.\n- Ordine dei valori: dal 2 all'Asso; Fante 11, Donna 12, Re 13, Asso 14.\n- Opzioni: Arma già usata, vale anche contro mostri uguali all'ultimo: sì o no (sì).\n\n2. Preparazione del tavolo\n- Tavolo: la stanza, 4 posti da una carta.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte, il sotterraneo.\n- Altre zone: arma e scarti, vuoti; punti vita, 20.\n\n3. Mosse ammesse\n- Carte giocabili: 3 delle 4 carte della stanza, nell'ordine che si vuole; la quarta resta per la stanza dopo.\n- Eliminazioni: le carte nere sono mostri. A mani nude il mostro va agli scarti e si perdono punti vita pari al suo valore; con l'arma va sopra l'arma e si perde solo la differenza (Donna, 12, contro un'arma da 9: 3 punti).\n- Basi: non applicabile.\n- Spostamenti: un quadri è un'arma e va al posto di quella vecchia, che si scarta con i mostri abbattuti; un cuori è una pozione, va agli scarti e ridà punti vita pari al suo valore, fino a 20.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: giocate 3 carte, si riempiono dal tallone.\n- Uso del tallone: serve solo a riempire la stanza.\n- Giri del tallone: uno solo.\n- Regole particolari: un'arma già usata non vale contro mostri più forti dell'ultimo che ha abbattuto (con l'opzione accesa, dopo la Donna vale fino a 12, dopo un 5 solo fino a 5); in ogni stanza vale una sola pozione, le altre si scartano senza effetto; prima di giocare una stanza si può fuggire, cioè rimettere le 4 carte in fondo al tallone, ma mai due volte di seguito.\n\n4. Condizione di vittoria\n- Vittoria: il tallone e la stanza sono vuoti.\n- Sconfitta: i punti vita arrivano a 0.\n- Risultato: carte rimaste nel tallone e nella stanza, più il mostro che ha vinto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: fuggendo, le carte vanno in fondo al tallone nell'ordine in cui sono nella stanza; finito il tallone si giocano tutte le carte rimaste e non si può più fuggire.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 44, un mazzo da 52 senza figure rosse e senza Assi rossi.\n- Ordine dei valori: dal 2 all'Asso; Fante 11, Donna 12, Re 13, Asso 14.\n- Opzioni: Arma già usata, vale anche contro mostri uguali all'ultimo: sì o no (sì).\n\n2. Preparazione del tavolo\n- Tavolo: la stanza, 4 posti da una carta.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte, il sotterraneo.\n- Altre zone: arma e scarti, vuoti; punti vita, 20.\n\n3. Mosse ammesse\n- Carte giocabili: 3 delle 4 carte della stanza, nell'ordine che si vuole; la quarta resta per la stanza dopo.\n- Eliminazioni: le carte nere sono mostri. A mani nude il mostro va agli scarti e si perdono punti vita pari al suo valore; con l'arma va sopra l'arma e si perde solo la differenza (Donna, 12, contro un'arma da 9: 3 punti).\n- Basi: non applicabile.\n- Spostamenti: un quadri è un'arma e va al posto di quella vecchia, che si scarta con i mostri abbattuti; un cuori è una pozione, va agli scarti e ridà punti vita pari al suo valore, fino a 20.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: giocate 3 carte, si riempiono dal tallone.\n- Uso del tallone: serve solo a riempire la stanza.\n- Giri del tallone: uno solo.\n- Regole particolari: un'arma già usata non vale contro mostri più forti dell'ultimo che ha abbattuto (con l'opzione accesa, dopo la Donna vale fino a 12, dopo un 5 solo fino a 5); in ogni stanza vale una sola pozione, le altre si scartano senza effetto; prima di giocare una stanza si può fuggire, cioè rimettere le 4 carte in fondo al tallone, ma mai due volte di seguito.\n\n4. Condizione di vittoria\n- Vittoria: il tallone e la stanza sono vuoti.\n- Sconfitta: i punti vita arrivano a 0.\n- Risultato: carte rimaste nel tallone e nella stanza, più il mostro che ha vinto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: fuggendo, le carte vanno in fondo al tallone nell'ordine in cui sono nella stanza; finito il tallone si giocano tutte le carte rimaste e non si può più fuggire.\n- Regole non applicate: non applicabile.", "fonte": "giochi/S_Scoundrel.py", "regole_non_esprimibili": [], "titolo": "Scoundrel (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 59, "label": "Sotterraneo", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 59, "label": "Stanza", "nome": "stanza", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 174, "x": 72, "y": 12}, {"h": 59, "label": "Scarti", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 271, "y": 12}, {"h": 59, "label": "Arma", "nome": "arma", "props": {"n": 1, "tipo_zona": "righe"}, "tipo": "colonna", "w": 174, "x": 72, "y": 96}, {"h": 40, "label": "Punti vita", "nome": "vita", "props": {"conta": "punti(20:20)", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 102}, {"h": 16, "label": "Fuggi", "nome": "pulsante_fuggi", "props": {"azione": "fuggi"}, "tipo": "pulsante", "w": 37, "x": 271, "y": 114}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "stanza"}, {"carte": 40, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "punti_a_zero", "zona": "vita"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 44, un mazzo da 52 senza figure rosse e senza Assi rossi.\n- Ordine dei valori: dal 2 all'Asso; Fante 11, Donna 12, Re 13, Asso 14.\n- Opzioni: Arma già usata, vale anche contro mostri uguali all'ultimo: sì o no (sì).\n\n2. Preparazione del tavolo\n- Tavolo: la stanza, 4 posti da una carta.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte, il sotterraneo.\n- Altre zone: arma e scarti, vuoti; punti vita, 20.\n\n3. Mosse ammesse\n- Carte giocabili: 3 delle 4 carte della stanza, nell'ordine che si vuole; la quarta resta per la stanza dopo.\n- Eliminazioni: le carte nere sono mostri. A mani nude il mostro va agli scarti e si perdono punti vita pari al suo valore; con l'arma va sopra l'arma e si perde solo la differenza (Donna, 12, contro un'arma da 9: 3 punti).\n- Basi: non applicabile.\n- Spostamenti: un quadri è un'arma e va al posto di quella vecchia, che si scarta con i mostri abbattuti; un cuori è una pozione, va agli scarti e ridà punti vita pari al suo valore, fino a 20.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: giocate 3 carte, si riempiono dal tallone.\n- Uso del tallone: serve solo a riempire la stanza.\n- Giri del tallone: uno solo.\n- Regole particolari: un'arma già usata non vale contro mostri più forti dell'ultimo che ha abbattuto (con l'opzione accesa, dopo la Donna vale fino a 12, dopo un 5 solo fino a 5); in ogni stanza vale una sola pozione, le altre si scartano senza effetto; prima di giocare una stanza si può fuggire, cioè rimettere le 4 carte in fondo al tallone, ma mai due volte di seguito.\n\n4. Condizione di vittoria\n- Vittoria: il tallone e la stanza sono vuoti.\n- Sconfitta: i punti vita arrivano a 0.\n- Risultato: carte rimaste nel tallone e nella stanza, più il mostro che ha vinto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: fuggendo, le carte vanno in fondo al tallone nell'ordine in cui sono nella stanza; finito il tallone si giocano tutte le carte rimaste e non si può più fuggire.\n- Regole non applicate: non applicabile.", "doppio": false, "forza": "A=14", "genere": "avventura", "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Scoundrel_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "senza": "J:cq,Q:cq,K:cq,A:cq", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "stanza", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "automatica", "nome": "scopri", "op": "", "param": "nei_vuoti:3 | unica, azzera:bevi"}, {"a": "ogni_pila(zona)", "a_zona": "arma", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "stanza", "effetto": "sostituisce", "nome": "impugna", "op": "", "param": "| semi:q, azzera:fuggi"}, {"a": "cima(zona)", "a_zona": "scarti", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "stanza", "effetto": "nessuno", "nome": "bevi", "op": "", "param": "| semi:c, punti:vita=+valore, punti_volte:1, azzera:fuggi"}, {"a": "ogni_pila(zona)", "a_zona": "arma", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "stanza", "effetto": "nessuno", "nome": "usa_arma", "op": "", "param": "| semi:fp, min:1, deboli:scelta, punti:vita=-differenza, azzera:fuggi"}, {"a": "cima(zona)", "a_zona": "scarti", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "stanza", "effetto": "nessuno", "nome": "mani_nude", "op": "", "param": "| semi:fp, punti:vita=-valore, azzera:fuggi"}, {"a": "sotto(zona)", "a_zona": "tallone", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "stanza", "effetto": "nessuno", "nome": "fuggi", "op": "", "param": "inverso | buchi:stanza, restano:tallone, volte:1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 6, "min": 1, "tipo": "intero"}, {"chiave": "pari", "default": true, "etichetta": "Arma già usata, vale anche contro mostri uguali all'ultimo", "tipo": "booleano"}], "zone": [{"etichetta": "Sotterraneo", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Stanza", "n": 4, "nome": "stanza", "tipo": "griglia"}, {"etichetta": "Scarti", "nome": "scarti", "tipo": "scarti"}, {"etichetta": "Arma", "n": 1, "nome": "arma", "sistemate": true, "tipo": "righe"}, {"conta": "punti(20:20)", "etichetta": "Punti vita", "nome": "vita", "tipo": "contatore"}]}
