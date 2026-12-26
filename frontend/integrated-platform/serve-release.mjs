import {createServer,request} from 'node:http'
import {readFile,stat} from 'node:fs/promises'
import {resolve,extname,sep} from 'node:path'
import {fileURLToPath} from 'node:url'
const root=fileURLToPath(new URL('.',import.meta.url))
const backend=process.env.PLATFORM_SERVER||'http://10.160.111.149'
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.json':'application/json','.svg':'image/svg+xml','.png':'image/png','.jpg':'image/jpeg','.ico':'image/x-icon','.woff':'font/woff','.woff2':'font/woff2','.txt':'text/plain; charset=utf-8'}
const listeners=[]
const pages = {overview:'oms',diagnosis:'oms',events:'oms',settings:'oms',scheduler:'scheduler','system-3':'storage',inference:'inference',monitor:'monitor'}
const upstreams = {oms:3000,scheduler:5173,storage:5174,inference:30883,monitor:5173}
const requestBase = 'http://localhost'
function pageFor(path) {
 return pages[path.split('/')[1]] || 'home'
}
{
 const port=15290
 const server=createServer(async(req,res)=>{
  const requestPath=new URL(req.url,requestBase).pathname
  const app=pageFor(requestPath)
  if(requestPath==='/__health'){res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify({ok:true,app}));return}
  let apiApp
  if(requestPath.startsWith('/api/monitor/')) apiApp='monitor'
  else if(/^\/system-3\/(api|ws)(\/|$)/.test(requestPath)) apiApp='storage'
  else if(requestPath.startsWith('/media/')) apiApp='inference'
  else if(requestPath.startsWith('/experiments/output/')) apiApp='oms'
  else if(requestPath.startsWith('/api/')||requestPath==='/healthz'){
   try {
    const ref=new URL(req.headers.referer)
    if(ref.host===req.headers.host) apiApp=pageFor(ref.pathname)
   } catch {}
   if(!['oms','scheduler','inference'].includes(apiApp)){res.writeHead(404);res.end();return}
  }
  if(apiApp){
   const upstream=upstreams[apiApp]
   const upstreamRequest=request(new URL(req.url,`${backend}:${upstream}`),{method:req.method,headers:{...req.headers,host:new URL(backend).hostname}},response=>{res.writeHead(response.statusCode,response.headers);response.pipe(res)})
   upstreamRequest.on('error',()=>{if(!res.headersSent)res.writeHead(502);res.end('Backend unavailable')});req.on('aborted',()=>upstreamRequest.destroy());res.on('close',()=>upstreamRequest.destroy());req.pipe(upstreamRequest);return
  }
  try{
   let path=decodeURIComponent(new URL(req.url,'http://localhost').pathname),directory=resolve(root,app)
   if(path.startsWith('/shared/')){directory=resolve(root,'shared');path=path.slice(7)}
   else if(app!=='home'&&app!=='oms')path=path.slice(path.indexOf('/',1)<0?path.length:path.indexOf('/',1))||'/'
   if(app==='home'&&(path.startsWith('/assets/')||path==='/favicon.svg')){
    const homeAsset=resolve(directory,'.'+path)
    const omsRoot=resolve(root,'oms')
    const omsAsset=resolve(omsRoot,'.'+path)
    const exists=async file=>(await stat(file).catch(()=>null))?.isFile()
    if(omsAsset.startsWith(omsRoot+sep)&&!(await exists(homeAsset))&&await exists(omsAsset)) directory=omsRoot
   }
   let file=resolve(directory,'.'+path)
   if(file!==directory&&!file.startsWith(directory+sep)){res.writeHead(403);res.end();return}
   try{if(!(await stat(file)).isFile())file=resolve(directory,'index.html')}
   catch{if(extname(path)){res.writeHead(404);res.end();return}file=resolve(directory,'index.html')}
   const body=await readFile(file)
   res.writeHead(200,{'Content-Type':types[extname(file)]||'application/octet-stream','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
   res.end(body)
  }catch{res.writeHead(500);res.end('Unable to read page')}
 })
 server.on('upgrade',(req,socket,head)=>{
  if(!req.url.startsWith('/system-3/ws')){socket.destroy();return}
  const proxy=request(new URL(req.url,`${backend}:5174`),{headers:req.headers})
  proxy.on('upgrade',(response,remote,remoteHead)=>{
   socket.write(`HTTP/1.1 ${response.statusCode} ${response.statusMessage}\r\n`+Object.entries(response.headers).map(([k,v])=>`${k}: ${v}`).join('\r\n')+'\r\n\r\n')
   if(head.length)remote.write(head);if(remoteHead.length)socket.write(remoteHead)
   remote.pipe(socket);socket.pipe(remote);socket.on('error',()=>remote.destroy());remote.on('error',()=>socket.destroy())
  });proxy.on('error',()=>socket.destroy());proxy.end()
 })
 server.on('error',error=>{console.error(error);process.exit(1)})
 server.listen(port,'0.0.0.0',()=>console.log(`Integrated site listening on ${port}`));listeners.push(server)
}
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{listeners.forEach(server=>server.close());setTimeout(()=>process.exit(),1000).unref()})
