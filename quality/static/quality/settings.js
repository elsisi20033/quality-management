// The settings pages: the search box of «الإعدادات», the colours under the limits, and opening the closed parts around a setting the address points to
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
  // ---------- the colours under the limits (settings/_scale.html): what is green, yellow and red as you type ----------
  document.querySelectorAll('.set-scale').forEach(scale=>{
    const good=document.getElementById(scale.dataset.good), mid=document.getElementById(scale.dataset.mid);
    const less='less' in scale.dataset;   // the less the better (what is rejected from a supplier)
    const parts=[...scale.querySelectorAll('i')], words=[...scale.querySelectorAll('span')];
    const draw=()=>{
      const g=Number(good.value), m=Number(mid.value);
      const right=good.value!=='' && mid.value!=='' && g>=0 && m>=0 && g<=100 && m<=100 && (less ? g<m : m<g);
      scale.hidden=!right;
      if(!right) return;
      const n=v=>`\u2068${v}%\u2069`;   // a number inside Arabic text
      // from 0% to 100%: [colour, how wide, what it says]
      const rows=less
        ? [['good', g, `أخضر لحد ${n(g)}`], ['mid', m-g, `أصفر لحد ${n(m)}`], ['bad', 100-m, `أحمر أكتر من ${n(m)}`]]
        : [['bad', m, `أحمر أقل من ${n(m)}`], ['mid', g-m, `أصفر من ${n(m)}`], ['good', 100-g, `أخضر من ${n(g)}`]];
      rows.forEach(([colour, width, text], i)=>{
        parts[i].className=colour; parts[i].style.flexGrow=width;
        words[i].className='badge g-'+colour; words[i].textContent=text;
      });
    };
    good.addEventListener('input', draw); mid.addEventListener('input', draw);
    draw();
  });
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
