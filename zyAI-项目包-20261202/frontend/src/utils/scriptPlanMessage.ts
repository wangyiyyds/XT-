import type { ScriptPlan, ScriptScene } from "@/types/api";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isScriptScene(value: unknown): value is ScriptScene {
  return (
    isRecord(value) &&
    typeof value.index === "number" &&
    typeof value.duration === "number" &&
    typeof value.narration === "string" &&
    typeof value.visual_description === "string" &&
    typeof value.text_overlay === "string"
  );
}

export function parseScriptPlanMessage(content: string): ScriptPlan | null {
  const source = content.trim();
  if (!source.startsWith("{")) return null;

  try {
    const value: unknown = JSON.parse(source);
    if (
      !isRecord(value) ||
      typeof value.title !== "string" ||
      typeof value.total_duration !== "number" ||
      !["douyin", "kuaishou", "wechat"].includes(String(value.target_platform)) ||
      !Array.isArray(value.scenes) ||
      !value.scenes.every(isScriptScene) ||
      typeof value.bgm_suggestion !== "string" ||
      !Array.isArray(value.hashtags) ||
      !value.hashtags.every((tag) => typeof tag === "string")
    ) {
      return null;
    }
    return value as unknown as ScriptPlan;
  } catch {
    return null;
  }
}

export function formatScriptPlanMessage(plan: ScriptPlan): string {
  const lines = [
    `## 口播文案：${plan.title}`,
    "",
    "### 口播脚本",
  ];

  for (const scene of plan.scenes) {
    lines.push("", scene.narration);
  }

  return lines.join("\n");
}
