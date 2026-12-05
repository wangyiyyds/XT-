# 智营真正生成视频入口实施计划

> **For agentic workers:** 按本计划在目录锁内单写执行；本项目不是Git仓库，使用SHA256、测试输出和发布记录代替分支与提交。

**Goal:** 让主题文案页的“生成视频”按钮接入现有Script确认、模型选择、VideoTask、进度和成片链路。

**Architecture:** 只修改 `TopicChatView.vue`。按钮在无Script时复用现有方案SSE，在有Script时通过现有GET/PUT确认后路由到现有视频页。视频模型、报价、任务创建、Worker和成片页全部复用现状。

**Tech Stack:** Vue 3、TypeScript、Vant、现有Axios/SSE客户端、Node专项脚本、Vite。

## Global Constraints

- 不新增依赖、不改后端、不改数据库结构。
- 不读取或写入隔离的`backend/.local/test.db`。
- 不自动触发付费视频；付费确认留在现有模型页。
- 生产发布必须先备份并可回滚，且只替换目标backend容器。

### Task 1: 写失败的入口契约测试

**Files:**
- Create: `frontend/scripts/test-video-generate-action.mjs`
- Modify: `frontend/scripts/test-video-plan-quick-action.mjs`

- [ ] 写断言：独立“生成视频”主按钮存在；无Script时复用一次SSE；有Script时GET/PUT确认并路由；快速连点被锁；付费接口不在本页调用。
- [ ] 运行新测试，确认因功能缺失而失败。

### Task 2: 最小接入现有视频链路

**Files:**
- Modify: `frontend/src/views/content/TopicChatView.vue`

- [ ] 增加`videoStarting`状态和`startVideo`流程。
- [ ] 无Script时调用现有`send()`生成权威Script；有Script时读取服务端记录。
- [ ] 草稿显示确认框后用原始`content_json` PUT为`confirmed`；取消不写入。
- [ ] 跳转现有`/content/scripts/{id}/video`；失败显示可恢复Toast。
- [ ] 增加44px主按钮并把快捷词改为“生成分镜方案”。
- [ ] 运行专项测试，确认转绿。

### Task 3: 回归、构建与发布门

**Files:**
- Modify: `frontend/dist/**`
- Create: `deployments/TKT-AI-109/PREFLIGHT.md`
- Create: `deployments/TKT-AI-109/BACKUP_RECORD.md`
- Create: `deployments/TKT-AI-109/DEPLOYMENT_RESULT.md`
- Create: `deployments/TKT-AI-109/ROLLBACK.md`

- [ ] 运行全部`frontend/scripts/test-*.mjs`、`pnpm typecheck`和`pnpm build`。
- [ ] 核对375/390/428、按钮热区和构建产物标签。
- [ ] 记录源码、数据库、配置、镜像、容器、监听和健康基线并验证回滚。
- [ ] 只重建替换目标backend容器；其他服务不变。
- [ ] 正式站验证按钮、确认边界和模型页路由，不点击付费生成。
