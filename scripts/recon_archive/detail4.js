const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36', viewport:{width:1280,height:900} });
  const page = await ctx.newPage();
  const js=[]; page.on('response', async r=>{ if(/-[A-Z0-9]{8}\.js/.test(r.url())){try{js.push(await r.text())}catch(e){}} });
  const api=[]; page.on('request', r=>{const u=r.url(); if(/api\/cigars\//.test(u)) api.push(r.method()+' '+u);});
  let detail=null; page.on('response',async r=>{const u=r.url(); if(/api\/cigars\/\d/.test(u)&&(r.headers()['content-type']||'').includes('json')){try{detail={u,b:await r.text()}}catch(e){}}});
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'networkidle', timeout:60000 }).catch(()=>{});
  await page.waitForTimeout(4000);
  const all=js.join('\n');
  const routes = all.match(/path:"[^"]*"/g)||[]; console.log('=== routes ==='); routes.filter(r=>/cigar|product|detail/i.test(r)).slice(0,20).forEach(r=>console.log(r));
  const g = all.match(/this\.http\.get\(`cigars\/\$\{[^`]{0,80}`/g)||[]; console.log('=== detail get templates ==='); [...new Set(g)].forEach(c=>console.log(c));
  const te2 = all.match(/te=\w=>\{[^}]{0,200}\}|te=function[^}]{0,200}|function te\(e\)\{return\{[^}]{0,150}/g)||[];
  console.log('=== id parse ==='); te2.slice(0,5).forEach(c=>console.log(c.slice(0,200)));
  // Now do a search and inspect result row HTML
  const el = await page.$('ion-searchbar input'); await el.click(); await el.fill('cohiba'); await page.keyboard.press('Enter');
  await page.waitForTimeout(5000);
  const html = await page.evaluate(()=>{ const it=document.querySelector('ion-item, ion-card, [routerlink], a'); return it?it.outerHTML.slice(0,500):'none'; });
  console.log('=== first row html ==='); console.log(html);
  const links = await page.evaluate(()=>[...document.querySelectorAll('[routerlink],[ng-reflect-router-link],a[href]')].slice(0,5).map(a=>a.getAttribute('routerlink')||a.getAttribute('ng-reflect-router-link')||a.getAttribute('href')));
  console.log('=== routerlinks ==='); console.log(JSON.stringify(links));
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
