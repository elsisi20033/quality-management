/* «إيه اللي اتغيّر» at the top of a report (previous/_changes.html): a number opens the items behind it, and pressing it
   again closes them. One list is open at a time. */
(function () {
  const tiles = [...document.querySelectorAll('.chg-tile')];
  tiles.forEach((pressed) => pressed.addEventListener('click', () => {
    const open = pressed.getAttribute('aria-expanded') !== 'true';
    tiles.forEach((tile) => {
      const on = tile === pressed && open;
      tile.setAttribute('aria-expanded', String(on));
      document.getElementById(tile.getAttribute('aria-controls')).hidden = !on;
    });
  }));
})();
