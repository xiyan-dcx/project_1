const {chromium}=require('../../integrated-platform/node_modules/@playwright/test')
const fs=require('node:fs')
;(async()=>{
 const b=await chromium.launch({channel:'msedge',headless:true})
 const context=await b.newContext({viewport:{width:1440,height:1000}})
 const p=await context.newPage(),results=[]
 await p.goto('http://127.0.0.1:5190/');await p.waitForTimeout(800)
 await p.getByRole('button',{name:'切换为深色模式',exact:true}).click()
 for(const [name,url]of [['home','http://127.0.0.1:5190/'],['oms','http://127.0.0.1:5191/overview'],['scheduler','http://127.0.0.1:5192/'],['storage','http://127.0.0.1:5193/system-3/']]){
  const errors=[];p.on('pageerror',e=>errors.push(e.message))
  await p.goto(url);await p.waitForTimeout(1800)
  results.push({name,theme:await p.locator('html').getAttribute('class'),errors,overflow:await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),cards:await p.locator('[data-slot=card]').evaluateAll(cards=>cards.slice(0,5).map(e=>({class:e.className,bg:getComputedStyle(e).backgroundImage,color:getComputedStyle(e).color})))})
  await p.screenshot({path:`style-${name}-dark.png`,fullPage:true})
 }
 await p.setViewportSize({width:390,height:844})
 for(const[name,url]of [['home','http://127.0.0.1:5190/'],['oms','http://127.0.0.1:5191/overview'],['scheduler','http://127.0.0.1:5192/'],['storage','http://127.0.0.1:5193/system-3/']]){
  await p.goto(url);await p.waitForTimeout(900)
  results.push({name,mobile:true,overflow:await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth)})
  await p.screenshot({path:`style-${name}-mobile.png`,fullPage:true})
 }
 await p.goto('http://127.0.0.1:5190/');await p.getByRole('button',{name:'切换为浅色模式',exact:true}).click()
 fs.writeFileSync('style-verification.json',JSON.stringify(results,null,2));console.log(JSON.stringify(results,null,2));await b.close()
})().catch(e=>{console.error(e);process.exit(1)})
