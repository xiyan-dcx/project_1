const { chromium } = require('../../integrated-platform/node_modules/@playwright/test')
const fs = require('node:fs')
;(async () => {
  const browser = await chromium.launch({headless:true,channel:'msedge'})
  const results=[]
  for(const [name,url] of [['home','http://127.0.0.1:5190/'],['oms','http://127.0.0.1:5191/overview'],['scheduler','http://127.0.0.1:5192/'],['storage','http://127.0.0.1:5193/system-3/']]) {
    const page=await browser.newPage()
    const errors=[],failed=[]
    page.on('pageerror',e=>errors.push(e.message))
    page.on('response',r=>{if(r.status()>=400) failed.push({url:r.url(),status:r.status()})})
    try {
      const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:30000})
      await page.waitForTimeout(5000)
      const text=await page.locator('body').innerText()
      await page.screenshot({path:`browser-${name}.png`,fullPage:true})
      results.push({name,url,status:response.status(),title:await page.title(),text:text.slice(0,900),errors,failed})
    }catch(e){results.push({name,error:e.message,errors,failed})}
    await page.close()
  }
  fs.writeFileSync('browser-verification.json',JSON.stringify(results,null,2))
  console.log(JSON.stringify(results,null,2))
  await browser.close()
})().catch(e=>{console.error(e);process.exit(1)})
