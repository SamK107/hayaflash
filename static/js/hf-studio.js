/* HayaStudio : agrandissement des photos au toucher, et pas de double envoi des formulaires de traitement.
 *   <form data-studio-submit="Envoi…"> : a l'envoi, le bouton est desactive, affiche un spinner et « Envoi… ».
 *   Choisir une couleur passe la liste « Fond » sur « Couleur ».
 * Pas de script inline (CSP). Le bouton est restaure si la page revient du cache (bouton « retour »). */
(function () {
  "use strict";
  var SVG = "http://www.w3.org/2000/svg";
  function spinner() {
    var svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("class", "animate-spin h-5 w-5 mr-2 inline-block align-middle");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("data-studio-button-spinner", "");
    [["circle", { "class": "opacity-25", cx: "12", cy: "12", r: "10", stroke: "currentColor", "stroke-width": "4" }],
     ["path", { "class": "opacity-75", fill: "currentColor", d: "M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" }]
    ].forEach(function (part) {
      var node = document.createElementNS(SVG, part[0]);
      Object.keys(part[1]).forEach(function (name) { node.setAttribute(name, part[1][name]); });
      svg.appendChild(node);
    });
    return svg;
  }
  function restore(btn) {
    btn.disabled = false;
    btn.removeAttribute("aria-busy");
    if (btn.dataset.studioLabel) btn.textContent = btn.dataset.studioLabel;
  }
  // Formulaire refuse : on amene la vendeuse au recapitulatif des erreurs (sur mobile la page revient en haut
  // et l'erreur est parfois plus bas).
  var summary = document.querySelector("[data-studio-errors]");
  if (summary) {
    summary.scrollIntoView({ block: "center" });  // « start » le cacherait sous la barre du haut
    summary.focus({ preventScroll: true });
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
      btn.insertBefore(spinner(), btn.firstChild);
      btn.disabled = true;
      btn.setAttribute("aria-busy", "true");
    }, 0);
  });
  // Choisir une couleur n'a d'effet qu'avec « Fond : Couleur » : on le selectionne.
  document.addEventListener("input", function (e) {
    var input = e.target;
    if (!input || input.type !== "color" || input.name !== "color" || !input.form) return;
    var background = input.form.elements.namedItem("background");
    if (background) background.value = "color";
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
  // « Partager avec le lien » : image + texte dans la feuille de partage du telephone. Le bouton reste cache
  // si le navigateur ne sait pas partager un fichier (page en http) ; le lien WhatsApp reste disponible.
  var share = document.querySelector("[data-studio-share]");
  if (share && navigator.canShare && window.File) {
    // Image chargee d'avance : le partage doit partir dans le meme geste que le toucher.
    fetch(share.getAttribute("data-share-file"), { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.blob() : null; })
      .then(function (blob) {
        if (!blob) return;
        var data = { files: [new File([blob], "affiche.jpg", { type: "image/jpeg" })],
                     text: share.getAttribute("data-share-text") };
        if (!navigator.canShare(data)) return;
        share.hidden = false;
        share.addEventListener("click", function () { navigator.share(data).catch(function () {}); });
      })
      .catch(function () {});
  }
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[data-studio-submit] button[type=submit]").forEach(restore);
  });
})();
