<script setup lang="ts">
import { computed } from "vue";

import { parseInlineMarkdown } from "@/utils/markdown";

const props = defineProps<{ content: string }>();
const tokens = computed(() => parseInlineMarkdown(props.content));
</script>

<template>
  <template v-for="(token, index) in tokens" :key="`${index}-${token.type}`">
    <strong v-if="token.type === 'strong'">{{ token.content }}</strong>
    <em v-else-if="token.type === 'emphasis'">{{ token.content }}</em>
    <code v-else-if="token.type === 'code'">{{ token.content }}</code>
    <a
      v-else-if="token.type === 'link'"
      :href="token.href"
      target="_blank"
      rel="noopener noreferrer"
    >{{ token.content }}</a>
    <br v-else-if="token.type === 'break'">
    <template v-else>{{ token.content }}</template>
  </template>
</template>
