import { BarChart3, BrainCircuit, DatabaseZap, Languages, LockKeyhole, ShieldCheck, Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, type Lang } from "../api";
import { ui } from "../i18n";
import { Logo } from "./Shell";

const PILLS: [any, string, string, string][] = [
  [DatabaseZap, "#0e9f8e", "Live SQL Server", "SQL Server en direct"], [BarChart3, "#3b6fd9", "Business Intelligence", "Business Intelligence"], [BrainCircuit, "#7c5ce0", "Machine learning", "Machine learning"],
  [Sparkles, "#e05c97", "Rafik assistant", "Assistant Rafik"], [Languages, "#f2a93b", "English · Français", "English · Français"], [ShieldCheck, "#1f9d6b", "Stays on this PC", "Reste sur ce PC"],
];

export default function Login({ setup, minLength, onDone }: { setup: boolean; minLength: number; onDone: () => void }) {
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem("pp_lang") === "fr" ? "fr" : "en"));
  const [pw, setPw] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const t = (k: string) => ui(lang, k);
  const pick = (l: Lang) => { localStorage.setItem("pp_lang", l); setLang(l); };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (setup && pw.length < minLength) return setError(t("pw_short"));
    if (setup && pw !== again) return setError(t("pw_diff"));
    setBusy(true); setError("");
    try {
      await api(setup ? "/auth/setup" : "/auth/login", { password: pw });
      onDone();
    } catch (err: any) {
      setError(err.status === 429 ? t("pw_wait") : setup ? err.message : t("pw_wrong"));
    } finally { setBusy(false); }
  };
  return (
    <div className="login">
      <div className="login-stage">
      {PILLS.map(([Icon, color, en, fr], i) => <span key={en} className={`pill p${i + 1}`} style={{ ["--i" as any]: i, ["--pc" as any]: color }} aria-hidden="true"><span><Icon size={15} /></span>{lang === "fr" ? fr : en}</span>)}
      <form className="login-card" onSubmit={submit}>
        <div className="brand dark"><Logo size={44} /><div><b>PharmaPulse</b><small>{t("brand_tag")}</small></div></div>
        <h1>{setup ? t("setup_title") : t("login_title")}</h1>
        <p>{setup ? t("setup_text") : t("login_text")}</p>
        <label>{t("password")}<input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoFocus autoComplete={setup ? "new-password" : "current-password"} /></label>
        {setup && <label>{t("password_again")}<input type="password" value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" /></label>}
        {error && <p className="warn" role="alert">{error}</p>}
        <button className="btn primary" disabled={busy || !pw}><LockKeyhole size={16} /> {t("enter")}</button>
        <div className="lang light"><button type="button" className={lang === "en" ? "on" : ""} onClick={() => pick("en")}>EN</button><button type="button" className={lang === "fr" ? "on" : ""} onClick={() => pick("fr")}>FR</button></div>
      </form>
      </div>
    </div>
  );
}
