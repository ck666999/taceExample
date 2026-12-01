# E 教千问 · 前端工程

pnpm workspace，两个应用 + 一个共享包。

```
web/
├── pnpm-workspace.yaml
├── package.json                  # 统一脚本与代码生成
├── apps/
│   ├── teacher/                  # 教师端：Vue 3 + Element Plus
│   │   ├── index.html
│   │   ├── vite.config.ts        # 5173，/api 代理到 8000
│   │   └── src/{main.ts,App.vue}
│   └── student/                  # 学生端：Vue 3 + Vant
│       ├── index.html
│       ├── vite.config.ts        # 5174
│       └── src/{main.ts,App.vue}
└── packages/
    └── api-client/               # 统一请求层与类型
        └── src/{index.ts,client.ts,types.ts}
```

## 启动

```
cd web
pnpm install
pnpm dev:teacher   # http://localhost:5173
pnpm dev:student   # http://localhost:5174
```

后端默认 `http://127.0.0.1:8000`，两端的 `/api` 已配置代理。

## 接口类型与客户端

- `packages/api-client/src/types.ts`：手写维护的核心类型，与 `docs/openapi.yaml` 对齐。
- `packages/api-client/src/client.ts`：统一请求封装（鉴权头、幂等键、错误码、SSE 流解析）。
- 完整类型生成：`pnpm gen:api`（由 `docs/openapi.yaml` 生成 `schema.d.ts`）。

## 约定

1. 业务组件不直接 `fetch`，统一走 `@ejqw/api-client`。
2. 教师端与学生端不共享页面组件，只共享 `api-client` 与工具函数。
3. 登录后调用一次 `configureApi({ getToken })` 注入 token 读取方式。
4. 收到 `blocked` 事件必须立即清空或遮蔽已渲染内容。
