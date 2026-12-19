// sound.js — Tactile Capsule Club Rail Loader Web Audio Foley Engine
// Voices + continuous velocity-coupled rail rolling bed -> stereo pan -> close tabletop room + master compressor.
// Also logs every sound event (when log = []) so headless film capture renders an exact frame-synced soundtrack offline.

const KIT = {
  crank:    ['crank-1', 'crank-2', 'crank-3', 'crank-4'],
  dispense: ['dispense-1', 'dispense-2', 'dispense-3'],
  clack:    ['clack-1', 'clack-2', 'clack-3', 'clack-4'],
  bumper:   ['bumper'],
  rattle:   ['rattle-1', 'rattle-2'],
  pop1:     ['pop-1'],
  pop2:     ['pop-2'],
  pop3:     ['pop-3'],
  pop4:     ['pop-4'],
  pop5:     ['pop-5'],
  reset:    ['reset'],
};
const ROLL_BED = 'roll-loop';

const TRIM = {
  crank: 0.64,
  dispense: 0.88,
  clack: 0.88,
  bumper: 0.98,
  rattle: 0.72,
  pop1: 0.96,
  pop2: 0.98,
  pop3: 1.00,
  pop4: 1.02,
  pop5: 1.12,
  reset: 0.86,
};

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));

// Seeded close-mic woody tabletop room impulse response (0.22s) so live & offline renders match identically
function buildRoomIR(ctx){
  const n = Math.floor(ctx.sampleRate * 0.22);
  const ir = ctx.createBuffer(2, n, ctx.sampleRate);
  let s = 20261204;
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
  wet.gain.value = 0.26;
  comp.threshold.value = -16;
  comp.knee.value = 8;
  comp.ratio.value = 3.0;
  comp.attack.value = 0.004;
  comp.release.value = 0.14;
  out.gain.value = 1.32;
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
  p.pan.value = clamp(pan, -0.85, 0.85);
  src.connect(g).connect(p).connect(bus);
  src.start(when);
}

function createRollBed(ctx, bus, buf){
  const src = ctx.createBufferSource();
  const filt = ctx.createBiquadFilter();
  const g = ctx.createGain();
  const p = ctx.createStereoPanner();
  src.buffer = buf;
  src.loop = true;
  filt.type = 'lowpass';
  filt.frequency.value = 600;
  filt.Q.value = 0.7;
  g.gain.value = 0;
  src.connect(filt).connect(g).connect(p).connect(bus);
  src.start(0);
  return { src, filt, g, p };
}

function driveRollBed(bed, v, pan, t){
  const lv = clamp(v, 0, 1);
  bed.g.gain.setTargetAtTime(lv * 0.96, t, lv > 0.02 ? 0.025 : 0.045);
  bed.filt.frequency.setTargetAtTime(640 + 4200 * lv, t, 0.045);
  bed.src.playbackRate.setTargetAtTime(0.86 + 0.42 * lv, t, 0.05);
  bed.p.pan.setTargetAtTime(clamp(pan, -0.75, 0.75), t, 0.045);
}

const baseUrl = new URL('./sounds/', import.meta.url);
const allFiles = [...new Set([...Object.values(KIT).flat(), ROLL_BED])];

export const RailSound = {
  enabled: true,
  unlocked: false,
  ctx: null,
  bus: null,
  raw: {},
  buf: {},
  rollBed: null,
  lastPick: {},
  lastRollV: 0,
  log: null, // assign [] to capture timeline for offline video audio mix!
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

  // Must only be called from a real user gesture (pointerdown / keydown / button click) -> zero Chrome autoplay warnings!
  unlock(){
    this.unlocked = true;
    if (!this.ctx && typeof AudioContext !== 'undefined'){
      try {
        this.ctx = new (window.AudioContext || window.webkitAudioContext)();
        this.bus = buildGraph(this.ctx);
      } catch {}
    }
    if (this.ctx?.state === 'suspended'){
      this.ctx.resume().catch(() => {});
    }
    if (this.ctx && !this._decodePromise){
      this._decodePromise = this.prefetch().then(() =>
        Promise.all(Object.entries(this.raw).map(async ([name, ab]) => {
          try { this.buf[name] = await this.ctx.decodeAudioData(ab.slice(0)); } catch {}
        }))
      );
    }
    return this._decodePromise;
  },

  setEnabled(next){
    this.enabled = !!next;
    if (!this.enabled && this.rollBed && this.ctx){
      driveRollBed(this.rollBed, 0, 0, this.ctx.currentTime);
    }
  },

  _pick(kind){
    const list = KIT[kind];
    if (!list || !list.length) return null;
    if (list.length === 1) return list[0];
    let i = Math.floor(Math.random() * list.length);
    if (i === this.lastPick[kind]) i = (i + 1) % list.length;
    this.lastPick[kind] = i;
    return list[i];
  },

  play(kind, { gain = 1.0, rate = 1.0, pan = 0.0, jitter = 0.03 } = {}){
    if (!this.enabled || gain <= 0.01) return;
    const file = this._pick(kind);
    if (!file) return;
    const g = gain * (TRIM[kind] ?? 1.0);
    const r = rate * (1 + (Math.random() * 2 - 1) * jitter);
    if (this.log) this.log.push({ t: performance.now() / 1000, file, g, r, pan });
    if (!this.unlocked || !this.ctx || !this.buf[file]) return;
    if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
    playVoice(this.ctx, this.bus, this.buf[file], g, r, pan, 0);
  },

  // Convenience semantic triggers
  crank(stepIdx = 0){
    const rate = 0.94 + (stepIdx % 5) * 0.035;
    this.play('crank', { gain: 0.92, rate, pan: -0.52, jitter: 0.025 });
  },
  dispense(tier = 1){
    this.play('dispense', { gain: 1.0, rate: 0.94 + tier * 0.03, pan: -0.32, jitter: 0.02 });
  },
  clack(slotIdx = 0){
    const pan = -0.25 + (slotIdx / 4) * 0.78;
    this.play('clack', { gain: 0.92, rate: 0.94 + slotIdx * 0.035, pan, jitter: 0.025 });
  },
  bumper(){
    this.play('bumper', { gain: 1.05, rate: 1.0, pan: 0.58, jitter: 0.015 });
  },
  rattle(pan = 0.0){
    this.play('rattle', { gain: 0.85, rate: 1.04, pan, jitter: 0.03 });
  },
  pop(tier = 1, pan = 0.0){
    const k = `pop${clamp(Math.round(tier), 1, 5)}`;
    this.play(k, { gain: 1.0, rate: 1.0, pan, jitter: 0.015 });
  },
  reset(){
    this.play('reset', { gain: 0.95, rate: 1.0, pan: -0.1, jitter: 0.02 });
  },

  // Continuous velocity-coupled rolling bed on the twin rails
  setRoll(velNorm = 0, pan = 0){
    const v = this.enabled ? clamp(velNorm, 0, 1) : 0;
    if (Math.abs(v - this.lastRollV) < 0.015 && !(v === 0 && this.lastRollV !== 0)) return;
    this.lastRollV = v;
    if (this.log) this.log.push({ t: performance.now() / 1000, rollV: v, pan });
    if (!this.unlocked || !this.ctx || !this.buf[ROLL_BED]) return;
    if (!this.rollBed && v > 0.015){
      this.rollBed = createRollBed(this.ctx, this.bus, this.buf[ROLL_BED]);
    }
    if (this.rollBed){
      driveRollBed(this.rollBed, v, pan, this.ctx.currentTime);
    }
  },

  // Render logged events offline into a 48kHz 16-bit stereo WAV (base64) through the exact same Web Audio graph!
  async renderOfflineBase64(durationSec, t0Sec){
    await this.prefetch();
    const SR = 48000;
    const totalSamples = Math.max(1, Math.ceil(durationSec * SR));
    const octx = new OfflineAudioContext(2, totalSamples, SR);
    const bufs = {};
    for (const [name, ab] of Object.entries(this.raw)){
      try { bufs[name] = await octx.decodeAudioData(ab.slice(0)); } catch {}
    }
    const bus = buildGraph(octx);
    let bed = null;
    for (const ev of (this.log || [])){
      const t = Math.max(0, ev.t - t0Sec);
      if (t >= durationSec) continue;
      if (ev.file && bufs[ev.file]){
        playVoice(octx, bus, bufs[ev.file], ev.g, ev.r, ev.pan || 0, t);
      } else if (ev.rollV != null && bufs[ROLL_BED]){
        if (!bed) bed = createRollBed(octx, bus, bufs[ROLL_BED]);
        driveRollBed(bed, ev.rollV, ev.pan || 0, t);
      }
    }
    const rendered = await octx.startRendering();
    const L = rendered.getChannelData(0), R = rendered.getChannelData(1), N = rendered.length;
    const wav = new DataView(new ArrayBuffer(44 + N * 4));
    const ws = (o, s) => { for (let i = 0; i < s.length; i++) wav.setUint8(o + i, s.charCodeAt(i)); };
    ws(0, 'RIFF'); wav.setUint32(4, 36 + N * 4, true); ws(8, 'WAVEfmt ');
    wav.setUint32(16, 16, true); wav.setUint16(20, 1, true); wav.setUint16(22, 2, true);
    wav.setUint32(24, SR, true); wav.setUint32(28, SR * 4, true);
    wav.setUint16(32, 4, true); wav.setUint16(34, 16, true);
    ws(36, 'data'); wav.setUint32(40, N * 4, true);
    for (let i = 0; i < N; i++){
      wav.setInt16(44 + i * 4, Math.max(-1, Math.min(1, L[i])) * 32767, true);
      wav.setInt16(46 + i * 4, Math.max(-1, Math.min(1, R[i])) * 32767, true);
    }
    const bytes = new Uint8Array(wav.buffer);
    let bin = '';
    for (let i = 0; i < bytes.length; i += 32768){
      bin += String.fromCharCode(...bytes.subarray(i, i + 32768));
    }
    return btoa(bin);
  },
};

// Quietly prefetch the ~150KB WAV files right away (no AudioContext created until user gesture!)
RailSound.prefetch();
window.RailSound = RailSound;
