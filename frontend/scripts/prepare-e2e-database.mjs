import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const backendDirectory = resolve(scriptDirectory, "../../backend");
const env = {
  ...process.env,
  DATABASE_URL: "sqlite+aiosqlite:///../data/devia-e2e.db",
  LANGGRAPH_STRICT_MSGPACK: "true",
};
const result = spawnSync(
  process.env.DEVIA_UV_EXECUTABLE ?? "uv",
  ["run", "--locked", "alembic", "upgrade", "head"],
  { cwd: backendDirectory, env, stdio: "inherit" },
);

if (result.error) throw result.error;
if (result.status !== 0) process.exit(result.status ?? 1);
