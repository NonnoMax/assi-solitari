"""
Geometria condivisa delle zone «cornice»: pile disposte lungo i lati di un
rettangolo, con un lato aperto (a C o a U, Crescent) o con tutti e quattro.

La usano i builder generati dal wizard (``disegna_tavolo``, nel file del gioco), la
finestra della partita a mano (``ui/gioca_partita.py``) e il Designer tavolo
(``ui/tableau_designer.py``), così le tre viste dispongono le pile allo stesso modo.

I lati si descrivono con un testo come ``"sinistra:3,alto:10,destra:3"``: i lati
in uso, nell'ordine in cui si contano le pile, ognuno con quante pile ha. Il
numero si può omettere (``"sinistra,alto,destra"``): allora le pile si
ripartiscono secondo la forma del rettangolo. Le pile seguono il giro in senso
orario: «alto» da sinistra a destra, «destra» dall'alto in basso, «basso» da
destra a sinistra, «sinistra» dal basso in alto. Le file (alto, basso) occupano
gli angoli; le colonne (sinistra, destra) stanno tra le file, e se manca la fila
da un capo arrivano fino al bordo del rettangolo.
"""

import functools
import math
import re
from core.lingua import tr

#: i quattro lati in senso orario
LATI = ("alto", "destra", "basso", "sinistra")
#: lati predefiniti di una cornice: tutti e quattro
LATI_PREDEFINITI = "alto,destra,basso,sinistra"


def leggi_lati(testo: str) -> list:
    """[(lato, pile o None)] dal testo dei lati; ValueError se non è valido."""
    out = []
    for parte in (testo or LATI_PREDEFINITI).split(","):
        parte = parte.strip()
        if not parte:
            continue
        m = re.fullmatch(r"(alto|destra|basso|sinistra)\s*(?::\s*(\d+))?", parte)
        if not m:
            raise ValueError(tr("lato «{parte}»: si scrive alto, destra, basso o sinistra, "
                                "eventualmente con :pile (es. alto:10)", parte=parte))
        if any(l == m.group(1) for l, _ in out):
            raise ValueError(tr("lato «{group}» ripetuto", group=m.group(1)))
        out.append((m.group(1), int(m.group(2)) if m.group(2) else None))
    if not out:
        raise ValueError(tr("nessun lato"))
    return out


def ripartisci(n: int, testo: str, w: float = 4.0, h: float = 3.0,
               proporzione: float = 1.45) -> list:
    """
    [(lato, pile)] con tutti i numeri: quelli del testo, oppure (se mancano) la
    ripartizione delle n pile la cui forma assomiglia di più al rettangolo w × h
    (carte alte `proporzione` volte la larghezza). Un testo sbagliato vale tutti e
    quattro i lati; numeri che non danno n pile si ignorano.
    """
    try:
        lati = leggi_lati(testo)
    except ValueError:
        lati = leggi_lati(LATI_PREDEFINITI)     # testo sbagliato: tutti e quattro i lati
    if sum(k or 0 for _, k in lati) > n or (
            all(k is not None for _, k in lati) and sum(k for _, k in lati) != n):
        lati = [(l, None) for l, _ in lati]     # i numeri non tornano: si ripartisce da capo
    liberi = [l for l, k in lati if k is None]
    if not liberi:
        return lati
    resto = n - sum(k for _, k in lati if k is not None)
    file = [l for l in liberi if l in ("alto", "basso")]
    colonne = [l for l in liberi if l in ("sinistra", "destra")]
    migliore, scarto = None, None
    # prova quante pile dare a ogni colonna; il resto va alle file
    for kc in (range(0, resto + 1) if colonne and file else [None]):
        if kc is None:
            quote = {l: 0 for l in liberi}
            for i in range(resto):
                quote[liberi[i % len(liberi)]] += 1
        else:
            per_file = resto - kc * len(colonne)
            if per_file < len(file) or per_file % len(file):
                continue
            quote = {**{l: kc for l in colonne}, **{l: per_file // len(file) for l in file}}
        prova = [(l, quote.get(l, k) if k is None else k) for l, k in lati]
        larghe, alte = misura(prova)
        diff = abs((larghe / max(1, alte) / proporzione) - w / max(1e-6, h))
        if scarto is None or diff < scarto:
            migliore, scarto = prova, diff
    return migliore


def misura(lati: list) -> tuple:
    """(posti in larghezza, posti in altezza) di una cornice con i numeri già decisi."""
    d = dict(lati)
    larghe = max(d.get("alto", 0), d.get("basso", 0),
                 (1 if "sinistra" in d else 0) + (1 if "destra" in d else 0), 1)
    file = (1 if "alto" in d else 0) + (1 if "basso" in d else 0)
    alte = max(max(d.get("sinistra", 0), d.get("destra", 0)) + file, file, 1)
    return larghe, alte


def cornice_in_rettangolo(lati: list, x: float, y: float, w: float, h: float,
                          cw: float, ch: float) -> list:
    """
    Angoli in alto a sinistra delle carte (cw × ch) di una cornice nel rettangolo
    dato, nell'ordine delle pile. `lati` = [(lato, pile)] con i numeri già decisi
    (ripartisci()).
    """
    d = dict(lati)
    x1, y1 = x + max(0.0, w - cw), y + max(0.0, h - ch)

    def lungo(a: float, b: float, k: int, salta_a: bool, salta_b: bool) -> list:
        """k posizioni da a a b, senza i capi già occupati da una fila."""
        if k <= 0:
            return []
        tagli = k - 1 + (1 if salta_a else 0) + (1 if salta_b else 0)
        if tagli <= 0:
            return [(a + b) / 2]
        primo = 1 if salta_a else 0
        return [a + (b - a) * (primo + i) / tagli for i in range(k)]

    out = []
    for lato, k in lati:
        if lato == "alto":
            out += [(px, y) for px in lungo(x, x1, k, False, False)]
        elif lato == "basso":
            out += [(px, y1) for px in lungo(x1, x, k, False, False)]
        elif lato == "destra":
            out += [(x1, py) for py in lungo(y, y1, k, "alto" in d, "basso" in d)]
        else:   # sinistra, dal basso in alto
            out += [(x, py) for py in lungo(y1, y, k, "basso" in d, "alto" in d)]
    return out


def arco_in_rettangolo(n: int, x: float, y: float, w: float, h: float,
                      cw: float, ch: float) -> list:
    """
    Angoli in alto a sinistra delle n carte (cw × ch) di una cornice «arco»: le pile
    stanno sulla metà alta di un'ellisse che riempie il rettangolo, a passi uguali,
    dal basso a sinistra, su per l'arco e giù fino in basso a destra (lo stesso ordine
    della cornice sinistra, alto, destra: Archway, La Chatelaine). Il centro dell'arco
    resta libero per le zone disegnate dentro.
    """
    import math
    if n <= 0:
        return []
    cx, cy = x + w / 2, y + h - ch / 2
    rx, ry = max(0.0, (w - cw) / 2), max(0.0, h - ch)
    # lunghezza lungo l'arco, misurata su tanti punti, per avere passi uguali
    k = 720
    punti = [(cx - rx * math.cos(math.pi * i / k), cy - ry * math.sin(math.pi * i / k))
             for i in range(k + 1)]
    lungo = [0.0]
    for (ax, ay), (bx, by) in zip(punti, punti[1:]):
        lungo.append(lungo[-1] + math.hypot(bx - ax, by - ay))
    out, j = [], 0
    for i in range(n):
        meta = lungo[-1] * (i / (n - 1) if n > 1 else 0.5)
        while j < k and lungo[j + 1] < meta:
            j += 1
        px, py = punti[j]
        out.append((px - cw / 2, py - ch / 2))
    return out


@functools.lru_cache(maxsize=256)
def carta_arco(n: int, w: float, h: float, proporzione: float, spazio: float = 4) -> float:
    """La carta più larga con cui le n pile di un arco w × h non si sovrappongono
    (due carte vicine sono staccate in orizzontale o in verticale). Ricordata per
    misura: il tavolo la chiede a ogni disegno."""
    def entra(cw: float) -> bool:
        ch = cw * proporzione
        if cw > w or ch > h:
            return False
        p = arco_in_rettangolo(n, 0, 0, w, h, cw, ch)
        return all(abs(bx - ax) >= cw + spazio or abs(by - ay) >= ch + spazio
                   for (ax, ay), (bx, by) in zip(p, p[1:]))
    basso, alto = 1.0, max(1.0, float(w))
    for _ in range(30):
        mezzo = (basso + alto) / 2
        basso, alto = (mezzo, alto) if entra(mezzo) else (basso, mezzo)
    return basso


# ── Disposizioni (campo «disposizione» di una zona) ─────────────────────────
#
# «stella:N»: le pile della zona stanno sull'anello N attorno al centro di un
# quadrato di carte (N = 1 subito attorno al centro). Più zone «stella» formano
# anelli concentrici con lo stesso centro (Stella: basi stella:3, cornice
# stella:2, mazzetti stella:1). Con fino a 8 pile si usano gli angoli e le metà
# dei lati dell'anello, in senso orario dall'angolo in alto a sinistra; 9 pile
# sull'anello 1 sono una griglia 3×3 (riga per riga, il centro compreso);
# «stella:0» è il centro (una pila, il centro della Stella).
#
# «serpente»: le carte della zona si posano una alla volta da sinistra a
# destra senza sovrapporsi; arrivati al bordo si scende sotto l'ultima carta e
# il verso si inverte (Serpentone).

# «figura:x,y,angolo;…»: una figura libera (le Udienze reali). Per ogni pila il
# centro della carta, in larghezze di carta, e di quanti gradi è inclinata in
# senso orario (90 = coricata). Le zone «figura» di un gioco hanno la stessa
# origine e stanno insieme, nel rettangolo che le contiene nel Designer.
# Dopo l'angolo si può scrivere «destra» o «basso»: di quella pila si vedono tutte le carte,
# aperte a ventaglio in quel verso e centrate sul suo posto (Sette-campana).

#: valori del campo «disposizione»: "" = come vuole il tipo di zona
DISPOSIZIONI = ("", "croce", "angoli", "stella", "serpente", "triangolo", "specchio", "due_colonne", "orologio", "ore", "cerchio", "celle", "trapunta", "arco", "figura")

#: versi in cui si può aprire una pila di una «figura» → spostamento (x, y) di ogni carta
VERSI_FIGURA = {"destra": (1, 0), "basso": (0, 1)}

#: spazio tra le carte di una stella, in frazioni della carta (orizzontale, verticale)
STELLA_SPAZIO = (0.4, 0.35)


#: posti (colonna, riga) dal centro di un quadrato 3×3: le braccia di una croce e gli angoli
FIGURE = {"croce":  ((0, -1), (1, 0), (0, 1), (-1, 0)),
          "angoli": ((-1, -1), (1, -1), (1, 1), (-1, 1))}


class Figura(int):
    """L'«anello» di croce e angoli: conta come una stella di anello 1 (stesso quadrato,
    stesso centro) e nel codice generato si scrive con il suo nome."""

    def __new__(cls, nome: str):
        figura = super().__new__(cls, 1)
        figura.nome = nome
        return figura

    def __repr__(self) -> str:
        return repr(self.nome)

    def __format__(self, spec: str) -> str:
        return repr(self.nome)


def leggi_disposizione(testo) -> tuple:
    """(tipo, anello) dal testo del campo: "stella:3" → ("stella", 3),
    "serpente" → ("serpente", None), "" → ("", None); ValueError se non è valido."""
    testo = str(testo or "").replace(" ", "")
    if testo in ("", "normale"):
        return "", None
    m = re.fullmatch(r"stella(?::(\d+))?", testo)
    if m:
        anello = int(m.group(1) or 1)     # 0 = il centro della stella
        return "stella", anello
    if testo in FIGURE:
        return "stella", Figura(testo)
    if testo in ("serpente", "triangolo", "specchio", "due_colonne", "trapunta"):
        return testo, None
    if testo in ("orologio", "ore", "cerchio", "arco"):
        return testo, None
    if testo.startswith("figura:"):
        try:
            senza_verso = (re.sub(f",({'|'.join(VERSI_FIGURA)})$", "", p) for p in testo[7:].split(";"))
            posti = tuple(tuple(float(v) for v in (p + ",0" if p.count(",") == 1 else p).split(","))
                          for p in senza_verso if p)
        except ValueError:
            posti = ()
        if posti and all(len(p) == 3 for p in posti):
            return "figura", posti
    if testo.startswith("celle:"):
        try:
            posti = tuple((float(x), float(y)) for x, y in
                          (p.split(",") for p in testo[6:].split(";") if p))
        except ValueError:
            posti = ()
        if posti:
            return "celle", posti
    raise ValueError(tr("disposizione «{testo}»: si scrive stella:N (N = anello, 1 attorno "
                        "al centro), croce, angoli, serpente, triangolo, specchio, due_colonne, orologio, ore, cerchio, arco, "
                        "trapunta, celle:colonna,riga;colonna,riga;… o figura:x,y,angolo;…", testo=testo))


def versi_figura(zona: dict) -> tuple:
    """Per ogni pila di una zona «figura» il verso in cui si apre a ventaglio ("destra",
    "basso" o "" = si vede la cima); () se nessuna si apre."""
    if disposizione(zona)[0] != "figura":
        return ()
    posti = str(zona.get("disposizione", "")).replace(" ", "")[7:].split(";")
    versi = tuple(next((v for v in VERSI_FIGURA if p.endswith("," + v)), "") for p in posti if p)
    return versi if any(versi) else ()


def spazi_ventagli(figure: list, proporzione: float) -> list:
    """Quanto può allungarsi ogni ventaglio di una figura, centrato sul suo posto, senza
    coprire altre pile, in larghezze di carta (None = nessuna pila vicina). figure = [(posti, versi)] di tutte le
    zone; restituisce una lista per zona, un valore per pila."""
    def riquadro(posto):
        x, y, w, h = quadro_figura([posto], proporzione)
        return x, y, x + w, y + h

    pile = [(riquadro(p), versi[i] if i < len(versi) else "")
            for posti, versi in figure for i, p in enumerate(posti)]
    spazi = []
    for (x0, y0, x1, y1), verso in pile:
        vicine = []             # quanto è libero da una parte e dall'altra
        for (a0, b0, a1, b1), altro in pile:
            if verso == "basso" and (a0 < x1 and a1 > x0 or altro == "destra"):
                vicine += [d for d in (b0 - y1, y0 - b1) if d >= 0]
            elif verso == "destra" and b0 < y1 and b1 > y0:
                vicine += [d for d in (a0 - x1, x0 - a1) if d >= 0]
        spazi.append(max(0.0, 2 * (min(vicine) - 0.1)) if vicine else None)
    spazi = iter(spazi)
    return [[next(spazi) for _ in posti] for posti, _ in figure]


def quadro_figura(posti: list, proporzione: float) -> tuple:
    """(x, y, larghezza, altezza), in larghezze di carta, del rettangolo che contiene le
    carte di una figura: posti = [(x, y, angolo)] dei centri."""
    lati = []
    for x, y, a in posti:
        c, s = abs(math.cos(math.radians(a))), abs(math.sin(math.radians(a)))
        mx, my = (c + s * proporzione) / 2, (s + c * proporzione) / 2
        lati.append((x - mx, y - my, x + mx, y + my))
    x0, y0 = min(p[0] for p in lati), min(p[1] for p in lati)
    return x0, y0, max(p[2] for p in lati) - x0, max(p[3] for p in lati) - y0


def disposizione(zona: dict) -> tuple:
    """(tipo, anello) della zona; una disposizione sbagliata vale quella normale."""
    try:
        return leggi_disposizione(zona.get("disposizione", ""))
    except ValueError:
        return "", None


def posto_in_cerchio(i: int, n: int, orologio=False) -> tuple:
    """(coseno, seno) del posto della pila i di n su un cerchio di raggio 1 (y verso il basso).
    Normale: la pila 0 è in alto e si va in senso orario. «orologio» (True o "orologio"): le
    prime n-1 pile sono le ore (la pila 0 è l'ora 1, 30° dopo l'alto) e l'ultima sta al centro
    (0, 0). «ore»: tutte le n pile sono le ore, la pila 0 è l'ora 1 e l'ultima l'ora n (in
    alto); il centro, se c'è, è un'altra zona (Watch)."""
    import math
    if orologio == "ore":
        a = -math.pi / 2 + 2 * math.pi * (i + 1) / max(1, n)
    elif orologio:
        if i >= n - 1:
            return 0.0, 0.0
        a = -math.pi / 2 + 2 * math.pi * (i + 1) / (n - 1)
    else:
        a = -math.pi / 2 + 2 * math.pi * i / max(1, n)
    return math.cos(a), math.sin(a)


def posti_triangolo(n: int) -> list:
    """[(colonna, riga)] di n pile a triangolo con la punta in basso, come i birilli del
    bowling visti dal giocatore (10 → file da 4, 3, 2, 1): la pila 0 è la prima a sinistra
    della fila più lunga, in alto; le colonne sono in passi di carta dal bordo sinistro e
    ogni fila è centrata."""
    lunga = 0
    while lunga * (lunga + 1) // 2 < n:
        lunga += 1
    posti = []
    for riga, quante in enumerate(range(lunga, 0, -1)):
        quante = min(quante, n - len(posti))
        posti += [((lunga - quante) / 2 + i, riga) for i in range(quante)]
    return posti


def posti_celle(zona: dict, n: int) -> list:
    """[(colonna, riga)] delle n pile di una zona «triangolo» o «celle:x,y;…» (un posto per
    pila, anche a mezze celle), in passi di carta."""
    tipo, posti = disposizione(zona)
    if tipo == "triangolo":
        return posti_triangolo(n)
    return [posti[i] if i < len(posti) else (i, posti[-1][1] + 1) for i in range(n)]


def posti_stella(anello: int, n: int) -> list:
    """[(colonna, riga)] delle n pile sull'anello, in passi di carta dal centro
    (anello 0: il centro, una pila sola); «croce» e «angoli» sono i quattro posti di FIGURE."""
    figura = anello if isinstance(anello, str) else getattr(anello, "nome", None)
    if figura:
        return list(FIGURE[figura])[:n]
    if int(anello) <= 0:
        return [(0, 0)] * min(1, n)
    r = int(anello)
    if n == 9 and r == 1:
        return [(c, rr) for rr in (-1, 0, 1) for c in (-1, 0, 1)]
    # giro dell'anello in senso orario dall'angolo in alto a sinistra
    giro = ([(c, -r) for c in range(-r, r)] + [(r, rr) for rr in range(-r, r)]
            + [(c, r) for c in range(r, -r, -1)] + [(-r, rr) for rr in range(r, -r, -1)])
    if n <= 8:
        # angoli e metà dei lati, distribuiti in modo uniforme
        otto = [giro[i * r] for i in range(8)]
        return [otto[(i * 8) // max(1, n)] for i in range(n)]
    return [giro[(i * len(giro)) // n] for i in range(min(n, len(giro)))]


def celle_stella(anello_max: int) -> int:
    """Carte per lato del quadrato di una stella con anelli fino ad anello_max."""
    if isinstance(anello_max, str):     # croce o angoli
        return 3
    return 2 * max(1, int(anello_max)) + 1


def misura_stella(anello_max: int, cw: float, ch: float) -> tuple:
    """(larghezza, altezza) del quadrato di una stella con carte cw × ch."""
    k = celle_stella(anello_max)
    return (k * cw + (k - 1) * cw * STELLA_SPAZIO[0],
            k * ch + (k - 1) * ch * STELLA_SPAZIO[1])


def stella_in_rettangolo(anello: int, n: int, anello_max: int, x: float, y: float,
                         w: float, h: float, cw: float, ch: float) -> list:
    """
    Angoli in alto a sinistra delle carte (cw × ch) delle n pile dell'anello, con
    la stella (anelli fino ad anello_max) al centro del rettangolo dato, nell'ordine
    delle pile. Le carte stanno vicine (STELLA_SPAZIO) anche se il rettangolo è largo.
    """
    k = celle_stella(anello_max)
    px = min(max(0.0, w - cw) / (k - 1), cw * (1 + STELLA_SPAZIO[0]))
    py = min(max(0.0, h - ch) / (k - 1), ch * (1 + STELLA_SPAZIO[1]))
    cx, cy = x + (w - cw) / 2, y + (h - ch) / 2
    return [(cx + c * px, cy + r * py) for c, r in posti_stella(anello, n)]


def serpente(n: int, x: float, y: float, w: float, cw: float, ch: float,
             spazio: float = 6.0) -> list:
    """
    Angoli in alto a sinistra di n carte (cw × ch) posate a serpente nel rettangolo
    largo w: da sinistra a destra senza sovrapporsi, al bordo si scende sotto
    l'ultima carta e si torna indietro.
    """
    per_riga = max(1, int((w + spazio) // (cw + spazio)))
    out = []
    for i in range(n):
        riga, col = divmod(i, per_riga)
        if riga % 2:
            col = per_riga - 1 - col
        out.append((x + col * (cw + spazio), y + riga * (ch + spazio)))
    return out


def altezza_serpente(n: int, w: float, cw: float, ch: float, spazio: float = 6.0) -> float:
    """Altezza che servono a n carte posate a serpente in una zona larga w."""
    per_riga = max(1, int((w + spazio) // (cw + spazio)))
    righe = max(1, -(-n // per_riga))
    return righe * (ch + spazio) - spazio


# ---------------------------------------------------------------------------
# TriPeaks: tre picchi con la base condivisa
# ---------------------------------------------------------------------------

#: picchi del TriPeaks
PICCHI_TRIPEAKS = 3


def lunghezze_tripeaks(file: int) -> list:
    """Carte di ogni fila: 3, 6, 9 … una per picco in più a ogni fila, e la base condivisa
    (3 file per picco → 3, 6, 9, 10: 28 carte)."""
    return [PICCHI_TRIPEAKS * (r + 1) for r in range(file - 1)] + [PICCHI_TRIPEAKS * (file - 1) + 1]


def coprenti_tripeaks(r: int, c: int, file: int) -> tuple:
    """Posti (fila, posto) della fila sotto che coprono la carta (r, c); () nell'ultima fila."""
    if r + 1 >= file:
        return ()
    picco, k = divmod(c, r + 1)
    a = picco * (r + 2) + k if r + 2 < file else picco * (file - 1) + k
    return ((r + 1, a), (r + 1, a + 1))


def libera_tripeaks(piramide: list, r: int, c: int) -> bool:
    """La carta (r, c) è libera se i due posti che la coprono sono vuoti (None)."""
    return all(piramide[rr][cc] is None for rr, cc in coprenti_tripeaks(r, c, len(piramide)))


def posti_tripeaks(file: int) -> dict:
    """{(fila, posto): x} con x in passi di carta: la base ha le carte affiancate (x = 0, 1, 2 …),
    ogni carta sta a metà tra le due che la coprono. La fila r sta a r mezze carte dall'alto."""
    x = {}
    for r in range(file - 1, -1, -1):
        for c in range(lunghezze_tripeaks(file)[r]):
            sotto = coprenti_tripeaks(r, c, file)
            x[(r, c)] = float(c) if not sotto else (x[sotto[0]] + x[sotto[1]]) / 2
    return x


def larghezza_tripeaks(file: int) -> int:
    """Carte affiancate nella base."""
    return lunghezze_tripeaks(file)[-1]
