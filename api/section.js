import app from '../server/index.js'

export default function sectionHandler(request, response) {
  const id = String(request.query.id || '').trim()
  if (!/^\d+$/.test(id)) {
    return response.status(400).json({ message: '无效的目录节点 ID' })
  }

  const offset = String(request.query.offset || '0')
  const limit = String(request.query.limit || '120')
  request.url = `/api/sections/${encodeURIComponent(id)}/items?offset=${encodeURIComponent(offset)}&limit=${encodeURIComponent(limit)}`
  return app(request, response)
}
