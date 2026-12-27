import { JSX, useEffect, useRef, useState } from "react";
import { call, Cart, Featured, inr } from "./api";
import { VegMark } from "./DishArt";
import Fire from "./Fire";
import { baseName, photoOf, photoUrl } from "./photos";

/** What falls in with each dish. Small, fast and blurred, so the photo stays the star. */
const DROPS: [RegExp, string[]][] = [
  [/fish/i, ["chilli", "leaf", "lime", "pepper"]], [/dosa|vada|idli/i, ["curry", "pepper", "chilli"]],
  [/brownie/i, ["cocoa", "nut"]], [/biryani/i, ["leaf", "nut", "saffron", "pepper"]], [/./, ["leaf", "chilli", "pepper"]],
];
const SHAPE: Record<string, JSX.Element> = {
  leaf: <path d="M2 18C4 6 16 1 34 3 32 18 20 27 7 24M2 27C8 17 18 10 30 6" fill="#4d9a3a" stroke="#2c6a22" strokeWidth="1.4" />,
  curry: <path d="M3 27C6 12 18 4 35 2 33 16 21 28 3 27ZM3 27L31 5" fill="#2f7a35" stroke="#1c5423" strokeWidth="1.3" />,
  chilli: <path d="M4 5C12 2 17 9 20 17 23 25 29 29 35 29 24 34 12 28 8 17 6 12 5 9 4 5Z" fill="#cf2a12" stroke="#8a1507" strokeWidth="1" />,
  lime: <><circle cx="18" cy="16" r="14" fill="#8fbf3f" /><circle cx="18" cy="16" r="11.5" fill="#dcecA0" /><path d="M18 5v22M8 10l20 12M28 10L8 22" stroke="#a9cf5c" strokeWidth="1.6" /></>,
  pepper: <circle cx="18" cy="16" r="4" fill="#5a4030" />,
  nut: <path d="M6 20C2 9 14 2 24 6 34 10 33 21 27 22 21 23 23 14 17 14 12 14 14 24 10 25 8 25 7 23 6 20Z" fill="#e2b46c" stroke="#a87a38" strokeWidth="1" />,
  saffron: <path d="M4 26C12 20 20 12 33 5" stroke="#f0831b" strokeWidth="2.4" fill="none" />,
  cocoa: <rect x="8" y="8" width="16" height="13" rx="2" fill="#5a2f1a" />,
};

function Drops({ name }: { name: string }) {
  const kinds = DROPS.find(([re]) => re.test(name))![1];
  return <div className="drops" aria-hidden="true">{Array.from({ length: 16 }, (_, i) => {
    const r = (k: number) => { const v = Math.sin((i + 1) * k) * 43758.5453; return v - Math.floor(v); };
    return <svg key={i} viewBox="0 0 38 34" style={{ left: `${14 + r(12.9) * 72}%`, width: 16 + r(78.2) * 26, animationDelay: `${0.1 + r(39.4) * 0.75}s`,
      ["--land" as string]: `${42 + r(5.3) * 34}cqh`, ["--turn" as string]: `${(r(9.1) - 0.5) * 900}deg` }}>{SHAPE[kinds[i % kinds.length]]}</svg>;
  })}</div>;
}

export function Shot({ name, active }: { name: string; active: boolean }) {
  const [burst, setBurst] = useState(0);
  useEffect(() => { if (active) setBurst(b => b + 1); }, [active]);
  const p = photoOf(name);
  return (
    <div className={"shot" + (active ? " on" : "")}>
      {p && <img key={burst} src={photoUrl(p, 1600)} srcSet={`${photoUrl(p, 900)} 900w, ${photoUrl(p, 1600)} 1600w, ${photoUrl(p, 2200)} 2200w`} sizes="(max-width: 860px) 100vw, 68vw"
        style={{ objectPosition: p.at }} alt={baseName(name)} />}
      {active && <Drops key={"d" + burst} name={name} />}
      <Fire active={active} burst={burst} x={0.5} />
    </div>);
}

export default function Hero({ cart, onAdd, profileKey }: { cart: Cart; onAdd: (id: string, q: number) => void; profileKey: string }) {
  const [list, setList] = useState<Featured[] | null>(null);
  const [at, setAt] = useState(0);
  const refs = useRef<(HTMLElement | null)[]>([]);
  useEffect(() => { call<Featured[]>("/featured").then(l => setList(l.filter(f => photoOf(f.dish.name)))).catch(() => setList([])); }, [profileKey]);
  useEffect(() => {
    const seen = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) setAt(+(e.target as HTMLElement).dataset.i!); }), { threshold: 0.55 });
    refs.current.forEach(el => el && seen.observe(el));
    return () => seen.disconnect();
  }, [list]);
  const go = (i: number) => refs.current[i]?.scrollIntoView({ behavior: "smooth" });

  if (!list) return <section className="slide" aria-busy="true" />;  // holds the place, so the page opens on the food
  return <>{list.map(({ dish, restaurant }, i) => {
    const qty = cart.items.find(x => x.dish_id === dish.dish_id)?.quantity ?? 0;
    return (
      <section className="slide" key={dish.dish_id} data-i={i} ref={el => { refs.current[i] = el; }}>
        <Shot name={dish.name} active={at === i} />
        <div className={"slide-copy" + (at === i ? " on" : "")}>
          <h2>{baseName(dish.name)}</h2>
          <p><VegMark kind={dish.diet_class} />From {restaurant.name}, rated {restaurant.rating.toFixed(1)}. At your door in about {dish.eta_minutes} minutes.</p>
          <p className="slide-price">{inr(dish.price)}</p>
          <div className="slide-buy">
            {qty > 0 && <span className="stepper"><button aria-label="One less" onClick={() => onAdd(dish.dish_id, qty - 1)}>−</button><b>{qty}</b><button aria-label="One more" onClick={() => onAdd(dish.dish_id, qty + 1)}>+</button></span>}
            <button className="btn primary" disabled={qty > 0} onClick={() => onAdd(dish.dish_id, 1)}>{qty ? "In your cart" : "Add to cart"}</button>
          </div>
        </div>
        <nav className="reel" aria-label="Dishes">{list.map((f, j) => {
          const p = photoOf(f.dish.name)!;
          return <button key={f.dish.dish_id} aria-current={j === i} aria-label={baseName(f.dish.name)} onClick={() => go(j)}><img src={photoUrl(p, 320, 180)} alt="" style={{ objectPosition: p.at }} /></button>;
        })}</nav>
      </section>);
  })}</>;
}
