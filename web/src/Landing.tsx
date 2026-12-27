import { FormEvent, useEffect, useState } from "react";
import { call, Meta } from "./api";
import { Shot } from "./Hero";
import ProfileFields, { Fields } from "./ProfileFields";

const OPENERS = ["Fish Fry", "Paneer Biryani", "Medu Vada"];

export default function Landing({ meta, problem, onDone }: { meta: Meta | null; problem: string; onDone: (token: string) => void }) {
  const [mode, setMode] = useState<"signup" | "login">("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [fields, setFields] = useState<Fields>({ diet: "veg", allergens: [], budget: 500, city: "Bengaluru", address: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const id = setInterval(() => setN(k => (k + 1) % OPENERS.length), 9000);
    return () => clearInterval(id);
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const body = mode === "signup" ? { email, password, name, ...fields } : { email, password };
      onDone((await call<{ token: string }>(`/auth/${mode}`, "POST", body)).token);
    } catch (x) { setError((x as Error).message); setBusy(false); }
  };

  return (
    <div className="landing">
      <section className="pitch">
        <Shot key={n} name={OPENERS[n]} active />
        <span className="logo">Twiggy <b>Genie</b></span>
        <div className="pitch-copy">
          <h1>Say what you crave.</h1>
          <p className="lead">Genie finds a dish that fits your diet, allergies, budget and time. It orders only after you approve the bill.</p>
          {meta && <p className="facts">{meta.dishes.toLocaleString("en-IN")} dishes from {meta.restaurants} restaurants in {meta.cities.slice(0, -1).join(", ")} and {meta.cities.at(-1)}.</p>}
        </div>
      </section>
      <form className="card auth" onSubmit={submit}>
        <div className="tabs" role="tablist">
          <button type="button" role="tab" aria-selected={mode === "signup"} onClick={() => setMode("signup")}>Create account</button>
          <button type="button" role="tab" aria-selected={mode === "login"} onClick={() => setMode("login")}>Log in</button>
        </div>
        {mode === "signup" && <label>Name<input value={name} maxLength={80} autoComplete="name" onChange={e => setName(e.target.value)} /></label>}
        <label>Email<input type="email" required value={email} autoComplete="email" onChange={e => setEmail(e.target.value)} /></label>
        <label>Password<input type="password" required minLength={mode === "signup" ? 8 : 1} value={password}
          autoComplete={mode === "signup" ? "new-password" : "current-password"} onChange={e => setPassword(e.target.value)} />
          {mode === "signup" && <small>At least 8 characters</small>}</label>
        {mode === "signup" && <ProfileFields meta={meta} value={fields} onChange={setFields} />}
        {(error || problem) && <p className="error" role="alert">{error || problem}</p>}
        <button className="btn primary" disabled={busy}>{mode === "signup" ? "Create account" : "Log in"}</button>
      </form>
    </div>
  );
}
