import { FormEvent, ReactNode, useEffect, useRef, useState } from "react";
import { call, Cart, ChatEvent, events, inr, Order, Preview, Profile, Result, words } from "./api";
import DishPhoto from "./DishPhoto";
import Tracker from "./Tracker";
import { canListen, canSpeak, hush, listen, speak } from "./voice";

type Tool = { id: string; name: string; args: Record<string, unknown>; ok?: boolean; summary?: string };
type Part =
  | { kind: "text"; text: string } | { kind: "tools"; tools: Tool[] } | { kind: "results"; exact: boolean; list: Result[] }
  | { kind: "preview"; preview: Preview } | { kind: "second"; total: number; reason: string }
  | { kind: "order"; order: Order } | { kind: "error"; text: string };
type Msg = { role: "user" | "genie"; parts: Part[]; stats?: string };
type Suggest = { when: string; weather: string | null; usual: string | null; ideas: string[] };

const TOOL: Record<string, string> = {
  search_restaurants: "Searched restaurants", get_menu: "Read the menu", add_to_cart: "Changed the cart", view_cart: "Checked the cart",
  preview_order: "Previewed the order", place_order: "Placed the order", track_order: "Looked up orders", cancel_order: "Cancelled an order",
};

function apply(parts: Part[], e: ChatEvent): Part[] {
  const last = parts[parts.length - 1];
  switch (e.type) {
    case "text": return last?.kind === "text" ? [...parts.slice(0, -1), { kind: "text", text: last.text + e.text }] : [...parts, { kind: "text", text: e.text }];
    case "tool_call": {
      const t = { id: e.id, name: e.name, args: e.args };
      return last?.kind === "tools" ? [...parts.slice(0, -1), { kind: "tools", tools: [...last.tools, t] }] : [...parts, { kind: "tools", tools: [t] }];
    }
    case "tool_result": return parts.map(p => p.kind === "tools" ? { ...p, tools: p.tools.map(t => t.id === e.id ? { ...t, ok: e.ok, summary: e.summary } : t) } : p);
    case "results": return e.restaurants.length ? [...parts.filter(p => p.kind !== "results"), { kind: "results", exact: e.exact, list: e.restaurants }] : parts;
    case "preview": return [...parts.filter(p => p.kind !== "preview" && p.kind !== "results"), { kind: "preview", preview: e.preview }];
    case "second_confirmation": return [...parts, { kind: "second", total: e.total, reason: e.reason }];
    case "order": return [...parts, { kind: "order", order: e.order }];
    case "error": return [...parts, { kind: "error", text: e.message }];
    default: return parts;
  }
}

/** Bold is the only markup Genie uses. Everything else is shown as plain text, never as HTML. */
const rich = (s: string): ReactNode[] => s.split(/\*\*(.+?)\*\*/g).map((x, i) => (i % 2 ? <b key={i}>{x}</b> : x));

/** `home` shows only the command bar, floating over the dishes. The first message opens the conversation. */
export default function Chat({ profile, home, onCart, onOpen }: { profile: Profile; home: boolean; onCart: (c: Cart) => void; onOpen: () => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [suggest, setSuggest] = useState<Suggest | null>(null);
  const [aloud, setAloud] = useState(false);
  const [hearing, setHearing] = useState(false);
  const [note, setNote] = useState("");
  const stop = useRef<(() => void) | null>(null);
  const conv = useRef<string | null>(sessionStorage.getItem("twiggy.chat"));
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { call<Suggest>("/suggestions").then(setSuggest).catch(() => {}); }, []);
  useEffect(() => {  // a page refresh keeps the conversation; its text comes back, the cards don't
    if (conv.current) call<{ messages: { role: string; text: string }[] }>(`/chat/${conv.current}`)
      .then(r => setMsgs(m => m.length ? m : r.messages.map(x => ({ role: x.role === "user" ? "user" : "genie", parts: [{ kind: "text", text: x.text }] }))))
      .catch(() => { conv.current = null; sessionStorage.removeItem("twiggy.chat"); });
  }, []);
  useEffect(() => { if (msgs.length) end.current?.scrollIntoView({ block: "end" }); }, [msgs]);

  const send = async (message: string) => {
    message = message.trim();
    if (!message || busy) return;
    onOpen();
    hush(); setBusy(true); setText(""); setNote("");
    setMsgs(m => [...m, { role: "user", parts: [{ kind: "text", text: message }] }, { role: "genie", parts: [] }]);
    const update = (f: (m: Msg) => Msg) => setMsgs(all => [...all.slice(0, -1), f(all[all.length - 1])]);
    let said = "";
    try {
      await events<ChatEvent>("/chat", { message, conversation_id: conv.current }, e => {
        if (e.type === "start") { conv.current = e.conversation_id; sessionStorage.setItem("twiggy.chat", e.conversation_id); }
        else if (e.type === "cart") onCart(e.cart);
        else if (e.type === "done") update(m => ({
          ...m, stats: `${e.tool_calls} tool call${e.tool_calls === 1 ? "" : "s"} in ${(e.latency_ms / 1000).toFixed(1)} s` }));
        else { if (e.type === "text") said += e.text; update(m => ({ ...m, parts: apply(m.parts, e) })); }
      });
    } catch (x) { update(m => ({ ...m, parts: [...m.parts, { kind: "error", text: (x as Error).message }] })); }
    setBusy(false);
    if (aloud && said) speak(said);
  };

  const mic = () => {
    if (hearing) { stop.current?.(); return; }
    hush(); setHearing(true); setNote("");
    let heard = "";
    stop.current = listen((t, final) => { setText(t); if (final) heard = t; },
      problem => { setHearing(false); if (problem) setNote(problem); else if (heard) send(heard); });
  };

  const lastIndex = msgs.length - 1;
  const fresh = msgs.length === 0;
  const composer = (
    <div className="composer">
      {note && <p className="error" role="alert">{note}</p>}
      <form onSubmit={(e: FormEvent) => { e.preventDefault(); send(text); }}>
        <input aria-label="Message to Genie" value={text} maxLength={1000} autoFocus onChange={e => setText(e.target.value)}
          placeholder={hearing ? "Listening…" : fresh ? "Something spicy under ₹300, no peanuts" : "Change something, or ask for more"} />
        {canListen && <button type="button" className={"btn mic" + (hearing ? " on" : "")} aria-pressed={hearing} onClick={mic} disabled={busy}>{hearing ? "Stop" : "Speak"}</button>}
        <button className="btn primary" disabled={busy || !text.trim()}>{fresh ? "Find food" : "Send"}</button>
      </form>
    </div>);
  const readAloud = canSpeak && <label className="aloud"><input type="checkbox" checked={aloud} onChange={e => { setAloud(e.target.checked); hush(); }} />Read replies aloud</label>;

  const ideas = <div className="ideas">{suggest?.weather && <span className="sky">{suggest.weather} <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">(Open-Meteo)</a></span>}{suggest?.ideas.map(i => <button key={i} onClick={() => send(i)}>{i}</button>)}</div>;
  if (home) return <div className="command">{ideas}{composer}</div>;

  return (
    <section className="chat">
      <div className="log" role="log" aria-live="polite">
        {fresh && <div className="hello"><h1>{profile.name ? `${profile.name.split(" ")[0]}, what` : "What"} are you craving?</h1><p>Say it in English or Hinglish. You approve the bill before anything is ordered.</p>{ideas}</div>}
        {msgs.map((m, i) => (
          <article key={i} className={"msg " + m.role}>
            {m.parts.length === 0 && busy && <p className="wait">Checking kitchens near you…</p>}
            {m.parts.map((p, j) => <PartView key={j} p={p} live={i === lastIndex && !busy} send={send} />)}
            {m.stats && <small className="stats">{m.stats}</small>}
          </article>))}
        <div ref={end} />
      </div>
      <div className="dock">{composer}{readAloud}</div>
    </section>
  );
}

function PartView({ p, live, send }: { p: Part; live: boolean; send: (t: string) => void }) {
  switch (p.kind) {
    case "text": return p.text.trim() ? <p className="bubble">{rich(p.text.trim())}</p> : null;
    case "error": return <p className="error" role="alert">{p.text}</p>;
    case "order": return <Tracker initial={p.order} />;
    case "tools": return (
      <ul className="trace">{p.tools.map(t => (
        <li key={t.id} className={t.ok === false ? "bad" : t.ok ? "ok" : "run"}>
          <details><summary>{t.ok === false ? `${TOOL[t.name] ?? t.name}: refused` : TOOL[t.name] ?? t.name}{t.summary && <span>{t.summary}</span>}</summary>
            <code>{t.name}({JSON.stringify(t.args)})</code></details>
        </li>))}</ul>);
    case "results": return (
      <div className="results">
        {!p.exact && <p className="quiet">No exact match. Closest dishes that are safe for you:</p>}
        {p.list.map(r => (
          <section key={r.restaurant_id}><h3>{r.name}</h3><p className="quiet">{r.cuisine}, rated {r.rating}</p>
            <ul>{r.dishes.map(d => (
              <li key={d.dish_id}><button disabled={!live} onClick={() => send(`${d.name} from ${r.name}`)}>
                <DishPhoto name={d.name} size={62} /><span>{d.name}<small>{d.eta_minutes} min, spice {d.spice_level} of 5</small></span><span className="price">{inr(d.price)}</span></button></li>))}</ul>
          </section>))}
      </div>);
    case "preview": return (
      <section className="approve">
        <h3>Ready to order from {p.preview.cart.restaurant?.name}</h3>
        <ul>{p.preview.cart.items.map(i => <li key={i.dish_id}><DishPhoto name={i.name} size={62} /><span>{i.quantity} × {i.name}</span><span className="price">{inr(i.line_total)}</span></li>)}</ul>
        <p className="total"><span>Total</span><span className="price">{inr(p.preview.total)}</span></p>
        <p className="quiet">About {p.preview.eta_minutes} min to {p.preview.deliver_to}</p>
        {p.preview.needs_second_confirmation && <p className="warn">You'll be asked twice, because {p.preview.second_confirmation_reasons.map(words).join(" and ")}.</p>}
        {live && <div className="actions"><button className="btn primary" onClick={() => send("Yes, place the order")}>Place order</button><button className="btn" onClick={() => send("No")}>Not now</button></div>}
      </section>);
    case "second": return (
      <section className="approve again">
        <h3>Confirm {inr(p.total)} once more</h3><p className="quiet">Because {p.reason}.</p>
        {live && <div className="actions"><button className="btn primary" onClick={() => send("Yes, confirm")}>Confirm {inr(p.total)}</button><button className="btn" onClick={() => send("No")}>Don't order</button></div>}
      </section>);
  }
}
