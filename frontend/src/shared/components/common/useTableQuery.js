import { useCallback, useEffect, useState } from 'react';

export function useTableQuery({ defaultSort = { id: '', order: 'desc' }, pageSize = 10 } = {}) {
  const [input, setInput] = useState('');
  const [query, setQuery] = useState({ search: '', filters: {}, sort: defaultSort, page: 1, pageSize });
  useEffect(() => {
    const value = input.trim();
    const timer = window.setTimeout(() => {
      setQuery(current => current.search === value ? current : { ...current, search: value, page: 1 });
    }, 275);
    return () => window.clearTimeout(timer);
  }, [input]);
  const setPage = useCallback(page => setQuery(current => ({ ...current, page })), []);
  return {
    input, query, setInput,
    setFilter: (id, value) => setQuery(current => ({ ...current, filters: { ...current.filters, [id]: value }, page: 1 })),
    reset: () => {
      setInput('');
      setQuery(current => ({ ...current, search: '', filters: {}, page: 1 }));
    },
    setPage,
    setPageSize: size => setQuery(current => ({ ...current, pageSize: size, page: 1 })),
    setSort: id => setQuery(current => ({ ...current, page: 1,
      sort: { id, order: current.sort.id === id && current.sort.order === 'asc' ? 'desc' : 'asc' } })),
  };
}
