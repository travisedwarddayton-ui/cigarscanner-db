const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36' });
  const page = await ctx.newPage();
  const js=[];
  page.on('response', async r=>{ if(/main-.*\.js|chunk.*\.js/.test(r.url())){ try{js.push(await r.text());}catch(e){} } });
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'networkidle', timeout:60000 }).catch(()=>{});
  await page.waitForTimeout(5000);
  const all = js.join('\n');
  // extract api/ endpoint string literals
  const eps = new Set();
  for(const m of all.matchAll(/["'`](\/?api\/[a-zA-Z0-9_\/\-${}.:]+)["'`]/g)) eps.add(m[1]);
  for(const m of all.matchAll(/api\/cigars[a-zA-Z0-9_\/\-]*/g)) eps.add(m[0]);
  console.log('=== api endpoints in JS ===');
  [...eps].sort().forEach(e=>console.log(e));
  // also search for powersearch usage and Take/Skip
  const ctxs = all.match(/.{0,60}powersearch.{0,120}/g)||[];
  console.log('=== powersearch contexts ==='); ctxs.slice(0,5).forEach(c=>console.log(c));
  const det = all.match(/.{0,40}cigars\/["'`+,)]{0,40}/g)||[];
  console.log('=== cigars/ detail contexts ==='); det.slice(0,15).forEach(c=>console.log(c.replace(/\n/g,' ')));
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
