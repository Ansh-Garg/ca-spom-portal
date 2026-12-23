import React, { useState, useMemo, useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { IconSearch } from '../icons.jsx';
import { loadRecentCommandIds, rankCommands, recordRecentCommandId } from '../../ui/command-palette.js';

export default function CommandPalette({ open, onClose, commands = [] }) {
  const [query, setQuery] = useState('');
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActiveIdx(0);
      setTimeout(() => inputRef.current?.focus(), 20);
    }
  }, [open]);

  const filtered = useMemo(() => {
    const recent = open ? loadRecentCommandIds() : [];
    const ranked = rankCommands(commands, query, recent);
    return ranked.slice(0, 32);
  }, [commands, query, open]);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        setActiveIdx((i) => Math.min(Math.max(0, filtered.length - 1), i + 1));
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setActiveIdx((i) => Math.max(0, i - 1));
      } else if (e.key === 'Enter' && filtered[activeIdx]) {
        e.preventDefault();
        const cmd = filtered[activeIdx];
        recordRecentCommandId(cmd.id);
        onClose();
        cmd.run();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, filtered, activeIdx, onClose]);

  if (!open) return null;

  return createPortal(
    <div className="sr-modal-backdrop sr-cmd-backdrop" role="dialog" aria-modal="true" aria-label="Command palette" onClick={onClose}>
      <div className="sr-cmd-box card" onClick={(e) => e.stopPropagation()}>
        <div className="sr-cmd-search-row">
          <IconSearch style={{ width: 16, height: 16, opacity: 0.55 }} />
          <input
            ref={inputRef}
            type="text"
            className="sr-cmd-input"
            placeholder="Jump to subject, command, view, or export..."
            value={query}
            onChange={(e) => { setQuery(e.target.value); setActiveIdx(0); }}
          />
          <kbd className="sr-kbd">ESC</kbd>
        </div>

        <div className="sr-cmd-list" role="listbox">
          {filtered.length === 0 ? (
            <div className="sr-cmd-empty">No matching commands</div>
          ) : (
            filtered.map((cmd, idx) => (
              <button
                key={cmd.id}
                type="button"
                role="option"
                aria-selected={idx === activeIdx}
                className={`sr-cmd-item${idx === activeIdx ? ' is-active' : ''}`}
                onMouseEnter={() => setActiveIdx(idx)}
                onClick={() => { recordRecentCommandId(cmd.id); onClose(); cmd.run(); }}
              >
                <span className="sr-cmd-item-main">
                  <span className="sr-cmd-item-lbl">{cmd.label}</span>
                  {cmd.group && <span className="sr-cmd-item-grp">{cmd.group}</span>}
                </span>
                {cmd.hint && <kbd className="sr-kbd">{cmd.hint}</kbd>}
              </button>
            ))
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
