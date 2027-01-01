"""
core/adattamento.py
===================

Adattamento di una distribuzione continua all'istogramma dei risultati
(scheda Frequenze di ``ui/output_panel.py``).

I dati sono un dizionario ``{valore: frequenza}``. Il valore di vittoria
(0 carte rimaste) è un picco a parte, non la coda di una curva: si esclude
dall'adattamento, che descrive quindi le sole partite perse. La curva da
sovrapporre all'istogramma è ``N · passo · f(x)``, con ``N`` = partite adattate,
``f`` la densità e ``passo`` la distanza fra due risultati possibili: di solito 1,
2 nei giochi che lasciano solo numeri pari di carte.

Distribuzioni candidate, stimate per massima verosimiglianza:

- Normale (μ, σ);
- Log-normale (μ, σ), solo con valori tutti positivi;
- Gamma (k, θ), solo con valori tutti positivi;
- Weibull (k, λ), solo con valori tutti positivi;
- Uniforme (a, b) tra il valore minimo e il massimo (± mezzo passo
  perché i dati sono interi): per i giochi i cui risultati sono quasi equiprobabili
  (es. D_Edvige).

Hanno tutte due parametri, quindi l'AIC le ordina come la verosimiglianza:
vince quella con AIC minore. Solo libreria standard.
"""

import math
from functools import partial
from statistics import NormalDist

from core.lingua import decimali, tr

# Servono almeno tante partite e tanti valori distinti per adattare una curva
MIN_PARTITE = 8
MIN_VALORI_DISTINTI = 4

# Curve separate per risultati pari e dispari: servono abbastanza partite in ciascun
# gruppo, e le due curve devono seguire le barre molto meglio di una sola
MIN_PARTITE_GRUPPO = 30
GUADAGNO_R2 = 0.15
MIN_R2_SEPARATE = 0.7

_LN_2PI = math.log(2 * math.pi)


# ---------------------------------------------------------------------------
# Funzioni speciali
# ---------------------------------------------------------------------------

def _digamma(x: float) -> float:
    """ψ(x) per x > 0: ricorrenza fino a x ≥ 6, poi sviluppo asintotico."""
    r = 0.0
    while x < 6:
        r -= 1 / x
        x += 1
    f = 1 / (x * x)
    return r + math.log(x) - 0.5 / x - f * (1 / 12 - f * (1 / 120 - f * (1 / 252 - f / 240)))


def _trigamma(x: float) -> float:
    """ψ'(x) per x > 0: ricorrenza fino a x ≥ 6, poi sviluppo asintotico."""
    r = 0.0
    while x < 6:
        r += 1 / (x * x)
        x += 1
    f = 1 / (x * x)
    return r + 1 / x + f / 2 + f / x * (1 / 6 - f * (1 / 30 - f / 42))


def _gamma_p(k: float, x: float) -> float:
    """Gamma incompleta regolarizzata P(k, x): serie (x < k+1) o frazione continua."""
    if x <= 0:
        return 0.0
    ln_pref = k * math.log(x) - x - math.lgamma(k)
    if x < k + 1:
        termine = somma = 1 / k
        a = k
        for _ in range(1000):
            a += 1
            termine *= x / a
            somma += termine
            if termine < somma * 1e-14:
                break
        return min(1.0, somma * math.exp(ln_pref))
    # frazione continua di Lentz per Q(k, x)
    b = x + 1 - k
    c = 1 / 1e-300
    d = 1 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - k)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-14:
            break
    return max(0.0, 1 - math.exp(ln_pref) * h)


# ---------------------------------------------------------------------------
# Distribuzioni: stima, log-densità, densità
# ---------------------------------------------------------------------------

class Adattamento:
    """
    Una distribuzione adattata ai dati.

    Attributi: ``nome``, ``parametri`` (dict nome → valore), ``n`` (partite
    adattate), ``loglik``, ``aic``, ``r2`` (quanto la curva ``n·f(x)`` spiega
    le altezze delle barre), ``escluso`` (valore escluso dall'adattamento,
    di solito la vittoria) e ``alternative`` (le altre candidate con il loro
    ΔAIC rispetto alla migliore).
    """

    def __init__(self, nome, parametri, logpdf):
        self.nome = nome
        self.parametri = parametri
        self._logpdf = logpdf
        self.n = 0
        self.passo = 1          # distanza fra due risultati possibili
        self.origine = 0        # un risultato possibile (il minimo adattato)
        self.gruppo = None      # 0 = solo risultati pari, 1 = solo dispari, None = tutti
        self.loglik = float("-inf")
        self.aic = float("inf")
        self.r2 = None
        self.escluso = None
        self.alternative = []

    def densita(self, x: float) -> float:
        """f(x); 0 fuori dal supporto."""
        try:
            return math.exp(self._logpdf(x))
        except (ValueError, OverflowError):
            return 0.0

    def frequenza_attesa(self, x: float) -> float:
        """Altezza della curva sull'istogramma: n · passo · f(x)."""
        return self.n * self.passo * self.densita(x)

    def attese(self, valore) -> float:
        """Partite attese con risultato ``valore``: 0 se non è un risultato possibile."""
        if (valore - self.origine) % self.passo:
            return 0.0
        return self.frequenza_attesa(valore)

    # --- grandezze descrittive (per la finestra di aiuto) ------------------

    def quantile(self, p: float) -> float:
        """Valore sotto cui cade la frazione ``p`` (0–1) delle partite adattate."""
        v = list(self.parametri.values())
        if self.nome == "Normale":
            return NormalDist(v[0], v[1]).inv_cdf(p)
        if self.nome == "Log-normale":
            return math.exp(NormalDist(v[0], v[1]).inv_cdf(p))
        if self.nome == "Weibull":
            k, lam = v
            return lam * (-math.log(1 - p)) ** (1 / k)
        if self.nome == "Uniforme":
            a, b = v
            return a + p * (b - a)
        # Gamma: bisezione sulla funzione di ripartizione
        k, theta = v
        lo, hi = 0.0, theta * (k + 20 * math.sqrt(k) + 20)
        for _ in range(100):
            mid = (lo + hi) / 2
            if _gamma_p(k, mid / theta) < p:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    def media(self) -> float:
        """Valore medio della distribuzione."""
        v = list(self.parametri.values())
        if self.nome == "Normale":
            return v[0]
        if self.nome == "Log-normale":
            return math.exp(v[0] + v[1] ** 2 / 2)
        if self.nome == "Gamma":
            return v[0] * v[1]
        if self.nome == "Weibull":
            return v[1] * math.gamma(1 + 1 / v[0])
        return (v[0] + v[1]) / 2   # Uniforme

    def moda(self):
        """Valore più probabile (picco della curva); ``None`` se non c'è."""
        v = list(self.parametri.values())
        if self.nome == "Normale":
            return v[0]
        if self.nome == "Log-normale":
            return math.exp(v[0] - v[1] ** 2)
        if self.nome == "Gamma":
            return max(0.0, (v[0] - 1) * v[1])
        if self.nome == "Weibull":
            k, lam = v
            return lam * ((k - 1) / k) ** (1 / k) if k > 1 else 0.0
        return None   # Uniforme: tutti i valori sono ugualmente probabili

    # --- testo dell'equazione ---------------------------------------------

    def equazione_html(self) -> str:
        """Formula generale della densità, in rich text Qt."""
        return _EQUAZIONI[self.nome]

    def equazione_numerica_html(self) -> str:
        """Equazione con i parametri stimati già sostituiti, in rich text Qt."""
        p = list(self.parametri.values())
        if self.nome == "Normale":
            mu, s = p
            return (f"f(x) = {_fmt4(1 / (s * math.sqrt(2 * math.pi)))} · "
                    f"exp(−(x − {_fmt4(mu)})² / {_fmt4(2 * s * s)})")
        if self.nome == "Log-normale":
            mu, s = p
            return (f"f(x) = ({_fmt4(1 / (s * math.sqrt(2 * math.pi)))} / x) · "
                    f"exp(−(ln x − {_fmt4(mu)})² / {_fmt4(2 * s * s)})")
        if self.nome == "Gamma":
            k, t = p
            c = math.exp(-math.lgamma(k) - k * math.log(t))
            return (f"f(x) = {_fmt4(c)} · x<sup>{_fmt4(k - 1)}</sup> · "
                    f"exp(−x / {_fmt4(t)})")
        if self.nome == "Uniforme":
            a, b = p
            return f"f(x) = {_fmt4(1 / (b - a))} per {_fmt4(a)} ≤ x ≤ {_fmt4(b)}"
        k, lam = p   # Weibull
        return (f"f(x) = {_fmt4(k / lam)} · (x / {_fmt4(lam)})<sup>{_fmt4(k - 1)}</sup> · "
                f"exp(−(x / {_fmt4(lam)})<sup>{_fmt4(k)}</sup>)")

    # --- equazioni in LaTeX (mathtext di matplotlib) ------------------------

    def equazione_latex(self) -> str:
        """Formula generale della densità in LaTeX, senza i delimitatori $."""
        return _EQUAZIONI_LATEX[self.nome]

    def parametri_latex(self) -> str:
        """Parametri stimati in LaTeX, es. «k = 11,3  λ = 46,9»."""
        return r"\quad ".join(f"{_SIMBOLI_LATEX[k]} = {_tex(v, 3)}"
                               for k, v in self.parametri.items())

    def equazione_numerica_latex(self) -> str:
        """Equazione coi parametri stimati sostituiti, in LaTeX (senza $)."""
        p = list(self.parametri.values())
        if self.nome == "Normale":
            mu, s = p
            return (rf"f(x) = {_tex(1 / (s * math.sqrt(2 * math.pi)))}\,"
                    rf"e^{{-\dfrac{{(x - {_tex(mu)})^2}}{{{_tex(2 * s * s)}}}}}")
        if self.nome == "Log-normale":
            mu, s = p
            return (rf"f(x) = \dfrac{{{_tex(1 / (s * math.sqrt(2 * math.pi)))}}}{{x}}\,"
                    rf"e^{{-\dfrac{{(\ln x - {_tex(mu)})^2}}{{{_tex(2 * s * s)}}}}}")
        if self.nome == "Gamma":
            k, t = p
            c = math.exp(-math.lgamma(k) - k * math.log(t))
            return (rf"f(x) = {_tex(c)}\,x^{{{_tex(k - 1)}}}\,"
                    rf"e^{{-x/{_tex(t)}}}")
        if self.nome == "Uniforme":
            a, b = p
            return (rf"f(x) = {_tex(1 / (b - a))}\quad "
                    rf"({_tex(a)} \leq x \leq {_tex(b)})")
        k, lam = p   # Weibull
        return (rf"f(x) = {_tex(k / lam)}\left(\dfrac{{x}}{{{_tex(lam)}}}\right)^{{{_tex(k - 1)}}}"
                rf"e^{{-\left(x/{_tex(lam)}\right)^{{{_tex(k)}}}}}")

    def parametri_testo(self) -> str:
        """Parametri stimati, es. «μ = 44,7  σ = 5,51»."""
        return "   ".join(f"{k} = {_fmt(v)}" for k, v in self.parametri.items())

    def __repr__(self):
        return f"Adattamento({self.nome}, {self.parametri}, aic={self.aic:.1f})"


def _fmt(v: float, cifre: int = 3) -> str:
    """Numero con ``cifre`` cifre significative e i decimali della lingua in uso."""
    return decimali(f"{v:.{cifre}g}")


def _fmt4(v: float) -> str:
    """Come _fmt con 4 cifre: per le equazioni coi numeri sostituiti."""
    return _fmt(v, 4)


_EQUAZIONI = {
    "Normale":
        "f(x) = 1/(σ√(2π)) · exp(−(x−μ)²/(2σ²))",
    "Log-normale":
        "f(x) = 1/(x·σ√(2π)) · exp(−(ln x−μ)²/(2σ²))",
    "Gamma":
        "f(x) = x<sup>k−1</sup> · exp(−x/θ) / (Γ(k)·θ<sup>k</sup>)",
    "Weibull":
        "f(x) = (k/λ) · (x/λ)<sup>k−1</sup> · exp(−(x/λ)<sup>k</sup>)",
    "Uniforme":
        "f(x) = 1/(b − a) per a ≤ x ≤ b",
}


# Le stesse formule in LaTeX (sottoinsieme mathtext di matplotlib)
_EQUAZIONI_LATEX = {
    "Normale":
        r"f(x) = \dfrac{1}{\sigma\sqrt{2\pi}}\,"
        r"e^{-\dfrac{(x-\mu)^2}{2\sigma^2}}",
    "Log-normale":
        r"f(x) = \dfrac{1}{x\,\sigma\sqrt{2\pi}}\,"
        r"e^{-\dfrac{(\ln x-\mu)^2}{2\sigma^2}}",
    "Gamma":
        r"f(x) = \dfrac{x^{k-1}\,e^{-x/\theta}}{\Gamma(k)\,\theta^{k}}",
    "Weibull":
        r"f(x) = \dfrac{k}{\lambda}\left(\dfrac{x}{\lambda}\right)^{k-1}"
        r"e^{-\left(x/\lambda\right)^{k}}",
    "Uniforme":
        r"f(x) = \dfrac{1}{b-a}\quad (a \leq x \leq b)",
}

_SIMBOLI_LATEX = {"μ": r"\mu", "σ": r"\sigma", "k": "k",
                  "θ": r"\theta", "λ": r"\lambda", "a": "a", "b": "b"}


def _tex(v: float, cifre: int = 4) -> str:
    """Numero per LaTeX: virgola decimale senza spazio ({,}), esponente 10^n."""
    t = f"{v:.{cifre}g}"
    if "e" in t:
        mant, esp = t.split("e")
        t = rf"{mant} \times 10^{{{int(esp)}}}"
    return decimali(t).replace(",", "{,}")


def _normale(xs, ws, n):
    mu = sum(w * x for x, w in zip(xs, ws)) / n
    var = sum(w * (x - mu) ** 2 for x, w in zip(xs, ws)) / n
    if var <= 0:
        return None
    s = math.sqrt(var)

    def logpdf(x):
        return -math.log(s) - 0.5 * _LN_2PI - (x - mu) ** 2 / (2 * var)
    return Adattamento("Normale", {"μ": mu, "σ": s}, logpdf)


def _lognormale(xs, ws, n):
    lx = [math.log(x) for x in xs]
    mu = sum(w * l for l, w in zip(lx, ws)) / n
    var = sum(w * (l - mu) ** 2 for l, w in zip(lx, ws)) / n
    if var <= 0:
        return None
    s = math.sqrt(var)

    def logpdf(x):
        if x <= 0:
            raise ValueError
        l = math.log(x)
        return -l - math.log(s) - 0.5 * _LN_2PI - (l - mu) ** 2 / (2 * var)
    return Adattamento("Log-normale", {"μ": mu, "σ": s}, logpdf)


def _gamma(xs, ws, n):
    media = sum(w * x for x, w in zip(xs, ws)) / n
    media_ln = sum(w * math.log(x) for x, w in zip(xs, ws)) / n
    s = math.log(media) - media_ln
    if s <= 0:
        return None
    # Stima iniziale di Minka, poi Newton su ln k − ψ(k) = s
    k = (3 - s + math.sqrt((s - 3) ** 2 + 24 * s)) / (12 * s)
    for _ in range(50):
        g = math.log(k) - _digamma(k) - s
        dg = 1 / k - _trigamma(k)
        nuovo = k - g / dg
        if nuovo <= 0:
            nuovo = k / 2
        if abs(nuovo - k) < 1e-10 * k:
            k = nuovo
            break
        k = nuovo
    theta = media / k
    lg = math.lgamma(k)

    def logpdf(x):
        if x <= 0:
            raise ValueError
        return (k - 1) * math.log(x) - x / theta - k * math.log(theta) - lg
    return Adattamento("Gamma", {"k": k, "θ": theta}, logpdf)


def _weibull(xs, ws, n):
    lx = [math.log(x) for x in xs]
    media_ln = sum(w * l for l, w in zip(lx, ws)) / n
    xmax = max(xs)

    def g(k):
        # Equazione di verosimiglianza per k (x scalati su xmax contro overflow)
        p = [w * (x / xmax) ** k for x, w in zip(xs, ws)]
        sp = sum(p)
        return sum(pi * l for pi, l in zip(p, lx)) / sp - 1 / k - media_ln

    # g è crescente in k: bisezione su un intervallo che cambia segno
    lo, hi = 0.05, 1.0
    while g(hi) < 0 and hi < 500:
        hi *= 2
    if g(lo) > 0 or g(hi) < 0:
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        if g(mid) < 0:
            lo = mid
        else:
            hi = mid
    k = (lo + hi) / 2
    lam = xmax * (sum(w * (x / xmax) ** k for x, w in zip(xs, ws)) / n) ** (1 / k)

    def logpdf(x):
        if x <= 0:
            raise ValueError
        return (math.log(k / lam) + (k - 1) * math.log(x / lam)
                - (x / lam) ** k)
    return Adattamento("Weibull", {"k": k, "λ": lam}, logpdf)


def _uniforme(xs, ws, n, passo=1):
    # Stima di massima verosimiglianza per dati interi: il supporto copre
    # le barre dal minimo al massimo, ciascuna larga `passo`.
    a, b = xs[0] - passo / 2, xs[-1] + passo / 2
    ln_dens = -math.log(b - a)

    def logpdf(x):
        if not a <= x <= b:
            raise ValueError
        return ln_dens
    return Adattamento("Uniforme", {"a": a, "b": b}, logpdf)


_CANDIDATE_POSITIVE = (_lognormale, _gamma, _weibull)


def _passo(xs) -> int:
    """Massimo comun divisore delle distanze fra i risultati (1 se non sono interi)."""
    if not all(x.is_integer() for x in xs):
        return 1
    return math.gcd(*(int(x - xs[0]) for x in xs)) or 1


# ---------------------------------------------------------------------------
# Scelta della distribuzione migliore
# ---------------------------------------------------------------------------

def _coppie(dist: dict, escludi) -> list:
    """(valore, frequenza) da adattare, in ordine di valore."""
    return sorted((float(x), int(w)) for x, w in dist.items()
                  if isinstance(x, (int, float)) and w > 0 and x != escludi)


def motivo_senza_curva(dist: dict, escludi=0) -> str:
    """Perché :func:`adatta` non dà una curva per ``dist``, da mostrare a chi guarda."""
    coppie = _coppie(dist, escludi)
    if not coppie:
        return tr("nessuna curva: non ci sono partite da adattare, oltre alle vinte.")
    if len(coppie) < MIN_VALORI_DISTINTI:
        return tr("nessuna curva: le partite da adattare hanno troppo pochi risultati diversi "
                  "({n}: {valori}), ne servono almeno {minimo}.", n=len(coppie),
                  valori=", ".join(f"{x:g}" for x, _ in coppie), minimo=MIN_VALORI_DISTINTI)
    n = sum(w for _, w in coppie)
    if n < MIN_PARTITE:
        return tr("nessuna curva: partite da adattare {n}, ne servono almeno {minimo}.",
                  n=n, minimo=MIN_PARTITE)
    return tr("nessuna curva: nessuna delle distribuzioni si può stimare su questi dati.")


def adatta(dist: dict, escludi=0):
    """
    Adatta le distribuzioni candidate all'istogramma ``dist``
    (``{valore: frequenza}``) e restituisce la migliore (AIC minore) come
    :class:`Adattamento`, oppure ``None`` se i dati sono troppo pochi.

    ``escludi``: valore da lasciare fuori (la vittoria, picco a sé); ``None``
    per adattare tutti i valori.
    """
    coppie = _coppie(dist, escludi)
    if len(coppie) < MIN_VALORI_DISTINTI:
        return None
    xs = [x for x, _ in coppie]
    ws = [w for _, w in coppie]
    n = sum(ws)
    if n < MIN_PARTITE:
        return None

    passo = _passo(xs)
    stimatori = [_normale, partial(_uniforme, passo=passo)]
    if xs[0] > 0:
        stimatori += list(_CANDIDATE_POSITIVE)

    risultati = []
    for stima in stimatori:
        try:
            a = stima(xs, ws, n)
            if a is None:
                continue
            a.loglik = sum(w * a._logpdf(x) for x, w in zip(xs, ws))
        except (ValueError, OverflowError, ZeroDivisionError):
            continue
        if not math.isfinite(a.loglik):
            continue
        a.n = n
        a.passo, a.origine = passo, int(xs[0]) if xs[0].is_integer() else xs[0]
        a.escluso = escludi if escludi in dist else None
        a.aic = 2 * len(a.parametri) - 2 * a.loglik
        risultati.append(a)
    if not risultati:
        return None

    risultati.sort(key=lambda a: a.aic)
    migliore = risultati[0]
    migliore.alternative = [(a.nome, a.aic - migliore.aic) for a in risultati[1:]]

    # R² tra altezze delle barre e curva sui valori adattati
    media_w = n / len(ws)
    ss_tot = sum((w - media_w) ** 2 for w in ws)
    ss_res = sum((w - migliore.frequenza_attesa(x)) ** 2 for x, w in zip(xs, ws))
    migliore.r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None
    return migliore


def adatta_curve(dist: dict, escludi=0) -> list:
    """
    Le curve da disegnare per l'istogramma ``dist``: nessuna, una sola, oppure due
    (risultati pari e dispari) quando una sola non segue le barre. Succede nei
    giochi in cui la parità dipende dalle regole: in D_Otto un resto è dispari solo
    se è uscito un numero dispari di terzetti J-Q-K.
    """
    singola = adatta(dist, escludi)
    if singola is None:
        return []
    coppie = _coppie(dist, escludi)
    if not all(x.is_integer() for x, _ in coppie):
        return [singola]
    gruppi = []
    for parita in (0, 1):
        parte = {int(x): w for x, w in coppie if int(x) % 2 == parita}
        if sum(parte.values()) < MIN_PARTITE_GRUPPO:
            return [singola]
        curva = adatta(parte, escludi=None)
        if curva is None:
            return [singola]
        curva.gruppo, curva.escluso = parita, singola.escluso
        gruppi.append(curva)
    # R² delle due curve insieme, sulle stesse barre della curva singola
    media = sum(w for _, w in coppie) / len(coppie)
    ss_tot = sum((w - media) ** 2 for _, w in coppie)
    if ss_tot <= 0:
        return [singola]
    r2 = 1 - sum((w - gruppi[int(x) % 2].attese(int(x))) ** 2 for x, w in coppie) / ss_tot
    if r2 >= MIN_R2_SEPARATE and r2 - (singola.r2 or 0) >= GUADAGNO_R2:
        return gruppi
    return [singola]
