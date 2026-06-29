const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
const fp = (page,url,opts)=>page.evaluate(async({url,opts})=>{const r=await fetch(url,opts);const t=await r.text();return{status:r.status,len:t.length,full:t};},{url,opts});
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36' });
  const page = await ctx.newPage();
  const js=[];
  page.on('response', async r=>{ if(/-[A-Z0-9]{8}\.js/.test(r.url())){ try{js.push(await r.text());}catch(e){} } });
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'networkidle', timeout:60000 }).catch(()=>{});
  await page.waitForTimeout(4000);
  const all=js.join('\n');
  // detail get method context
  const g = all.match(/get\(e,i\)\{return this\.http\.get\(`cigars\/[^}]{0,200}/g)||[];
  console.log('=== detail get() ==='); g.forEach(c=>console.log(c.replace(/\n/g,' ').slice(0,260)));
  const te = all.match(/function te\([^)]*\)\{[^}]{0,300}/g) || all.match(/te=[^;]{0,200}/g) ||[];
  console.log('=== te helper ==='); te.slice(0,3).forEach(c=>console.log(c.replace(/\n/g,' ').slice(0,300)));
  const base = all.match(/apiUrl[^,;]{0,80}|baseUrl[^,;]{0,80}|environment[^,;]{0,80}cigarscanner[^,;]{0,40}/g)||[];
  console.log('=== base url ==='); base.slice(0,5).forEach(c=>console.log(c));

  // TEST queries to enumerate ALL
  const PS='https://api.cigarscanner.com/api/cigars/powersearch';
  const post=(b,qs='')=>fp(page,PS+qs,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b)});
  for(const [lbl,b,qs] of [
    ['empty Take5000',{Search:'',InLists:false,InHumidors:false},'?Take=5000'],
    ['empty noTake',{Search:'',InLists:false,InHumidors:false},''],
    ['space Take5000',{Search:' ',InLists:false,InHumidors:false},'?Take=5000'],
    ['letter a Take5000',{Search:'a',InLists:false,InHumidors:false},'?Take=5000'],
    ['empty Take50 Skip0',{Search:'',InLists:false,InHumidors:false},'?Take=50&Skip=0'],
  ]){
    const r=await post(b,qs); let n='ERR'; try{n=JSON.parse(r.full).length;}catch(e){}
    console.log(lbl,'-> status',r.status,'count',n);
  }
  // params facets
  const pr=await fp(page,PS+'/params',{method:'POST',headers:{'content-type':'application/json'},body:'{}'});
  console.log('=== powersearch/params keys ===', pr.status); try{const p=JSON.parse(pr.full); console.log(Object.keys(p)); for(const k of Object.keys(p)){if(Array.isArray(p[k]))console.log(' ',k,'len',p[k].length,'sample',JSON.stringify(p[k][0]));}}catch(e){console.log(pr.full.slice(0,300));}
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
