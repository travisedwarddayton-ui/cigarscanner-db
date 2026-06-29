const { chromium } = require('playwright-core');
const fs = require('fs');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
const OUT = '/mnt/projects/dev/cigarscanner-db/data';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const post=async(page,skip,take)=>{ for(let k=0;k<4;k++){ try{ return await page.evaluate(async({skip,take})=>{ const r=await fetch('https://api.cigarscanner.com/api/cigars/powersearch?Take='+take+'&Skip='+skip,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({Search:'',InLists:false,InHumidors:false})}); return {status:r.status, body:await r.text()}; },{skip,take}); }catch(e){ await sleep(1500);} } return {status:-1,body:'[]'}; };
(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args:['--no-sandbox'] });
  const ctx = await browser.newContext({ userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36' });
  const page = await ctx.newPage();
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search', { waitUntil:'networkidle', timeout:60000 }).catch(()=>{});
  await page.waitForTimeout(5000);
  const TAKE=5000; let skip=0; const seen=new Map();
  const ws=fs.createWriteStream(OUT+'/index.jsonl');
  while(true){
    const r=await post(page,skip,TAKE);
    let arr; try{arr=JSON.parse(r.body);}catch(e){console.error('parse fail at skip',skip,r.status);break;}
    if(!Array.isArray(arr)||arr.length===0){console.log('end at skip',skip,'status',r.status);break;}
    let added=0;
    for(const p of arr){ if(p.ProductId!=null && !seen.has(p.ProductId)){ seen.set(p.ProductId,1); ws.write(JSON.stringify(p)+'\n'); added++; } }
    console.log('skip',skip,'got',arr.length,'new',added,'total',seen.size);
    if(arr.length<TAKE) {console.log('last page (short)');break;}
    skip+=TAKE;
    await sleep(600);
  }
  ws.end();
  fs.writeFileSync(OUT+'/index_meta.json', JSON.stringify({totalProducts:seen.size, builtSkipPages:Math.ceil(skip/TAKE)+1},null,2));
  console.log('INDEX DONE total unique products:', seen.size);
  await browser.close();
})().catch(e=>{console.error('ERR', e.message); process.exit(1)});
