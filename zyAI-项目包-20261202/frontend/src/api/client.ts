import axios, { AxiosError, type InternalAxiosRequestConfig } from "axios";

const TOKEN_KEY = "zhiying_access_token";

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "/api/v1",
  timeout: 20_000,
  withCredentials: true,
});

let refreshing: Promise<string> | null = null;

export function getAccessToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setAccessToken(token: string | null): void {
  if (token) {
    sessionStorage.setItem(TOKEN_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_KEY);
  }
}

api.interceptors.request.use((config) => {
  const token = getAccessToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
    const detail = (error.response?.data as { detail?: { code?: string } } | undefined)?.detail;
    if (error.response?.status === 409 && detail?.code === "persona_required") {
      window.dispatchEvent(new CustomEvent("persona:required"));
    }
    const isAuthEndpoint = config?.url?.includes("/auth/refresh");
    if (error.response?.status !== 401 || !config || config._retried || isAuthEndpoint) {
      return Promise.reject(error);
    }

    config._retried = true;
    refreshing ??= api
      .post("/auth/refresh")
      .then((response) => {
        const token = response.data.access_token as string;
        setAccessToken(token);
        return token;
      })
      .finally(() => {
        refreshing = null;
      });

    try {
      const token = await refreshing;
      config.headers.Authorization = `Bearer ${token}`;
      return api.request(config);
    } catch {
      setAccessToken(null);
      window.dispatchEvent(new CustomEvent("auth:expired"));
      return Promise.reject(error);
    }
  },
);

export function errorMessage(error: unknown, fallback = "操作失败，请稍后重试"): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && "message" in detail) {
      return String(detail.message);
    }
    if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
    if (error.code === "ECONNABORTED") return "请求超时，请检查网络后重试";
  }
  return fallback;
}
