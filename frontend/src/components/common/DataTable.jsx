import { useContext, useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Columns3, RefreshCw, Search, SlidersHorizontal, X } from 'lucide-react';
import { tablePagination, tableRows, visibleTableColumns } from './dataTableModel.js';
import { TableAccount } from './tablePreferences.js';
import { useTableQuery } from './useTableQuery.js';
import './dataTable.css';

function readVisibility(key) {
  if (!key) return {};
  try {
    const saved = JSON.parse(localStorage.getItem(key) || '{}');
    return Object.fromEntries(Object.entries(saved).filter(([, value]) => typeof value === 'boolean'));
  } catch {
    return {};
  }
}

/**
 * @template Row
 * @typedef {{id: string, label: string, required?: boolean, hidden?: boolean, searchable?: boolean,
 * sortable?: boolean, value?: (row: Row) => string|number|null|undefined, sortValue?: (row: Row) => string|number|null,
 * render?: (row: Row) => import('react').ReactNode}} Column
 */

/** @template Row
 * @param {{id:string, title:string, rows?:Row[], columns:Column<Row>[], rowKey:(row:Row)=>string|number,
 * status?:string, error?:string, onRefresh?:()=>void, empty?:string, searchLabel?:string,
 * filters?:Array<{id:string,label:string, type?:string,advanced?:boolean,options?:Array<{value:string,label:string}>,value?:(row:Row)=>unknown}>,
 * remote?:{controls:ReturnType<typeof useTableQuery>, total:number}, pageSizes?:number[]}} props
 */
export function DataTable({ id, ...props }) {
  const account = useContext(TableAccount);
  const key = account ? `vinfast.table.columns.v1:${encodeURIComponent(account)}:${id}` : null;
  return <TableContent key={key || id} storageKey={key} {...props} />;
}

function TableContent({ storageKey, title, rows = [], columns, rowKey, onRefresh, empty = 'Chưa có dữ liệu.',
  status = 'ready', error, searchLabel = 'Tìm trong bảng…', filters = [], remote, pageSizes = [10, 25, 50] }) {
  const local = useTableQuery({ pageSize: pageSizes[0] });
  const controls = remote?.controls || local;
  const { input, query, setPage } = controls;
  const [preferences, setPreferences] = useState(() => readVisibility(storageKey));
  const visible = visibleTableColumns(columns, preferences);
  const optional = columns.filter(column => !column.required);
  const results = remote ? rows : tableRows(rows, columns, query, filters);
  const total = remote ? remote.total : results.length;
  const { pages, current, start, end } = tablePagination(total, query.page, query.pageSize);
  const items = remote ? results : results.slice(start, end);
  const filtered = Boolean(query.search || Object.values(query.filters).some(Boolean));
  useEffect(() => {
    if (status === 'ready' && query.page > current) setPage(current);
  }, [current, query.page, setPage, status]);

  function saveColumns(next) {
    setPreferences(next);
    if (storageKey) {
      try { localStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* UI stays usable with storage disabled. */ }
    }
  }

  const advancedFilters = filters.filter(item => item.advanced);
  const advancedActive = advancedFilters.filter(item => query.filters[item.id]).length;
  const renderFilter = filter => filter.type === 'date'
        ? <label className="admin-table-date" key={filter.id}>{filter.label}
          <input type="date" value={query.filters[filter.id] || ''} onChange={event => controls.setFilter(filter.id, event.target.value)} />
        </label>
        : <select key={filter.id} aria-label={filter.label} value={query.filters[filter.id] || ''}
          onChange={event => controls.setFilter(filter.id, event.target.value)}>
          <option value="">{filter.label}</option>
          {filter.options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>;

  return <div className="admin-table">
    <div className="admin-table-toolbar">
      <label className="admin-table-search">
        <Search size={17} aria-hidden="true" />
        <input type="search" aria-label={searchLabel} placeholder={searchLabel} value={input} maxLength={120}
          onChange={event => controls.setInput(event.target.value)} />
        {input && <button type="button" aria-label="Xóa từ khóa" onClick={() => controls.setInput('')}><X size={16} /></button>}
      </label>
      <div className="admin-table-filters">
        {filters.filter(item => !item.advanced).map(renderFilter)}
        {advancedFilters.length > 0 && <details className="admin-column-menu admin-advanced-filters">
          <summary><SlidersHorizontal size={16} aria-hidden="true" /> Bộ lọc nâng cao{advancedActive ? ` (${advancedActive})` : ''}</summary>
          <div className="admin-column-options">{advancedFilters.map(renderFilter)}</div>
        </details>}
      </div>
      {(filtered || input) && <button type="button" onClick={controls.reset}>Xóa bộ lọc</button>}
      <div className="admin-table-tools">
        {!!optional.length && <details className="admin-column-menu">
          <summary><Columns3 size={16} aria-hidden="true" /> Cột hiển thị</summary>
          <div className="admin-column-options">
            {columns.map(column => <label key={column.id}>
              <input type="checkbox" disabled={column.required} checked={visible.includes(column)}
                onChange={event => saveColumns({ ...preferences, [column.id]: event.target.checked })} />
              <span>{column.label}</span>
            </label>)}
            <button type="button" onClick={() => saveColumns({})}>Khôi phục mặc định</button>
          </div>
        </details>}
        {onRefresh && <button type="button" onClick={onRefresh} disabled={status === 'loading'}>
          <RefreshCw size={16} aria-hidden="true" /> Làm mới
        </button>}
      </div>
    </div>
    {status === 'loading' ? <p className="admin-table-state" role="status">Đang tải dữ liệu…</p>
      : status === 'error' ? <p className="admin-table-state admin-table-error" role="alert">
        {error || 'Không thể tải dữ liệu.'} {onRefresh && <button type="button" onClick={onRefresh}>Thử lại</button>}
      </p> : !items.length ? <p className="admin-table-state">{filtered ? 'Không có kết quả phù hợp.' : empty}</p>
      : <div className="admin-table-scroll" role="region" aria-label={title} tabIndex={0}>
        <table aria-label={title}>
          <thead><tr>{visible.map(column => <th key={column.id} scope="col" data-column={column.id}
            aria-sort={query.sort.id === column.id ? (query.sort.order === 'asc' ? 'ascending' : 'descending') : undefined}>
            {column.sortable ? <button type="button" onClick={() => controls.setSort(column.id)}>
              {column.label} {query.sort.id === column.id && (query.sort.order === 'asc' ? <ArrowUp size={14} /> : <ArrowDown size={14} />)}
            </button> : column.label}
          </th>)}</tr></thead>
          <tbody>{items.map(row => <tr key={rowKey(row)}>{visible.map(column => <td key={column.id} data-column={column.id}>
            {column.render ? column.render(row) : column.value?.(row) ?? '—'}
          </td>)}</tr>)}</tbody>
        </table>
      </div>}
    {status === 'ready' && total > 0 && <div className="admin-table-pagination">
      <span>{start + 1}–{end} / {total}</span>
      <label>Số dòng<select value={query.pageSize} onChange={event => controls.setPageSize(Number(event.target.value))}>
        {pageSizes.map(size => <option key={size} value={size}>{size}</option>)}
      </select></label>
      <button type="button" aria-label="Trang trước" disabled={current <= 1}
        onClick={() => controls.setPage(current - 1)}><ChevronLeft size={17} /></button>
      <span aria-current="page" className="admin-table-current-page">Trang {current} / {pages}</span>
      <button type="button" aria-label="Trang sau" disabled={current >= pages}
        onClick={() => controls.setPage(current + 1)}><ChevronRight size={17} /></button>
    </div>}
  </div>;
}
