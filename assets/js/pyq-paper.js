/* ============================================================================
 * pyq-paper.js | House of Aspirants - paper analysis pages (/pyq/<exam>[/...])
 * ----------------------------------------------------------------------------
 * Two small things a paper analysis may carry (see scripts/pyq_analysis.py):
 *   1. subject chips above the solved questions (.chip[data-f] -> .sq[data-s])
 *   2. a timed test: <script type="application/json" data-pyq-test> holds the
 *      tagged questions; the [data-tt-open] button of the same part opens it.
 * Pages without either do nothing here.
 * ========================================================================== */
(function () {
  "use strict";
  document.querySelectorAll(".pya .chip[data-f]").forEach(function (c) {
    c.addEventListener("click", function () {
      var g = c.dataset.g, f = c.dataset.f;
      document.querySelectorAll('.pya .chip[data-g="' + g + '"]').forEach(function (o) {
        o.classList.toggle("on", o === c);
        o.setAttribute("aria-pressed", String(o === c));
      });
      document.querySelectorAll('.pya .sq[data-g="' + g + '"]').forEach(function (q) {
        q.style.display = f === "all" || q.dataset.s === f ? "" : "none";
      });
    });
  });
  document.querySelectorAll("script[data-pyq-test]").forEach(function (s) {
    var CFG;
    try { CFG = JSON.parse(s.textContent); } catch (e) { return; }
    var scope = s.closest(".pya-part") || document.querySelector("main");
    var root = document.createElement("div");
    root.className = "pya tt";
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-label", CFG.titleEn);
    root.innerHTML = '<div class="ttw"><div class="ttb"></div></div>';
    document.body.appendChild(root);
    timedTest(CFG, root, scope.querySelectorAll("[data-tt-open]"));
  });

  function timedTest(CFG, root, openers) {
  function t(pa,en){return '<span class="pa" lang="pa">'+pa+'</span><span class="en">'+en+'</span>';}
  function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]});}
  var S={ans:{},left:0,timer:null,total:0,started:0,ded:0};
  function store(k,v){try{if(v===undefined)return JSON.parse(localStorage.getItem(k));localStorage.setItem(k,JSON.stringify(v));}catch(e){return null}}
  function open(){root.classList.add('on');document.body.style.overflow='hidden';setup();}
  function close(){root.classList.remove('on');document.body.style.overflow='';clearInterval(S.timer);}
  function setup(){
    var last=store('hoa-tt-'+CFG.id);
    var lh=last?'<p class="ttnote">'+t('ਪਿਛਲੀ ਕੋਸ਼ਿਸ਼','Last attempt')+': <b>'+last.score+' / '+CFG.n+'</b> · '+last.date+'</p>':'';
    root.querySelector('.ttb').innerHTML=
    '<h2>'+t(CFG.titlePa,CFG.titleEn)+'</h2>'+
    '<ol class="ttsteps"><li>'+t('ਪ੍ਰਸ਼ਨ ਪੱਤਰ PDF ਨਵੀਂ ਟੈਬ ਵਿੱਚ ਖੋਲ੍ਹੋ ਅਤੇ ਇੱਥੇ OMR ਵਾਂਗ ਗੋਲੇ ਭਰੋ।','Open the question paper PDF in another tab and fill bubbles here like an OMR sheet.')+' <a href="'+CFG.pdf+'" target="_blank" rel="noopener">'+t('PDF ਖੋਲ੍ਹੋ','Open PDF')+'</a></li>'+
    '<li>'+t('ਸਮਾਂ ਖ਼ਤਮ ਹੋਣ ’ਤੇ ਟੈਸਟ ਆਪਣੇ ਆਪ ਜਮ੍ਹਾਂ ਹੋ ਜਾਵੇਗਾ।','The test submits itself when time runs out.')+'</li>'+
    '<li>'+t('ਨਤੀਜੇ ਵਿੱਚ ਵਿਸ਼ਾ, ਚੈਪਟਰ ਤੇ ਮੁਸ਼ਕਲ ਪੱਧਰ ਮੁਤਾਬਕ ਤੁਹਾਡੀ ਕਮਜ਼ੋਰੀ ਦਿਸੇਗੀ।','The result shows your weak spots by subject, chapter and difficulty.')+'</li></ol>'+
    '<div class="ttset"><label>'+t('ਸਮਾਂ (ਮਿੰਟ)','Time (minutes)')+'<input id="tt-min" type="number" min="5" max="300" value="'+CFG.minutes+'"></label>'+
    '<label>'+t('ਗ਼ਲਤ ਉੱਤਰ ਦਾ ਕੱਟ','Deduction per wrong answer')+'<select id="tt-ded"><option value="0">0 ('+t('ਕੋਈ ਨਹੀਂ','none')+')</option><option value="0.25">0.25</option><option value="0.33">0.33</option></select></label></div>'+
    '<p class="ttnote">'+t('ਇਸ ਪੇਪਰ ਦੀ ਨੈਗੇਟਿਵ ਮਾਰਕਿੰਗ ਅਧਿਸੂਚਨਾ ਵਿੱਚ ਦੇਖੋ ਤੇ ਇੱਥੇ ਉਹੀ ਚੁਣੋ।','Check the notification for this paper’s negative marking and pick it here.')+'</p>'+lh+
    '<div class="ttact"><button class="btn" id="tt-start">'+t('ਟੈਸਟ ਸ਼ੁਰੂ ਕਰੋ','Start test')+'</button><button class="btn o" id="tt-cancel">'+t('ਬੰਦ ਕਰੋ','Close')+'</button></div>';
    root.querySelector('#tt-start').onclick=start; root.querySelector('#tt-cancel').onclick=close;
  }
  function fmt(s){var m=Math.floor(s/60),x=s%60;return (m<10?'0':'')+m+':'+(x<10?'0':'')+x;}
  function start(){
    var mins=parseInt(root.querySelector('#tt-min').value,10)||CFG.minutes; S.ded=parseFloat(root.querySelector('#tt-ded').value)||0;
    S.ans={}; S.total=mins*60; S.left=S.total; S.started=Date.now();
    var rows='';
    CFG.q.forEach(function(r){rows+='<div class="ttq" data-q="'+r.q+'"><span class="ttn">Q'+r.q+'</span>'+['A','B','C','D'].map(function(l,i){return '<button class="bub" data-i="'+i+'" aria-label="Q'+r.q+' '+l+'">'+l+'</button>'}).join('')+'<button class="clr" title="clear">×</button></div>';});
    root.querySelector('.ttb').innerHTML='<div class="ttbar"><div class="ttclock" id="tt-clock">'+fmt(S.left)+'</div><div class="ttcount"><b id="tt-n">0</b> / '+CFG.n+' '+t('ਭਰੇ','answered')+'</div><button class="btn" id="tt-sub">'+t('ਜਮ੍ਹਾਂ ਕਰੋ','Submit')+'</button></div><div class="ttgrid">'+rows+'</div>';
    root.querySelector('.ttgrid').addEventListener('click',function(e){
      var row=e.target.closest('.ttq'); if(!row) return; var q=row.dataset.q;
      if(e.target.classList.contains('bub')){S.ans[q]=parseInt(e.target.dataset.i,10);}
      else if(e.target.classList.contains('clr')){delete S.ans[q];}
      else return;
      row.querySelectorAll('.bub').forEach(function(b){b.classList.toggle('on',S.ans[q]===parseInt(b.dataset.i,10));});
      root.querySelector('#tt-n').textContent=Object.keys(S.ans).length;
    });
    var sb=root.querySelector('#tt-sub'),armed=false,orig=sb.innerHTML;
    sb.onclick=function(){if(!armed){armed=true;sb.innerHTML=t('ਪੱਕਾ? ਮੁੜ ਦਬਾਓ','Sure? Tap again');setTimeout(function(){armed=false;sb.innerHTML=orig;},4000);}else{finish();}};
    clearInterval(S.timer);
    S.timer=setInterval(function(){S.left--;var c=root.querySelector('#tt-clock');if(c){c.textContent=fmt(Math.max(S.left,0));c.classList.toggle('low',S.left<=300);}if(S.left<=0)finish();},1000);
    root.scrollTop=0;
  }
  function bucket(map,k,lab,ok,att){var b=map[k]||(map[k]={lab:lab,ok:0,att:0,tot:0});b.tot++;if(att)b.att++;if(ok)b.ok++;}
  function finish(){
    clearInterval(S.timer);
    var used=Math.min(S.total,Math.round((Date.now()-S.started)/1000));
    var ok=0,wrong=0,skip=0,bySub={},byCh={},byD={},miss=[];
    var DN={E:['ਸੌਖਾ','Easy'],M:['ਦਰਮਿਆਨਾ','Medium'],H:['ਔਖਾ','Hard']};
    CFG.q.forEach(function(r){
      var a=S.ans[r.q],att=(a!==undefined),good=(r.k===-1)||(att&&a===r.k);
      if(r.k===-1){ok++;} else if(!att){skip++;} else if(good){ok++;} else{wrong++;}
      var counted=(r.k===-1)?true:good, attempted=(r.k===-1)?true:att;
      bucket(bySub,r.s,[r.sp,r.se],counted,attempted);bucket(byCh,r.c,[r.cp,r.ce],counted,attempted);bucket(byD,r.d,DN[r.d],counted,attempted);
      if(r.k!==-1&&!good){miss.push(r);}
    });
    var score=Math.round((ok-wrong*S.ded)*100)/100;
    store('hoa-tt-'+CFG.id,{score:score,date:new Date().toLocaleDateString()});
    function tbl(map,order){var keys=order||Object.keys(map).sort(function(a,b){var x=map[a],y=map[b];return (x.ok/x.tot)-(y.ok/y.tot)||y.tot-x.tot;});
      return '<table class="tt-t"><thead><tr><th></th><th>'+t('ਸਹੀ','Right')+'</th><th>'+t('ਭਰੇ','Tried')+'</th><th>'+t('ਕੁੱਲ','Total')+'</th><th>%</th></tr></thead><tbody>'+keys.filter(function(k){return map[k]}).map(function(k){var b=map[k],p=Math.round(100*b.ok/b.tot);return '<tr><td>'+t(b.lab[0],b.lab[1])+'</td><td>'+b.ok+'</td><td>'+b.att+'</td><td>'+b.tot+'</td><td><span class="mini"><i style="width:'+p+'%"></i></span> '+p+'%</td></tr>';}).join('')+'</tbody></table>';}
    var missHtml=miss.map(function(r){var a=S.ans[r.q];return '<li><b>Q'+r.q+'</b> · '+t(r.cp,r.ce)+' · '+(a===undefined?t('ਛੱਡਿਆ','skipped'):t('ਤੁਹਾਡਾ','yours')+' '+'ABCD'[a])+' → '+t('ਸਹੀ','key')+' <b>'+'ABCD'[r.k]+'</b></li>';}).join('');
    var weak=Object.keys(byCh).filter(function(k){return byCh[k].tot>=2}).sort(function(a,b){return (byCh[a].ok/byCh[a].tot)-(byCh[b].ok/byCh[b].tot)}).slice(0,3);
    root.querySelector('.ttb').innerHTML=
    '<h2>'+t('ਤੁਹਾਡਾ ਨਤੀਜਾ','Your result')+'</h2>'+
    '<div class="ttscore"><div><b>'+score+'</b><span> / '+CFG.n+'</span></div><div class="ttsm">'+t('ਸਹੀ','Right')+' <b>'+ok+'</b> · '+t('ਗ਼ਲਤ','Wrong')+' <b>'+wrong+'</b> · '+t('ਛੱਡੇ','Skipped')+' <b>'+skip+'</b> · '+t('ਸਮਾਂ','Time')+' <b>'+fmt(used)+'</b> / '+fmt(S.total)+'</div></div>'+
    (CFG.qualifying?'<p class="ttnote">'+t('ਇਹ ਕੁਆਲੀਫਾਇੰਗ ਪੇਪਰ ਹੈ: ਪਾਸ ਅੰਕ ਅਧਿਸੂਚਨਾ ਵਿੱਚ ਦੇਖੋ। ਇਸਦੇ ਅੰਕ ਮੈਰਿਟ ਵਿੱਚ ਨਹੀਂ ਜੁੜਦੇ।','This is a qualifying paper: check the notification for the pass mark. Its marks are not added to merit.')+'</p>':'')+
    (CFG.hasDropped?'<p class="ttnote">'+t('ਜਿਸ ਸਵਾਲ ਦੀ key ਵਿੱਚ ** ਹੈ, ਉਸਦਾ ਅੰਕ ਸਾਰਿਆਂ ਨੂੰ ਮੰਨਿਆ ਗਿਆ ਹੈ।','A question marked ** in the key is counted right for everyone.')+'</p>':'')+
    (weak.length?'<div class="ttweak">'+t('ਸਭ ਤੋਂ ਕਮਜ਼ੋਰ ਚੈਪਟਰ','Weakest chapters')+': '+weak.map(function(k){return '<span class="tag">'+t(byCh[k].lab[0],byCh[k].lab[1])+' · '+byCh[k].ok+'/'+byCh[k].tot+'</span>'}).join(' ')+'</div>':'')+
    '<h3>'+t('ਵਿਸ਼ਾ-ਵਾਰ','By subject')+'</h3>'+tbl(bySub)+'<h3>'+t('ਮੁਸ਼ਕਲ ਪੱਧਰ ਮੁਤਾਬਕ','By difficulty')+'</h3>'+tbl(byD,['E','M','H'])+'<h3>'+t('ਚੈਪਟਰ-ਵਾਰ','By chapter')+'</h3>'+tbl(byCh)+
    '<h3>'+t('ਗ਼ਲਤ ਤੇ ਛੱਡੇ ਸਵਾਲ','Wrong and skipped questions')+' ('+miss.length+')</h3><ul class="ttmiss">'+(missHtml||'<li>'+t('ਸਾਰੇ ਸਹੀ!','All correct!')+'</li>')+'</ul>'+
    '<p class="ttnote">'+t('ਇਨ੍ਹਾਂ ਚੈਪਟਰਾਂ ਦੇ ਹੋਰ ਸਵਾਲ ਹੱਲ ਕਰਨ ਲਈ:','To practise more on these chapters:')+' <a href="'+CFG.practice+'" target="_blank" rel="noopener">'+t('ਸਾਡੇ ਅਭਿਆਸ ਪੰਨੇ','our practice pages')+'</a></p>'+
    '<div class="ttact"><button class="btn" id="tt-again">'+t('ਦੁਬਾਰਾ ਦਿਓ','Retake')+'</button><button class="btn o" id="tt-done">'+t('ਬੰਦ ਕਰੋ','Close')+'</button></div>';
    root.querySelector('#tt-again').onclick=setup; root.querySelector('#tt-done').onclick=close; root.scrollTop=0;
  }
  openers.forEach(function(o){o.addEventListener('click',open);});
  root.addEventListener('click',function(e){if(e.target===root&&!S.timer){close();}});
  }
})();
