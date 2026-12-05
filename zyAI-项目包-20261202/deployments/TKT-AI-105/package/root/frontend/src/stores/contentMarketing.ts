import axios from "axios";
import { ref } from "vue";
import { defineStore } from "pinia";

import {
  getDailyContentTask,
  listContentPlaybooks,
  listMatrixIdentities,
} from "@/api/contentMarketing";
import { api } from "@/api/client";
import { errorMessage } from "@/api/client";
import {
  MATRIX_RESULT_GATE,
  type AsyncResource,
  type ContentPlaybook,
  type DailyContentTask,
  type MatrixIdentity,
} from "@/types/contentMarketing";
import type { KnowledgeBaseSummary, ListResponse } from "@/types/api";

function failedResource<T>(error: unknown, data: T | null, fallback: string): AsyncResource<T> {
  const message = errorMessage(error, fallback);
  if (axios.isAxiosError(error) && [401, 403].includes(error.response?.status ?? 0)) {
    return { status: "forbidden", data: null, error: message };
  }
  return { status: "failed", data, error: message };
}

export const useContentMarketingStore = defineStore("content-marketing", () => {
  const playbooks = ref<AsyncResource<ContentPlaybook[]>>({
    status: "idle",
    data: null,
    error: null,
  });
  const identities = ref<AsyncResource<MatrixIdentity[]>>({
    status: "idle",
    data: null,
    error: null,
  });
  const knowledgeBases = ref<AsyncResource<KnowledgeBaseSummary[]>>({
    status: "idle",
    data: null,
    error: null,
  });
  const task = ref<AsyncResource<DailyContentTask>>({ status: "idle", data: null, error: null });
  let taskRequest = 0;

  async function loadPlaybooks() {
    const previous = playbooks.value.data;
    playbooks.value = { status: "loading", data: previous, error: null };
    try {
      const { items } = await listContentPlaybooks();
      playbooks.value = {
        status: items.length ? "ready" : "empty",
        data: items,
        error: null,
      };
    } catch (error) {
      playbooks.value = failedResource(error, previous, "创作规则加载失败");
    }
  }

  async function loadIdentities() {
    const previous = identities.value.data;
    identities.value = { status: "loading", data: previous, error: null };
    try {
      const { items } = await listMatrixIdentities();
      identities.value = {
        status: items.length ? "ready" : "empty",
        data: items,
        error: null,
      };
    } catch (error) {
      identities.value = failedResource(error, previous, "矩阵身份加载失败");
    }
  }

  async function loadDefinitions() {
    await Promise.all([loadPlaybooks(), loadIdentities(), loadKnowledgeBases()]);
  }

  async function loadKnowledgeBases() {
    const previous = knowledgeBases.value.data;
    knowledgeBases.value = { status: "loading", data: previous, error: null };
    try {
      const { data } = await api.get<ListResponse<KnowledgeBaseSummary>>("/knowledge-bases");
      knowledgeBases.value = {
        status: data.items.length ? "ready" : "empty",
        data: data.items,
        error: null,
      };
    } catch (error) {
      knowledgeBases.value = failedResource(error, previous, "知识库加载失败");
    }
  }

  async function loadTask(taskId: number) {
    const request = ++taskRequest;
    const previous = task.value.data?.id === taskId ? task.value.data : null;
    task.value = { status: "loading", data: previous, error: null };
    try {
      const data = await getDailyContentTask(taskId);
      if (request === taskRequest) task.value = { status: "ready", data, error: null };
    } catch (error) {
      if (request === taskRequest) task.value = failedResource(error, previous, "任务读取失败");
    }
  }

  function acceptTask(data: DailyContentTask) {
    taskRequest += 1;
    task.value = { status: "ready", data, error: null };
  }

  return {
    playbooks,
    identities,
    knowledgeBases,
    task,
    resultGate: MATRIX_RESULT_GATE,
    loadPlaybooks,
    loadIdentities,
    loadDefinitions,
    loadKnowledgeBases,
    loadTask,
    acceptTask,
  };
});
