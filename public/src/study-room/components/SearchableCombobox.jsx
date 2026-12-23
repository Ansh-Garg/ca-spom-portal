import React, { useState, useRef, useEffect, useMemo } from 'react';
import { IconCheck, IconChevronDown, IconPlus, IconSearch } from '../icons.jsx';

export default function SearchableCombobox({
  label,
  value,
  options = [], // [{ value, label, sublabel, badge, meta }]
  placeholder = 'Search...',
  allowEmpty = false,
  emptyLabel = 'All chapters',
  onChange,
  onAddNew = null,
  addNewLabel = 'Add chapter',
  className = '',
  id = '',
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIdx, setActiveIdx] = useState(0);
  const [newName, setNewName] = useState('');
  const wrapRef = useRef(null);
  const inputRef = useRef(null);

  const selected = useMemo(
    () => options.find((o) => o.value === value) || null,
    [options, value],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = allowEmpty ? [{ value: '', label: emptyLabel, isEmpty: true }, ...options] : options;
    if (!q) return list;
    return list.filter((o) => (
      String(o.label || '').toLowerCase().includes(q)
      || String(o.sublabel || '').toLowerCase().includes(q)
      || String(o.value || '').toLowerCase().includes(q)
    ));
  }, [options, query, allowEmpty, emptyLabel]);

  useEffect(() => {
    if (!open) return undefined;
    const onDocClick = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false);
        setQuery('');
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [open]);

  useEffect(() => {
    if (open) {
      setActiveIdx(0);
      setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  const selectItem = (item) => {
    onChange(item ? item.value : '');
    setOpen(false);
    setQuery('');
  };

  const handleKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIdx((i) => Math.min(filtered.length - 1, i + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIdx((i) => Math.max(0, i - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (filtered[activeIdx]) selectItem(filtered[activeIdx]);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      setOpen(false);
      setQuery('');
    }
  };

  const handleAdd = (e) => {
    e.preventDefault();
    const clean = (newName || query).trim();
    if (!clean || !onAddNew) return;
    onAddNew(clean);
    setNewName('');
    setQuery('');
    setOpen(false);
  };

  const listId = `${id || label}-listbox`.replace(/\s+/g, '-').toLowerCase();

  return (
    <div className={`sr-combo ${className}${open ? ' is-open' : ''}`} ref={wrapRef}>
      <button
        type="button"
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={listId}
        aria-haspopup="listbox"
        className="sr-combo-trigger"
        onClick={() => setOpen((v) => !v)}
      >
        <span className="sr-combo-trigger-txt">{selected ? selected.label : (allowEmpty ? emptyLabel : 'Select...')}</span>
        {selected?.badge && <span className="sr-combo-pill">{selected.badge}</span>}
        <IconChevronDown className="sr-combo-chev" style={{ width: 13, height: 13 }} />
      </button>

      {open && (
        <div className="sr-combo-pop" role="dialog" aria-label={label}>
          <div className="sr-combo-search-wrap">
            <IconSearch style={{ width: 13, height: 13, opacity: 0.55 }} />
            <input
              ref={inputRef}
              type="text"
              className="sr-combo-search"
              placeholder={placeholder}
              value={query}
              onChange={(e) => { setQuery(e.target.value); setActiveIdx(0); }}
              onKeyDown={handleKeyDown}
              aria-autocomplete="list"
              aria-controls={listId}
            />
          </div>

          <ul id={listId} role="listbox" className="sr-combo-list">
            {filtered.length === 0 ? (
              <li className="sr-combo-empty">No matches</li>
            ) : (
              filtered.map((item, idx) => {
                const isSel = item.value === value;
                const isAct = idx === activeIdx;
                return (
                  <li
                    key={item.value || '__empty__'}
                    role="option"
                    aria-selected={isSel}
                    className={`sr-combo-opt${isAct ? ' is-active' : ''}${isSel ? ' is-selected' : ''}`}
                    onMouseEnter={() => setActiveIdx(idx)}
                    onClick={() => selectItem(item)}
                  >
                    <div className="sr-combo-opt-main">
                      <span className="sr-combo-opt-lbl">{item.label}</span>
                      {item.sublabel && <span className="sr-combo-opt-sub">{item.sublabel}</span>}
                    </div>
                    <div className="sr-combo-opt-right">
                      {item.badge && <span className="sr-combo-tag">{item.badge}</span>}
                      {item.meta && <span className="sr-combo-meta">{item.meta}</span>}
                      {isSel && <IconCheck style={{ width: 12, height: 12 }} />}
                    </div>
                  </li>
                );
              })
            )}
          </ul>

          {onAddNew && (
            <form className="sr-combo-add" onSubmit={handleAdd}>
              <input
                type="text"
                className="sr-combo-add-in"
                placeholder={`New chapter name...`}
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
              />
              <button type="submit" className="sr-micro-btn sr-micro-btn--outline" title={addNewLabel}>
                <IconPlus style={{ width: 12, height: 12 }} />
                <span>Add</span>
              </button>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
