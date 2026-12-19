// sound.js — Tactile Capsule Club Claw Select (3D Dropdown Picker) Web Audio Foley Engine
// Supports gesture-gated playback, stereo velocity-coupled XY gantry servo glide bed,
// and OfflineAudioContext export for exact frame-synced 1080p60 showcase video soundtracks!

const KIT = {
  hover:       ['hover-1', 'hover-2', 'hover-3'],
  clawOpen:    ['claw-open'],
  winchDown:   ['winch-down'],
  clawGrab:    ['claw-grab'],
  winchUp:     ['winch-up'],
  returnDrop:  ['return-drop'],
  drawerOpen:  ['drawer-open'],
  drawerClose: ['drawer-close'],
  toyBounce:   ['toy-bounce'],
  pop1:        ['pop-1'],
  pop2:        ['pop-2'],
  pop3:        ['pop-3'],
  pop4:        ['pop-4'],
  pop5:        ['pop-5'],
};
const GANTRY_BED = 'gantry-bed';

const TRIM = {
  hover: 0.56,
  clawOpen: 0.74,
  winchDown: 0.72,
  clawGrab: 0.96,
  winchUp: 0.78,
  returnDrop: 0.74,
  drawerOpen: 0.80,
  drawerClose: 0.76,
  toyBounce: 0.84,
  pop1: 0.94, pop2: 0.98, pop3: 1.02, pop4: 1.06, pop5: 1.14,
};

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));

function buildRoomIR(ctx){
  const n = Math.floor(ctx.sampleRate * 0.22);
  const ir = ctx.createBuffer(2, n, ctx.sampleRate);
  let s = 20261206;
  const rnd = () => (
    (s = Math.imul(s ^ (s >>> 15), 2246822507) ^ Math.imul(s ^ (s >>> 13), 3266489909), (s ^= s >>> 16) >>> 0) / 4294967296
  ) * 2 - 1;
  for (let c = 0; c < 2; c++){
    const d = ir.getChannelData(c);
    let lp = 0;
    const pre = Math.floor(ctx.sampleRate * (0.004 + 0.0022 * c));
    for (let i = pre; i < n; i++){
      const t = (i - pre) / ctx.sampleRate;
      lp += (rnd() - lp) * 0.28;
      d[i] = lp * Math.exp(-t / 0.042) * (1 - Math.exp(-t / 0.0018));
    }
  }
  return ir;
}

function buildGraph(ctx){
  const bus = ctx.createGain();
  const wet = ctx.createGain();
  const conv = ctx.createConvolver();
  const comp = ctx.createDynamicsCompressor();
  const out = ctx.createGain();
  conv.buffer = buildRoomIR(ctx);
  wet.gain.value = 0.22;
  comp.threshold.value = -16;
  comp.knee.value = 8;
  comp.ratio.value = 3.0;
  comp.attack.value = 0.004;
  comp.release.value = 0.14;
  out.gain.value = 1.28;
  bus.connect(comp);
  bus.connect(conv).connect(wet).connect(comp);
  comp.connect(out).connect(ctx.destination);
  return bus;
}

function playVoice(ctx, bus, buf, gain, rate, pan, when){
  const src = ctx.createBufferSource();
  const g = ctx.createGain();
  const p = ctx.createStereoPanner();
  src.buffer = buf;
  src.playbackRate.value = rate;
  g.gain.value = gain;
  p.pan.value = clamp(pan, -0.82, 0.82);
  src.connect(g).connect(p).connect(bus);
  src.start(when);
}

function createGantryBed(ctx, bus, buf){
  const src = ctx.createBufferSource();
  const filt = ctx.createBiquadFilter();
  const g = ctx.createGain();
  const p = ctx.createStereoPanner();
  src.buffer = buf;
  src.loop = true;
  filt.type = 'bandpass';
  filt.frequency.value = 620;
  filt.Q.value = 0.85;
  g.gain.value = 0;
  src.connect(filt).connect(g).connect(p).connect(bus);
  src.start(0);
  return { src, filt, g, p };
}

function driveGantryBed(bed, v, pan, t){
  const lv = clamp(v, 0, 1);
  bed.g.gain.setTargetAtTime(lv * 0.42, t, lv > 0.02 ? 0.025 : 0.045);
  bed.filt.frequency.setTargetAtTime(480 + 1850 * lv, t, 0.04);
  bed.src.playbackRate.setTargetAtTime(0.86 + 0.42 * lv, t, 0.045);
  bed.p.pan.setTargetAtTime(clamp(pan, -0.75, 0.75), t, 0.04);
}

const baseUrl = new URL('./sounds/', import.meta.url);
const allFiles = [...new Set([...Object.values(KIT).flat(), GANTRY_BED])];

export const ClawSound = {
  enabled: true,
  unlocked: false,
  ctx: null,
  bus: null,
  raw: {},
  buf: {},
  gantryBed: null,
  lastPick: {},
  lastGantryV: 0,
  log: null,
  _fetchPromise: null,
  _decodePromise: null,

  prefetch(){
    if (this._fetchPromise) return this._fetchPromise;
    this._fetchPromise = Promise.all(allFiles.map(async name => {
      try {
        const res = await fetch(new URL(`${name}.wav`, baseUrl));
        if (res.ok) this.raw[name] = await res.arrayBuffer();
      } catch {}
    }));
    return this._fetchPromise;
  },

  unlock(){
    this.unlocked = true;
    if (!this.ctx && typeof AudioContext !== 'undefined'){
      try {
        this.ctx = new (window.AudioContext || window.webkitAudioContext)();
        this.bus = buildGraph(this.ctx);
      } catch {}
    }
    if (this.ctx?.state === 'suspended') this.ctx.resume().catch(() => {});
    if (this.ctx && !this._decodePromise){
      this._decodePromise = this.prefetch().then(() =>
        Promise.all(Object.entries(this.raw).map(async ([name, ab]) => {
          try { this.buf[name] = await this.ctx.decodeAudioData(ab.slice(0)); } catch {}
        }))
      );
    }
    return this._decodePromise;
  },

  setEnabled(on){
    this.enabled = !!on;
    if (!this.enabled) this.setGantryGlide(0, 0);
  },

  _pick(cat){
    const arr = KIT[cat];
    if (!arr || !arr.length) return null;
    if (arr.length === 1) return arr[0];
    let k = Math.floor(Math.random() * arr.length);
    if (k === this.lastPick[cat]) k = (k + 1) % arr.length;
    this.lastPick[cat] = k;
    return arr[k];
  },

  _fire(cat, { gain = 1, rate = 1, pan = 0, jitter = 0.03 } = {}){
    const name = this._pick(cat);
    if (!name) return;
    const r = rate * (1 + (Math.random() * 2 - 1) * jitter);
    const g = gain * (TRIM[cat] ?? 0.85);
    if (this.log){
      this.log.push({ type: 'shot', t: (performance.now() - this.logT0) / 1000, name, gain: g, rate: r, pan });
    }
    if (!this.enabled || !this.ctx || !this.bus) return;
    const b = this.buf[name];
    if (!b) return;
    if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
    playVoice(this.ctx, this.bus, b, g, r, pan, this.ctx.currentTime);
  },

  hoverTick(slotIdx = 2, pan = 0){
    const r = 0.92 + slotIdx * 0.055;
    this._fire('hover', { gain: 0.78, rate: r, pan, jitter: 0.015 });
  },
  clawOpen(pan = 0){
    this._fire('clawOpen', { gain: 0.90, rate: 1.0, pan, jitter: 0.025 });
  },
  winchDown(pan = 0){
    this._fire('winchDown', { gain: 0.86, rate: 1.0, pan, jitter: 0.02 });
  },
  clawGrab(pan = 0){
    this._fire('clawGrab', { gain: 1.04, rate: 1.0, pan, jitter: 0.025 });
  },
  winchUp(tier = 3, pan = 0){
    const r = 0.94 + (tier - 1) * 0.04;
    this._fire('winchUp', { gain: 0.92, rate: r, pan, jitter: 0.015 });
  },
  returnDrop(pan = 0){
    this._fire('returnDrop', { gain: 0.88, rate: 1.0, pan, jitter: 0.03 });
  },
  drawerOpen(){
    this._fire('drawerOpen', { gain: 0.92, rate: 1.0, pan: 0, jitter: 0.015 });
  },
  drawerClose(){
    this._fire('drawerClose', { gain: 0.88, rate: 1.0, pan: 0, jitter: 0.015 });
  },
  toyBounce(tier = 5, pan = 0){
    const r = 0.94 + (tier - 1) * 0.045;
    this._fire('toyBounce', { gain: 0.95, rate: r, pan, jitter: 0.02 });
  },
  pop(tier = 5, pan = 0){
    const t = Math.max(1, Math.min(5, Math.round(tier)));
    this._fire(`pop${t}`, { gain: 1.0, rate: 1.0, pan, jitter: 0.012 });
  },

  setGantryGlide(vel01, pan = 0){
    const v = this.enabled ? clamp(vel01, 0, 1) : 0;
    if (this.log && (Math.abs(v - this.lastGantryV) > 0.035 || (v === 0 && this.lastGantryV > 0))){
      this.log.push({ type: 'gantry', t: (performance.now() - this.logT0) / 1000, v, pan });
    }
    this.lastGantryV = v;
    if (!this.ctx || !this.bus) return;
    if (!this.gantryBed && this.buf[GANTRY_BED]){
      this.gantryBed = createGantryBed(this.ctx, this.bus, this.buf[GANTRY_BED]);
    }
    if (this.gantryBed) driveGantryBed(this.gantryBed, v, pan, this.ctx.currentTime);
  },

  startLog(){ this.log = []; this.logT0 = performance.now(); this.lastGantryV = 0; },
  stopLog(){ const out = this.log || []; this.log = null; return out; },

  async renderFilmSoundtrack(events, durationSec){
    await this.prefetch();
    const sr = 48000;
    const total = Math.ceil((durationSec + 0.5) * sr);
    const off = new OfflineAudioContext(2, total, sr);
    const bus = buildGraph(off);
    const decoded = {};
    await Promise.all(Object.entries(this.raw).map(async ([name, ab]) => {
      try { decoded[name] = await off.decodeAudioData(ab.slice(0)); } catch {}
    }));
    const bed = decoded[GANTRY_BED] ? createGantryBed(off, bus, decoded[GANTRY_BED]) : null;
    for (const ev of events){
      const t = Math.max(0.002, ev.t);
      if (ev.type === 'shot' && decoded[ev.name]){
        playVoice(off, bus, decoded[ev.name], ev.gain, ev.rate, ev.pan, t);
      } else if (ev.type === 'gantry' && bed){
        driveGantryBed(bed, ev.v, ev.pan, t);
      }
    }
    if (bed) driveGantryBed(bed, 0, 0, Math.max(0.05, durationSec - 0.12));
    const rendered = await off.startRendering();
    const len = rendered.length;
    const L = rendered.getChannelData(0), R = rendered.getChannelData(1);
    const wav = new ArrayBuffer(44 + len * 4);
    const dv = new DataView(wav);
    const ws = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
    ws(0, 'RIFF'); dv.setUint32(4, 36 + len * 4, true); ws(8, 'WAVE');
    ws(12, 'fmt '); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 2, true);
    dv.setUint32(24, sr, true); dv.setUint32(28, sr * 4, true); dv.setUint16(32, 4, true); dv.setUint16(34, 16, true);
    ws(36, 'data'); dv.setUint32(40, len * 4, true);
    let pos = 44;
    for (let i = 0; i < len; i++){
      const sl = Math.max(-1, Math.min(1, L[i]));
      const sr2 = Math.max(-1, Math.min(1, R[i]));
      dv.setInt16(pos, sl < 0 ? sl * 0x8000 : sl * 0x7fff, true); pos += 2;
      dv.setInt16(pos, sr2 < 0 ? sr2 * 0x8000 : sr2 * 0x7fff, true); pos += 2;
    }
    const bytes = new Uint8Array(wav);
    let bin = '';
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk){
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(bin);
  },
};
