import { FormEvent, ReactNode, useEffect, useRef, useState } from "react";
import { call, getToken, Meta, Order, Profile } from "./api";
import ProfileFields, { Fields } from "./ProfileFields";
import Tracker from "./Tracker";

function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} onClose={onClose} onClick={e => e.target === ref.current && ref.current?.close()}>
      <header><h2>{title}</h2><button className="btn small" onClick={() => ref.current?.close()}>Close</button></header>
      {children}
    </dialog>);
}

export function ProfileDialog({ meta, profile, onClose, onSaved }: { meta: Meta; profile: Profile; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState<Fields>({ diet: profile.diet, allergens: profile.allergens, budget: profile.budget, city: profile.city, address: profile.address });
  const [error, setError] = useState("");
  const save = async (e: FormEvent) => {
    e.preventDefault();
    try { await call("/profile", "PUT", f); onSaved(); } catch (x) { setError((x as Error).message); }
  };
  return (
    <Dialog title="Food profile" onClose={onClose}>
      <form onSubmit={save}>
        <p className="quiet">These rules are checked on every dish, on every order, whatever anyone types in the chat.</p>
        <ProfileFields meta={meta} value={f} onChange={setF} />
        {error && <p className="error" role="alert">{error}</p>}
        <button className="btn primary">Save profile</button>
      </form>
    </Dialog>);
}

export function OrdersDialog({ onClose }: { onClose: () => void }) {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { call<{ recent_orders: Order[] }>("/orders").then(r => setOrders(r.recent_orders)).catch(e => setError(e.message)); }, []);
  return (
    <Dialog title="Your orders" onClose={onClose}>
      {error && <p className="error" role="alert">{error}</p>}
      {orders?.length === 0 && <p className="quiet">No orders yet. Ask Genie for something, then approve the bill.</p>}
      {orders?.map(o => <Tracker key={o.order_id} initial={o} />)}
    </Dialog>);
}

export function ConnectDialog({ url, onClose }: { url: string; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const config = (t: string) => JSON.stringify({ mcpServers: { twiggy: { command: "npx", args: ["-y", "mcp-remote", url, "--header", "Authorization:${TWIGGY_AUTH}"], env: { TWIGGY_AUTH: `Bearer ${t}` } } } }, null, 2);
  const copy = async () => { await navigator.clipboard.writeText(config(getToken()!)); setCopied(true); };
  return (
    <Dialog title="Use Twiggy in Claude" onClose={onClose}>
      <p>Paste this into Claude Desktop's config file (Settings, Developer, Edit config), then restart Claude. Your diet, allergies and cart come with you.</p>
      <pre>{config("your-token")}</pre>
      <button className="btn primary" onClick={copy}>{copied ? "Copied" : "Copy config with my token"}</button>
      <p className="quiet">The token lets anyone order as you until it expires. Don't share it.</p>
    </Dialog>);
}
