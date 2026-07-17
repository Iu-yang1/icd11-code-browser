<script setup>
import { computed } from 'vue'

const props = defineProps({
  text: { type: String, default: '' },
  query: { type: String, default: '' },
})

const segments = computed(() => {
  const source = props.text || ''
  const query = props.query.trim()
  if (!query) return [{ text: source, matched: false }]

  const lowerSource = source.toLocaleLowerCase()
  const lowerQuery = query.toLocaleLowerCase()
  const parts = []
  let cursor = 0

  while (cursor < source.length) {
    const index = lowerSource.indexOf(lowerQuery, cursor)
    if (index === -1) {
      parts.push({ text: source.slice(cursor), matched: false })
      break
    }
    if (index > cursor) parts.push({ text: source.slice(cursor, index), matched: false })
    parts.push({ text: source.slice(index, index + query.length), matched: true })
    cursor = index + query.length
  }

  return parts.length ? parts : [{ text: source, matched: false }]
})
</script>

<template>
  <template v-for="(segment, index) in segments" :key="index">
    <mark v-if="segment.matched">{{ segment.text }}</mark>
    <template v-else>{{ segment.text }}</template>
  </template>
</template>
