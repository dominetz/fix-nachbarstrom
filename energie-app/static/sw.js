/* FIX PV Energie-App – Service Worker
   App-Shell im Cache (für Start ohne Netz), API immer nur über das Netz (nie gecacht).
   Das Backend liefert diese Datei als /sw.js aus (Scope „/“).
   Bei Änderungen an den Shell-Dateien VERSION erhöhen. */

const VERSION = 'fixpv-shell-v5';
// Seiten der App; andere Seiten (z. B. /docs des Backends) bleiben unberührt
const SEITEN = new Set(['/', '/static/index.html']);
const SHELL = [
  '/static/index.html',
  '/static/app.css',
  '/static/app.js',
  // Module der WOW-Runde (app.js importiert sie; ohne sie startet die App offline nicht)
  '/static/js/format.js',
  '/static/js/sonne.js',
  '/static/js/szene.js',
  '/static/js/einblicke.js',
  '/static/js/rueckblick.js',
  '/static/css/szene.css',
  '/static/css/einblicke.css',
  '/static/css/rueckblick.css',
  '/static/logo.png',
  '/static/icons/logo-dunkel.png',
  '/static/icons/icon-192.png',
  '/static/icons/apple-touch-icon.png',
  '/static/icons/favicon-32.png',
  '/static/icons/favicon-64.png',
];

const OFFLINE_SEITE = `<!doctype html><html lang="de-AT"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Offline – FIX PV Energie</title>
<body style="font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;padding:24px;text-align:center">
<div><p style="font-size:20px;font-weight:700;margin:0 0 8px">Sie sind offline.</p>
<p style="margin:0">Bitte prüfen Sie Ihre Internetverbindung und versuchen Sie es erneut.</p></div></body></html>`;

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(VERSION)
      .then((cache) => cache.addAll(SHELL.map((url) => new Request(url, { cache: 'reload' }))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((namen) => Promise.all(namen.filter((n) => n.startsWith('fixpv-') && n !== VERSION).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const anfrage = event.request;
  if (anfrage.method !== 'GET') return;
  const url = new URL(anfrage.url);
  if (url.origin !== self.location.origin) return;
  // API: network-only. Kein respondWith → der Browser holt direkt aus dem Netz, nichts wird gespeichert.
  if (url.pathname.startsWith('/api/')) return;

  if (anfrage.mode === 'navigate') {
    if (SEITEN.has(url.pathname)) event.respondWith(seiteHolen(anfrage));
    return;
  }
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(netzZuerst(anfrage));
  }
});

/** Seiten: erst Netz, ohne Netz (oder bei Serverfehler, z. B. während eines Neustarts) die gespeicherte App-Shell. */
async function seiteHolen(anfrage) {
  const cache = await caches.open(VERSION);
  try {
    const antwort = await fetch(anfrage);
    if (antwort.ok && (antwort.headers.get('content-type') || '').includes('text/html')) {
      cache.put('/static/index.html', antwort.clone());
    }
    if (antwort.status >= 500) {
      const gespeichert = await cache.match('/static/index.html');
      if (gespeichert) return gespeichert;
    }
    return antwort;
  } catch {
    const gespeichert = await cache.match('/static/index.html');
    return gespeichert || new Response(OFFLINE_SEITE, { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
  }
}

/** Shell-Dateien: erst Netz (immer aktuell), ohne Netz aus dem Cache.
    no-cache: beim Server nachfragen (304, wenn unverändert), damit index.html und app.js nach einem Update
    zusammenpassen, auch wenn /static/ ohne Cache-Control ausgeliefert wird. */
async function netzZuerst(anfrage) {
  const cache = await caches.open(VERSION);
  try {
    const antwort = await fetch(anfrage, { cache: 'no-cache' });
    if (antwort.ok && antwort.type === 'basic') cache.put(anfrage, antwort.clone());
    return antwort;
  } catch (fehler) {
    const gespeichert = await cache.match(anfrage, { ignoreSearch: true });
    if (gespeichert) return gespeichert;
    throw fehler;
  }
}
