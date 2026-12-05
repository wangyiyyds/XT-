<script setup lang="ts">
import { computed } from "vue";

import MarkdownInline from "@/components/MarkdownInline.vue";
import { parseMarkdownBlocks } from "@/utils/markdown";

const props = defineProps<{ content: string }>();
const blocks = computed(() => parseMarkdownBlocks(props.content));
</script>

<template>
  <div class="markdown-message">
    <template v-for="(block, blockIndex) in blocks" :key="blockIndex">
      <component
        :is="`h${block.level}`"
        v-if="block.type === 'heading'"
        :class="`markdown-heading level-${block.level}`"
      >
        <MarkdownInline :content="block.content" />
      </component>
      <p v-else-if="block.type === 'paragraph'">
        <MarkdownInline :content="block.content" />
      </p>
      <blockquote v-else-if="block.type === 'quote'">
        <MarkdownInline :content="block.content" />
      </blockquote>
      <ol v-else-if="block.type === 'list' && block.ordered">
        <li v-for="(item, itemIndex) in block.items" :key="itemIndex">
          <MarkdownInline :content="item" />
        </li>
      </ol>
      <ul v-else-if="block.type === 'list'">
        <li v-for="(item, itemIndex) in block.items" :key="itemIndex">
          <MarkdownInline :content="item" />
        </li>
      </ul>
      <pre v-else-if="block.type === 'code'"><code>{{ block.content }}</code></pre>
      <hr v-else>
    </template>
  </div>
</template>

<style scoped>
.markdown-message {
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 14px;
  line-height: 1.75;
}

.markdown-message :is(h1, h2, h3, h4, h5, h6) {
  margin: 18px 0 8px;
  color: var(--zy-color-ink);
  line-height: 1.45;
}

.markdown-message :is(h1, h2):first-child,
.markdown-message :is(h3, h4, h5, h6):first-child {
  margin-top: 0;
}

.markdown-message h1 { font-size: 19px; }
.markdown-message h2 { font-size: 18px; }
.markdown-message h3 { font-size: 16px; }
.markdown-message :is(h4, h5, h6) { font-size: 14px; }

.markdown-message p {
  margin: 0 0 12px;
  white-space: normal;
}

.markdown-message p:last-child { margin-bottom: 0; }

.markdown-message :is(ul, ol) {
  margin: 8px 0 14px;
  padding-left: 22px;
}

.markdown-message li { margin: 5px 0; }

.markdown-message blockquote {
  margin: 10px 0;
  padding: 8px 12px;
  border-left: 3px solid var(--zy-color-brand);
  border-radius: 0 8px 8px 0;
  background: var(--zy-color-brand-soft);
}

.markdown-message pre {
  max-width: 100%;
  margin: 10px 0;
  padding: 10px 12px;
  overflow-x: auto;
  border-radius: 8px;
  background: var(--zy-color-ink);
  color: #fff;
  white-space: pre;
}

.markdown-message :not(pre) > code {
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--zy-color-surface-2);
  font-size: 0.92em;
}

.markdown-message a {
  color: var(--zy-color-brand);
  text-decoration: underline;
  text-underline-offset: 2px;
}

.markdown-message hr {
  margin: 14px 0;
  border: 0;
  border-top: 1px solid var(--zy-color-line);
}
</style>
