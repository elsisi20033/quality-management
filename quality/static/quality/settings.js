// The settings pages: the search box of «الإعدادات», and opening the closed parts around a setting the address points to
// (…#id_capa_photo, from the search).
(function(){
  // ---------- the search box ----------
  const box=document.getElementById('setSearch'), found=document.getElementById('setFound'),
        none=document.getElementById('setNone'), all=document.getElementById('setAll');
  // the same word is written in several ways: أ / إ / آ / ا, ة / ه, ى / ي, with or without diacritics
  const plain=t=>t.toLowerCase().replace(/[\u064B-\u0652\u0640]/g,'').replace(/[أإآ]/g,'ا').replace(/ة/g,'ه').replace(/ى/g,'ي');
  if(box){
    const lines=[...found.querySelectorAll('.set-line')].map(a=>({a, words:plain(a.dataset.words)}));
    const search=()=>{
      const asked=plain(box.value).split(/\s+/).filter(Boolean);
      let n=0;
      lines.forEach(l=>{ const hit=asked.length>0 && asked.every(w=>l.words.includes(w)); l.a.hidden=!hit; if(hit) n++; });
      all.hidden=asked.length>0; found.hidden=n===0; none.hidden=!asked.length || n>0;
    };
    box.addEventListener('input', search);
    search();   // the phone keeps what was typed when coming back to the page
    addEventListener('pageshow', search);
  }
  // ---------- opening the parts around the setting in the address ----------
  function reveal(){
    const id=decodeURIComponent(location.hash.slice(1)), el=id && document.getElementById(id);
    if(!el) return;
    for(let d=el.closest('details'); d; d=d.parentElement.closest('details')) d.open=true;
    const row=el.closest('.set-row,.field') || el;
    row.classList.add('set-hit');
    row.scrollIntoView({block:'center'});
    setTimeout(()=>row.classList.remove('set-hit'), 2500);
  }
  addEventListener('hashchange', reveal);
  reveal();
})();
