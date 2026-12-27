/* HayaFlash — création d'une vente sans rien rédiger (create_assisted.html).
 * Données serveur : <script type="application/json" id="hf-assist-data">.
 * Sans JavaScript, le formulaire reste envoyable (boutons radio natifs). */
function assistedSale() {
  var el = document.getElementById('hf-assist-data');
  var data = el ? JSON.parse(el.textContent) : {};
  var byCategory = data.byCategory || {};
  // Titres d'un type de produits (vide = celui de la boutique) pour un choix « Quand ? ».
  function listFor(category, when) {
    var slots = byCategory[category || data.shopCategory] || byCategory.autre || { autre: [] };
    return slots[when] || slots.autre;
  }

  return {
    when: data.when || '',
    title: data.title || '',
    typed: !!data.typed,
    picked: !!data.picked,  // accroche choisie avec les fleches (lot F)
    category: data.category || '',
    choice: Math.max(listFor(data.category, data.when).indexOf(data.title), 0),
    durationPreset: data.durationPreset || '60',
    init() {
      var self = this;
      // Changer de créneau ou de type ne remplace le titre que s'il n'a pas été saisi.
      function refresh() {
        if (self.typed) return;
        var list = listFor(self.category, self.when);
        if (!data.headlines) self.title = list[self.choice];
        // Accroches : celle choisie avec les fleches reste tant qu'elle est vraie.
        else if (!self.picked || list.indexOf(self.title) < 0) self.title = list[0];
      }
      this.$watch('when', refresh);
      this.$watch('category', refresh);
    },
    get others() {
      var title = this.title;
      return listFor(this.category, this.when).filter(function (t) { return t !== title; }).slice(0, 2);
    },
    step(direction) {
      var list = listFor(this.category, this.when);
      var at = list.indexOf(this.title);
      if (at < 0) at = direction > 0 ? -1 : 0;
      this.title = list[(at + direction + list.length) % list.length];
      this.typed = false;
      this.picked = true;
    },
    pick(index) {
      var idea = this.others[index];
      this.choice = listFor(this.category, this.when).indexOf(idea);
      this.title = idea;
      this.typed = false;
      if (this.$refs.ideas) this.$refs.ideas.open = false;
    }
  };
}
