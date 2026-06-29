const { chromium } = require('playwright-core');
const fs = require('fs');
const CHROME = process.env.HOME + '/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome';
const BASE='/mnt/projects/dev/cigarscanner-db/data';
const PDIR=BASE+'/products';
const UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const CONC=5, GAP=140, BATCH=1200;   // recreate CF context every BATCH ids

const ids = fs.readFileSync(BASE+'/index.jsonl','utf8').trim().split('\n').map(l=>{try{return JSON.parse(l).ProductId}catch(e){return null}}).filter(Boolean);
const exists=id=>{try{return fs.statSync(PDIR+'/'+id+'.json').size>20}catch(e){return false}};
let todo = ids.filter(id=>!exists(id));
console.log('total',ids.length,'already done',ids.length-todo.length,'todo',todo.length);

const failLog=fs.createWriteStream(BASE+'/failures.jsonl',{flags:'a'});
let ok=0,fail=0,proc=0;
const baseDone=ids.length-todo.length;

async function freshPage(browser){
  const ctx=await browser.newContext({userAgent:UA});
  const page=await ctx.newPage();
  await page.goto('https://www.cigarscanner.com/tabs/my-cigars/search',{waitUntil:'networkidle',timeout:60000}).catch(()=>{});
  await page.waitForTimeout(5000);
  return {ctx,page};
}

(async()=>{
  const browser=await chromium.launch({executablePath:CHROME,headless:true,args:['--no-sandbox']});
  for(let off=0; off<todo.length; off+=BATCH){
    const batch=todo.slice(off,off+BATCH);
    let {ctx,page}=await freshPage(browser);
    const fetchOne=async(id)=>{
      for(let k=0;k<5;k++){
        try{
          const res=await page.evaluate(async(id)=>{const r=await fetch('https://api.cigarscanner.com/api/cigars/products/'+id);return{s:r.status,b:await r.text()};},id);
          if(res.s===200&&res.b&&res.b.length>20){fs.writeFileSync(PDIR+'/'+id+'.json',res.b);return 'ok';}
          if(res.s===404){failLog.write(JSON.stringify({id,status:404})+'\n');return '404';}
          await sleep(700*(k+1));
        }catch(e){ // execution context destroyed / nav -> rebuild page
          try{await ctx.close()}catch(_){}
          ({ctx,page}=await freshPage(browser));
          await sleep(500);
        }
      }
      failLog.write(JSON.stringify({id,status:'retries_exhausted'})+'\n');return 'fail';
    };
    const q=batch.slice();
    async function worker(){ while(q.length){ const id=q.shift(); const r=await fetchOne(id); proc++; if(r==='ok')ok++; else if(r==='fail')fail++;
      if(proc%250===0){const totalDone=baseDone+ok;const pct=(totalDone/ids.length*100).toFixed(1);fs.writeFileSync(BASE+'/progress.json',JSON.stringify({savedTotal:totalDone,okThisRun:ok,fail,proc,todoThisRun:todo.length,totalIds:ids.length,pctComplete:pct},null,2));console.log('proc',proc,'/',todo.length,'ok',ok,'fail',fail,pct+'%');}
      await sleep(GAP+Math.floor(Math.random()*80)); } }
    await Promise.all(Array.from({length:CONC},()=>worker()));
    try{await ctx.close()}catch(_){}
    console.log('batch done, off now',off+BATCH);
    await sleep(1500);
  }
  const totalDone=baseDone+ok;
  fs.writeFileSync(BASE+'/progress.json',JSON.stringify({savedTotal:totalDone,okThisRun:ok,fail,totalIds:ids.length,pctComplete:(totalDone/ids.length*100).toFixed(1),finished:true},null,2));
  console.log('COMPLETE saved',totalDone,'/',ids.length,'okThisRun',ok,'fail',fail);
  await browser.close();
})().catch(e=>{console.error('FATAL',e.message);process.exit(1)});
