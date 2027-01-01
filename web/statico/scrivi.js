"use strict";
// «Scrivi all'autore…»: il messaggio lo invia la persona, dalla sua posta o da GitHub. Voci,
// indirizzi e limiti arrivano da core/commenti.py; qui si compone allo stesso modo.

const finestraX = $("scrivi");
let giocoX = "";
let votoX = 0;                       // stelle scelte, 0 = nessuna
let perVotoX = false;
const datiPerX = {};                 // dati tecnici completi (false) e per il voto (true), con le correzioni

function parametriX() {
  return [...$("parametri").elements].filter(c => c.name && c.name !== "_seme" && !(c.disabled && c.type !== "checkbox"))
    .map(c => {
      const nome = (c.labels?.[0]?.textContent ?? c.name).trim();
      const valore = c.type === "checkbox" ? (c.checked ? tr("sì") : tr("no")) : c.tagName === "SELECT" ? c.selectedOptions[0]?.textContent : c.value;
      return valore ? `${nome}: ${valore}` : "";
    }).filter(Boolean).join("  ·  ");
}
// per il voto bastano versione e sistema
function datiX(perVoto) {
  const aperto = giocoAperto(), seme = $("log").textContent.match(new RegExp(tr("Seme dei mazzi") + ": (\\d+)"))?.[1];
  giocoX = aperto ? scheda.file : "";
  const righe = [[tr("Versione"), `${infoApp.versione}, ${infoApp.modalita}` + (window.senzaServer ? "" : ", " + tr("sito locale"))],
    [tr("Sistema"), navigator.userAgent], [tr("Pagina"), aperto ? "" : decodeURIComponent(location.hash.slice(1))],
    [tr("Gioco"), giocoX], [tr("Parametri"), aperto ? parametriX() : ""], [tr("Seme dei mazzi"), aperto ? seme : ""]];
  return (perVoto ? righe.slice(0, 2) : righe).filter(([, v]) => v).map(([n, v]) => `${n}: ${v}`).join("\n");
}
const apriScrivi = () => conMenu(() => {
  const s = datiMenu.scrivi;
  $("x-nota").textContent = s.nota;
  if (!$("x-tipo").options.length) $("x-tipo").append(...s.tipi.map(([v, t]) => new Option(t, v)));
  if (!$("x-stelle").children.length) for (let n = 1; n <= s.voto_massimo; n++) {
    const stella = el("button", { type: "button" });
    stella.setAttribute("aria-label", tr("{n} su {massimo}", { n, massimo: s.voto_massimo }));
    stella.onclick = () => votaX(n);
    $("x-stelle").append(stella);
  }
  datiPerX[false] = datiX(false); datiPerX[true] = datiX(true);
  perVotoX = false; $("x-dati").value = datiPerX[false];
  votaX(votoX);
  $("x-github").hidden = !s.github; $("x-esito").textContent = "";
  tipoCambiatoX();
  finestraX.showModal(); $("x-testo").focus();
});
function tipoCambiatoX() {
  const s = datiMenu.scrivi, perVoto = $("x-tipo").value === "voto";
  if (perVoto !== perVotoX) {
    datiPerX[perVotoX] = $("x-dati").value;
    $("x-dati").value = datiPerX[perVoto];
    perVotoX = perVoto;
  }
  $("x-voto").hidden = !perVoto;
  $("x-testo").placeholder = perVoto ? s.suggerimento_voto : s.suggerimento;
  cambiatoX();
}
function votaX(voto) {
  votoX = voto;
  [...$("x-stelle").children].forEach((b, i) => { b.textContent = i < voto ? "★" : "☆"; b.setAttribute("aria-pressed", i + 1 === voto); });
  $("x-voto-detto").textContent = voto ? tr("{n} su {massimo}", { n: voto, massimo: datiMenu.scrivi.voto_massimo }) : "";
  cambiatoX();
}
function cambiatoX() {
  const vuoto = perVotoX ? !votoX : !$("x-testo").value.trim();
  for (const id of ["x-email", "x-github", "x-copia"]) $(id).disabled = vuoto;
}
function messaggioX() {
  const s = datiMenu.scrivi, dati = $("x-con-dati").checked ? $("x-dati").value.trim() : "", testo = $("x-testo").value.trim();
  let parola = s.tipi.find(t => t[0] === $("x-tipo").value)[2], gioco = giocoX, corpo = testo;
  if (perVotoX) {
    const riga = tr("Voto: {n} su {massimo}", { n: votoX, massimo: s.voto_massimo }) + " " + "★".repeat(votoX) + "☆".repeat(s.voto_massimo - votoX);
    parola += ` ${votoX}/${s.voto_massimo}`; gioco = ""; corpo = testo ? `${riga}\n\n${testo}` : riga;
  }
  return [`[${parola}] ${gioco && dati ? gioco + " — " : ""}${s.nome} ${infoApp.versione}`,
    dati ? `${corpo}\n\n---\n${tr("Dati tecnici")}\n${dati}\n` : corpo + "\n"];
}
// l'indirizzo già compilato, o con l'invito a incollare se verrebbe troppo lungo
function indirizzoX(crea, testo, massimo) {
  const intero = crea(testo);
  return intero.length > massimo ? [crea(datiMenu.scrivi.da_incollare), true] : [intero, false];
}
async function copiaX(testo) {
  try { await navigator.clipboard.writeText(testo); return true; } catch { return false; }
}
const diX = testo => { $("x-esito").textContent = testo; };
// il fine riga di Windows è quello previsto, ma in Linux mutt lo mostra come una «M» in più
const A_CAPO = /Linux|X11/.test(navigator.userAgent) ? "\n" : "\r\n";
const NON_COPIA = tr("Il browser non mi lascia copiare: seleziona il testo e copialo a mano.");

$("x-testo").oninput = cambiatoX;
$("x-tipo").onchange = tipoCambiatoX;
$("x-con-dati").onchange = e => { $("x-dati").disabled = !e.target.checked; };
$("x-chiudi").onclick = () => finestraX.close();
$("x-email").onclick = async () => {
  const s = datiMenu.scrivi, [oggetto, testo] = messaggioX();
  const [indirizzo, lungo] = indirizzoX(t => `mailto:${s.email}?subject=${encodeURIComponent(oggetto)}&body=${encodeURIComponent(t.replace(/\n/g, A_CAPO))}`, testo, s.massimo_email);
  const copiato = lungo && await copiaX(testo);
  el("a", { href: indirizzo }).click();
  diX((lungo ? copiato ? tr("Il messaggio è lungo: l'ho copiato, incollalo nell'email.") + " " : NON_COPIA + " " : "")
    + tr("Se il programma di posta non si apre o non invia, premi «Copia il testo» e scrivi a {email}.", s));
};
$("x-github").onclick = () => {
  const s = datiMenu.scrivi, [oggetto, testo] = messaggioX();
  const [indirizzo, lungo] = indirizzoX(t => `${s.github}/new?title=${encodeURIComponent(oggetto)}&body=${encodeURIComponent(t)}`, testo, s.massimo_github);
  if (lungo) copiaX(testo).then(ok => diX(ok ? tr("Il messaggio è lungo: l'ho copiato, incollalo nella pagina.") : NON_COPIA));
  window.open(indirizzo, "_blank", "noopener");
};
$("x-copia").onclick = async () => {
  const [oggetto, testo] = messaggioX();
  diX(await copiaX(`${oggetto}\n\n${testo}`) ? tr("Copiato: la prima riga è l'oggetto. Incollalo in un'email a {email}.", datiMenu.scrivi) : NON_COPIA);
};
