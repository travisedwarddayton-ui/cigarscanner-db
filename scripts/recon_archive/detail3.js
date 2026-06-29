const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36', viewport:{width:1280,height:900} });
  const page = await ctx.newPage();
  const api=[];
  page.on('request', r=>{ const u=r.url(); if(u.includes('api.cigarscanner.com/api/')&&!u.includes('signalr')&&!u.includes('datasummary')&&!u.includes('social')&&!u.includes('notification')&&!u.includes('account')) api.push(r.method()+' '+u.replace('https://api.cigarscanner.com/api/','')); });
  let detailJson=null;
  page.on('response', async r=>{ const u=r.url(); if(/api\/cigars\//.test(u)&&!u.includes('powersearch')&&(r.headers()['content-type']||'').includes('json')){ try{detailJson={u,b:await r.text()};}catch(e){} } });
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'domcontentloaded', timeout:60000 });
  await page.waitForTimeout(7000);
  const el = await page.$('ion-searchbar input'); await el.click(); await el.fill('cohiba'); await page.keyboard.press('Enter');
  await page.waitForTimeout(5000);
  api.length=0; // clear search calls
  // click first result robustly
  await page.$$eval('ion-item', els=>{ if(els[0]) els[0].click(); });
  await page.waitForTimeout(6000);
  console.log('URL:', page.url());
  console.log('=== api calls after click ===');
  [...new Set(api)].forEach(a=>console.log(a));
  if(detailJson){ console.log('=== DETAIL JSON', detailJson.u); console.log(detailJson.b.slice(0,1500)); }
  else console.log('no detail json captured');
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
