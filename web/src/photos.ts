/** Real photographs, each checked by eye against the dish it stands for. Unsplash licence: free to use, credit appreciated.
 *  Dishes with no accurate photo are left out on purpose and fall back to a drawing: in an app that people with allergies
 *  use, a photo of the wrong food is worse than none. `at` is the object-position that keeps the dish in frame. */
type Photo = { id: string; by: string; at?: string };
const P = (id: string, by: string, at?: string): Photo => ({ id, by, at });

const PANEER_BIRYANI = P("1755090154731-6b4f221490c3", "Anil Sharma", "50% 52%");
const PANEER_CHILLI = P("1690401767645-595de0e0e5f8", "Pixelsnap Visualz");
const DOSA = P("1743615467363-250466982515", "Zoshua Colah");
const FRIED_RICE = P("1788603907381-018a23c26c81", "Zoshua Colah");

const PHOTOS: Record<string, Photo> = {
  "Paneer Biryani": PANEER_BIRYANI, "Veg Dum Biryani": PANEER_BIRYANI,
  "Hyderabadi Chicken Biryani": P("1630851840633-f96999247032", "Raman", "38% 60%"),
  "Mutton Biryani": P("1644677867331-03f28942e35c", "Shourav Sheikh", "30% 60%"),
  "Egg Biryani": P("1681546897975-592f87121960", "Elder Biryani", "50% 60%"),
  "Butter Chicken": P("1603894584373-5ac82b2ae398", "Raman", "55% 50%"),
  "Paneer Butter Masala": P("1631452180519-c014fe946bc7", "Kalyani Akella", "50% 78%"),
  "Kadai Paneer": PANEER_CHILLI, "Chilli Paneer": PANEER_CHILLI,
  "Dal Makhani": P("1697155406121-85aac6236000", "Rashpal Singh"),
  "Rogan Josh": P("1652545296892-3787063f8b4d", "Dr Muhammad Amer", "50% 70%"),
  "Chettinad Chicken": P("1750190624133-1e5f08fcebe3", "Abdul Raheem Kannath", "50% 65%"),
  "Prawn Curry": P("1781684081404-5c090011b53e", "67 Digital", "50% 45%"),
  "Fish Fry": P("1765265432607-cdc1060294ba", "Abhijit Biswas"),
  "Jeera Rice": P("1789991184293-224a84e41900", "Zoshua Colah"),
  "Lemon Rice": P("1733414717515-d997dafb7341", "jason roy"),
  "Aloo Paratha": P("1750190624221-fdbd17f40eda", "Abdul Raheem Kannath", "50% 60%"),
  "Veg Thali": P("1742281257687-092746ad6021", "Zoshua Colah", "25% 45%"),
  "Masala Dosa": DOSA, "Mysore Masala Dosa": DOSA,
  "Idli Sambar": P("1632104667384-06f58cb7ad44", "Jacob Vathikulam"),
  "Medu Vada": P("1756757077703-26dc3ba7e853", "VB World", "50% 70%"),
  "Rava Upma": P("1630409349197-b733a524b24e", "Mario Raj", "30% 50%"),
  "Millet Khichdi": P("1630409351211-d62ab2d24da4", "Mario Raj", "50% 78%"),
  "Pani Puri": P("1708782340380-a1615fb5b250", "Rimsha Noor"),
  "Bhel Puri": P("1788618817416-77683bd32819", "Zoshua Colah", "50% 45%"),
  "Vada Pav": P("1750767397012-3413ba4fdbc7", "Zoshua Colah", "40% 60%"),
  "Pav Bhaji": P("1753357303396-704b5abe8945", "Pavan Reddy"),
  "Chicken Kathi Roll": P("1632660346941-023cc64e1252", "Advocator SY", "60% 50%"),
  "Veg Hakka Noodles": P("1789990662414-f607ba6405f3", "Zoshua Colah"),
  "Schezwan Fried Rice": FRIED_RICE, "Egg Fried Rice": FRIED_RICE,
  "Veg Manchurian": P("1676976197084-a7b35e0d2537", "Kashish Lamba", "25% 50%"),
  "Kung Pao Chicken": P("1605704922285-e82455dba38b", "Karolina Kołodziejczak"),
  "Quinoa Salad": P("1615865417491-9941019fbc00", "Shashi Chaturvedula"),
  "Paneer Tikka Salad": P("1567188040759-fb8a883dc6d8", "Viktor Forgacs", "50% 60%"),
  "Grilled Chicken Bowl": P("1781332149415-f420708ab98f", "Zayed Ahmed Zadu", "48% 50%"),
  "Gulab Jamun": P("1666190092159-3171cf0fbb12", "Umair Ali Asad"),
  "Chocolate Brownie": P("1624353365286-3f8d62daad51", "Shivansh Sethi", "45% 50%"),
};

export const baseName = (dish: string) => dish.split(" (")[0];
export const photoOf = (dish: string): Photo | undefined => PHOTOS[baseName(dish)];
export const photoUrl = (p: Photo, w: number, h?: number) =>
  `https://images.unsplash.com/photo-${p.id}?auto=format&q=${w > 900 ? 80 : 70}&w=${w}${h ? `&h=${h}&fit=crop` : ""}`;
export const CREDITS = [...new Set(Object.values(PHOTOS).map(p => p.by))].sort();
