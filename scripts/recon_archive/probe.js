const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
const fetchInPage = (page, url, opts) => page.evaluate(async ({url,opts})=>{
  const r = await fetch(url, opts); const t = await r.text();
  return {status:r.status, len:t.length, body:t.slice(0,600), full:t};
}, {url,opts});
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36' });
  const page = await ctx.newPage();
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'domcontentloaded', timeout:60000 });
  await page.waitForTimeout(7000);
  const post = (body, qs='') => fetchInPage(page, 'https://api.cigarscanner.com/api/cigars/powersearch'+qs, {method:'POST', headers:{'content-type':'application/json'}, body:JSON.stringify(body)});
  const get = (url) => fetchInPage(page, url, {});

  // count of results for Take variants
  let r = await post({Search:'*',InLists:false,InHumidors:false}, '?Take=20');
  let arr = JSON.parse(r.full); console.log('Take=20 ->', arr.length);
  r = await post({Search:'*',InLists:false,InHumidors:false}, '?Take=5000');
  try{arr=JSON.parse(r.full); console.log('Take=5000 ->', arr.length, 'status', r.status);}catch(e){console.log('Take=5000 status',r.status, r.body);}
  // try Skip in query
  r = await post({Search:'*',InLists:false,InHumidors:false}, '?Take=20&Skip=20');
  try{let a2=JSON.parse(r.full); console.log('Skip=20 first id:', a2[0].ProductId);}catch(e){console.log('skip err',r.body);}
  // try Skip in body
  r = await post({Search:'*',InLists:false,InHumidors:false,Skip:40}, '?Take=20');
  try{let a2=JSON.parse(r.full); console.log('body Skip=40 first id:', a2[0].ProductId);}catch(e){console.log('bodyskip err',r.body);}
  // detail endpoint candidates
  for(const u of ['https://api.cigarscanner.com/api/cigars/411648','https://api.cigarscanner.com/api/cigars/product/411648','https://api.cigarscanner.com/api/products/411648']){
    const d = await get(u); console.log('DETAIL', u, '->', d.status, 'len', d.len, '\n  ', d.body.replace(/\n/g,' '));
  }
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
