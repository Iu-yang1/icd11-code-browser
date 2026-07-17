<script setup>
import { computed, onMounted, ref } from 'vue'
import AppIcon from './components/AppIcon.vue'
import CodeRow from './components/CodeRow.vue'
import HighlightedText from './components/HighlightedText.vue'
import TreeNode from './components/TreeNode.vue'

const PAGE_SIZE = 120
const SEARCH_PAGE_SIZE = 80

const meta = ref(null)
const treeRoots = ref([])
const nodeMap = new Map()
const expandedIds = ref(new Set())
const activeNode = ref(null)
const activeItem = ref(null)
const lastNode = ref(null)
const items = ref([])
const searchResults = ref([])
const searchTotal = ref(0)
const total = ref(0)
const inputQuery = ref('')
const activeQuery = ref('')
const viewMode = ref('node')
const loadingApp = ref(true)
const loadingContent = ref(false)
const appError = ref('')
const contentError = ref('')
const detailPanel = ref(null)
let requestSequence = 0

const numberFormatter = new Intl.NumberFormat('zh-CN')

const formattedItemCount = computed(() =>
  meta.value ? numberFormatter.format(meta.value.itemCount) : '—',
)
const loadedAll = computed(() => items.value.length >= total.value)
const activeTreeId = computed(() => activeNode.value?.id ?? null)
const detailBaseLevel = computed(() => {
  if (viewMode.value === 'node') return activeNode.value?.level ?? 0
  return 0
})

const titleInfo = computed(() => {
  if (viewMode.value === 'search') {
    return {
      eyebrow: '全库搜索',
      title: `“${activeQuery.value}” 的搜索结果`,
      description: `找到 ${numberFormatter.format(total.value)} 条匹配记录`,
    }
  }
  if (viewMode.value === 'item' && activeItem.value) {
    return {
      eyebrow: activeItem.value.code || '目录条目',
      title: activeItem.value.name,
      description: activeItem.value.code ? 'ICD-11 编码条目' : 'ICD-11 分类条目',
    }
  }
  const node = activeNode.value
  return {
    eyebrow: node?.code?.replace(/^L\d+-/, '') || 'ICD-11',
    title: node?.name || '中文编码查询',
    description: node
      ? `本节包含 ${numberFormatter.format(total.value)} 条编码与分类条目`
      : '正在载入编码目录',
  }
})

const breadcrumbs = computed(() => {
  if (viewMode.value === 'search') return [{ id: 'search', name: '搜索结果' }]
  const target = viewMode.value === 'item' ? activeItem.value : activeNode.value
  if (!target) return []

  const chain = []
  let node = target.kind === 'chapter' || target.kind === 'group'
    ? nodeMap.get(target.id)
    : nodeMap.get(target.parentId) || nodeMap.get(target.chapterId)
  while (node) {
    chain.unshift(node)
    node = node.parentId ? nodeMap.get(node.parentId) : null
  }
  if (viewMode.value === 'item') chain.push({ id: `item-${target.id}`, name: target.code || target.name })
  return chain
})

function buildTree(flatNodes) {
  nodeMap.clear()
  for (const source of flatNodes) nodeMap.set(source.id, { ...source, children: [] })

  const roots = []
  for (const node of nodeMap.values()) {
    const parent = node.parentId ? nodeMap.get(node.parentId) : null
    if (parent) parent.children.push(node)
    else roots.push(node)
  }
  treeRoots.value = roots
}

async function requestJson(url) {
  const response = await fetch(url, { headers: { Accept: 'application/json' } })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(body.message || `请求失败（${response.status}）`)
  return body
}

function scrollDetailsToTop() {
  requestAnimationFrame(() => detailPanel.value?.scrollTo({ top: 0, behavior: 'smooth' }))
}

function revealNodePath(node) {
  const nextExpanded = new Set(expandedIds.value)
  let current = node
  while (current) {
    if (current.children?.length) nextExpanded.add(current.id)
    current = current.parentId ? nodeMap.get(current.parentId) : null
  }
  expandedIds.value = nextExpanded
}

async function selectNode(node, initial = false) {
  const sequence = ++requestSequence
  activeNode.value = node
  lastNode.value = node
  activeItem.value = null
  activeQuery.value = ''
  inputQuery.value = ''
  searchResults.value = []
  searchTotal.value = 0
  viewMode.value = 'node'
  contentError.value = ''
  loadingContent.value = true
  items.value = []
  total.value = 0
  revealNodePath(node)
  if (!initial) scrollDetailsToTop()

  try {
    const data = await requestJson(`/api/sections/${node.id}/items?offset=0&limit=${PAGE_SIZE}`)
    if (sequence !== requestSequence) return
    items.value = data.items
    total.value = data.total
  } catch (error) {
    if (sequence === requestSequence) contentError.value = error.message
  } finally {
    if (sequence === requestSequence) loadingContent.value = false
  }
}

function toggleNode(node) {
  const nextExpanded = new Set(expandedIds.value)
  if (nextExpanded.has(node.id)) nextExpanded.delete(node.id)
  else nextExpanded.add(node.id)
  expandedIds.value = nextExpanded
}

async function search(append = false) {
  const query = (append ? activeQuery.value : inputQuery.value).trim()
  if (!query) {
    clearSearch()
    return
  }

  const sequence = ++requestSequence
  const offset = append ? searchResults.value.length : 0
  if (!append) {
    activeQuery.value = query
    activeItem.value = null
    viewMode.value = 'search'
    items.value = []
    searchResults.value = []
    searchTotal.value = 0
    total.value = 0
    scrollDetailsToTop()
  }
  contentError.value = ''
  loadingContent.value = true

  try {
    const data = await requestJson(
      `/api/search?q=${encodeURIComponent(query)}&offset=${offset}&limit=${SEARCH_PAGE_SIZE}`,
    )
    if (sequence !== requestSequence) return
    searchResults.value = append ? [...searchResults.value, ...data.items] : data.items
    items.value = searchResults.value
    searchTotal.value = data.total
    total.value = data.total
  } catch (error) {
    if (sequence === requestSequence) contentError.value = error.message
  } finally {
    if (sequence === requestSequence) loadingContent.value = false
  }
}

function clearSearch() {
  inputQuery.value = ''
  activeQuery.value = ''
  searchResults.value = []
  searchTotal.value = 0
  const target = lastNode.value || treeRoots.value[0]
  if (target) selectNode(target)
}

function selectItem(item) {
  activeItem.value = item
  viewMode.value = 'item'
  const parent = nodeMap.get(item.parentId) || nodeMap.get(item.chapterId)
  if (parent) {
    activeNode.value = parent
    revealNodePath(parent)
  }
  items.value = [item]
  total.value = 1
  scrollDetailsToTop()
}

async function loadMore() {
  if (loadingContent.value || loadedAll.value) return
  if (viewMode.value === 'search') {
    await search(true)
    return
  }
  if (viewMode.value !== 'node' || !activeNode.value) return

  const sequence = ++requestSequence
  loadingContent.value = true
  contentError.value = ''
  try {
    const data = await requestJson(
      `/api/sections/${activeNode.value.id}/items?offset=${items.value.length}&limit=${PAGE_SIZE}`,
    )
    if (sequence !== requestSequence) return
    items.value = [...items.value, ...data.items]
  } catch (error) {
    if (sequence === requestSequence) contentError.value = error.message
  } finally {
    if (sequence === requestSequence) loadingContent.value = false
  }
}

function selectBreadcrumb(crumb) {
  const node = nodeMap.get(crumb.id)
  if (node) selectNode(node)
}

onMounted(async () => {
  try {
    const [metaData, treeData] = await Promise.all([
      requestJson('/api/meta'),
      requestJson('/api/tree'),
    ])
    meta.value = metaData
    buildTree(treeData.nodes)
    const firstChapter = treeRoots.value[0]
    if (firstChapter) {
      expandedIds.value = new Set([firstChapter.id])
      await selectNode(firstChapter, true)
    }
  } catch (error) {
    appError.value = error.message
  } finally {
    loadingApp.value = false
  }
})
</script>

<template>
  <main class="app-frame">
    <section class="app-shell">
      <header class="topbar">
        <div class="brand">
          <div class="brand-mark" aria-hidden="true">11</div>
          <div>
            <div class="brand-title">ICD-11 中文编码查询</div>
            <div class="brand-subtitle">MMS 简明编码列表</div>
          </div>
        </div>
        <div class="dataset-summary" aria-label="数据集摘要">
          <span><AppIcon name="database" :size="15" /> {{ formattedItemCount }} 条数据</span>
        </div>
      </header>

      <div v-if="loadingApp" class="startup-state">
        <div class="loader" />
        <p>正在连接 ICD 编码库…</p>
      </div>

      <div v-else-if="appError" class="startup-state error-state">
        <div class="error-icon">!</div>
        <h1>暂时无法载入编码库</h1>
        <p>{{ appError }}</p>
        <p class="error-hint">请确认后端服务已启动，并已运行 npm run data:build。</p>
      </div>

      <div v-else class="workspace">
        <aside class="navigation-panel" aria-label="ICD 编码目录">
          <form class="search-box" role="search" @submit.prevent="search(false)">
            <div class="search-input-wrap">
              <AppIcon name="search" :size="19" class="search-input-icon" />
              <input
                v-model="inputQuery"
                type="search"
                maxlength="80"
                placeholder="输入编码或疾病名称"
                aria-label="输入编码或疾病名称"
                @keydown.esc="clearSearch"
              />
              <button
                v-if="inputQuery"
                class="clear-search"
                type="button"
                aria-label="清空搜索"
                @click="clearSearch"
              >
                <AppIcon name="close" :size="15" />
              </button>
            </div>
            <button class="search-button" type="submit">
              <AppIcon name="search" :size="18" />
              <span>查询</span>
            </button>
          </form>

          <div class="navigation-heading">
            <template v-if="viewMode === 'search' || activeQuery">
              <div>
                <strong>搜索结果</strong>
                <span>共 {{ numberFormatter.format(searchTotal) }} 条</span>
              </div>
              <button type="button" @click="clearSearch">返回目录</button>
            </template>
            <template v-else>
              <div>
                <strong>编码目录</strong>
                <span>{{ meta.chapterCount }} 章 · {{ meta.groupCount }} 个分类节点</span>
              </div>
            </template>
          </div>

          <div class="navigation-scroll">
            <div v-if="viewMode === 'search' || activeQuery" class="search-result-list">
              <button
                v-for="item in searchResults"
                :key="item.id"
                class="search-result"
                :class="{ active: activeItem?.id === item.id }"
                type="button"
                @click="selectItem(item)"
              >
                <span class="result-code">
                  <HighlightedText :text="item.code || '分类'" :query="activeQuery" />
                </span>
                <span class="result-name">
                  <HighlightedText :text="item.name" :query="activeQuery" />
                </span>
              </button>
              <p v-if="!loadingContent && !searchResults.length" class="empty-navigation">未找到匹配记录</p>
            </div>

            <ul v-else class="tree-root">
              <TreeNode
                v-for="node in treeRoots"
                :key="node.id"
                :node="node"
                :expanded-ids="expandedIds"
                :active-id="activeTreeId"
                @select="selectNode"
                @toggle="toggleNode"
              />
            </ul>
          </div>
        </aside>

        <section ref="detailPanel" class="detail-panel" aria-live="polite">
          <div class="detail-content">
            <nav class="breadcrumbs" aria-label="当前位置">
              <button
                v-for="(crumb, index) in breadcrumbs"
                :key="crumb.id"
                type="button"
                :disabled="!nodeMap.has(crumb.id)"
                @click="selectBreadcrumb(crumb)"
              >
                {{ crumb.name }}<span v-if="index < breadcrumbs.length - 1">/</span>
              </button>
            </nav>

            <header class="detail-header">
              <div class="detail-title-block">
                <span class="detail-eyebrow">{{ titleInfo.eyebrow }}</span>
                <h1>{{ titleInfo.title }}</h1>
                <p>{{ titleInfo.description }}</p>
              </div>
              <div v-if="viewMode !== 'item'" class="detail-count">
                <strong>{{ numberFormatter.format(total) }}</strong>
                <span>条目</span>
              </div>
            </header>

            <div v-if="contentError" class="content-error">
              <span>!</span>
              {{ contentError }}
            </div>

            <div v-if="loadingContent && !items.length" class="skeleton-list" aria-label="正在载入">
              <div v-for="index in 8" :key="index" class="skeleton-row">
                <span />
                <i />
              </div>
            </div>

            <div v-else-if="!items.length" class="empty-detail">
              <AppIcon name="search" :size="34" />
              <h2>没有找到相关编码</h2>
              <p>请尝试缩短关键词，或改用编码进行查询。</p>
            </div>

            <div v-else class="code-list">
              <CodeRow
                v-for="item in items"
                :key="item.id"
                :item="item"
                :base-level="detailBaseLevel"
                :query="activeQuery"
                @select="selectItem"
              />
            </div>

            <div v-if="items.length && viewMode !== 'item'" class="load-more-wrap">
              <button v-if="!loadedAll" type="button" :disabled="loadingContent" @click="loadMore">
                <span v-if="loadingContent" class="mini-loader" />
                {{ loadingContent ? '正在载入…' : `继续显示（已显示 ${items.length} / ${numberFormatter.format(total)}）` }}
              </button>
              <p v-else>已显示全部 {{ numberFormatter.format(total) }} 条记录</p>
            </div>
          </div>

          <button
            class="back-to-top"
            type="button"
            aria-label="返回顶部"
            @click="detailPanel?.scrollTo({ top: 0, behavior: 'smooth' })"
          >
            <AppIcon name="arrow-up" :size="18" />
          </button>
        </section>
      </div>
    </section>
  </main>
</template>
