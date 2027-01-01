"use strict";
// Il tema scelto nella pagina, messo prima che si disegni: senza scelta valgono i colori di
// tema.css, quelli dell'applicazione. Nella memoria del browser: {tema, colori, tutti}, dove
// `colori` sono quelli cambiati a mano e `tutti` il risultato, pronto da usare.

const luminanza = colore => {                      // come ui/palette.py
  const canale = i => {
    const v = parseInt(colore.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * canale(1) + 0.7152 * canale(3) + 0.0722 * canale(5);
};

function mettiColori(tutti) {
  const s = document.documentElement.style;
  s.cssText = "";
  if (!tutti) return;
  for (const [k, v] of Object.entries(tutti)) s.setProperty("--" + k.toLowerCase().replaceAll("_", "-"), v);
  const chiaro = luminanza(tutti.BG) > 0.4;
  s.colorScheme = chiaro ? "light" : "dark";
  s.setProperty("--quota-tinta", chiaro ? "62%" : "100%");
}

function leggiTema() {
  try {
    const t = JSON.parse(localStorage.getItem("tema"));
    return t?.tema && Object.values({ ...t.colori, ...t.tutti }).every(v => /^#[0-9a-f]{6}$/i.test(v)) && t.tutti?.BG ? t : null;
  } catch { return null; }
}
mettiColori(leggiTema()?.tutti);
