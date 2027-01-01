// I database del visitatore, conservati in IndexedDB: «partite.db», il file dell'applicazione, e
// «solitari», {segno, pacco}: la sua copia del Database Solitari se l'ha cambiata.
// Lo usano la pagina e i due Python, quindi chi lo cambia lo tiene per sé finché non ha finito.

function apri() {
  return new Promise((si, no) => {
    const r = indexedDB.open("solitari", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("file");
    r.onsuccess = () => si(r.result);
    r.onerror = () => no(r.error);
  });
}

async function fai(modo, azione) {
  const db = await apri();
  try {
    return await new Promise((si, no) => {
      const t = db.transaction("file", modo), r = azione(t.objectStore("file"));
      t.oncomplete = () => si(r.result);
      t.onerror = t.onabort = () => no(t.error);
    });
  } finally { db.close(); }
}

export const leggi = async (nome = "partite.db") => (await fai("readonly", s => s.get(nome))) ?? null;
export const scrivi = (dati, nome = "partite.db") => fai("readwrite", s => s.put(dati, nome));
export const togli = nome => fai("readwrite", s => s.delete(nome));
export const riservato = (azione, nome = "partite") => navigator.locks.request("solitari-" + nome, azione);
