const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true,
    args:['--no-sandbox','--disable-blink-features=AutomationControlled'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36', viewport:{width:1280,height:900} });
  const page = await ctx.newPage();
  const apis = new Set();
  page.on('request', r => { const u=r.url(); if(/api\.|\/api\/|search|cigar/i.test(u) && !/\.(js|css|png|jpg|svg|woff|ico)/i.test(u)) apis.add(r.method()+' '+u); });
  page.on('response', async r => {
    const u=r.url(); const ct=(r.headers()['content-type']||'');
    if(ct.includes('json') && /search|cigar|api/i.test(u)) console.log('JSON RESP', r.status(), u);
  });
  console.log('goto...');
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'domcontentloaded', timeout:60000 });
  await page.waitForTimeout(8000);
  console.log('TITLE:', await page.title());
  console.log('URL:', page.url());
  await page.waitForTimeout(6000);
  console.log('=== API-ish requests ===');
  [...apis].forEach(a=>console.log(a));
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
