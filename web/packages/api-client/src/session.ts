/**
 * 统一登录态存储：教师端与学生端共用一套键，后续合并为单端无需迁移。
 * 旧版按端隔离的键（ejqw.teacher.* / ejqw.student.*）首次读取时自动迁移并清理。
 */

export const SESSION_TOKEN_KEY = "ejqw.token";
export const SESSION_USER_KEY = "ejqw.user";
export const SESSION_EXPIRES_KEY = "ejqw.expires_at";

const LEGACY_SESSION_KEYS = [
  ["ejqw.teacher.token", "ejqw.teacher.user", "ejqw.teacher.expires_at"],
  ["ejqw.student.token", "ejqw.student.user", "ejqw.student.expires_at"],
] as const;

function migrateLegacySession(): void {
  if (!localStorage.getItem(SESSION_TOKEN_KEY)) {
    for (const [tokenKey, userKey, expiresKey] of LEGACY_SESSION_KEYS) {
      const token = localStorage.getItem(tokenKey);
      if (!token) continue;
      localStorage.setItem(SESSION_TOKEN_KEY, token);
      const user = localStorage.getItem(userKey);
      if (user) localStorage.setItem(SESSION_USER_KEY, user);
      const expires = localStorage.getItem(expiresKey);
      if (expires) localStorage.setItem(SESSION_EXPIRES_KEY, expires);
      break;
    }
  }
  for (const [tokenKey, userKey, expiresKey] of LEGACY_SESSION_KEYS) {
    localStorage.removeItem(tokenKey);
    localStorage.removeItem(userKey);
    localStorage.removeItem(expiresKey);
  }
}

export function readToken(): string | null {
  migrateLegacySession();
  return localStorage.getItem(SESSION_TOKEN_KEY);
}

export function readExpiresAt(): number {
  migrateLegacySession();
  return Number(localStorage.getItem(SESSION_EXPIRES_KEY) ?? 0);
}

export function readStoredUser<T>(): T | null {
  migrateLegacySession();
  const raw = localStorage.getItem(SESSION_USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function writeSession(token: string, expiresAt: number, user: unknown): void {
  localStorage.setItem(SESSION_TOKEN_KEY, token);
  localStorage.setItem(SESSION_USER_KEY, JSON.stringify(user));
  localStorage.setItem(SESSION_EXPIRES_KEY, String(expiresAt));
}

export function clearSessionStorage(): void {
  localStorage.removeItem(SESSION_TOKEN_KEY);
  localStorage.removeItem(SESSION_USER_KEY);
  localStorage.removeItem(SESSION_EXPIRES_KEY);
}
