import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

// Role boundaries of the frontend (docs/architecture/DEPENDENCY_RULES.md).
const SRC = fileURLToPath(new URL('../src/', import.meta.url));
const ROLES = ['admin', 'advisor', 'customer'];
const IMPORT = /(?:import|export)\s[^'"]*?from\s*['"](\.[^'"]+)['"]|import\s*\(\s*['"](\.[^'"]+)['"]\s*\)|import\s+['"](\.[^'"]+)['"]/g;

function files(dir) {
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter(entry => entry.isFile() && /\.(jsx?|mjs)$/.test(entry.name))
    .map(entry => path.join(entry.parentPath, entry.name));
}
function resolveImport(from, spec) {
  const base = path.resolve(path.dirname(from), spec);
  return ['', '.js', '.jsx', '.mjs', '.json', '/index.js', '/index.jsx'].map(ext => base + ext)
    .find(candidate => existsSync(candidate) && statSync(candidate).isFile());
}
function edges() {
  return files(SRC).flatMap(file => [...readFileSync(file, 'utf8').matchAll(IMPORT)].map(match => {
    const target = resolveImport(file, match[1] || match[2] || match[3]);
    return { from: path.relative(SRC, file), to: target && path.relative(SRC, target), spec: match[1] || match[2] || match[3] };
  }));
}
const area = file => file.match(/^modules\/(\w+)\//)?.[1] ?? file.split('/')[0];

test('every relative import resolves', () => {
  assert.deepEqual(edges().filter(edge => !edge.to).map(edge => `${edge.from} -> ${edge.spec}`), []);
});

test('a role module never imports another role module', () => {
  const violations = edges().filter(({ from, to }) => ROLES.includes(area(from)) && ROLES.includes(area(to)) && area(from) !== area(to));
  assert.deepEqual(violations.map(edge => `${edge.from} -> ${edge.to}`), []);
});

test('shared code never imports a role module or a route', () => {
  const violations = edges().filter(({ from, to }) => area(from) === 'shared' && (ROLES.includes(area(to)) || area(to) === 'app'));
  assert.deepEqual(violations.map(edge => `${edge.from} -> ${edge.to}`), []);
});

test('each role area has its own route guarded for that role', () => {
  const guarded = {
    'app/admin/layout.jsx': ["'manager'", "'showroom_manager'"],
    'app/admin/page.jsx': ["'manager'"],
    'app/admin/showroom/page.jsx': ["'showroom_manager'"],
    'app/advisor/layout.jsx': ["'advisor'"],
    'app/customer/layout.jsx': ["'customer'"],
  };
  for (const [file, roles] of Object.entries(guarded)) {
    const source = readFileSync(path.join(SRC, file), 'utf8');
    assert.match(source, /<RoleGuard roles=\{\[/, file);
    const declared = source.match(/roles=\{\[([^\]]*)\]\}/)[1].split(',').map(item => item.trim()).filter(Boolean);
    assert.deepEqual(declared.sort(), roles.sort(), file);
  }
});

test('role API clients only call endpoints of their own role area', () => {
  const rules = {
    'modules/admin/api/adminSalesApi.js': /^\/sales-copilot\/(manager\/|customers\/\$\{customerId\}\/transfer)/,
    'modules/customer/api/customerPortalApi.js': /^\/sales-copilot\/customer\/me\//,
    'shared/api/publicApi.js': /^\/sales-copilot\/public\//,
  };
  for (const [file, allowed] of Object.entries(rules)) {
    const paths = [...readFileSync(path.join(SRC, file), 'utf8').matchAll(/(?:request|mutate)\(\s*[`'](\/[^`'?]+)/g)].map(match => match[1]);
    assert.ok(paths.length > 0, file);
    for (const endpoint of paths) assert.match(endpoint, allowed, `${file} calls ${endpoint}`);
  }
  const advisor = readFileSync(path.join(SRC, 'modules/advisor/api/salesCopilotApi.js'), 'utf8');
  assert.doesNotMatch(advisor, /\/sales-copilot\/(manager|showroom-manager|customer\/me)\//);
});
