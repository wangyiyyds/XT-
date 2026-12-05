import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import ts from "typescript";

const utilitySource = fs.readFileSync(
  new URL("../src/utils/markdown.ts", import.meta.url),
  "utf8",
);
const componentSource = fs.readFileSync(
  new URL("../src/components/MarkdownMessage.vue", import.meta.url),
  "utf8",
);

async function loadUtility() {
  const javascript = ts.transpileModule(utilitySource, {
    compilerOptions: {
      module: ts.ModuleKind.ES2022,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  return import(`data:text/javascript,${encodeURIComponent(javascript)}`);
}

test("assistant markdown is split into semantic blocks", async () => {
  const { parseMarkdownBlocks } = await loadUtility();
  const blocks = parseMarkdownBlocks(
    "## 口播文案\n\n### 文案信息\n- 目标人群：家长\n- 视频时长：60秒",
  );

  assert.deepEqual(blocks, [
    { type: "heading", level: 2, content: "口播文案" },
    { type: "heading", level: 3, content: "文案信息" },
    {
      type: "list",
      ordered: false,
      items: ["目标人群：家长", "视频时长：60秒"],
    },
  ]);
});

test("inline markdown supports emphasis but rejects dangerous links", async () => {
  const { parseInlineMarkdown, safeMarkdownHref } = await loadUtility();

  assert.deepEqual(parseInlineMarkdown("**重点** 和 `字段`"), [
    { type: "strong", content: "重点" },
    { type: "text", content: " 和 " },
    { type: "code", content: "字段" },
  ]);
  assert.equal(safeMarkdownHref("javascript:alert(1)"), null);
  assert.equal(safeMarkdownHref("data:text/html,bad"), null);
  assert.equal(safeMarkdownHref("https://example.com/path"), "https://example.com/path");
});

test("markdown copy text keeps readable content without formatting markers", async () => {
  const { markdownToPlainText } = await loadUtility();

  assert.equal(
    markdownToPlainText("## 夜市指南\n\n**开头：**今晚带你吃遍夜市。\n\n- 烤串\n- 锅盔"),
    "夜市指南\n\n开头：今晚带你吃遍夜市。\n\n- 烤串\n\n- 锅盔",
  );
});

test("markdown component never injects raw html", () => {
  assert.doesNotMatch(componentSource, /v-html/);
  assert.match(componentSource, /MarkdownInline/);
});
