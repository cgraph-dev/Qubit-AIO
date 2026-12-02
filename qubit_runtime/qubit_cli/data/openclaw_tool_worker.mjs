import { readFile, realpath } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const root = "/plugin";
const [sdkVersion, ...selected] = process.argv.slice(2);
const allowed = new Set(selected);
const readJson = async (path) => JSON.parse(await readFile(path, "utf8"));
const record = (value) => value !== null && typeof value === "object" && !Array.isArray(value);

async function run() {
  const sdk = await readJson(`${root}/node_modules/openclaw/package.json`);
  const pkg = await readJson(`${root}/package.json`);
  const manifest = await readJson(`${root}/openclaw.plugin.json`);
  const extensions = pkg.openclaw?.extensions;
  const declared = manifest.contracts?.tools;
  if (sdk.name !== "openclaw" || sdk.version !== sdkVersion ||
      typeof manifest.id !== "string" || !Array.isArray(extensions) || extensions.length !== 1 ||
      typeof extensions[0] !== "string" || !Array.isArray(declared) ||
      selected.length !== allowed.size || !allowed.size ||
      selected.some((name) => !/^[A-Za-z0-9_-]{1,64}$/.test(name) || !declared.includes(name))) {
    throw new Error("Unsupported package manifest or SDK version");
  }
  const entry = await realpath(resolve(root, extensions[0]));
  if (!entry.startsWith(`${root}/`) || !/\.(?:mjs|js)$/.test(entry)) {
    throw new Error("Expected one contained JavaScript entry point");
  }
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const request = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  const { default: plugin } = await import(pathToFileURL(entry).href);
  if (plugin?.id !== manifest.id || typeof plugin.register !== "function") {
    throw new Error("Unsupported OpenClaw plugin entry");
  }
  const tools = new Map();
  await plugin.register(Object.freeze({
    registrationMode: "tool-discovery",
    registerTool(tool) {
      if (!record(tool) || typeof tool.name !== "string") {
        throw new Error("Only static OpenClaw tool registration is supported");
      }
      if (!allowed.has(tool.name)) return;
      if (tools.has(tool.name) || typeof tool.description !== "string" ||
          !record(tool.parameters) || tool.parameters.type !== "object" ||
          typeof tool.execute !== "function") {
        throw new Error("Invalid or duplicate OpenClaw tool");
      }
      tools.set(tool.name, tool);
    },
  }));
  if (tools.size !== allowed.size) throw new Error("Selected tool was not registered");
  if (request.op === "list") {
    return [...tools.values()].map(({ name, description, parameters }) => ({
      name, description, inputSchema: parameters,
    }));
  }
  if (request.op !== "call" || !tools.has(request.name) || !record(request.args)) {
    throw new Error("Invalid tool request");
  }
  const tool = tools.get(request.name);
  const result = await tool.execute(request.id, request.args);
  if (!Array.isArray(result?.content) || result.content.some(
    (item) => item?.type !== "text" || typeof item.text !== "string",
  )) {
    throw new Error("Only text tool results are supported");
  }
  return {
    content: result.content.map(({ text }) => ({ type: "text", text })),
    isError: result.isError === true,
  };
}

process.stdout.write(JSON.stringify(await run()));
