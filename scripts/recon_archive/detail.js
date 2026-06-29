const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36', viewport:{width:1280,height:900} });
  const page = await ctx.newPage();
  const reqs=[];
  page.on('request', r=>{ const u=r.url(); if(u.includes('api.cigarscanner.com/api/cigars')||u.includes('/api/products')||u.includes('powersearch')) reqs.push({m:r.method(),u,pd:r.postData()}); });
  let detailBodies=[];
  page.on('response', async r=>{ const u=r.url(); if((/\/api\/cigars\/\d+/.test(u)||/powersearch/.test(u))&&(r.headers()['content-type']||'').includes('json')){ try{detailBodies.push({u,b:(await r.text())});}catch(e){} } });
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'domcontentloaded', timeout:60000 });
  await page.waitForTimeout(7000);
  const el = await page.$('ion-searchbar input');
  await el.click(); await el.fill('*'); await page.keyboard.press('Enter');
  await page.waitForTimeout(6000);
  console.log('=== powersearch requests ===');
  reqs.forEach(r=>console.log(r.m, r.u, r.pd?('BODY='+r.pd):''));
  // click first result card
  const card = await page.$('ion-item, .product-item, ion-card, [class*=result] , a[href*="cigar"]');
  console.log('first card found:', !!card);
  // try clicking first list row
  const clicked = await page.evaluate(()=>{ const c=document.querySelector('ion-item, ion-card, a[href*="product"], a[href*="cigar"]'); if(c){c.click(); return c.outerHTML.slice(0,200);} return null; });
  console.log('clicked html:', clicked);
  await page.waitForTimeout(5000);
  console.log('URL now:', page.url());
  console.log('=== detail API requests after click ===');
  reqs.slice().forEach(r=>console.log(r.m, r.u));
  console.log('=== detail bodies ===');
  detailBodies.forEach(d=>console.log(d.u, '\n', d.b.slice(0,800)));
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
