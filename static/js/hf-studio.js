/* HayaStudio : evite le double envoi des formulaires qui declenchent un traitement.
 *   <form data-studio-submit="Envoi…"> : a l'envoi, le bouton est desactive et son libelle devient « Envoi… ».
 * Pas de script inline (CSP). Le bouton est restaure si la page revient du cache (bouton « retour »). */
(function () {
  "use strict";
  function restore(btn) {
    btn.disabled = false;
    if (btn.dataset.studioLabel) btn.textContent = btn.dataset.studioLabel;
  }
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form || !form.hasAttribute || !form.hasAttribute("data-studio-submit")) return;
    var btn = e.submitter || form.querySelector('button[type="submit"]');
    if (!btn) return;
    if (btn.disabled) { e.preventDefault(); return; }
    // On desactive apres l'envoi (un bouton desactive pendant l'evenement ne gene pas la soumission).
    setTimeout(function () {
      btn.dataset.studioLabel = btn.textContent;
      btn.textContent = form.getAttribute("data-studio-submit") || "Envoi…";
      btn.disabled = true;
      btn.setAttribute("aria-busy", "true");
    }, 0);
  });
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[data-studio-submit] button[type=submit]").forEach(restore);
  });
})();
