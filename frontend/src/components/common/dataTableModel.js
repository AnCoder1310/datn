const collator = new Intl.Collator('vi', { sensitivity: 'base', numeric: true });

export function normalizeSearch(value) {
  return String(value ?? '').trim().toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '').replace(/đ/g, 'd');
}

export function visibleTableColumns(columns, preferences) {
  return columns.filter(column => column.required || (preferences[column.id] ?? !column.hidden));
}

export function tableRows(rows, columns, query, filters) {
  const terms = normalizeSearch(query.search).split(/\s+/).filter(Boolean);
  const searchable = columns.filter(column => column.value && column.searchable !== false);
  const matches = rows.filter(row => {
    if (!filters.every(filter => {
      const selected = query.filters[filter.id];
      if (!selected) return true;
      if (filter.predicate) return filter.predicate(row, selected);
      return !filter.value || String(filter.value(row)) === selected;
    })) return false;
    if (!terms.length) return true;
    const combined = searchable.map(column => normalizeSearch(column.value(row))).join(' ');
    return terms.every(term => combined.includes(term));
  });
  const active = columns.find(column => column.id === query.sort.id);
  const value = active?.sortValue || active?.value;
  if (!value) return matches;
  const order = query.sort.order === 'asc' ? 1 : -1;
  return matches.sort((a, b) => {
    const left = value(a);
    const right = value(b);
    if (left == null || right == null) return Number(left == null) - Number(right == null);
    return order * (typeof left === 'number' && typeof right === 'number' ? left - right : collator.compare(left, right));
  });
}

export function tablePagination(total, page, pageSize) {
  const pages = Math.ceil(total / pageSize);
  const current = Math.max(1, Math.min(page, pages));
  const start = (current - 1) * pageSize;
  return { pages, current, start, end: Math.min(start + pageSize, total) };
}
