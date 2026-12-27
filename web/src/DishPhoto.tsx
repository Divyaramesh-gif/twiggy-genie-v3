import { useState } from "react";
import DishArt from "./DishArt";
import { photoOf, photoUrl } from "./photos";

/** A square or wide photo of the dish; a drawing if there is no accurate photo or it can't load. */
export default function DishPhoto({ name, size, wide }: { name: string; size: number; wide?: boolean }) {
  const [broken, setBroken] = useState(false);
  const p = photoOf(name);
  const cls = "photo" + (wide ? " wide" : "");
  const style = wide ? undefined : { width: size, height: size };
  if (!p || broken) return <span className={cls + " drawn"} style={style}><DishArt name={name} size={wide ? 150 : size * 0.86} /></span>;
  return <img className={cls} style={{ ...style, objectPosition: p.at }} src={photoUrl(p, size * 2)} alt="" loading="lazy" decoding="async" onError={() => setBroken(true)} />;
}
