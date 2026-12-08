import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';

const source = new URL('../src/', import.meta.url);
const palette = readFileSync(new URL('styles/colors.css', source), 'utf8');
const definitions = Object.fromEntries([...palette.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, key, value]) => [key, value]));
function resolve(name) {
  const value = definitions[`--color-${name}`];
  assert.ok(value, name);
  const reference = /^var\(--color-([\w-]+)\)$/.exec(value);
  return reference ? resolve(reference[1]) : value;
}
function luminosity(value) {
  const rgb = value.slice(1).match(/../g).map(channel => parseInt(channel, 16) / 255).map(channel =>
    channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
  return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722;
}
function contrast(first, second) {
  const values = [luminosity(resolve(first)), luminosity(resolve(second))].sort((a, b) => b - a);
  return (values[0] + 0.05) / (values[1] + 0.05);
}

test('navy and semantic roles keep AA contrast for normal text', () => {
  assert.equal(resolve('primary'), '#223F63');
  const pairs = [
    ['on-primary', 'primary'], ['on-primary', 'primary-hover'], ['on-primary', 'primary-active'],
    ['on-primary', 'danger'], ['sidebar-text', 'primary'], ['sidebar-text', 'sidebar-hover'],
    ['primary', 'selection'], ['focus', 'surface'], ['text-primary', 'background'],
    ['text-muted', 'surface-alt'], ['text-secondary', 'surface'], ['disabled-text', 'disabled-bg'],
    ['success', 'success-bg'], ['warning', 'warning-bg'], ['danger', 'danger-bg'], ['info', 'info-bg'],
  ];
  for (const pair of pairs) assert.ok(contrast(...pair) >= 4.5, pair.join(' on '));
});

test('UI source uses the shared palette for literal hex and RGB colors', () => {
  for (const entry of readdirSync(source, { recursive: true, withFileTypes: true })) {
    if (entry.name === 'colors.css' || !/\.(css|jsx|js)$/.test(entry.name) || /\.test\./.test(entry.name)) continue;
    const content = readFileSync(`${entry.parentPath}/${entry.name}`, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    assert.doesNotMatch(content, /#[0-9a-f]{3}(?:[0-9a-f]{1}|[0-9a-f]{3}|[0-9a-f]{5})?\b|\brgba?\(\s*\d+/i, entry.name);
    assert.doesNotMatch(content, /var\(--[\w-]*var\(/, entry.name);
  }
});
