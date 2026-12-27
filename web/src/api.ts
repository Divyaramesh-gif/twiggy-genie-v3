export type Restrictions = { diets: string[]; avoid_allergens: string[]; default_budget: number };
export type CartItem = { dish_id: string; name: string; quantity: number; unit_price: number; line_total: number };
export type Cart = {
  restaurant: { restaurant_id: string; name: string; cuisine: string; rating: number } | null; items: CartItem[];
  subtotal: number; delivery_fee: number; tax: number; total: number; eta_minutes: number | null;
  default_budget: number; over_default_budget_by: number; restrictions_applied: Restrictions;
};
export type Preview = {
  confirmation_id?: string;
  cart: Cart; total: number; eta_minutes: number; deliver_to: string;
  needs_second_confirmation: boolean; second_confirmation_reasons: string[];
};
export type Order = {
  order_id: string; status: string; restaurant: string; total: number; eta_minutes: number; can_cancel: boolean;
  items: { dish_id: string; name: string; quantity: number; unit_price: number }[];
  history: { status: string; at: string }[]; placed_at: string;
};
export type Dish = {
  dish_id: string; name: string; price: number; spice_level: number; eta_minutes: number; rating: number;
  diet_class: "veg" | "egg" | "nonveg"; jain_friendly: boolean; allergens: string[];
};
export type Place = {
  restaurant_id: string; name: string; cuisine: string; rating: number; travel_minutes: number; is_open: boolean;
  matching_dishes: Dish[]; matching_dish_count: number;
};
export type SearchResult = { restaurants: Place[]; total: number; next_offset: number | null; exact_match: boolean; note: string };
export type Featured = { dish: Dish; restaurant: Place };
export type Menu = { restaurant: Place; dishes: Dish[]; hidden_as_unsafe: number };
export type Result = { restaurant_id: string; name: string; cuisine: string; rating: number; dishes: Dish[] };
export type Profile = {
  name: string; email: string; diet: string; allergens: string[]; budget: number; city: string; address: string;
};
export type Meta = { cities: string[]; cuisines: string[]; allergens: string[]; restaurants: number; dishes: number; mcp_url: string };
export type ChatEvent =
  | { type: "start"; conversation_id: string }
  | { type: "text"; text: string }
  | { type: "tool_call"; id: string; name: string; args: Record<string, unknown> }
  | { type: "tool_result"; id: string; name: string; ok: boolean; summary: string }
  | { type: "results"; exact: boolean; restaurants: Result[] }
  | { type: "cart"; cart: Cart }
  | { type: "preview"; preview: Preview }
  | { type: "second_confirmation"; total: number; reason: string }
  | { type: "order"; order: Order }
  | { type: "error"; message: string }
  | { type: "done"; tool_calls: number; latency_ms: number; cost_usd: number; tokens_in: number; tokens_out: number };

export type GroupPick = { guest: string; dish: string; quantity: number };
export type Group = { code: string | null; expires_at: string | null; picks: GroupPick[] };
export type GroupView = { host: string; restaurant: string; cuisine: string; dishes: Dish[]; picks: GroupPick[] };

const KEY = "twiggy.token";
const store = {
  get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string | null) => {
    try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* private mode */ }
  },
};
let token = store.get(KEY);
export const getToken = () => token;
export const setToken = (t: string | null) => { token = t; store.set(KEY, t); };

export class ApiError extends Error {
  constructor(message: string, public code: string, public status: number) { super(message); }
}

async function request(path: string, method = "GET", body?: unknown): Promise<Response> {
  let r: Response;
  try {
    r = await fetch("/api" + path, {
      method,
      headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch { throw new ApiError("Can't reach Twiggy. Check your connection and try again.", "OFFLINE", 0); }
  if (!r.ok) {
    const e = (await r.json().catch(() => null))?.error;
    throw new ApiError(e?.message ?? "Something went wrong. Try again.", e?.code ?? "ERROR", r.status);
  }
  return r;
}
export const call = async <T,>(path: string, method = "GET", body?: unknown): Promise<T> =>
  (await request(path, method, body)).json();

/** Reads server-sent events from a fetch response, because EventSource can't send an Authorization header. */
export async function events<T>(path: string, body: unknown | null, on: (e: T) => void): Promise<void> {
  const r = await request(path, body ? "POST" : "GET", body ?? undefined);
  const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader();
  for (let buf = ""; ;) {
    const { value, done } = await reader.read();
    if (done) return;
    buf += value;
    const parts = buf.split("\n\n");
    buf = parts.pop()!;
    for (const p of parts) if (p.startsWith("data: ")) on(JSON.parse(p.slice(6)));
  }
}
export const inr = (n: number) => "₹" + n.toLocaleString("en-IN", { maximumFractionDigits: 2 });
export const words = (s: string) => s.replace(/_/g, " ").toLowerCase();
