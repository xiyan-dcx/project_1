import {build} from 'vite'
import vue from '@vitejs/plugin-vue'
import {cp,mkdir,readFile,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
const root=fileURLToPath(new URL('../',import.meta.url))
const output=resolve(root,'release')
await mkdir(output,{recursive:true})
await cp(resolve(root,'dist'),resolve(output,'home'),{recursive:true})
await cp(resolve(root,'subsystems/oms/dist'),resolve(output,'oms'),{recursive:true})
await cp(resolve(root,'subsystems/scheduler/research-platform/apps/scheduler-display/dist'),resolve(output,'scheduler'),{recursive:true})
await cp(resolve(root,'subsystems/scheduler/research-platform/apps/cluster-monitor/dist'),resolve(output,'monitor'),{recursive:true})
const ds=resolve(root,'subsystems/storage/packages/design-system')
await build({configFile:false,root:resolve(root,'subsystems/storage/apps/system-3'),base:'/system-3/',plugins:[vue()],
 resolve:{alias:[
  {find:'@research-platform/design-system/styles',replacement:resolve(ds,'styles/index.css')},
  {find:'@research-platform/design-system/theme',replacement:resolve(ds,'theme.ts')},
  {find:'@research-platform/design-system/charts',replacement:resolve(ds,'chart-theme.ts')},
  {find:'@research-platform/design-system',replacement:resolve(ds,'index.ts')},
  {find:'@',replacement:resolve(root,'subsystems/storage/apps/system-3/src')},
 ]},build:{outDir:resolve(output,'storage'),emptyOutDir:true}})
await build({configFile:false,root:resolve(root,'subsystems/inference'),plugins:[vue()],resolve:{alias:{'@':resolve(root,'subsystems/inference/src')}},build:{outDir:resolve(output,'inference'),emptyOutDir:true}})
await cp(resolve(root,'public/shared'),resolve(output,'shared'),{recursive:true})
await cp(resolve(root,'scripts/serve-release.mjs'),resolve(output,'serve-release.mjs'))
for(const app of ['oms','scheduler','storage','inference']){
 const file=resolve(output,app,'index.html');let html=await readFile(file,'utf8')
 html=html.replace('<head>','<head><link rel="stylesheet" href="/shared/research.css"><script src="/shared/research.js"></script>')
 await writeFile(file,html)
}
await writeFile(resolve(output,'release-info.json'),JSON.stringify({builtAt:new Date().toISOString(),backend:'http://10.160.111.149',ports:{home:5190,oms:5191,scheduler:5192,storage:5193,inference:5194}},null,2))
console.log('Release ready:',output)
