import type { UserBrief } from "@ejqw/api-client";
import {
  api,
  clearSessionStorage,
  readExpiresAt,
  readStoredUser,
  readToken,
  writeSession,
} from "@ejqw/api-client";
import { defineStore } from "pinia";

export const useAuthStore = defineStore("auth", {
  state: () => ({
    token: readToken() ?? import.meta.env.VITE_DEV_TOKEN ?? null,
    user: readStoredUser<UserBrief>(),
    expiresAt: readExpiresAt(),
  }),
  getters: {
    isAuthenticated: (state) => Boolean(state.token),
    hasPermission: (state) => (permission: string) => {
      const permissions = state.user?.permissions ?? [];
      return permissions.includes("*") || permissions.includes(permission);
    },
  },
  actions: {
    setSession(token: string, expiresIn: number, user: UserBrief): void {
      this.token = token;
      this.user = user;
      this.expiresAt = Date.now() + expiresIn * 1000;
      writeSession(token, this.expiresAt, user);
    },
    clearSession(): void {
      this.token = null;
      this.user = null;
      this.expiresAt = 0;
      clearSessionStorage();
    },
    async login(account: string, password: string): Promise<void> {
      const data = await api.auth.login({ account, password });
      // 统一登录：不在登录动作里按端拒绝角色，跳转由调用方按角色决定
      this.setSession(data.access_token, data.expires_in, data.user);
    },
    async loadUser(): Promise<UserBrief | null> {
      if (!this.token) return null;
      const cached =
        this.user && this.expiresAt > Date.now() && (this.user.permissions?.length ?? 0) > 0;
      if (cached) return this.user;
      try {
        if (this.expiresAt && this.expiresAt <= Date.now()) {
          const data = await api.auth.refresh();
          this.setSession(data.access_token, data.expires_in, data.user);
          return data.user;
        }
        const user = await api.auth.me();
        this.user = user;
        writeSession(this.token, this.expiresAt, user);
        return user;
      } catch {
        this.clearSession();
        return null;
      }
    },
    logout(): void {
      this.clearSession();
    },
  },
});
