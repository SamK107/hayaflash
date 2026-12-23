/* HayaStudio : import fiable (SPEC_09 §14). Chaque photo est reduite puis envoyee seule, avec progression et reprise.
 * Sans ce script, le formulaire classique reste utilisable. Pas de script inline (CSP). */
(function () {
  "use strict";
  var form = document.querySelector("form[data-studio-upload]");
  if (!form || !window.fetch || !window.FormData || !window.Promise) return;

  var maxSide = parseInt(form.dataset.maxSide, 10) || 2000;
  var maxBytes = parseInt(form.dataset.maxBytes, 10) || 5 * 1024 * 1024;
  var maxBatch = parseInt(form.dataset.maxBatch, 10) || 50;
  var remaining = form.dataset.remaining === "" ? null : parseInt(form.dataset.remaining, 10);
  var input = form.querySelector('input[type="file"]');
  var button = form.querySelector('button[type="submit"]');
  function part(name) { return form.querySelector("[data-studio-upload-" + name + "]"); }
  var notice = part("notice"), box = part("progress"), status = part("status"), errors = part("errors");
  var retry = part("retry"), next = part("next"), bar = box.querySelector("progress");

  var items = [], batch = "", sending = false;

  function uuid() {
    var b = window.crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    var h = Array.prototype.map.call(b, function (x) { return (x + 256).toString(16).slice(1); }).join("");
    return h.slice(0, 8) + "-" + h.slice(8, 12) + "-" + h.slice(12, 16) + "-" + h.slice(16, 20) + "-" + h.slice(20);
  }

  function say(message) {
    notice.textContent = message;
    notice.hidden = !message;
  }

  // Image decodee avec l'orientation EXIF appliquee.
  function decode(file) {
    function viaElement() {
      return new Promise(function (resolve, reject) {
        var url = URL.createObjectURL(file), img = new Image();
        img.onload = function () { URL.revokeObjectURL(url); resolve(img); };
        img.onerror = function () { URL.revokeObjectURL(url); reject(new Error("illisible")); };
        img.src = url;
      });
    }
    if (!window.createImageBitmap) return viaElement();
    return window.createImageBitmap(file, { imageOrientation: "from-image" }).catch(viaElement);
  }

  // Photo trop grande ou trop lourde : 2 000 px, JPEG. Sinon (ou si illisible) : le fichier tel quel.
  function prepare(file) {
    return decode(file).then(function (img) {
      var w = img.width, h = img.height;
      if (Math.max(w, h) <= maxSide && file.size <= maxBytes) return file;
      var scale = Math.min(1, maxSide / Math.max(w, h));
      var canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(w * scale));
      canvas.height = Math.max(1, Math.round(h * scale));
      var ctx = canvas.getContext("2d");
      ctx.fillStyle = "#FFFFFF"; // le JPEG n'a pas de transparence
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      if (img.close) img.close();
      return new Promise(function (resolve) {
        canvas.toBlob(function (blob) { resolve(blob || file); }, "image/jpeg", 0.92);
      });
    }).catch(function () { return file; });
  }

  function fail(message, retryable, stop) {
    var error = new Error(message);
    error.retryable = retryable;
    error.stop = !!stop;
    return error;
  }

  function post(item, blob) {
    var data = new FormData();
    ["csrfmiddlewaretoken", "shop"].forEach(function (name) {
      var field = form.querySelector('input[name="' + name + '"]');
      if (field) data.append(name, field.value);
    });
    data.append("batch", batch);
    data.append("key", item.key);
    var name = item.file.name || "photo";
    if (blob !== item.file) name = name.replace(/\.[^.]*$/, "") + ".jpg";
    data.append("photos", blob, name);
    return fetch(form.action, {
      method: "POST", body: data, credentials: "same-origin", headers: { "X-Studio-Upload": "1" }
    }).catch(function () {
      throw fail("connexion coupée", true);
    }).then(function (res) {
      if (res.redirected || res.status === 403) throw fail("session expirée : recharge la page", false, true);
      if (res.status === 413) throw fail("fichier trop lourd", false);
      return res.json().catch(function () { return {}; }).then(function (body) {
        if (res.ok && body.asset) return body;
        if (res.status === 400) throw fail(body.error || "photo refusée", false);
        throw fail("le serveur n'a pas répondu", true);
      });
    });
  }

  function sendItem(item) {
    return prepare(item.file).then(function (blob) {
      return post(item, blob).catch(function (error) {
        if (!error.retryable) throw error;
        return new Promise(function (resolve) { setTimeout(resolve, 1500); }).then(function () { return post(item, blob); });
      });
    });
  }

  function refresh() {
    var sent = items.filter(function (i) { return i.done; }).length;
    bar.max = items.length;
    bar.value = sent;
    status.textContent = sent + " photo(s) sur " + items.length + " envoyée(s)";
  }

  function finish() {
    sending = false;
    button.disabled = false;
    var done = items.filter(function (i) { return i.done; });
    var failed = items.filter(function (i) { return !i.done; });
    var last = done.length ? done[done.length - 1].done : null;
    var target = last ? (items.length === 1 || !last.batch_url ? last.photo_url : last.batch_url) : "";
    if (!failed.length) { window.location.href = target; return; }
    errors.textContent = "";
    failed.forEach(function (item) {
      var line = document.createElement("li");
      line.textContent = (item.file.name || "photo") + " : " + item.error.message;
      errors.appendChild(line);
    });
    retry.hidden = !failed.some(function (i) { return i.error.retryable; });
    next.hidden = !target;
    if (target) next.href = target;
  }

  // Une photo a la fois : la memoire du telephone et la limite de requete restent basses.
  function run(queue) {
    sending = true;
    button.disabled = true;
    box.hidden = false;
    retry.hidden = next.hidden = true;
    errors.textContent = "";
    refresh();
    var stopped = null;
    queue.reduce(function (chain, item) {
      return chain.then(function () {
        if (stopped) { item.error = stopped; return; }
        return sendItem(item).then(function (body) { item.done = body; }, function (error) {
          item.error = error;
          if (error.stop) stopped = error;
        }).then(refresh);
      });
    }, Promise.resolve()).then(finish);
  }

  input.addEventListener("change", function () {
    var count = input.files.length;
    say(remaining !== null && count > remaining
      ? "Tu as choisi " + count + " photos, mais il te reste " + remaining + " traitement(s) aujourd'hui. Tu peux les importer et traiter le reste demain."
      : "");
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (sending) return;
    var files = Array.prototype.slice.call(input.files || []);
    if (!files.length) { say("Choisis au moins une photo."); return; }
    if (files.length > maxBatch) { say("Maximum " + maxBatch + " photos à la fois."); return; }
    batch = files.length > 1 ? uuid() : "";
    items = files.map(function (file) { return { file: file, key: uuid(), done: null, error: null }; });
    run(items);
  });

  retry.addEventListener("click", function () {
    if (!sending) run(items.filter(function (i) { return !i.done && i.error.retryable; }));
  });

  window.addEventListener("beforeunload", function (e) {
    if (sending) { e.preventDefault(); e.returnValue = ""; }
  });
})();
