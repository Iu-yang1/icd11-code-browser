<script setup>
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'
import HighlightedText from './HighlightedText.vue'

const props = defineProps({
  item: { type: Object, required: true },
  baseLevel: { type: Number, default: 0 },
  query: { type: String, default: '' },
})

defineEmits(['select'])

const depth = computed(() => Math.max(0, Math.min(3, props.item.level - props.baseLevel - 1)))
const displayCode = computed(() => props.item.code.replace(/^L\d+-/, ''))
</script>

<template>
  <article
    class="code-row"
    :class="[`kind-${item.kind}`, { 'is-category': !item.valid }]"
    :style="{ '--depth': depth }"
  >
    <template v-if="item.kind === 'group'">
      <div class="group-heading">
        <span class="group-code">{{ displayCode }}</span>
        <h2><HighlightedText :text="item.name" :query="query" /></h2>
      </div>
    </template>

    <template v-else-if="item.kind === 'label'">
      <div class="label-heading">
        <span class="label-sign"><AppIcon name="chevron" :size="13" /></span>
        <h3><HighlightedText :text="item.name" :query="query" /></h3>
      </div>
    </template>

    <template v-else>
      <span v-if="item.valid" class="entry-spacer" aria-hidden="true" />
      <span v-else class="category-marker" aria-hidden="true">+</span>

      <button class="code-entry" type="button" @click="$emit('select', item)">
        <span :class="item.valid ? 'leaf-code' : 'category-code'">
          <HighlightedText :text="displayCode" :query="query" />
        </span>
        <span class="code-name">
          <HighlightedText :text="item.name" :query="query" />
        </span>
      </button>
    </template>
  </article>
</template>
