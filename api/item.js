import app from '../server/index.js'

export default function itemHandler(request, response) {
  const id = String(request.query.id || '').trim()
  if (!/^\d+$/.test(id)) {
    return response.status(400).json({ message: '无效的编码条目 ID' })
  }

  request.url = `/api/items/${encodeURIComponent(id)}`
  return app(request, response)
}
