import { ArrowUp, AudioLines, Check, Languages, MessageSquarePlus, Mic, MicOff, MousePointerClick, PanelRight, PhoneOff, Square, TriangleAlert, Volume2, X } from "lucide-react";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import ReactMarkdown from "react-markdown";
import { useLocation, useNavigate } from "react-router-dom";
import remarkGfm from "remark-gfm";
import { api, chatStream } from "../api";
import { useApp } from "../state";
import { getMic, getRate, guessLang, isEcho, isGoodbye, isHush, isNod, Listener, listMics, MicMeter, pickVoice, Recorder, setMic, Speaker, voicesFor, voiceStatus, voiceSupport } from "../voice";
import type { Heard, Mic, MicInUse, Tone, VoiceStatus } from "../voice";
import RafikMark, { FACES } from "./RafikMark";

type Spot = { x: number; y: number };

const MD_PLUGINS = [remarkGfm];
const MD_PARTS = { a: ({ children }: any) => <span>{children}</span>, img: () => null };
/** One answer of Rafik. Kept as it is while its text does not change: before, every new word of the answer being
 *  written (and every voice event) made the browser read all the earlier answers again. */
const Answer = memo(function Answer({ text }: { text: string }) {
  return <div className="md"><ReactMarkdown remarkPlugins={MD_PLUGINS} components={MD_PARTS}>{text}</ReactMarkdown></div>;
});

type Turn = { role: "user" | "assistant"; text: string; tools?: any[]; actions?: any[]; error?: any; live?: boolean; focus?: string | null };
const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
const SUGGEST: Record<string, [string, string][]> = {
  overview: [["What needs my attention today?", "Qu'est-ce qui demande mon attention aujourd'hui ?"], ["Which customer should I call first, and why?", "Quel client dois-je appeler en premier, et pourquoi ?"], ["Which best sellers are out of stock?", "Quelles meilleures ventes sont en rupture ?"]],
  sales: [["How is revenue this month compared with last month?", "Comment se porte le CA ce mois par rapport au mois dernier ?"], ["What are my 5 best-selling products?", "Quels sont mes 5 produits les plus vendus ?"], ["Which day of the week sells the most?", "Quel jour de la semaine vend le plus ?"]],
  payments: [["Did I receive more money than I paid out?", "Ai-je encaissé plus que je n'ai décaissé ?"], ["Which payment method is used the most?", "Quel mode de paiement est le plus utilisé ?"]],
  suppliers: [["Am I too dependent on one supplier?", "Suis-je trop dépendant d'un fournisseur ?"], ["Predict the payment delay of a supplier invoice", "Prédis le délai de paiement d'une facture fournisseur"], ["Who are my biggest suppliers?", "Qui sont mes plus gros fournisseurs ?"]],
  pricing: [["Am I giving too many discounts?", "Est-ce que j'accorde trop de remises ?"], ["Which products are discounted the most?", "Quels produits sont les plus remisés ?"]],
  cash: [["What is my net cash flow?", "Quel est mon flux de trésorerie net ?"], ["How many transactions are delivered but not paid?", "Combien de transactions sont livrées mais non payées ?"]],
  customers: [["Which customers did I lose this month?", "Quels clients ai-je perdus ce mois ?"], ["Who is my biggest customer and how much do I depend on them?", "Qui est mon plus gros client et à quel point j'en dépends ?"]],
  stock: [["Which best sellers should I reorder first?", "Quelles meilleures ventes dois-je réapprovisionner en premier ?"], ["Which products are about to run out?", "Quels produits vont bientôt manquer ?"], ["How much stock is not moving?", "Quelle part du stock ne bouge pas ?"]],
  system: [["Is the data up to date?", "Les données sont-elles à jour ?"], ["Which forecasts are available?", "Quelles prévisions sont disponibles ?"]],
};

// Voice test sentences. They describe how Rafik sounds; none of them states a business fact.
const TESTS: [string, Tone][] = [["hello", "warm"], ["analysis", "neutral"], ["warning", "serious"], ["good", "upbeat"], ["calm", "calm"], ["mixed", "neutral"]];
const SAMPLES: Record<string, [string, string]> = {
  hello: ["Hello, I'm Rafik. I'm here whenever you want to talk about the pharmacy.", "Bonjour, je suis Rafik. Je suis là dès que vous voulez parler de la pharmacie."],
  analysis: ["This is how I sound when I walk you through your figures. First the result, then what explains it, and then what you can do about it.",
    "Voici ma voix quand je vous présente vos chiffres. D'abord le résultat, ensuite ce qui l'explique, et enfin ce que vous pouvez faire."],
  warning: ["And this is how I sound when something needs your attention today. I will say it plainly, and I will tell you why.",
    "Et voici ma voix quand quelque chose demande votre attention aujourd'hui. Je vous le dirai clairement, et je vous dirai pourquoi."],
  good: ["When the news is good, you will hear it in my voice. A good result deserves to be said with a smile!",
    "Quand les nouvelles sont bonnes, vous l'entendrez dans ma voix. Un bon résultat mérite d'être annoncé avec le sourire !"],
  calm: ["If something goes wrong, I stay calm. I explain what happened, and what we can do next.",
    "Si quelque chose ne va pas, je reste calme. Je vous explique ce qui s'est passé, et ce que nous pouvons faire ensuite."],
  mixed: ["I can change language in the middle of a conversation. Je peux aussi continuer en français, avec la même voix.",
    "Je peux changer de langue au milieu d'une conversation. I can also carry on in English, with the same voice."],
};

export default function Rafi() {
  const { lang, t, tx, meta, rafiOpen, setRafiOpen, ask, filters, setFilters, setHighlight, setOpenModel, sync, refreshMeta } = useApp();
  const nav = useNavigate();
  const loc = useLocation();
  const page = loc.pathname === "/" ? "overview" : loc.pathname.slice(1);
  const [cid, setCid] = useState(() => localStorage.getItem("pp_chat") || "");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [activity, setActivity] = useState<string | null>(null);
  const [configured, setConfigured] = useState<boolean>(true);
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const handled = useRef(0);
  const box = useRef<HTMLTextAreaElement>(null);

  // ---- voice: dictation (speech to text), voice conversation (speech to speech), read aloud
  const support = useMemo(voiceSupport, []);
  const [engines, setEngines] = useState<VoiceStatus | null>(null);
  const [dictating, setDictating] = useState(false);
  const [talk, setTalk] = useState(false);
  const [vstate, setVstate] = useState<"listening" | "thinking" | "speaking">("listening");
  const [muted, setMuted] = useState(false);
  const [heard, setHeard] = useState("");
  const [hearing, setHearing] = useState<"" | "speech" | "writing" | "missed">("");
  const [spoken, setSpoken] = useState<string | null>(null);   // the language found in the user's voice
  const [saying, setSaying] = useState("");
  const [verror, setVerror] = useState<string | null>(null);
  const [vnote, setVnote] = useState<string | null>(null);
  const [reading, setReading] = useState<number | null>(null);
  const [voices, setVoices] = useState<any[]>([]);
  const [voiceName, setVoiceName] = useState("");
  const [rate, setRate] = useState(getRate);
  const [bargeIn, setBargeIn] = useState(() => localStorage.getItem("pp_bargein") !== "0");   // speak over Rafik to interrupt him
  const [over, setOver] = useState(false);        // someone is speaking over Rafik right now
  const [neuralOn, setNeuralOn] = useState(() => localStorage.getItem("pp_neural") !== "0");
  const [neuralVoice, setNeuralVoice] = useState(() => localStorage.getItem("pp_nvoice") || "");
  const [micUsed, setMicUsed] = useState<MicInUse | null>(null);   // the microphone that is open
  const [micQuiet, setMicQuiet] = useState(false);                 // it gives no sound at all
  const [mics, setMics] = useState<Mic[]>([]);
  const [micId, setMicId] = useState(getMic);
  const ears = useRef<Listener | Recorder | null>(null);
  const speaker = useRef<Speaker | null>(null);
  const meter = useRef<MicMeter | null>(null);
  const said = useRef<string[]>([]);              // the sentences of the answer Rafik has said so far
  const asked = useRef("");                       // the question he is answering
  const running = useRef<Promise<void> | null>(null);
  const orb = useRef<HTMLButtonElement>(null);
  const dictBase = useRef("");
  const convLang = useRef<string | null>(null);   // language of the voice conversation, set by the recogniser
  const sayLang = useRef<string | null>(null);    // language of what Rafik is saying aloud
  const localEars = !!engines?.stt.available && support.meter;    // recogniser on this PC: finds the language from the voice
  const neuralReady = !!engines?.tts.available;
  const canListen = localEars || support.listen;
  const canSpeak = neuralReady || support.speak;
  const live = useRef<any>({});          // what long-lived voice callbacks need from the latest render
  live.current = { ...live.current, lang, talk, vstate, muted, bargeIn, busy, localEars, neural: neuralOn && neuralReady, neuralVoice: neuralVoice || engines?.tts.default || null };

  const getSpeaker = () => (speaker.current ??= new Speaker({
    lang: () => sayLang.current || live.current.lang,
    neural: () => ({ on: live.current.neural, voice: live.current.neuralVoice }),
    onStart: () => { said.current = []; if (live.current.talk) setVstate("speaking"); },
    onSay: (text) => { setSaying(text); said.current.push(text); },
    onFallback: () => setVnote("voice_fallback"),
    onDrained: () => {
      setReading(null); setSaying("");
      setOver(false);
      if (live.current.talk) { setVstate("listening"); live.current.floor(false); }
    },
  }));

  /** Ears. The recogniser of this PC when it is there (it finds French or English from the voice itself), else the browser's. */
  const openEars = async (mode: "talk" | "dictate", onText: (text: string, info?: Heard) => void, onFail: (reason: string) => void) => {
    const browser = () => {
      const l = new Listener({
        lang: () => live.current.lang, endAfterMs: mode === "talk" ? 1300 : 1200, idleMs: mode === "dictate" ? 12000 : undefined,
        onPartial: (text) => (mode === "talk" ? setHeard(text) : setInput(dictBase.current + text)),
        onUtterance: (text) => onText(text), onIdle: mode === "dictate" ? () => stopDictation() : undefined, onError: onFail,
      });
      ears.current = l; l.start();
      if (mode === "talk") { meter.current = new MicMeter(); meter.current.start(); }
    };
    if (!live.current.localEars) { browser(); return; }
    const r: Recorder = new Recorder({
      hint: () => live.current.lang, language: () => convLang.current, endAfterMs: mode === "talk" ? 700 : 900,
      onSpeech: (on, spokenOver) => {
        // someone speaks over Rafik: he pauses at once, in the middle of his sentence, and listens
        if (on && spokenOver && live.current.talk) { setOver(true); if (live.current.vstate === "speaking") speaker.current?.hold(); }
        setHearing(on ? "speech" : "");
      },
      onBusy: (on) => setHearing(on ? "writing" : ""),
      onNothing: (spokenOver) => { if (spokenOver) live.current.carryOn(); else setHearing("missed"); },   // a noise, not words: he goes on
      onMic: (m) => { setMicUsed(m); listMics().then(setMics); }, onQuiet: (q) => { if (ears.current === r) setMicQuiet(q); },
      onUtterance: (text, info) => { convLang.current = info.language; setSpoken(info.language); onText(text, info); },
      onError: (reason) => { if (ears.current !== r) return; if (reason === "engine" && support.listen) browser(); else onFail(reason); },
    });
    ears.current = r;
    await r.start();
    if (ears.current !== r) r.stop();       // closed while the microphone was opening
  };

  /** Rafik takes the floor (he thinks or speaks) or gives it back. With "speak over Rafik" on, the microphone keeps listening. */
  const floor = (rafik: boolean) => {
    const e = ears.current; if (!e) return;
    if (e instanceof Recorder && live.current.bargeIn) { e.guard(rafik); if (!live.current.muted) e.resume(); }
    else if (rafik) e.pause(); else if (!live.current.muted) e.resume();
  };
  /** What was heard over Rafik was nothing to stop for: he goes on from where he paused. */
  const carryOn = () => { setOver(false); setHearing(""); speaker.current?.release(); };
  live.current.floor = floor; live.current.carryOn = carryOn;
  const stopDictation = () => { if (!live.current.talk) { ears.current?.stop(); ears.current = null; setMicUsed(null); setMicQuiet(false); } setDictating(false); setHearing(""); };
  /** Another microphone was chosen in the settings: use it at once. */
  const changeMic = (id: string) => {
    setMic(id); setMicId(id); setMicQuiet(false);
    const e = ears.current; if (e instanceof Recorder) e.reopen();
  };
  const micNote = !micUsed ? null
    : micQuiet ? t(micUsed.real ? "voice_mic_quiet" : "voice_mic_fake_only").replace("{mic}", micUsed.label || "?")
    : !micUsed.real ? t("voice_mic_fake_only").replace("{mic}", micUsed.label)
    : micUsed.replaced ? t("voice_mic_replaced").replace("{bad}", micUsed.replaced).replace("{mic}", micUsed.label) : null;
  const toggleDictation = () => {
    if (dictating) { stopDictation(); return; }
    speaker.current?.stop(); setReading(null); setVerror(null);
    dictBase.current = input.trim() ? `${input.trim()} ` : "";
    convLang.current = null;
    setDictating(true); box.current?.focus();
    openEars("dictate", (text) => { dictBase.current = `${dictBase.current}${text.charAt(0).toUpperCase()}${text.slice(1)} `; setInput(dictBase.current); },
      (reason) => { setVerror(reason); ears.current = null; setDictating(false); });
  };

  const endTalk = (keepError = false) => {
    ears.current?.stop(); ears.current = null;
    speaker.current?.stop(); meter.current?.stop(); meter.current = null;
    live.current.talk = false;
    setTalk(false); setMuted(false); setHeard(""); setSaying(""); setHearing(""); setVnote(null); setMicUsed(null); setMicQuiet(false); setOver(false);
    if (!keepError) setVerror(null);
  };
  const startTalk = () => {
    if (talk) return;
    if (dictating) stopDictation();
    setVerror(null); setVnote(null); setHeard(""); setSaying(""); setHearing(""); setMuted(false); setReading(null); setSpoken(null);
    convLang.current = null; sayLang.current = null;
    const sp = getSpeaker(); sp.stop(); sp.unlock();
    try { const u = new SpeechSynthesisUtterance(" "); u.volume = 0; window.speechSynthesis.speak(u); } catch { /* voice unlocked by this click where needed */ }
    live.current.talk = true;
    setTalk(true); setVstate("listening");
    openEars("talk", (text, info) => {
      if (info?.over && live.current.vstate !== "listening") {
        // said while Rafik was thinking or speaking
        const speaking = live.current.vstate === "speaking";
        if (speaking && isEcho(text, said.current.slice(-3).join(" "))) { carryOn(); return; }   // his own voice, back from the loudspeakers
        if (isHush(text)) { setOver(false); live.current.interrupt(); return; }                   // "stop", "wait": he is quiet and listens
        if (isGoodbye(text)) { endTalk(); return; }
        if (isNod(text)) { carryOn(); return; }                                                   // "ok", "yes": he goes on
        // a real sentence: he stops and answers that. A question cut before any answer is kept in front of it.
        const whole = !speaking && asked.current ? `${asked.current} ${text}` : text;
        setOver(false); speaker.current?.stop(); setSaying("");
        if (info) sayLang.current = info.language;
        asked.current = whole; setHeard(text); setHearing(""); setVstate("thinking");
        live.current.send(whole, null, true, true);
        return;
      }
      if (info) sayLang.current = info.language;          // Rafik answers, and speaks, in the language he just heard
      if (isGoodbye(text)) { endTalk(); return; }
      if (live.current.busy) return;                      // an answer is still being written: keep listening
      floor(true); asked.current = text; setHeard(text); setHearing(""); setVstate("thinking");
      live.current.send(text, null, true);
    }, (reason) => { setVerror(reason); endTalk(true); });
  };
  const toggleMute = () => {
    const m = !live.current.muted;
    live.current.muted = m; setMuted(m);
    if (m) ears.current?.pause(); else if (live.current.vstate === "listening" || (live.current.bargeIn && ears.current instanceof Recorder)) ears.current?.resume();
  };
  /** Tap on the circle: cut Rafik and listen again; while listening, mute or unmute the microphone. */
  const interrupt = () => {
    if (!live.current.talk) return;
    if (live.current.vstate === "listening") { toggleMute(); return; }
    speaker.current?.stop(); abort.current?.abort();
    setSaying(""); setHearing(""); setOver(false); setVstate("listening");
    floor(false);
  };
  live.current.interrupt = interrupt;

  const readAloud = (i: number, text: string) => {
    if (reading === i) { speaker.current?.stop(); setReading(null); return; }
    if (dictating) stopDictation();
    sayLang.current = guessLang(text, lang);
    const sp = getSpeaker(); sp.unlock();
    setReading(i); sp.say(text);
  };
  /** Voice test: hear the chosen voice in each tone, in the language of the conversation. */
  const trySample = (key: string, tone: Tone) => {
    const L = (convLang.current || lang) === "fr" ? 1 : 0;
    sayLang.current = L ? "fr" : "en";
    floor(true); setHeard("");
    const sp = getSpeaker(); sp.unlock(); sp.say(SAMPLES[key][L], tone);
  };

  useEffect(() => {
    if (!support.speak) return;
    const load = () => { setVoices(voicesFor(lang)); setVoiceName(pickVoice(lang)?.name || ""); };
    load();
    window.speechSynthesis.addEventListener?.("voiceschanged", load);
    return () => window.speechSynthesis.removeEventListener?.("voiceschanged", load);
  }, [lang, support.speak]);
  // which voice engines this PC has; opening the panel also wakes the recogniser so the first sentence is not slow
  useEffect(() => { if (rafiOpen) voiceStatus(true).then((s) => s && setEngines(s)); }, [rafiOpen]);
  // the circle follows the real sound: the microphone while listening, Rafik's own voice while he speaks
  useEffect(() => {
    if (!talk) return;
    let raf = 0;
    const tick = () => {
      const e: any = ears.current, m = meter.current;
      const mic = e?.level ? e.level() : m ? m.level() : 0;
      const lvl = live.current.vstate === "speaking" ? speaker.current?.level() || 0 : live.current.vstate === "listening" ? mic : 0;
      orb.current?.style.setProperty("--lvl", lvl.toFixed(3));
      if (live.current.bargeIn && !(e instanceof Recorder) && live.current.vstate === "speaking" && (e?.voiceFor ? e.voiceFor(350) : m?.voiceFor(350))) live.current.interrupt();
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [talk]);
  useEffect(() => { if (!rafiOpen) { endTalk(); ears.current?.stop(); ears.current = null; setDictating(false); speaker.current?.stop(); setReading(null); } }, [rafiOpen]); // eslint-disable-line
  useEffect(() => () => { ears.current?.stop(); speaker.current?.stop(); meter.current?.stop(); }, []);
  useEffect(() => { Object.values(FACES).forEach((src) => { new Image().src = src; }); }, []);   // no blink when the mood changes

  useEffect(() => { setConfigured(meta?.rafi9?.configured ?? true); }, [meta]);
  useEffect(() => {
    if (!cid) { const id = newId(); localStorage.setItem("pp_chat", id); setCid(id); return; }
    api("/rafi9/history", { conversation: cid }).then((h) => { setTurns(h.turns); setConfigured(h.configured); }).catch(() => undefined);
  }, [cid]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns, activity, rafiOpen]);
  useEffect(() => { if (rafiOpen) { box.current?.focus(); api("/rafi9/status").then((s) => setConfigured(s.configured)).catch(() => undefined); } }, [rafiOpen]);

  const act = (a: any) => {
    if (a.action === "navigate") nav(a.page === "overview" ? "/" : `/${a.page}`);
    if (a.action === "highlight") { if (a.page !== page) nav(a.page === "overview" ? "/" : `/${a.page}`); setTimeout(() => setHighlight(a.visual), a.page !== page ? 900 : 50); }
    if (a.action === "set_filters") { setFilters(a.page, a.filters); if (a.page !== page) nav(`/${a.page}`); }
    if (a.action === "clear_filters") setFilters(a.page || page, {});
    if (a.action === "open_model") { if (a.page !== page) nav(`/${a.page}`); setTimeout(() => setOpenModel(a.model), a.page !== page ? 900 : 50); }
  };

  const send = async (text: string, focus?: string | null, voice = false, force = false) => {
    text = text.trim();
    if (!text || (busy && !force)) return;
    if (force) { abort.current?.abort(); try { await running.current; } catch { /* the cut answer has ended */ } }   // spoken over: the answer in progress is cut first
    let finished = () => {};
    running.current = new Promise<void>((r) => { finished = r; });
    if (!voice) { stopDictation(); speaker.current?.stop(); setReading(null); }
    else getSpeaker().begin();
    setInput("");
    setBusy(true);
    setActivity(t("rafi_thinking"));
    setTurns((ts) => [...ts, { role: "user", text, focus }, { role: "assistant", text: "", tools: [], actions: [], live: true }]);
    const patch = (fn: (a: Turn) => Turn) => setTurns((ts) => ts.map((x, i) => (i === ts.length - 1 ? fn(x) : x)));
    abort.current = new AbortController();
    try {
      await chatStream({ conversation: cid, message: text, context: { page, lang, filters: filters[page] || {}, focus: focus || null, version: sync.version, voice, spoken: voice ? convLang.current : null } }, (e) => {
        if (e.type === "setup") { setConfigured(false); patch((a) => ({ ...a, error: "setup" })); }
        if (e.type === "text") { setActivity(null); patch((a) => ({ ...a, text: a.text + e.delta })); if (voice) speaker.current?.push(e.delta); }
        else if (e.type === "tone") { if (voice) speaker.current?.setTone(e.tone); }
        if (e.type === "tool" && e.state === "start") { setActivity(tx(e.label) + "…"); patch((a) => ({ ...a, tools: [...(a.tools || []), { name: e.name, label: e.label, ok: true }] })); }
        if (e.type === "tool" && e.state === "done") setActivity(t("rafi_thinking"));
        if (e.type === "tool" && e.state === "error") patch((a) => ({ ...a, tools: (a.tools || []).map((x, i, arr) => (i === arr.length - 1 ? { ...x, ok: false } : x)) }));
        if (e.type === "action") { act(e.action); patch((a) => ({ ...a, actions: [...(a.actions || []), e.action] })); }
        if (e.type === "error") patch((a) => ({ ...a, error: e.message }));
      }, abort.current.signal);
    } catch (e: any) {
      if (e?.name !== "AbortError") patch((a) => ({ ...a, error: { en: t("rafi_error"), fr: t("rafi_error") } }));
    } finally {
      patch((a) => ({ ...a, live: false }));
      setBusy(false);
      setActivity(null);
      refreshMeta();
      if (voice) speaker.current?.end();       // nothing to say (error, stopped): the conversation goes back to listening
      finished();
    }
  };
  live.current.send = send;
  // "Ask Rafik" buttons on charts and figures
  useEffect(() => { if (ask && ask.id !== handled.current) { handled.current = ask.id; send(ask.text, ask.focus); } }, [ask]); // eslint-disable-line

  const fresh = () => { abort.current?.abort(); api("/rafi9/reset", { conversation: cid }).catch(() => undefined); const id = newId(); localStorage.setItem("pp_chat", id); setTurns([]); setCid(id); };
  const pageTitle = (p: string) => tx(meta?.pages?.find((x: any) => x.id === p)?.title) || p;
  const actionText = (a: any) => `${t("act_" + a.action)}${a.action === "open_model" ? "" : a.page ? ` · ${pageTitle(a.page)}` : ""}`;
  const suggestions = SUGGEST[page] || SUGGEST.overview;

  // ---- the window floats over the page (the page never shrinks for it) and can be moved with the mouse: grab the header.
  //      Until it is moved it opens on the right side.
  const panel = useRef<HTMLElement>(null);
  const grip = useRef<{ dx: number; dy: number; x0: number; y0: number; moved: boolean; last: Spot | null } | null>(null);
  const [pos, setPos] = useState<Spot | null>(() => {
    try { const p = JSON.parse(localStorage.getItem("pp_rafi_pos") || "null"); return p && Number.isFinite(p.x) && Number.isFinite(p.y) ? { x: p.x, y: p.y } : null; } catch { return null; }
  });
  const [wide, setWide] = useState(() => window.innerWidth >= 720);      // on a narrow screen the window fills the screen and is not moved
  const [moving, setMoving] = useState(false);
  const floating = !!pos && wide;
  const fit = (x: number, y: number): Spot => {      // never out of the screen: the header always stays reachable
    const w = panel.current?.offsetWidth || 404;
    return { x: Math.round(Math.min(Math.max(8, x), Math.max(8, window.innerWidth - w - 8))), y: Math.round(Math.min(Math.max(8, y), Math.max(8, window.innerHeight - 70))) };
  };
  useEffect(() => {
    const on = () => { setWide(window.innerWidth >= 720); setPos((p) => { if (!p) return p; const f = fit(p.x, p.y); return f.x === p.x && f.y === p.y ? p : f; }); };
    on(); window.addEventListener("resize", on); return () => window.removeEventListener("resize", on);
  }, []);
  useEffect(() => { if (pos) localStorage.setItem("pp_rafi_pos", JSON.stringify(pos)); else localStorage.removeItem("pp_rafi_pos"); }, [pos]);
  const grab = (e: ReactPointerEvent<HTMLElement>) => {
    if (e.button !== 0 || !wide || !panel.current || (e.target as HTMLElement).closest("button")) return;
    const r = panel.current.getBoundingClientRect();
    grip.current = { dx: e.clientX - r.left, dy: e.clientY - r.top, x0: e.clientX, y0: e.clientY, moved: false, last: null };
    window.getSelection()?.removeAllRanges();      // selected text would be dragged by the browser instead of the window
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* the move still works while the pointer stays on the header */ }
  };
  const drag = (e: ReactPointerEvent<HTMLElement>) => {
    const g = grip.current;
    if (!g || !panel.current) return;
    if (!g.moved && Math.hypot(e.clientX - g.x0, e.clientY - g.y0) < 5) return;      // a click is not a move
    const p = fit(e.clientX - g.dx, e.clientY - g.dy);
    g.last = p;
    if (!g.moved) { g.moved = true; setMoving(true); setPos(p); return; }
    panel.current.style.left = `${p.x}px`; panel.current.style.top = `${p.y}px`;      // straight to the page while moving: no redraw of the conversation
  };
  const drop = (e: ReactPointerEvent<HTMLElement>) => {
    const g = grip.current;
    if (!g) return;
    grip.current = null;
    try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* already released */ }
    if (g.moved) { setMoving(false); if (g.last) setPos(g.last); window.getSelection()?.removeAllRanges(); }
  };
  useEffect(() => { document.body.classList.toggle("rafi-moving", moving); return () => document.body.classList.remove("rafi-moving"); }, [moving]);      // no text gets selected on the page while the window moves
  const dock = () => { grip.current = null; setMoving(false); setPos(null); };

  return (
    <>
      <button className={`rafi-fab ${rafiOpen ? "hide" : ""}`} onClick={() => setRafiOpen(true)} aria-label="Rafik"><RafikMark size={34} /><span>Rafik</span></button>
      <aside ref={panel} className={`rafi ${rafiOpen ? "open" : ""}${floating ? " floating" : ""}${moving ? " moving" : ""}`} style={floating && pos ? { left: pos.x, top: pos.y } : undefined} aria-hidden={!rafiOpen} aria-label="Rafik">
        <header className={wide ? "movable" : ""} title={wide ? t("rafi_move") : undefined} onPointerDown={grab} onPointerMove={drag} onPointerUp={drop} onPointerCancel={drop} onMouseDown={(e) => { if (wide && !(e.target as HTMLElement).closest("button")) e.preventDefault(); }} onDragStart={(e) => e.preventDefault()} onDoubleClick={(e) => { if (floating && !(e.target as HTMLElement).closest("button")) dock(); }}>
          <span className="rafi-avatar"><RafikMark size={38} mood={busy ? "thinking" : reading !== null ? "speaking" : dictating ? "listening" : "idle"} /></span>
          <div><b>Rafik</b><small>{t("rafi_sub")} · {pageTitle(page === "system" ? "" : page) || t("admin")}</small></div>
          {floating && <button className="icon-btn" onClick={dock} title={t("rafi_dock")} aria-label={t("rafi_dock")}><PanelRight size={17} /></button>}
          <button className="icon-btn" onClick={fresh} title={t("rafi_new")} aria-label={t("rafi_new")}><MessageSquarePlus size={17} /></button>
          <button className="icon-btn" onClick={() => setRafiOpen(false)} aria-label="close"><X size={18} /></button>
        </header>
        {talk && (
          <div className={`voice-stage ${muted && vstate === "listening" ? "muted" : vstate}${over ? " over" : ""}`}>
            <button ref={orb} className="orb" onClick={interrupt} aria-label={vstate === "listening" ? t(muted ? "voice_unmute" : "voice_mute") : t("voice_interrupt")}>
              <span className="orb-ring" /><span className="orb-ring r2" /><span className="orb-core"><RafikMark size={116} full mood={muted && vstate === "listening" ? "idle" : vstate} /></span>
            </button>
            <b className="voice-state" aria-live="polite">{muted && vstate === "listening" ? t("voice_muted") : t(`voice_${vstate}`)}</b>
            {spoken && <span className="voice-lang" title={t("voice_detected_tip")}><Languages size={12} /> {spoken === "fr" ? "Français" : "English"} · {t("voice_detected")}</span>}
            <p className="voice-heard">{over && hearing ? t(hearing === "writing" ? "voice_writing" : "voice_hearing") : vstate === "thinking" && activity ? activity
              : vstate === "listening" && hearing === "speech" ? t("voice_hearing") : vstate === "listening" && hearing === "writing" ? t("voice_writing")
              : vstate === "listening" && hearing === "missed" ? t("voice_missed") : heard || (vstate === "listening" && !muted ? t("voice_speak_now") : "")}</p>
            {saying && <p className="voice-saying">{saying}</p>}
            {vnote && <p className="voice-note"><TriangleAlert size={12} /> {t(vnote)}</p>}
            {micNote && <p className={`voice-note mic-note ${!micUsed?.real ? "bad" : ""}`}><TriangleAlert size={12} /> {micNote}</p>}
            <div className="voice-controls">
              <button className="round-btn" onClick={toggleMute} title={t(muted ? "voice_unmute" : "voice_mute")} aria-label={t(muted ? "voice_unmute" : "voice_mute")}>{muted ? <MicOff size={17} /> : <Mic size={17} />}</button>
              <button className="btn voice-end" onClick={() => endTalk()}><PhoneOff size={15} /> {t("voice_end")}</button>
            </div>
            <p className="voice-tip">{vstate === "listening" ? t("voice_tip_listen") : t(bargeIn && localEars ? "voice_tip_speak_over" : "voice_tip_interrupt")}</p>
            <details className="voice-settings">
              <summary>{t("voice_settings")}</summary>
              {neuralReady && <label className="check"><input type="checkbox" checked={neuralOn} onChange={(e) => { localStorage.setItem("pp_neural", e.target.checked ? "1" : "0"); setNeuralOn(e.target.checked); setVnote(null); }} /> {t("voice_neural")}</label>}
              {neuralReady && neuralOn ? (
                <label>{t("voice_voice")}
                  <select value={neuralVoice || engines!.tts.default} onChange={(e) => { localStorage.setItem("pp_nvoice", e.target.value); setNeuralVoice(e.target.value); }}>
                    {engines!.tts.voices.map((v) => <option key={v.id} value={v.id}>{v.label} · {v.about[lang]}</option>)}
                  </select></label>
              ) : voices.length > 0 && (
                <label>{t("voice_voice")}
                  <select value={voiceName} onChange={(e) => { localStorage.setItem(`pp_voice_${lang}`, e.target.value); setVoiceName(e.target.value); }}>
                    {voices.map((v) => <option key={v.name} value={v.name}>{v.name}</option>)}
                  </select></label>
              )}
              {mics.length > 0 && (
                <label>{t("voice_mic")}
                  <select value={mics.some((m) => m.id === micId) ? micId : ""} onChange={(e) => changeMic(e.target.value)}>
                    <option value="">{t("voice_mic_auto")}</option>
                    {mics.map((m) => <option key={m.id} value={m.id}>{m.label}{m.real ? "" : ` · ${t("voice_mic_not")}`}</option>)}
                  </select></label>
              )}
              <label>{t("voice_speed")} <input type="range" min="0.75" max="1.4" step="0.05" value={rate} onChange={(e) => { localStorage.setItem("pp_rate", e.target.value); setRate(Number(e.target.value)); }} /><em>× {rate.toFixed(2)}</em></label>
              <div className="voice-tests"><span>{t("voice_try")}</span>
                {TESTS.map(([key, tone]) => <button key={key} onClick={() => trySample(key, tone)} disabled={busy}>{t(`voice_try_${key}`)}</button>)}
              </div>
              <label className="check"><input type="checkbox" checked={bargeIn} onChange={(e) => { localStorage.setItem("pp_bargein", e.target.checked ? "1" : "0"); setBargeIn(e.target.checked); }} /> {t("voice_bargein")}</label>
            </details>
            <small>{t(localEars ? (neuralOn && neuralReady ? "voice_privacy_local_neural" : "voice_privacy_local") : neuralOn && neuralReady ? "voice_privacy_neural" : "voice_privacy")}</small>
          </div>
        )}
        <div className="rafi-body">
          {!configured && (
            <div className="rafi-setup"><TriangleAlert size={18} /><div><b>{t("rafi_setup_title")}</b><p>{t("rafi_setup_text")}</p></div></div>
          )}
          {turns.length === 0 && (
            <div className="rafi-hello">
              <p>{t("rafi_hello")}</p>
              {suggestions.map((s) => <button key={s[0]} className="suggest" onClick={() => send(s[lang === "fr" ? 1 : 0])} disabled={!configured}>{s[lang === "fr" ? 1 : 0]}</button>)}
            </div>
          )}
          {turns.map((m, i) => m.role === "user" ? (
            <div key={i} className="msg user">{m.text}</div>
          ) : (
            <div key={i} className="msg bot">
              {(m.tools?.length ?? 0) > 0 && (
                <div className="steps">{m.tools!.map((x, j) => <span key={j} className={x.ok ? "" : "bad"}>{x.ok ? <Check size={11} /> : <TriangleAlert size={11} />}{tx(x.label)}</span>)}</div>
              )}
              {m.text && <Answer text={m.text} />}
              {(m.actions?.length ?? 0) > 0 && <div className="acts">{m.actions!.map((a, j) => <button key={j} onClick={() => act(a)}><MousePointerClick size={12} />{actionText(a)}</button>)}</div>}
              {m.error && m.error !== "setup" && <p className="warn"><TriangleAlert size={13} /> {tx(m.error)}</p>}
              {canSpeak && !m.live && m.text && !talk && (
                <button className={`read ${reading === i ? "on" : ""}`} onClick={() => readAloud(i, m.text)} title={t(reading === i ? "voice_stop_reading" : "voice_read")} aria-label={t(reading === i ? "voice_stop_reading" : "voice_read")}>
                  {reading === i ? <Square size={11} /> : <Volume2 size={13} />}{reading === i && <span className="eq" aria-hidden="true"><i /><i /><i /></span>}
                </button>)}
              {m.live && activity && <p className="activity"><span className="dots" aria-hidden="true"><i /><i /><i /></span> {activity}</p>}
            </div>
          ))}
          <div ref={end} />
        </div>
        <footer>
          {dictating && !talk && micNote && <p className={`voice-note mic-note ${!micUsed?.real ? "bad" : ""}`}><TriangleAlert size={12} /> {micNote}</p>}
          {verror && <p className="warn voice-error"><TriangleAlert size={13} /> <span>{t(`voice_err_${verror}`)}{verror === "denied" && <code className="voice-url">{window.location.origin}</code>}</span><button onClick={() => setVerror(null)} aria-label="close"><X size={13} /></button></p>}
          <div className={`rafi-input ${dictating ? "dictating" : ""}`}>
            <textarea ref={box} rows={1} value={input} placeholder={dictating ? t(hearing === "writing" ? "voice_writing" : hearing === "speech" ? "voice_hearing" : "voice_dictating") : t("rafi_placeholder")} maxLength={4000} disabled={!configured}
              onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} />
            <button className={`mic ${dictating ? "on" : ""}`} onClick={toggleDictation} disabled={!canListen || !configured || talk}
              title={!canListen ? t("voice_err_unsupported") : t(dictating ? "voice_dictate_stop" : "voice_dictate")} aria-label={t(dictating ? "voice_dictate_stop" : "voice_dictate")} aria-pressed={dictating}><Mic size={16} /></button>
            <button className="mic talk" onClick={startTalk} disabled={!canListen || !canSpeak || !configured || busy}
              title={!canListen ? t("voice_err_unsupported") : t("voice_talk")} aria-label={t("voice_talk")}><AudioLines size={16} /></button>
            {busy ? <button className="send" onClick={() => abort.current?.abort()} aria-label={t("rafi_stop")}><Square size={15} /></button>
              : <button className="send" onClick={() => send(input)} disabled={!input.trim() || !configured} aria-label={t("rafi_send")}><ArrowUp size={17} /></button>}
          </div>
          <small>{t("rafi_disclaimer")}</small>
        </footer>
      </aside>
    </>
  );
}
