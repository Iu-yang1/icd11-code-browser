import express from 'express'
import compression from 'compression'
import { DatabaseSync } from 'node:sqlite'
import { existsSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const serverDirectory = dirname(fileURLToPath(import.meta.url))
const rootDirectory = join(serverDirectory, '..')
const databasePath = join(serverDirectory, 'data', 'icd11.db')
const distDirectory = join(rootDirectory, 'dist')
const port = Number.parseInt(process.env.PORT || '3000', 10)

if (!existsSync(databasePath)) {
  throw new Error('未找到 ICD 数据库，请先运行 npm run data:build')
}

const database = new DatabaseSync(databasePath, {
  readOnly: true,
  defensive: true,
  timeout: 3000,
})

const app = express()
app.disable('x-powered-by')
app.use(compression({ threshold: 1024, level: 4 }))

const itemColumns = `
  id,
  code,
  name,
  is_valid AS valid,
  kind,
  level,
  parent_id AS parentId,
  chapter_id AS chapterId
`

const statements = {
  meta: database.prepare('SELECT key, value FROM meta ORDER BY key'),
  tree: database.prepare(`
    SELECT ${itemColumns}, end_id AS endId
    FROM icd_items
    WHERE kind IN ('chapter', 'group')
    ORDER BY id
  `),
  section: database.prepare(`
    SELECT ${itemColumns}, end_id AS endId
    FROM icd_items
    WHERE id = ? AND kind IN ('chapter', 'group')
  `),
  sectionItems: database.prepare(`
    SELECT ${itemColumns}
    FROM icd_items
    WHERE id > ? AND id < ?
    ORDER BY id
    LIMIT ? OFFSET ?
  `),
  item: database.prepare(`
    SELECT ${itemColumns}
    FROM icd_items
    WHERE id = ?
  `),
  searchCount: database.prepare(`
    SELECT COUNT(*) AS count
    FROM icd_items
    WHERE code LIKE ? ESCAPE '\\' COLLATE NOCASE
       OR name LIKE ? ESCAPE '\\'
  `),
  search: database.prepare(`
    SELECT ${itemColumns}
    FROM icd_items
    WHERE code LIKE ? ESCAPE '\\' COLLATE NOCASE
       OR name LIKE ? ESCAPE '\\'
    ORDER BY
      CASE
        WHEN code = ? COLLATE NOCASE THEN 0
        WHEN code LIKE ? ESCAPE '\\' COLLATE NOCASE THEN 1
        WHEN name = ? THEN 2
        ELSE 3
      END,
      id
    LIMIT ? OFFSET ?
  `),
}

function parseInteger(value, fallback, minimum, maximum) {
  const parsed = Number.parseInt(value, 10)
  if (!Number.isFinite(parsed)) return fallback
  return Math.min(Math.max(parsed, minimum), maximum)
}

function escapeLike(value) {
  return value.replace(/[\\%_]/g, '\\$&')
}

app.use('/api', (_request, response, next) => {
  response.set('Cache-Control', 'no-store')
  next()
})

app.get('/api/health', (_request, response) => {
  response.json({ ok: true })
})

app.get('/api/meta', (_request, response) => {
  const meta = Object.fromEntries(
    statements.meta.all().map(({ key, value }) => [key, JSON.parse(value)]),
  )
  response.json(meta)
})

app.get('/api/tree', (_request, response) => {
  response.json({ nodes: statements.tree.all() })
})

app.get('/api/sections/:id/items', (request, response) => {
  const id = parseInteger(request.params.id, 0, 1, Number.MAX_SAFE_INTEGER)
  const offset = parseInteger(request.query.offset, 0, 0, 100_000)
  const limit = parseInteger(request.query.limit, 120, 20, 200)
  const section = statements.section.get(id)

  if (!section) {
    return response.status(404).json({ message: '未找到对应的章或目录节点' })
  }

  const total = Math.max(0, section.endId - section.id - 1)
  const items = statements.sectionItems.all(section.id, section.endId, limit, offset)
  response.json({ section, items, total, offset, limit })
})

app.get('/api/items/:id', (request, response) => {
  const id = parseInteger(request.params.id, 0, 1, Number.MAX_SAFE_INTEGER)
  const item = statements.item.get(id)
  if (!item) return response.status(404).json({ message: '未找到对应编码' })
  response.json({ item })
})

app.get('/api/search', (request, response) => {
  const query = String(request.query.q || '').trim().slice(0, 80)
  const offset = parseInteger(request.query.offset, 0, 0, 100_000)
  const limit = parseInteger(request.query.limit, 80, 20, 200)

  if (!query) return response.json({ query, items: [], total: 0, offset, limit })

  const escaped = escapeLike(query)
  const contains = `%${escaped}%`
  const prefix = `${escaped}%`
  const total = statements.searchCount.get(contains, contains).count
  const items = statements.search.all(
    contains,
    contains,
    query,
    prefix,
    query,
    limit,
    offset,
  )
  response.json({ query, items, total, offset, limit })
})

app.use('/api', (request, response) => {
  response.status(404).json({ message: `接口不存在：${request.method} ${request.path}` })
})

if (existsSync(distDirectory)) {
  app.use(
    express.static(distDirectory, {
      etag: true,
      index: false,
      maxAge: '1h',
      setHeaders(response, filePath) {
        if (filePath.includes(`${join('dist', 'assets')}`)) {
          response.setHeader('Cache-Control', 'public, max-age=31536000, immutable')
        }
      },
    }),
  )

  app.use((request, response, next) => {
    if (request.method !== 'GET' || request.path.startsWith('/api/')) return next()
    response.sendFile(join(distDirectory, 'index.html'))
  })
}

app.use((error, _request, response, _next) => {
  console.error(error)
  response.status(500).json({ message: '服务器处理请求时发生错误' })
})

if (!process.env.VERCEL) {
  const server = app.listen(port, '0.0.0.0', () => {
    console.log(`ICD-11 查询服务已启动：http://localhost:${port}`)
  })

  function shutdown() {
    server.close(() => {
      database.close()
      process.exit(0)
    })
  }

  process.on('SIGINT', shutdown)
  process.on('SIGTERM', shutdown)
}

export default app
