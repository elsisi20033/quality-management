// The menu under the person's name: opening it is the browser's own <details>; this file closes it by a tap outside,
// the × button, Escape, or choosing a page.
(function(){
  const menu=document.getElementById('accountMenu');
  if(!menu) return;
  const close=()=>{ menu.open=false; };

  document.addEventListener('click', e=>{
    if(!menu.open) return;
    // a tap on the name opens and closes by itself; on a phone the dark shade counts as the name
    if(!menu.contains(e.target) || e.target.closest('.me-menu a,[data-menu-close]')) close();
  });
  document.addEventListener('keydown', e=>{
    if(e.key!=='Escape' || !menu.open) return;
    close();
    menu.querySelector('summary').focus();
  });
  // the phone's «back» can show the page as it was left, with the menu open
  addEventListener('pageshow', e=>{ if(e.persisted) close(); });
})();
