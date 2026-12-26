import { createServer as createHttpServer, request } from 'node:http'
import { readFile, stat } from 'node:fs/promises'
import { resolve, extname, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'

const root = fileURLToPath(new URL('../', import.meta.url))
const remote = process.env.PLATFORM_SERVER || 'http://10.160.111.149'
const homePort = 5190
const homeUrl = `http://127.0.0.1:${homePort}/`
const running = []
const mime = {'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.json':'application/json','.svg':'image/svg+xml','.png':'image/png','.ico':'image/x-icon','.woff2':'font/woff2','.woff':'font/woff','.txt':'text/plain; charset=utf-8'}

async function staticSystem(directory, port, upstreamPort, prefixes) {
  const defaultBase = resolve(root, directory)
  const server = createHttpServer(async (req, res) => {
    if (req.url.startsWith('/shared/')) {
      const name=req.url.split('?')[0].slice('/shared/'.length)
      if(!['research.css','research.js'].includes(name)){res.writeHead(404);res.end();return}
      res.writeHead(200,{'Content-Type':mime[extname(name)],'Cache-Control':'no-store'})
      res.end(await readFile(resolve(root,'public/shared',name)));return
    }
    if (prefixes.some(prefix => req.url.startsWith(prefix))) {
      const upstream = request(new URL(req.url, `${remote}:${upstreamPort}`), {
        method: req.method, headers: {...req.headers, host: new URL(remote).hostname},
      }, response => {res.writeHead(response.statusCode, response.headers); response.pipe(res)})
      upstream.on('error', () => {if (!res.headersSent) res.writeHead(502); res.end('Backend unavailable')})
      req.on('aborted', () => upstream.destroy())
      res.on('close', () => upstream.destroy())
      req.pipe(upstream)
      return
    }
    try {
      let path = decodeURIComponent(new URL(req.url, homeUrl).pathname)
      const monitor = port === 5192 && (path === '/monitor' || path.startsWith('/monitor/'))
      const base = monitor ? resolve(root,'subsystems/scheduler/research-platform/apps/cluster-monitor/dist') : defaultBase
      if (monitor) path = path.slice('/monitor'.length) || '/'
      let file = resolve(base, '.' + path)
      if (file !== base && !file.startsWith(base + sep)) {res.writeHead(403); res.end(); return}
      try {if (!(await stat(file)).isFile()) file = resolve(base, 'index.html')}
      catch {if (extname(path)) {res.writeHead(404); res.end(); return} file = resolve(base, 'index.html')}
      let data = await readFile(file)
      if (extname(file) === '.html') {
        // Only adjust navigation in the integration copy; preserve upstream assets.
        data = Buffer.from(data.toString().replace('<head>','<head><link rel="stylesheet" href="/shared/research.css"><script src="/shared/research.js"></script>'))
      }
      res.writeHead(200, {'Content-Type':mime[extname(file)] || 'application/octet-stream','Cache-Control':'no-store'})
      res.end(data)
    } catch {res.writeHead(500); res.end('Local file error')}
  })
  await new Promise((ok, fail) => {server.once('error',fail);server.listen(port,'127.0.0.1',ok)})
  running.push(() => new Promise(ok => server.close(ok)))
}

try {
  await staticSystem('subsystems/oms/dist',5191,3000,['/api/','/experiments/output/'])
  await staticSystem('subsystems/scheduler/research-platform/apps/scheduler-display/dist',5192,5173,['/api/','/healthz'])
  const inferenceRoot=resolve(root,'subsystems/inference')
  const inference=await createServer({configFile:false,root:inferenceRoot,plugins:[vue(),{
    name:'inference-integration',
    transformIndexHtml:html=>html.replace('<head>','<head><link rel="stylesheet" href="/shared/research.css"><script src="/shared/research.js"></script>'),
    configureServer(server){server.middlewares.use('/shared',async(req,res,next)=>{
      const name=req.url.split('?')[0].replace(/^\//,'')
      if(!['research.css','research.js'].includes(name))return next()
      res.setHeader('Content-Type',mime[extname(name)]);res.end(await readFile(resolve(root,'public/shared',name)))
    })},
  }],resolve:{alias:{'@':resolve(inferenceRoot,'src')}},server:{host:'127.0.0.1',port:5194,strictPort:true,fs:{allow:[root]},proxy:{
    '/api':{target:`${remote}:30883`,changeOrigin:true},'/media':{target:`${remote}:30883`,changeOrigin:true},
  }}})
  await inference.listen();running.push(()=>inference.close())
  const storageRoot = resolve(root,'subsystems/storage/apps/system-3')
  const ds = resolve(root,'subsystems/storage/packages/design-system')
  const storage = await createServer({
    configFile:false,root:storageRoot,base:'/system-3/',plugins:[vue(),{
      name:'integration-home-link',
      transformIndexHtml: html => html.replace('<head>','<head><link rel="stylesheet" href="/shared/research.css"><script src="/shared/research.js"></script>').replace('</body>', `<a class="research-home-link" href="${homeUrl}">返回首页</a></body>`),
      configureServer(server) {server.middlewares.use('/shared',async(req,res,next)=>{
        const name=req.url.split('?')[0].replace(/^\//,'')
        if(!['research.css','research.js'].includes(name))return next()
        res.setHeader('Content-Type',mime[extname(name)]);res.setHeader('Cache-Control','no-store')
        res.end(await readFile(resolve(root,'public/shared',name)))
      })},
    }],
    resolve:{alias:[
      {find:'@research-platform/design-system/styles',replacement:resolve(ds,'styles/index.css')},
      {find:'@research-platform/design-system/theme',replacement:resolve(ds,'theme.ts')},
      {find:'@research-platform/design-system/charts',replacement:resolve(ds,'chart-theme.ts')},
      {find:'@research-platform/design-system',replacement:resolve(ds,'index.ts')},
      {find:'@',replacement:resolve(storageRoot,'src')},
    ]},
    server:{host:'127.0.0.1',port:5193,strictPort:true,fs:{allow:[root]},proxy:{
      '/system-3/api':{target:`${remote}:5174`,changeOrigin:true},
      '/system-3/ws':{target:`${remote.replace(/^http/,'ws')}:5174`,changeOrigin:true,ws:true},
    }},
  })
  await storage.listen(); running.push(() => storage.close())
  const home = await createServer({root,configFile:resolve(root,'vite.config.ts'),server:{host:'127.0.0.1',port:homePort,strictPort:true}})
  await home.listen(); running.push(() => home.close())
  console.log(`首页 ${homeUrl}\n故障诊断 http://127.0.0.1:5191/overview\n智能调度 http://127.0.0.1:5192/\n存算分离 http://127.0.0.1:5193/system-3/\n模型推理 http://127.0.0.1:5194/\n数据上游 ${remote}；Ctrl+C 停止所有本地服务`)
} catch(error) {console.error(error);await Promise.allSettled(running.map(close=>close()));process.exit(1)}
async function stop(){await Promise.allSettled(running.map(close=>close()));process.exit()}
process.on('SIGINT',stop);process.on('SIGTERM',stop)
