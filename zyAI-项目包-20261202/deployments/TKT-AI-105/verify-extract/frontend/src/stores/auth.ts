import { computed, ref } from "vue";
import { defineStore } from "pinia";
import { api, getAccessToken, setAccessToken } from "@/api/client";
import type { TokenResponse, User } from "@/types/api";

export const useAuthStore = defineStore("auth", () => {
  const user = ref<User | null>(null);
  const initialized = ref(false);
  const isAuthenticated = computed(() => Boolean(user.value && getAccessToken()));

  function applySession(response: TokenResponse) {
    setAccessToken(response.access_token);
    user.value = response.user;
  }

  async function login(phone: string, password: string) {
    const { data } = await api.post<TokenResponse>("/auth/login", { phone, password });
    applySession(data);
  }

  async function register(payload: {
    phone: string;
    password: string;
    code: string;
    nickname: string;
    privacy_agreed: boolean;
  }) {
    const { data } = await api.post<TokenResponse>("/auth/register", payload);
    applySession(data);
  }

  async function restore() {
    if (initialized.value) return;
    try {
      if (!getAccessToken()) {
        const { data } = await api.post<TokenResponse>("/auth/refresh");
        applySession(data);
      }
      const { data } = await api.get<User>("/auth/me");
      user.value = data;
    } catch {
      setAccessToken(null);
      user.value = null;
    } finally {
      initialized.value = true;
    }
  }

  async function logout() {
    try {
      await api.post("/auth/logout");
    } finally {
      setAccessToken(null);
      user.value = null;
    }
  }

  window.addEventListener("auth:expired", () => {
    user.value = null;
  });

  return {
    user,
    initialized,
    isAuthenticated,
    login,
    register,
    restore,
    logout,
  };
});
