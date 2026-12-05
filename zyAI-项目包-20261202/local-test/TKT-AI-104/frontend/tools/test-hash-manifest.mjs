import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const tool = fileURLToPath(new URL("./hash-manifest.mjs", import.meta.url));
const root = fileURLToPath(new URL("./fixtures/hash-case/", import.meta.url));

test("manifest hashes files in stable relative-path order and honors exclusions", () => {
  const output = path.join(root, "manifest.actual.sha256");

  const run = spawnSync(process.execPath, [
    tool,
    "--root", root,
    "--output", output,
    "--include", "a.txt",
    "--include", "nested",
    "--exclude", "skip.txt",
    "--exclude", "manifest.actual.sha256",
  ], { encoding: "utf8" });

  assert.equal(run.status, 0, run.stderr || run.stdout);
  assert.equal(
    fs.readFileSync(output, "utf8"),
    [
      "E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855  a.txt",
      "F2CA1BB6C7E907D06DAFE4687E579FCE76B37E4E93B7605022DA52E6CCC26FD2  nested/z.txt",
      "",
    ].join("\n"),
  );
});
