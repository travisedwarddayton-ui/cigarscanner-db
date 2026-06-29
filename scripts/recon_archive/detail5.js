const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36', viewport:{width:1280,height:900} });
  const page = await ctx.newPage();
  const api=[]; page.on('request', r=>{const u=r.url(); if(/api\/cigars\//.test(u)&&!/powersearch/.test(u)) api.push(r.method()+' '+u.replace('https://api.cigarscanner.com/api/',''));});
  const details=[]; page.on('response',async r=>{const u=r.url(); if(/api\/cigars\/[^/]+\/\d/.test(u)&&(r.headers()['content-type']||'').includes('json')){try{details.push({u:u.replace('https://api.cigarscanner.com/api/',''),b:await r.text()})}catch(e){}}});
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'domcontentloaded', timeout:60000 });
  await page.waitForTimeout(7000);
  const el = await page.$('ion-searchbar input'); await el.click(); await el.fill('cohiba'); await page.keyboard.press('Enter');
  await page.waitForTimeout(5000);
  // find clickable result rows: list of routerlinks containing cigar/
  const cand = await page.evaluate(()=>{ const all=[...document.querySelectorAll('[routerlink]')].map(e=>e.getAttribute('routerlink')); return all; });
  console.log('routerlinks on page:', JSON.stringify([...new Set(cand)]));
  // click element whose routerlink includes 'cigar/'
  const did = await page.evaluate(()=>{ const e=[...document.querySelectorAll('[routerlink]')].find(x=>/cigar\//.test(x.getAttribute('routerlink')||'')); if(e){e.scrollIntoView();e.click();return e.getAttribute('routerlink');} 
    // fallback: click ion-item inside the results list (not toolbar)
    const items=[...document.querySelectorAll('ion-list ion-item, ion-content ion-item')]; if(items.length){items[0].click(); return 'clicked ion-item '+items.length;} return 'none'; });
  console.log('clicked:', did);
  await page.waitForTimeout(6000);
  console.log('URL:', page.url());
  console.log('=== api/cigars calls ==='); [...new Set(api)].forEach(a=>console.log(a));
  details.forEach(d=>{console.log('=== DETAIL', d.u); console.log(d.b.slice(0,2000));});
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
