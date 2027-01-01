"""
core/tavolo_mano.py
===================
Dove stanno le carte sul tavolo della partita a mano: la disposizione delle zone secondo
il Designer (configurazione del wizard) e la misura delle carte. Senza interfaccia: la usano
la finestra dell'applicazione (``ui/gioca_partita.py::Tavolo``) e la versione web (``web/mano.py``).
"""
import math

from core import geometria
from core.geometria import (altezza_serpente, arco_in_rettangolo, carta_arco, cornice_in_rettangolo,
                            misura as misura_cornice, misura_stella, posti_celle, posto_in_cerchio,
                            quadro_figura, ripartisci as ripartisci_lati, serpente, spazi_ventagli,
                            stella_in_rettangolo, versi_figura)
from core.geometria import disposizione as disposizione_zona
from core.lingua import tr, trn
from giochi.costanti import SEMI_ICON
from ui import dsl_vincoli, scala_tavolo

#: zone a più pile (liste di liste) e come si dispongono
_IN_COLONNA = ("colonne", "flauto_di_pan")       # pile affiancate, carte a ventaglio in giù
_IN_RIGA = ("righe", "file_aperte")               # pile una sotto l'altra, ventaglio a destra
_PASSO_VENTAGLIO = 0.3                             # griglie a righe sovrapposte: passo tra le righe, in carte
_A_GRIGLIA = ("griglia",)                          # celle, si vede la carta in cima
_IN_CERCHIO = ("circolare",)
_A_CORNICE = ("cornice",)                         # pile lungo i lati di un rettangolo, si vede la cima
#: distanza tra due carte scoperte di una colonna, in altezze di carta: di norma e se c'è posto
_VENTAGLIO_STRETTO, _VENTAGLIO_LARGO = 0.24, 0.32
#: spazio in più, in larghezze di carta, per le colonne di una disposizione «figura»
_VENTAGLIO_FIGURA = 1.5
#: altezza sul tavolo di un contatore, rispetto a quella disegnata nel Designer in scala
_ALTO_CONTATORE = 0.6
_SINGOLE = ("pila", "pila_coperta", "scarti", "slot_singolo", "carta_pensata")
_NON_SUPPORTATE = ("griglia_righe",)
#: zone da cui si prende una carta qualsiasi (non la cima): si trascina solo quella
_CARTA_SINGOLA = ("file_aperte", "piramide", "tripeaks")
#: zone fatte di file di posti che si coprono (carta per carta)
_A_FILE = ("piramide", "tripeaks")
#: zone che si possono disporre a stella o a serpente (campo «disposizione» della zona)
_DISPONIBILI = ("pila", "pila_coperta", "colonne", "righe", "griglia", "file_aperte", "basi_seme", "scarti")
#: spazio tra le carte posate a serpente
_SPAZIO_SERPENTE = 6
#: zone che non sono carte del tavolo: non contano per capire le mosse
_FUORI_TAVOLO = ("carta_pensata",)


def regole_con_vincoli(config: dict) -> list[tuple]:
    """[(regola, vincoli)] delle mosse che ne hanno; i vincoli sono quelli di ``ui/dsl_vincoli.py``."""
    regole = []
    for m in config.get("mosse", []):
        try:
            voci = dsl_vincoli.leggi(dsl_vincoli.dividi(str(m.get("param") or ""))[1])
        except ValueError:
            continue
        if voci:
            regole.append((m, voci))
    return regole


class Punto:
    """Un punto, con i nomi di QPointF."""
    __slots__ = ("_x", "_y")

    def __init__(self, x=0.0, y=0.0):
        self._x, self._y = x, y

    def x(self):
        return self._x

    def y(self):
        return self._y


class Rett:
    """Un rettangolo, con i nomi di QRectF che servono alla disposizione."""
    __slots__ = ("_x", "_y", "_w", "_h")

    def __init__(self, x, y, w, h):
        self._x, self._y, self._w, self._h = x, y, w, h

    def x(self):
        return self._x

    def y(self):
        return self._y

    left, top = x, y

    def width(self):
        return self._w

    def height(self):
        return self._h

    def right(self):
        return self._x + self._w

    def bottom(self):
        return self._y + self._h

    def center(self):
        return Punto(self._x + self._w / 2, self._y + self._h / 2)

    def translate(self, dx, dy):
        self._x += dx
        self._y += dy

    def translated(self, dx, dy):
        return Rett(self._x + dx, self._y + dy, self._w, self._h)

    def adjusted(self, sx, su, dx, giu):
        return Rett(self._x + sx, self._y + su, self._w - sx + dx, self._h - su + giu)

    def intersects(self, r):
        return (self._x < r.right() and r.left() < self.right()
                and self._y < r.bottom() and r.top() < self.bottom())


def coperte_della_zona(gioco, nome) -> list | None:
    """Carte coperte di ogni pila della zona, come range di indici dal fondo: le prime
    «<zona>_coperte», tranne le prime «<zona>_scoperte_sotto» (carte posate scoperte
    sotto le coperte, Edvige), o come elenco di indici se il gioco ha «<zona>_girate». None se la zona non ha carte coperte."""
    girate = getattr(gioco, f"{nome}_girate", None)     # coperte sparse: alternate, pile bloccate
    if isinstance(girate, list):
        return girate
    cop = getattr(gioco, f"{nome}_coperte", None)
    if not isinstance(cop, list):
        return None
    sotto = getattr(gioco, f"{nome}_scoperte_sotto", None)
    sotto = sotto if isinstance(sotto, list) else []
    return [range(min(sotto[i], c) if i < len(sotto) else 0, c) for i, c in enumerate(cop)]


def _intervallo_coperte(coperte) -> range | tuple:
    """Le carte coperte di una pila (indici dal fondo): un intero n vale le prime n."""
    return coperte if isinstance(coperte, (range, tuple)) else range(coperte)


class DisposizioneTavolo:
    """
    Calcola posti e carte di tutte le pile (``_calcola``). Chi la usa ha ``f`` (la partita:
    ``core/partita_mano.py::Partita``) e dà la misura del tavolo con ``width()`` e ``height()``,
    quella delle carte con ``proporzione()`` e le classi dei rettangoli e dei punti.
    """
    Rett, Punto = Rett, Punto

    def proporzione(self) -> float:
        """Altezza / larghezza delle carte."""
        return 1.45

    def _rettangoli_zone(self) -> dict:
        """Rettangolo (x, y, w, h) di ogni zona, in coordinate del Designer."""
        des = {d.get("nome"): d for d in self.f.config.get("designer", [])}
        rett, sotto = {}, []
        for z in self.f.zone:
            d = des.get(z["nome"])
            if d:
                rett[z["nome"]] = (d["x"], d["y"], d["w"], d["h"])
            else:
                sotto.append(z)
        if rett:
            x0 = min(r[0] for r in rett.values())
            y = max(r[1] + r[3] for r in rett.values()) + 20
        else:
            x0, y = 0, 0
        x = x0
        for z in sotto:                         # zone senza posizione: in fila sotto
            n = len([k for k in self.f.pile if k[0] == z["nome"]]) or 1
            if z["tipo"] in _A_FILE:
                file = max((k[1][0] for k in self.f.pile if k[0] == z["nome"]), default=0) + 1
                w, h = self._colonne_file(z) * 44, file * 32 + 40
            elif z["tipo"] in _IN_COLONNA:
                w, h = n * 44, 150
            elif z["tipo"] in _IN_RIGA:
                w, h = 160, n * 70
            elif z["tipo"] in _A_CORNICE:
                w, h = 420, 300
            elif z["tipo"] in _SINGOLE + ("contatore",):
                w, h = 40, 64
            else:
                w, h = n * 44, 64
            if x > x0 and x + w > x0 + 480:
                x, y = x0, y + 90
            rett[z["nome"]] = (x, y, w, h)
            x += w + 16
        return rett

    def _disponi(self):
        """Calcola posti e carte di tutte le pile per la dimensione attuale."""
        rett = self._rettangoli_zone()
        if not rett:
            return {}
        x0 = min(r[0] for r in rett.values())
        y0 = min(r[1] for r in rett.values())
        x1 = max(r[0] + r[2] for r in rett.values())
        y1 = max(r[1] + r[3] for r in rett.values())
        m = 18
        larghezza, altezza = self.width() - 2 * m, self.height() - 2 * m - 16
        pile_di = {z["nome"]: len([k for k in self.f.pile if k[0] == z["nome"]]) for z in self.f.zone}
        # cornici: pile di ogni lato, ripartite sulla forma della zona nel Designer
        self._lati = lati_di = {z["nome"]: ripartisci_lati(pile_di[z["nome"]], z.get("lati", ""),
                                                           rett[z["nome"]][2], rett[z["nome"]][3],
                                                           self.proporzione())
                                for z in self.f.zone if z["tipo"] in _A_CORNICE and z["nome"] in rett}

        # Disposizioni (core/geometria.py): le zone a stella sono anelli concentrici e
        # stanno tutte nel rettangolo che le contiene nel Designer, intestato alla zona
        # dell'anello più esterno; le altre la seguono come le basi dentro una cornice.
        disp = {z["nome"]: disposizione_zona(z) if z["tipo"] in _DISPONIBILI else ("", None)
                for z in self.f.zone}
        stelle = {n: a for n, (t, a) in disp.items() if t == "stella" and n in rett}
        self._stella = None
        if stelle:
            capo = max(stelle, key=lambda n: stelle[n])
            gx = min(rett[n][0] for n in stelle)
            gy = min(rett[n][1] for n in stelle)
            rett[capo] = (gx, gy, max(rett[n][0] + rett[n][2] for n in stelle) - gx,
                          max(rett[n][1] + rett[n][3] for n in stelle) - gy)
            self._stella = (capo, stelle, max(stelle.values()))
        # le zone «figura» stanno insieme, con la stessa origine, nel rettangolo che le
        # contiene nel Designer, intestato alla prima
        figure = {n: a for n, (t, a) in disp.items() if t == "figura" and n in rett}
        self._figura = None
        if figure:
            capo_f = next(iter(figure))
            gx = min(rett[n][0] for n in figure)
            gy = min(rett[n][1] for n in figure)
            rett[capo_f] = (gx, gy, max(rett[n][0] + rett[n][2] for n in figure) - gx,
                            max(rett[n][1] + rett[n][3] for n in figure) - gy)
            fx, fy, fw, fh = quadro_figura([p for a in figure.values() for p in a], self.proporzione())
            zone_f = {z["nome"]: z for z in self.f.zone}
            versi = {n: versi_figura(zone_f[n]) for n in figure}
            spazi = spazi_ventagli([(a, versi[n]) for n, a in figure.items()], self.proporzione())
            #: zona → [(verso, spazio)] delle pile che si aprono a ventaglio
            self._ventagli_figura = {n: list(zip(versi[n], sp)) for n, sp in zip(figure, spazi) if versi[n]}
            if any(z["nome"] in figure and z["tipo"] in _IN_COLONNA and not versi[z["nome"]]
                   for z in self.f.zone):
                fh += _VENTAGLIO_FIGURA     # sotto le colonne resta posto per le carte
            self._figura = (capo_f, figure, (fx, fy, fw, fh))

        def carte_serpente(nome):
            """Carte da far stare nella zona a serpente. La misura non cambia durante la
            partita: tutto il mazzo, o quelle distribuite all'inizio se nessuna mossa
            aggiunge carte alla zona (la treccia di Long Braid può solo accorciarsi)."""
            ora = max((len(self.f.pile[k]) for k in self.f.pile if k[0] == nome), default=0)
            riceve = any(nome in str(m.get("a_zona", "")).replace(" ", "").split(",")
                         for m in self.f.config.get("mosse", []))
            iniziali = [d.get("carte") for d in self.f.config.get("distrib", [])
                        if d.get("zona") == nome and d.get("schema") == "n_carte"]
            if iniziali and not riceve:
                return max(ora, sum(iniziali))
            return max(ora, len(getattr(self.f.gioco, "_mazzo_orig", []) or []))

        # Le x seguono il Designer (scalate sulla larghezza della finestra); in altezza
        # ogni zona occupa solo lo spazio che le serve e le zone sotto salgono, così
        # le carte sono grandi quanto il tavolo permette e le righe stanno vicine.
        s = larghezza / max(1, x1 - x0)
        etichetta = 22                          # spazio per il nome sopra ogni zona

        # zone «celle» disegnate dentro un'altra zona «celle» (le basi in mezzo al quadrato,
        # il Sultano al centro): usano la stessa griglia di posti della zona che le contiene
        con_celle = [n for n, (t, _) in disp.items() if t == "celle" and n in rett]
        annidate = {}
        for a in con_celle:
            for b in con_celle:
                ra, rb = rett[a], rett[b]
                if (a != b and ra[2] * ra[3] < rb[2] * rb[3]
                        and ra[0] >= rb[0] - 1e-6 and ra[1] >= rb[1] - 1e-6
                        and ra[0] + ra[2] <= rb[0] + rb[2] + 1e-6
                        and ra[1] + ra[3] <= rb[1] + rb[3] + 1e-6
                        and (a not in annidate or rb[2] * rb[3] > rett[annidate[a]][2] * rett[annidate[a]][3])):
                    annidate[a] = b
        self._annidate = annidate

        def larghezza_max():
            """La carta più larga con cui le pile affiancate stanno nelle loro zone."""
            cw = 140.0
            for z in self.f.zone:
                n = pile_di[z["nome"]]
                if not n or z["nome"] in annidate \
                        or disp[z["nome"]][0] not in ("", "triangolo", "celle", "trapunta"):
                    continue                    # stella e serpente: si misurano a parte
                w, h = rett[z["nome"]][2] * s, rett[z["nome"]][3] * s
                colonne, _ = self._forma(z, n, w, h)
                if disp[z["nome"]][0] in ("triangolo", "celle"):
                    cw = min(cw, (w + 14) / colonne - 14)
                elif disp[z["nome"]][0] == "trapunta":
                    passo = (1 + self.proporzione()) / 2             # in larghezze di carta
                    cw = min(cw, (w - 3 * colonne) / ((colonne - 1) * passo + self.proporzione()))
                elif z["tipo"] == "basi_seme" and n > 1 and h > w * 1.5:
                    cw = min(cw, w - 6)                 # basi una sotto l'altra
                elif z["tipo"] in _IN_COLONNA + _A_GRIGLIA + ("basi_seme",) or self._file_a_colonne(z):
                    if z["tipo"] in _A_GRIGLIA and (self._righe_per_seme(z["nome"], self._forma(z, n, w, h)[1])
                                                    or self._valori_colonne(z["nome"])):
                        cw = min(cw, w / (colonne + 0.7) - 6)   # c'è anche la colonna dei semi
                    else:
                        if z["nome"] in getattr(self, "_attorno", {}):
                            w -= rett[self._attorno[z["nome"]]][2] * s     # la zona in mezzo toglie spazio
                        cw = min(cw, w / colonne - 6)
                elif z["tipo"] in _A_FILE:
                    cw = min(cw, w / self._colonne_file(z) - 4)
                elif z["tipo"] in _IN_CERCHIO:
                    # le carte vicine nel cerchio non devono sovrapporsi. Con «cerchio» il
                    # diametro scelto nel Designer non cambia la carta (si può sovrapporre):
                    # la misura è quella che avrebbe un cerchio grande quanto il tavolo
                    if disposizione_zona(z)[0] == "cerchio":
                        w = h = min(larghezza, altezza)
                    anelli = 2 if z["nome"] in getattr(self, "_anelli", {}) else 0   # il cerchio dentro
                    cw = min(cw, min(w, h) / (n / math.pi * self.proporzione()
                                              + (2 + 2 * anelli / 2) * self.proporzione()))
                elif z["tipo"] in _A_CORNICE and disposizione_zona(z)[0] == "arco":
                    # le pile vicine sull'arco non devono sovrapporsi
                    cw = min(cw, carta_arco(n, w, h, self.proporzione()))
                elif z["tipo"] in _A_CORNICE:
                    # le carte della fila più lunga della cornice stanno affiancate
                    cw = min(cw, w / misura_cornice(lati_di[z["nome"]])[0] - 6)
            for z in self.f.zone:
                if disp[z["nome"]][0] == "specchio" and pile_di[z["nome"]]:
                    # due file aperte verso l'esterno (fino a 6 carte senza stringersi) e il centro
                    cw = min(cw, rett[z["nome"]][2] * s / (2 * (1 + 5 * 0.35) + 1.4))
            # pile singole e contatori hanno larga una carta, anche se il loro riquadro nel
            # Designer è più stretto: non devono uscire a destra né coprire la zona accanto
            for a in self.f.zone:
                una_pila = a["tipo"] in _SINGOLE + ("contatore",) or (
                    pile_di[a["nome"]] == 1 and a["tipo"] == "basi_seme")
                # anche le basi una sotto l'altra sono larghe una carta
                una_pila = una_pila or (a["tipo"] == "basi_seme" and a["nome"] in rett
                                        and rett[a["nome"]][3] > rett[a["nome"]][2] * 1.5)
                if not una_pila or a["nome"] not in rett or a["nome"] in figure \
                        or a["nome"] in annidate:
                    continue
                ax, ay, aw, ah = rett[a["nome"]]
                libero = (x1 - ax) * s + m - 4                  # fino al bordo del tavolo
                for nome, (bx, by, bw, bh) in rett.items():
                    # anche se nel Designer i due riquadri si accavallano un poco
                    # (tallone e pozzo di Francese)
                    accanto = bx >= ax + aw / 2 and by < ay + ah and ay < by + bh
                    if nome != a["nome"] and accanto:
                        libero = min(libero, (bx - ax) * s - 6)
                cw = min(cw, libero)
            if self._stella:
                # le carte della stella stanno affiancate nel suo rettangolo
                cw = min(cw, rett[self._stella[0]][2] * s / misura_stella(self._stella[2], 1, 1)[0])
            if self._figura:
                cw = min(cw, rett[self._figura[0]][2] * s / self._figura[2][2])
            return max(30.0, cw)

        def serve(z, cw, ch):
            """Altezza che serve alla zona z con carte cw × ch."""
            n = pile_di[z["nome"]] or 1
            w, h = rett[z["nome"]][2] * s, rett[z["nome"]][3] * s
            _, righe = self._forma(z, n, w, h)
            if self._figura and z["nome"] in self._figura[1]:
                return self._figura[2][3] * cw      # tutta la figura
            if self._stella and z["nome"] in self._stella[1]:
                # tutta la stella (l'anello più esterno contiene gli altri)
                return misura_stella(self._stella[2], cw, ch)[1]
            if disp[z["nome"]][0] == "serpente":
                # tutte le carte a serpente, una fila sotto l'altra per ogni pila
                return n * altezza_serpente(carte_serpente(z["nome"]), w, cw, ch, _SPAZIO_SERPENTE) \
                    + (n - 1) * (ch + _SPAZIO_SERPENTE)
            if disp[z["nome"]][0] == "trapunta":
                return (righe - 1) * ((cw + ch) / 2 + 3) + ch
            if disp[z["nome"]][0] in ("triangolo", "celle"):
                return (max(y for _, y in posti_celle(z, n)) + 1) * (ch + 6)
            if z["tipo"] in _IN_COLONNA or self._file_a_colonne(z):
                return ch * 2.6 if righe == 1 else righe * ch * 2
            if disp[z["nome"]][0] in ("specchio", "due_colonne"):
                return (n + 1) // 2 * (ch + 6)
            if z["tipo"] in _IN_RIGA:
                return n * (ch + 6)
            if z["tipo"] == "contatore":
                return h * _ALTO_CONTATORE         # la misura è quella scelta nel Designer
            if z["tipo"] in _A_FILE:
                return (self._file_piramide(z["nome"]) + 1) * ch / 2
            if z["tipo"] in _IN_CERCHIO and disposizione_zona(z)[0] == "cerchio":
                # il diametro è quello disegnato nel Designer, qualunque sia la carta: le carte
                # non si rimpiccioliscono e un cerchio può coprire quello che ha dentro
                return min(w, h, altezza)
            if z["tipo"] in _IN_CERCHIO:
                # il diametro che basta perché le carte del cerchio non si sovrappongano
                serve_d = (n / math.pi * self.proporzione() + 2 * self.proporzione()) * cw
                dentro_n = getattr(self, "_anelli", {}).get(z["nome"])
                if dentro_n:
                    # attorno a un altro cerchio: il suo diametro più una carta per parte
                    serve_d = max(serve_d, serve(zone_n[dentro_n], cw, ch) + 2 * ch + 24)
                return min(min(w, h), serve_d)
            if z["tipo"] in _A_CORNICE and disposizione_zona(z)[0] == "arco":
                # l'arco del Designer; con carte più piccole si abbassa con loro
                return min(h, h * cw / max(1.0, carta_arco(n, w, h, self.proporzione())))
            if z["tipo"] in _A_CORNICE:
                # le carte della colonna più alta, con le file in cima e in fondo
                spazio = etichetta if z["nome"] in impilate else 6
                return misura_cornice(lati_di[z["nome"]])[1] * (ch + spazio) - spazio
            if z["tipo"] == "basi_seme" and h > w * 1.5:
                return n * (ch + 6)
            if z["tipo"] in _A_GRIGLIA and self._a_ventaglio(z["nome"]):
                return ch + (righe - 1) * ch * _PASSO_VENTAGLIO
            return righe * (ch + 6)

        zone_n = {z["nome"]: z for z in self.f.zone}

        def dentro(a, b):
            """La zona a sta dentro il rettangolo della zona b nel Designer."""
            ra, rb = rett[a], rett[b]
            return (ra[0] >= rb[0] - 1e-6 and ra[1] >= rb[1] - 1e-6
                    and ra[0] + ra[2] <= rb[0] + rb[2] + 1e-6 and ra[1] + ra[3] <= rb[1] + rb[3] + 1e-6)

        # Zone dentro una cornice (le basi in mezzo alla cornice) o dentro un cerchio (il
        # mazzetto centrale dell'Orologio di Watch): seguono la zona che le contiene invece
        # di impilarsi sotto le altre (o finire in cima al tavolo, sotto una carta del cerchio)
        interne = {a: b for b in rett if zone_n.get(b, {}).get("tipo") in _A_CORNICE + _IN_CERCHIO
                   for a in rett if a != b and dentro(a, b)}
        # Una zona a colonne con dentro, in mezzo, un'altra zona (la Spina dorsale di Backbone tra
        # le Costole): le sue pile si dispongono ai due lati della zona interna, che la segue
        self._attorno = {}
        for b in rett:
            zb = zone_n.get(b, {})
            if zb.get("tipo") not in _IN_COLONNA or disp.get(b, ("", None))[0] or b in interne:
                continue
            for a in rett:
                if (a != b and a not in interne and not disp.get(a, ("", None))[0] and dentro(a, b)
                        and rett[a][0] > rett[b][0] + 1e-6
                        and rett[a][0] + rett[a][2] < rett[b][0] + rett[b][2] - 1e-6):
                    self._attorno[b] = a
                    interne[a] = b
                    break
        # cerchi concentrici (Big Ben: le pile attorno all'orologio delle basi)
        self._anelli = {b: a for a, b in interne.items()
                        if zone_n.get(a, {}).get("tipo") in _IN_CERCHIO
                        and zone_n.get(b, {}).get("tipo") in _IN_CERCHIO}
        if self._stella:
            # gli anelli interni della stella stanno nel rettangolo dell'anello esterno
            interne.update({a: self._stella[0] for a in self._stella[1] if a != self._stella[0]})
        interne.update(annidate)
        if self._figura:
            capo_f = self._figura[0]
            interne.update({a: capo_f for a in self._figura[1] if a != capo_f})
            # un contatore disegnato dentro la figura resta al suo posto in mezzo alle carte
            interne.update({a: capo_f for a in rett if a != capo_f and a not in self._figura[1]
                            and zone_n.get(a, {}).get("tipo") == "contatore" and dentro(a, capo_f)})
        nomi = [z["nome"] for z in self.f.zone if z["nome"] in rett and z["nome"] not in interne]
        # cornici con dentro zone una sopra l'altra (le basi di Box Kite): tra le file serve
        # lo spazio per i loro nomi, se no le carte della fila sopra li coprono
        impilate = {}
        for b in nomi:
            if zone_n[b]["tipo"] not in _A_CORNICE or disposizione_zona(zone_n[b])[0] == "arco":
                continue
            dentro_b = sorted((a for a, c in interne.items() if c == b), key=lambda a: rett[a][1])
            coppie = [(a, c) for a, c in zip(dentro_b, dentro_b[1:])
                      if rett[a][1] + rett[a][3] <= rett[c][1] + 1e-6
                      and rett[a][0] < rett[c][0] + rett[c][2] and rett[c][0] < rett[a][0] + rett[a][2]]
            if coppie:
                impilate[b] = coppie

        def sopra(a, b):
            """La zona a sta tutta sopra la zona b nel Designer."""
            ra, rb = rett[a], rett[b]
            return ra[1] + ra[3] <= rb[1] + 1e-6

        def impila(cw):
            """y (dall'alto del tavolo) e altezza di ogni zona, e l'altezza totale."""
            ch = cw * self.proporzione()
            alto = {n: serve(zone_n[n], cw, ch) for n in nomi}
            y = {}
            for n in sorted(nomi, key=lambda n: rett[n][1]):
                y[n] = max((y[a] + alto[a] + etichetta for a in y if sopra(a, n)), default=0)
                if zone_n[n]["tipo"] in _IN_CERCHIO and disposizione_zona(zone_n[n])[0] == "cerchio":
                    # il cerchio ha il diametro del Designer, ma non esce dal tavolo
                    alto[n] = max(1.0, min(alto[n], altezza - y[n]))
            return y, alto, max(y[n] + alto[n] for n in nomi)

        cw = larghezza_max()
        while cw > 30 and impila(cw)[2] > altezza:
            cw *= 0.97
        self.cw = cw
        self.ch = cw * self.proporzione()
        y, alto, _ = impila(cw)
        # Con la misura delle carte così trovata, ogni zona scende verso il suo posto del
        # Designer (in proporzione all'altezza del tavolo) finché sotto resta lo spazio che
        # serve alle altre: il tavolo somiglia al disegno senza rimpicciolire le carte
        sotto_di = {n: [b for b in nomi if sopra(n, b)] for n in nomi}
        resto = {}                              # dalla cima della zona al fondo del tavolo
        for n in sorted(nomi, key=lambda n: -rett[n][1]):
            resto[n] = alto[n] + max((etichetta + resto[b] for b in sotto_di[n] if b in resto), default=0)
        for n in sorted(nomi, key=lambda n: rett[n][1]):
            voluta = (rett[n][1] - y0) / max(1, y1 - y0) * altezza
            # le zone alla stessa altezza nel Designer restano allineate
            limite = min(altezza - resto[a] for a in nomi if abs(rett[a][1] - rett[n][1]) <= 6)
            basso = max((y[a] + alto[a] + etichetta for a in nomi if sopra(a, n)), default=0)
            y[n] = max(y[n], min(voluta, limite), basso)
        fondo = m + 16 + altezza
        risultato = {}
        for n in nomi:
            x, _, w, _ = rett[n]
            top = m + 16 + y[n]
            h = alto[n]
            if zone_n[n]["tipo"] in _IN_COLONNA:
                # i ventagli delle colonne si allungano fino alla zona sotto o al fondo
                sotto = [m + 16 + y[b] - etichetta for b in nomi if b != n and sopra(n, b)
                         and rett[b][0] < x + w and rett[b][0] + rett[b][2] > x]
                h = max(h, min(sotto, default=fondo) - top)
            risultato[n] = self.Rett(m + (x - x0) * s, top, w * s, h)
        for a, b in interne.items():
            if a in annidate or (self._stella and a in self._stella[1]) \
                    or (self._figura and a in self._figura[1]):
                risultato[a] = risultato[b]     # stessi posti / anello della stella
                continue
            # stessa posizione relativa nel rettangolo della cornice, centrata in verticale
            # sul suo posto del Designer; l'altezza è quella che serve alla zona
            ra, rb, R = rett[a], rett[b], risultato[b]
            h = serve(zone_n[a], self.cw, self.ch)
            if zone_n[a]["tipo"] in _IN_CERCHIO and disposizione_zona(zone_n[a])[0] == "cerchio":
                h *= min(1.0, R.height() / max(1.0, rb[3] * s))     # in scala col cerchio che lo contiene
            cy = R.top() + (ra[1] + ra[3] / 2 - rb[1]) / max(1e-6, rb[3]) * R.height()
            risultato[a] = self.Rett(m + (ra[0] - x0) * s, cy - h / 2, ra[2] * s, h)
        # le zone impilate in una cornice si allontanano quanto basta per il nome della seconda
        for coppie in impilate.values():
            for a, c in coppie:
                manca = self.ch + etichetta - (risultato[c].top() - risultato[a].top())
                if manca > 0:
                    risultato[a] = risultato[a].translated(0, -manca / 2)
                    risultato[c] = risultato[c].translated(0, manca / 2)
        # le pile dentro il cerchio interno (tallone e pozzo di Big Ben) stanno affiancate
        # al centro, nell'ordine in cui sono nel Designer
        for anello in self._anelli.values():
            al_centro = sorted((n for n, b in interne.items()
                                if b == anello and zone_n[n]["tipo"] not in _IN_CERCHIO),
                               key=lambda n: rett[n][0])
            centro = risultato[anello].center()
            sinistra = centro.x() - (len(al_centro) * (self.cw + 14) - 14) / 2
            for i, n in enumerate(al_centro):
                risultato[n] = self.Rett(sinistra + i * (self.cw + 14), centro.y() - self.ch / 2,
                                      self.cw, self.ch)
        # una zona stretta disegnata tra le due file di una zona a specchio (le basi di
        # Fortress) sta in mezzo al corridoio, dove le file non arrivano
        for b in nomi:
            if disp[b][0] != "specchio":
                continue
            for a in nomi:
                if a != b and rett[a][2] < rett[b][2] / 2 and dentro(a, b):
                    ra = risultato[a]
                    risultato[a] = self.Rett(risultato[b].center().x() - self.cw / 2, ra.top(),
                                          self.cw, ra.height())
        #: per mettere i pulsanti del Designer rispetto alle zone vicine
        self._trasformazione = (rett, risultato, x0, s, m)
        return risultato

    def _ala_sinistra(self, nome, zone_r) -> bool:
        """La zona a righe è l'ala sinistra di un tavolo a due ali (Chessboard, Streets and
        Alleys): alla sua destra c'è un'altra zona a righe e alla sua sinistra nessuna.
        Le sue file si aprono verso sinistra, lontano dal centro."""
        R = zone_r[nome]
        ali = [zone_r[z["nome"]] for z in self.f.zone
               if z["nome"] != nome and z["tipo"] in _IN_RIGA and z["nome"] in zone_r
               and not disposizione_zona(z)[0]]
        ali = [a for a in ali if a.top() < R.bottom() and R.top() < a.bottom()]
        return (not disposizione_zona(next(z for z in self.f.zone if z["nome"] == nome))[0]
                and any(a.left() >= R.right() for a in ali)
                and not any(a.right() <= R.left() for a in ali))

    def _file_a_colonne(self, z) -> bool:
        """Zona file_aperte con le file affiancate (nel Designer è una riga di pile, Archway):
        ogni fila è una colonna a ventaglio verso il basso, con tutte le carte visibili."""
        if z["tipo"] != "file_aperte":
            return False
        d = next((d for d in self.f.config.get("designer", []) if d.get("nome") == z["nome"]), {})
        return d.get("tipo") == "riga" or int(d.get("props", {}).get("n_cols", 1) or 1) > 1

    def _a_ventaglio(self, nome) -> bool:
        """La griglia ha le righe sovrapposte (Babette): le carte di una colonna si coprono e
        restano giocabili quelle con un buco sotto («sotto_libera»)."""
        mosse = self.f.config.get("mosse", [])
        if any(m.get("effetto") == "scivola" and m.get("a_zona") == nome for m in mosse):
            return False        # le righe scivolano di lato: carte affiancate, non coperte
        return any(m.get("a_zona") == nome or m.get("da_zona") == nome
                   for m in mosse if "sotto_libera" in str(m.get("param", "")))

    def _righe_per_seme(self, nome, righe) -> bool:
        """La griglia ha una riga per seme: le carte vanno al loro posto
        (posto_della_carta) e le pile sono un multiplo dei semi."""
        n_semi = len(self.f.gioco.SEMI)
        return righe == n_semi and any(
            m.get("a") == "posto_della_carta(zona)" and m.get("a_zona") == nome
            for m in self.f.config.get("mosse", []))

    def _valori_colonne(self, nome) -> tuple:
        """I valori delle colonne di una griglia col vincolo «riga_del_seme» (Sofia), o ()."""
        return next((dsl_vincoli.valori_di(v["riga_del_seme"])
                     for m, v in regole_con_vincoli(self.f.config)
                     if "riga_del_seme" in v and m.get("a_zona") == nome), ())

    def _colonne_file(self, z) -> int:
        """Carte affiancate nella fila più larga: la piramide ha tante carte quante file,
        il TriPeaks la sua base condivisa."""
        file = self._file_piramide(z["nome"])
        return geometria.larghezza_tripeaks(file) if z["tipo"] == "tripeaks" else file

    def _file_piramide(self, nome) -> int:
        return max((k[1][0] for k in self.f.pile if k[0] == nome), default=0) + 1

    def _forma(self, z, n, w, h) -> tuple[int, int]:
        """(colonne, righe) in cui si dispongono le n pile della zona z larga w e alta h."""
        if z["tipo"] in _DISPONIBILI and disposizione_zona(z)[0] in ("triangolo", "celle"):
            posti = posti_celle(z, n)
            return (math.ceil(max(x for x, _ in posti) + 1),
                    math.ceil(max(y for _, y in posti) + 1))
        if z["tipo"] in _IN_COLONNA or self._file_a_colonne(z):
            d = next((d for d in self.f.config.get("designer", [])
                      if d.get("nome") == z["nome"]), {})
            props = d.get("props", {})
            colonne = int(props.get("n_cols") or props.get("n") or n)
            if z["tipo"] == "colonne" and 1 < colonne < n:     # più file di colonne
                return colonne, math.ceil(n / colonne)
            return n, 1
        if z["tipo"] in _IN_RIGA:
            return 1, n
        d = next((d for d in self.f.config.get("designer", []) if d.get("nome") == z["nome"]), {})
        props = d.get("props", {})
        g = self.f.gioco_mostrato
        if any(m.get("a") == "posto_della_carta(zona)" and m.get("a_zona") == z["nome"]
               for m in self.f.config.get("mosse", [])) \
                and n == len(g.SEMI) * (len(g.VALORI) - 1):
            colonne = len(g.VALORI) - 1         # una riga per seme, con il mazzo scelto
        elif props.get("n_cols"):
            colonne = max(1, min(int(props["n_cols"]), n))   # mai più colonne delle pile
        elif d.get("tipo") == "colonna" or (not d and h > w * 1.5):
            colonne = 1
        elif d.get("tipo") == "riga" or w >= h:
            colonne = n
        else:
            colonne = max(1, round(math.sqrt(n)))
        return colonne, max(1, math.ceil(n / colonne))

    def _posa(self, chiave, posto, carte, coperte, ventaglio=None, solo_cima=False, fondo=None):
        """Posto e carte di una pila; ventaglio = (dx, dy) tra carte scoperte;
        coperte = quante carte coperte dal fondo, o il range dei loro indici;
        fondo = il ventaglio verso il basso si stringe per non superarlo."""
        coperte = _intervallo_coperte(coperte)
        self._posti[chiave] = posto
        self._coperte_pile[chiave] = coperte
        if solo_cima:
            carte_vis = [(len(carte) - 1, carte[-1])] if carte else []
        else:
            carte_vis = list(enumerate(carte))
        x, y = posto.left(), posto.top()
        if ventaglio and len(carte) > 1:
            dx, dy = ventaglio
            # comprime il ventaglio se la pila uscirebbe dal tavolo
            spazio_y = min(self.height() - 8, fondo or self.height()) - self.ch - posto.top()
            spazio_x = self.width() - 8 - self.cw - posto.left()
            passi = sum(0.45 if i in coperte else 1 for i in range(len(carte) - 1))
            if dy and passi * dy > spazio_y:
                dy = max(4, spazio_y / passi)
            if dx < 0:
                spazio_x = posto.left() - 8             # ventaglio verso sinistra
            if passi * abs(dx) > spazio_x:
                dx = math.copysign(max(4, spazio_x / passi), dx)
        else:
            dx = dy = 0
        if dx < 0:
            # ventaglio verso sinistra: delle carte coperte dalla successiva si vede il bordo
            # destro, che porta un indice dritto (largo al più quanto il bordo che si vede)
            self._indici_destra.update({(chiave, i): -dx for i, _ in carte_vis[:-1] if i not in coperte})
        for i, c in carte_vis:
            r = self.Rett(x, y, posto.width(), posto.height())     # coricata nella trapunta
            self._carte.append((r, chiave, i, i in coperte))
            f = 0.45 if i in coperte else 1
            x += dx * f
            y += dy * f

    def _calcola(self):
        self._carte, self._posti = [], {}
        self._coperte_pile = {}      # chiave → indici delle carte coperte
        self._indici_destra = {}     # (chiave, indice) → larghezza del bordo destro in vista
        zone_r = self._disponi()
        g, cw, ch = self.f.gioco_mostrato, self.cw, self.ch
        girate = self.f.carte_girate()          # talloni con la prima carta scoperta
        senza_nome = set(getattr(self, "_anelli", {}).values())    # cadrebbe sotto il cerchio esterno
        self._angoli = {}           # chiave (o chiave e carta) → gradi di inclinazione («figura»)
        self._stese = set()         # pile con le carte stese ciascuna al suo posto («figura»)
        self._semi_righe = []       # (rettangolo, seme) accanto alle righe delle griglie per seme
        self._y_riga_seme = {}      # seme → y della sua riga in una griglia per seme
        for z in self.f.zone:
            nome, tipo = z["nome"], z["tipo"]
            R = zone_r.get(nome)
            if R is None:
                continue
            chiavi = [k for k in self.f.pile if k[0] == nome]
            coperte = coperte_della_zona(g, nome)
            if tipo == "contatore":
                self._contatore = getattr(self, "_contatore", {})
                self._contatore[nome] = self.Rett(R.left(), R.top(), R.width(), R.height())
                continue
            n = len(chiavi)
            disp = disposizione_zona(z)[0] if tipo in _DISPONIBILI else ""
            if disp == "stella" and self._stella and nome in self._stella[1]:
                # pile sull'anello della stella, si vede la cima (core/geometria.py)
                anello, anello_max = self._stella[1][nome], self._stella[2]
                Rs = zone_r[self._stella[0]]
                posti = stella_in_rettangolo(anello, n, anello_max, Rs.left(), Rs.top(),
                                             Rs.width(), Rs.height(), cw, ch)
                if nome != self._stella[0]:         # un solo nome, sull'anello esterno
                    senza_nome.add(nome)
                ordine = chiavi
                mazzo = getattr(self.f.gioco, "_mazzo_orig", None)
                if tipo == "basi_seme" and mazzo and any(
                        d.get("zona") == nome and d.get("schema") == "prima_carta"
                        for d in self.f.config.get("distrib", [])):
                    # la base della carta iniziale è il primo posto (in alto a sinistra)
                    primo = next((i for i, k in enumerate(chiavi) if k[1] == mazzo[0][1]), 0)
                    ordine = chiavi[primo:] + chiavi[:primo]
                for i, (k, (x, y)) in enumerate(zip(ordine, posti)):
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    self._posa(k, self.Rett(x, y, cw, ch), self.f.pile[k], cop, solo_cima=True)
                continue
            if disp == "figura" and self._figura and nome in self._figura[1]:
                fx, fy, fw, fh = self._figura[2]
                Rf = zone_r[self._figura[0]]
                x0 = Rf.center().x() - (fx + fw / 2) * cw
                y0 = Rf.top() - fy * cw
                posti_f = self._figura[1][nome]
                # una pila sola con più posti si stende: la carta in cima al primo posto,
                # quella sotto al secondo, e così via (l'arco di Ventaglio)
                stesa = len(chiavi) == 1 and len(posti_f) > 1
                if stesa:
                    self._stese.add(chiavi[0])
                for i, (x, y, a) in enumerate(posti_f[:len(chiavi)] if not stesa else posti_f):
                    k = chiavi[0 if stesa else i]
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    cx, cy = x0 + x * cw, y0 + y * cw
                    if a % 180 == 90:       # coricata: disegna_carta la gira da sé
                        posto = self.Rett(cx - ch / 2, cy - cw / 2, ch, cw)
                    else:
                        posto = self.Rett(cx - cw / 2, cy - ch / 2, cw, ch)
                    carte = self.f.pile[k]
                    if tipo == "pila_coperta":
                        cop = len(carte) - (k in girate)
                    angolo = a if a % 90 else 0
                    if stesa:
                        if i == 0:
                            self._posti[k] = posto
                            self._coperte_pile[k] = set()
                            self._angoli[k] = angolo
                        j = len(carte) - 1 - i          # l'indice della carta di questo posto
                        if j >= 0:
                            self._carte.append((posto, k, j, False))
                            self._angoli[(k, j)] = angolo
                        continue
                    if angolo:
                        self._angoli[k] = angolo
                    verso, spazio = self._ventagli_figura.get(nome, [("", None)] * (i + 1))[i]
                    if verso:
                        vx, vy = geometria.VERSI_FIGURA[verso]
                        passo = cw * 0.3 if vx else ch * 0.24
                        salti = max(1, len(carte) - 1)
                        if spazio is not None:      # non copre le pile vicine
                            passo = min(passo, spazio * cw / salti)
                        # né esce dal tavolo o copre una zona accanto alla figura (il tallone)
                        if vx:
                            bordo = max([4] + [
                                r.left() + cw + 6 for a, r in zone_r.items()
                                if a not in self._figura[1] and r.left() + cw < posto.left()
                                and r.top() < posto.bottom() and r.top() + ch > posto.top()])
                            libero = min(posto.left() - bordo, self.width() - 8 - posto.right())
                        else:
                            libero = min(posto.top() - 4, self.height() - 8 - posto.bottom())
                        passo = max(4, min(passo, 2 * libero / salti))
                        meta = passo * (len(carte) - 1) / 2 if carte else 0
                        posto = posto.translated(-vx * meta, -vy * meta)    # centrata sul suo posto
                        self._posa(k, posto, carte, cop, (vx * passo, vy * passo))
                    elif tipo in _IN_COLONNA and nome not in self._ventagli_figura:
                        self._posa(k, posto, carte, cop, (0, ch * 0.24))
                    else:
                        self._posa(k, posto, carte, cop, solo_cima=True)
                continue
            if disp == "serpente":
                # carte affiancate senza sovrapporsi; al bordo si scende e si torna indietro
                y = R.top()
                for k in chiavi:
                    carte = self.f.pile[k]
                    posti = serpente(len(carte), R.left(), y, R.width(), cw, ch, _SPAZIO_SERPENTE)
                    self._posti[k] = self.Rett(R.left(), y, cw, ch)
                    for i, (x, yy) in enumerate(posti):
                        self._carte.append((self.Rett(x, yy, cw, ch), k, i, False))
                    y += altezza_serpente(max(1, len(carte)), R.width(), cw, ch,
                                          _SPAZIO_SERPENTE) + ch + _SPAZIO_SERPENTE
                continue
            if disp == "specchio":
                # file a coppie ai lati del centro (Fortress): le pari a sinistra, aperte verso
                # sinistra, le dispari a destra; la carta giocabile è la più esterna
                passo = max(ch + 6, min(R.height(), self.height() - R.top() - 8) / max(1, (n + 1) // 2))
                meta = R.width() / 2 - cw * 0.7                 # spazio di una fila
                for i, k in enumerate(chiavi):
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    carte = self.f.pile[k]
                    verso = -1 if i % 2 == 0 else 1
                    dx = min(cw * 0.45, max(0, meta - cw) / max(1, len(carte) - 1))
                    x = R.center().x() + verso * cw * 0.7 - (cw if verso < 0 else 0)
                    self._posa(k, self.Rett(x, R.top() + (i // 2) * passo, cw, ch), carte, cop,
                               (verso * dx, 0))
                continue
            if tipo == "tripeaks":
                file = self._file_piramide(nome)
                larga = geometria.larghezza_tripeaks(file)
                px = min(max(cw + 4, R.width() / larga), cw * 1.4)
                py = ch / 2
                x0 = R.left() + (R.width() - larga * px) / 2 if R.width() > larga * px else R.left()
                xp = geometria.posti_tripeaks(file)
                piramide = getattr(self.f.gioco, nome, [])
                for k in chiavi:
                    r, c = k[1]
                    # coperta (girata) finché un'altra carta la copre
                    cop = 0 if geometria.libera_tripeaks(piramide, r, c) else 1
                    self._posa(k, self.Rett(x0 + xp[(r, c)] * px, R.top() + r * py, cw, ch),
                               self.f.pile[k], cop, solo_cima=True)
                continue
            if tipo == "piramide":
                file = self._file_piramide(nome)
                px = min(max(cw + 4, R.width() / file), cw * 1.4)
                py = ch / 2
                x0 = R.left() + (R.width() - file * px) / 2 if R.width() > file * px else R.left()
                for k in chiavi:
                    r, c = k[1]
                    self._posa(k, self.Rett(x0 + (file - 1 - r) * px / 2 + c * px, R.top() + r * py,
                                         cw, ch), self.f.pile[k], 0, solo_cima=True)
                continue
            if disp in ("triangolo", "celle"):
                # ogni pila al suo posto della griglia (piramidi, croci, quadrati): si vede la cima
                madre = self._annidate.get(nome)
                posti = posti_celle(z, n)
                z_madre = next((x for x in self.f.zone if x["nome"] == madre), z)
                larghi = posti_celle(z_madre, len([k for k in self.f.pile if k[0] == z_madre["nome"]]))
                px = cw + 14
                sinistra = R.center().x() - ((max(x for x, _ in larghi) + 1) * px - 14) / 2
                if madre:
                    senza_nome.add(nome)
                for i, (k, (x, riga)) in enumerate(zip(chiavi, posti)):
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    self._posa(k, self.Rett(sinistra + x * px, R.top() + riga * (ch + 6), cw, ch),
                               self.f.pile[k], cop, solo_cima=True)
                continue
            if disp == "trapunta":
                # celle quadrate di passo (cw+ch)/2: le carte in piedi (la prima) e quelle
                # coricate si incastrano senza sovrapporsi
                colonne, _ = self._forma(z, n, R.width(), R.height())
                passo = (cw + ch) / 2 + 3
                sinistra = R.center().x() - ((colonne - 1) * passo) / 2
                for i, k in enumerate(chiavi):
                    riga, col = divmod(i, colonne)
                    w, h = (cw, ch) if (riga + col) % 2 == 0 else (ch, cw)
                    cx, cy = sinistra + col * passo, R.top() + riga * passo + ch / 2
                    self._posa(k, self.Rett(cx - w / 2, cy - h / 2, w, h), self.f.pile[k], 0,
                               solo_cima=True)
                continue
            if tipo in _IN_COLONNA or self._file_a_colonne(z):
                colonne, righe = self._forma(z, n, R.width(), R.height())
                if righe > 1:
                    # più file di colonne (The Plot, Simplicity): il ventaglio sta nella sua fila
                    px = max(cw + 6, R.width() / colonne)
                    py = max(ch + 6, min(R.height(), self.height() - R.top() - 8) / righe)
                    for i, k in enumerate(chiavi):
                        cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                        carte = self.f.pile[k]
                        dy = min(ch * 0.24, max(4, (py - ch - 6) / max(1, len(carte) - 1)))
                        self._posa(k, self.Rett(R.left() + (i % colonne) * px,
                                             R.top() + (i // colonne) * py, cw, ch), carte, cop, (0, dy))
                    continue
                passo = max(cw + 6, R.width() / max(1, n))
                xs = [R.left() + i * passo for i in range(n)]
                dentro_z = zone_r.get(self._attorno.get(nome, ""))
                if dentro_z is not None and n > 1:
                    # metà delle pile a sinistra della zona in mezzo, le altre a destra
                    sx = n // 2
                    p_sx = max(cw + 6, (dentro_z.left() - 6 - R.left()) / max(1, sx))
                    p_dx = max(cw + 6, (R.right() - dentro_z.right() - 6) / max(1, n - sx))
                    xs = ([R.left() + i * p_sx for i in range(sx)]
                          + [dentro_z.right() + 6 + i * p_dx for i in range(n - sx)])
                # se sotto c'è posto le carte si distanziano, per leggere valore e seme
                lunga = max((len(self.f.pile[k]) for k in chiavi), default=0)
                dy = max(ch * _VENTAGLIO_STRETTO,
                         min(ch * _VENTAGLIO_LARGO, (R.height() - ch) / max(1, lunga - 1)))
                for i, k in enumerate(chiavi):
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    self._posa(k, self.Rett(xs[i], R.top(), cw, ch), self.f.pile[k], cop,
                               (0, dy), fondo=R.bottom())
            elif tipo in _IN_RIGA:
                # passo tra le file: il rettangolo della zona, ma senza uscire dal tavolo
                passo = max(ch + 6, min(R.height(), self.height() - R.top() - 8) / max(1, n))
                # l'ala sinistra parte dal bordo destro della sua zona e cresce all'indietro
                sinistra = self._ala_sinistra(nome, zone_r)
                x = R.right() - cw if sinistra else R.left()
                for i, k in enumerate(chiavi):
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    carte = self.f.pile[k]
                    dx = cw * 0.3
                    if tipo == "file_aperte" and len(carte) > 1:
                        # file scoperte: le carte si allargano su tutta la zona
                        dx = max(dx, min(cw + 4, (R.width() - cw) / (len(carte) - 1)))
                    self._posa(k, self.Rett(x, R.top() + i * passo, cw, ch), carte, cop,
                               (-dx if sinistra else dx, 0))
            elif tipo in _A_GRIGLIA and disp == "due_colonne":
                # due colonne ai lati delle basi (Four Corners): la prima metà delle pile a
                # destra dall'alto in basso, l'altra a sinistra
                meta = (n + 1) // 2
                passo = max(ch + 6, min(R.height(), self.height() - R.top() - 8) / max(1, meta))
                for i, k in enumerate(chiavi):
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    x = R.right() - cw if i < meta else R.left()
                    self._posa(k, self.Rett(x, R.top() + (i % meta) * passo, cw, ch), self.f.pile[k],
                               cop, solo_cima=True)
                # le basi di un seme stanno sulla riga decisa nella distribuzione
                decise = getattr(self.f.gioco, "_righe_semi", None)
                if decise is not None:
                    libere = iter(r for r in range(1, meta - 1) if r not in decise.values())
                    for seme in self.f.gioco.SEMI:
                        riga = decise[seme] if seme in decise else next(libere, None)
                        if riga is not None:
                            self._y_riga_seme[seme] = R.top() + riga * passo
            elif tipo in _A_GRIGLIA:
                colonne, righe = self._forma(z, n, R.width(), R.height())
                if self._righe_per_seme(nome, righe):
                    # una riga per seme (Strigoli): il seme della riga in una colonna a sinistra
                    largo = cw * 0.7
                    R = R.adjusted(largo, 0, 0, 0)
                valori = self._valori_colonne(nome)
                if valori:      # lo spazio per il seme delle righe
                    largo = cw * 0.7
                    R = R.adjusted(largo, 0, 0, 0)
                # passo tra le celle: il rettangolo della zona, ma senza uscire dal tavolo
                px = max(cw + 6, min(R.width(), self.width() - R.left() - 8) / colonne)
                py = max(ch + 6, min(R.height(), self.height() - R.top() - 8) / righe)
                ventaglio = self._a_ventaglio(nome)
                if ventaglio:
                    py = ch * _PASSO_VENTAGLIO
                for riga in range(righe if self._righe_per_seme(nome, righe) else 0):
                    seme = self.f.gioco.SEMI[riga]
                    self._semi_righe.append((self.Rett(R.left() - largo, R.top() + riga * py, largo, ch), seme))
                    self._y_riga_seme[seme] = R.top() + riga * py
                if valori:
                    # Sofia: il valore sopra ogni colonna e il seme accanto alle righe che l'hanno già
                    senza_nome.add(nome)
                    for c, v in enumerate(valori[:colonne]):
                        self._semi_righe.append((self.Rett(R.left() + c * px, R.top() - 24, cw, 22),
                                                 "A" if v == "1" else v))
                    for riga, seme in enumerate(getattr(g, "_semi_riga", ())[:righe]):
                        if seme:
                            self._semi_righe.append((self.Rett(R.left() - largo, R.top() + riga * py, largo, ch), seme))
                for i, k in enumerate(chiavi):
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    if ventaglio and i >= colonne and not self.f.pile[k]:
                        continue                    # buco sotto la prima riga: non si disegna
                    self._posa(k, self.Rett(R.left() + (i % colonne) * px, R.top() + (i // colonne) * py,
                                         cw, ch), self.f.pile[k], cop, solo_cima=True)
            elif tipo in _IN_CERCHIO:
                cx, cy = R.center().x(), R.center().y()
                modo = disposizione_zona(z)[0]      # "orologio", "ore", "cerchio" o normale
                raggio = (max(0.0, min(R.width(), R.height()) / 2 - ch / 2) if modo == "cerchio"
                          else max(cw, min(R.width(), R.height()) / 2 - ch / 2))
                for i, k in enumerate(chiavi):
                    c, sn = posto_in_cerchio(i, n, modo if modo in ("orologio", "ore") else False)
                    cop = coperte[i] if isinstance(coperte, list) and i < len(coperte) else 0
                    posto = self.Rett(cx + raggio * c - cw / 2, cy + raggio * sn - ch / 2, cw, ch)
                    if nome in getattr(self, "_anelli", {}):
                        # cerchio esterno: tutte le carte visibili, con l'indice in alto a sinistra.
                        # A destra (e in cima) le carte sporgono verso destra; a sinistra (e in
                        # fondo) la cima resta sul cerchio e quelle sotto sporgono verso sinistra
                        dx = cw * 0.3
                        if not (c > 1e-6 or (abs(c) <= 1e-6 and sn < 0)):
                            posto.translate(-dx * max(0, len(self.f.pile[k]) - 1), 0)
                        self._posa(k, posto, self.f.pile[k], cop, (dx, 0))
                    else:
                        self._posa(k, posto, self.f.pile[k], cop, solo_cima=True)
            elif tipo in _A_CORNICE:
                if disposizione_zona(z)[0] == "arco":
                    posti = arco_in_rettangolo(len(chiavi), R.left(), R.top(), R.width(), R.height(), cw, ch)
                else:
                    posti = cornice_in_rettangolo(self._lati[nome], R.left(), R.top(),
                                                  R.width(), R.height(), cw, ch)
                for k, (x, y) in zip(chiavi, posti):
                    cop = coperte[k[1]] if isinstance(coperte, list) and k[1] < len(coperte) else 0
                    self._posa(k, self.Rett(x, y, cw, ch), self.f.pile[k], cop, solo_cima=True)
            elif tipo == "basi_seme":
                # in colonna se la zona è alta e stretta (Re di Strigoli in fondo alle righe)
                orizz = n == 1 or (R.width() * 1.5 >= R.height()
                                   and self._forma(z, n, R.width(), R.height())[0] > 1)
                for i, k in enumerate(chiavi):
                    if orizz:
                        r = self.Rett(R.left() + i * max(cw + 6, R.width() / max(1, n)), R.top(), cw, ch)
                    elif k[1] in self._y_riga_seme:
                        # allineata alla riga del suo seme di una griglia per seme
                        r = self.Rett(R.left(), self._y_riga_seme[k[1]], cw, ch)
                    else:
                        r = self.Rett(R.left(), R.top() + i * max(ch + 6, R.height() / max(1, n)), cw, ch)
                    self._posa(k, r, self.f.pile[k], 0, solo_cima=True)
            elif nome in self.f.zone_ventaglio:     # pila di cui si prende qualunque carta
                for k in chiavi:
                    self._posa(k, self.Rett(R.left(), R.top(), cw, ch), self.f.pile[k], 0, (cw * 0.6, 0))
            else:                                   # pila singola
                for k in chiavi:
                    tutte = tipo == "pila_coperta"
                    self._posa(k, self.Rett(R.left(), R.top(), cw, ch), self.f.pile[k],
                               len(self.f.pile[k]) - (k in girate) if tutte else 0, solo_cima=True)
        contatori = getattr(self, "_contatore", {})
        self._etichette = self._nomi_zone(zone_r, senza_nome | set(contatori))
        self._sistema_contatori()

    def _sistema_contatori(self):
        """Contatori piccoli (al più larghi una carta) e, se toccano carte, posti, nomi o
        pulsanti, spostati nello spazio libero più vicino, col nome sopra."""
        if not self._contatore:
            return
        occupati = [r for r in self._posti.values()] + [r for r, *_ in self._carte]
        occupati += [self._rettangolo_pulsante(i) for i in self.f.pulsanti_tavolo()]
        occupati += [self.Rett(p.x(), p.y() - 11, len(t) * 6.5, 13) for p, t in self._etichette]
        occupati = [(r.x(), r.y(), r.width(), r.height()) for r in occupati]
        nomi = {z["nome"]: tr(z.get("etichetta") or z["nome"]) for z in self.f.zone}
        for nome, r in list(self._contatore.items()):
            w = min(r.width(), self.cw)
            h = min(r.height(), self.cw * 0.55)
            testo, sopra = nomi[nome], 15           # spazio per il nome
            largo = max(w, len(testo) * 6.5)
            x, y = scala_tavolo.posto_libero(
                min(r.x(), self.width() - largo - 4), max(0, min(r.y() - sopra, self.height() - h - sopra - 4)),
                largo, h + sopra, occupati, self.width() - 4, self.height() - 4)
            self._contatore[nome] = self.Rett(x, y + sopra, w, h)
            self._etichette.append((self.Punto(x, y + sopra - 4), testo))
            occupati.append((x, y, largo, h + sopra))

    def _nomi_zone(self, zone_r, senza_nome) -> list:
        """(punto, nome) di ogni zona: il nome sta sopra la sua prima carta (la più in
        alto e, tra quelle, la più a sinistra); senza carte né posti, sul rettangolo."""
        rettangoli = {}
        for k, r in self._posti.items():
            rettangoli.setdefault(k[0], []).append(r)
        for r, k, _, _ in self._carte:
            rettangoli.setdefault(k[0], []).append(r)
        nomi = []
        for z in self.f.zone:
            nome = z["nome"]
            if nome in senza_nome or nome not in zone_r:
                continue
            primo = min(rettangoli.get(nome, [zone_r[nome]]), key=lambda r: (round(r.top()), r.left()))
            propria = getattr(getattr(self.f, "gioco", None), "_etichetta_zona", None)
            testo = (propria(nome) if propria else "") or tr(z.get("etichetta") or nome)
            if self._figura and nome in self._figura[1]:
                scritta = self.Rett(primo.left(), primo.top() - 15, len(testo) * 6.5, 12)
                if any(scritta.intersects(r) for altri in rettangoli.values() for r in altri):
                    continue
            nomi.append((self.Punto(primo.left(), primo.top() - 4), testo))
        return nomi

    def _rettangolo_pulsante(self, info):
        """Dove sta il pulsante. Spostato a mano nel Designer (props «libero»):
        esattamente lì, anche sopra le carte. Messo nel Designer: alla stessa x (scalata) e alla
        stessa distanza dalla zona sopra di lui, perché in altezza le zone si
        avvicinano. Se no: sotto la pila singola da cui la regola prende le carte
        (gli scarti del Cavadenti), altrimenti in basso a destra del tavolo."""
        d = info["designer"]
        tr = getattr(self, "_trasformazione", None)
        if d is not None and tr is not None:
            rett, risultato, x0, s, m = tr
            dx, dy, dw, dh = d["x"], d["y"], d["w"], d["h"]
            w, h = max(dw * s, 170), min(max(dh * s, 36), 64)
            x = m + (dx - x0) * s
            if d.get("props", {}).get("libero"):
                # scala lineare, l'inversa di TavoloVero: resta dove è stato lasciato
                y0 = min(r[1] for r in rett.values())
                y1 = max(r[1] + r[3] for r in rett.values())
                y = m + 16 + (dy - y0) * (self.height() - 2 * m - 16) / max(1, y1 - y0)
                return self.Rett(min(max(4, x), self.width() - w - 4),
                              min(max(4, y), self.height() - h - 4), w, h)
            # la zona più in basso tra quelle che finiscono sopra il pulsante
            sopra = [n for n in risultato if n in rett and rett[n][1] + rett[n][3] <= dy + 1e-6]
            if sopra:
                a = max(sopra, key=lambda n: rett[n][1] + rett[n][3])
                y = risultato[a].bottom() + (dy - rett[a][1] - rett[a][3]) * s
            else:
                y = m + 16 + (dy - min(r[1] for r in rett.values())) * s
        else:
            w, h = max(self.cw * 1.9, 150), 46
            zone = [z.strip() for z in str(info["regola"].get("da_zona", "")).split(",")]
            posto = next((self._posti[k] for z in zone for k in self._posti
                          if k[0] == z and self.f.tipo_zona(k) in _SINGOLE), None)
            if posto is not None:
                x, y = posto.left(), posto.bottom() + 12
            else:
                x, y = self.width() - w - 12, self.height() - h - 12
        x = min(max(4, x), self.width() - w - 4)
        y = min(max(4, y), self.height() - h - 4)
        if any(self.Rett(x, y, w, h).intersects(r) for r in self._posti.values()):
            # coprirebbe delle pile: in basso a destra
            x, y = self.width() - w - 12, self.height() - h - 12
        return self.Rett(x, y, w, h)

    # ── Designer ──────────────────────────────────────────────────────
    def riquadri_designer(self, elementi: list[dict], pulsanti) -> dict | None:
        """
        Dove il tavolo appena calcolato (``_calcola``) mostra gli elementi del Designer.
        ``pulsanti``: [(rettangolo, elemento del Designer)]. Restituisce
        {"riquadri": {nome: (x, y, w, h)}, "sx", "sy": unità del Designer per pixel del tavolo,
         "vuoti": nomi degli elementi che il tavolo non disegna,
         "origine": (x, y) del Designer che cade nel punto "cima" del tavolo}, o None se il
        tavolo non dice dove stanno: nessuna carta distribuita, o una zona che senza carte non
        si disegna (piramide).
        """
        if not getattr(self, "_trasformazione", None):
            return None
        rett, risultato, x0, s, m = self._trasformazione
        y0 = min(r[1] for r in rett.values())
        y1 = max(r[1] + r[3] for r in rett.values())
        cima, altezza = m + 16, self.height() - 2 * m - 16
        sx, sy = 1 / s, max(1, y1 - y0) / max(1, altezza)

        def misure(r):
            return r.x(), r.y(), r.width(), r.height()

        carte = {}                              # zona → riquadro di posti e carte
        for nome, r in ([(k[0], r) for k, r in self._posti.items()]
                        + [(k[0], r) for r, k, _, _ in self._carte]):
            a, b = carte.get(nome, misure(r)), misure(r)
            x, y = min(a[0], b[0]), min(a[1], b[1])
            carte[nome] = (x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y)
        carte.update({n: misure(r) for n, r in getattr(self, "_contatore", {}).items()})
        carte.update({d["nome"]: misure(r) for r, d in pulsanti})
        if not self._carte or any(d["nome"] not in carte and d.get("tipo") != "pulsante"
                                  for d in elementi):
            return None

        riquadri, vuoti = {}, set()
        for d in elementi:
            nome = d["nome"]
            r = carte.get(nome)
            if r is None:       # non disegnato (pulsante senza azione): con le sue proporzioni
                vuoti.add(nome)
                w, h = d["w"] / sx, d["h"] / sx
                r = (max(0, min(m + (d["x"] - x0) / sx, self.width() - w)),
                     max(0, min(cima + (d["y"] - y0) / sy, self.height() - h)), w, h)
            riquadri[nome] = r
        return {"riquadri": riquadri, "sx": sx, "sy": sy, "vuoti": vuoti,
                "origine": (x0, y0), "cima": (m, cima)}

    # ── scritte ───────────────────────────────────────────────────────
    def _con_numero(self, k, tutte: bool) -> bool:
        """Sull'ultima carta della pila si scrive quante sono: sempre dove si vede solo la
        cima, su tutte le pile con l'opzione «Numero di carte su tutte le pile»."""
        if len(self.f.pile[k]) < 2 or k in self._stese:
            return False
        stella = self._stella[1] if getattr(self, "_stella", None) else {}
        return tutte or (
            (self.f.tipo_zona(k) in _SINGOLE + _A_GRIGLIA + ("basi_seme",) + _IN_CERCHIO + _A_CORNICE
             or k[0] in stella) and k[0] not in self.f.zone_ventaglio
            and k[0] not in getattr(self, "_anelli", {}))

    def _testo_numero(self, k) -> str:
        """Quante carte ha la pila; quante serie, nella pila delle serie completate (Spider)."""
        n, serie = len(self.f.pile[k]), len(self.f.gioco.VALORI)
        return trn("{n} serie completa", "{n} serie", n // serie) if k[0] in self.f.zone_serie and n % serie == 0 else str(n)

    def _testo_posto(self, k) -> str:
        """Il segno su un posto vuoto: il seme della base, il ribaltamento del tallone."""
        tipo = self.f.tipo_zona(k)
        return SEMI_ICON.get(k[1], "") if tipo == "basi_seme" else "↻" if tipo == "pila_coperta" else ""

    def _valore_contatore(self, nome):
        """Il numero di un contatore; se è detto a voce (Carcerato) il valore detto, non
        quante carte sono girate."""
        dati = self.f.dati_snapshot.get(nome, getattr(self.f.gioco_mostrato, nome, ""))
        return self.f.dati_snapshot.get(f"{nome}_detto") or dati
