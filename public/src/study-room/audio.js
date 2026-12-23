// Lightweight Web Audio API cues + Web Notification helpers (zero external assets).

let _audioCtx = null;

function ensureCtx() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!_audioCtx) _audioCtx = new Ctx();
    if (_audioCtx.state === 'suspended') {
      _audioCtx.resume().catch(() => {});
    }
    return _audioCtx;
  } catch (e) {
    return null;
  }
}

function createMasterBus(ctx, gainValue = 1.0) {
  const comp = ctx.createDynamicsCompressor();
  comp.threshold.setValueAtTime(-10, ctx.currentTime);
  comp.knee.setValueAtTime(12, ctx.currentTime);
  comp.ratio.setValueAtTime(4, ctx.currentTime);
  comp.attack.setValueAtTime(0.003, ctx.currentTime);
  comp.release.setValueAtTime(0.18, ctx.currentTime);

  const master = ctx.createGain();
  master.gain.setValueAtTime(gainValue, ctx.currentTime);
  master.connect(comp);
  comp.connect(ctx.destination);
  return master;
}

function triggerLayeredNote(ctx, dest, startTime, freq, duration, peakGain, endFreq = null) {
  const lp = ctx.createBiquadFilter();
  lp.type = 'lowpass';
  lp.frequency.setValueAtTime(Math.min(freq * 4.5, 4200), startTime);
  lp.Q.setValueAtTime(1.1, startTime);
  lp.connect(dest);

  // Body (triangle gives clear punch on small laptop speakers)
  const oscMain = ctx.createOscillator();
  oscMain.type = 'triangle';
  oscMain.frequency.setValueAtTime(freq, startTime);
  if (endFreq) oscMain.frequency.exponentialRampToValueAtTime(endFreq, startTime + Math.min(0.1, duration * 0.45));

  // Crisp upper harmonic (sine an octave higher)
  const oscHarm = ctx.createOscillator();
  oscHarm.type = 'sine';
  oscHarm.frequency.setValueAtTime(freq * 2, startTime);
  if (endFreq) oscHarm.frequency.exponentialRampToValueAtTime(endFreq * 2, startTime + Math.min(0.1, duration * 0.45));

  const gMain = ctx.createGain();
  gMain.gain.setValueAtTime(0.0001, startTime);
  gMain.gain.linearRampToValueAtTime(peakGain, startTime + 0.008);
  gMain.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);

  const gHarm = ctx.createGain();
  gHarm.gain.setValueAtTime(0.0001, startTime);
  gHarm.gain.linearRampToValueAtTime(peakGain * 0.28, startTime + 0.006);
  gHarm.gain.exponentialRampToValueAtTime(0.0001, startTime + duration * 0.72);

  oscMain.connect(gMain);
  oscHarm.connect(gHarm);
  gMain.connect(lp);
  gHarm.connect(lp);

  oscMain.start(startTime);
  oscHarm.start(startTime);
  oscMain.stop(startTime + duration + 0.03);
  oscHarm.stop(startTime + duration + 0.03);
}

/** Call directly inside a user gesture handler to satisfy browser autoplay rules. */
export function unlockAudio() {
  return Boolean(ensureCtx());
}

/** Impactful, crisp two-pulse studio focus-lock cue audible on laptop speakers. */
export function playStartBeep() {
  const ctx = ensureCtx();
  if (!ctx) return;
  try {
    const playTone = () => {
      const now = ctx.currentTime;
      const bus = createMasterBus(ctx, 1.0);
      // Resonant fifth lock: crisp E5 pulse followed by bright B5 anchor
      triggerLayeredNote(ctx, bus, now, 659.25, 0.22, 0.44);
      triggerLayeredNote(ctx, bus, now + 0.13, 987.77, 0.34, 0.48);
    };
    if (ctx.state === 'suspended') {
      ctx.resume().then(playTone).catch(() => {});
    } else {
      playTone();
    }
  } catch (e) {}
}

export function playChime(kind = 'timer') {
  const ctx = ensureCtx();
  if (!ctx) return;
  try {
    const playTone = () => {
      const now = ctx.currentTime;
      const bus = createMasterBus(ctx, 1.0);
      const notes = kind === 'alarm'
        ? [523.25, 659.25, 783.99, 1046.5]
        : [587.33, 880, 1174.66];
      const step = kind === 'alarm' ? 0.17 : 0.19;
      notes.forEach((freq, idx) => {
        triggerLayeredNote(ctx, bus, now + idx * step, freq, 0.46, 0.40);
      });
    };
    if (ctx.state === 'suspended') {
      ctx.resume().then(playTone).catch(() => {});
    } else {
      playTone();
    }
  } catch (e) {}
}

export function getNotificationPermission() {
  try {
    if (typeof Notification === 'undefined') return 'unsupported';
    return Notification.permission;
  } catch (e) {
    return 'unsupported';
  }
}

export async function requestNotificationPermission() {
  try {
    if (typeof Notification === 'undefined') return 'unsupported';
    if (Notification.permission === 'granted') return 'granted';
    return await Notification.requestPermission();
  } catch (e) {
    return 'denied';
  }
}

export function sendBrowserNotification(title, body) {
  try {
    if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
      new Notification(title, { body, tag: `prepledger-sr-${Date.now()}` });
    }
  } catch (e) {}
}

/** Soft single-pulse metronome tick (low volume, never fatiguing). */
export function playTick() {
  const ctx = ensureCtx();
  if (!ctx || ctx.state !== 'running') return;
  try {
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(1180, now);
    g.gain.setValueAtTime(0.0001, now);
    g.gain.linearRampToValueAtTime(0.032, now + 0.003);
    g.gain.exponentialRampToValueAtTime(0.0001, now + 0.038);
    osc.connect(g);
    g.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.042);
  } catch (e) {}
}

let _wakeLock = null;
export async function setWakeLock(enabled) {
  try {
    if (!('wakeLock' in navigator)) return false;
    if (enabled && !_wakeLock) {
      _wakeLock = await navigator.wakeLock.request('screen');
      _wakeLock.addEventListener('release', () => { _wakeLock = null; });
      return true;
    }
    if (!enabled && _wakeLock) {
      await _wakeLock.release();
      _wakeLock = null;
    }
    return Boolean(_wakeLock);
  } catch (e) {
    return false;
  }
}
