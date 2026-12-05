# Video Plan One-Click Hotfix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the existing video-plan quick action submit exactly one saved-plan request while preserving all other quick-prompt behavior.

**Architecture:** Keep the existing Vue page, SSE endpoint, backend plan persistence, and `script` event handler. Add one behavior-level Node test that executes the page functions in a small harness, then make the smallest page change: branch the plan prompt into `send()` and acquire the existing loading lock before the first asynchronous wait.

**Tech Stack:** Vue 3 Composition API, TypeScript, Vite, Node.js built-in test/assert modules.

## Global Constraints

- Modify only `frontend/src/views/content/TopicChatView.vue` and create `frontend/scripts/test-video-plan-quick-action.mjs`.
- Do not add dependencies, APIs, schemas, migrations, backend changes, model calls, video tasks, uploads, or publishing.
- Other quick prompts continue to fill the composer without submitting.
- The production release is separate `TKT-AI-107` and requires backup, rollback, baseline comparison, and user action-time approval.
- This project is not a Git repository; do not create commits or claim branch/worktree isolation. Freeze evidence with file hashes instead.

---

### Task 1: Add the failing one-click behavior test

**Files:**
- Create: `frontend/scripts/test-video-plan-quick-action.mjs`
- Read: `frontend/src/views/content/TopicChatView.vue`

**Interfaces:**
- Consumes: `applyQuickPrompt(prompt: string): Promise<void> | void` and `send(): Promise<void>` from the Vue script block.
- Produces: an executable regression test for prompt routing, synchronous duplicate locking, exact submitted content, request count, and button copy.

- [x] **Step 1: Create a function-extraction test harness**

Use Node's `fs`, `assert`, and `node:test`, plus the installed `typescript` package to extract and execute `applyQuickPrompt` and `send` from the real Vue source. The harness must provide refs for `input`, `loading`, `messages`, `interrupted`, `referenceIsCurrent`, and `conversationId`, a controlled first `scrollToBottom()` promise, and a recording `postSse()` stub.

- [x] **Step 2: Assert the approved behavior**

The test must assert:

```js
assert.equal(lockedBeforeFirstScrollResolves, true);
assert.deepEqual(submittedMessages, ["生成视频方案"]);
assert.equal(messages.value.length, 2);
assert.equal(postCalls.length, 1);
assert.equal(otherPromptSendCalls, 0);
assert.match(source, />\s*\{\{\s*prompt === "生成视频方案" \? "一键生成视频方案" : prompt\s*\}\}\s*</);
```

- [x] **Step 3: Run the dedicated test and record the expected red result**

Run:

```powershell
node --test scripts/test-video-plan-quick-action.mjs
```

Expected: FAIL because the current `applyQuickPrompt` never calls `send()` and the template still renders “生成视频方案”.

### Task 2: Implement the minimum page fix

**Files:**
- Modify: `frontend/src/views/content/TopicChatView.vue`
- Test: `frontend/scripts/test-video-plan-quick-action.mjs`

**Interfaces:**
- Consumes: existing `input`, `loading`, and `send()` state; existing `/topics/${topicId}/chat` SSE call.
- Produces: `applyQuickPrompt(prompt: string): Promise<void>` with one auto-submit branch; `send()` owns a synchronous pre-await loading lock.

- [x] **Step 1: Make only the plan prompt auto-submit**

Implement:

```ts
async function applyQuickPrompt(prompt: string) {
  if (prompt === "生成视频方案") {
    if (loading.value) return;
    input.value = prompt;
    await send();
    return;
  }
  input.value = input.value ? `${input.value.trim()}，${prompt}` : prompt;
}
```

- [x] **Step 2: Acquire the duplicate guard before the first await**

In `send()`, keep the existing empty/loading guard, then set `loading.value = true` immediately before clearing input and appending messages. Remove the later assignment after `await scrollToBottom()`.

- [x] **Step 3: Expose explicit one-click copy**

Render the quick-action label as:

```vue
{{ prompt === "生成视频方案" ? "一键生成视频方案" : prompt }}
```

Keep the submitted prompt value exactly “生成视频方案”.

- [x] **Step 4: Re-run the dedicated test**

Run:

```powershell
node --test scripts/test-video-plan-quick-action.mjs
```

Expected: PASS with one request, two appended messages, synchronous loading lock, exact prompt content, no residual duplicate prompt, and no auto-submit for the other three prompts.

### Task 3: Verify and freeze the local release candidate

**Files:**
- Verify: `frontend/src/views/content/TopicChatView.vue`
- Verify: `frontend/scripts/test-video-plan-quick-action.mjs`
- Update status/evidence only: `../../Tickets.md`

**Interfaces:**
- Consumes: Task 2 implementation and test.
- Produces: reproducible local approval evidence for the separate production release Ticket.

- [x] **Step 1: Run the relevant existing frontend behavior tests**

Run:

```powershell
node --test scripts/test-video-plan-quick-action.mjs scripts/test-login-password-toggle.mjs
```

Expected: all tests PASS.

- [x] **Step 2: Run strict type checking**

Run:

```powershell
npm run typecheck
```

Expected: exit code 0 with no TypeScript errors.

- [x] **Step 3: Build the production frontend**

Run:

```powershell
npm run build
```

Expected: exit code 0 and Vite production assets emitted from the authoritative frontend source.

- [x] **Step 4: Freeze evidence without a Git commit**

Record SHA256 for the changed Vue file, dedicated test, and production asset manifest. Update `TKT-AI-106` with the red/green result, typecheck/build result, hashes, remaining risk, and `APPROVE` or `REVISE`. Do not activate `TKT-AI-107` or touch the server without the user's release approval.
