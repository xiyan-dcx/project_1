import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const contract = JSON.parse(await readFile(
  new URL('../monitor_portal_contract.json', import.meta.url),
  'utf8',
))
const { pageBasePath, apiBasePath, backendOrigin, backendApiPath } = contract

if (!/^\/(?:[a-zA-Z0-9_-]+\/)+$/.test(pageBasePath)
  || !/^\/[a-zA-Z0-9_/-]+$/.test(apiBasePath)
  || !/^\/[a-zA-Z0-9_/-]+$/.test(backendApiPath)
  || !/^https?:\/\/[a-zA-Z0-9.-]+(?::\d+)?$/.test(backendOrigin)) {
  throw new Error('Invalid monitor portal path or backend origin')
}

const destination = new URL('../../../dist/portal-config/', import.meta.url)
const config = `# Generated from packages/config/monitor_portal_contract.json.
# Include inside the portal's existing server block.
# Copy apps/cluster-monitor/dist-portal/ contents to /var/www/cluster-monitor/.
location = ${pageBasePath.slice(0, -1)} {
    absolute_redirect off;
    return 301 ${pageBasePath};
}

location ^~ ${apiBasePath}/ {
    proxy_pass ${backendOrigin}${backendApiPath}/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Connection "";
    proxy_cache off;
    add_header Cache-Control "no-store";
}

location ^~ ${pageBasePath}assets/ {
    alias /var/www/cluster-monitor/assets/;
    try_files $uri =404;
}

location ^~ ${pageBasePath} {
    alias /var/www/cluster-monitor/;
    try_files $uri $uri/ ${pageBasePath}index.html;
    add_header Cache-Control "no-store";
}
`

await mkdir(destination, { recursive: true })
await writeFile(new URL('cluster-monitor.conf', destination), config, 'utf8')
console.log('Portal nginx config: dist/portal-config/cluster-monitor.conf')
