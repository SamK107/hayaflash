/* HayaFlash — F-184 : mise a jour de la page a l'ouverture et a la fermeture d'une vente.
 *
 * La page porte <div data-hf-autorefresh data-signature="..." data-times="ms,ms">. A la
 * prochaine echeance (ou au retour sur l'onglet si elle est passee), on relit la page en
 * arriere-plan et on ne recharge que si la signature a change. Horloge du telephone en
 * avance ou reseau instable : reessais espaces (3 s, 6 s, 12 s... 30 s), 20 au plus.
 */
(function () {
  var el = document.querySelector('[data-hf-autorefresh]');
  if (!el) return;
  var signature = el.getAttribute('data-signature');
  var times = (el.getAttribute('data-times') || '').split(',').map(Number).filter(Boolean);
  if (!times.length) return;
  var due = Math.min.apply(null, times) + 2000;
  var timer = null;
  var busy = false;
  var tries = 0;

  function schedule(ms) {
    clearTimeout(timer);
    // Plafond d'une heure : un delai trop grand deborderait setTimeout.
    timer = setTimeout(check, Math.min(ms, 3600000));
  }

  async function check() {
    if (Date.now() < due) { schedule(due - Date.now()); return; }
    if (document.hidden || busy) return;
    busy = true;
    try {
      var res = await fetch(location.href, { cache: 'no-store', credentials: 'same-origin' });
      var doc = new DOMParser().parseFromString(await res.text(), 'text/html');
      var other = doc.querySelector('[data-hf-autorefresh]');
      var next = other ? other.getAttribute('data-signature') : 'none';
      if (res.ok && next !== signature) {
        // Une seule fois par changement : pas de boucle si une copie en cache revient.
        var key = 'hf-refresh:' + location.pathname + ':' + signature + '>' + next;
        if (!sessionStorage.getItem(key)) {
          sessionStorage.setItem(key, '1');
          location.reload();
          return;
        }
      }
    } catch (e) { /* reseau instable : on reessaie */ }
    busy = false;
    tries += 1;
    if (tries < 20) schedule(Math.min(3000 * Math.pow(2, tries - 1), 30000));
  }

  document.addEventListener('visibilitychange', function () {
    if (!document.hidden) { tries = 0; check(); }
  });
  check();
})();
