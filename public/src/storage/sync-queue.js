/**
 * Offline-first sync queue with exponential retry backoff, online/offline state,
 * manual force-sync, and updatedAt optimistic conflict guard.
 */
import { readKey, writeKey } from './idb-adapter.js';

const QUEUE_KEY = 'pl_sr_offline_queue_v3';

export function resolveConflict(localItem, serverItem) {
  if (!serverItem) return { winner: 'local', item: localItem, conflict: false };
  if (!localItem) return { winner: 'server', item: serverItem, conflict: false };
  const lTs = Date.parse(localItem.updated_at || localItem.updatedAt || '') || 0;
  const sTs = Date.parse(serverItem.updated_at || serverItem.updatedAt || '') || 0;
  if (sTs > lTs) return { winner: 'server', item: serverItem, conflict: lTs > 0 };
  if (lTs > sTs) return { winner: 'local', item: localItem, conflict: sTs > 0 };
  return { winner: 'server', item: serverItem, conflict: false };
}

export function backoffDelayMs(attempt, baseMs = 1500, capMs = 60000) {
  const exp = Math.max(0, Math.min(8, Number(attempt) || 0));
  return Math.min(capMs, baseMs * (2 ** exp));
}

export class SyncQueue {
  constructor({ key = QUEUE_KEY, maxItems = 200, executor = null, onStatus = null } = {}) {
    this.key = key;
    this.maxItems = maxItems;
    this.executor = executor;
    this.onStatus = onStatus;
    this.items = [];
    this.flushing = false;
    this._timer = null;
  }

  async hydrate() {
    const { value } = await readKey(this.key, { fallback: [] });
    this.items = Array.isArray(value) ? value.slice(0, this.maxItems) : [];
    this._emit();
    return this.items;
  }

  getStatus() {
    const online = typeof navigator === 'undefined' ? true : navigator.onLine !== false;
    return {
      online,
      pending: this.items.length,
      flushing: this.flushing,
      nextRetryAt: this.items[0]?.nextRetryAt || null,
    };
  }

  _emit() {
    if (typeof this.onStatus === 'function') {
      try { this.onStatus(this.getStatus()); } catch (e) {}
    }
  }

  async enqueue(op) {
    const entry = {
      id: op.id || `op_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      type: op.type || 'generic',
      payload: op.payload || {},
      updatedAt: op.updatedAt || new Date().toISOString(),
      attempts: 0,
      nextRetryAt: Date.now(),
    };
    this.items = [...this.items, entry].slice(-this.maxItems);
    await writeKey(this.key, this.items);
    this._emit();
    this.scheduleFlush(50);
    return entry;
  }

  scheduleFlush(delayMs = 1500) {
    if (typeof setTimeout === 'undefined') return;
    clearTimeout(this._timer);
    this._timer = setTimeout(() => { this.flush(); }, Math.max(0, delayMs));
  }

  async flush({ force = false } = {}) {
    if (this.flushing || !this.executor || !this.items.length) return { flushed: 0, remaining: this.items.length };
    if (!force && typeof navigator !== 'undefined' && navigator.onLine === false) {
      this._emit();
      return { flushed: 0, remaining: this.items.length };
    }
    this.flushing = true;
    this._emit();
    let flushed = 0;
    const keep = [];
    const now = Date.now();
    for (const item of this.items) {
      if (!force && item.nextRetryAt > now) {
        keep.push(item);
        continue;
      }
      try {
        await this.executor(item);
        flushed += 1;
      } catch (e) {
        const nextAttempts = (item.attempts || 0) + 1;
        if (nextAttempts < 6) {
          keep.push({
            ...item,
            attempts: nextAttempts,
            lastError: e?.message || 'sync_error',
            nextRetryAt: Date.now() + backoffDelayMs(nextAttempts),
          });
        }
      }
    }
    this.items = keep;
    await writeKey(this.key, this.items);
    this.flushing = false;
    this._emit();
    if (keep.length) {
      this.scheduleFlush(backoffDelayMs(keep[0].attempts || 1));
    }
    return { flushed, remaining: keep.length };
  }

  clear() {
    this.items = [];
    clearTimeout(this._timer);
    writeKey(this.key, []).catch(() => {});
    this._emit();
  }
}
