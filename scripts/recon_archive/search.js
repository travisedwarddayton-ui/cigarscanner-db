const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true,
    args:['--no-sandbox','--disable-blink-features=AutomationControlled'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36', viewport:{width:1280,height:900} });
  const page = await ctx.newPage();
  const hits=[];
  page.on('response', async r => {
    const u=r.url(); const ct=(r.headers()['content-type']||'');
    if(u.includes('api.cigarscanner.com') && ct.includes('json')){
      let body=null; try{ body = await r.text(); }catch(e){}
      hits.push({u, status:r.status(), reqHeaders:r.request().headers(), len: body?body.length:0, sample: body?body.slice(0,400):''});
    }
  });
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'domcontentloaded', timeout:60000 });
  await page.waitForTimeout(7000);
  // find search input
  const inputs = await page.$$eval('input,ion-searchbar', els=>els.map(e=>({tag:e.tagName, type:e.type, ph:e.placeholder, id:e.id, cls:e.className})));
  console.log('INPUTS:', JSON.stringify(inputs));
  // try ion-searchbar
  let typed=false;
  for(const sel of ['ion-searchbar input','input[type=search]','input[type=text]','ion-input input','input']){
    const el = await page.$(sel);
    if(el){ await el.click({timeout:3000}).catch(()=>{}); await el.fill('*').catch(async()=>{await el.type('*')}); console.log('typed into', sel); typed=true; break; }
  }
  await page.keyboard.press('Enter');
  await page.waitForTimeout(8000);
  console.log('=== API JSON hits ===');
  hits.forEach(h=>console.log(h.status, h.len, h.u, '\n  ', h.sample.replace(/\n/g,' ')));
  // dump auth header if present
  const withAuth = hits.find(h=>h.reqHeaders.authorization);
  console.log('AUTH HEADER PRESENT:', !!withAuth, withAuth?withAuth.reqHeaders.authorization.slice(0,30):'');
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
