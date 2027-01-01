"""
core/vocabolario_wizard.py
==========================
Le parole con cui il wizard descrive un gioco: tipi di zona, sorgenti, condizioni ed effetti
delle mosse, schemi di distribuzione, fini, risultati e modelli di ricerca. Senza Qt: le usano
il generatore (``core/generatore_gioco.py``), la finestra (``ui/wizard_scaffold.py``) e le analisi.

I commenti delle voci sono la loro spiegazione: ``ui/analisi_gioco.py`` li legge da questo file
per il glossario, i tooltip e ``docs/formato_analisi_gioco.md`` (da rigenerare a ogni modifica).
"""

import re
import textwrap
from core.lingua import testi

#: semi del mazzo standard (giochi/costanti.py): cuori, quadri, fiori, picche
SEMI_WIZARD = ["c", "q", "f", "p"]

TIPI_ZONA = ["pila", "pila_coperta", "colonne", "righe", "griglia", "circolare", "cornice", "basi_seme", "contatore", "piramide", "tripeaks", "flauto_di_pan", "griglia_righe", "slot_singolo", "scarti", "file_aperte", "carta_pensata"]

#: tipi di zona formati da più pile: per loro conta il numero di pile
TIPI_MULTI = ("colonne", "righe", "griglia", "circolare", "cornice", "flauto_di_pan", "file_aperte")
#: tipi di zona che accettano una disposizione (stella, serpente…)
TIPI_DISPOSIZIONE = ("pila", "pila_coperta", "colonne", "righe", "griglia", "file_aperte", "circolare", "basi_seme", "scarti",
                     "cornice")
#: tipi di zona che si possono segnare come «sistemate»
TIPI_SISTEMATE = ("pila", "colonne", "righe", "griglia", "circolare", "file_aperte")

#: valori del campo «Layout» del passo 2
LAYOUT_TIPI = ["colonne", "righe", "griglia", "circolare", "strappacamicia", "stella"]

# ---------------------------------------------------------------------------
# DSL Mosse - tipi disponibili
# ---------------------------------------------------------------------------

# Sorgenti/destinazioni di una mossa
_DSL_ZONE_TIPI = [
    "cima(zona)",        # carta in cima a una pila singola
    "ogni_pila(zona)",   # cima di ciascuna pila di una zona a più pile (colonne)
    "sequenza(zona)",    # sequenza ordinata di carte scoperte in fondo a una pila
    "carta_e_sopra(zona)",  # una carta scoperta qualsiasi con tutte quelle che la coprono, anche non in ordine: la condizione vale per la più bassa (Yukon)
    "base_del_seme(zona)",  # base (basi_seme) del seme della carta
    "esposta(zona)",     # carta libera della piramide (non coperta da carte della riga sotto)
    "qualsiasi_libera",  # qualsiasi carta libera nel tableau
    "estremo_riga",      # prima o ultima carta di una riga (Coppie)
    "slot_singolo",      # slot singolo isolato (carta in mano / carta pescata)
    "pozzo",             # cima del pozzo/scarti
    "tallone",           # pesca dal tallone (non specifica carta)
    "mazzo_avversario",  # carta dalla mano dell'avversario (Strappacamicia)
    "coppia(zona)",      # due carte libere (in cima alle pile) delle zone, anche più d'una separate da virgola: escono insieme
    "terna(zona)",       # tre carte libere delle zone (es. J+Q+K dello stesso seme in Otto): escono insieme
    "gruppo(zona)",      # due o più carte libere delle zone, prima i gruppi più numerosi: escono insieme
    "fuori_gioco",       # destinazione: le carte escono dal gioco (nella zona scarti, se c'è)
    "sotto(zona)",       # destinazione: le carte vanno sotto la pila, coperte (carte vinte sotto il tallone)
    "ogni_carta(zona)",  # sorgente: qualsiasi carta di una pila, non solo la cima (carte pescate insieme, una fila)
    "tutta(zona)",       # sorgente: tutte le carte della pila (o delle zone separate da virgola) insieme
    "posto_della_carta(zona)",  # destinazione: la pila che spetta alla carta, pila i = valore i (Edvige); con una pila per seme e valore, i semi in fila (Strigoli)
]

# Lati di una zona «cornice» (campo Lati della riga della zona): i lati in uso
# nell'ordine delle pile, ognuno con «:pile» facoltativo (es. sinistra:3,alto:10,destra:3);
# senza numeri le pile si ripartiscono secondo la forma della zona nel Designer
_LATI_CORNICE = [
    "sinistra,alto,destra",       # aperta in basso: una fila in alto e due colonne che scendono ai lati (Crescent: sinistra:3,alto:10,destra:3)
    "alto,destra,basso",          # aperta a sinistra: la «C» rovesciata
    "destra,basso,sinistra",      # aperta in alto: una «U»
    "basso,sinistra,alto",        # aperta a destra: una «C»
    "alto,destra,basso,sinistra", # tutti e quattro i lati: un rettangolo chiuso
]

# Disposizione delle pile di una zona sul tavolo (campo Disposizione della riga
# della zona; non cambia le regole, solo il disegno: core/geometria.py)
_DISPOSIZIONI = [
    "normale",     # come vuole il tipo di zona
    "croce",       # 4 pile nelle braccia di una croce (alto, destra, basso, sinistra), attorno a una zona «stella:0»
    "angoli",      # 4 pile (le basi) agli angoli dello stesso quadrato della croce
    "stella:0",    # il centro della stella, con gli anelli attorno (Stella: il centro delle figure)
    "stella:1",    # pile sull'anello attorno al centro di una stella: angoli e metà dei lati (Stella: i mazzetti; 9 pile = griglia 3×3)
    "stella:2",    # anello successivo, con lo stesso centro (Stella: la cornice)
    "stella:3",    # anello ancora più esterno (Stella: le basi, le punte della stella)
    "serpente",    # carte una alla volta da sinistra a destra senza sovrapporsi, al bordo si scende e si torna indietro (Serpentone)
    "due_colonne", # solo per «griglia»: la prima metà delle pile in una colonna a destra, l'altra a sinistra, con le basi in mezzo (Four Corners)
    "specchio",    # solo per «righe»: a coppie ai due lati del centro, le pari aperte verso sinistra e le dispari verso destra (Fortress)
    "triangolo",   # solo per «griglia»: file sempre più corte e centrate, la più lunga in alto (i 10 birilli di Bowling: 4, 3, 2, 1)
    "celle:0,0;1,0;0,1;1,1",  # un posto (colonna,riga, anche a metà) per ogni pila: piramidi, croci, quadrati; una zona «celle» disegnata dentro un'altra ne usa la stessa griglia (Sultan, Windmill)
    "figura:0,0,0;1.5,0,45",  # figura libera: per ogni pila centro della carta (x,y in larghezze di carta) e gradi in senso orario; le zone «figura» stanno insieme (Udienze reali)
    "figura:0,0,0,destra;2,0,0,basso",  # come sopra, con le pile aperte a ventaglio: «destra» o «basso» dopo l'angolo mostra tutte le carte in quel verso (Sette-campana)
    "trapunta",    # solo per «griglia»: carte alternate verticali e orizzontali a scacchiera, incastrate tra loro (Indian Carpet)
    "orologio",    # solo per «circolare»: le pile sono le ore (la prima è l'ora 1) e l'ultima sta al centro (The Clock)
    "ore",         # solo per «circolare»: tutte le pile sono le ore, la prima è l'ora 1 e l'ultima è in alto (Watch)
    "cerchio",     # solo per «circolare»: pile su un cerchio dal diametro disegnato nel Designer (la prima in alto, in senso orario); le carte restano della misura normale e possono sovrapporsi; un cerchio disegnato dentro un altro gli è concentrico (Aldebaran)
    "arco",        # solo per «cornice»: le pile su un arco, dal basso a sinistra su e giù fino in basso a destra; dentro restano le altre zone (Archway, La Chatelaine)
]

# Cosa mostra una zona «contatore» (si sceglie nella riga della zona)
_CONTEGGI_CONTATORE = [
    "a_mano",          # il wizard non lo aggiorna: lo cambia il codice scritto a mano
    "carte_rimaste",   # carte non ancora sistemate (il risultato della partita: 0 = vittoria)
    "carte_uscite",    # carte sistemate: nelle basi, negli scarti o uscite dal gioco
    "mosse(regola)",   # quante volte si è applicata la regola con quel nome, es. mosse(gira) (il numero detto a voce del Carcerato)
    "punti(partenza:massimo)",   # punti che le regole tolgono e danno col vincolo «punti», es. punti(20:20): si parte da 20 e non si va oltre 20 (i punti vita di Scoundrel); senza «:massimo» non c'è un massimo
    "ribaltamenti(regola)",   # quante volte la regola dal tallone ha ribaltato il pozzo (ricicla_tallone…), es. ribaltamenti(pesca)
]

# Condizioni di legalità
_DSL_CONDIZIONI = [
    "sempre",                 # mossa sempre legale
    "valore_delle_basi",      # apre una base: vuota, col valore delle basi già avviate (la prima lo sceglie)
    "valore_basi_avviate",    # come valore_delle_basi, ma solo se una base è già avviata (Duchess)
    "seme_delle_basi",        # apre una base: vuota, col seme delle basi già avviate (la prima lo sceglie)
    "base_unica",             # apre una base: vuota, e nessun'altra comincia con la stessa carta
    "base_in_sequenza",       # apre una base: un valore sotto quello con cui comincia la base a sinistra (Precedence)
    "apre_colonna_basi",      # parametro = basi per colonna: apre in ordine, colonne con lo stesso ordine di semi, carta più bassa (Moojub)
    "apre_a_colori",          # parametro «zona:valore,…»: apre la base di quel valore, con i colori alternati tra le basi (Colours)
    "osmosi",                 # pile di un solo seme in cui si posa solo un valore già presente nella pila sopra (Osmosis)
    "ordine_comune",          # ogni base accetta i valori nell'ordine, qualsiasi, scelto dalla base più avanti: tutte hanno lo stesso valore allo stesso posto (Genesis)
    "colore_diverso",         # la carta è di colore diverso da quella su cui va
    "prima_pila_vuota",       # la destinazione è la prima pila vuota da sinistra
    "solo_carta_di_partenza", # la pila di arrivo ha solo la carta che l'ha aperta: vale come vuota (Salic Law)
    "apre_o_continua",        # parametro = valore che apre una pila nuova: le altre carte vanno sull'ultima aperta (distribuzione carta per carta)
    "vuota_sotto_base",       # pila vuota che accetta solo il valore sotto quello delle basi (Penguin)
    "tallone_vuoto",          # la regola vale solo a tallone finito (riserva che si scopre alla fine)
    "a_turno",                # la pila di arrivo è la prima tra quelle con meno carte (distribuzione giocata a giro)
    "blocco_somma",           # con ogni_carta(zona): carte vicine della stessa pila la cui somma è tra quelle del parametro (es. 10,20,30; J, Q, K valgono 10)
    "tra_uguali",             # con ogni_carta(zona): una o due carte vicine tra due dello stesso valore o seme; il parametro è la pila che fa da prima carta (Royal Marriage)
    "costruzione",            # regola a parametri: verso (scende|sale|su_o_giu), vincolo di seme (stesso_seme|stesso_colore|colori_alterni|seme_diverso|rotazione:cfqp), passo:N, giro, ecc.; su una destinazione vuota è falsa
    "adiacente_rango",        # la carta e quella di arrivo differiscono di un valore (TriPeaks, Aces-up)
    "adiacente_rango_circolare",  # come adiacente_rango, ma l'Asso sta accanto al Re (Golf «a giro»)
    "stesso_seme",            # la carta ha lo stesso seme di quella di arrivo
    "stesso_valore",          # la carta ha lo stesso valore di quella di arrivo
    "seme_o_valore",          # stesso seme oppure stesso valore (Coppie)
    "somma_target",           # i valori delle due carte sommano il numero del parametro (Piramide: 13 con 52 carte, 10 con 40; «8|11» = 8 con 40 carte, 11 con 52, come in Otto)
    "somma_target_variabile", # somma = carte per seme: 13 con 52 carte, 10 con 40 (Piramide con mazzo a scelta)
    "re_singolo",             # la carta è un Re: si scarta da solo
    "re_singolo_piramide",    # la carta è un Re scoperto della piramide: si scarta da solo
    "colore_alterno_scende",  # colori alternati e un valore in meno (colonne del Canfield)
    "stesso_seme_sale",       # stesso seme e un valore in più (basi del Canfield)
    "zona_vuota",             # la destinazione è vuota
    "re_su_vuota",            # destinazione vuota e la carta è un Re (ultimo valore)
    "asso_su_vuota",          # destinazione vuota e la carta è un Asso (primo valore)
    "esposta_libera",         # la sorgente non è coperta da altre carte
    "carta_sfida",            # la carta è un Asso, un 2 o un 3 (Strappacamicia)
    "risposta_a_sfida",       # l'avversario deve rispondere alla sfida corrente
    "valore_match_posizione", # il valore della carta corrisponde al numero del posto (Orologio)
    "scende",                 # un valore in meno, qualsiasi seme (Spider)
    "scende_stesso_seme",     # stesso seme e rango che scende di 1 (Spider, sequenze)
    "scende_seq_stesso_seme", # scende di 1 su qualsiasi seme, ma si spostano insieme solo carte dello stesso seme (Spider 2 e 4 semi)
    "nessuna_pila_vuota",     # distribuzione dal tallone: solo se nessuna pila è vuota (Spider)
    "valori_elenco",          # i valori sono quelli del parametro (es. J,Q,K); una carta sola: il suo valore è tra quelli
    "uguale_pensata",         # la carta è quella pensata (zona carta_pensata) (Ferroviere)
    "pescata_intera",         # la pila contiene ancora tutte le carte dell'ultima pescata: nessuna è stata usata (Orologio)
    "superata_stesso_seme",   # un'altra carta libera della stessa zona ha lo stesso seme e valore più alto, Asso alto (Aces up)
    "minore",                 # la carta vale meno di quella di arrivo, qualsiasi seme (cornice della Stella)
    "non_maggiore",           # destinazione vuota, o rango(da) <= rango(a), qualsiasi seme (centro della Stella: figure uguali o più basse)
    "colore_alterno_scende_circolare",  # colori alterni e rango che scende di 1, l'Asso va sul Re (Canfield)
    "sale_dalla_base",        # base per seme che parte dal valore della prima carta (distribuzione prima_carta) e sale, dopo il Re l'Asso (Canfield)
    "nessuna_altra_mossa",    # la regola vale solo se le regole precedenti non hanno mosse (ridistribuzione del Cavadenti)
    "stesso_seme_adiacente_circolare",  # stesso seme e rango +1 o -1, con l'Asso accanto al Re (tableau del Crescent)
    "non_carta_di_partenza",  # la carta non è l'ultima rimasta nella sua pila: la carta di partenza di una base resta ferma (Crescent)
    "stessa_riga_o_colonna",  # solo per coppia, terna o gruppo da una zona griglia: le carte stanno nella stessa riga o nella stessa colonna; parametro «colonne:N» = larghezza della griglia (Aces Square)
    "jolly",                  # la carta mossa o quella su cui va è un jolly (coppia, terna, gruppo: ce n'è almeno uno); per gli altri confronti di valore e colore il jolly non vale nessuna carta (Thieves)
    "stesso_seme_senza_assi", # solo per coppia, terna o gruppo: stesso seme e nessun Asso, gli Assi restano sul tavolo (Aces Square)
]

# Effetti collaterali dopo la mossa
_DSL_EFFETTI = [
    "nessuno",
    "scopri_sotto",           # gira la carta rimasta in cima (automatico se la zona ha carte coperte)
    "libera_sopra",           # scopre le carte della piramide che erano coperte
    "ricicla_tallone",        # quando tallone finisce, ribalta il pozzo (una volta); tutti i ricicla_*: parametro «Con rimescolamento» (rimescola) che mescola il nuovo tallone, acceso con l'opzione «mescola»
    "ricicla_tallone_n",      # ribalta il pozzo al massimo N volte (parametro del gioco n_round)
    "ricicla_illimitato",     # pagina senza limite di giri: come ricicla_tallone_n, parametro n_round «Max ribaltamenti» (predefinito 3)
    "scarta_in_pozzo",        # la carta va nel pozzo/scarti
    "segna_vuoto",            # la cella sorgente diventa vuota (piramide/griglia)
    "ridistribuisci",         # con sorgente tutta(zone): mescola le carte e le ridistribuisce una per pila a giro nella destinazione, al massimo n_round volte (Cavadenti)
    "passa_turno",            # passa il controllo all'avversario
    "prendi_pozzo",           # il giocatore corrente acquisisce il pozzo (Strappacamicia)
    "doppio_mazzo",           # due mazzi senza gli Assi (Stella)
    "elimina_coppia",         # la carta mossa e quella su cui va escono dal gioco (Otto, Coppie)
    "rimuovi_sequenza",       # una sequenza completa Re→Asso dello stesso seme esce dal gioco (Spider)
    "gira_sotto",             # ogni_pila(zona) -> posto_della_carta(zona) sulla stessa zona: la carta scoperta in cima alla pila corrente va sotto la pila del suo posto, e si scopre la carta in cima a quella (The Clock)
    "scambia_cima",           # la carta va scoperta sotto la pila di destinazione e la carta che era in cima torna da dove veniva (Edvige, Strigoli)
    "mescola",                # le carte spostate si mescolano prima di posarle (Ferroviere)
    "capovolgi",              # le carte spostate si capovolgono: il pozzo girato torna tallone (Orologio)
    "obbligatoria",           # se la mossa è possibile è l'unica permessa (colonna vuota dalla riserva in Canfield)
    "automatica",             # come «nessuno», ma nella partita a mano la mossa si fa da sola quando è la prima permessa (Re di Strigoli, buchi del Tappeto)
    "sostituisce",            # la pila di arrivo esce dal gioco (va negli scarti) e la carta mossa prende il suo posto (l'arma nuova di Scoundrel)
    "ruota",                  # con sorgente tutta(zona): in ogni pila della destinazione la carta in fondo va in cima, al massimo n_round volte («Mescola» del Crescent)
    "porta_al_posto",         # con ogni_carta(zona) in file_aperte, parametro +N/-N: la carta N posti più in là prende il posto di quella scelta, che esce dal gioco (Accordion)
    "nuova_riga",             # con tallone -> ogni_pila(zona) su una griglia: una carta nella riga successiva, parametro «colonne:N»; i buchi restano (Babette)
    "semina",                 # con tutta(zona) -> ogni_pila: a ogni mossa si raccoglie un mazzetto, dall'ultimo al primo, e se ne danno le carte una per mazzetto dal suo posto (Matrimony)
    "esilio",                 # con tutta(zone) -> ogni_pila(zona): raccoglie e ridistribuisce con la regola del passo «esilio», al massimo n_round volte (Leoni's Own)
    "cribbage",               # con tutta(crib,mani) -> fuori_gioco: si gira lo starter, si contano i punti e si dà la mano dopo, parametro «punti:4» (contatore e numero di mani)
    "cerca_reale",            # con tutta(zona) -> fuori_gioco: un giro di ricerca del poker reale in tutte le pile, che poi si ridistribuiscono in una di meno; parametro i valori (Royal Flush)
    "scambia_re",             # con cima(zona) -> fuori_gioco: il quarto Re si scambia con una carta coperta di «a zona» (parametro «K | ore») (Watch)
    "scivola",                # con tutta(zona) -> ogni_pila(zona) sulla stessa griglia: in ogni riga le pile scivolano da un lato, senza cambiare riga; parametro «righe:N» (la larghezza) con destra, sinistra o alterna (Sterzate Brusche)
    "compatta",               # con tallone -> ogni_pila(zona) su una griglia: le carte scorrono ai primi posti, in ordine di lettura, e i posti in fondo si riempiono dal tallone (Aces Square, Monte Carlo)
]

# Distribuzione iniziale: come le carte del mazzo vanno nelle zone
_DISTRIB_SCHEMI = [
    "resto",      # tutte le carte non ancora distribuite (tallone)
    "n_carte",    # N carte in una pila singola
    "per_pila",   # N carte in ciascuna pila di una zona a più pile
    "scala",      # pila i-esima con i carte (1, 2, 3, ...), come Klondike
    "assi",       # un asso per base, tolto dal mazzo: basi_seme, o una zona a più pile con i semi a giro (Stella: creati se il mazzo è senza assi)
    "a_giro",     # N carte in tutto, una per pila a giro (Spider: 54 su 10 → 6,6,6,6,5…)
    "in_fila",    # tutte le carte rimaste in fila, nell'ordine del mazzo: la prima in fondo alla pila (Serpentone)
    "prima_carta",  # basi_seme: una carta sulla base del suo seme; il suo valore è quello da cui partono le basi (Canfield); con «tutte» in «scelte» vanno sulle basi anche le altre carte di quel valore (The Little Corporal)
    "piramide",   # piramide: N righe, la riga i con i carte (7 righe = 28 carte)
    "tripeaks",   # tripeaks: N file (4 = 3, 6, 9 e 10 carte: 28 carte), tre picchi con la base condivisa
    "re",         # come «assi», ma con un Re per base: basi che scendono dal Re (Crescent)
    "scelte",     # carte precise tolte dal mazzo, campo «scelte»: «5» (tutte), «A:*» (una), «K:p» (quella), «a_caso:c» (una carta a caso di quel seme, qualunque mazzo), «2-10:c» (a caso tra i ranghi da 2 a 10): una per pila, per seme, o in cima al mazzo per la piramide
    "in_base",    # dopo per_pila, «J:c,10:f>basi»: la carta di partenza esce dal mazzetto, va al primo posto vuoto della zona e il mazzetto riceve la carta successiva (Matrimony)
    "con_basi",   # griglia 2×6, tutto il mazzo a giro; le carte che aprono o continuano le basi («basi_asso,basi_re») ci vanno subito, i mazzetti laterali solo sulla base della loro riga (Four Corners)
    "doppio",     # due mazzi: la zona riceve una copia di ogni carta, le altre si rimescolano tra loro (Pas de Deux)
    "esilio",     # tutto il mazzo a giro su 13 mazzetti (i 12 della zona più quello in «scelte», «tredicesima>esiliate»): la carta col valore del mazzetto va tra le esiliate (Leoni's Own)
    "in_fondo",   # nelle pile già date, le carte dei valori in «scelte» vanno in fondo (Baker's Dozen)
    "per_pila_distinte",  # come per_pila, senza due carte dello stesso valore nella pila: quella ripetuta torna in fondo al mazzo
    "fino_a",     # a giro, finché ogni pila ha N carte
    "becco",      # la prima carta va sulla prima pila e fissa il valore delle basi; le altre dello stesso valore vanno sulla zona basi_seme scritta in «scelte» (Penguin)
    "re_sulle_prime",  # zona a più pile: un Re, tolto dal mazzo, su ciascuna delle prime N pile (Precedence)
    "quante",     # zona a più pile: le carte di ogni pila sono scritte in «scelte» (8,7,6,…)
    "al_posto",   # zona a più pile: tutte le carte rimaste vanno ciascuna nella pila del proprio valore (posto_della_carta), come Archway
    "al_massimo", # nelle pile già date restano al massimo N carte dei valori in «scelte» («J,Q,K»): quelle in più vanno in fondo al mazzo e si sostituiscono (Coprisette)
    "mazzi_in_fila",  # più mazzi usati uno dopo l'altro e non mescolati insieme: prima tutte le carte rimaste del primo, poi quelle del secondo; si mette prima di «resto» (Cresci e Cala)
    "di_mezzo",   # nelle pile già date con N carte del valore in «scelte» («J>riserva»), quella di mezzo si scambia con la cima della zona
]
_DISTRIB_COPERTE = [
    "nessuna",            # tutte scoperte
    "tranne_ultima",      # coperte tutte tranne l'ultima di ogni pila
    "tutte",              # tutte coperte
    "alternate",          # una scoperta e una coperta: scoperta l'ultima di ogni pila, coperta quella sotto, e così via (Trillium)
]

# Condizioni di fine partita
_DSL_FINE_TIPI = [
    "zona_vuota",             # una zona specifica è vuota
    "tutte_zone_vuote",       # tutte le zone del tableau sono vuote
    "n_carte_rimaste",        # restano al massimo N carte (0 = tutte tolte)
    "basi_complete",          # tutte le basi hanno 13 carte (o target seme)
    "nessuna_mossa",          # non esistono mosse legali
    "risultato_zero",         # il risultato della partita è 0, anche se restano mosse (es. fuori_serie: Scorpion, Wasp)
    "punti_a_zero",           # il contatore «punti(…)» indicato è arrivato a 0: la partita si ferma lì, e nel risultato conta anche la carta che l'ha chiusa (i punti vita di Scoundrel)
    "tallone_esaurito",       # tallone vuoto e nessuna mossa
    "avversario_senza_carte", # l'avversario ha esaurito le carte (Strappacamicia)
    "n_round_esauriti",       # raggiunto il numero massimo di re-deal (Cavadenti)
    "max_passi",              # raggiunto il limite di passi senza progressi (Stella)
    "orologio_bloccato",      # un riciclo non produce eliminazioni (Orologio)
    "coincidenza",            # la carta in cima alla zona ha il valore detto dal contatore mosse(…) quando è stata girata (Carcerato); «zona:N» fa ripartire il conteggio dopo N numeri (Un Due Tre: «banco:3»)
    "quarto_re",              # esce scoperto il quarto Re: gli altri tre sono già sotto l'ultima pila della zona (con l'effetto gira_sotto: The Clock)
]

# Risultato di una partita (0 = vittoria): cosa conta, con un eventuale « - N» (es. «carte_rimaste - 4»)
_RISULTATI = [
    "carte_rimaste",      # carte non sistemate: fuori dalle basi, dagli scarti e da quelle uscite dal gioco
    "carte_in(zona)",     # carte nelle zone indicate, separate da virgola (es. carte_in(piramide))
    "contatore(zona)",    # il valore del contatore (es. i giri in più del Ferroviere)
    "fuori_posto(zona)",  # pile della zona con almeno una carta che non è al suo posto (posto_della_carta)
    "fuori_base(zona:valore)",  # carte del mazzo fuori dalle pile che partono dal valore della loro zona, es. fuori_base(riga_due:2,riga_tre:3)
    "fuori_fila(zona:colonne)",  # griglia: carte non ancora in fila (stesso seme dal 2) all'inizio della loro riga (Gaps)
    "fuori_labirinto(zona)",     # griglia: carte non in serie Asso→Donna nell'ordine di lettura (Maze)
    "somma_cime(zona:N)",        # distanza dalla somma N delle carte in cima alle pile (Ninety-One)
    "fuori_torre(zona)",         # carte non ancora nella torre: una pila decrescente dal valore più alto (Tower of Hanoy)
    "punti_poker(zona:N)",       # punti che mancano a N con le mani di poker di righe e colonne della griglia; «zona:Nd» conta anche le due diagonali
    "punti_mancanti(contatore:N)",  # punti che mancano a N al contatore (Cribbage Solitaire)
    "coperte_o_fuori_posto(zona)",  # come fuori_posto, e conta anche le pile con carte mai scoperte (Watch)
    "punti_cribbage(zona:N)",    # punti che mancano a N col cribbage di righe e colonne; si aggiunge «,starter», la pila della carta che vale per tutte
    "coperte(zona)",      # carte ancora coperte nelle zone indicate: nelle zone a più pile quelle non ancora scoperte, nelle altre tutte le carte (The Clock)
    "fuori_serie(zona)",  # carte delle zone indicate fuori da una serie completa Re→Asso dello stesso seme, che resta sul tavolo; «zona:sale» = carte di tutto il mazzo fuori dalle serie dello stesso seme che salgono dall'Asso in fondo alla pila (Secondo K); «zona:colori_alterni» e «zona:qualsiasi_seme» = carte di tutto il mazzo fuori dalle serie Re→Asso a colori alterni o senza vincolo di seme (Four Stacks)
    "fuori_riga(zona)",   # griglia col vincolo riga_del_seme: posti senza la loro carta, un valore per colonna e un seme per riga (Sofia)
]


# ---------------------------------------------------------------------------
# Catalogo dei modelli BT elaborati sui giochi S_*.py
# Ogni voce: { id, label, descrizione, richiede_lookahead,
#              codice_metodo (stringa), codice_gioca_frammento (stringa) }
# ---------------------------------------------------------------------------

#: la carta jolly (campo «Jolly» del mazzo): valore e seme propri
JOLLY = ("JO", "j")


def valore_carta(testo: str) -> str:
    """Il valore come sta nelle carte del mazzo: l'Asso, che si scrive «A», è «1»."""
    testo = testo.upper()
    return "1" if testo == "A" else testo


#: genere del gioco, oltre al solitario (valore di GIOCO_INFO["genere"]: filtro dell'elenco dei giochi)
GENERI = {"avventura": testi("Avventura con le carte")}


def carte_tolte(testo) -> tuple[list, list]:
    """Il campo «Senza»: (valori tolti in tutti i semi, carte tolte solo in alcuni semi).
    «Q,K» toglie Donne e Re; «J:cq,A:cq» toglie solo i Fanti e gli Assi rossi."""
    valori, carte = [], []
    for voce in re.split(r"[,;\s]+", str(testo or "")):
        valore, _, semi = voce.partition(":")
        if valore and semi:
            carte += [(valore_carta(valore), s) for s in SEMI_WIZARD if s in semi.lower()]
        elif valore:
            valori.append(valore_carta(valore))
    return valori, [c for c in dict.fromkeys(carte) if c[0] not in valori]


def valori_in_punti(testo) -> dict:
    """Il campo «Valori in punti»: «A=14,K=13» → {"1": 14, "K": 13}."""
    return {valore_carta(v): int(n) for v, n in re.findall(r"(\w+)\s*=\s*(\d+)", str(testo or ""))}


def nome_wizard(nome: str, strategico: bool) -> str:
    """
    Nome di un gioco costruito col wizard: prefisso ``S_`` se le regole lasciano una scelta
    (modello BT con look-ahead), ``D_`` se il gioco è deterministico, e suffisso ``_wiz``.
    Un prefisso ``D_``/``S_`` che non corrisponde alla natura delle regole viene corretto e un
    suffisso ``_wiz``/``_wizard`` già presente non si ripete
    (es. ``Klondike`` → ``S_Klondike_wiz``, ``S_Otto_wizard`` deterministico → ``D_Otto_wiz``).
    """
    base = re.sub(r"[^A-Za-z0-9_]+", "_", (nome or "").strip()).strip("_")
    base = re.sub(r"^[DdSs]_", "", base)
    base = re.sub(r"(_wiz(ard)?)+$", "", base, flags=re.IGNORECASE).strip("_") or "NuovoGioco"
    return f"{'S' if strategico else 'D'}_{base}_wiz"


BT_MODELLI = [
    {
        "id":   "nessuno",
        "label":testi("- Nessun BT (gioco deterministico) -"),
        "desc": testi("Il gioco non usa backtracking. Nessun metodo _bt aggiunto."),
        "lk":   False,
        "metodo": "",
        "gioca_frammento": "        # Nessun look-ahead: scegli la prima mossa disponibile\n"
                           "        best = mosse[0]",
    },
    {
        "id":   "lookahead_regole",
        "label":testi("Look-ahead sulle regole del wizard (generico)"),
        "desc": (testi("Per ogni mossa legale esplora le mosse successive fino a LOOKAHEAD livelli, "
                    "usando le stesse regole generate dal wizard, e sceglie quella che porta alla "
                    "posizione migliore (più carte sistemate, meno carte coperte). A parità di "
                    "valutazione vale l'ordine delle regole. Le posizioni già viste non si "
                    "ripetono e le valutazioni sono memorizzate.\n\n"
                    "Funziona senza scrivere codice: è il modello da usare per i giochi S_ creati "
                    "con il wizard. La valutazione è in _punteggio() e si può raffinare a mano.")),
        "lk":   True,
        "metodo": "",
        "gioca_frammento": "",
    },
    {
        "id":   "dfs_turno",
        "label":testi("DFS per-turno + look-ahead inter-turno (Aces-up)"),
        "desc": (testi("DFS iterativo con stack esplicito ed eliminazione degli stati duplicati "
                    "all'interno di un turno. Look-ahead multi-turno ricorsivo con memo condivisa "
                    "(chiave: tableau + prime 8 carte mazzo + turni_rimasti). "
                    "Adatto a giochi a scoperta periodica (N carte per turno).")),
        "lk":   True,
        "metodo": textwrap.dedent('''
    # ── BT: DFS per-turno + look-ahead inter-turno ─────────────────────
    def _bt(self, tableau, turni_rimasti, memo):
        # Valuta (carte_minime, colonne_vuote) per un tableau con look-ahead.
        # Memoization inter-turno: chiave (tableau_tuple, mazzo[:8], turni).
        if turni_rimasti == 0 or len(self._mazzo_rimanente) < self._N_SCOPRI:
            cr    = sum(len(c) for c in tableau)
            vuote = sum(1 for c in tableau if not c)
            return cr, vuote
        key = (
            tuple(tuple(c) for c in tableau),
            tuple(self._mazzo_rimanente[:8]),
            turni_rimasti,
        )
        if key in memo:
            return memo[key]
        # Scopri le prossime N carte
        mazzo_dopo = list(self._mazzo_rimanente)
        t2 = [list(c) for c in tableau]
        for k in range(self._N_SCOPRI):
            t2[k].insert(0, mazzo_dopo.pop(0))
        # DA COMPLETARE: sostituire _dfs_turno con la DFS specifica del gioco
        stati_finali = self._dfs_turno(t2)
        miglior_cr, miglior_vuote = 9999, 0
        for stato_f in stati_finali:
            cr, vuote = self._bt(stato_f, turni_rimasti - 1, memo)
            if cr < miglior_cr or (cr == miglior_cr and vuote > miglior_vuote):
                miglior_cr, miglior_vuote = cr, vuote
        result = (miglior_cr, miglior_vuote)
        if len(memo) < 50_000:
            memo[key] = result
        return result
'''),
        "gioca_frammento": textwrap.dedent('''
        # Dizionario memo condiviso per tutta la partita (BT std)
        memo = {}
        # Per ogni turno: DFS sul turno + look-ahead
        # tableau_ottimo, mosse = self._risolvi_turno(
        #     self.tableau, lookahead=self.LOOKAHEAD, memo=memo)
'''),
    },
    {
        "id":   "bt_ab_memo_rollout",
        "label":testi("BT ricorsivo + alpha-beta + memoization + rollout (Canfield)"),
        "desc": (testi("BT ricorsivo standard con: "
                    "chiave cache COMPLETA; auto_moves() prima di ogni frame; "
                    "rollout greedy al nodo foglio; move ordering: basi prima, GIRA per ultima; "
                    "alpha-beta pruning. "
                    "Adatto a giochi con tableau + pozzo + riserva (Canfield-like).")),
        "lk":   True,
        "metodo": textwrap.dedent('''
    # ── BT: ricorsivo, alpha-beta, memoization completa, rollout ───────
    def _auto_moves(self, stato):
        # Applica mosse obbligatorie (es. verso le basi) finché possibile.
        # DA COMPLETARE: implementare per il gioco specifico
        return stato

    def _rollout(self, stato, max_steps=40):
        # Simulazione greedy veloce al nodo foglio (senza ricorsione BT).
        stato = self._auto_moves(stato)
        for _ in range(max_steps):
            mosse = self._mosse(stato)
            if not mosse:
                break
            mosse.sort(key=self._priority, reverse=True)
            stato = self._applica(stato, mosse[0])
            stato = self._auto_moves(stato)
        return self._score(stato)

    def _score(self, stato):
        # Euristica: sovrascrivi con la valutazione specifica del gioco.
        return 0

    def _priority(self, mossa):
        # Priorità mossa: valori alti = esaminata prima.
        return 0

    def _bt(self, stato, depth, alpha, beta, visited):
        # BT standardizzato:
        # 1. auto_moves + early exit vittoria
        # 2. memoization con chiave completa
        # 3. depth==0 -> rollout
        # 4. move ordering
        # 5. alpha-beta
        # 6. salva in visited
        stato = self._auto_moves(stato)
        score = self._score(stato)
        if score >= 520:   # soglia vittoria - adattare
            return score
        key = self._chiave_bt(stato)
        if key in visited:
            return visited[key]
        if depth == 0:
            result = self._rollout(stato)
            if len(visited) < 50_000:
                visited[key] = result
            return result
        mosse = self._mosse(stato)
        mosse.sort(key=self._priority, reverse=True)
        best = score
        for m in mosse:
            s2  = self._applica(stato, m)
            val = self._bt(s2, depth - 1, alpha, beta, visited)
            if val > best:
                best = val
            alpha = max(alpha, best)
            if beta <= alpha:
                break
        if len(visited) < 50_000:
            visited[key] = best
        return best

    def _chiave_bt(self, stato):
        # Chiave COMPLETA per la cache. Personalizzare per il gioco.
        return tuple(stato) if isinstance(stato, list) else stato
'''),
        "gioca_frammento": textwrap.dedent('''
        visited = {}   # cache BT per tutta la partita
        # Per ogni mossa candidata:
        # val = self._bt(stato_dopo, self.LOOKAHEAD - 1,
        #                float('-inf'), float('inf'), visited)
'''),
    },
    {
        "id":   "bt_ab_memo_no_redeal",
        "label":testi("BT ricorsivo + alpha-beta + memo, stop pre-re-deal (Cavadenti)"),
        "desc": (testi("Come il modello Canfield, ma il look-ahead si ferma prima del re-deal "
                    "casuale (non deterministico). Usa l'euristica locale in sostituzione. "
                    "Nessun deepcopy: stato immutabile (tuple). "
                    "Adatto a giochi con ridistribuzione casuale delle carte.")),
        "lk":   True,
        "metodo": textwrap.dedent('''
    # ── BT: ricorsivo + alpha-beta + memo, stop pre-re-deal ────────────
    def _score(self, stato):
        # Euristica: sovrascrivi con la valutazione specifica del gioco.
        return 0

    def _mosse_da_stato(self, stato):
        # Genera le mosse legali sullo stato immutabile.
        # DA COMPLETARE: implementare
        return []

    def _applica_mossa_stato(self, stato, mossa):
        # Applica mossa, ritorna nuovo stato immutabile.
        # DA COMPLETARE: implementare
        return stato

    def _auto_base_stato(self, stato):
        # Forza mosse obbligatorie, ritorna nuovo stato.
        # DA COMPLETARE: implementare
        return stato

    def _bt(self, stato, depth, alpha, beta, visited):
        # BT che si ferma prima del re-deal (non deterministico):
        # 1. auto_base_stato
        # 2. memoization (chiave = stato completo)
        # 3. depth==0 o nessuna mossa -> euristica locale
        # 4. move ordering + alpha-beta
        # 5. salva in visited
        stato = self._auto_base_stato(stato)
        key   = stato   # già tupla hashabile
        if key in visited:
            return visited[key]
        mosse = self._mosse_da_stato(stato)
        if depth == 0 or not mosse:
            score = self._score(stato)
            if len(visited) < 50_000:
                visited[key] = score
            return score
        mosse.sort(key=lambda m: self._priorita(m, stato), reverse=True)
        best = self._score(stato)
        for m in mosse:
            s2  = self._applica_mossa_stato(stato, m)
            val = self._bt(s2, depth - 1, alpha, beta, visited)
            if val > best:
                best = val
            alpha = max(alpha, best)
            if beta <= alpha:
                break
        if len(visited) < 50_000:
            visited[key] = best
        return best

    def _priorita(self, mossa, stato):
        # Priorità mossa per move ordering. Sovrascrivi.
        return 0
'''),
        "gioca_frammento": textwrap.dedent('''
        visited = {}   # cache BT per tutta la partita (non svuotata tra mosse)
        # Scegli mossa:
        # val = self._bt(stato_dopo, self.LOOKAHEAD - 1,
        #                float('-inf'), float('inf'), visited)
'''),
    },
    {
        "id":   "bt_puro_cache_persistente",
        "label":testi("BT puro + cache persistente per partita (Coppie / Piramide)"),
        "desc": (testi("BT ricorsivo senza rollout. "
                    "Cache dict per tutta la partita (NON svuotata a ogni mossa); "
                    "chiave = stato completo; move ordering: mosse che svuotano righe/colonne prima; "
                    "alpha-beta pruning; score massimizzato al nodo foglio. "
                    "Adatto a giochi con spazio degli stati moderato e struttura a righe.")),
        "lk":   True,
        "metodo": textwrap.dedent('''
    # ── BT: puro, cache persistente, alpha-beta ─────────────────────────
    def _valuta(self, stato):
        # Score: sovrascrivi con la valutazione specifica del gioco.
        rimaste = sum(c is not None for riga in stato for c in riga)
        return (len(stato) * len(stato[0]) - rimaste) * 100

    def _mosse_da_stato(self, stato):
        # Genera le mosse legali sullo stato. Sovrascrivi.
        return []

    def _applica_mossa_stato(self, stato, mossa):
        # Applica mossa, ritorna nuovo stato immutabile. Sovrascrivi.
        return stato

    def _mossa_priority(self, stato, mossa):
        # Priorità mossa: valori alti = esaminata prima. Sovrascrivi.
        return 0

    def _bt(self, stato, depth, alpha, beta, visited):
        # BT puro con cache persistente:
        # 1. memoization (chiave = stato intero)
        # 2. nessuna mossa / depth==0 -> euristica
        # 3. move ordering + alpha-beta
        # 4. salva in visited (mai svuotata: gli stati sono riusabili)
        key = tuple(tuple(r) for r in stato) if isinstance(stato[0], (list, tuple)) else tuple(stato)
        if key in visited:
            return visited[key]
        mosse = self._mosse_da_stato(stato)
        if not mosse or depth <= 0:
            score = self._valuta(stato)
            if key not in visited:
                visited[key] = score
            return score
        mosse.sort(key=lambda m: self._mossa_priority(stato, m), reverse=True)
        best = self._valuta(stato)
        for m in mosse:
            nuovo = self._applica_mossa_stato(stato, m)
            score = self._bt(nuovo, depth - 1, alpha, beta, visited)
            if score > best:
                best = score
            alpha = max(alpha, best)
            if beta <= alpha:
                break
        if len(visited) < 50_000:
            visited[key] = best
        return best
'''),
        "gioca_frammento": textwrap.dedent('''
        visited = {}   # cache persistente per tutta la partita
        # Scegli mossa:
        # val = self._bt(stato_dopo, self.LOOKAHEAD - 1,
        #                float('-inf'), float('inf'), visited)
'''),
    },
    {
        "id":   "bt_move_ordering_no_cache",
        "label":testi("BT puro senza cache + move ordering (Stella)"),
        "desc": (testi("BT senza memoization: adatto quando la chiave di stato è molto grande "
                    "(es. molte pile con molte carte) e la cache produce quasi sempre miss. "
                    "Ottimizzazioni: move ordering (mosse verso le basi prima, trova best presto); "
                    "stop_check a ogni frame; nessuna memoization (overhead zero). "
                    "Adatto a giochi con branching factor basso e stato molto grande.")),
        "lk":   True,
        "metodo": textwrap.dedent('''
    # ── BT: senza cache, move ordering ──────────────────────────────────
    def _valuta_stato(self, *args):
        # Score: sovrascrivi con la valutazione specifica del gioco.
        return 0

    def _genera_mosse(self, *args):
        # Genera le mosse legali. Sovrascrivi.
        return []

    def _esegui_mossa(self, *args):
        # Applica mossa su copie, ritorna nuovo stato. Sovrascrivi.
        return args[:-1]   # placeholder

    def _priority_bt(self, mossa):
        # Priorità: mosse verso le basi = 1, altre = 0. Adattare.
        return 1 if mossa[0] in ('TO_BASE', 'CO_TO_BASE') else 0

    def _backtrack(self, stato, depth, stop_check):
        # BT senza cache (grande spazio degli stati):
        # 1. stop_check a ogni frame
        # 2. depth==0 / nessuna mossa -> euristica
        # 3. move ordering (trova best presto, taglia implicitamente rami)
        # 4. nessuna memoization
        if stop_check and stop_check():
            return self._valuta_stato(stato)
        if depth == 0:
            return self._valuta_stato(stato)
        mosse = self._genera_mosse(stato)
        if not mosse:
            return self._valuta_stato(stato)
        mosse.sort(key=self._priority_bt, reverse=True)
        best = -1
        for mv in mosse:
            nuovo = self._esegui_mossa(stato, mv)
            val   = self._backtrack(nuovo, depth - 1, stop_check)
            if val > best:
                best = val
        return best
'''),
        "gioca_frammento": textwrap.dedent('''
        # Nessuna struttura memo: il BT è completamente stateless
        # Scegli mossa:
        # score = self._backtrack(stato_dopo, self.LOOKAHEAD - 1, stop_check)
'''),
    },
]


# ---------------------------------------------------------------------------
# Esempio completo nel formato di _snap(): Klondike, spiegato nella Guida. La finestra
# Esempi carica la sua copia in analisi/S_Klondike_wiz.json (stesso codice generato)
# ---------------------------------------------------------------------------

def _mossa(nome, da, da_zona, a, a_zona, condizione, op="", condizione2="sempre",
           param="", effetto="nessuno"):
    return {"nome": nome, "da": da, "da_zona": da_zona, "a": a, "a_zona": a_zona,
            "condizione": condizione, "op": op, "condizione2": condizione2,
            "param": param, "effetto": effetto}


ESEMPIO_KLONDIKE = {
    "meta": {
        "nome": "S_Klondike_wiz",
        "desc": ("1. Tipo mazzo\n"
                 "- Carte: 52, un mazzo.\n"
                 "- Ordine dei valori: dall'Asso (basso) al Re.\n"
                 "- Opzioni: Carte per pescata, da 1 a 5 (1); Max ribaltamenti (3); Con rimescolamento (no).\n"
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
                 "- Spostamenti: sulle colonne in discesa a colori alterni, dalle altre colonne, dal pozzo o dalle basi.\n"
                 "- Gruppi di carte: sequenze ordinate, intere o in parte, da una colonna all'altra.\n"
                 "- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re.\n"
                 "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
                 "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n"
                 "- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n"
                 "\n"
                 "4. Condizione di vittoria\n"
                 "- Vittoria: le 52 carte sono tutte sulle basi.\n"
                 "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
                 "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
                 "\n"
                 "5. Assunzioni\n"
                 "- Scelte fatte: non applicabile.\n"
                 "- Regole non applicate: non applicabile."),
        "bt": [m["id"] for m in BT_MODELLI].index("lookahead_regole"), "m40": False, "m52": True, "doppio": False, "gioc": 1,
        "vit_val": "0", "vit_lbl": "Vittoria",
        "asse_x": "Carte rimaste", "asse_y": "Frequenza", "layout": 0,
    },
    "params": [
        # Il motore gioca ogni livello da 1 a lookahead_max: a livello 4 ~0,3 s a partita
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "default": 100},
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "default": 4},
    ],
    "zone": [
        {"nome": "tallone", "tipo": "pila_coperta", "etichetta": "Tallone"},
        {"nome": "pozzo",   "tipo": "pila",         "etichetta": "Scarto"},
        {"nome": "basi",    "tipo": "basi_seme",    "etichetta": "Basi"},
        {"nome": "colonne", "tipo": "colonne",      "etichetta": "Colonne", "n": 7},
    ],
    "distrib": [
        {"zona": "colonne", "schema": "scala", "carte": 1, "coperte": "tranne_ultima"},
        {"zona": "tallone", "schema": "resto", "carte": 1, "coperte": "nessuna"},
    ],
    "mosse": [
        _mossa("colonna_base", "ogni_pila(zona)", "colonne", "base_del_seme(zona)", "basi",
               "stesso_seme_sale", "o", "asso_su_vuota"),
        _mossa("scarto_base", "pozzo", "pozzo", "base_del_seme(zona)", "basi",
               "stesso_seme_sale", "o", "asso_su_vuota"),
        _mossa("sequenza", "sequenza(zona)", "colonne", "ogni_pila(zona)", "colonne",
               "colore_alterno_scende", "o", "re_su_vuota"),
        _mossa("scarto_colonna", "pozzo", "pozzo", "ogni_pila(zona)", "colonne",
               "colore_alterno_scende", "o", "re_su_vuota"),
        _mossa("pesca", "tallone", "tallone", "pozzo", "pozzo", "sempre",
               param="1", effetto="ricicla_illimitato"),
        _mossa("base_colonna", "base_del_seme(zona)", "basi", "ogni_pila(zona)", "colonne",
               "colore_alterno_scende"),
    ],
    "fine": [
        {"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"},
        {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""},
    ],
}
