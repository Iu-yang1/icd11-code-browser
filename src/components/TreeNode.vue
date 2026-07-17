<script setup>
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({
  node: { type: Object, required: true },
  expandedIds: { type: Set, required: true },
  activeId: { type: Number, default: null },
})

const emit = defineEmits(['select', 'toggle'])

const expanded = computed(() => props.expandedIds.has(props.node.id))
const hasChildren = computed(() => props.node.children?.length > 0)
const displayCode = computed(() => props.node.code.replace(/^L\d+-/, ''))

function selectNode() {
  emit('select', props.node)
}
</script>

<template>
  <li class="tree-node">
    <div
      class="tree-row"
      :class="{ active: node.id === activeId }"
      :style="{ '--tree-level': node.level }"
    >
      <button
        v-if="hasChildren"
        class="tree-toggle"
        type="button"
        :aria-label="expanded ? '收起目录' : '展开目录'"
        :aria-expanded="expanded"
        @click.stop="emit('toggle', node)"
      >
        <AppIcon name="chevron" :size="13" :class="{ rotated: expanded }" />
      </button>
      <span v-else class="tree-toggle-placeholder" />

      <button class="tree-label" type="button" @click="selectNode">
        <AppIcon name="folder" :size="17" class="tree-folder" />
        <span v-if="displayCode" class="tree-code">{{ displayCode }}</span>
        <span class="tree-name">{{ node.name }}</span>
      </button>
    </div>

    <ul v-if="hasChildren && expanded" class="tree-children">
      <TreeNode
        v-for="child in node.children"
        :key="child.id"
        :node="child"
        :expanded-ids="expandedIds"
        :active-id="activeId"
        @select="emit('select', $event)"
        @toggle="emit('toggle', $event)"
      />
    </ul>
  </li>
</template>
