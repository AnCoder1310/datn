import assert from 'node:assert/strict';
import test from 'node:test';
import { normalizeSearch, tablePagination, tableRows, visibleTableColumns } from '../src/shared/components/common/dataTableModel.js';

const columns = [
  { id: 'name', value: row => row.name, required: true },
  { id: 'location', value: row => row.location, hidden: true },
  { id: 'score', value: row => row.score },
  { id: 'due', value: row => row.label, sortValue: row => row.due },
  { id: 'action', required: true },
];
const rows = [
  { name: 'Đặng Thu Hà', location: 'Đà Nẵng', score: 2, due: 10, label: '10', status: 'open' },
  { name: 'Đặng Thu Nga', location: 'Đà Nẵng', score: 10, due: 2, label: '2', status: 'open' },
  { name: 'Thu Hiền', location: 'Hà Nội', score: null, due: null, label: '', status: 'closed' },
];

test('required columns survive preferences and hidden columns can be restored', () => {
  assert.deepEqual(visibleTableColumns(columns, { name: false, score: false, location: true, action: false }).map(c => c.id),
    ['name', 'location', 'due', 'action']);
  assert.deepEqual(visibleTableColumns(columns, {}).map(c => c.id), ['name', 'score', 'due', 'action']);
});

test('combines Vietnamese search with filters and numeric sorting without mutating records', () => {
  const result = tableRows(rows, columns, { search: ' DANG   Da Nang ', filters: { status: 'open' },
    sort: { id: 'score', order: 'desc' } }, [{ id: 'status', value: row => row.status }]);
  assert.equal(normalizeSearch('Đà Nẵng'), 'da nang');
  assert.deepEqual(result.map(row => row.score), [10, 2]);
  assert.deepEqual(rows.map(row => row.score), [2, 10, null]);
  const dated = tableRows(rows, columns, { search: '', filters: {}, sort: { id: 'due', order: 'asc' } }, []);
  assert.deepEqual(dated.map(row => row.due), [2, 10, null]);
});

test('clamps page after filtering and represents an empty table without phantom records', () => {
  assert.deepEqual(tablePagination(13, 5, 10), { pages: 2, current: 2, start: 10, end: 13 });
  assert.deepEqual(tablePagination(0, 3, 10), { pages: 0, current: 1, start: 0, end: 0 });
});
