// The main menu's «المزيد» on a phone: a tap opens the box with the rest of the links; a tap outside, Escape or
// choosing a link closes it.
(function(){
  const more=document.getElementById('navMore'), rest=document.getElementById('navRest');
  if(!more || !rest) return;
  function show(open){
    rest.classList.toggle('open', open);
    more.setAttribute('aria-expanded', open?'true':'false');
  }
  document.addEventListener('click', e=>{
    if(e.target.closest('#navMore')) show(!rest.classList.contains('open'));
    else if(!rest.contains(e.target) || e.target.closest('a')) show(false);
  });
  document.addEventListener('keydown', e=>{
    if(e.key!=='Escape' || !rest.classList.contains('open')) return;
    show(false);
    more.focus();
  });
  // the phone's «back» can show the page as it was left, with the box open
  addEventListener('pageshow', e=>{ if(e.persisted) show(false); });
})();
