# 创始人 IP 角色引导与生成门禁 - V1 实施记录

日期：2026-08-21  
关联规格：`docs/superpowers/specs/2026-08-21-founder-ip-onboarding-v1.md`

## 实施步骤

1. 审计注册、登录、角色页、前端路由和所有文案生成入口。
2. 移除 Agent 模型和响应中的系统默认角色。
3. 新增当前人设、历史版本及完成人设时间字段。
4. 实现草稿、预览、启用、版本列表和恢复 API。
5. 用固定、可审计的模板把六部分信息编译为角色详细说明。
6. 将旧角色卡片页替换为六部分表单、缺项提示、成稿预览和固定操作栏。
7. 首次登录和前端全局路由增加强制引导。
8. 后端选题、文案和矩阵内容入口增加统一权限门禁。
9. 增加业务回归与 Alembic 往返测试。
10. 构建前端、重建本地 Docker 服务并进行桌面端和移动端页面检查。

## 主要改动位置

### 后端

- `backend/app/models.py`
- `backend/app/schemas.py`
- `backend/app/dependencies.py`
- `backend/app/services/personas.py`
- `backend/app/api/routes/personas.py`
- `backend/app/api/routes/topics.py`
- `backend/app/api/routes/content_marketing.py`
- `backend/alembic/versions/6a4f9c2d8e31_add_founder_persona_onboarding.py`

### 前端

- `frontend/src/views/profile/RoleSettingsView.vue`
- `frontend/src/views/auth/LoginView.vue`
- `frontend/src/router/index.ts`
- `frontend/src/stores/auth.ts`
- `frontend/src/api/client.ts`
- `frontend/src/types/api.ts`

### 测试

- `backend/tests/test_founder_persona_onboarding.py`
- `backend/tests/test_founder_persona_migration.py`
- `backend/tests/conftest.py`
- `backend/tests/test_admin_global_knowledge_and_roles.py`

## 关键设计决策

- 门禁以 `persona_completed_at` 为准，不根据角色名称是否为空推断，避免旧接口或脏数据绕过。
- 草稿与上一次已启用版本分离：已启用用户编辑未完成草稿时，原启用角色继续有效，重新启用后再切换。
- 成稿使用确定性模板，不调用模型补写经历，防止虚构事实。
- 本地信任锚点保持可选，其他八项检查组成启用条件。
- 管理员保留运维通道，代理账号无例外执行首次引导。

## 回滚方式

应用回滚前先执行：

```powershell
cd backend
.\.venv\Scripts\alembic.exe downgrade c7d9e1f3a425
```

降级会删除人设和版本表以及 `persona_completed_at`。正式环境执行前应备份数据库；历史人设数据不会自动转换回旧预置角色。
