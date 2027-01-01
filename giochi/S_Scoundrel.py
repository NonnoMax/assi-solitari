from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from core.lingua import tr
from giochi.costanti import SEMI, SEMI_ICON, VALORI52

import random

GIOCO_INFO = {
    "nome": "S_Scoundrel",
    "genere": "avventura",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 44, un mazzo da 52 senza figure rosse e senza Assi rossi.\n"
        "- Ordine dei valori: dal 2 all'Asso; Fante 11, Donna 12, Re 13, Asso 14.\n"
        "- Opzioni: Arma già usata, vale contro mostri: uguali o più deboli, solo più deboli (uguali o più deboli).\n"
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
        "- Regole particolari: un'arma già usata non vale contro mostri più forti dell'ultimo che ha abbattuto (con «uguali o più deboli», dopo la Donna vale fino a 12, dopo un 5 solo fino a 5); in ogni stanza vale una sola pozione, le altre si scartano senza effetto; prima di giocare una stanza si può fuggire, cioè rimettere le 4 carte in fondo al tallone, ma mai due volte di seguito.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: il tallone e la stanza sono vuoti.\n"
        "- Sconfitta: i punti vita arrivano a 0.\n"
        "- Risultato: carte rimaste nel tallone e nella stanza, più il mostro che ha vinto (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: fuggendo, le carte vanno in fondo al tallone nell'ordine in cui sono nella stanza; finito il tallone si giocano tutte le carte rimaste e non si può più fuggire; il punteggio si legge a fine partita a mano: chi vince ha i punti vita rimasti, più il valore dell'ultima carta se era una pozione e i punti vita sono 20; chi muore ha, in negativo, la somma dei mostri rimasti nel tallone e nella stanza.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 6, "default": 3},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "arma_usata", "etichetta": "Arma già usata, vale contro mostri", "tipo": "scelta",
         "opzioni": ["uguali o più deboli", "solo più deboli"], "default": "uguali o più deboli"},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec": {
        "layout": "colonne",
        "zone": [
            {"nome": "tallone", "tipo": "pila_coperta", "etichetta": "Sotterraneo"},
            {"nome": "stanza", "tipo": "griglia", "etichetta": "Stanza", "n": 4},
            {"nome": "scarti", "tipo": "scarti", "etichetta": "Scarti"},
            {"nome": "arma", "tipo": "righe", "etichetta": "Arma", "n": 1},
            {"nome": "vita", "tipo": "contatore", "etichetta": "Punti vita"},
        ],
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Scoundrel",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}

#: per la partita a mano: dove stanno le zone (come nel Designer del wizard), il pulsante
#: della fuga e la regola che si fa da sola
TAVOLO_A_MANO = {
    "designer": [
        {"nome": "tallone", "tipo": "tallone", "x": 12, "y": 12, "w": 44, "h": 71},
        {"nome": "stanza", "tipo": "griglia", "x": 84, "y": 12, "w": 208, "h": 71},
        {"nome": "scarti", "tipo": "scarti", "x": 320, "y": 12, "w": 44, "h": 71},
        {"nome": "vita", "tipo": "contatore", "x": 12, "y": 120, "w": 44, "h": 42},
        {"nome": "arma", "tipo": "righe", "x": 84, "y": 112, "w": 208, "h": 71},
        {"nome": "fuggi", "tipo": "pulsante", "label": "Fuggi", "x": 320, "y": 134, "w": 44, "h": 20,
         "props": {"azione": "fuggi"}},
    ],
    "mosse": [
        {"nome": "scopri", "da": "cima(zona)", "da_zona": "tallone", "a": "ogni_pila(zona)", "a_zona": "stanza",
         "condizione": "sempre", "effetto": "automatica", "param": ""},
    ],
}

VITA_MASSIMA = 20
CARTE_STANZA = 4
CARTE_DA_GIOCARE = 3
MOSTRI, ARMI, POZIONI = ("f", "p"), "q", "c"
#: forza dei mostri, danno delle armi, punti delle pozioni
FORZA = {"1": 14, "K": 13, "Q": 12, "J": 11, **{str(n): n for n in range(2, 11)}}


def forza(carta) -> int:
    return FORZA[str(carta[0])]


def _nome_carta(carta) -> str:
    return f"{'A' if carta[0] == '1' else carta[0]}{SEMI_ICON[carta[1]]}"


def _nome_forza(n: int) -> str:
    """Un valore come si legge sulle carte: «12 (Q)»."""
    return str(n) + {14: " (A)", 13: " (K)", 12: " (Q)", 11: " (J)"}.get(n, "")


def mazzo_nuovo(semi=SEMI, valori=VALORI52) -> list:
    """Le 44 carte mescolate: le figure e gli Assi restano solo tra i neri."""
    m = [(v, s) for v in valori for s in semi if s in MOSTRI or forza((v, s)) <= 10]
    random.shuffle(m)
    return m


class Scoundrel:
    """Una partita: il sotterraneo si attraversa una stanza alla volta."""

    def __init__(self, semi, valori, lookahead=3, mazzo_fisso=None, arma_usata="uguali o più deboli"):
        m = [tuple(c) for c in mazzo_fisso] if mazzo_fisso else mazzo_nuovo(semi, valori)
        self.SEMI = semi
        self.VALORI = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        # la partita non può girare a vuoto: i motori non devono né arrendersi né forzare la pesca
        self.STALLO = self.PESCA_DOPO = self.GIRO_A_VUOTO = 10 ** 9
        self.arma_usata = arma_usata

        self.stanza: list = [[c] for c in m[:CARTE_STANZA]]
        #: carte mai viste (in cima, cioè per ultima, la prossima) e, sotto, quelle rimesse in
        #: fondo fuggendo, che chi gioca conosce
        self.ignote: list = m[CARTE_STANZA:][::-1]
        self.fondo: list = []
        self.arma: list = [[]]              # l'arma e, sopra, i mostri che ha abbattuto
        self.scarti: list = []
        self.vita: int = VITA_MASSIMA
        self._giocate = 0                   # carte giocate in questa stanza
        self._bevuta = False                # in questa stanza una pozione ha già fatto effetto
        self._fuggito = False               # la stanza prima è stata evitata
        self._ultima_pozione = 0            # valore dell'ultima carta giocata, se era una pozione

    @property
    def tallone(self) -> list:
        """Il sotterraneo: in cima, cioè per ultima, la prossima carta."""
        return self.fondo + self.ignote

    def _build_snapshot(self, label: str = "") -> dict:
        """La posizione per la ripetizione della partita (copie indipendenti)."""
        return {
            "zones": {
                "tableau": {
                    "type": "s_scoundrel",
                    "data": {
                        "tallone": self.tallone,
                        "stanza": [list(p) for p in self.stanza],
                        "scarti": list(self.scarti),
                        "arma": [list(p) for p in self.arma],
                        "vita": self.vita,
                    },
                },
            },
            "mossa": label,
        }

    # ── regole ─────────────────────────────────────────────────────────
    def _forza_arma(self) -> int:
        return forza(self.arma[0][0]) if self.arma[0] else 0

    def _limite_arma(self) -> int:
        """Il mostro più forte contro cui l'arma vale ancora (0 = nessuno)."""
        pila = self.arma[0]
        if not pila:
            return 0
        if len(pila) == 1:
            return max(FORZA.values())
        ultimo = forza(pila[-1])
        return ultimo if self.arma_usata != "solo più deboli" else ultimo - 1

    def _danno(self, carta) -> int:
        """Punti vita che costa il mostro affrontato con l'arma."""
        return max(0, forza(carta) - self._forza_arma())

    def _mosse_da_stato(self, stato) -> list:
        """Tutte le mosse legali: (nome, posto della stanza). Per lo stesso mostro prima l'arma."""
        if self.vita <= 0:
            return []
        carte = [(i, p[-1]) for i, p in enumerate(self.stanza) if p]
        if (self.ignote or self.fondo) and (not carte or self._giocate == CARTE_DA_GIOCARE):
            return [("scopri", None)]       # la stanza dopo
        mosse = []
        limite = self._limite_arma()
        for i, c in carte:
            if c[1] == ARMI:
                mosse.append(("impugna", i))
            elif c[1] == POZIONI:
                mosse.append(("bevi", i))
            else:
                if forza(c) <= limite:
                    mosse.append(("usa_arma", i))
                mosse.append(("mani_nude", i))
        if (not self._fuggito and self._giocate == 0 and len(carte) == CARTE_STANZA
                and (self.ignote or self.fondo)):
            mosse.append(("fuggi", None))
        return mosse

    def _applica_mossa(self, stato, mossa):
        nome, i = mossa
        if nome == "scopri":
            for p in self.stanza:
                if not p and (self.ignote or self.fondo):
                    p.append((self.ignote or self.fondo).pop())
            if self._giocate:               # dopo una fuga la stanza è un'altra, ma non si fugge ancora
                self._fuggito = False
            self._giocate, self._bevuta = 0, False
            return stato
        if nome == "fuggi":
            # la prima carta della stanza è la prima a tornare: la sua è la posizione più alta
            self.fondo = [p.pop() for p in reversed(self.stanza)] + self.fondo
            self._fuggito = True
            return stato
        carta = self.stanza[i].pop()
        self._ultima_pozione = forza(carta) if nome == "bevi" else 0
        if nome == "impugna":
            self.scarti += self.arma[0]
            self.arma = [[carta]]
        elif nome == "usa_arma":
            self.vita -= self._danno(carta)
            self.arma[0].append(carta)
        else:
            if nome == "mani_nude":
                self.vita -= forza(carta)
            elif not self._bevuta:
                self.vita = min(VITA_MASSIMA, self.vita + forza(carta))
                self._bevuta = True
            self.scarti.append(carta)
        self.vita = max(0, self.vita)
        self._giocate += 1
        if self._giocate == CARTE_DA_GIOCARE and not (self.ignote or self.fondo):
            self._giocate, self._bevuta = 0, False      # l'ultima carta è una stanza a sé
        return stato

    # ── posizione, per i motori ────────────────────────────────────────
    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            "stanza": [list(p) for p in self.stanza], "ignote": list(self.ignote), "fondo": list(self.fondo),
            "arma": [list(p) for p in self.arma], "scarti": list(self.scarti), "vita": self.vita,
            "_giocate": self._giocate, "_bevuta": self._bevuta, "_fuggito": self._fuggito,
            "_ultima_pozione": self._ultima_pozione,
        }

    def _ripristina(self, salvato: dict):
        for nome, v in salvato.items():
            if isinstance(v, list):
                v = [list(p) if isinstance(p, list) else p for p in v]
            setattr(self, nome, v)

    def _chiave_posizione(self) -> tuple:
        """Tutto quello che decide il seguito (l'ordine delle carte nella stanza non conta)."""
        pila = self.arma[0]
        return (tuple(self.ignote), tuple(self.fondo), tuple(sorted(p[-1] for p in self.stanza if p)),
                pila[0] if pila else None, self._limite_arma(), self.vita,
                self._giocate, self._bevuta, self._fuggito)

    def _carte_rimaste(self) -> int:
        return len(self.ignote) + len(self.fondo) + sum(len(p) for p in self.stanza)

    def _risultato(self) -> int:
        """Carte rimaste (0 = vittoria); chi perde conta anche il mostro che lo ha battuto."""
        return self._carte_rimaste() + (1 if self.vita <= 0 else 0)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua, se no «vittoria» o «sconfitta»."""
        if self.vita > 0 and mosse_totali:
            return None
        return "vittoria" if self._risultato() == 0 else "sconfitta"

    def _carte_tallone(self) -> int:
        """Carte che chi gioca non conosce: se diminuiscono, se n'è scoperta una nuova."""
        return len(self.ignote)

    #: pesi di _punteggio: carta tolta, arma, quanto conta che sia già usata, arma, pozione
    #: e mostro ancora nella stanza. Regolati su 6.000 mazzi (e provati su altri 12.000)
    PESI = (5.0, 1.3, 0.8, 1.4, 1.1, 0.55)

    def _punteggio(self) -> float:
        """Quanto è buona la posizione per il look-ahead: la vita, l'arma e quanto vale ancora,
        le carte che restano nella stanza. Una carta tolta vale poco: se valesse molto non
        converrebbe mai fuggire."""
        if self.vita <= 0:
            return -1000 - self._risultato()
        if self._risultato() == 0:
            return 1000 + self.vita
        p_carta, p_arma, p_uso, p_armi, p_pozioni, p_mostri = self.PESI
        arma, limite = self._forza_arma(), self._limite_arma()
        voto = self.vita - p_carta * self._risultato() + p_arma * arma * (limite / 14) ** p_uso
        for p in self.stanza:
            if not p:
                continue
            v = forza(p[-1])
            if p[-1][1] == ARMI:
                voto += p_armi * v
            elif p[-1][1] == POZIONI:
                voto += p_pozioni * v
            else:
                voto -= p_mostri * max(0, v - (arma if v <= limite else 0))
        return voto

    def _valuta(self, profondita: int, viste: set, memo: dict) -> float:
        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""
        chiave = (self._chiave_posizione(), profondita)
        if chiave in memo:
            return memo[chiave]
        mosse = self._mosse_da_stato(None) if profondita > 0 else []
        if not mosse:
            migliore = self._punteggio()
        else:
            # le carte vanno giocate per forza: vale la posizione a cui si arriva, non quella di ora
            migliore, salvato = None, self._salva()
            for mossa in mosse:
                self._applica_mossa(None, mossa)
                v = self._valuta(profondita - 1, viste, memo)
                self._ripristina(salvato)
                if migliore is None or v > migliore:
                    migliore = v
        memo[chiave] = migliore
        return migliore

    # ── testi per la partita a mano ────────────────────────────────────
    def _etichetta_zona(self, nome: str) -> str:
        """Il nome scritto sopra una zona («» = quello di sempre): l'arma dice che cosa può fare."""
        if nome != "arma":
            return ""
        n, limite = self._forza_arma(), self._limite_arma()
        if not n:
            return tr("Arma: nessuna, trascina qui un ♦")
        if limite < 2:
            return tr("Arma da {n}: non vale più contro nessun mostro", n=n)
        if len(self.arma[0]) == 1:
            return tr("Arma da {n}: toglie {n} a ogni mostro", n=n)
        return tr("Arma da {n}: toglie {n} ai mostri, ma solo fino al {limite}", n=n, limite=_nome_forza(limite))

    def _suggerimento(self) -> str:
        """Come si usa l'arma adesso, sotto il tavolo."""
        if not self.arma[0]:
            testo = tr("Senza arma un mostro toglie tutto il suo valore: trascinalo sugli scarti.")
        elif len(self.arma[0]) == 1:
            testo = (tr("Trascina un mostro sull'arma: perdi solo la differenza. Poi l'arma varrà solo contro mostri più deboli di lui.")
                     if self.arma_usata == "solo più deboli" else
                     tr("Trascina un mostro sull'arma: perdi solo la differenza. Poi l'arma varrà solo contro mostri uguali a lui o più deboli."))
        else:
            testo = tr("I mostri troppo forti per l'arma si affrontano a mani nude, sugli scarti.")
        if self._bevuta:
            testo += " " + tr("In questa stanza le altre pozioni non hanno effetto.")
        return testo

    def _testo_mossa(self, mossa) -> str:
        """Che cosa fa una mossa permessa e con quanti punti vita si resta («» = nessun testo suo)."""
        nome, i = mossa
        if nome == "fuggi":
            return tr("Fuggi: la stanza torna in fondo al sotterraneo  →  {vita} punti vita", vita=self.vita)
        if nome == "scopri":
            return tr("si apre la stanza dopo")
        carta = self.stanza[i][-1]
        c, n = _nome_carta(carta), forza(carta)
        if nome == "impugna":
            return tr("{carta}: impugna l'arma da {n}, nuova  →  {vita} punti vita", carta=c, n=n, vita=self.vita)
        if nome == "bevi":
            if self._bevuta:
                return tr("{carta}: pozione senza effetto, è la seconda  →  {vita} punti vita", carta=c, vita=self.vita)
            dopo = min(VITA_MASSIMA, self.vita + n)
            return tr("{carta}: bevi la pozione, +{n}  →  {vita} punti vita", carta=c, n=dopo - self.vita, vita=dopo)
        danno = self._danno(carta) if nome == "usa_arma" else n
        dopo = max(0, self.vita - danno)
        testo = (tr("{carta}: con l'arma perdi {forza} − {arma} = {danno}  →  {vita} punti vita", carta=c, forza=n,
                    arma=min(n, self._forza_arma()), danno=danno, vita=dopo) if nome == "usa_arma" else
                 tr("{carta}: a mani nude, −{danno}  →  {vita} punti vita", carta=c, danno=danno, vita=dopo))
        if dopo == 0:
            return testo + " " + tr("(muori)")
        if nome == "usa_arma":
            limite = n - 1 if self.arma_usata == "solo più deboli" else n
            testo += ";  " + (tr("poi l'arma vale fino al {limite}", limite=_nome_forza(limite)) if limite > 1 else
                              tr("poi l'arma non vale più"))
        return testo

    def _perche_vietata(self, da, a) -> str:
        """Perché la carta della pila `da` non può andare sulla pila `a`, o perché il pulsante
        `da` = (nome, None) non si può usare («» = nessun motivo suo)."""
        if da[0] == "fuggi" or a[0] == "tallone":
            return (tr("sei appena fuggito: questa stanza va affrontata.") if self._fuggito
                    else tr("si può fuggire solo prima di giocare una carta della stanza."))
        if da[0] != "stanza" or not self.stanza[da[1]]:
            return tr("si giocano solo le carte della stanza.")
        carta = self.stanza[da[1]][-1]
        nome = _nome_carta(carta)
        if a[0] == "arma" and carta[1] in MOSTRI:
            if not self.arma[0]:
                return tr("non hai un'arma: {carta} si affronta a mani nude, trascinandolo sugli scarti.", carta=nome)
            return tr("l'arma ha già abbattuto un mostro da {ultimo}: contro {carta} non vale più.",
                      ultimo=forza(self.arma[0][-1]), carta=nome)
        if a[0] == "arma":
            return tr("{carta} è una pozione: per berla trascinala sugli scarti.", carta=nome)
        if a[0] == "scarti" and carta[1] == ARMI:
            return tr("{carta} è un'arma: si impugna, trascinandola al posto dell'arma.", carta=nome)
        return ""

    def _punti(self) -> int:
        """Il punteggio degli autori a partita finita. Chi vince: i punti vita e, se sono 20 e
        l'ultima carta era una pozione, anche il suo valore. Chi muore: meno la somma dei mostri
        non affrontati, nel sotterraneo e nella stanza."""
        if self.vita > 0:
            return self.vita + (self._ultima_pozione if self.vita == VITA_MASSIMA else 0)
        rimaste = self.tallone + [p[-1] for p in self.stanza if p]
        return -sum(forza(c) for c in rimaste if c[1] in MOSTRI)

    def _testo_fine(self) -> str:
        """Che cosa dire a partita finita."""
        punti = self._punti()
        if self.vita > 0:
            testo = tr("Sei uscito dal sotterraneo con {n} punti vita!", n=self.vita)
            if punti > self.vita:
                return testo + " " + tr("Punteggio: {punti} (con l'ultima pozione, {n}).", punti=punti,
                                        n=self._ultima_pozione)
        else:
            testo = tr("Punti vita finiti. Carte rimaste: {n}.", n=self._risultato())
        return testo + " " + tr("Punteggio: {punti}.", punti=str(punti).replace("-", "−"))

    # ── simulazione ────────────────────────────────────────────────────
    def gioca(self, stop_check=None, callback_snapshot=None):
        """Una partita col motore standard, uno snapshot per mossa. Le carte calano a ogni
        stanza e non si fugge due volte di seguito: la partita finisce sempre."""
        def emit(label=""):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        emit("Inizio")
        interrotta, memo = False, {}
        while True:
            if stop_check and stop_check():
                interrotta = True
                break
            mosse = self._mosse_da_stato(None)
            if not mosse:
                break
            scelta, valore, salvato = mosse[0], None, self._salva()
            for mossa in mosse if len(mosse) > 1 else ():
                self._applica_mossa(None, mossa)
                v = self._valuta(self.LOOKAHEAD - 1, set(), memo)
                self._ripristina(salvato)
                if valore is None or v > valore:
                    scelta, valore = mossa, v
            self._applica_mossa(None, scelta)
            emit(str(scelta))

        rimaste = self._risultato()
        if interrotta and rimaste == 0:
            rimaste = 1                     # fermata prima della fine: non è una vittoria
        emit("VITTORIA!" if rimaste == 0 else f"Perso: risultato {rimaste}")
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
    engine = GameEngine(game_class=Scoundrel, semi=SEMI, valori=VALORI52)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
        generator_fn=mazzo_nuovo,           # se no le analisi userebbero tutte le 52 carte
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """In alto il sotterraneo, la stanza e gli scarti; sotto i punti vita e l'arma con i
    mostri abbattuti."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    passo = CARD_W + 10
    x_stanza = 24 + CARD_W + 28
    x_scarti = x_stanza + CARTE_STANZA * passo + 18
    y_alto, y_basso = 34, 34 + CARD_H + 40

    def nodo(carta, x, y, n=0, depth=0, cliccabile=False):
        nodi.append({"carta": carta, "x": x, "y": y, "visibile": True, "cliccabile": cliccabile,
                     "vuoto": carta is None, "depth": depth, "carte": n})

    tallone, scarti = data.get("tallone", []), data.get("scarti", [])
    nodo("##" if tallone else None, 24, y_alto, len(tallone), len(tallone))
    stanza = data.get("stanza", [])
    for i in range(CARTE_STANZA):
        pila = stanza[i] if i < len(stanza) else []
        nodo(pila[-1] if pila else None, x_stanza + i * passo, y_alto, cliccabile=bool(pila))
    nodo(scarti[-1] if scarti else None, x_scarti, y_alto, len(scarti), len(scarti))

    nodi.append({"tipo": "contatore", "label": "Punti vita", "valore": data.get("vita", 0),
                 "x": 24, "y": y_basso, "visibile": True, "cliccabile": False})
    pila = (data.get("arma") or [[]])[0]
    if not pila:
        nodo(None, x_stanza, y_basso)
    for k, carta in enumerate(pila):
        nodo(carta, x_stanza + k * 24, y_basso, len(pila) if k == len(pila) - 1 else 0, k)
    return nodi
