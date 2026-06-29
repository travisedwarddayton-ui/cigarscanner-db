const { chromium } = require('playwright-core');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const fp=async(page,url)=>{ for(let k=0;k<3;k++){ try{ return await page.evaluate(async(url)=>{const r=await fetch(url);const t=await r.text();return{status:r.status,len:t.length,full:t};}, url);}catch(e){ await new Promise(r=>setTimeout(r,800)); } } return {status:-1,len:0,full:'fetchfail'}; };
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36' });
  const page = await ctx.newPage();
  const js=[]; page.on('response', async r=>{ if(/-[A-Z0-9]{8}\.js/.test(r.url())){try{js.push(await r.text())}catch(e){}} });
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'networkidle', timeout:60000 }).catch(()=>{});
  await page.waitForTimeout(4000);
  const all=js.join('\n');
  // find enum holding PRODUCTS/LINES values
  const en = all.match(/PRODUCTS\s*[:=]\s*["'`][^"'`]+["'`]/g)||[]; console.log('PRODUCTS enum:', en.slice(0,4));
  const ln = all.match(/LINES\s*[:=]\s*["'`][^"'`]+["'`]/g)||[]; console.log('LINES enum:', ln.slice(0,4));
  // ip / np definitions
  const ipn = all.match(/[,;]\s*(ip|np)\s*=\s*["'`][^"'`]+["'`]/g)||[]; console.log('ip/np:', ipn.slice(0,6));
  // context around decomposeId enum usage cigars/${e}/${i}
  const sv = all.match(/get\(e,i\)\{[^}]{0,120}\}/g)||[]; console.log('get(e,i):', sv.slice(0,2));
  await sleep(500);
  console.log('=== detail tests ===');
  for(const u of ['cigars/products/411648','cigars/product/411648','cigars/lines/44412','cigars/line/44412','cigars/PRODUCTS/411648']){
    const r=await fp(page,'https://api.cigarscanner.com/api/'+u); console.log(u,'->',r.status,'len',r.len); if(r.status===200) console.log('   ',r.full.slice(0,400).replace(/\n/g,' '));
    await sleep(400);
  }
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
