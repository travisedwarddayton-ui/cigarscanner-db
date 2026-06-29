const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
const fp=(page,url,opts)=>page.evaluate(async({url,opts})=>{const r=await fetch(url,opts);const t=await r.text();return{status:r.status,len:t.length,full:t};},{url,opts});
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36' });
  const page = await ctx.newPage();
  const js=[]; page.on('response', async r=>{ if(/-[A-Z0-9]{8}\.js/.test(r.url())){try{js.push(await r.text())}catch(e){}} });
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'networkidle', timeout:60000 }).catch(()=>{});
  await page.waitForTimeout(4000);
  const all=js.join('\n');
  // find te decoder: returns {type, id} from a string
  for(const re of [/function te\(\w\)\{[^}]{0,260}\}/g, /te=\(?\w\)?=>\{[^}]{0,200}id:[^}]{0,80}\}/g, /\w+\(\w\)\{[^}]{0,80}type:[^}]{0,120}id:[^}]{0,60}\}/g]){
    const m=all.match(re)||[]; m.slice(0,4).forEach(c=>{ if(/id:|type:|split|Product/i.test(c)) console.log('DEC>',c.slice(0,260)); });
  }
  // how is ProductId turned into nav id (encode)
  const enc = all.match(/.{0,40}ProductId.{0,90}/g)||[]; console.log('=== ProductId usages ==='); [...new Set(enc)].slice(0,12).forEach(c=>console.log(c.replace(/\n/g,' ')));
  // brute force detail endpoints for known product
  console.log('=== brute force detail (ProductId 411648) ===');
  const types=['p','P','product','products','catalog','master','1','2','0','prod','m','Product'];
  for(const t of types){ const r=await fp(page,`https://api.cigarscanner.com/api/cigars/${t}/411648`,{}); if(r.status!==404) console.log('HIT',t,'->',r.status,'len',r.len,'\n',r.full.slice(0,300)); else console.log('404',t); }
  // also single-id with query template cigars/{i}?...
  const r2=await fp(page,`https://api.cigarscanner.com/api/cigars/411648?IsHumidor=false`,{}); console.log('cigars/411648?IsHumidor=false ->',r2.status, r2.full.slice(0,200));
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
