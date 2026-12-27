import { Meta, words } from "./api";

export type Fields = { diet: string; allergens: string[]; budget: number; city: string; address: string };
const DIETS = [["veg", "Vegetarian"], ["jain", "Jain"], ["eggetarian", "Eggetarian"], ["nonveg", "Non-vegetarian"]];

export default function ProfileFields({ meta, value, onChange }: { meta: Meta | null; value: Fields; onChange: (f: Fields) => void }) {
  const set = (p: Partial<Fields>) => onChange({ ...value, ...p });
  const known = meta?.allergens ?? [];
  const all = [...known, ...value.allergens.filter(a => !known.includes(a))];
  return (
    <>
      <fieldset><legend>I eat</legend>
        <div className="choices">{DIETS.map(([k, label]) => (
          <label key={k} className="choice"><input type="radio" name="diet" checked={value.diet === k} onChange={() => set({ diet: k })} /><span>{label}</span></label>))}
        </div>
      </fieldset>
      <fieldset><legend>Never give me</legend>
        <div className="choices">{all.map(a => (
          <label key={a} className="choice avoid"><input type="checkbox" checked={value.allergens.includes(a)}
            onChange={e => set({ allergens: e.target.checked ? [...value.allergens, a] : value.allergens.filter(x => x !== a) })} /><span>{words(a)}</span></label>))}
        </div>
      </fieldset>
      <div className="row">
        <label>City<select value={value.city} onChange={e => set({ city: e.target.value })}>{(meta?.cities ?? [value.city]).map(c => <option key={c}>{c}</option>)}</select></label>
        <label>Usual budget (₹)<input type="number" min={1} max={100000} required value={value.budget || ""} onChange={e => set({ budget: +e.target.value })} /></label>
      </div>
      <label>Delivery address<input value={value.address} maxLength={300} autoComplete="street-address" placeholder="Flat, street, area" onChange={e => set({ address: e.target.value })} /></label>
    </>
  );
}
