# Le distribuzioni approssimanti

Nella scheda **Frequenze** l'istogramma delle carte rimaste può avere sovrapposta una curva. Questo
capitolo dice quali distribuzioni il programma prova, come le stima, perché proprio quelle e che
cosa è rimasto fuori. Il codice è in `core/adattamento.py`.

## Che cosa si approssima

Le **sole partite perse**. La vittoria (0 carte) è un picco a parte, non la coda di una curva, e
viene esclusa. La curva disegnata è *n* · *passo* · *f*(*x*): *n* partite perse, per la distanza
fra due risultati possibili, per la densità. Il passo è di solito 1; vale 2 nei giochi che lasciano
solo numeri pari di carte (Coppie, Fourteens, Orologio). Il programma lo ricava dai dati, come
massimo comun divisore delle distanze fra i risultati usciti.

## Le cinque candidate

| Distribuzione | Parametri | Come si stimano | Forma |
|---|---|---|---|
| Normale | μ, σ | media e deviazione dei dati | campana simmetrica |
| Log-normale | μ, σ | media e deviazione di ln *x* | coda a destra |
| Gamma | *k*, θ | stima di Minka, poi Newton | coda a destra |
| Weibull | *k*, λ | bisezione sull'equazione di *k* | coda a destra, simmetrica o a sinistra |
| Uniforme | *a*, *b* | minimo e massimo, ± mezzo passo | piatta |

Tutte le stime sono di **massima verosimiglianza**: si scelgono i parametri che rendono più
probabili i dati osservati. Log-normale, Gamma e Weibull si provano solo se i valori sono tutti
positivi. Servono almeno 8 partite perse e 4 risultati diversi fra loro: con due parametri, tre soli punti
non bastano a distinguere una forma dall'altra. Quando la curva non si disegna, sotto il grafico è
scritto il motivo.

## Come si sceglie

```{graphviz}
digraph g {
  node [shape=box, fontname="sans-serif", fontsize=10];
  edge [fontname="sans-serif", fontsize=9];
  a [label="istogramma dei risultati"];
  b [label="togli la vittoria"];
  c [shape=diamond, label="almeno 8 partite\ne 4 valori?"];
  n [shape=oval, label="nessuna curva:\nsi scrive il motivo"];
  d [label="stima le candidate\n(massima verosimiglianza)"];
  e [label="AIC = 2·parametri − 2·log-verosimiglianza"];
  f [label="vince l'AIC minore"];
  g [label="R² tra barre e curva\ne ΔAIC delle altre"];
  a -> b -> c; c -> n [label="no"]; c -> d [label="sì"]; d -> e -> f -> g;
}
```

* **AIC** misura la bontà dell'adattamento penalizzando i parametri. Qui tutte ne hanno due,
  quindi l'ordine è quello della verosimiglianza.
* **ΔAIC** è il distacco dalla migliore: sotto 2 le curve sono praticamente equivalenti, sopra 10
  la seconda è nettamente peggiore.
* **R²** dice quanta parte delle differenze tra le barre è spiegata dalla curva. Non entra nella
  scelta. Per l'uniforme non viene mostrato (vale 0 per costruzione).

```{literalinclude} ../../../core/adattamento.py
:language: python
:pyobject: adatta
```

## Due curve: pari e dispari

In alcuni giochi il risultato è la **mescolanza di due popolazioni di partite**, una con resto pari
e una con resto dispari, e una sola curva passa in mezzo a un istogramma «a pettine».

L'esempio è D_Otto. Il mazzo ha un numero pari di carte, le coppie ne tolgono 2 e il terzetto
J-Q-K dello stesso seme ne toglie 3: il resto è dispari solo se è uscito un numero dispari di
terzetti (1 o 3). Su 10 000 partite con 40 carte le perse sono 7984 con resto pari e 1187 con resto
dispari; R² vale 0,30 con una curva sola, 0,95 e 0,94 con una curva per gruppo.

Il programma disegna due curve (quella dei dispari tratteggiata) solo se:

* ciascun gruppo ha almeno 30 partite perse e 4 risultati diversi;
* le due curve insieme raggiungono un R² di almeno 0,7;
* e superano di almeno 0,15 quello della curva sola.

Le soglie sono scelte pratiche, non un test statistico. Ogni curva è adattata al suo gruppo con il
metodo descritto sopra (passo 2) e può essere di una distribuzione diversa dall'altra.

```{literalinclude} ../../../core/adattamento.py
:language: python
:pyobject: adatta_curve
```

## Perché queste

**Motivi scritti nel codice:**

* hanno tutte due parametri, così si confrontano alla pari;
* bastano la libreria standard, senza `scipy`;
* l'Uniforme c'è per i giochi con risultati quasi equiprobabili, come D_Edvige;
* la vittoria è esclusa perché è un picco a sé.

**Motivi ricostruiti** (non sono scritti da nessuna parte nel progetto):

* la Weibull è la più flessibile: una sola formula copre code a destra e a sinistra;
* Normale, Log-normale e Gamma sono le curve più note: utili a chi studia;
* quattro su cinque sono continue e si disegnano come una linea regolare.

## Quali altre, e perché no

Controllo del 30/12/2026: 1000 mazzi per gioco (semi 0–999), motore GIO con profondità 1, tallone
coperto. Sono stati adattati alle partite perse anche alcuni modelli che il programma **non** usa.
La tabella riporta il **ΔAIC** rispetto al migliore di tutti (0 = migliore).

| Gioco | Weibull | Gamma | Normale | Log-norm. | Uniforme | Beta-binom. | Binom. neg. | Poisson | Binomiale | Geometr. | Esponenz. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Golf | **0** | 33 | 100 | 160 | 827 | **0** | 10 | 600 | 961 | 481 | 589 |
| Aces up | **0** | 60 | 51 | 218 | 734 | 4 | 23 | 712 | 1260 | 655 | 739 |
| Piramide | **0** | 115 | 9 | 292 | 318 | 24 | 63 | 607 | 1084 | 764 | 839 |
| Coppie | 2 | 1 | 143 | 69 | 719 | **0** | **0** | 438 | 792 | 405 | 529 |
| Klondike | 40 | 246 | 164 | 296 | 804 | **0** | 232 | 230 | 1171 | 2303 | 2318 |
| Canfield | 44 | 556 | 300 | 727 | 1634 | **0** | 428 | 426 | 1687 | 3543 | 3566 |
| Yukon | 369 | 969 | 776 | 1078 | 1484 | **0** | 940 | 938 | 2125 | 3454 | 3469 |
| Fourteens | 78 | 25 | 96 | **0** | 222 | 77 | 38 | 123 | 299 | 221 | 231 |
| Edvige | 237 | 280 | 294 | 348 | **0** | 256 | 268 | 358 | 455 | 711 | 838 |
| Orologio | 1785 | 1605 | 1777 | 1526 | 2326 | **0** | 1939 | 1937 | 1926 | 2145 | 2365 |

Le curve continue sono valutate sui valori interi, come fa il programma: il confronto con le
distribuzioni discrete è quindi una buona approssimazione, non un test rigoroso.

| Esclusa | Perché starne fuori, o no |
|---|---|
| Poisson, Binomiale | Un solo parametro legato alla media: la dispersione dei solitari è molto diversa. Da escludere. |
| Geometrica, Esponenziale | Sempre decrescenti, mentre i risultati hanno quasi sempre una gobba. L'Esponenziale è inoltre un caso di Weibull e Gamma. Da escludere. |
| Binomiale negativa | Va bene dove vanno bene Weibull o Gamma, e poco altrove. Aggiunge poco. |
| **Beta-binomiale** | **Candidata seria.** Discreta, limitata tra 0 e il numero di carte, due parametri: la migliore in 6 giochi su 10, e molto migliore in Klondike, Canfield e Yukon, dove i risultati si ammassano verso il numero massimo di carte. |

Che cosa serve per aggiungerla: il **massimo** della scala. Nei giochi che contano le carte
rimaste è il numero di carte del mazzo, sempre noto al programma; basta passarlo ad `adatta`, che
oggi riceve solo l'istogramma e il valore di vittoria. Nei giochi a punti (per esempio Poker
Squares o Cribbage) il risultato non è un numero di carte e il massimo va ricavato dalle regole
del punteggio.

Non provate: Beta continua, logistica, Gumbel, miscele di due curve (per i giochi con due gobbe),
stima «a nocciolo» (*kernel*). Le ultime due descrivono bene le forme irregolari ma hanno più
parametri o nessuna formula semplice.

## Limiti di oggi

* **Pochi valori.** Sotto i 4 risultati diversi non si disegna nessuna curva. È il caso di
  Orologio, dove le partite perse finiscono solo con 2, 4 o 6 carte.
* **Passo ricavato dai dati.** Con poche partite i risultati usciti potrebbero essere tutti pari
  per caso, e la curva risulterebbe troppo alta.
* **Valori mai usciti.** R² considera solo i valori presenti: una curva che assegna probabilità a un
  valore mai uscito non viene penalizzata da R².
* **Estremi.** Le curve continue non sanno che non possono restare più carte di quelle del mazzo.

## Per studiare ancora

1. In un gioco a risultati pari, disegnare la curva senza il passo: di quanto resta sotto le barre?
2. Aggiungere la beta-binomiale a `adatta` passando il numero di carte del mazzo.
3. Ripetere il controllo con un motore più forte: la distribuzione migliore resta la stessa?
