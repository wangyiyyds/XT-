import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const values = new Map();
for (let index = 2; index < process.argv.length; index += 2) {
  const name = process.argv[index];
  const value = process.argv[index + 1];
  if (!name?.startsWith("--") || value === undefined) throw new Error(`Invalid argument: ${name || "<missing>"}`);
  const key = name.slice(2);
  values.set(key, [...(values.get(key) || []), value]);
}

const root = path.resolve(values.get("root")?.[0] || "");
const output = path.resolve(values.get("output")?.[0] || "");
if (!fs.statSync(root).isDirectory()) throw new Error(`Root is not a directory: ${root}`);
if (!values.has("output")) throw new Error("--output is required");

const relative = (file) => path.relative(root, file).split(path.sep).join("/");
const clean = (value) => value.replaceAll("\\", "/").replace(/^\.\//, "").replace(/\/$/, "");
const exclusions = (values.get("exclude") || []).map(clean);
const isExcluded = (file) => exclusions.some((entry) => file === entry || file.startsWith(`${entry}/`));
const files = new Map();

function collect(entry) {
  const resolved = path.resolve(root, entry);
  const rel = relative(resolved);
  if (rel.startsWith("../") || path.isAbsolute(rel)) throw new Error(`Include escapes root: ${entry}`);
  if (isExcluded(rel)) return;
  const stat = fs.lstatSync(resolved);
  if (stat.isSymbolicLink()) throw new Error(`Symbolic links are not allowed: ${rel}`);
  if (stat.isFile()) {
    files.set(rel, resolved);
    return;
  }
  if (!stat.isDirectory()) return;
  for (const name of fs.readdirSync(resolved).sort()) collect(path.join(resolved, name));
}

for (const entry of values.get("include") || ["."]) collect(entry);
const lines = [...files.entries()]
  .sort(([left], [right]) => left.localeCompare(right, "en"))
  .map(([rel, file]) => `${crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex").toUpperCase()}  ${rel}`);
fs.mkdirSync(path.dirname(output), { recursive: true });
fs.writeFileSync(output, `${lines.join("\n")}\n`, "utf8");
console.log(`HASHED=${lines.length}`);

