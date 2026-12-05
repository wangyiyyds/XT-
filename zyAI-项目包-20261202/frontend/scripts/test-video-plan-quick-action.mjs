import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = fs.readFileSync(
  new URL("../src/views/content/TopicChatView.vue", import.meta.url),
  "utf8",
);
const scriptPlanMessageSource = fs.readFileSync(
  new URL("../src/utils/scriptPlanMessage.ts", import.meta.url),
  "utf8",
);

function extractFunction(moduleSource, name) {
  const functionStart = moduleSource.indexOf(`function ${name}(`);
  assert.notEqual(functionStart, -1, `${name} must exist`);
  const start = moduleSource.slice(functionStart - 6, functionStart) === "async "
    ? functionStart - 6
    : functionStart;
  const parametersStart = moduleSource.indexOf("(", functionStart);
  let parameterDepth = 0;
  let parametersEnd = -1;
  for (let index = parametersStart; index < moduleSource.length; index += 1) {
    if (moduleSource[index] === "(") parameterDepth += 1;
    if (moduleSource[index] === ")") parameterDepth -= 1;
    if (parameterDepth === 0) {
      parametersEnd = index;
      break;
    }
  }
  const bodyStart = moduleSource.indexOf("{", parametersEnd);
  let bodyDepth = 0;
  for (let index = bodyStart; index < moduleSource.length; index += 1) {
    if (moduleSource[index] === "{") bodyDepth += 1;
    if (moduleSource[index] === "}") bodyDepth -= 1;
    if (bodyDepth === 0) return moduleSource.slice(start, index + 1);
  }
  throw new Error(`${name} body is incomplete`);
}

async function runTypeScript(moduleSource) {
  const javascript = ts.transpileModule(moduleSource, {
    compilerOptions: {
      module: ts.ModuleKind.ES2022,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  return import(`data:text/javascript,${encodeURIComponent(javascript)}`);
}

test("the chat page generates copy through the composer without a separate action", () => {
  assert.doesNotMatch(source, /class="copy-generate-action"/);
  assert.doesNotMatch(source, /@click="generateCopy"/);
  assert.doesNotMatch(source, />\s*生成文案\s*</);
  assert.doesNotMatch(source, /生成分镜方案/);
  assert.match(source, /placeholder="输入生成或修改要求…"/);
});

test("completed assistant copy exposes a copy action", () => {
  assert.match(source, /class="message-copy-action"/);
  assert.match(source, /@click="copyAssistantMessage\(message\)"/);
  assert.match(source, /文案已复制/);
});

test("ordinary quick prompts fill the composer without submitting", async () => {
  const applyQuickPromptSource = extractFunction(source, "applyQuickPrompt");
  const result = (await runTypeScript(`
const input = { value: "已有要求" };
${applyQuickPromptSource}
await applyQuickPrompt("优化标题");
export default input.value;
`)).default;

  assert.equal(result, "已有要求，优化标题");
});

test("composer revisions remain conversational", async () => {
  const sendSource = extractFunction(source, "send");
  const result = (await runTypeScript(`
const input = { value: "换成更自然的语气" };
const loading = { value: false };
const calls = [];
async function submit(content, generationType) { calls.push([content, generationType]); }
${sendSource}
await send();
export default calls;
`)).default;

  assert.deepEqual(result, [["换成更自然的语气", "chat"]]);
});

test("legacy script JSON is rendered as continuous conversational copy", async () => {
  const { formatScriptPlanMessage, parseScriptPlanMessage } =
    await runTypeScript(scriptPlanMessageSource);
  const content = JSON.stringify({
    title: "Java入门：轻松搭建环境",
    total_duration: 60,
    target_platform: "douyin",
    scenes: [
      {
        index: 1,
        duration: 8,
        narration: "先装好JDK，再写下第一行Java代码。",
        visual_description: "展示JDK下载页面和编辑器",
        text_overlay: "Java环境搭建",
      },
    ],
    bgm_suggestion: "轻快电子音乐",
    hashtags: ["#Java", "#编程入门"],
  });

  const plan = parseScriptPlanMessage(content);
  assert.ok(plan);
  const rendered = formatScriptPlanMessage(plan);
  assert.match(rendered, /## 口播文案：Java入门：轻松搭建环境/);
  assert.match(rendered, /先装好JDK，再写下第一行Java代码。/);
  assert.doesNotMatch(rendered, /视频时长/);
  assert.doesNotMatch(rendered, /拍摄提示/);
  assert.doesNotMatch(rendered, /展示JDK下载页面和编辑器/);
  assert.doesNotMatch(rendered, /轻快电子音乐/);
  assert.doesNotMatch(rendered, /分镜 1/);
  assert.doesNotMatch(rendered, /字幕：/);
  assert.doesNotMatch(rendered, /^已生成完整文案：/);
});

test("the chat page distinguishes saved scripts from conversational copy", () => {
  assert.match(source, /message\.generation_type === "script"/);
  assert.match(source, /formatScriptPlanMessage\(plan\)/);
  assert.match(source, /generation_type: generationType/);
  assert.doesNotMatch(source, /message\.generation_type === undefined && generatedPlan/);
});

test("legacy conversations stay fully readable even when a saved script exists", async () => {
  const displayContentSource = extractFunction(source, "displayContent");
  const content = JSON.stringify({
    title: "历史对话文案",
    total_duration: 65,
    target_platform: "douyin",
    scenes: [
      {
        index: 1,
        duration: 65,
        narration: "这是历史对话中的完整口播内容。",
        visual_description: "主播正面讲解",
        text_overlay: "历史文案",
      },
    ],
    bgm_suggestion: "轻快音乐",
    hashtags: ["#历史对话"],
  });
  const rendered = (await runTypeScript(`
${scriptPlanMessageSource}
${displayContentSource}
const content = ${JSON.stringify(content)};
export default {
  legacy: displayContent({ role: "assistant", content }),
  chat: displayContent({ role: "assistant", content, generation_type: "chat" }),
  script: displayContent({ role: "assistant", content, generation_type: "script" }),
};
`)).default;

  assert.match(rendered.legacy, /这是历史对话中的完整口播内容/);
  assert.match(rendered.chat, /这是历史对话中的完整口播内容/);
  assert.equal(rendered.script, "已生成完整文案：历史对话文案");
});

test("saved copy recovery falls back to the latest topic script", () => {
  assert.match(source, /\/topics\/\$\{topicId\}\/latest-script/);
  assert.match(source, /<MarkdownMessage/);
});

test("the interruption notice does not falsely promise that partial content was saved", () => {
  assert.match(source, /临时内容可能不会保存/);
  assert.doesNotMatch(source, /已收到的内容已保留/);
});
