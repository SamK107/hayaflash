/* HayaFlash — création d'une vente sans rien rédiger (create_assisted.html).
 * Données serveur : <script type="application/json" id="hf-assist-data">.
 * Sans JavaScript, le formulaire reste envoyable (boutons radio natifs). */
function assistedSale() {
  var el = document.getElementById('hf-assist-data');
  var data = el ? JSON.parse(el.textContent) : {};
  var proposals = data.proposals || { autre: [] };
  function listFor(when) { return proposals[when] || proposals.autre; }

  return {
    when: data.when || '',
    title: data.title || '',
    typed: !!data.typed,
    choice: Math.max(listFor(data.when).indexOf(data.title), 0),
    durationPreset: data.durationPreset || '60',
    init() {
      var self = this;
      // Changer de créneau ne remplace le titre que s'il n'a pas été saisi.
      this.$watch('when', function (when) {
        if (!self.typed) self.title = listFor(when)[self.choice];
      });
    },
    get others() {
      var title = this.title;
      return listFor(this.when).filter(function (t) { return t !== title; }).slice(0, 2);
    },
    pick(index) {
      var idea = this.others[index];
      this.choice = listFor(this.when).indexOf(idea);
      this.title = idea;
      this.typed = false;
    }
  };
}
