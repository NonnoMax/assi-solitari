"""
Vincoli delle regole del wizard: dicono quando o dove una regola vale, o che cosa succede
dopo la mossa. Qui non c'è nulla di Qt.

Si scrivono in fondo al parametro della regola, dopo una barra: «tutte | vuote:tallone, max:3».
La barra dei vincoli è staccata da uno spazio e seguita da una lettera: «8|11» (valore con 40 o
52 carte) non è un vincolo.

Sullo stato di tutta la partita:

* ``vuote:tallone+pozzo``: le zone indicate sono tutte vuote; ``restano:…``: non tutte;
* ``volte:N``: la regola si usa al massimo N volte;
* ``mai:<regola>``: solo finché quella regola non è mai stata usata; ``dopo:<regola>=N``:
  solo dopo che è stata usata almeno N volte;
* ``restano_giri:<regola>``: solo finché quella regola (ridistribuzione o riciclo con un
  numero massimo di volte) si può ancora usare: non più dopo l'ultima (Cavadenti);
* ``turno:N``: la regola va a turni di N mosse (distribuzioni di N carte);
  ``fine_turno:<regola>``: solo quando il turno di quella regola è finito (o il suo
  tallone è vuoto);
* ``mai_di_fila``: non due volte di seguito sulla stessa zona di arrivo;
* ``unica``: quando la regola si può usare è l'unica mossa permessa, come con l'effetto
  «obbligatoria», ma con l'effetto che si vuole («automatica»: la stanza nuova di Scoundrel).

Sulla singola mossa:

* ``max:N``: la pila di arrivo dopo la mossa ha al massimo N carte; ``min:N``: ne ha già
  almeno N; ``da_max:N``: la pila di partenza ne ha al massimo N; ``da_min:N``: ne ha almeno N;
* ``carte:N``: si muovono esattamente N carte; ``a_sinistra``: solo verso una pila precedente;
* ``semi:cq``: solo carte di quei semi;
* ``posti:1+2+5`` (con ``finche:<regola>``): solo da quelle pile (la prima è 1), finché la
  regola indicata non è stata usata;
* ``riserva_vicina:<zona>``: la carta parte dalla pila di stesso posto di quella di arrivo
  o, se è vuota, dalla prima non vuota alla sua sinistra;
* ``verso_fisso``: la pila di arrivo mantiene il verso preso con la sua seconda carta;
* ``verso_comune``: tutte le basi salgono o scendono nello stesso verso, scelto dalla prima che riceve la sua seconda carta;
* ``posti_arrivo:1+2+3``: la carta va solo in quelle pile (la prima è 1);
* ``bloccata_da:<zona>``: una pila non si può usare, né per prendere né per posare, finché il
  posto con lo stesso numero di quella zona è occupato; la sua ultima carta si gira (Flipper);
* ``sovrapposte:3+4+5``: le pile sono in file una sopra l'altra, la prima fila di 3 sotto
  tutte: una pila è coperta, e non si può usare, finché le due sopra di lei non sono vuote (Guardian);
* ``dopo_completa:<basi>``: una pila vuota si apre solo se la base dello stesso seme in
  quella zona è completa;
* ``dopo_prima_completa``: si apre una seconda pila della zona solo quando una è completa;
* ``sotto_le_basi:<zona>``: in una pila vuota va solo il valore che precede quello con cui
  cominciano le basi di quella zona (Nine Across);
* ``valore_basi_o_completa:<zona>``: in una pila vuota va solo il valore di partenza delle
  basi, finché nessuna è completa (The Plot);
* ``prima_se_vuota:<zona>``: con ogni_carta, solo la prima carta della pila, e solo se il
  posto corrispondente di quella zona è vuoto (Labyrinth).

Posti liberi e gruppi in griglia (le pile si contano per riga, da sinistra):

* ``trapunta:N``: griglia di N colonne a carte alternate verticali e orizzontali; una carta è
  libera se ha scoperto un lato corto (sopra o sotto se verticale, ai fianchi se orizzontale);
* ``rovesciata:<zona>``: la griglia è una piramide con la punta in basso (file di 7, 6, …, 1):
  una carta è libera se non ha più carte sotto;
* ``estremi``: con ogni_carta, solo la prima o l'ultima carta della pila; ``corta``: solo verso
  una pila più corta della più lunga;
* ``adiacenti:N``: le carte del gruppo si toccano (anche in diagonale) in una griglia di N colonne;
* ``di:N``: il gruppo è formato da N carte;
* ``birilli:<zona>``: il gruppo è una carta palla più 1-3 birilli che si toccano (file di 4,
  3, 2, 1) con la somma che finisce come il valore della palla; ``primo_tiro``: con la prima
  palla in assoluto, niente birilli della fila da 4;
* ``tutte_le_pile``: il gruppo prende la cima di tutte le pile non vuote delle sue zone;
* ``tiene_una``: con ``coppia``/``terna``/``gruppo``: del gruppo esce ogni carta tranne la prima,
  che resta dov'è (Porta: di quattro carte uguali ne restano una).

Vuoti che accettano solo certe carte:

* ``accanto:N``: griglia di N colonne: nel vuoto va la carta dello stesso seme successiva a
  quella di sinistra; nella prima colonna un 2 (Gaps);
* ``su_vuota:c``: su una pila vuota va solo una carta di quel seme (c, q, f, p; Orologio);
* ``apre_con:6``: su una pila vuota va solo una carta di quel valore (le basi che cominciano
  con un 6 o con un 5: Terzetti);
* ``seme_unico``: su una pila vuota della zona di arrivo va solo un seme che non è ancora in
  nessuna delle sue pile: una sola sequenza per seme (Quattro Ficcanaso);
* ``labirinto``: la griglia è un'unica fila circolare: la carta successiva a quella di
  sinistra o precedente a quella di destra, o un Asso dopo una Donna (Maze).

Punteggi e fasi:

* ``solo:10+J+Q+K``: il gruppo è formato solo da quei valori; ``di:2+3+4`` ammette più misure;
* ``contato:<contatore>``: la carta ha il valore «detto» dal conteggio (Asso, 2, … e poi da capo);
* ``in_serie:z1+z2``: solo con tutte le pile di quelle zone piene, e poi finché si continua
  con regole che hanno lo stesso vincolo (le eliminazioni a griglia piena);
* ``vicina:N``: griglia di N colonne: il posto tocca, anche in diagonale, una carta già posata;
* ``ordine:<condizione>``: con ``sequenza(zona)``: come si seguono le carte della sequenza,
  quando è diverso dalla condizione con cui si posa (Curds and Whey);
* ``figura_e_somma:18``: il gruppo ha una sola figura e le altre carte, di valori diversi,
  sommano quel numero (Eighteens);
* ``diversi``: le carte del gruppo hanno valori e semi tutti diversi (il Re e la Donna di Gay Gordons);
* ``per_colore:N``: si apre una base vuota solo se quelle del colore della carta sono meno di N;
* ``sotto_libera:N``: griglia di N colonne: libera la carta che non ne ha una subito sotto,
  anche sopra un buco (Babette);
* ``catena:<su>+<giu>``: intreccio (effetto «scambia_cima»): solo se la catena arriva a una
  carta che va sulle basi in salita o in discesa, o a una senza posto, invece di girare in
  tondo (Leoni's Own);
* ``indicata:<zona>``: si muove solo la carta uguale (valore e seme) a quella in cima alla zona
  (Pas de Deux); ``in_linea:N``: solo verso un'altra pila della stessa riga o colonna di una
  griglia di N colonne;
* ``buchi:z1+z2``: non si può finché nelle zone indicate c'è un posto vuoto (Virginia Reel);
* ``non_a_posto:V``: parte solo se in fondo alla pila non c'è il valore V; ``scambio:V``: la pila
  di arrivo è una sola carta di valore V;
* ``sostituibile:riserva=R+z1=2+z2=3``: la carta lascia il suo posto solo se c'è una carta che
  lo riempie (la cima di una pila di R, o una fuori posto di un'altra zona a sua volta
  sostituibile);
* ``a_vuoto:<regola>``: sul riciclo del tallone: non si ricicla più dopo due giri di seguito
  senza usare quella regola (Hit or Miss);
* ``azzera:<regola>``: dopo la mossa gli usi di quella regola ripartono da zero.

Posti legati tra due zone, giri e fasi:

* ``legata:<zona>``: una pila vuota si apre solo se la pila di stesso posto di quella zona ha
  già carte; ``legata:<zona>=seme``: e se la prima di quelle carte ha il seme della carta
  mossa (la base sopra la Donna del suo seme: Glencoe; i posti accanto all'Asso: Spina di Pesce);
* ``apre_prima:<zona>``: su una pila vuota va solo il valore che precede quello della prima carta
  di quella zona, ``apre_dopo:<zona>`` quello che lo segue, con l'Asso dopo il Re (le basi
  attorno a una carta estratta a caso: Cresci e Cala);
* ``a_rotazione``: le pile di arrivo si usano a turno, la prima, la seconda e così via, anche se
  intanto qualcuna si è accorciata (Spirale); ``azzera:<regola>`` fa ripartire dalla prima;
* ``una_per_giro``: ogni pila di arrivo riceve una carta per giro, nell'ordine che si vuole: la
  seconda solo quando tutte hanno avuto la prima (Volpe Astuta);
* ``dopo_carta:7``: solo dopo che una carta di quel valore è uscita dal tallone, e da lì in poi
  per tutta la partita (la «campana» di Sette-campana);
* ``progresso:N``: solo se dall'ultima volta che si è usata la regola (o dall'inizio) si sono
  sistemate almeno N carte (Sirene);

Che cosa si muove e dove:

* ``intera``: si muove solo la pila intera (con sequenza o carta_e_sopra);
* ``valori:2+3+4``: si muovono solo carte di quei valori;
* ``mai_su:J+Q+K``: non si posa sulle carte di quei valori (Coprisette);
* ``al_massimo:A=1``: la pila di arrivo, dopo la mossa, ha al massimo quel numero di carte di
  quel valore (Secondo K);
* ``arrivo_libero:N``: griglia di N colonne: il posto di arrivo non ha una carta subito sotto;
* ``contigua:N``: griglia di N colonne: solo verso un posto accanto, sopra o sotto (Tappeto);
* ``sul_bordo:N``: griglia di N colonne: solo verso un posto del bordo esterno;
* ``riga_del_seme:7.8.9.10.J.Q.K.A``: griglia con una colonna per ognuno di quei valori: la carta
  va nella colonna del suo valore, in una riga del suo seme; la prima carta messa a posto in una
  riga ne sceglie il seme (Sofia);
* ``doppia_a_posto:<zona>``: solo se una carta uguale (valore e seme) è già a posto in quella
  zona, secondo ``riga_del_seme``; se la riga non ha ancora un seme, prende il suo;
* ``ponte:<zona>``: la carta salta un valore se quello che manca è in cima alla pila di stesso
  posto di quella zona: le due carte vanno a posto insieme (Quattro Dame);
* ``primo_posto:2``: con posto_della_carta: il primo posto di ogni riga è di quel valore e non
  dell'Asso (Paolino).

Avventure con le carte (un contatore che conta i punti, «punti(partenza:massimo)»):

* ``punti:<contatore>=-valore``: dopo la mossa il contatore cambia: ``+valore`` e ``-valore`` del
  valore in punti della carta mossa, ``-differenza`` solo di quanto supera la prima carta della
  pila di arrivo (il mostro contro l'arma), ``+3`` o ``-2`` di un numero; non scende sotto 0 e
  non passa il massimo;
* ``punti_volte:N``: i punti cambiano solo le prime N volte che si usa la regola, finché
  «azzera» di un'altra regola non fa ripartire il conto (una pozione per stanza);
* ``deboli:pari``: se la pila di arrivo ha già più di una carta, la carta mossa non vale più
  dell'ultima; ``deboli:meno``: vale meno dell'ultima; ``deboli:scelta``: lo decide il parametro
  «pari» del gioco (l'arma che ha già abbattuto un mostro).

Quando la regola si può usare:

* ``in_tondo``: con la condizione «nessuna_altra_mossa», vale anche se le mosse delle regole
  precedenti girano soltanto in tondo (spostamenti che si possono rifare al contrario, senza
  arrivare ad altro: Orologione).
* ``in_alternativa``: la regola non esclude quella che la segue: il giocatore sceglie tra le
  due (due obblighi insieme: le due basi di Capricieuse, i due montanti di Gate). Se la regola
  dà carte dal tallone, nella partita a mano si fa con un pulsante del tavolo e il clic sul
  tallone fa l'altra (Orologione: ricarica dei ventagli o carte sul pozzo).

Dopo la mossa:

* ``porta:N``: la pila di arrivo si riempie dal tallone fino a N carte;
* ``riempi_da_destra``: se la pila da cui parte la carta resta vuota prende le carte scoperte di
  quella alla sua destra, e così via (Moving Left);
* ``re_in_fondo:<zona>``: dopo la mossa ogni Re rimasto scoperto in cima a una pila di quella
  zona (con altre carte sotto) va in fondo alla pila, e così finché in cima non c'è altro
  (Esiliati, Tredici Pacchetti, Vedove Regali).
"""
import re
from core.lingua import tr

_CON_VALORE = ("vuote", "restano", "restano_giri", "volte", "mai", "dopo", "turno", "fine_turno", "max", "min",
               "da_max", "da_min", "carte", "semi", "posti", "finche", "riserva_vicina", "dopo_completa",
               "porta", "sotto_le_basi", "valore_basi_o_completa", "prima_se_vuota", "trapunta",
               "rovesciata", "adiacenti", "di", "birilli", "accanto", "solo", "contato", "in_serie",
               "vicina", "azzera", "a_vuoto", "ordine", "figura_e_somma",
               "per_colore", "sotto_libera", "catena", "indicata", "in_linea", "buchi",
               "non_a_posto", "scambio", "sostituibile", "su_vuota", "apre_con", "re_in_fondo",
               "legata", "apre_prima", "apre_dopo", "dopo_carta", "progresso", "valori", "mai_su",
               "al_massimo", "arrivo_libero", "contigua", "sul_bordo", "riga_del_seme",
               "doppia_a_posto", "ponte", "primo_posto", "bloccata_da", "sovrapposte", "posti_arrivo",
               "punti", "punti_volte", "deboli")
_SENZA_VALORE = ("mai_di_fila", "a_sinistra", "verso_fisso", "dopo_prima_completa", "estremi",
                 "corta", "primo_tiro", "tutte_le_pile", "labirinto", "in_tondo", "in_alternativa", "diversi", "seme_unico",
                 "tiene_una", "a_rotazione", "verso_comune", "riempi_da_destra", "una_per_giro", "intera",
                 "unica")
_NUMERI = ("volte", "turno", "max", "min", "da_max", "da_min", "carte", "porta", "trapunta", "adiacenti",
           "accanto", "vicina", "figura_e_somma", "per_colore", "sotto_libera", "in_linea",
           "progresso", "arrivo_libero", "contigua", "sul_bordo", "punti_volte")
#: vincoli per cui conta il posto nella griglia: spostare la carta sola in un posto vuoto è una mossa
DI_POSTO = {"accanto", "labirinto", "contigua", "riga_del_seme"}
#: vincoli che guardano la pila di arrivo: non valgono per chi dal tallone dà carte a tutte le pile
CARTA_PER_CARTA = {"a_rotazione", "una_per_giro", "legata", "mai_su", "al_massimo", "contigua",
                   "arrivo_libero", "sul_bordo", "riga_del_seme", "ponte", "punti", "deboli"}


def valori_di(testo) -> tuple:
    """I valori di un vincolo, divisi da «+» o «.», come stanno nelle carte (l'Asso è «1»)."""
    return tuple("1" if v == "A" else v for v in re.split(r"[+.]", str(testo).upper()) if v)


def pile_sopra(file: str) -> tuple:
    """Per ogni pila di un disegno a file sovrapposte («3+4+5»: file di 3, 4 e 5 pile, dalla
    più bassa alla più alta, ognuna sopra la precedente) i posti delle due che la coprono."""
    quante, sopra, primo = [int(v) for v in file.split("+")], [], 0
    for n, dopo in zip(quante, quante[1:] + [0]):
        primo += n
        sopra += [(primo + k, primo + k + 1) if dopo else () for k in range(n)]
    return tuple(sopra)


def dividi(par) -> tuple[str, str]:
    """(parametro della condizione, testo dei vincoli)."""
    pezzi = re.split(r"(?:^|\s)\|(?=\s*[a-z])", str(par or ""), maxsplit=1)
    return pezzi[0].strip(), pezzi[1].strip() if len(pezzi) > 1 else ""


def _a_scalini(valore: str) -> bool:
    """«3+4+5»: ogni fila ha una pila in più di quella che copre."""
    file = [int(v) for v in valore.split("+")] if re.fullmatch(r"\d+(\+\d+)+", valore) else []
    return bool(file) and all(b == a + 1 for a, b in zip(file, file[1:]))


def leggi(testo: str) -> dict:
    """Voci del testo dei vincoli; ValueError se una non è valida."""
    voci = {}
    for voce in re.split(r"[,;\s]+", str(testo or "").strip()):
        if not voce:
            continue
        nome, _, valore = voce.partition(":")
        if voce in _SENZA_VALORE:
            voci[voce] = True
        elif nome == "al_massimo" and not re.fullmatch(r"\w+=\d+", valore):
            raise ValueError(tr("vincolo «{voce}» non ammesso.", voce=voce))
        elif nome == "sovrapposte" and not _a_scalini(valore):
            raise ValueError(tr("vincolo «{voce}» non ammesso.", voce=voce))
        elif nome == "posti_arrivo" and not re.fullmatch(r"\d+(\+\d+)*", valore):
            raise ValueError(tr("vincolo «{voce}» non ammesso.", voce=voce))
        elif nome == "punti":
            if not re.fullmatch(r"\w+=([+-]valore|-differenza|[+-]\d+)", valore):
                raise ValueError(tr("vincolo «{voce}» non ammesso.", voce=voce))
            voci[nome] = valore
        elif nome == "deboli" and valore not in ("pari", "meno", "scelta"):
            raise ValueError(tr("vincolo «{voce}» non ammesso.", voce=voce))
        elif nome in _CON_VALORE and valore and (nome not in _NUMERI or valore.isdigit()):
            voci[nome] = int(valore) if nome in _NUMERI else valore.replace("-", "_")
        else:
            raise ValueError(tr("vincolo «{voce}» non ammesso.", voce=voce))
    return voci


def regole_citate(voci: dict) -> list[str]:
    """Nomi delle regole di cui i vincoli contano gli usi."""
    return [r.split("=")[0] for k in ("mai", "dopo", "finche", "azzera") if k in voci
            for r in voci[k].split("+")]


def filtro(nome: str, m: dict, voci: dict, genere, talloni: dict, quante=lambda zona: 0) -> list[str]:
    """
    Righe del metodo ``_ammesse_<nome>``, che scarta le mosse non permesse; lista vuota se i
    vincoli non limitano nulla. ``genere(zona)`` è il genere della zona, ``talloni`` la zona
    di partenza di ogni regola (per ``fine_turno``), ``quante(zona)`` il numero delle sue pile.
    """
    za, zd = m.get("a_zona") or "", str(m.get("da_zona") or "").split(",")[0].strip()
    sempre, per_mossa = [], []

    def piena(z):
        return (f"any(self.{z}.values())" if genere(z) == "basi" else
                f"any(self.{z})" if genere(z) == "multi" else f"bool(self.{z})")

    for chiave, segno in (("vuote", "not "), ("restano", "")):
        if chiave in voci:
            zone = " or ".join(piena(z) for z in voci[chiave].split("+"))
            sempre.append(f"{segno}({zone})")
    if "volte" in voci:
        sempre.append(f"self._usi_{nome} < {voci['volte']}")
    if "mai" in voci:
        sempre += [f"self._usi_{r} == 0" for r in voci["mai"].split("+")]
    if "dopo" in voci:
        regola, _, n = voci["dopo"].partition("=")
        sempre.append(f"self._usi_{regola} >= {int(n or 1)}")
    if "restano_giri" in voci:
        sempre.append(f"self._giri_{voci['restano_giri']} < self.N_ROUND")
    if "fine_turno" in voci:
        regola = voci["fine_turno"]
        sempre.append(f"(self._turno_{regola} == 0 or not self.{talloni.get(regola, 'tallone')})")
    if "a_vuoto" in voci:
        per_mossa.append(f"(_m[1] != 'ricicla' or self._giro_{voci['a_vuoto']} or self._vuoti_{nome} < 1)")
    if "in_serie" in voci:
        piene = " and ".join(f"all(self.{z})" for z in voci["in_serie"].split("+"))
        sempre.append(f"(self._serie or {piene})")
    if "mai_di_fila" in voci:
        sempre.append(f"self._ultima_{za} != {nome!r}")

    arrivo = f"self.{za}" if genere(za) == "singola" else f"self.{za}[_m[3]]"
    if m.get("da") in ("ogni_carta(zona)", "esposta(zona)"):
        partenza = f"self.{zd}" if genere(zd) == "singola" else f"self.{zd}[_m[1][0]]"
        carta = f"{partenza}[_m[1][1]]"
    else:
        partenza = f"self.{zd}" if genere(zd) in ("singola", "") else f"self.{zd}[_m[1]]"
        carta = f"{partenza}[-_m[2]]"
    if "max" in voci:
        per_mossa.append(f"len({arrivo}) + _m[2] <= {voci['max']}")
    if "min" in voci:
        per_mossa.append(f"len({arrivo}) >= {voci['min']}")
    if "da_max" in voci:
        per_mossa.append(f"len({partenza}) <= {voci['da_max']}")
    if "da_min" in voci:
        per_mossa.append(f"len({partenza}) >= {voci['da_min']}")
    if "carte" in voci:
        per_mossa.append(f"_m[2] == {voci['carte']}")
    if "a_sinistra" in voci:
        per_mossa.append("_m[3] < _m[1]")
    if "semi" in voci:
        per_mossa.append(f"{carta}[1] in {voci['semi']!r}")
    if "posti" in voci:
        posti = sorted(int(p) - 1 for p in voci["posti"].split("+"))
        dentro = f"_m[1] in {set(posti)!r}"
        per_mossa.append(f"(self._usi_{voci['finche']} > 0 or {dentro})" if "finche" in voci else dentro)
    if "riserva_vicina" in voci:
        z = voci["riserva_vicina"]
        per_mossa.append(f"_m[1] == next((_j % len(self.{z}) for _j in range(_m[3], _m[3] - len(self.{z}), -1) "
                         f"if self.{z}[_j % len(self.{z})]), None)")
    if "verso_fisso" in voci:
        per_mossa.append(f"(len({arrivo}) < 2 or self._rango({carta}) - self._rango({arrivo}[-1]) "
                         f"== self._rango({arrivo}[-1]) - self._rango({arrivo}[-2]))")
    if "verso_comune" in voci:
        basi = f"self.{za}" + (".values()" if genere(za) == "basi" else "")
        per_mossa.append(f"(not {arrivo} or all((self._rango(_p[1]) - self._rango(_p[0]) "
                         f"- self._rango({carta}) + self._rango({arrivo}[-1])) % len(self.VALORI) == 0 "
                         f"for _p in {basi} if len(_p) > 1))")
    if "dopo_completa" in voci:
        z = voci["dopo_completa"]
        per_mossa.append(f"(bool({arrivo}) or len(self.{z}[{carta}[1]]) == len(self.VALORI))")
    if "dopo_prima_completa" in voci:
        per_mossa.append(f"(bool({arrivo}) or not any(self.{za}) "
                         f"or any(len(_p) == len(self.VALORI) for _p in self.{za}))")

    if "sotto_le_basi" in voci:
        z = voci["sotto_le_basi"]
        per_mossa.append(f"(bool({arrivo}) or any(self.{z}) and (self._rango(next(_p for _p in self.{z} if _p)[0]) "
                         f"- self._rango({carta})) % len(self.VALORI) == 1)")
    if "valore_basi_o_completa" in voci:
        z = voci["valore_basi_o_completa"]
        per_mossa.append(f"(bool({arrivo}) or any(len(_p) == len(self.VALORI) for _p in self.{z}) "
                         f"or any(self.{z}) and next(_p for _p in self.{z} if _p)[0][0] == {carta}[0])")
    if "prima_se_vuota" in voci:
        per_mossa.append(f"_m[1][1] == 0 and not self.{voci['prima_se_vuota']}[_m[1][0]]")

    prima = []      # funzioni di appoggio dentro il metodo
    gruppo = m.get("da") in ("coppia(zona)", "terna(zona)", "gruppo(zona)")
    da_pila = f"_m[1]" if m.get("da") not in ("ogni_carta(zona)", "esposta(zona)") else "_m[1][0]"
    if "buchi" in voci:
        sempre.append("(" + " and ".join(f"all(self.{z})" for z in voci["buchi"].split("+")) + ")")
    if "non_a_posto" in voci:
        per_mossa.append(f"{partenza}[0][0] != {voci['non_a_posto'].upper()!r}")
    if "scambio" in voci:
        per_mossa.append(f"(len({arrivo}) == 1 and {arrivo}[-1][0] == {voci['scambio'].upper()!r})")
    if "indicata" in voci:
        z = voci["indicata"]
        per_mossa.append(f"bool(self.{z}) and {carta} == self.{z}[-1]")
    if "in_linea" in voci:
        n = voci["in_linea"]
        per_mossa.append(f"_m[3] != _m[1] and (_m[3] // {n} == _m[1] // {n} or _m[3] % {n} == _m[1] % {n})")
    if "sostituibile" in voci:
        coppie = [v.partition("=")[::2] for v in voci["sostituibile"].split("+")]
        fonte = next(z for z, v in coppie if v.upper() == "R")
        righe = tuple((z, v.upper()) for z, v in coppie if v.upper() != "R")
        valore = dict(righe)[zd]
        prima += ["        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?",
                  f"            if any(p and p[-1][0] == v for p in self.{fonte}):",
                  "                return True",
                  f"            for z, w in {righe!r}:  # una fuori posto di un'altra riga, a sua volta sostituibile",
                  "                if w != v and w not in visti and any(",
                  "                        len(p) == 1 and p[0][0] == v and (z, i) != tolta",
                  "                        for i, p in enumerate(getattr(self, z))) \\",
                  "                        and _sostituto(w, visti | {w}, tolta):",
                  "                    return True",
                  "            return False"]
        per_mossa.append(f"_sostituto({valore!r}, {{{valore!r}}}, ({zd!r}, _m[1]))")
    if "catena" in voci:
        su, giu, *resto = (voci["catena"] + "+").split("+")
        if genere(su) == "multi":       # più basi per la stessa carta: stesso seme, o stesso colore
            uguali = ("(p[-1][1] in 'cq') == (c[1] in 'cq')" if "colore" in resto else "p[-1][1] == c[1]")
            finita = [f"                if any(p and {uguali} and self._rango(c) == self._rango(p[-1]) + 1",
                      f"                       for p in self.{su}) or \\",
                      f"                        any(p and {uguali} and self._rango(c) == self._rango(p[-1]) - 1",
                      f"                            for p in self.{giu}):"]
        else:
            finita = [f"                su, giu = self.{su}[c[1]], self.{giu}[c[1]]",
                      "                if self._rango(c) in (self._rango(su[-1]) + 1 if su else 1,",
                      "                                      self._rango(giu[-1]) - 1 if giu else len(self.VALORI)):"]
        prima += ["        def _catena_utile(c):  # segue l'intreccio: arriva a una carta da giocare?",
                  f"            pile = [list(_p) for _p in self.{m['a_zona']}]",
                  "            visti = set()",
                  "            while True:",
                  "                j = self._posto_della_carta(c, len(pile))",
                  "                if j is None:  # per questa carta non c'è un mazzetto (il Re)",
                  "                    return True",
                  "                pile[j].insert(0, c)",
                  "                c = pile[j].pop()",
                  *finita,
                  "                    return True",
                  "                chiave = (c, tuple(map(tuple, pile)))",
                  "                if chiave in visti:",
                  "                    return False",
                  "                visti.add(chiave)"]
        per_mossa.append(f"_catena_utile({carta})")
    if "sotto_libera" in voci:
        n = voci["sotto_libera"]
        per_mossa.append(f"({da_pila} + {n} >= len(self.{zd}) or not self.{zd}[{da_pila} + {n}])")
    if "trapunta" in voci:
        n = voci["trapunta"]
        prima += [f"        def _libera(_i):  # carte alternate verticali e orizzontali",
                  f"            _r, _c = divmod(_i, {n})",
                  f"            _g = self.{zd}",
                  f"            if (_r + _c) % 2 == 0:",
                  f"                return _r == 0 or _i + {n} >= len(_g) or not _g[_i - {n}] or not _g[_i + {n}]",
                  f"            return _c == 0 or _c == {n} - 1 or not _g[_i - 1] or not _g[_i + 1]", ""]
        per_mossa.append(f"_libera({da_pila})")
    if "rovesciata" in voci:
        z = voci["rovesciata"]
        prima += [f"        def _libera(_i):  # piramide con la punta in basso: file di 7, 6, …, 1",
                  f"            _n, _primo = next(_k for _k in range(1, 20) if _k * (_k + 1) // 2 >= len(self.{z})), 0",
                  f"            while _i >= _primo + _n:",
                  f"                _primo, _n = _primo + _n, _n - 1",
                  f"            _c, _sotto = _i - _primo, _primo + _n",
                  f"            return not any(self.{z}[_sotto + _k] for _k in (_c - 1, _c) if 0 <= _k < _n - 1)", ""]
        per_mossa.append(f"all(_libera(_p[1]) for _p in _m[1] if _p[0] == {z!r})" if gruppo
                         else f"_libera({da_pila})")
    if "estremi" in voci:
        per_mossa.append(f"_m[1][1] in (0, len({partenza}) - 1)")
    if "corta" in voci:
        per_mossa.append(f"len({arrivo}) < max(map(len, self.{za}))")
    if "adiacenti" in voci:
        n = voci["adiacenti"]
        per_mossa.append(f"all(abs(_a[1] // {n} - _b[1] // {n}) <= 1 and abs(_a[1] % {n} - _b[1] % {n}) <= 1 "
                         f"for _a, _b in itertools.combinations(_m[1], 2))")
    if "birilli" in voci:
        z = voci["birilli"]
        prima += ["        _vicini = {0: (1, 4), 1: (0, 2, 4, 5), 2: (1, 3, 5, 6), 3: (2, 6), 4: (0, 1, 5, 7),",
                  "                   5: (1, 2, 4, 6, 7, 8), 6: (2, 3, 5, 8), 7: (4, 5, 8, 9), 8: (5, 6, 7, 9), 9: (7, 8)}",
                  "",
                  "        def _colpo(_posti):  # una palla e 1-3 birilli che si toccano",
                  f"            _b = [_i for _z, _i, _ in _posti if _z == {z!r}]",
                  f"            _palle = [_z for _z, _i, _ in _posti if _z != {z!r}]",
                  "            if len(_palle) != 1 or not 1 <= len(_b) <= 3:",
                  "                return False",
                  "            _uniti = {_b[0]}",
                  "            for _ in _b:",
                  "                _uniti |= {_i for _i in _b if any(_j in _vicini[_i] for _j in _uniti)}",
                  f"            _somma = sum(self._rango(self.{z}[_i][-1]) for _i in _b)",
                  "            return len(_uniti) == len(_b) and \\",
                  "                _somma % 10 == self._rango(getattr(self, _palle[0])[-1]) % 10", ""]
        per_mossa.append("_colpo(_m[1])")
        if "primo_tiro" in voci:
            palle = " + ".join(f"len(self.{p.strip()})" for p in str(m.get("da_zona")).split(",") if p.strip() != z)
            per_mossa.append(f"({palle} < len(self._mazzo_orig) - len(self.{z}) "
                             f"or all(_p[1] > 3 for _p in _m[1] if _p[0] == {z!r}))")
    if "tutte_le_pile" in voci:
        zone = ", ".join(f"self.{z.strip()}" for z in str(m.get("da_zona")).split(","))
        per_mossa.append(f"len(_m[1]) == sum(map(bool, ({zone})))")
    if "accanto" in voci:
        n = voci["accanto"]
        prima += [f"        def _entra(_c, _i):  # successiva alla carta di sinistra; un 2 in prima colonna",
                  f"            if _i % {n} == 0:",
                  f"                return self._rango(_c) == 2",
                  f"            _s = self.{za}[_i - 1]",
                  f"            return bool(_s) and _s[-1][1] == _c[1] and self._rango(_c) == self._rango(_s[-1]) + 1", ""]
        per_mossa.append(f"_entra({carta}, _m[3])")
    if "su_vuota" in voci:
        per_mossa.append(f"(bool({arrivo}) or {carta}[1] == {voci['su_vuota'].lower()!r})")
    if "apre_con" in voci:
        per_mossa.append(f"(bool({arrivo}) or {carta}[0] == {voci['apre_con'].upper()!r})")
    if "seme_unico" in voci:
        per_mossa.append(f"(bool({arrivo}) or not any(_c[1] == {carta}[1] for _p in self.{za} for _c in _p))")
    if "labirinto" in voci:
        prima += [f"        def _entra(_c, _i):  # la griglia è una fila sola, circolare",
                  f"            _s, _d = self.{za}[_i - 1], self.{za}[(_i + 1) % len(self.{za})]",
                  f"            _r = self._rango(_c)",
                  f"            if _s and (_s[-1][1] == _c[1] and _r == self._rango(_s[-1]) + 1",
                  f"                       or _r == 1 and self._rango(_s[-1]) == 12):",
                  f"                return True",
                  f"            return bool(_d) and _d[-1][1] == _c[1] and _r == self._rango(_d[-1]) - 1", ""]
        per_mossa.append(f"_entra({carta}, _m[3])")

    if "solo" in voci:
        valori = tuple(voci["solo"].upper().split("+"))
        prima += ["        def _valore(_z, _i, _pos):",
                  "            _p = getattr(self, _z) if _i is None else getattr(self, _z)[_i]",
                  "            return _p[_pos][0]", ""]
        per_mossa.append(f"all(_valore(*_p) in {valori!r} for _p in _m[1])")
    if "figura_e_somma" in voci or "diversi" in voci:
        prima += ["        def _carte(_posti):",
                  "            return [(getattr(self, _z) if _i is None else getattr(self, _z)[_i])[_pos]",
                  "                    for _z, _i, _pos in _posti]", ""]
    if "figura_e_somma" in voci:
        prima += ["        def _una_figura(_posti):  # una figura e carte diverse che sommano il numero",
                  "            _r = [self._rango(_c) for _c in _carte(_posti)]",
                  "            _n = [_v for _v in _r if _v <= 10]",
                  f"            return len(_r) - len(_n) == 1 and len(set(_n)) == len(_n) and sum(_n) == {voci['figura_e_somma']}", ""]
        per_mossa.append("_una_figura(_m[1])")
    if "diversi" in voci:
        per_mossa.append("len({_c[0] for _c in _carte(_m[1])}) == len(_m[1]) "
                         "and len({_c[1] for _c in _carte(_m[1])}) == len(_m[1])")
    if "per_colore" in voci:
        per_mossa.append(f"(bool({arrivo}) or sum(bool(_p) and (_p[0][1] in 'cq') == ({carta}[1] in 'cq') "
                         f"for _p in self.{za}) < {voci['per_colore']})")
    if "contato" in voci:
        per_mossa.append(f"self._rango({carta}) == (self.{voci['contato']} - 1) % len(self.VALORI) + 1")
    if "vicina" in voci:
        n = voci["vicina"]
        prima += [f"        def _vicina(_i):  # il posto tocca una carta già posata",
                  f"            _g = self.{za}",
                  f"            return not any(_g) or any(_g[_j] for _j in range(len(_g)) if _j != _i",
                  f"                                     and abs(_j // {n} - _i // {n}) <= 1 and abs(_j % {n} - _i % {n}) <= 1)", ""]
        per_mossa.append("_vicina(_m[3])")

    if "progresso" in voci:
        sempre.append(f"self._da_sistemare_{nome} - self._carte_rimaste() >= {voci['progresso']}")
    if "dopo_carta" in voci:
        sempre.append(f"self._uscita_{valori_di(voci['dopo_carta'])[0]}")
    if "legata" in voci:
        z, _, seme = voci["legata"].partition("=")
        compagna = f"self.{z}[_m[3]]"
        per_mossa.append(f"(bool({arrivo}) or bool({compagna})"
                         + (f" and {compagna}[0][1] == {carta}[1])" if seme else ")"))
    for chiave, scarto in (("apre_prima", -1), ("apre_dopo", 1)):
        if chiave in voci:
            z = voci[chiave]
            prima_carta = f"self.{z}[0]" + ("" if genere(z) == "singola" else "[0]")
            per_mossa.append(f"(bool({arrivo}) or {piena(z)} and (self._rango({carta}) "
                             f"- self._rango({prima_carta})) % len(self.VALORI) == {scarto} % len(self.VALORI))")
    if "deboli" in voci:
        meno = {"pari": "", "meno": " - 1", "scelta": " - (not self.PARI)"}[voci["deboli"]]
        per_mossa.append(f"(len({arrivo}) < 2 or self._forza({carta}) <= self._forza({arrivo}[-1]){meno})")
    if "a_rotazione" in voci:
        per_mossa.append(f"_m[3] == self._prossima_{nome}")
    if "una_per_giro" in voci:
        per_mossa.append(f"_m[3] not in self._serviti_{nome}")
    if "intera" in voci:
        per_mossa.append(f"_m[2] == len({partenza})")
    if "valori" in voci:
        per_mossa.append(f"{carta}[0] in {valori_di(voci['valori'])!r}")
    if "mai_su" in voci:
        per_mossa.append(f"(not {arrivo} or {arrivo}[-1][0] not in {valori_di(voci['mai_su'])!r})")
    if "al_massimo" in voci:
        v, _, n = voci["al_massimo"].partition("=")
        per_mossa.append(f"sum(_c[0] == {valori_di(v)[0]!r} for _c in {arrivo} + {partenza}[-_m[2]:]) <= {n}")
    if "arrivo_libero" in voci:
        n = voci["arrivo_libero"]
        per_mossa.append(f"(_m[3] + {n} >= len(self.{za}) or not self.{za}[_m[3] + {n}])")
    if "contigua" in voci:
        n = voci["contigua"]
        per_mossa.append(f"(abs(_m[3] - {da_pila}) == {n} or abs(_m[3] - {da_pila}) == 1 "
                         f"and _m[3] // {n} == {da_pila} // {n})")
    if "sul_bordo" in voci:
        n = voci["sul_bordo"]
        per_mossa.append(f"(_m[3] < {n} or _m[3] >= len(self.{za}) - {n} or _m[3] % {n} in (0, {n - 1}))")
    if "riga_del_seme" in voci:
        per_mossa.append(f"self._suo_posto({carta}, _m[3])")
        if za == zd:
            per_mossa.append("not self._a_posto(_m[1])")
    if "doppia_a_posto" in voci:
        z = voci["doppia_a_posto"]          # la riga può essere ancora senza seme: lo sceglie la carta
        altra = f"_j != {da_pila} and " if z == zd else ""
        per_mossa.append(f"any({altra}_p and _p[-1] == {carta} and self._suo_posto(_p[-1], _j) "
                         f"for _j, _p in enumerate(self.{z}))")
    if "posti_arrivo" in voci:
        posti = {int(p) - 1 for p in voci["posti_arrivo"].split("+")}
        per_mossa.append(f"_m[3] in {posti!r}")
    # pile fuori gioco finché un'altra le blocca, da qualunque parte della mossa stiano
    if "bloccata_da" in voci:
        z = voci["bloccata_da"]
        per_mossa += [f"not self.{z}[{posto}]" for zona, posto in ((zd, da_pila), (za, "_m[3]"))
                      if zona != z and genere(zona) == "multi"]
    if "sovrapposte" in voci:
        prima.append(f"        _sopra = {pile_sopra(voci['sovrapposte'])!r}  # le pile che coprono ogni pila")
        n = sum(int(v) for v in voci["sovrapposte"].split("+"))
        per_mossa += [f"not any(self.{zona}[_j] for _j in _sopra[{posto}])"
                      for zona, posto in ((zd, da_pila), (za, "_m[3]"))
                      if genere(zona) == "multi" and quante(zona) == n]
    if "ponte" in voci:
        z = voci["ponte"]
        medio = f"self.{z}[_m[3]]"
        altra = "_m[1] != _m[3] and " if z == zd else ""
        per_mossa.append(f"({altra}bool({arrivo}) and bool({medio}) and {medio}[-1][1] == {carta}[1] "
                         f"and 2 * self._rango({medio}[-1]) == self._rango({arrivo}[-1]) + self._rango({carta}))")

    if not sempre and not per_mossa:
        return []
    righe = [f"    def _ammesse_{nome}(self, mosse) -> list:",
             '        """Vincoli della regola: quando e dove si può usare."""']
    if sempre:
        righe += [f"        if not ({' and '.join(sempre)}):" if len(sempre) > 1 else
                  f"        if not {sempre[0]}:" if not sempre[0].startswith("not ") else
                  f"        if {sempre[0][4:]}:",
                  "            return []"]
    righe += prima
    if per_mossa:
        righe.append("        return [_m for _m in mosse\n                if "
                     + "\n                and ".join(per_mossa) + "]")
    else:
        righe.append("        return mosse")
    return righe + [""]
