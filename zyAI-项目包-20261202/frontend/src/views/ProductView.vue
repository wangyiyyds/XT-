<script setup lang="ts">
const capabilities = [
  {
    step: "01",
    title: "选题与文案",
    copy: "从一句创作意图出发，生成可继续对话修改的选题、提纲与短视频文案。",
  },
  {
    step: "02",
    title: "视频生产",
    copy: "将确认后的文案整理为分镜方案，衔接配音、素材与视频合成任务。",
  },
  {
    step: "03",
    title: "平台分发",
    copy: "通过平台官方授权连接账号，在能力开放范围内完成内容上传与发布。",
  },
  {
    step: "04",
    title: "互动与数据",
    copy: "聚合已授权平台返回的互动消息和内容数据，帮助团队持续复盘。",
  },
];
</script>

<template>
  <main class="product-page">
    <header class="product-nav">
      <RouterLink class="product-brand" to="/product" aria-label="先霆招生获客系统首页">
        <span class="product-brand__mark" aria-hidden="true">智</span>
        <span>先霆招生获客系统</span>
      </RouterLink>
      <nav class="product-nav__actions" aria-label="账号入口">
        <RouterLink class="product-link" to="/auth/login">登录</RouterLink>
        <RouterLink class="product-button product-button--small" to="/auth/register">
          注册使用
        </RouterLink>
      </nav>
    </header>

    <section class="product-hero">
      <div class="product-hero__copy">
        <p class="product-eyebrow">AI 内容营销工作台</p>
        <h1>让内容生产沿着一条清晰的线路完成</h1>
        <p class="product-lead">
          先霆招生获客系统面向招生团队，连接选题、文案与获客内容生成，
          让每一步都有可编辑的结果和明确的下一站。
        </p>
        <div class="product-hero__actions">
          <RouterLink class="product-button" to="/auth/register">开始创作</RouterLink>
          <RouterLink class="product-button product-button--quiet" to="/auth/login">
            已有账号
          </RouterLink>
        </div>
        <p class="product-note">
          平台账号连接、内容上传与发布均通过对应平台官方授权完成。
        </p>
      </div>

      <div class="route-card" aria-label="先霆招生获客系统内容生产流程">
        <p class="route-card__label">内容线路</p>
        <ol class="route-list">
          <li v-for="(item, index) in capabilities" :key="item.step">
            <span class="route-list__node" :class="{ 'route-list__node--active': index === 1 }">
              {{ item.step }}
            </span>
            <span>
              <strong>{{ item.title }}</strong>
              <small>{{ index === 0 ? "开始" : index === 1 ? "可编辑" : "待衔接" }}</small>
            </span>
          </li>
        </ol>
      </div>
    </section>

    <section class="capability-section" aria-labelledby="capability-title">
      <div class="section-heading">
        <p class="product-eyebrow">核心能力</p>
        <h2 id="capability-title">从想法到发布，保留人的确认</h2>
        <p>AI 提供草案和生产辅助，关键内容由使用者确认后再进入下一阶段。</p>
      </div>
      <div class="capability-grid">
        <article v-for="item in capabilities" :key="item.step" class="capability-card">
          <span>{{ item.step }}</span>
          <h3>{{ item.title }}</h3>
          <p>{{ item.copy }}</p>
        </article>
      </div>
    </section>

    <section class="trust-section">
      <div>
        <p class="product-eyebrow">合规与透明</p>
        <h2>真实授权、真实状态、可控发布</h2>
      </div>
      <ul>
        <li>仅在用户完成官方授权后读取对应平台能力</li>
        <li>接口未返回的数据统一显示为等待状态，不虚构结果</li>
        <li>发布前保留人工确认，AI 生成内容需由使用者审核</li>
      </ul>
    </section>

    <footer class="product-footer">
      <span>© {{ new Date().getFullYear() }} 惠选家（镇江）网络技术有限公司</span>
      <span class="product-footer__links">
        <RouterLink to="/legal/terms">用户协议</RouterLink>
        <RouterLink to="/legal/privacy">隐私政策</RouterLink>
      </span>
    </footer>
  </main>
</template>

<style scoped>
.product-page {
  min-height: 100vh;
  background:
    radial-gradient(circle at 82% 12%, rgba(8, 125, 119, 0.12), transparent 28rem),
    linear-gradient(180deg, #f7fafb 0, #eef4f5 100%);
  color: var(--zy-color-text);
}

.product-nav,
.product-hero,
.capability-section,
.trust-section,
.product-footer {
  width: min(1120px, calc(100% - 40px));
  margin-inline: auto;
}

.product-nav {
  display: flex;
  min-height: 76px;
  align-items: center;
  justify-content: space-between;
}

.product-brand {
  display: inline-flex;
  gap: 10px;
  align-items: center;
  color: var(--zy-color-ink);
  font-size: 20px;
  font-weight: 750;
  text-decoration: none;
}

.product-brand__mark {
  display: grid;
  width: 40px;
  height: 40px;
  place-items: center;
  border-radius: 12px;
  background: var(--zy-color-brand);
  color: #fff;
  font-size: 20px;
}

.product-nav__actions,
.product-hero__actions,
.product-footer__links {
  display: flex;
  gap: 14px;
  align-items: center;
}

.product-link {
  color: var(--zy-color-text);
  text-decoration: none;
}

.product-button {
  display: inline-flex;
  min-height: 46px;
  align-items: center;
  justify-content: center;
  padding: 0 22px;
  border: 1px solid var(--zy-color-brand);
  border-radius: 12px;
  background: var(--zy-color-brand);
  color: #fff;
  font-weight: 700;
  text-decoration: none;
}

.product-button--small {
  min-height: 40px;
  padding-inline: 17px;
  border-radius: 10px;
}

.product-button--quiet {
  background: transparent;
  color: var(--zy-color-brand);
}

.product-hero {
  display: grid;
  min-height: 600px;
  align-items: center;
  gap: 72px;
  grid-template-columns: minmax(0, 1.2fr) minmax(320px, 0.8fr);
  padding: 72px 0 94px;
}

.product-eyebrow {
  margin: 0 0 14px;
  color: var(--zy-color-brand);
  font-size: 13px;
  font-weight: 750;
  letter-spacing: 0.12em;
}

.product-hero h1,
.section-heading h2,
.trust-section h2 {
  margin: 0;
  color: var(--zy-color-ink);
  letter-spacing: -0.035em;
}

.product-hero h1 {
  max-width: 680px;
  font-size: clamp(40px, 5.4vw, 68px);
  line-height: 1.08;
}

.product-lead {
  max-width: 660px;
  margin: 28px 0 30px;
  color: var(--zy-color-text);
  font-size: 18px;
  line-height: 1.8;
}

.product-note {
  margin: 18px 0 0;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.route-card {
  padding: 28px;
  border: 1px solid rgba(8, 125, 119, 0.2);
  border-radius: 26px;
  background: rgba(255, 255, 255, 0.86);
  box-shadow: 0 24px 70px rgba(28, 72, 82, 0.13);
  backdrop-filter: blur(16px);
}

.route-card__label {
  margin: 0 0 24px;
  color: var(--zy-color-muted);
  font-size: 12px;
  font-weight: 700;
}

.route-list {
  display: grid;
  gap: 0;
  margin: 0;
  padding: 0;
  list-style: none;
}

.route-list li {
  position: relative;
  display: grid;
  min-height: 90px;
  gap: 16px;
  align-items: start;
  grid-template-columns: 44px 1fr;
}

.route-list li:not(:last-child)::after {
  position: absolute;
  top: 42px;
  bottom: -2px;
  left: 21px;
  width: 2px;
  background: var(--zy-color-line);
  content: "";
}

.route-list__node {
  z-index: 1;
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border: 2px solid var(--zy-color-line);
  border-radius: 50%;
  background: #fff;
  color: var(--zy-color-muted);
  font-size: 12px;
  font-weight: 750;
}

.route-list__node--active {
  border-color: var(--zy-color-brand);
  background: var(--zy-color-brand);
  color: #fff;
  box-shadow: 0 0 0 7px var(--zy-color-brand-soft);
}

.route-list strong,
.route-list small {
  display: block;
}

.route-list strong {
  margin-top: 2px;
  color: var(--zy-color-ink);
  font-size: 17px;
}

.route-list small {
  margin-top: 5px;
  color: var(--zy-color-muted);
}

.capability-section {
  padding: 92px 0;
}

.section-heading {
  max-width: 680px;
}

.section-heading h2,
.trust-section h2 {
  font-size: clamp(30px, 4vw, 46px);
  line-height: 1.2;
}

.section-heading > p:last-child {
  margin: 18px 0 0;
  font-size: 16px;
}

.capability-grid {
  display: grid;
  gap: 18px;
  margin-top: 42px;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.capability-card {
  min-height: 238px;
  padding: 26px;
  border: 1px solid var(--zy-color-line);
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.8);
}

.capability-card > span {
  color: var(--zy-color-brand);
  font-size: 12px;
  font-weight: 750;
}

.capability-card h3 {
  margin: 52px 0 12px;
  color: var(--zy-color-ink);
  font-size: 20px;
}

.capability-card p {
  margin: 0;
  color: var(--zy-color-muted);
}

.trust-section {
  display: grid;
  gap: 60px;
  align-items: center;
  grid-template-columns: 1fr 1fr;
  margin-block: 28px 92px;
  padding: 46px;
  border-radius: 26px;
  background: var(--zy-color-ink);
  color: #dbe7eb;
}

.trust-section h2 {
  color: #fff;
}

.trust-section ul {
  display: grid;
  gap: 16px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.trust-section li {
  position: relative;
  padding-left: 28px;
}

.trust-section li::before {
  position: absolute;
  top: 0.2em;
  left: 0;
  color: #6ed1c8;
  content: "✓";
}

.product-footer {
  display: flex;
  min-height: 94px;
  align-items: center;
  justify-content: space-between;
  border-top: 1px solid var(--zy-color-line);
  color: var(--zy-color-muted);
  font-size: 12px;
}

.product-footer a {
  color: var(--zy-color-text);
  text-decoration: none;
}

@media (max-width: 860px) {
  .product-hero {
    gap: 44px;
    grid-template-columns: 1fr;
    padding-top: 48px;
  }

  .route-card {
    max-width: 600px;
  }

  .capability-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .trust-section {
    gap: 32px;
    grid-template-columns: 1fr;
  }
}

@media (max-width: 540px) {
  .product-nav,
  .product-hero,
  .capability-section,
  .trust-section,
  .product-footer {
    width: min(100% - 32px, 1120px);
  }

  .product-nav {
    min-height: 68px;
  }

  .product-nav__actions .product-link {
    display: none;
  }

  .product-hero {
    min-height: auto;
    padding: 52px 0 68px;
  }

  .product-hero h1 {
    font-size: 40px;
  }

  .product-lead {
    font-size: 16px;
  }

  .product-hero__actions {
    align-items: stretch;
    flex-direction: column;
  }

  .route-card {
    padding: 22px;
    border-radius: 20px;
  }

  .capability-section {
    padding: 70px 0;
  }

  .capability-grid {
    grid-template-columns: 1fr;
  }

  .capability-card {
    min-height: 200px;
  }

  .capability-card h3 {
    margin-top: 34px;
  }

  .trust-section {
    margin-bottom: 68px;
    padding: 30px 24px;
  }

  .product-footer {
    gap: 14px;
    align-items: flex-start;
    flex-direction: column;
    justify-content: center;
    padding-block: 24px;
  }
}
</style>
