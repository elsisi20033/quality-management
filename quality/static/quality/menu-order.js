// Putting the main menu in order («ترتيب القايمة», and its part of «الإعدادات العامة»): while the rows move
// (order-list.js) the menu itself changes too, and a line marks where «المزيد» starts on a phone.
(function(){
  const first=document.querySelector('[data-rt-order] input[name=menu_order]');
  if(!first) return;
  const list=first.closest('[data-rt-order]'), nav=document.querySelector('.topbar .nav');
  const rest=document.getElementById('navRest'), more=document.getElementById('navMore');
  const company=document.querySelector('select[name=menu_phone]');   // only on the settings page
  const phone=company || document.getElementById('menuPhone');

  // how many of `count` links stay out of «المزيد» (the same rule as main_menu.on_phone)
  function shownOf(count){
    const n=Number(phone.value);
    return !n || count<=n+1 ? count : n;
  }
  function markRows(){
    const rows=[...list.children], shown=shownOf(rows.length);
    rows.forEach((row,i)=>row.classList.toggle('in-more', i===shown));
  }
  function arrangeMenu(){
    // someone with an order of their own doesn't see the company's in their menu
    if(!nav || (company && rest.dataset.own)) return;
    const links=[...list.querySelectorAll('input[name=menu_order]')]
      .map(i=>nav.querySelector('a[data-key="'+i.value+'"]')).filter(Boolean);
    const shown=shownOf(links.length);
    links.forEach((a,i)=>{ if(i<shown) rest.before(a); else rest.append(a); });
    more.hidden=shown===links.length;
    more.classList.toggle('on', !!rest.querySelector('a.on'));
  }
  // each row gets its link's icon (menu/_icons.html), the same as in the menu
  list.querySelectorAll('input[name=menu_order]').forEach(i=>{
    i.closest('li').querySelector('.rt-name').insertAdjacentHTML('beforebegin',
      '<svg class="menu-order-icon" aria-hidden="true"><use href="#nav-'+i.value+'"/></svg>');
  });
  function update(){ markRows(); arrangeMenu(); }
  new MutationObserver(update).observe(list,{childList:true});
  if(company) company.addEventListener('change', update);
  update();
})();
