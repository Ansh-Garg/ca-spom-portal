/**
 * Centralized reactive store with schema versioning, multi-step Undo/Redo,
 * soft-delete trash bin, named restore points, session edit audit log,
 * and multi-profile / exam-cycle management (clone + sample-data toggle).
 */
export const STORE_SCHEMA_VERSION = 3;

export const DEFAULT_EXAM_PROFILES = [
  {
    id: 'ca_final_may_2027',
    name: 'CA Final · May 2027',
    attempt: 'May 2027',
    group: 'both',
    spomEnabled: true,
    createdAt: '2026-12-23T00:00:00.000Z',
  },
];

export function createInitialStoreState(seed = {}) {
  return {
    schema_version: STORE_SCHEMA_VERSION,
    activeProfileId: seed.activeProfileId || 'ca_final_may_2027',
    profiles: Array.isArray(seed.profiles) && seed.profiles.length ? seed.profiles : [...DEFAULT_EXAM_PROFILES],
    trashBin: Array.isArray(seed.trashBin) ? seed.trashBin.slice(0, 50) : [],
    restorePoints: Array.isArray(seed.restorePoints) ? seed.restorePoints.slice(0, 20) : [],
    auditLog: Array.isArray(seed.auditLog) ? seed.auditLog.slice(0, 200) : [],
    data: seed.data || {},
  };
}

export class ReactiveStore {
  constructor(initialState = null, { historyLimit = 50, debounceMs = 180, persistFn = null } = {}) {
    this.state = createInitialStoreState(initialState || {});
    this.listeners = new Set();
    this.past = [];
    this.future = [];
    this.historyLimit = historyLimit;
    this.debounceMs = debounceMs;
    this.persistFn = persistFn;
    this._saveTimer = null;
  }

  getState() {
    return this.state;
  }

  subscribe(fn) {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  }

  _notify() {
    this.listeners.forEach((fn) => {
      try { fn(this.state); } catch (e) {}
    });
  }

  _scheduleSave() {
    if (!this.persistFn) return;
    clearTimeout(this._saveTimer);
    this._saveTimer = setTimeout(() => {
      try { this.persistFn(this.state); } catch (e) {}
    }, this.debounceMs);
  }

  update(updater, { label = 'edit', recordHistory = true, actor = 'user' } = {}) {
    const prev = this.state;
    const nextRaw = typeof updater === 'function' ? updater(prev) : { ...prev, ...updater };
    if (!nextRaw || nextRaw === prev) return prev;
    const auditEntry = {
      id: `aud_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      at: new Date().toISOString(),
      actor,
      label,
    };
    const next = {
      ...nextRaw,
      schema_version: STORE_SCHEMA_VERSION,
      auditLog: [auditEntry, ...(nextRaw.auditLog || prev.auditLog || [])].slice(0, 200),
    };
    if (recordHistory) {
      this.past.push({ label, snapshot: prev });
      if (this.past.length > this.historyLimit) this.past.shift();
      this.future = [];
    }
    this.state = next;
    this._notify();
    this._scheduleSave();
    return next;
  }

  canUndo() { return this.past.length > 0; }
  canRedo() { return this.future.length > 0; }

  undo() {
    if (!this.past.length) return null;
    const entry = this.past.pop();
    this.future.push({ label: entry.label, snapshot: this.state });
    this.state = entry.snapshot;
    this._notify();
    this._scheduleSave();
    return entry.label;
  }

  redo() {
    if (!this.future.length) return null;
    const entry = this.future.pop();
    this.past.push({ label: entry.label, snapshot: this.state });
    this.state = entry.snapshot;
    this._notify();
    this._scheduleSave();
    return entry.label;
  }

  softDelete(entityType, item) {
    if (!item) return;
    this.update((cur) => ({
      ...cur,
      trashBin: [
        {
          id: `tr_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
          entityType,
          deletedAt: new Date().toISOString(),
          item,
        },
        ...(cur.trashBin || []),
      ].slice(0, 50),
    }), { label: `deleted ${entityType}` });
  }

  restoreFromTrash(trashId) {
    const found = (this.state.trashBin || []).find((t) => t.id === trashId);
    if (!found) return null;
    this.update((cur) => ({
      ...cur,
      trashBin: (cur.trashBin || []).filter((t) => t.id !== trashId),
    }), { label: `restored ${found.entityType}` });
    return found;
  }

  createRestorePoint(name) {
    const label = String(name || '').trim() || `Snapshot ${new Date().toISOString().slice(0, 16)}`;
    const rp = {
      id: `rp_${Date.now()}`,
      name: label,
      createdAt: new Date().toISOString(),
      data: JSON.parse(JSON.stringify(this.state.data || {})),
    };
    this.update((cur) => ({
      ...cur,
      restorePoints: [rp, ...(cur.restorePoints || [])].slice(0, 20),
    }), { label: `restore point: ${label}`, recordHistory: false });
    return rp;
  }

  applyRestorePoint(rpId) {
    const rp = (this.state.restorePoints || []).find((r) => r.id === rpId);
    if (!rp) return false;
    this.update((cur) => ({
      ...cur,
      data: JSON.parse(JSON.stringify(rp.data || {})),
    }), { label: `restored "${rp.name}"` });
    return true;
  }

  cloneProfile(sourceId, newName) {
    const src = (this.state.profiles || []).find((p) => p.id === sourceId) || this.state.profiles[0];
    if (!src) return null;
    const cloned = {
      ...src,
      id: `prof_${Date.now()}`,
      name: String(newName || `${src.name} (Copy)`).trim(),
      createdAt: new Date().toISOString(),
    };
    this.update((cur) => ({
      ...cur,
      profiles: [...(cur.profiles || []), cloned],
      activeProfileId: cloned.id,
    }), { label: `cloned profile "${cloned.name}"` });
    return cloned;
  }
}
