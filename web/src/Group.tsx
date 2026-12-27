import { useCallback, useEffect, useState } from "react";
import { call, Cart, Group, GroupPick, GroupView, inr, words } from "./api";
import { Spice, VegMark } from "./DishArt";
import DishPhoto from "./DishPhoto";

const Picks = ({ list }: { list: GroupPick[] }) => (
  <ul className="picks">{list.map((p, i) => <li key={i}><b>{p.guest}</b> added {p.quantity} × {p.dish}</li>)}</ul>);

/** In the host's cart: make a link, see who added what, end the group order. */
export function GroupPanel({ onCart }: { onCart: (c: Cart) => void }) {
  const [g, setG] = useState<Group | null>(null);
  const [note, setNote] = useState("");
  useEffect(() => { call<Group>("/group").then(setG).catch(() => {}); }, []);
  useEffect(() => {
    if (!g?.code) return;
    const id = setInterval(async () => {
      try {
        const next = await call<Group>("/group");
        setG(old => { if (JSON.stringify(old?.picks) !== JSON.stringify(next.picks)) call<Cart>("/cart").then(onCart); return next; });
      } catch { /* the next tick tries again */ }
    }, 4000);
    return () => clearInterval(id);
  }, [g?.code, onCart]);
  const link = g?.code ? `${location.origin}/g/${g.code}` : "";
  const change = async (method: string) => { try { setG(await call<Group>("/group", method)); setNote(""); } catch (e) { setNote((e as Error).message); } };
  const copy = async () => {
    try { await navigator.clipboard.writeText(link); setNote("Link copied. Send it to your friends."); } catch { setNote("Select the link and copy it."); }
  };
  if (!g) return null;
  return (
    <section className="group">
      {!g.code ? <button className="btn wide" onClick={() => change("POST")}>Order with friends</button> : <>
        <label>Friends can add dishes with this link<input readOnly value={link} onFocus={e => e.target.select()} /></label>
        <div className="actions"><button className="btn small" onClick={copy}>Copy link</button><button className="btn small" onClick={() => change("DELETE")}>Stop sharing</button></div>
        {g.picks.length ? <Picks list={g.picks} /> : <p className="quiet">Nobody has added anything yet. Only you can place the order.</p>}
      </>}
      {note && <p className="quiet" role="status">{note}</p>}
    </section>);
}

const DIETS = [["nonveg", "Anything"], ["eggetarian", "Eggetarian"], ["veg", "Vegetarian"], ["jain", "Jain"]];
const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "egg", "soy", "fish", "shellfish"];

/** What a friend sees. No account: a name, their own food rules, and the menu. */
export function GroupPage({ code }: { code: string }) {
  const [v, setV] = useState<GroupView | null>(null);
  const [name, setName] = useState("");
  const [diet, setDiet] = useState("nonveg");
  const [avoid, setAvoid] = useState<string[]>([]);
  const [msg, setMsg] = useState("");
  const [bad, setBad] = useState("");
  const load = useCallback(() => {
    const q = new URLSearchParams([["diet", diet], ...avoid.map(a => ["allergens", a])]);
    return call<GroupView>(`/group/${code}?${q}`).then(x => { setV(x); setBad(""); }).catch(e => setBad(e.message));
  }, [code, diet, avoid]);
  useEffect(() => { load(); const id = setInterval(load, 8000); return () => clearInterval(id); }, [load]);
  const add = async (dish_id: string, dish: string) => {
    if (!name.trim()) { setMsg("Enter your name first, so your friend knows who added it."); document.getElementById("guest-name")?.focus(); return; }
    try { setV(await call<GroupView>(`/group/${code}`, "POST", { guest: name.trim(), dish_id, quantity: 1, diet, allergens: avoid })); setMsg(`Added ${dish}.`); }
    catch (e) { setMsg((e as Error).message); }
  };
  return (
    <main className="guest">
      <span className="logo">Twiggy <b>Genie</b></span>
      {bad && !v ? <p className="error" role="alert">{bad}</p> : v && <>
        <div><h1>{v.host} is ordering from {v.restaurant}</h1><p className="quiet">Add what you'd like. {v.host} checks the bill and places the order.</p></div>
        <form onSubmit={e => e.preventDefault()}>
          <label>Your name<input id="guest-name" value={name} maxLength={30} autoComplete="given-name" onChange={e => setName(e.target.value)} /></label>
          <fieldset><legend>I eat</legend><div className="choices">{DIETS.map(([k, l]) => <label key={k} className="choice"><input type="radio" name="d" checked={diet === k} onChange={() => setDiet(k)} /><span>{l}</span></label>)}</div></fieldset>
          <fieldset><legend>Never give me</legend><div className="choices">{ALLERGENS.map(a => <label key={a} className="choice avoid"><input type="checkbox" checked={avoid.includes(a)} onChange={e => setAvoid(e.target.checked ? [...avoid, a] : avoid.filter(x => x !== a))} /><span>{words(a)}</span></label>)}</div></fieldset>
        </form>
        {(msg || bad) && <p className="safe-note" role="status">{bad || msg}</p>}
        {v.picks.length > 0 && <Picks list={v.picks} />}
        <ul className="menu">{v.dishes.map(d => (
          <li key={d.dish_id}><DishPhoto name={d.name} size={76} />
            <div><strong><VegMark kind={d.diet_class} />{d.name}</strong><span className="meta"><Spice level={d.spice_level} /></span></div>
            <span className="price">{inr(d.price)}</span><button className="btn add" aria-label={`Add ${d.name}`} onClick={() => add(d.dish_id, d.name)}>Add</button></li>))}</ul>
        {v.dishes.length === 0 && <p className="quiet">No dish here fits those food rules.</p>}
      </>}
    </main>);
}
