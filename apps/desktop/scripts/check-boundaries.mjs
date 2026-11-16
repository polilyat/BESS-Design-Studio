import { readFileSync, readdirSync } from 'node:fs';
import { dirname, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const source = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'src');
const failures = [];
for (const name of readdirSync(source, { recursive: true }).filter((name) => /\.tsx?$/.test(name))) {
  const path = resolve(source, name);
  const parts = name.split(sep);
  const contents = readFileSync(path, 'utf8');
  for (const entry of contents.matchAll(/(?:from\s+|import\s*)['"](\.[^'"]+)['"]/g)) {
    const target = relative(source, resolve(dirname(path), entry[1])).split(sep);
    if (parts[0] === 'features' && target[0] === 'app') failures.push(`${name} imports app`);
    if (parts[0] === 'shared' && (target[0] === 'app' || target[0] === 'features')) failures.push(`${name} imports a host or feature`);
  }
}
if (failures.length) throw new Error(failures.join('\n'));
