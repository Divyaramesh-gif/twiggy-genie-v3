import { useEffect, useState } from "react";
import { call, events, inr, Order, words } from "./api";

const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const LABEL: Record<string, string> = { PLACED: "Placed", ACCEPTED: "Accepted", PREPARING: "Cooking", OUT_FOR_DELIVERY: "On the way", DELIVERED: "Delivered" };

export default function Tracker({ initial }: { initial: Order }) {
  const [order, setOrder] = useState(initial);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    const watch = () => events<Order>(`/orders/${initial.order_id}/events`, null, o => live && setOrder(o))
      .catch(() => { if (live) setTimeout(watch, 4000); });
    if (!["DELIVERED", "CANCELLED"].includes(initial.status)) watch();
    return () => { live = false; };
  }, [initial.order_id, initial.status]);
  const at = STEPS.indexOf(order.status);
  const cancel = async () => {
    try { setOrder(await call<Order>(`/orders/${order.order_id}/cancel`, "POST")); } catch (e) { setError((e as Error).message); }
  };
  return (
    <section className="tracker" aria-live="polite">
      <header><strong>{order.restaurant}</strong><span>{order.order_id}</span></header>
      <p>{order.items.map(i => `${i.quantity} × ${i.name}`).join(", ")}, {inr(order.total)}</p>
      {order.status === "CANCELLED" ? <p className="error">Cancelled</p> :
        <ol>{STEPS.map((s, i) => <li key={s} className={i < at ? "past" : i === at ? "now" : ""} aria-current={i === at ? "step" : undefined}>{LABEL[s] ?? words(s)}</li>)}</ol>}
      {order.can_cancel && <button className="btn small" onClick={cancel}>Cancel order</button>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
