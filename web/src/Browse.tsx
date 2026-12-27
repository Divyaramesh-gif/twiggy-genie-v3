import { useEffect, useRef, useState } from "react";
import { call, Cart, inr, Menu, Meta, Place, SearchResult } from "./api";
import { Spice, VegMark } from "./DishArt";
import DishPhoto from "./DishPhoto";
import { photoOf } from "./photos";

const FACE: Record<string, string> = {
  Biryani: "Paneer Biryani", "South Indian": "Masala Dosa", "North Indian": "Butter Chicken", Chinese: "Veg Hakka Noodles",
  "Street Food": "Pav Bhaji", Healthy: "Millet Khichdi", Seafood: "Fish Fry", Desserts: "Chocolate Brownie",
};
type AddFn = (dishId: string, qty: number) => void;

/** Cuisine picker and open restaurants. Everything listed has already passed the user's diet and allergy checks. */
export default function Browse({ meta, city, cart, profileKey, onAdd }: { meta: Meta; city: string; cart: Cart; profileKey: string; onAdd: AddFn }) {
  const [cuisine, setCuisine] = useState("");
  const [sort, setSort] = useState("rating");
  const [data, setData] = useState<SearchResult | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const url = (offset: number) => `/restaurants?limit=12&offset=${offset}&sort_by=${sort}${cuisine ? `&cuisine=${encodeURIComponent(cuisine)}` : ""}`;
  useEffect(() => {
    let live = true;
    setError("");
    call<SearchResult>(url(0)).then(d => live && setData(d)).catch(e => live && setError(e.message));
    return () => { live = false; };
  }, [cuisine, sort, profileKey]);
  const more = () => call<SearchResult>(url(data!.next_offset!)).then(d => setData({ ...d, restaurants: [...data!.restaurants, ...d.restaurants] })).catch(e => setError(e.message));
  const none = data && (data.total === 0 || (cuisine && !data.exact_match));

  return (
    <section className="browse">
      <div className="cuisines" role="group" aria-label="Filter by cuisine">
        {meta.cuisines.map(c => (
          <button key={c} aria-pressed={cuisine === c} onClick={() => setCuisine(cuisine === c ? "" : c)}><DishPhoto name={FACE[c] ?? c} size={84} /><span>{c}</span></button>))}
      </div>
      <header className="browse-head">
        <h2>{cuisine ? `${cuisine} in ${city}` : `Open now in ${city}`}</h2>
        <label>Sort by<select value={sort} onChange={e => setSort(e.target.value)}><option value="rating">Rating</option><option value="eta">Fastest</option><option value="price">Lowest price</option></select></label>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      {none ? <p className="quiet">No open {cuisine} restaurant in {city} has a dish that fits your food profile. Pick another cuisine.</p> : (
        <div className="places">
          {data?.restaurants.map(r => (
            <button key={r.restaurant_id} className="place" onClick={() => setOpen(r.restaurant_id)}>
              <DishPhoto wide size={420} name={(r.matching_dishes.find(d => photoOf(d.name)) ?? r.matching_dishes[0]).name} />
              <span className="place-name">{r.name}<b className="rate">{r.rating.toFixed(1)}</b></span>
              <span className="quiet">{r.cuisine}, {Math.min(...r.matching_dishes.map(d => d.eta_minutes))} min, from {inr(Math.min(...r.matching_dishes.map(d => d.price)))}</span>
            </button>))}
        </div>)}
      {data?.next_offset && !none && <button className="btn" onClick={more}>Show more restaurants</button>}
      {open && <MenuSheet id={open} cart={cart} onAdd={onAdd} onClose={() => setOpen(null)} />}
    </section>
  );
}

export function Stepper({ name, qty, onQty }: { name: string; qty: number; onQty: (q: number) => void }) {
  return qty === 0 ? <button className="btn add" onClick={() => onQty(1)} aria-label={`Add ${name}`}>Add</button> : (
    <span className="stepper"><button aria-label={`One less ${name}`} onClick={() => onQty(qty - 1)}>−</button><b aria-live="polite">{qty}</b><button aria-label={`One more ${name}`} onClick={() => onQty(qty + 1)}>+</button></span>);
}

function MenuSheet({ id, cart, onAdd, onClose }: { id: string; cart: Cart; onAdd: AddFn; onClose: () => void }) {
  const [menu, setMenu] = useState<Menu | null>(null);
  const [error, setError] = useState("");
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); call<Menu>(`/restaurants/${id}/menu`).then(setMenu).catch(e => setError(e.message)); }, [id]);
  const r: Place | undefined = menu?.restaurant;
  const other = cart.items.length > 0 && cart.restaurant?.restaurant_id !== id;
  return (
    <dialog ref={ref} className="sheet" onClose={onClose} onClick={e => e.target === ref.current && ref.current?.close()}>
      <header><div><h2>{r?.name ?? "Menu"}</h2>{r && <p className="quiet">{r.cuisine}, rated {r.rating.toFixed(1)}, {r.travel_minutes} min away</p>}</div><button className="btn" onClick={() => ref.current?.close()}>Close</button></header>
      {error && <p className="error" role="alert">{error}</p>}
      {menu && menu.hidden_as_unsafe > 0 && <p className="safe-note">{menu.hidden_as_unsafe} dishes are hidden because they don't fit your diet or allergies.</p>}
      {other && <p className="safe-note warn">Your cart is from {cart.restaurant!.name}. Adding a dish here empties it.</p>}
      <ul className="menu">{menu?.dishes.map(d => (
        <li key={d.dish_id}><DishPhoto name={d.name} size={76} />
          <div><strong><VegMark kind={d.diet_class} />{d.name}</strong><span className="meta"><Spice level={d.spice_level} /><span>{d.eta_minutes} min</span></span></div>
          <span className="price">{inr(d.price)}</span>
          <Stepper name={d.name} qty={cart.items.find(i => i.dish_id === d.dish_id)?.quantity ?? 0} onQty={q => onAdd(d.dish_id, q)} /></li>))}</ul>
      {!other && cart.items.length > 0 && <footer><span>{inr(cart.total)} in your cart</span><button className="btn primary" onClick={() => ref.current?.close()}>Done</button></footer>}
    </dialog>
  );
}
