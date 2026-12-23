/* Rafik's voice. Written for this platform, on the browser's own speech services (no extra key, no extra server).

   Three independent parts, none of them knows about the chat:
   - Listener: microphone -> text. Keeps listening across the browser's cut-offs, decides when a sentence is
     finished, and gives up cleanly (with a reason) when the microphone or the service is not usable.
   - Speaker: text -> voice. Takes the answer WHILE it is being written, sentence by sentence, so Rafik starts
     talking after the first sentence instead of after the whole answer. Says figures the way a person would.
   - MicMeter: how loud the microphone is right now (drives the animation, and lets you interrupt by voice).
*/
const W: any = typeof window !== "undefined" ? window : {};
const Rec = () => W.SpeechRecognition || W.webkitSpeechRecognition || null;
export const LOCALE: Record<string, string> = { en: "en-US", fr: "fr-FR" };

export const voiceSupport = () => ({
  listen: !!Rec(),
  speak: !!(W.speechSynthesis && W.SpeechSynthesisUtterance),
  meter: !!(typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia && (W.AudioContext || W.webkitAudioContext)),
});

/* ------------------------------------------------------------------ microphone -> text */
export type ListenError = "denied" | "nomic" | "network" | "unsupported" | "language" | "engine";
type ListenerOptions = {
  lang: () => string;
  onPartial: (text: string) => void;        // words so far, changes while the person speaks
  onUtterance: (text: string) => void;      // one finished sentence
  onError: (reason: ListenError) => void;   // listening stopped for good
  onActive?: (on: boolean) => void;         // the microphone is really open
  onIdle?: () => void;                      // nothing heard for idleMs
  endAfterMs?: number;                      // silence that ends a sentence
  idleMs?: number;
};

export class Listener {
  private rec: any = null;
  private armed = false;
  private paused = false;
  private finals = "";
  private interim = "";
  private endTimer: any = 0;
  private reopenTimer: any = 0;
  private idleTimer: any = 0;
  private openedAt = 0;
  private quickFails = 0;
  private networkFails = 0;
  constructor(private o: ListenerOptions) {}

  get listening() { return this.armed && !this.paused; }

  start() {
    if (!Rec()) { this.o.onError("unsupported"); return; }
    this.armed = true; this.paused = false; this.quickFails = 0; this.networkFails = 0;
    this.open();
  }
  /** Stop hearing for a while (Rafik is thinking or speaking) without ending the conversation. */
  pause() { this.paused = true; this.close(); }
  resume() { if (this.armed && this.paused) { this.paused = false; this.open(); } }
  /** End. With keep = true the words already heard are delivered first. */
  stop(keep = false) {
    const text = this.text();
    this.armed = false; this.close();
    if (keep && text) this.o.onUtterance(text);
  }

  private text() { return `${this.finals} ${this.interim}`.replace(/\s+/g, " ").trim(); }

  private armIdle() {
    clearTimeout(this.idleTimer);
    if (this.o.idleMs && this.o.onIdle) this.idleTimer = setTimeout(() => { if (this.listening && !this.text()) this.o.onIdle!(); }, this.o.idleMs);
  }

  private open() {
    if (this.rec || !this.listening) return;
    const rec = new (Rec())();
    this.rec = rec;
    rec.lang = LOCALE[this.o.lang()] || "en-US";
    rec.continuous = true; rec.interimResults = true; rec.maxAlternatives = 1;
    this.finals = ""; this.interim = ""; this.openedAt = Date.now();
    this.armIdle();
    rec.onstart = () => { if (rec === this.rec) this.o.onActive?.(true); };
    rec.onresult = (e: any) => {
      if (rec !== this.rec) return;
      let fin = "", inter = "";
      for (let i = 0; i < e.results.length; i++) { const r = e.results[i]; if (r.isFinal) fin += `${r[0].transcript} `; else inter += r[0].transcript; }
      this.finals = fin; this.interim = inter; this.quickFails = 0; this.networkFails = 0;
      const text = this.text();
      this.o.onPartial(text);
      this.armIdle();
      clearTimeout(this.endTimer);
      // the service already closed the phrase: a short pause is enough. Still guessing words: wait longer.
      const wait = this.o.endAfterMs ?? 1300;
      if (text) this.endTimer = setTimeout(() => this.commit(), inter ? wait : Math.min(wait, 850));
    };
    rec.onerror = (e: any) => {
      if (rec !== this.rec) return;
      const code = e?.error;
      if (code === "not-allowed" || code === "service-not-allowed") this.fail("denied");
      else if (code === "audio-capture") this.fail("nomic");
      else if (code === "language-not-supported") this.fail("language");
      else if (code === "network" && ++this.networkFails >= 3) this.fail("network");
      // "no-speech" and "aborted" are normal: onend follows and listening simply starts again
    };
    rec.onend = () => {
      if (rec !== this.rec) return;
      this.rec = null;
      this.o.onActive?.(false);
      if (this.text()) { clearTimeout(this.endTimer); this.commit(); return; }   // the browser closed with words waiting
      this.reopen();
    };
    try { rec.start(); } catch { this.rec = null; this.reopen(500); }
  }

  private commit() {
    const text = this.text();
    this.finals = ""; this.interim = "";
    this.close();
    if (text) this.o.onUtterance(text);
    if (this.listening) this.reopen(120);
  }

  private reopen(ms = 220) {
    if (!this.listening) return;
    // a session that dies at once, again and again, means the speech service is not reachable
    this.quickFails = Date.now() - this.openedAt < 450 ? this.quickFails + 1 : 0;
    if (this.quickFails > 6) { this.fail("network"); return; }
    clearTimeout(this.reopenTimer);
    this.reopenTimer = setTimeout(() => this.open(), ms + this.quickFails * 250);
  }

  private fail(reason: ListenError) {
    if (!this.armed) return;
    this.armed = false; this.close();
    this.o.onError(reason);
  }

  private close() {
    clearTimeout(this.endTimer); clearTimeout(this.reopenTimer); clearTimeout(this.idleTimer);
    const rec = this.rec;
    this.rec = null;
    if (rec) {
      rec.onresult = rec.onerror = rec.onend = rec.onstart = null;
      try { rec.abort(); } catch { /* already closed */ }
      this.o.onActive?.(false);
    }
  }
}

/* ------------------------------------------------------------------ which microphone
   Windows can offer the browser an input that is not a microphone ("Stereo Mix" / "Mixage stéréo" records what the PC
   plays). With it the browser hears nothing. So the microphone is chosen here: the person's choice when they made one,
   else the browser's default unless that one is not a microphone, in which case a real one is taken instead. */
const NOT_A_MIC = /st[ée]r[ée]o\s*mix|mix(age)?\s*st[ée]r[ée]o|what\s*u\s*hear|wave\s*out|loopback|monitor of|cable output/i;
const MIC_AUDIO = { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 };
const tidyLabel = (l: string) => l.replace(/^(Par défaut|Default|Communications?)\s*-\s*/i, "").replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)\s*$/i, "");
export type Mic = { id: string; label: string; real: boolean };
/** The microphone in use. `replaced` names the input the browser offered when it was not a microphone. */
export type MicInUse = { label: string; real: boolean; replaced: string | null };
export const getMic = () => { try { return localStorage.getItem("pp_mic") || ""; } catch { return ""; } };
export const setMic = (id: string) => { try { if (id) localStorage.setItem("pp_mic", id); else localStorage.removeItem("pp_mic"); } catch { /* private mode */ } };
/** Sound inputs of this PC. Names are known only after the microphone was allowed once. */
export async function listMics(): Promise<Mic[]> {
  try {
    const all = await navigator.mediaDevices.enumerateDevices();
    return all.filter((d) => d.kind === "audioinput" && d.label && d.deviceId !== "default" && d.deviceId !== "communications")
      .map((d) => ({ id: d.deviceId, label: tidyLabel(d.label), real: !NOT_A_MIC.test(d.label) }));
  } catch { return []; }
}
export async function openMic(): Promise<{ stream: MediaStream; mic: MicInUse }> {
  const ask = (id?: string) => navigator.mediaDevices.getUserMedia({ audio: id ? { ...MIC_AUDIO, deviceId: { exact: id } } : MIC_AUDIO });
  const used = (s: MediaStream, replaced: string | null = null): { stream: MediaStream; mic: MicInUse } => {
    const label = tidyLabel(s.getAudioTracks()[0]?.label || "");
    return { stream: s, mic: { label, real: !NOT_A_MIC.test(label), replaced } };
  };
  const chosen = getMic();
  if (chosen) {
    try { return used(await ask(chosen)); }
    catch (e: any) { if (e?.name === "NotAllowedError" || e?.name === "SecurityError") throw e; }   // unplugged since: fall back to automatic
  }
  const first = used(await ask());
  if (first.mic.real) return first;
  const real = (await listMics()).filter((m) => m.real);
  const best = real.find((m) => /micro|\bmic\b/i.test(m.label)) || real[0];
  if (!best) return first;
  try {
    const s = await ask(best.id);
    first.stream.getTracks().forEach((t) => t.stop());
    return used(s, first.mic.label);
  } catch { return first; }
}

/* ------------------------------------------------------------------ microphone level */
export class MicMeter {
  private stream: MediaStream | null = null;
  private ctx: any = null;
  private analyser: any = null;
  private buf: Float32Array | null = null;
  private floor = 0.012;      // background noise of the room, learned while running
  private smooth = 0;
  private loudSince = 0;

  async start(): Promise<boolean> {
    if (this.stream) return true;
    if (!voiceSupport().meter) return false;
    try {
      this.stream = (await openMic()).stream;
      this.ctx = new (W.AudioContext || W.webkitAudioContext)();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 1024;
      this.ctx.createMediaStreamSource(this.stream).connect(this.analyser);
      this.buf = new Float32Array(this.analyser.fftSize);
      return true;
    } catch { this.stop(); return false; }
  }

  private rms() {
    if (!this.analyser || !this.buf) return 0;
    this.analyser.getFloatTimeDomainData(this.buf);
    let sum = 0;
    for (let i = 0; i < this.buf.length; i++) sum += this.buf[i] * this.buf[i];
    return Math.sqrt(sum / this.buf.length);
  }

  /** 0 (silence) to 1 (loud), smoothed for animation. */
  level() {
    const v = this.rms();
    this.floor = v < this.floor ? this.floor * 0.95 + v * 0.05 : this.floor * 0.9995 + v * 0.0005;
    const now = Math.max(0, Math.min(1, (v - this.floor * 1.6) * 11));
    this.smooth = now > this.smooth ? now : this.smooth * 0.86 + now * 0.14;
    this.loudSince = v > Math.max(0.055, this.floor * 5) ? this.loudSince || performance.now() : 0;
    return this.smooth;
  }
  /** True when a clear voice has lasted for `ms` (used to interrupt Rafik by speaking). Call level() regularly. */
  voiceFor(ms: number) { return this.loudSince > 0 && performance.now() - this.loudSince >= ms; }

  stop() {
    this.stream?.getTracks().forEach((t) => t.stop());
    try { this.ctx?.close(); } catch { /* closed */ }
    this.stream = null; this.ctx = null; this.analyser = null; this.buf = null; this.smooth = 0; this.loudSince = 0;
  }
}

/* ------------------------------------------------------------------ server engines (this PC + neural voice) */
export type VoiceStatus = {
  stt: { available: boolean; ready: boolean; loading: boolean; model: string };
  tts: { available: boolean; default: string; voices: { id: string; label: string; gender: string; about: Record<string, string> }[] };
};
export const voiceStatus = (warm = false): Promise<VoiceStatus | null> =>
  fetch(`/api/voice/status${warm ? "?warm=1" : ""}`, { credentials: "same-origin" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);

/** French or English, from the words of a written text (used to read a typed answer aloud in its own language). */
export function guessLang(text: string, fallback = "en"): string {
  const fr = (text.match(/\b(le|la|les|des|est|et|un|une|du|que|pour|dans|avec|sur|pas|vous|nous|ce|cette|au|aux|sont|plus|par|qui)\b/gi) || []).length
    + (text.match(/[éèêàùçôîû]/gi) || []).length;
  const en = (text.match(/\b(the|is|are|and|of|to|in|for|with|on|not|you|we|this|that|at|from|has|have|was|by|which)\b/gi) || []).length;
  return fr === en ? fallback : fr > en ? "fr" : "en";
}

/* ------------------------------------------------------------------ microphone -> this PC's recogniser
   Records the microphone, cuts it into sentences by listening for silence, and sends each sentence to the
   recogniser running on this PC. The recogniser says what was said AND in which language (French or English),
   from the voice itself. The sound never leaves the computer. */
/** `over`: the sentence was started while Rafik was thinking or speaking (the person spoke over him). */
export type Heard = { language: string; switched: boolean; confidence: number; over: boolean };
type RecorderOptions = {
  hint: () => string;                       // interface language: only breaks a tie on the very first sentence
  language: () => string | null;            // language of the conversation so far
  onUtterance: (text: string, info: Heard) => void;
  onError: (reason: ListenError) => void;
  onSpeech?: (speaking: boolean, over: boolean) => void;   // the person started / stopped talking
  onBusy?: (writing: boolean) => void;      // a sentence is being turned into text
  onNothing?: (over: boolean) => void;      // a sound was heard, no words in it
  onMic?: (mic: MicInUse) => void;          // which microphone was opened
  onQuiet?: (quiet: boolean) => void;       // the microphone gives no signal at all (muted, or not a microphone)
  endAfterMs?: number;                      // silence that ends a sentence
};
const TAP = `class PPTap extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(2048); this.n = 0; }
  process(inputs) { const c = inputs[0] && inputs[0][0]; if (c) { for (let i = 0; i < c.length; i++) { this.buf[this.n++] = c[i]; if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; } } } return true; }
}
registerProcessor("pp-tap", PPTap);`;

export class Recorder {
  private stream: MediaStream | null = null;
  private ctx: any = null;
  private node: any = null;
  private armed = false;
  private paused = false;
  private talking = false;
  private pre: Float32Array[] = [];        // the last half second, so the first syllable is never cut
  private take: Float32Array[] = [];
  private voicedMs = 0;
  private silentMs = 0;
  private risingMs = 0;
  private floor = 0.008;
  private smooth = 0;
  private loudSince = 0;
  private chain: Promise<void> = Promise.resolve();
  private gen = 0;
  private early: { result: Promise<any>; cancel: () => void } | null = null;   // writing started before the pause was over
  private deadMs = 0;
  private quiet = false;
  private alive = false;      // this microphone has given sound at least once
  private guarded = false;    // Rafik is thinking or speaking: a voice must be clearer and longer to count
  private over = false;       // the sentence being recorded started while he had the floor
  constructor(private o: RecorderOptions) {}

  get listening() { return this.armed && !this.paused; }

  async start(): Promise<boolean> {
    if (this.armed) return true;
    if (!voiceSupport().meter) { this.o.onError("unsupported"); return false; }
    try {
      const opened = await openMic();
      this.stream = opened.stream;
      this.o.onMic?.(opened.mic);
    } catch (e: any) {
      this.o.onError(e?.name === "NotFoundError" || e?.name === "OverconstrainedError" ? "nomic" : "denied");
      return false;
    }
    try {
      this.ctx = new (W.AudioContext || W.webkitAudioContext)();
      if (this.ctx.state === "suspended") await this.ctx.resume();
      const source = this.ctx.createMediaStreamSource(this.stream);
      const silent = this.ctx.createGain(); silent.gain.value = 0; silent.connect(this.ctx.destination);
      if (this.ctx.audioWorklet) {
        const url = URL.createObjectURL(new Blob([TAP], { type: "application/javascript" }));
        await this.ctx.audioWorklet.addModule(url); URL.revokeObjectURL(url);
        this.node = new AudioWorkletNode(this.ctx, "pp-tap");
        this.node.port.onmessage = (e: MessageEvent) => this.block(e.data as Float32Array);
      } else {
        this.node = this.ctx.createScriptProcessor(2048, 1, 1);
        this.node.onaudioprocess = (e: any) => this.block(new Float32Array(e.inputBuffer.getChannelData(0)));
      }
      source.connect(this.node); this.node.connect(silent);
    } catch { this.release(); this.o.onError("unsupported"); return false; }
    this.armed = true; this.paused = false;
    return true;
  }
  /** Stop cutting sentences for a while (Rafik is thinking or speaking). The microphone stays open, so nothing has to start again. */
  pause() { this.paused = true; this.drop(); }
  resume() { if (this.armed && this.paused) { this.paused = false; this.drop(); } }
  /** Rafik takes the floor (true) or gives it back (false). Listening goes on either way, so the person can speak over him. */
  guard(on: boolean) { this.guarded = on; }
  stop() { this.armed = false; this.gen++; this.drop(); this.release(); }
  /** Open the microphone again (another one was chosen), keeping the conversation as it is. */
  async reopen() { const paused = this.paused; this.stop(); const ok = await this.start(); if (ok) this.paused = paused; return ok; }

  /** 0 to 1, for the animation. */
  level() { return this.smooth; }
  /** A clear voice has lasted this long (used to interrupt Rafik by speaking). */
  voiceFor(ms: number) { return this.loudSince > 0 && performance.now() - this.loudSince >= ms; }

  private drop() { this.early?.cancel(); this.early = null; if (this.talking) this.o.onSpeech?.(false, this.over); this.talking = false; this.over = false; this.take = []; this.pre = []; this.voicedMs = this.silentMs = this.risingMs = 0; }
  private release() {
    try { this.node?.disconnect(); } catch { /* gone */ }
    this.stream?.getTracks().forEach((t) => t.stop());
    try { this.ctx?.close(); } catch { /* closed */ }
    this.stream = null; this.ctx = null; this.node = null; this.smooth = 0; this.loudSince = 0; this.deadMs = 0; this.alive = false; this.guarded = false;
    if (this.quiet) { this.quiet = false; this.o.onQuiet?.(false); }
  }

  private block(b: Float32Array) {
    if (!this.ctx) return;
    const ms = (b.length / this.ctx.sampleRate) * 1000;
    let sum = 0, peak = 0;
    for (let i = 0; i < b.length; i++) { sum += b[i] * b[i]; const a = b[i] < 0 ? -b[i] : b[i]; if (a > peak) peak = a; }
    const rms = Math.sqrt(sum / b.length);
    if (peak > 1e-4) { this.alive = true; this.deadMs = 0; if (this.quiet) { this.quiet = false; this.o.onQuiet?.(false); } }
    else { this.deadMs += ms; if (!this.quiet && !this.alive && this.deadMs > 6000) { this.quiet = true; this.o.onQuiet?.(true); } }   // a real microphone always has a little noise
    if (!this.talking) this.floor = rms < this.floor ? this.floor * 0.9 + rms * 0.1 : this.floor * 0.998 + rms * 0.002;   // the room's own noise
    const now = Math.max(0, Math.min(1, (rms - this.floor * 1.5) * 12));
    this.smooth = now > this.smooth ? now : this.smooth * 0.8 + now * 0.2;
    this.loudSince = rms > Math.max(0.05, this.floor * 5) ? this.loudSince || performance.now() : 0;
    if (!this.listening) return;
    // while Rafik speaks, what is left of his own voice in the microphone must not count as someone talking
    const strict = this.guarded && !this.talking;
    const voiced = rms > (strict ? Math.max(0.03, this.floor * 4) : Math.max(0.012, this.floor * 3));
    if (!this.talking) {
      this.pre.push(b);
      while (this.pre.length * ms > 500) this.pre.shift();
      this.risingMs = voiced ? this.risingMs + ms : Math.max(0, this.risingMs - ms);
      if (this.risingMs >= (strict ? 240 : 110)) {
        this.talking = true; this.over = this.guarded; this.take = this.pre; this.pre = [];
        this.voicedMs = this.risingMs; this.silentMs = 0; this.risingMs = 0;
        this.o.onSpeech?.(true, this.over);
      }
      return;
    }
    this.take.push(b);
    if (voiced) { this.voicedMs += ms; this.silentMs = 0; this.early?.cancel(); this.early = null; } else this.silentMs += ms;
    // do not wait for the end of the pause to start writing: if the person goes on, this early try is thrown away
    if (!this.early && this.silentMs >= 300 && this.voicedMs >= 180) this.early = this.ask(this.take.slice(), this.ctx.sampleRate);
    const long = this.take.length * ms > 27000;
    if (this.silentMs >= (this.o.endAfterMs ?? 850) || long) {
      const blocks = this.take, voicedMs = this.voicedMs, over = this.over, early = this.early;
      this.early = null;
      this.talking = false; this.over = false; this.take = []; this.voicedMs = this.silentMs = 0;
      this.o.onSpeech?.(false, over);
      if (voicedMs >= 180) this.send(blocks, this.ctx.sampleRate, over, early); else { early?.cancel(); if (over) this.o.onNothing?.(true); }
    }
  }

  /** Ask the recogniser of this PC to write a sentence. cancel() gives the answer up. */
  private ask(blocks: Float32Array[], rate: number): { result: Promise<any>; cancel: () => void } {
    const ctl = new AbortController();
    const q = new URLSearchParams({ prev: this.o.language() || "", hint: this.o.hint() });
    const body = to16k(blocks, rate);
    const once = () => fetch(`/api/voice/stt?${q}`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/octet-stream" }, body, signal: ctl.signal })
      .then((res) => (res.ok ? res.json() : { failed: res.status }));
    // one request that does not get through must not end the conversation: it is sent a second time
    const result = once().catch((e) => { if (ctl.signal.aborted) throw e; return once(); });
    result.catch(() => { /* given up, or handled by send() */ });
    return { result, cancel: () => ctl.abort() };
  }

  private send(blocks: Float32Array[], rate: number, over = false, early: { result: Promise<any>; cancel: () => void } | null = null) {
    const gen = this.gen;
    const job = early ?? this.ask(blocks, rate);
    this.chain = this.chain.then(async () => {
      if (gen !== this.gen) { job.cancel(); return; }
      this.o.onBusy?.(true);
      try {
        const r = await job.result;
        if (gen !== this.gen) return;
        this.o.onBusy?.(false);
        if (r.failed) { this.armed = false; this.release(); this.o.onError(r.failed === 401 ? "denied" : "engine"); return; }
        if (r.text) this.o.onUtterance(r.text, { language: r.language, switched: !!r.switched, confidence: r.confidence, over });
        else this.o.onNothing?.(over);
      } catch {
        this.o.onBusy?.(false);
        if (gen === this.gen) { this.armed = false; this.release(); this.o.onError("engine"); }
      }
    });
  }
}

/** Any microphone rate -> 16 kHz mono 16-bit, the format the recogniser reads. */
function to16k(blocks: Float32Array[], rate: number): ArrayBuffer {
  let n = 0;
  for (const b of blocks) n += b.length;
  const all = new Float32Array(n);
  let o = 0;
  for (const b of blocks) { all.set(b, o); o += b.length; }
  const step = rate / 16000, out = new Int16Array(Math.floor(n / step));
  for (let i = 0; i < out.length; i++) {
    const a = Math.floor(i * step), z = Math.max(a + 1, Math.min(n, Math.floor((i + 1) * step)));
    let sum = 0;
    for (let k = a; k < z; k++) sum += all[k];      // averaging = a simple low-pass before taking fewer samples
    const v = Math.max(-1, Math.min(1, sum / (z - a)));
    out[i] = v < 0 ? v * 32768 : v * 32767;
  }
  return out.buffer;
}

/* ------------------------------------------------------------------ text -> voice
   One Speaker for everything Rafik says. It takes the answer WHILE it is being written and cuts it into
   sentences. Each sentence is asked from the neural voice of the server as soon as it exists (the next ones are
   prepared while the current one plays), then played through one audio chain: same loudness for every sentence,
   natural pauses, a soft fade when interrupted. If the neural voice does not answer, the same answer continues
   with the PC's own voice instead of silence. */
const MALE = /henri|paul|claude|r[ée]my|alain|j[ée]r[oô]me|guy|ryan|david|mark|george|andrew|brian|christopher|eric|roger|steffan|thomas|daniel|james|william|liam|richard/i;

export function voicesFor(lang: string): any[] {
  const p = lang === "fr" ? "fr" : "en";
  return (W.speechSynthesis?.getVoices() || []).filter((v: any) => v.lang.toLowerCase().startsWith(p));
}

export function pickVoice(lang: string): any | null {
  const list = voicesFor(lang);
  if (!list.length) return null;
  const chosen = list.find((v) => v.name === localStorage.getItem(`pp_voice_${lang}`));
  if (chosen) return chosen;
  const score = (v: any) => (/natural|neural|online/i.test(v.name) ? 4 : 0) + (MALE.test(v.name) ? 2 : 0)
    + (/^(fr-fr|en-us|en-gb)$/i.test(v.lang.replace("_", "-")) ? 1 : 0) + (/google/i.test(v.name) ? 1 : 0);
  return [...list].sort((a, b) => score(b) - score(a))[0];
}
export const getRate = () => Math.min(1.4, Math.max(0.75, Number(localStorage.getItem("pp_rate")) || 1));

const TABLE_NOTE: Record<string, string> = { en: "The table is on your screen.", fr: "Le tableau est affiché à l'écran." };
const REST_NOTE: Record<string, string> = { en: "The rest is on your screen.", fr: "La suite est affichée à l'écran." };
const MAX_SPOKEN = 1400;   // characters read aloud for one answer; the full text always stays on screen

/** One line of the written answer, turned into something pleasant to hear. "" when there is nothing to say. */
export function spokenLine(line: string, lang: string): string {
  let s = line;
  if (/^\s*(```|---+\s*$|\|)/.test(s)) return "";
  s = s.replace(/^\s*(#{1,6}\s+|>\s+|[-*•]\s+|\d+[.)]\s+)/, "");
  s = s.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/https?:\/\/\S+/g, "").replace(/[*_`~]/g, "").replace(/[«»“”]/g, "");
  s = s.replace(/(\d)[\u202f\u00a0](?=\d)/g, "$1");                       // 687 383 -> 687383: read as one number
  if (lang === "fr") s = s.replace(/(\d) (?=\d{3}(\D|$))/g, "$1");
  const fr = lang === "fr";
  s = s.replace(/\s*[·•→]\s*/g, ", ").replace(/±\s*/g, fr ? "plus ou moins " : "plus or minus ").replace(/\s*×\s*/g, fr ? " fois " : " times ")
    .replace(/≥/g, fr ? "au moins " : "at least ").replace(/≤/g, fr ? "au plus " : "at most ").replace(/R²/g, fr ? "R deux" : "R squared")
    .replace(/\bn°\s*/gi, fr ? "numéro " : "number ").replace(/\bTTC\b/g, fr ? "toutes taxes comprises" : "including VAT")
    .replace(/\bHT\b/g, fr ? "hors taxes" : "excluding VAT").replace(/\bexcl\. VAT\b/gi, "excluding VAT");
  if (fr) s = s.replace(/\bCA\b/g, "chiffre d'affaires").replace(/\bTVA\b/g, "T V A");
  return s.replace(/\s+/g, " ").replace(/\s+([,.;:!?])/g, "$1").trim();
}

export type Tone = "neutral" | "warm" | "serious" | "calm" | "upbeat";
type Piece = { text: string; tone: Tone; para: boolean; started: boolean; first: boolean; audio?: Promise<AudioBuffer | null> };
type SpeakerOptions = {
  lang: () => string;                                   // language of what is being said
  neural?: () => { on: boolean; voice: string | null }; // use the neural voice of the server, and which one
  onStart?: () => void; onDrained?: () => void; onSay?: (text: string) => void;
  onFallback?: () => void;                              // the neural voice did not answer: the PC voice took over
};

export class Speaker {
  private queue: Piece[] = [];
  private buf = "";
  private gen = 0;
  private open = false;        // an answer is still being written
  private talking = false;
  private started = false;
  private spoken = 0;
  private count = 0;
  private tableSaid = false;
  private capped = false;
  private tone: Tone = "neutral";
  private engine: "neural" | "browser" = "browser";
  private watchdog: any = 0;
  private kick: any = 0;
  private gap: any = 0;
  private current: any = null; // keeps the utterance alive: some browsers drop its "end" event otherwise
  private ctx: any = null;
  private master: any = null;
  private analyser: any = null;
  private meterBuf: Float32Array | null = null;
  private source: any = null;
  private inflight = 0;
  private aborter: AbortController | null = null;
  private held = false;        // paused in the middle of a sentence: someone started to speak
  private holdTimer: any = 0;
  private waiting = false;     // the next sentence is due as soon as the hold ends
  constructor(private o: SpeakerOptions) {}

  get busy() { return this.open || this.talking || this.queue.length > 0; }
  get neural() { return this.engine === "neural"; }

  /** Call from a click: browsers only let a page make sound after the user has acted. */
  unlock() {
    try {
      if (!this.ctx) {
        this.ctx = new (W.AudioContext || W.webkitAudioContext)();
        this.master = this.ctx.createGain();
        this.analyser = this.ctx.createAnalyser(); this.analyser.fftSize = 1024;
        this.meterBuf = new Float32Array(this.analyser.fftSize);
        this.master.connect(this.analyser); this.analyser.connect(this.ctx.destination);
      }
      if (this.ctx.state === "suspended") this.ctx.resume();
    } catch { this.ctx = null; }
  }

  /** Start a new answer (anything still being said is cut). */
  begin() {
    this.cancel(); this.open = true;
    const n = this.o.neural?.();
    this.engine = n?.on && this.ctx ? "neural" : "browser";
    this.aborter = new AbortController();
  }
  /** How the voice should sound from here on (set by Rafik at the start of a spoken answer). */
  setTone(tone: string) { if (["neutral", "warm", "serious", "calm", "upbeat"].includes(tone)) this.tone = tone as Tone; }
  /** More text of the answer, as it is written. */
  push(delta: string) { if (this.open) { this.buf += delta; this.take(false); } }
  /** The answer is complete. */
  end() {
    if (!this.open) return;
    this.take(true); this.open = false;
    if (!this.talking && !this.queue.length) this.o.onDrained?.();
  }
  say(text: string, tone: Tone = "neutral") { this.begin(); this.tone = tone; this.push(text); this.end(); }
  /** Silence, now. onDrained is not called. */
  stop() { this.cancel(); }
  /** Pause in the middle of a sentence, because someone started to speak. release() goes on from the same place; stop() gives up. */
  hold() {
    if (this.held || !this.busy) return;
    this.held = true;
    if (this.engine === "neural" && this.ctx && this.master) {
      const now = this.ctx.currentTime;
      this.master.gain.cancelScheduledValues(now); this.master.gain.setValueAtTime(this.master.gain.value, now); this.master.gain.linearRampToValueAtTime(0, now + 0.06);
      this.holdTimer = setTimeout(() => { if (this.held) { try { this.ctx.suspend(); } catch { /* closed */ } } }, 80);
    } else { try { W.speechSynthesis?.pause(); } catch { /* nothing playing */ } }
  }
  release() {
    if (!this.held) return;
    this.held = false; clearTimeout(this.holdTimer);
    try { W.speechSynthesis?.resume(); } catch { /* nothing paused */ }
    if (this.ctx && this.master) {
      try { this.ctx.resume(); } catch { /* closed */ }
      const now = this.ctx.currentTime;
      this.master.gain.cancelScheduledValues(now); this.master.gain.setValueAtTime(this.master.gain.value, now); this.master.gain.linearRampToValueAtTime(1, now + 0.08);
    }
    if (this.waiting) { this.waiting = false; this.next(); }
  }
  get holding() { return this.held; }
  /** 0 to 1: how loud Rafik's voice is right now (neural voice only), for the animation. */
  level() {
    if (!this.analyser || !this.meterBuf || !this.talking || this.engine !== "neural") return 0;
    this.analyser.getFloatTimeDomainData(this.meterBuf);
    let sum = 0;
    for (let i = 0; i < this.meterBuf.length; i++) sum += this.meterBuf[i] * this.meterBuf[i];
    return Math.min(1, Math.sqrt(sum / this.meterBuf.length) * 6);
  }

  private cancel() {
    this.gen++; this.queue = []; this.buf = ""; this.open = false; this.talking = false; this.started = false;
    this.spoken = 0; this.count = 0; this.tableSaid = false; this.capped = false; this.current = null; this.tone = "neutral"; this.inflight = 0;
    clearTimeout(this.watchdog); clearTimeout(this.kick); clearTimeout(this.gap); this.kick = 0;
    this.aborter?.abort(); this.aborter = null;
    this.waiting = false;
    if (this.held) { this.held = false; clearTimeout(this.holdTimer); try { this.ctx?.resume(); } catch { /* closed */ } try { W.speechSynthesis?.resume(); } catch { /* nothing paused */ } }
    const src = this.source; this.source = null;
    if (src && this.ctx && this.master) {
      const now = this.ctx.currentTime;                 // a short fade instead of a click
      this.master.gain.cancelScheduledValues(now); this.master.gain.setValueAtTime(this.master.gain.value, now); this.master.gain.linearRampToValueAtTime(0, now + 0.05);
      src.onended = null;
      try { src.stop(now + 0.06); } catch { /* already stopped */ }
    }
    try { W.speechSynthesis?.cancel(); } catch { /* nothing playing */ }
  }

  private add(text: string, para: boolean) {
    if (!text || this.capped) return;
    if (this.spoken + text.length > MAX_SPOKEN) { this.capped = true; text = REST_NOTE[this.o.lang()] || REST_NOTE.en; para = true; }
    this.spoken += text.length;
    const last = this.queue[this.queue.length - 1];
    // short sentences travel together (the voice sounds more natural with context), except the very first one:
    // it goes alone so that Rafik starts speaking as early as possible
    if (last && !last.started && this.count > 1 && last.tone === this.tone && last.text.length + text.length < 230) { last.text += ` ${text}`; last.para = para; }
    else { this.queue.push({ text, tone: this.tone, para, started: false, first: this.count === 0 }); this.count++; }
    this.pump();
  }

  private line(raw: string) {
    const lang = this.o.lang();
    if (/^\s*\|/.test(raw)) { if (!this.tableSaid) { this.tableSaid = true; this.add(TABLE_NOTE[lang] || TABLE_NOTE.en, true); } return; }
    const s = spokenLine(raw, lang);
    if (!s) return;
    const sentences = s.split(/(?<=[.!?…:])\s+(?=[^\s])/);
    let parts = sentences;
    if (this.engine === "neural") {
      // The voice service needs about as long to prepare a sentence as the sentence is long, and it answers one
      // request at a time. So Rafik speaks in pieces that grow: a few words first (he starts at once), then a short
      // piece, then pieces of normal length, each cut at a comma. Every piece is ready before the one before it ends.
      parts = [];
      for (const sentence of sentences) {
        const n = this.count + parts.length;
        let rest = sentence;
        if (n === 0 && sentence.length > 34) {
          const m = sentence.slice(0, 80).match(/^.{10,}?[,;:]\s/);
          if (m) { parts.push(m[0].trim()); rest = sentence.slice(m[0].length); }
        }
        parts.push(...clauses(rest, n + (rest === sentence ? 0 : 1) <= 1 ? 25 : 45, n + (rest === sentence ? 0 : 1) <= 1 ? 60 : 90));
      }
    }
    parts.forEach((part, i) => this.add(/[.!?…:,;]$/.test(part) ? part : `${part}.`, i === parts.length - 1));
  }

  private take(final: boolean) {
    let nl: number;
    while ((nl = this.buf.indexOf("\n")) >= 0) { this.line(this.buf.slice(0, nl)); this.buf = this.buf.slice(nl + 1); }
    if (final) { this.line(this.buf); this.buf = ""; }
    else if (this.buf.length > 40 && !/^\s*\|/.test(this.buf)) {
      // a long paragraph: do not wait for its end, say the sentences that are already complete
      const m = this.buf.match(/^([\s\S]*[.!?…])\s+(?=[^\s])/);
      if (m && !/\d[.,]$/.test(m[1])) { this.line(m[1]); this.buf = this.buf.slice(m[0].length); }
    }
    if (!this.talking && this.queue.length && !this.kick) this.kick = setTimeout(() => { this.kick = 0; this.next(); }, this.started ? 0 : 60);
  }

  /** Prepare the audio of the next sentence while the current one plays. One request at a time: measured, the voice
      service answers two requests sent together much more slowly than the same two sent one after the other. */
  private pump() {
    if (this.engine !== "neural") return;
    for (const piece of this.queue) {
      if (this.inflight >= 1) return;
      if (!piece.started) { piece.started = true; this.inflight++; piece.audio = this.fetchAudio(piece).finally(() => { this.inflight = Math.max(0, this.inflight - 1); this.pump(); }); }
    }
  }

  private async fetchAudio(piece: Piece): Promise<AudioBuffer | null> {
    const gen = this.gen, n = this.o.neural?.();
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const res = await fetch("/api/voice/tts", {
          method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, signal: this.aborter?.signal,
          body: JSON.stringify({ text: piece.text, tone: piece.tone, voice: n?.voice || "", speed: getRate(), urgent: piece.first }),
        });
        if (gen !== this.gen) return null;
        if (res.ok) return tidy(await this.ctx.decodeAudioData(await res.arrayBuffer()), this.ctx);
        return null;                       // 503: the server already tried three times
      } catch { if (gen !== this.gen) return null; }
    }
    return null;
  }

  private next() {
    if (this.talking) return;
    if (this.held) { this.waiting = true; return; }
    const piece = this.queue.shift();
    if (!piece) { if (!this.open) this.o.onDrained?.(); return; }
    this.talking = true;
    if (this.engine === "neural") this.playNeural(piece); else this.playBrowser(piece);
  }

  private begun(text: string) {
    if (!this.started) { this.started = true; this.o.onStart?.(); }
    this.o.onSay?.(text);
  }

  private async playNeural(piece: Piece) {
    const gen = this.gen;
    if (!piece.started) { piece.started = true; this.inflight++; piece.audio = this.fetchAudio(piece).finally(() => { this.inflight = Math.max(0, this.inflight - 1); this.pump(); }); }
    this.pump();
    // The piece is due now. If the voice service is too late, silence is worse than a plainer voice: the PC's voice takes over.
    const late = new Promise<null>((r) => setTimeout(() => r(null), this.started ? 4000 : 7000));
    const buffer = await Promise.race([piece.audio!, late]);
    while (this.held && gen === this.gen) await new Promise((r) => setTimeout(r, 60));
    if (gen !== this.gen) return;
    if (!buffer) {
      // the neural voice gave nothing: finish this answer with the PC's voice instead of staying silent
      this.engine = "browser"; this.aborter?.abort(); this.o.onFallback?.();
      this.playBrowser(piece);
      return;
    }
    const src = this.ctx.createBufferSource(), gain = this.ctx.createGain();
    src.buffer = buffer; gain.gain.value = evenGain(buffer);
    src.connect(gain); gain.connect(this.master);
    const now = this.ctx.currentTime;
    this.master.gain.cancelScheduledValues(now); this.master.gain.setValueAtTime(1, now);
    this.source = src;
    src.onended = () => {
      if (gen !== this.gen || this.source !== src) return;
      this.source = null;
      // a breath between sentences, a longer one between ideas
      this.gap = setTimeout(() => { if (gen === this.gen) { this.talking = false; this.next(); } }, piece.para ? 330 : /[,;]$/.test(piece.text) ? 20 : 140);
    };
    this.begun(piece.text);
    src.start();
  }

  private playBrowser(piece: Piece) {
    const gen = this.gen, lang = this.o.lang();
    const u = new W.SpeechSynthesisUtterance(piece.text);
    const voice = pickVoice(lang);
    if (voice) { u.voice = voice; u.lang = voice.lang; } else u.lang = LOCALE[lang] || "en-US";
    u.rate = getRate();
    const done = () => {
      if (gen !== this.gen || this.current !== u) return;
      clearTimeout(this.watchdog); this.current = null; this.talking = false;
      this.next();
    };
    u.onstart = () => { if (gen === this.gen && !this.started) { this.started = true; this.o.onStart?.(); } };
    u.onend = done; u.onerror = done;
    this.current = u;
    this.watchdog = setTimeout(done, 7000 + piece.text.length * 140);   // a browser that never says "finished" must not block the conversation
    this.o.onSay?.(piece.text);
    try { W.speechSynthesis.speak(u); } catch { done(); }
  }
}

/** A sentence longer than `max` is cut at its commas into pieces of at least `min` characters ("624,300" is never cut: no space follows its comma). */
function clauses(sentence: string, min: number, max: number): string[] {
  if (sentence.length <= max) return [sentence];
  const out: string[] = [];
  let cur = "";
  for (const bit of sentence.split(/(?<=[,;:])\s+/)) {
    cur = cur ? `${cur} ${bit}` : bit;
    if (cur.length >= min) { out.push(cur); cur = ""; }
  }
  if (cur) { if (out.length && cur.length < 18) out[out.length - 1] += ` ${cur}`; else out.push(cur); }
  return out;
}

/** Cut the silence the voice service leaves at both ends of a sentence, so that pauses are ours to decide. */
function tidy(buffer: AudioBuffer, ctx: any): AudioBuffer {
  const d = buffer.getChannelData(0), rate = buffer.sampleRate, keep = Math.floor(rate * 0.03);
  let a = 0, z = d.length - 1;
  while (a < z && Math.abs(d[a]) < 0.004) a++;
  while (z > a && Math.abs(d[z]) < 0.004) z--;
  a = Math.max(0, a - keep); z = Math.min(d.length - 1, z + keep * 2);
  if (z - a < rate * 0.05 || (a === 0 && z === d.length - 1)) return buffer;
  const out = ctx.createBuffer(buffer.numberOfChannels, z - a + 1, rate);
  for (let c = 0; c < buffer.numberOfChannels; c++) out.copyToChannel(buffer.getChannelData(c).subarray(a, z + 1), c);
  return out;
}

/** The gain that brings a sentence to the same loudness as the others, never loud enough to distort. */
function evenGain(buffer: AudioBuffer): number {
  const d = buffer.getChannelData(0);
  let sum = 0, n = 0, peak = 0;
  for (let i = 0; i < d.length; i += 4) { const v = Math.abs(d[i]); if (v > peak) peak = v; if (v > 0.01) { sum += v * v; n++; } }
  if (!n || !peak) return 1;
  const want = 0.11 / Math.sqrt(sum / n);                 // same average level for every sentence
  return Math.max(0.6, Math.min(1.8, want, 0.92 / peak)); // never above full scale: no clipping
}

/** Words that end a voice conversation when said alone. */
const plain = (s: string) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9\s]/g, " ").split(/\s+/).filter(Boolean);
/** What the microphone caught is Rafik's own voice coming back from the loudspeakers: the same words, in the same order, as what he just said. */
export function isEcho(heard: string, said: string): boolean {
  const h = plain(heard), s = plain(said);
  if (!h.length || !s.length) return false;
  const text = ` ${s.join(" ")} `;
  if (h.length < 3) return text.includes(` ${h.join(" ")} `);
  const known = new Set(s);
  const cover = h.filter((w) => known.has(w)).length / h.length;
  let run = false;
  for (let i = 0; i + 3 <= h.length && !run; i++) run = text.includes(` ${h.slice(i, i + 3).join(" ")} `);
  return run && cover >= 0.6;
}
/** "Stop", "wait": said over Rafik, it means "be quiet and listen", not "end the conversation". */
export const isHush = (text: string) => /^(ok(ay)?,? )?(stop|arr[êe]te[zr]?|attends?|attendez|wait|hold on|one (second|moment)|une (seconde|minute)|un (instant|moment)|silence|chut|tais[- ]toi|pause|assez|enough|that'?s enough|c'est bon|ca suffit|ça suffit)( rafik)?( s'il (te|vous) pla[iî]t| please)?[ .!]*$/i.test(text.trim());
/** "Ok", "yes", "hmm": a listener's small word. Rafik goes on speaking. */
export const isNod = (text: string) => /^(ok(ay)?|d'accord|oui|ouais|yes|yeah|yep|h+m+|m+h*m*|uh[- ]?huh|right|i see|je vois|ah|oh|ah bon|ah oui|bien|tr[èe]s bien|super|g[ée]nial|great|good|nice|cool|parfait|perfect|exactly|exactement|voil[àa])([ ,.!]+(ok(ay)?|d'accord|oui|yes))?[ .!]*$/i.test(text.trim());
export const isGoodbye = (text: string) => /^(stop|arr[êe]te|arr[êe]ter|merci,? au revoir|au revoir|goodbye|bye|that'?s all|c'est tout|termin[ée]|fin)[ .!]*$/i.test(text.trim());
