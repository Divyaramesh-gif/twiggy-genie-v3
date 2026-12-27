import { useCallback, useEffect, useState } from "react";
import { ApiError, call, Cart, getToken, Meta, Order, Profile, setToken } from "./api";
import Browse from "./Browse";
import Chat from "./Chat";
import { ConnectDialog, OrdersDialog, ProfileDialog } from "./Dialogs";
import { GroupPage } from "./Group";
import Hero from "./Hero";
import Landing from "./Landing";
import { CREDITS } from "./photos";
import Ticket from "./Ticket";
import Tracker from "./Tracker";

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [cartError, setCartError] = useState("");
  const [open, setOpen] = useState<"profile" | "orders" | "connect" | null>(null);
  const [past, setPast] = useState(false);
  const [cartOpen, setCartOpen] = useState(false);
  const [view, setView] = useState<"home" | "genie">("home");
  const [latest, setLatest] = useState<Order | null>(null);
  const [problem, setProblem] = useState("");
  const [signedIn, setSignedIn] = useState(!!getToken());

  const logout = useCallback(() => { setToken(null); sessionStorage.removeItem("twiggy.chat"); setSignedIn(false); setProfile(null); setCart(null); setLatest(null); }, []);
  const load = useCallback(async () => {
    try {
      const [p, c] = await Promise.all([call<Profile>("/profile"), call<Cart>("/cart")]);
      setProfile(p); setCart(c); setProblem("");
    } catch (e) { if (e instanceof ApiError && e.status === 401) logout(); else setProblem((e as Error).message); }
  }, [logout]);
  useEffect(() => { call<Meta>("/meta").then(setMeta).catch(e => setProblem(e.message)); }, []);
  useEffect(() => { if (signedIn) load(); }, [signedIn, load]);

  const shared = location.pathname.match(/^\/g\/([\w-]+)$/);
  if (shared) return <GroupPage code={shared[1]} />;
  if (!signedIn) return <Landing meta={meta} problem={problem} onDone={t => { setToken(t); setSignedIn(true); }} />;
  if (!profile || !cart || !meta)
    return <div className="loading">{problem ? <>{problem} <button className="btn" onClick={load}>Try again</button></> : "Finding kitchens near you…"}</div>;

  const setQty = async (dish_id: string, quantity: number) => {
    try { setCart(await call<Cart>("/cart/items", "POST", { dish_id, quantity, mode: "set", start_new_cart: quantity > 0 })); setCartError(""); }
    catch (e) { setCartError((e as Error).message); }
  };
  const placed = async (o: Order) => { setLatest(o); setCart(await call<Cart>("/cart")); };
  const count = cart.items.reduce((n, i) => n + i.quantity, 0);

  const key = `${profile.diet}|${profile.allergens}|${profile.city}`;
  const cartNow = view === "genie" || cartOpen;

  return (
    <div className={"shell " + view}>
      <header className="bar">
        <button className="logo" onClick={() => setView("home")}>Twiggy <b>Genie</b></button>
        <nav aria-label="Main">
          <button aria-current={view === "home" ? "page" : undefined} onClick={() => setView("home")}>Menu</button>
          <button aria-current={view === "genie" ? "page" : undefined} onClick={() => setView("genie")}>Ask Genie</button>
          <button onClick={() => setOpen("orders")}>Orders</button>
          <button onClick={() => setOpen("profile")}>Food profile</button>
          <button onClick={() => setOpen("connect")}>Use in Claude</button>
          <button onClick={logout}>Log out</button>
        </nav>
        <button className="bag" aria-expanded={cartNow} aria-label={`Cart, ${count} items`} onClick={() => setCartOpen(v => !v)}>
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.7"><path d="M5 8h14l-1 12H6L5 8zM9 8a3 3 0 0 1 6 0" /></svg>{count > 0 && <b>{count}</b>}
        </button>
      </header>
      <main>
        {view === "home" && (
          <div className={"stage" + (past ? " past" : "")} onScroll={e => {
            const s = e.currentTarget, after = s.querySelector<HTMLElement>(".after")!;
            setPast(s.scrollTop > after.offsetTop - s.clientHeight / 2);
          }}>
            <Hero cart={cart} onAdd={setQty} profileKey={key} />
            <div className="after"><Browse meta={meta} city={profile.city} cart={cart} onAdd={setQty} profileKey={key} />
              <p className="credits">Dish photos are for reference and come from Unsplash photographers: {CREDITS.join(", ")}.</p></div>
          </div>)}
        <Chat profile={profile} home={view === "home"} onCart={setCart} onOpen={() => setView("genie")} />
        <aside className={"side" + (cartOpen ? " show" : "")} aria-label="Your cart">
          <button className="btn close-cart" onClick={() => setCartOpen(false)}>Close</button>
          {latest && <Tracker key={latest.order_id} initial={latest} />}
          <Ticket cart={cart} profile={profile} error={cartError} onQty={setQty} onPlaced={placed} onCart={setCart} />
        </aside>
        {cartOpen && <button className="scrim" aria-label="Close cart" onClick={() => setCartOpen(false)} />}
      </main>
      {open === "profile" && <ProfileDialog meta={meta} profile={profile} onClose={() => setOpen(null)} onSaved={() => { setOpen(null); load(); }} />}
      {open === "orders" && <OrdersDialog onClose={() => setOpen(null)} />}
      {open === "connect" && <ConnectDialog url={meta.mcp_url} onClose={() => setOpen(null)} />}
    </div>
  );
}
