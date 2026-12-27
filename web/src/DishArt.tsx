/** Dishes seen from above, drawn in code. The dataset has no photos, and a stock photo would show the wrong food. */
type Look = { kind: "bowl" | "rice" | "dosa" | "idli" | "vada" | "roll" | "noodles" | "bread" | "balls" | "square" | "salad" | "puri" | "fry" | "thali"; a: string; b: string; c: string };
const L = (kind: Look["kind"], a: string, b: string, c: string): Look => ({ kind, a, b, c });
const HERB = "#3f8f3a", RED = "#c93a1e", CREAM = "#fff3d6";

const LOOKS: [RegExp, Look][] = [
  [/dosa/i, L("dosa", "#e2a24a", "#b96f22", "#f5efe0")], [/idli/i, L("idli", "#fffaf0", "#e8dcc4", "#d9822b")],
  [/medu vada/i, L("vada", "#c9822f", "#8f5317", "#f5efe0")], [/upma|khichdi|custard/i, L("bowl", "#f3cf6b", "#e8b23c", HERB)],
  [/peanut chikki|brownie/i, L("square", "#7a4320", "#4d2711", "#c98a4b")], [/rasmalai/i, L("balls", "#fff0c2", "#fbd973", "#5b9a42")],
  [/gulab/i, L("balls", "#8c3f16", "#e39b3a", "#fff3d6")], [/noodle/i, L("noodles", "#e7b04b", "#c4832a", RED)],
  [/salad|sprouts/i, L("salad", "#8bc34a", "#e9573f", "#ffd54f")], [/grilled/i, L("salad", "#b5651d", "#8bc34a", "#ffd54f")],
  [/puri$|bhel/i, L("puri", "#e0a345", "#7d9a35", RED)], [/roll|paratha/i, L("bread", "#e8b765", "#b9742c", HERB)],
  [/vada pav|dabeli|pav bhaji/i, L("roll", "#e39a45", "#b8621f", RED)], [/chole/i, L("thali", "#e8b765", "#9a4a1c", HERB)],
  [/thali/i, L("thali", "#fff8e7", "#d9822b", HERB)], [/biryani/i, L("rice", "#f2b63c", "#a8481a", HERB)],
  [/fried rice/i, L("rice", "#f0c36d", RED, HERB)], [/rice/i, L("rice", "#fff4cf", "#d9a92f", HERB)],
  [/fish fry/i, L("fry", "#d9772a", "#8f3f12", "#ffe36e")], [/dal/i, L("bowl", "#7d3a1a", "#5c2610", CREAM)],
  [/butter|kung|manchurian|chilli/i, L("bowl", "#e2622a", "#b83c14", CREAM)], [/kadai|prawn|crab/i, L("bowl", "#d8661f", "#a33d10", HERB)],
  [/rogan|chettinad/i, L("bowl", "#a8321a", "#701c0c", HERB)],
];
const FALLBACK = L("bowl", "#e08a2c", "#b55d16", HERB);

function seeded(s: string) {
  let h = 2166136261;
  for (const ch of s) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  return () => { h = Math.imul(h ^ (h >>> 15), 2246822507); h = Math.imul(h ^ (h >>> 13), 3266489909); return ((h ^= h >>> 16) >>> 0) / 4294967296; };
}

function Food({ k, name }: { k: Look; name: string }) {
  const r = seeded(name);
  const spot = (n: number, max: number) => Array.from({ length: n }, () => {
    const t = r() * 6.283, d = Math.sqrt(r()) * max;
    return [50 + Math.cos(t) * d, 50 + Math.sin(t) * d, r() * 180] as const;
  });
  const leaves = (n: number, max: number, fill = k.c) => spot(n, max).map(([x, y, a], i) => <ellipse key={"l" + i} cx={x} cy={y} rx="3" ry="1.5" fill={fill} transform={`rotate(${a} ${x} ${y})`} />);
  switch (k.kind) {
    case "bowl": return <><circle cx="50" cy="50" r="33" fill={k.b} /><circle cx="50" cy="50" r="30" fill={k.a} />
      {spot(6, 19).map(([x, y, a], i) => <rect key={i} x={x - 6} y={y - 5} width="12" height="10" rx="3.5" fill={k.b} opacity=".85" transform={`rotate(${a} ${x} ${y})`} />)}
      <path d="M36 44c8-10 22-8 26 2s-8 16-16 10" fill="none" stroke={CREAM} strokeWidth="2.4" strokeLinecap="round" opacity=".9" />{leaves(6, 20, HERB)}</>;
    case "rice": return <><circle cx="50" cy="50" r="33" fill={k.a} />
      {spot(70, 30).map(([x, y, a], i) => <ellipse key={i} cx={x} cy={y} rx="3.4" ry="1.1" fill={i % 4 ? "#fff8e6" : k.b} opacity=".95" transform={`rotate(${a} ${x} ${y})`} />)}
      {spot(5, 18).map(([x, y, a], i) => <rect key={"p" + i} x={x - 5} y={y - 4} width="10" height="8" rx="3" fill={k.b} transform={`rotate(${a} ${x} ${y})`} />)}{leaves(9, 24)}</>;
    case "dosa": return <><g transform="rotate(-24 50 50)"><rect x="12" y="38" width="76" height="22" rx="11" fill={k.a} /><rect x="12" y="38" width="76" height="9" rx="4.5" fill={k.b} opacity=".55" />
      {[24, 38, 52, 66, 78].map(x => <circle key={x} cx={x} cy={53 + (x % 3)} r="2.4" fill={k.b} opacity=".5" />)}</g><circle cx="35" cy="26" r="9" fill={k.c} /><circle cx="35" cy="26" r="3" fill={HERB} /><circle cx="66" cy="75" r="9" fill="#d9682a" /></>;
    case "idli": return <>{[[36, 42], [62, 38], [44, 65]].map(([x, y]) => <g key={x}><circle cx={x} cy={y} r="14" fill={k.b} /><circle cx={x} cy={y - 1} r="12" fill={k.a} /></g>)}<circle cx="68" cy="65" r="11" fill={k.c} /><circle cx="68" cy="65" r="4" fill={HERB} /></>;
    case "vada": return <>{[[37, 40], [63, 44], [47, 66]].map(([x, y]) => <circle key={x} cx={x} cy={y} r="10" fill="none" stroke={k.a} strokeWidth="9" />)}<circle cx="72" cy="68" r="9" fill={k.c} /></>;
    case "roll": return <>{[[37, 42], [62, 46], [47, 66]].map(([x, y]) => <g key={x}><rect x={x - 13} y={y - 11} width="26" height="22" rx="8" fill={k.a} /><path d={`M${x - 12} ${y + 2}h24`} stroke={k.b} strokeWidth="5" /></g>)}{leaves(5, 26, HERB)}</>;
    case "noodles": return <><circle cx="50" cy="50" r="33" fill={k.b} />{[28, 23, 18, 13, 8].map((d, i) => <ellipse key={d} cx={50 + (i % 2 ? 3 : -2)} cy="50" rx={d} ry={d - 3} fill="none" stroke={k.a} strokeWidth="3.4" transform={`rotate(${i * 37} 50 50)`} />)}
      {spot(8, 24).map(([x, y, a], i) => <rect key={i} x={x - 5} y={y - 1.3} width="10" height="2.6" rx="1.3" fill={i % 2 ? HERB : k.c} transform={`rotate(${a} ${x} ${y})`} />)}</>;
    case "bread": return <>{[[42, 45], [57, 56]].map(([x, y]) => <g key={x}><circle cx={x} cy={y} r="24" fill={k.b} /><circle cx={x} cy={y} r="22" fill={k.a} />{[[-8, -6], [6, -10], [9, 5], [-4, 9], [-13, 5]].map(([dx, dy]) => <circle key={dx} cx={x + dx} cy={y + dy} r="2.8" fill={k.b} opacity=".7" />)}</g>)}<circle cx="72" cy="30" r="9" fill={CREAM} />{leaves(4, 20)}</>;
    case "balls": return <><circle cx="50" cy="50" r="33" fill={k.b} />{[[39, 41], [61, 43], [50, 62]].map(([x, y]) => <g key={x}><circle cx={x} cy={y} r="12" fill={k.a} /><circle cx={x - 4} cy={y - 4} r="3" fill="#fff" opacity=".45" /></g>)}{leaves(6, 26)}</>;
    case "square": return <>{[[36, 36, -8], [60, 42, 10], [44, 63, 4]].map(([x, y, a]) => <g key={x} transform={`rotate(${a} ${x} ${y})`}><rect x={x - 12} y={y - 11} width="24" height="22" rx="3" fill={k.b} /><rect x={x - 12} y={y - 11} width="24" height="18" rx="3" fill={k.a} />{[-6, 1, 7].map(d => <circle key={d} cx={x + d} cy={y - 3 + (d % 4)} r="2" fill={k.c} />)}</g>)}</>;
    case "salad": return <><circle cx="50" cy="50" r="33" fill="#5f9e33" />{spot(16, 25).map(([x, y, a], i) => <ellipse key={i} cx={x} cy={y} rx="8" ry="4.5" fill={i % 2 ? k.a : "#a5d05c"} transform={`rotate(${a} ${x} ${y})`} />)}
      {spot(6, 22).map(([x, y], i) => <circle key={"t" + i} cx={x} cy={y} r="4.4" fill={i % 2 ? k.b : k.c} />)}</>;
    case "puri": return <>{[[50, 30], [31, 44], [69, 44], [38, 66], [62, 66], [50, 49]].map(([x, y]) => <g key={x + "" + y}><circle cx={x} cy={y} r="10" fill={k.a} /><circle cx={x} cy={y} r="5" fill={k.b} /><circle cx={x + 2} cy={y - 1} r="1.8" fill={k.c} /></g>)}</>;
    case "fry": return <>{[[42, 40, -20], [56, 58, 12]].map(([x, y, a]) => <g key={x} transform={`rotate(${a} ${x} ${y})`}><ellipse cx={x} cy={y} rx="24" ry="11" fill={k.b} /><ellipse cx={x} cy={y - 1.5} rx="22" ry="9" fill={k.a} />{[-12, -4, 4, 12].map(d => <path key={d} d={`M${x + d} ${y - 7}l-3 11`} stroke={k.b} strokeWidth="2" />)}</g>)}<path d="M68 26a10 10 0 0 1 10 12z" fill={k.c} />{leaves(5, 26, HERB)}</>;
    case "thali": return <><circle cx="50" cy="57" r="16" fill={k.a} /><circle cx="50" cy="57" r="12" fill="none" stroke={k.b} strokeWidth="1.5" opacity=".5" />{[[28, 44, k.b], [42, 28, "#e8b23c"], [60, 29, "#5f9e33"], [73, 45, "#c93a1e"]].map(([x, y, f]) => <g key={x}><circle cx={x} cy={y} r="9.5" fill="#cfd4da" /><circle cx={x} cy={y} r="7.5" fill={f as string} /></g>)}</>;
  }
}

export default function DishArt({ name, size = 72 }: { name: string; size?: number }) {
  const base = name.split(" (")[0];
  const look = LOOKS.find(([re]) => re.test(base))?.[1] ?? FALLBACK;
  return (
    <svg className="art" viewBox="0 0 100 100" width={size} height={size} aria-hidden="true">
      <ellipse cx="50" cy="54" rx="45" ry="44" fill="#2a1438" opacity=".14" />
      <circle cx="50" cy="50" r="45" fill="#fff" /><circle cx="50" cy="50" r="38" fill="#f1ecf5" /><circle cx="50" cy="50" r="38" fill="none" stroke="#ddd3e6" />
      <Food k={look} name={base} />
    </svg>
  );
}

export const VegMark = ({ kind }: { kind: "veg" | "egg" | "nonveg" }) => (
  <span className={"mark " + kind} role="img" aria-label={{ veg: "Vegetarian", egg: "Contains egg", nonveg: "Non-vegetarian" }[kind]} />
);
export const Spice = ({ level }: { level: number }) => level > 0
  ? <span className="spice" aria-label={`Spice ${level} of 5`}>{[1, 2, 3, 4, 5].map(i => <i key={i} className={i <= level ? "on" : ""} />)}</span> : <span className="quiet">Not spicy</span>;
