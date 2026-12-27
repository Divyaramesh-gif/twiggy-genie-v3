import { useEffect, useState } from "react";
import { call, Cart, inr, Order, Preview, Profile, words } from "./api";
import { Stepper } from "./Browse";
import DishPhoto from "./DishPhoto";
import { GroupPanel } from "./Group";

type Placed = { result: string; order: Order | null; confirmation_id: string | null; total: number; message: string };

/** The cart and its checkout: review first, then approve. Large or over-budget orders are approved twice. */
export default function Ticket({ cart, profile, error, onQty, onPlaced, onCart }: {
  cart: Cart; profile: Profile; error: string; onQty: (id: string, q: number) => void; onPlaced: (o: Order) => void; onCart: (c: Cart) => void;
}) {
  const [review, setReview] = useState<{ id: string; total: number; second: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const r = cart.restrictions_applied;
  const key = cart.items.map(i => i.dish_id + i.quantity).join();
  useEffect(() => { setReview(null); setProblem(""); }, [key]);

  const run = async (f: () => Promise<void>) => {
    setBusy(true); setProblem("");
    try { await f(); } catch (e) { setProblem((e as Error).message); setReview(null); }
    setBusy(false);
  };
  const start = () => run(async () => {
    const p = await call<Preview>("/orders/preview", "POST", {});
    setReview({ id: p.confirmation_id!, total: p.total, second: "" });
  });
  const place = () => run(async () => {
    const p = await call<Placed>("/orders", "POST", { confirmation_id: review!.id });
    if (p.order) { setReview(null); onPlaced(p.order); }
    else setReview({ id: p.confirmation_id!, total: p.total, second: p.message.split(", and ")[1]?.split(". Ask")[0] ?? "it is a large order" });
  });

  return (
    <div className="cart">
      <h2>{cart.restaurant ? cart.restaurant.name : "Your cart"}</h2>
      {cart.items.length === 0 && <div className="empty"><p>Nothing here yet. Ask Genie, or pick a restaurant and add a dish.</p></div>}
      <ul className="lines">{cart.items.map(i => (
        <li key={i.dish_id}><DishPhoto name={i.name} size={60} /><span className="line-name">{i.name}<small>{inr(i.line_total)}</small></span><Stepper name={i.name} qty={i.quantity} onQty={q => onQty(i.dish_id, q)} /></li>))}</ul>
      {(error || problem) && <p className="error" role="alert">{error || problem}</p>}
      {cart.items.length > 0 && <>
        <dl>
          {cart.delivery_fee > 0 && <div><dt>Delivery</dt><dd>{inr(cart.delivery_fee)}</dd></div>}
          {cart.tax > 0 && <div><dt>Tax</dt><dd>{inr(cart.tax)}</dd></div>}
          <div><dt>Arrives in</dt><dd>{cart.eta_minutes} min</dd></div>
          {cart.over_default_budget_by > 0 && <div className="warn"><dt>Over your {inr(cart.default_budget)} budget</dt><dd>{inr(cart.over_default_budget_by)}</dd></div>}
          <div className="sum"><dt>Total</dt><dd>{inr(cart.total)}</dd></div>
        </dl>
        {!review ? <button className="btn primary wide" disabled={busy} onClick={start}>Review order</button> : (
          <div className="confirm">
            <p>{review.second ? <>Please confirm {inr(review.total)} once more, because {review.second}.</> : <>Deliver to <strong>{profile.address || profile.city}</strong>?</>}</p>
            <button className="btn primary wide" disabled={busy} onClick={place}>{review.second ? `Confirm ${inr(review.total)}` : `Place order, ${inr(review.total)}`}</button>
            <button className="btn wide" onClick={() => setReview(null)}>Not now</button>
          </div>)}
        <GroupPanel onCart={onCart} />
      </>}
      <p className="rules">Every dish is checked: {r.diets.map(d => ({ veg: "vegetarian", nonveg: "any diet" }[d] ?? d)).join(", ")}{r.avoid_allergens.map(a => `, no ${words(a)}`).join("")}.</p>
    </div>
  );
}
