# E 教千问 · 双端合并 + RBAC 方案（含接口权限矩阵初稿）

> 版本：v1.0（2026-12-01）
> 状态：方案待评审；附录 A 为接口权限矩阵**初稿**，需与产品/教研逐条确认后冻结。
> 依据：现有代码（Vue3 双应用、FastAPI 单后端、JWT + `require_roles`）、`docs/E教千问-系统现状说明.md`。
> 说明：本文不虚构需求；无法从代码确认的部分标为“待确认”。

---

## 1. 可行性结论

**结论：可行，建议合并，整体风险可控（中等偏低）。**

| # | 关键判断依据 | 代码依据 |
|---|---|---|
| 1 | 后端本来就是“单后端、双前端”，学生端/教师端共用 `/api/v1`，无需合并服务 | `app/api/v1/router.py` |
| 2 | 鉴权底座已具备：JWT 含 `sub / tenant_id / roles[]`，已有 `Principal` 与 `require_roles` | `app/core/deps.py` |
| 3 | 角色口径统一：`sys_user.role_code` 与 JWT `roles` 均为 `ADMIN/TEACHER/STUDENT`，无需迁移数据 | `identity/models.py` |
| 4 | 前端同构：Vue3 + vue-router + pinia + pnpm workspace，页面组件可直接平移 | `web/apps/*`、`pnpm-workspace.yaml` |
| 5 | 当前前端权限很弱，合并后建立统一守卫反而更规范 | `teacher/router/index.ts`、`TeacherLayout.vue` |

**主要风险与应对**

| 风险 | 影响 | 应对 |
|---|---|---|
| 路由/菜单路径冲突（两端都有 `/xoe`、`/exams`） | 页面串台 | 路由命名空间：`/teacher/*`、`/student/*`、`/admin/*` |
| 登录态键不同（`ejqw.teacher.token` / `ejqw.student.token`） | 合并后老会话失效 | 统一为 `ejqw.token`，上线强制重登，旧键一次性清理 |
| Element Plus + Vant 双库同仓 | 首屏包变大 | 路由懒加载 + 按角色注册组件库 |
| 现有接口鉴权粒度粗（仅 16 处 `require_roles`） | 学生可直达教师接口 | 先做接口-权限矩阵审计，写接口与 admin 接口全覆盖 |
| 学生端移动体验回退 | 手机难用 | 单端双壳：教师桌面侧边栏、学生移动底栏 |
| 客户端校验不等于安全 | 藏菜单挡不住直接调接口 | 后端权限判定为准，前端仅体验层 |

---

## 2. 现状假设（保守，均有代码依据）

| 维度 | 现状 | 本方案假设 |
|---|---|---|
| 技术栈 | 前端 Vue3 + TS + Vite + pinia + vue-router；后端 FastAPI + SQLAlchemy 2 异步 | 不引入新框架，仅新增权限模块 |
| 登录体系 | `/auth/login` 返回 `access_token + expires_in + user`，JWT 含 `tenant_id`、`roles` | 保持账号密码登录，不做 SSO/OAuth |
| 角色模型 | 一个用户一个 `role_code`（单角色），JWT `roles` 是数组 | 一期按单角色设计，多角色留扩展位 |
| 权限粒度 | 仅角色级，无权限表、无菜单表 | 一期代码内角色→权限静态映射，二期再考虑入库可配 |
| 租户隔离 | 业务表均带 `tenant_id`，接口从 JWT 取租户过滤 | 合并后不变 |
| 数据范围 | 学生有 `grade_code / class_code`；通知已有 `ALL/GRADE/CLASS` 作用域 | 学生按“本人 + 本班/本年级”，教师按“本租户” |
| 部署 | Nginx 双 server 分端口：教师 80、学生 81；TLS 8443/8444 | 合并为单 server + 旧端口 301，保留回滚 |
| 前端工程 | pnpm workspace：`apps/*` + `packages/api-client` | 新增 `apps/app`（或复用 `apps/teacher` 作基座），旧包保留一个迁移周期 |

---

## 3. 总体方案

### 3.1 目标架构

```mermaid
flowchart LR
  subgraph FE["单端前端（apps/app）"]
    L["统一登录页"]
    G["路由守卫<br/>登录 + 权限"]
    M["动态菜单<br/>按权限渲染"]
    TS["教师壳（Element Plus 桌面）"]
    SS["学生壳（Vant 移动）"]
  end
  subgraph BE["FastAPI 单后端"]
    AU["/auth/login · /auth/me"]
    PM["权限依赖<br/>require_permissions"]
    SVC["业务服务<br/>tenant_id + 数据范围"]
  end
  N["Nginx 单入口<br/>/api 反代 + 静态托管"]
  DB[("MySQL")]

  L --> G --> M
  M --> TS
  M --> SS
  TS --> N
  SS --> N
  N -->|Bearer JWT| AU
  N -->|Bearer JWT| PM --> SVC --> DB
```

### 3.2 权限模型（角色 → 权限）

一期不建表，用代码常量 + 静态映射（后续可迁移 DB，接口不变）：

```python
# app/core/permissions.py
PERMISSIONS = {
    "STUDENT": {
        "exam:take", "score:self", "xoe:chat", "notice:read",
    },
    "TEACHER": {
        "question:read","question:write","question:publish","question:review","question:generate",
        "kp:read","kp:write",
        "paper:read","paper:write","paper:publish",
        "exam:read","exam:write",
        "grading:run","grading:read","grading:review",
        "score:publish","report:read","report:export",
        "xoe:chat","xoe:report","xoe:feedback",
        "notice:read","notice:write",
        "file:read","file:write",
        "task:read","task:retry",
    },
    "ADMIN": {"*"},
}
```

角色 × 权限速览（✓ 允许，— 禁止）：

| 权限码 | 学生 | 教师 | 管理员 |
|---|:--:|:--:|:--:|
| `exam:take` | ✓ | | ✓ |
| `score:self` | ✓ | | ✓ |
| `xoe:chat` | ✓ | ✓ | ✓ |
| `notice:read` | ✓ | ✓ | ✓ |
| `question:*` | | ✓ | ✓ |
| `kp:*` | | ✓ | ✓ |
| `paper:*` | | ✓ | ✓ |
| `exam:read` / `exam:write` | | ✓ | ✓ |
| `grading:run` / `grading:read` / `grading:review` | | ✓ | ✓ |
| `score:publish` / `report:read` / `report:export` | | ✓ | ✓ |
| `xoe:report` / `xoe:feedback` | | ✓ | ✓ |
| `notice:write` / `file:*` / `task:*` | | ✓ | ✓ |
| `admin:user` / `admin:metrics` / `admin:tenant` | | | ✓ |

### 3.3 登录与鉴权流程

```mermaid
sequenceDiagram
  participant U as 用户
  participant F as 单端前端
  participant A as 后端 /auth
  participant P as 业务接口
  U->>F: 输入账号密码
  F->>A: POST /auth/login
  A-->>F: access_token(sub, tenant_id, roles) + user
  F->>F: 角色→权限集，生成菜单与可访问路由
  F->>P: 请求携带 Bearer token
  P->>P: 解析 Principal → 校验权限 → 过滤数据范围
  alt 有权限
    P-->>F: 200（数据按租户/本人过滤）
  else 无权限
    P-->>F: 403（记录审计）
  end
```

要点：

- `/auth/login` 与 `/auth/me` 响应新增 `permissions: string[]`（后端按角色计算），前端不硬编码权限。
- 登录后不再“按端拒绝角色”，统一登录后按角色跳首页：教师/管理员 → `/teacher/home`，学生 → `/student/home`。

### 3.4 前端路由与菜单控制

- 路由 `meta` 声明式标注：`{ requiresAuth: true, permission: "question:write" }`。
- 守卫顺序：是否登录 → 拉取 `/auth/me` → 权限判断 → 无权限跳 `/403`。
- 菜单由路由表 + `meta.permission` 过滤生成，不再手写 `v-if`（现状仅 2 处 `isAdmin`）。
- 命名空间：`/teacher/*`、`/student/*`、`/admin/*`，`/login`、`/403` 公用。
- 组件库：教师壳注册 Element Plus，学生壳注册 Vant；页面组件按需动态导入。

### 3.5 后端接口鉴权改造

```python
# app/core/deps.py 新增
def require_permissions(*perms: str):
    async def _checker(p: Principal = Depends(get_principal)) -> Principal:
        granted = resolve_permissions(p.roles)
        if "*" not in granted and not set(perms) & granted:
            raise AppError(ErrorCode.FORBIDDEN, "无权限执行该操作")
        return p
    return _checker
```

- 保留 `require_roles` 不删，新增接口统一用 `require_permissions`，避免一次性大改。
- 改造优先级：写接口（题库/试卷/考试发布）> 复核改分 > 管理端 > 报表。
- 权限不足统一 403，并写审计日志。

---

## 4. 权限控制细节

### 4.1 页面访问

| 角色 | 可访问页面 |
|---|---|
| 学生 | `/student/home`、`/student/exams`、`/student/exams/:id`、`/student/exams/:id/score`、`/student/notices`、`/student/xoe` |
| 教师 | `/teacher/home`、`/teacher/questions*`、`/teacher/knowledge-points`、`/teacher/papers*`、`/teacher/exams*`、`/teacher/exams/:id/review`、`/teacher/exams/:id/report`、`/teacher/xoe`、`/teacher/xoe/feedback`、`/teacher/tasks`、`/teacher/files`、`/teacher/notices` |
| 管理员 | 教师全部 + `/admin/users`、`/admin/metrics`、`/admin/tenants` |

直接输入越权 URL → 守卫跳 `/403`（体验层，最终以后端 403 为准）。

### 4.2 功能操作

- 学生：答题/交卷/查本人成绩/提问/反馈；不得调用题目、试卷、复核、发布、管理类接口。
- 教师：题库增删改、组卷、发布考试、复核改分（必须填理由）、查看本租户报告；不得进管理端。
- 管理员：教师能力 + 管账号、租户配额、指标。

### 4.3 数据范围

| 角色 | 租户 | 行级范围 |
|---|---|---|
| 学生 | 仅本租户 | `student_id = 本人`；通知 `ALL` + 本年级/本班 |
| 教师 | 仅本租户 | 本租户教学数据；报告按考试聚合 |
| 管理员 | 仅本租户（跨租户超管另议） | 本租户全部 |

- 查询强制注入 `tenant_id`（沿用 `TenantMixin`）。
- 学生查他人成绩/试卷返回 404（不暴露存在性），降低枚举风险。

### 4.4 越权拦截四层

1. **入口层**：Nginx 仅暴露单入口与 `/api`；`/metrics` 保持内网白名单。
2. **接口层**：`require_permissions` 统一判定，写接口与 admin 接口全覆盖。
3. **数据层**：租户 + 属主双重过滤，禁止“先查全量再前端过滤”。
4. **前端层**：路由守卫 + 菜单过滤 + 按钮级 `v-permission` 指令（可选）。

---

## 5. 实施步骤（分阶段）

| 阶段 | 内容 | 产出 | 预估 |
|---|---|---|---|
| **P0 权限盘点** | 导出全部接口清单，逐条标注写操作/模块/所需权限，冻结角色-权限矩阵（附录 A） | 矩阵评审通过 | 1–2 天 |
| **P1 后端鉴权** | 新增 `permissions.py`、`require_permissions`；`/auth/me` 返回 `permissions`；按优先级加权限；补 403 单测 | 后端可独立验收 | 2–3 天 |
| **P2 前端骨架** | 新建 `apps/app`：统一登录、双壳布局、路由命名空间、守卫与动态菜单 | 三端页面可登录访问 | 3–5 天 |
| **P3 数据范围** | 学生接口按 `user_id/class` 过滤；教师按租户；修正报表按 `student_id` 取数；补越权测试 | 越权 403/404 全通过 | 2–3 天 |
| **P4 部署切换** | 单 server 构建与镜像；旧端口 301；构建脚本调整 | 单入口可访问，旧链接不 404 | 1–2 天 |
| **P5 灰度迁移** | 内部账号 → 1 个班 → 全量；观察错误率与 403 分布 | 灰度报告（`docs/灰度报告-2026-12-01.md`） | 2–3 天（可并行观察） |

**回滚方案**

- 合并产物与旧 `teacher/student` 产物并存，Nginx `root` 指回旧目录即回滚。
- `APP_EDITION=merged|split` 控制 Nginx 映射，切换约 1 分钟。
- 本期不删表不改字段（权限为代码映射），回滚无数据风险；后续建权限表也全为新增表。
- 统一 token 键后旧会话失效属预期，回滚需重新登录一次。

---

## 6. 验证与验收标准

### 6.1 测试要点

| 类别 | 用例 | 期望 |
|---|---|---|
| 登录 | 学生/教师/管理员分别登录 | 各自跳对应首页，菜单正确 |
| 菜单 | 三角色菜单渲染 | 与 4.1 表 100% 一致 |
| 页面越权 | 学生直接访问 `/teacher/questions` | 跳 `/403`，不渲染 |
| 接口越权 | 学生 token 调 `POST /questions`、`POST /papers/{id}/publish`、`PUT /exams/{id}/answers/{aid}/score` | 403，审计有记录 |
| 数据越权 | 学生 A 查学生 B 成绩/试卷 | 404 |
| 跨租户 | 租户 1 token 访问租户 2 资源 | 404/403 |
| 未登录 | 无 token 调业务接口 | 401 |
| 功能回归 | 导入→组卷→发布→答题→交卷→判分→复核→报告 | 全链路通过 |
| 自动化回归 | 现有 150 个后端用例 | 全绿 |
| 性能 | 移动端首屏 | 教师端首屏 JS gzip ≤ 600KB、学生端 ≤ 350KB；LCP ≤ 2.5s |

### 6.2 验收门槛

1. 写接口与 admin 接口权限覆盖 **100%**（附录 A 逐条打勾）。
2. 三角色 × 全部权限码自动化断言 ≥ 36 条，全部通过。
3. 越权请求拒绝率 100%，且无 500（只能 401/403/404）。
4. 现有 150 个用例 0 失败；主流程 E2E 1 条完整通过。
5. 灰度期间 P0/P1 缺陷为 0；回滚演练 ≤ 5 分钟成功。
6. 学生端 375px 宽可用，答题/交卷/查分无横向滚动。

---

## 7. 待确认问题

1. 是否存在“教师兼学生”或“一人多角色”？若有，需把 `sys_user.role_code` 扩为角色关联表。
2. 管理员是否需要跨租户（超管）能力？
3. 旧地址（8083/8444）长期 301 还是设定下线日期？
4. 移动端是否只服务学生？教师是否需要手机阅卷？
5. 学生是否需要“自主练习抽题”（影响 `GET /questions/random` 是否对学生开放）？

---

## 附录 A · 接口权限矩阵（初稿）

> 路径均为 `/api/v1` 之下；“当前防护”指现有代码实际状态：`公开` / `登录`（仅 `get_principal`）/ `角色(...)`（`require_roles`）。
> “允许”列按 学/师/管 顺序，✓ 允许，— 禁止。
> 状态列：`保留` 表示权限码不变；`新增` 表示需新增权限码或新增鉴权；`待定` 表示需产品确认。

**总体缺口**：全量约 97 个接口中，当前仅 16 处使用 `require_roles`（通知写、小E 反馈处理、文件上传、admin metrics、admin tenants），其余均为“登录即可”。这是合并前必须补齐的重点。

### A.1 认证（public / authenticated）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 1 | POST | `/auth/login` | 登录 | 公开 | `public` | ✓/✓/✓ | — | 保留 |
| 2 | GET | `/auth/me` | 当前用户 + 权限集 | 登录 | `authenticated` | ✓/✓/✓ | 本人 | 新增 permissions 字段 |
| 3 | POST | `/auth/refresh` | 刷新令牌 | 登录 | `authenticated` | ✓/✓/✓ | 本人 | 保留 |

### A.2 题库（/questions）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 4 | GET | `/questions` | 分页查询 | 登录 | `question:read` | —/✓/✓ | 租户 | 新增 |
| 5 | POST | `/questions` | 新建 | 登录 | `question:write` | —/✓/✓ | 租户 | 新增 |
| 6 | POST | `/questions/import` | 批量导入 | 登录 | `question:write` | —/✓/✓ | 租户 | 新增 |
| 7 | GET | `/questions/random` | 随机抽题 | 登录 | `question:read` | —/✓/✓ | 租户 | 待定（学生练习） |
| 8 | GET | `/questions/export` | 导出题目 | 登录 | `question:read` | —/✓/✓ | 租户 | 新增 |
| 9 | GET | `/questions/stats` | 统计 | 登录 | `question:read` | —/✓/✓ | 租户 | 新增 |
| 10 | GET | `/questions/{id}` | 详情 | 登录 | `question:read` | —/✓/✓ | 租户 | 新增 |
| 11 | PUT | `/questions/{id}` | 编辑 | 登录 | `question:write` | —/✓/✓ | 租户 | 新增 |
| 12 | DELETE | `/questions/{id}` | 逻辑删除 | 登录 | `question:write` | —/✓/✓ | 租户 | 新增 |
| 13 | POST | `/questions/{id}/check-answer` | 答案校验 | 登录 | `question:read` | —/✓/✓ | 租户 | 新增 |
| 14 | POST | `/questions/{id}/review` | AI 审题 | 登录 | `question:review` | —/✓/✓ | 租户 | 新增 |
| 15 | POST | `/questions/{id}/analysis` | 生成解析 | 登录 | `question:write` | —/✓/✓ | 租户 | 新增 |
| 16 | POST | `/questions/{id}/answer-analysis` | 答案分析 | 登录 | `question:read` | —/✓/✓ | 租户 | 新增 |
| 17 | POST | `/questions/{id}/review-decision` | 审核结论 | 登录 | `question:review` | —/✓/✓ | 租户 | 新增 |
| 18 | POST | `/questions/{id}/publish` | 发布 | 登录 | `question:publish` | —/✓/✓ | 租户 | 新增 |
| 19 | POST | `/questions/{id}/archive` | 归档 | 登录 | `question:write` | —/✓/✓ | 租户 | 新增 |
| 20 | POST | `/questions/generate` | AI 出题 | 登录 | `question:generate` | —/✓/✓ | 租户 | 新增 |

### A.3 知识点（/knowledge-points）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 21 | GET | `/knowledge-points` | 列表 | 登录 | `kp:read` | —/✓/✓ | 租户 | 新增 |
| 22 | POST | `/knowledge-points` | 新建 | 登录 | `kp:write` | —/✓/✓ | 租户 | 新增 |
| 23 | GET | `/knowledge-points/{id}` | 详情 | 登录 | `kp:read` | —/✓/✓ | 租户 | 新增 |
| 24 | PUT | `/knowledge-points/{id}` | 编辑 | 登录 | `kp:write` | —/✓/✓ | 租户 | 新增 |
| 25 | DELETE | `/knowledge-points/{id}` | 删除 | 登录 | `kp:write` | —/✓/✓ | 租户 | 新增 |

### A.4 试卷（/papers）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 26 | GET | `/papers` | 列表 | 登录 | `paper:read` | —/✓/✓ | 租户 | 新增 |
| 27 | POST | `/papers` | 新建 | 登录 | `paper:write` | —/✓/✓ | 租户 | 新增 |
| 28 | GET | `/papers/{id}` | 详情 | 登录 | `paper:read` | —/✓/✓ | 租户 | 新增 |
| 29 | PUT | `/papers/{id}` | 更新 | 登录 | `paper:write` | —/✓/✓ | 租户 | 新增 |
| 30 | PUT | `/papers/{id}/questions` | 更新题目 | 登录 | `paper:write` | —/✓/✓ | 租户 | 新增 |
| 31 | POST | `/papers/{id}/validate` | 组卷校验 | 登录 | `paper:read` | —/✓/✓ | 租户 | 新增 |
| 32 | POST | `/papers/{id}/publish` | 发布试卷 | 登录 | `paper:publish` | —/✓/✓ | 租户 | 新增 |
| 33 | POST | `/papers/{id}/assemble` | 自动组卷 | 登录 | `paper:write` | —/✓/✓ | 租户 | 新增 |
| 34 | POST | `/papers/{id}/duplicate` | 复制 | 登录 | `paper:write` | —/✓/✓ | 租户 | 新增 |
| 35 | POST | `/papers/{id}/archive` | 归档 | 登录 | `paper:write` | —/✓/✓ | 租户 | 新增 |
| 36 | DELETE | `/papers/{id}` | 删除 | 登录 | `paper:write` | —/✓/✓ | 租户 | 新增 |
| 37 | GET | `/papers/{id}/export` | 导出（不含答案） | 登录 | `paper:read` | —/✓/✓ | 租户 | 新增 |

### A.5 考试（/exams）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 38 | GET | `/exams` | 列表 | 登录 | `exam:read` | —/✓/✓ | 租户 | 新增 |
| 39 | POST | `/exams` | 新建 | 登录 | `exam:write` | —/✓/✓ | 租户 | 新增 |
| 40 | GET | `/exams/my` | 我的考试 | 登录 | `exam:take` | ✓/—/— | 本人 | 新增 |
| 41 | GET | `/exams/{id}` | 详情 | 登录 | `exam:read` | —/✓/✓ | 租户 | 新增 |
| 42 | PUT | `/exams/{id}` | 修改 | 登录 | `exam:write` | —/✓/✓ | 租户 | 新增 |
| 43 | POST | `/exams/{id}/start` | 开始考试 | 登录 | `exam:write` | —/✓/✓ | 租户 | 待定（是否学生触发） |
| 44 | POST | `/exams/{id}/finish` | 结束考试 | 登录 | `exam:write` | —/✓/✓ | 租户 | 新增 |
| 45 | DELETE | `/exams/{id}` | 删除 | 登录 | `exam:write` | —/✓/✓ | 租户 | 新增 |
| 46 | GET | `/exams/{id}/paper` | 取卷（不含答案） | 登录 | `exam:take` / `exam:read` | ✓/✓/✓ | 本人/租户 | 新增 |
| 47 | POST | `/exams/{id}/submit` | 交卷 | 登录 | `exam:take` | ✓/—/— | 本人 | 新增 |
| 48 | GET | `/exams/{id}/participants` | 名单 | 登录 | `exam:read` | —/✓/✓ | 租户 | 新增 |
| 49 | PUT | `/exams/{id}/participants` | 名单变更 | 登录 | `exam:write` | —/✓/✓ | 租户 | 新增 |

### A.6 阅卷与成绩（/exams 下 grading 路由 + /reports）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 50 | POST | `/exams/{id}/grade` | 触发判分 | 登录 | `grading:run` | —/✓/✓ | 租户 | 新增 |
| 51 | GET | `/exams/{id}/grade/tasks` | 判分任务 | 登录 | `grading:read` | —/✓/✓ | 租户 | 新增 |
| 52 | GET | `/exams/{id}/review-queue` | 复核队列 | 登录 | `grading:review` | —/✓/✓ | 租户 | 新增 |
| 53 | PUT | `/exams/{id}/answers/{aid}/score` | 人工改分 | 登录 | `grading:review` | —/✓/✓ | 租户 | 新增 |
| 54 | GET | `/exams/{id}/report` | 成绩报告 | 登录 | `report:read` | —/✓/✓ | 租户 | 新增 |
| 55 | POST | `/exams/{id}/publish-scores` | 发布成绩 | 登录 | `score:publish` | —/✓/✓ | 租户 | 新增 |
| 56 | POST | `/exams/{id}/withdraw-scores` | 撤回成绩 | 登录 | `score:publish` | —/✓/✓ | 租户 | 新增 |
| 57 | GET | `/exams/{id}/my-score` | 我的成绩 | 登录 | `score:self` | ✓/—/— | 本人 | 新增 |
| 58 | GET | `/exams/{id}/scores` | 成绩列表 | 登录 | `report:read` | —/✓/✓ | 租户 | 新增 |
| 59 | GET | `/exams/{id}/export` | 导出成绩 | 登录 | `report:export` | —/✓/✓ | 租户 | 新增 |
| 60 | GET | `/reports/{exam_id}/radar` | 学科雷达 | 登录 | `score:self` / `report:read` | ✓/✓/✓ | 本人/租户 | 需改造（现取登录人） |
| 61 | GET | `/reports/{exam_id}/heatmap` | 知识点热力 | 登录 | `score:self` / `report:read` | ✓/✓/✓ | 本人/租户 | 需改造（现取登录人） |

> 注：`report_router` 目前直接用 `principal.user_id` 取数，教师查看学生雷达会拿到自己的数据。P3 需增加 `student_id` 参数并在教师权限下校验租户内归属。

### A.7 智教小E（/xoe）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 62 | POST | `/xoe/chat` | 非流式对话 | 登录 | `xoe:chat` | ✓/✓/✓ | 本人会话 | 新增 |
| 63 | POST | `/xoe/chat/stream` | 流式对话 | 登录 | `xoe:chat` | ✓/✓/✓ | 本人会话 | 新增 |
| 64 | GET | `/xoe/conversations` | 会话列表 | 登录 | `xoe:chat` | ✓/✓/✓ | 本人 | 新增 |
| 65 | GET | `/xoe/conversations/{id}/messages` | 消息列表 | 登录 | `xoe:chat` | ✓/✓/✓ | 本人 | 新增 |
| 66 | GET | `/xoe/suggest` | 输入联想 | 登录 | `xoe:chat` | ✓/✓/✓ | 租户 | 新增 |
| 67 | GET | `/xoe/follow-ups` | 追问推荐 | 登录 | `xoe:chat` | ✓/✓/✓ | 本人 | 新增 |
| 68 | GET | `/xoe/daily-report` | 每日报告 | 登录 | `xoe:report` | ✓/✓/✓ | 本人 | 保留（学生端已使用，学生授予 `xoe:report`） |
| 69 | POST | `/xoe/messages/{id}/feedback` | 点赞/点踩 | 登录 | `xoe:chat` | ✓/✓/✓ | 本人 | 新增 |
| 70 | GET | `/xoe/feedbacks` | 反馈队列 | 角色(TEACHER,ADMIN) | `xoe:feedback` | —/✓/✓ | 租户 | 存量保留 |
| 71 | POST | `/xoe/feedbacks/{id}/process` | 处理反馈 | 角色(TEACHER,ADMIN) | `xoe:feedback` | —/✓/✓ | 租户 | 存量保留 |

### A.8 通知（/notices）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 72 | GET | `/notices` | 列表 | 登录 | `notice:read` | ✓/✓/✓ | 租户 + ALL/GRADE/CLASS | 新增 |
| 73 | GET | `/notices/unread-count` | 未读数 | 登录 | `notice:read` | ✓/✓/✓ | 本人 | 新增 |
| 74 | GET | `/notices/{id}` | 详情 | 登录 | `notice:read` | ✓/✓/✓ | 同上 | 新增 |
| 75 | POST | `/notices` | 新建 | 角色(TEACHER,ADMIN) | `notice:write` | —/✓/✓ | 租户 | 存量保留 |
| 76 | PUT | `/notices/{id}` | 编辑 | 角色(TEACHER,ADMIN) | `notice:write` | —/✓/✓ | 租户 | 存量保留 |
| 77 | POST | `/notices/{id}/withdraw` | 撤回 | 角色(TEACHER,ADMIN) | `notice:write` | —/✓/✓ | 租户 | 存量保留 |
| 78 | POST | `/notices/{id}/read` | 标记已读 | 登录 | `notice:read` | ✓/✓/✓ | 本人 | 新增 |

### A.9 文件（/files）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 79 | GET | `/files` | 文件列表 | 登录 | `file:read` | —/✓/✓ | 租户 | 新增 |
| 80 | GET | `/files/{id}` | 文件详情 | 登录 | `file:read` | —/✓/✓ | 租户 | 新增 |
| 81 | DELETE | `/files/{id}` | 删除 | 登录 | `file:write` | —/✓/✓ | 租户 | 新增 |
| 82 | POST | `/files` | 上传 | 角色(TEACHER,ADMIN) | `file:write` | —/✓/✓ | 租户 | 存量保留 |
| 83 | GET | `/files/{id}/download` | 下载 | 登录 | `file:read` | —/✓/✓ | 租户（属主校验待补） | 新增 |

### A.10 任务（/tasks）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 84 | GET | `/tasks` | 任务列表 | 登录 | `task:read` | —/✓/✓ | 租户 | 新增 |
| 85 | GET | `/tasks/{id}` | 任务详情 | 登录 | `task:read` | —/✓/✓ | 租户 | 新增 |
| 86 | POST | `/tasks/{id}/retry` | 重试任务 | 登录 | `task:retry` | —/✓/✓ | 租户 | 新增 |

### A.11 管理端（/admin）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标权限码 | 允许（学/师/管） | 数据范围 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 87 | GET | `/admin/users/options` | 下拉选项 | 角色(ADMIN) | `admin:user` | —/—/✓ | 租户 | 存量保留 |
| 88 | GET | `/admin/users` | 用户列表 | 角色(ADMIN) | `admin:user` | —/—/✓ | 租户 | 存量保留 |
| 89 | POST | `/admin/users` | 新建用户 | 角色(ADMIN) | `admin:user` | —/—/✓ | 租户 | 存量保留 |
| 90 | PUT | `/admin/users/{id}` | 编辑用户 | 角色(ADMIN) | `admin:user` | —/—/✓ | 租户 | 存量保留 |
| 91 | POST | `/admin/users/{id}/reset-password` | 重置密码 | 角色(ADMIN) | `admin:user` | —/—/✓ | 租户 | 存量保留 |
| 92 | GET | `/admin/metrics/overview` | 指标总览 | 角色(ADMIN) | `admin:metrics` | —/—/✓ | 租户 | 存量保留 |
| 93 | GET | `/admin/tenants` | 租户列表 | 角色(ADMIN) | `admin:tenant` | —/—/✓ | 全局（待定） | 存量保留 |
| 94 | POST | `/admin/tenants` | 创建租户 | 角色(ADMIN) | `admin:tenant` | —/—/✓ | 全局（待定） | 存量保留 |
| 95 | PATCH | `/admin/tenants/{id}/quota` | 调整配额 | 角色(ADMIN) | `admin:tenant` | —/—/✓ | 全局（待定） | 存量保留 |

### A.12 平台级（非 /api/v1）

| # | 方法 | 路径 | 说明 | 当前防护 | 目标 | 状态 |
|---|---|---|---|---|---|---|
| 96 | GET | `/health` | 健康检查 | 公开 | 保持公开 | 保留 |
| 97 | GET | `/metrics` | Prometheus 指标 | Nginx 内网白名单 | 保持白名单，后续叠加 basic auth | 保留 |

---

## 附录 B · 权限码清单

| 权限码 | 含义 | 归属模块 |
|---|---|---|
| `question:read` / `question:write` / `question:publish` / `question:review` / `question:generate` | 题库读/写/发布/审核/AI 出题 | 题库 |
| `kp:read` / `kp:write` | 知识点读/写 | 知识点 |
| `paper:read` / `paper:write` / `paper:publish` | 试卷读/写/发布 | 试卷 |
| `exam:read` / `exam:write` / `exam:take` | 考试管理读/写、学生参加 | 考试 |
| `grading:run` / `grading:read` / `grading:review` | 触发判分/查看判分/人工复核 | 阅卷 |
| `score:self` / `score:publish` | 查看本人成绩/发布撤回成绩 | 成绩 |
| `report:read` / `report:export` | 报告查看/导出 | 成绩 |
| `xoe:chat` / `xoe:report` / `xoe:feedback` | 小E 对话/统计报告/反馈处理 | 小E |
| `notice:read` / `notice:write` | 通知读/写 | 通知 |
| `file:read` / `file:write` | 文件读/写 | 文件 |
| `task:read` / `task:retry` | 任务查看/重试 | 任务 |
| `admin:user` / `admin:metrics` / `admin:tenant` | 用户管理/指标/租户 | 管理端 |

---

## 附录 C · 改造优先级与缺口清单

| 优先级 | 范围 | 原因 | 涉及接口 |
|---|---|---|---|
| P0 | 写接口（题库、试卷、考试） | 学生若拿到 token 可直接改题库、发布试卷 | #5、#6、#11、#12、#15、#18、#19、#20、#22、#24、#25、#27、#29、#30、#32–#36、#39、#42–#45、#49 |
| P0 | 阅卷与成绩 | 改分、发布成绩必须教师 | #50、#53、#55、#56、#58、#59 |
| P0 | 管理端 | 已用角色，需换成权限码并保留 | #87–#95 |
| P1 | 学生专属接口 | 需限定本人范围 | #40、#46、#47、#57、#60、#61 |
| P1 | 小E 反馈处理 | 已有角色，需换成权限码 | #70、#71 |
| P2 | 只读接口 | 防越权浏览 | #4、#7–#10、#13、#14、#16、#17、#21、#23、#26、#28、#31、#37、#38、#41、#48、#62–#69、#72–#74、#78–#80、#83–#86 |

**估算工作量**：后端权限层 2–3 天；接口逐个改造（约 90 个）1–2 天；前端 3–5 天；测试与灰度 3–4 天。
