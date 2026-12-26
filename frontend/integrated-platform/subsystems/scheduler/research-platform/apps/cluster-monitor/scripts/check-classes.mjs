import { readdir, readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const appRoot = join(dirname(fileURLToPath(import.meta.url)), '..')
const sourceRoot = join(appRoot, 'src')
const outputDirs = process.argv.slice(2).length ? process.argv.slice(2) : ['dist']
const utilityHints = [
  'flex', 'grid', 'block', 'inline', 'hidden', 'absolute', 'relative', 'fixed', 'sticky',
  'truncate', 'transition', 'overflow', 'text-', 'bg-', 'border', 'rounded', 'shadow',
  'p-', 'px-', 'py-', 'pt-', 'pb-', 'pl-', 'pr-', 'm-', 'mx-', 'my-', 'mt-', 'mb-', 'ml-', 'mr-',
  'h-', 'w-', 'min-h-', 'min-w-', 'max-h-', 'max-w-', 'gap-', 'items-', 'justify-',
]

async function collect(dir) {
  const entries = await readdir(dir, { withFileTypes: true })
  const files = []
  for (const entry of entries) {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) files.push(...await collect(path))
    else if (entry.name.endsWith('.vue')) files.push(path)
  }
  return files
}

function escapeSelector(token) {
  return token.replace(/[.:/[\]()%#,+*~>'"]/g, (char) => `\\${char}`)
}

const styles = []
for (const dir of outputDirs) {
  const assets = join(appRoot, dir, 'assets')
  const files = (await readdir(assets)).filter((name) => name.endsWith('.css'))
  if (!files.length) throw new Error(`${dir}/assets 下没有 CSS，请先构建`)
  styles.push(...await Promise.all(files.map((name) => readFile(join(assets, name), 'utf8'))))
}

const css = styles.join('\n')
const problems = []
for (const file of await collect(sourceRoot)) {
  const source = await readFile(file, 'utf8')
  const matches = source.matchAll(/(?::class|class|body-class)="([^"]*)"/g)
  for (const match of matches) {
    for (const token of match[1].split(/\s+/)) {
      if (!token || token.includes('{') || token.includes(':')) continue
      if (!token.startsWith('sd-')) {
        if (utilityHints.some((hint) => token.startsWith(hint))) problems.push(`${token} 缺少 sd- 前缀`)
        continue
      }
      if (!css.includes(`.${escapeSelector(token)}`)) problems.push(`${token} 未生成`)
    }
  }
}

if (problems.length) {
  console.error([...new Set(problems)].join('\n'))
  process.exit(1)
}
console.log(`类名检查通过：${outputDirs.join('、')}`)
