/**
 * Schema-versioned IndexedDB adapter with graceful localStorage fallback,
 * migration runner, corruption recovery, read-only safe mode, and quota warnings.
 */
export const IDB_SCHEMA_VERSION = 3;
const DEFAULT_DB_NAME = 'prepledger_workspace_v3';
const STORE_NAME = 'kv';

let _readOnlySafeMode = false;
let _lastQuotaWarning = null;
let _dbPromise = null;

export function isReadOnlySafeMode() {
  return _readOnlySafeMode;
}

export function getLastQuotaWarning() {
  return _lastQuotaWarning;
}

export function setReadOnlySafeMode(flag) {
  _readOnlySafeMode = Boolean(flag);
}

/** Run ordered schema migrations cleanly without dropping user data. */
export function migrateRecord(raw, targetVersion = IDB_SCHEMA_VERSION, migrations = {}) {
  if (!raw || typeof raw !== 'object') {
    return { schema_version: targetVersion, recovered: true, data: {} };
  }
  let current = { ...raw };
  let v = Number(current.schema_version || 0);
  if (!Number.isFinite(v) || v < 0) v = 0;
  while (v < targetVersion) {
    const nextV = v + 1;
    if (typeof migrations[nextV] === 'function') {
      try {
        current = migrations[nextV](current) || current;
      } catch (e) {
        // Keep best-effort state and flag recovery
        current._migration_warning = `v${v}->v${nextV}: ${e?.message || 'error'}`;
      }
    }
    v = nextV;
    current.schema_version = nextV;
  }
  return { schema_version: targetVersion, recovered: false, data: current };
}

function openDatabase(dbName = DEFAULT_DB_NAME) {
  if (_dbPromise) return _dbPromise;
  _dbPromise = new Promise((resolve) => {
    try {
      if (typeof indexedDB === 'undefined') return resolve(null);
      const req = indexedDB.open(dbName, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          db.createObjectStore(STORE_NAME);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
      req.onblocked = () => resolve(null);
    } catch (e) {
      resolve(null);
    }
  });
  return _dbPromise;
}

export async function estimateStorageQuota() {
  try {
    if (typeof navigator !== 'undefined' && navigator.storage?.estimate) {
      const est = await navigator.storage.estimate();
      const usage = Number(est.usage || 0);
      const quota = Number(est.quota || 0);
      const pct = quota > 0 ? Math.round((usage / quota) * 1000) / 10 : 0;
      if (pct >= 80) {
        _lastQuotaWarning = `Storage ${pct}% full (${Math.round(usage / 1024)} KB used). Export a JSON backup.`;
      } else {
        _lastQuotaWarning = null;
      }
      return { usage, quota, pct, warning: _lastQuotaWarning };
    }
  } catch (e) {}
  return { usage: 0, quota: 0, pct: 0, warning: null };
}

export async function readKey(key, { fallback = null, migrations = {} } = {}) {
  let raw = null;
  const db = await openDatabase();
  if (db) {
    raw = await new Promise((resolve) => {
      try {
        const tx = db.transaction(STORE_NAME, 'readonly');
        const rq = tx.objectStore(STORE_NAME).get(key);
        rq.onsuccess = () => resolve(rq.result ?? null);
        rq.onerror = () => resolve(null);
      } catch (e) {
        resolve(null);
      }
    });
  }
  if (raw === null && typeof localStorage !== 'undefined') {
    try {
      const str = localStorage.getItem(key);
      if (str !== null) raw = JSON.parse(str);
    } catch (e) {
      // Corrupted JSON: quarantine copy instead of silent loss
      try {
        localStorage.setItem(`${key}_corrupt_${Date.now()}`, localStorage.getItem(key) || '');
        localStorage.removeItem(key);
      } catch (err) {}
      return { value: fallback, recovered: true };
    }
  }
  if (raw === null) return { value: fallback, recovered: false };
  if (typeof raw === 'object' && Object.keys(migrations).length) {
    const mig = migrateRecord(raw, IDB_SCHEMA_VERSION, migrations);
    return { value: mig.data, recovered: mig.recovered };
  }
  return { value: raw, recovered: false };
}

export async function writeKey(key, value) {
  if (_readOnlySafeMode) return { ok: false, reason: 'read_only_safe_mode' };
  let lsOk = false;
  if (typeof localStorage !== 'undefined') {
    try {
      localStorage.setItem(key, JSON.stringify(value));
      lsOk = true;
    } catch (e) {
      _lastQuotaWarning = 'Browser localStorage quota reached. Export a JSON backup.';
    }
  }
  const db = await openDatabase();
  let idbOk = false;
  if (db) {
    idbOk = await new Promise((resolve) => {
      try {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        tx.objectStore(STORE_NAME).put(value, key);
        tx.oncomplete = () => resolve(true);
        tx.onerror = () => resolve(false);
      } catch (e) {
        resolve(false);
      }
    });
  }
  if (!lsOk && !idbOk) {
    _readOnlySafeMode = true;
    return { ok: false, reason: 'quota_or_storage_unavailable' };
  }
  return { ok: true, idb: idbOk, localStorage: lsOk };
}

export async function removeKey(key) {
  if (typeof localStorage !== 'undefined') {
    try { localStorage.removeItem(key); } catch (e) {}
  }
  const db = await openDatabase();
  if (!db) return;
  await new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readwrite');
      tx.objectStore(STORE_NAME).delete(key);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch (e) {
      resolve();
    }
  });
}
