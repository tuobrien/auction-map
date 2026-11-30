/* Data-agnostic checks for rent, yield, the refresh button and saved-filter
   reconciliation. Run: node test_rent.js */
const fs=require('fs'); const {JSDOM}=require('jsdom');
const html=fs.readFileSync(process.argv[2]||__dirname+'/index.html','utf8');
const out=[]; const check=(n,c,x='')=>out.push(`${c?'PASS':'FAIL'}  ${n}${x?'  — '+x:''}`);
function boot(seed, fetchImpl){
  const errors=[];
  const dom=new JSDOM(html,{runScripts:'dangerously',pretendToBeVisual:true,url:'https://example.test/app/',
    beforeParse(w){ if(seed) for(const k in seed) w.localStorage.setItem(k,JSON.stringify(seed[k]));
                    if(fetchImpl) w.fetch=fetchImpl; }});
  dom.window.addEventListener('error',e=>errors.push(e.message));
  dom.virtualConsole.on('jsdomError',e=>{ if(!/Not implemented: navigation/.test(e.message)) errors.push(e.message); });
  return {w:dom.window,errors};
}
const wait=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  // ---- 1. fresh load
  let {w,errors}=boot(); await wait(300);
  const m=w.__model, d=w.document, $=id=>d.getElementById(id);
  const n=m.P.length;
  check('no runtime errors',errors.length===0,errors.join(' | '));
  check('every lot has a list row',d.querySelectorAll('.row[data-i]').length===n,n+' lots');
  check('every lot has a borough rent table',m.P.every(p=>m.RENT_ONS[m.LOT_BORO[p.lot]]));
  const withRent=m.P.filter(p=>p.r);
  check('every lot gets a rent',withRent.length===n,withRent.length+'/'+n);
  const two=m.P.find(p=>p.beds===2&&p.m&&!m.RENT_UNITS[p.lot]);
  const exp=m.RENT_ONS[m.LOT_BORO[two.lot]][1];
  check('two-bed rent = official borough two-bed figure',two.r.monthly===exp,`lot ${two.lot}: ${two.r.monthly} vs ${exp}`);
  check('gross yield = annual rent / all-in cost',Math.abs(two.r.gross-exp*12/two.m.allIn*100)<1e-9);
  check('net yield = gross less 25%',Math.abs(two.r.net-two.r.gross*0.75)<1e-9);
  const multi=m.P.find(p=>m.RENT_UNITS[p.lot]);
  if(multi){ const t=m.RENT_ONS[m.LOT_BORO[multi.lot]];
    check('multi-flat lot sums each flat',multi.r.bench===m.RENT_UNITS[multi.lot].reduce((s,b)=>s+t[b-1],0),'£'+multi.r.bench); }
  const nd=m.P.find(p=>p.yrs===null);
  if(nd) check('undisclosed-lease lot still has a yield on purchase cost',nd.r&&!nd.m&&nd.r.basis==='purchase cost only'&&nd.r.gross>0,nd.r&&nd.r.gross.toFixed(2)+'%');
  check('list rows show rent and yield',d.querySelectorAll('.row .yld').length===n);
  check('median yield stat populated',/^\d+\.\d%$/.test($('sYield').textContent),$('sYield').textContent);
  check('yields are plausible (1%–25%)',withRent.every(p=>p.r.gross>1&&p.r.gross<25),
        withRent.map(p=>p.r.gross.toFixed(1)).join(','));
  // sort
  const sel=$('sort')||d.querySelector('select'); sel.value='yield'; sel.dispatchEvent(new w.Event('change',{bubbles:true}));
  const order=[...d.querySelectorAll('.row[data-i]')].map(r=>m.P.find(p=>p.i===+r.dataset.i).r.gross);
  check('yield sort is descending',order.every((v,i)=>i===0||order[i-1]>=v));
  // slider
  const before=two.r.monthly; const sl=$('m_rentAdj'); sl.value=110; sl.dispatchEvent(new w.Event('input',{bubbles:true}));
  check('rent slider scales rent',Math.abs(two.r.monthly-before*1.1)<1e-6,two.r.monthly);
  // detail
  d.querySelector(`.row[data-i="${two.i}"]`).dispatchEvent(new w.MouseEvent('click',{bubbles:true}));
  const body=$('dBody').innerHTML;
  check('detail shows rent block',/Likely rent and yield/.test(body)&&/Office for National Statistics/.test(body));
  check('detail still shows listing link',/View full listing/.test(body));
  check('refresh button present',!!$('refreshBtn'));

  // ---- 2. returning user with an old saved house list
  ({w,errors}=boot({'lam.filters.v2':{houses:['AHL','BM','SAV'],sort:'lease'}})); await wait(300);
  const n2=w.document.querySelectorAll('.row[data-i]').length;
  check('old saved filter no longer hides new auction houses',n2===w.__model.P.length,n2+' rows');
  ({w,errors}=boot({'lam.filters.v2':{houses:['AHL'],knownHouses:[...new Set(w.__model.P.map(p=>p.house))],sort:'lease'}})); await wait(300);
  check('a deliberate house filter is respected',w.document.querySelectorAll('.row[data-i]').length===w.__model.P.filter(p=>p.house==='AHL').length);

  // ---- 3. refresh button
  ({w,errors}=boot(null,async()=>({ok:true,text:async()=>html}))); await wait(300);
  w.document.getElementById('refreshBtn').click(); await wait(100);
  check('refresh: same data date reports up to date',/Up to date/.test(w.document.getElementById('refreshMsg').textContent),w.document.getElementById('refreshMsg').textContent.slice(0,50));
  check('refresh: button re-enabled',!w.document.getElementById('refreshBtn').disabled);
  // Sentinel date: must never equal the page's real AS_AT, or the "newer data"
  // path cannot be exercised. Previously hardcoded to 30 November 2026, which
  // the page reached on the 30 November 2026 refresh, making this check fail.
  const NEWER_DATE='1 January 2099';
  const newer=html.replace(/const AS_AT = "[^"]+"/,'const AS_AT = "'+NEWER_DATE+'"');
  ({w,errors}=boot(null,async()=>({ok:true,text:async()=>newer}))); await wait(300);
  w.document.getElementById('refreshBtn').click(); await wait(100);
  check('refresh: newer data date triggers a reload',new RegExp('Newer data found \\('+NEWER_DATE+'\\)').test(w.document.getElementById('refreshMsg').textContent));
  check('no runtime errors in refresh paths',errors.length===0,errors.join(' | '));

  console.log(out.join('\n')); const f=out.filter(x=>x.startsWith('FAIL')).length;
  console.log(`\n${out.length-f}/${out.length} passed`); process.exit(f?1:0);
})();
