/* HayaStudio : agrandissement des photos au toucher, et pas de double envoi des formulaires de traitement.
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
  // Un toucher sur <button data-studio-zoom> ouvre sa photo en plein ecran (visionneuse de hf-base.js).
  document.addEventListener("click", function (e) {
    var trigger = e.target.closest && e.target.closest("[data-studio-zoom]");
    var img = trigger && trigger.querySelector("img");
    if (img && window.hfZoom) window.hfZoom(img);
  });
  // Pas de rafraichissement du lot tant qu'une liste « produit » est ouverte (il la refermerait).
  // La valeur deja choisie est gardee par hx-preserve.
  document.addEventListener("htmx:beforeRequest", function (e) {
    var target = e.detail && e.detail.elt;
    var active = document.activeElement;
    if (target && target.id === "batch-list" && active && active.tagName === "SELECT" && target.contains(active)) {
      e.preventDefault();
    }
  });
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[data-studio-submit] button[type=submit]").forEach(restore);
  });
})();
