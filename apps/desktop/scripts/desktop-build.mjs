import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const desktop = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const core = resolve(desktop, "../../packages/bess-core");
const binaries = resolve(desktop, "src-tauri/binaries");
const work = resolve(desktop, ".sidecar-build");
const mode = process.argv[2];

function run(program, args, cwd) {
  const result = spawnSync(program, args, { cwd, stdio: "inherit" });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

if (!["dev", "build", "sidecar"].includes(mode)) {
  throw new Error("Usage: node scripts/desktop-build.mjs dev|build|sidecar");
}
if (process.platform !== "win32" || process.arch !== "x64") {
  throw new Error("BESS Design Studio packaging requires Windows x64.");
}

mkdirSync(binaries, { recursive: true });
mkdirSync(work, { recursive: true });
run("uv", [
  "run", "--locked", "--group", "build", "--group", "battery", "pyinstaller",
  "--noconfirm", "--onefile", "--name", "bess-core-x86_64-pc-windows-msvc",
  "--copy-metadata", "pybamm", "--collect-all", "pybamm", "--collect-all", "pybammsolvers",
  // SciPy and PyBaMM resolve these modules dynamically in numerical worker processes.
  "--hidden-import", "scipy._external.array_api_compat.numpy.fft", "--hidden-import", "anytree",
  "--additional-hooks-dir", resolve(desktop, "scripts"),
  "--add-data", resolve(core, "src/bess_core/study_demo.json") + ";bess_core",
  "--distpath", binaries, "--workpath", work, "--specpath", work,
  resolve(desktop, "scripts/sidecar_entry.py"),
], core);

if (mode !== "sidecar") {
  const npmCli = process.env.npm_execpath;
  if (!npmCli) throw new Error("Launch the desktop build through npm.");
  run(process.execPath, [npmCli, "run", mode], desktop);
}
