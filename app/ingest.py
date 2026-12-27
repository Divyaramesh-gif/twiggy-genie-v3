"""Load the official dataset. Safe to run on every start: rows are upserted by their original ids.

    python -m app.ingest            # load data/ and print an import report
"""
import json
import statistics
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .db import Base, City, Dish, Restaurant, Session, engine
from .guardrails import canonical_allergens, name_allergens

DATA = Path(__file__).resolve().parent.parent / "data"


class RawRestaurant(BaseModel):
    model_config = ConfigDict(extra="forbid")  # fail loudly if the dataset format ever changes
    id: str = Field(pattern=r"^R\d+$")
    name: str
    city: str
    cuisine: str
    description: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: float = Field(ge=0, le=5)
    open_hours: str
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class RawDish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^D\d+$")
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: float = Field(ge=0, le=5)


def load(data: Path = DATA) -> dict:
    rs = [RawRestaurant(**r) for r in json.loads((data / "restaurants.json").read_text("utf-8"))]
    ds = [RawDish(**d) for d in json.loads((data / "dishes.json").read_text("utf-8"))]
    ids = {r.id for r in rs}
    if len(ids) != len(rs) or len({d.id for d in ds}) != len(ds):
        raise ValueError("duplicate ids in the dataset")
    if orphans := [d.id for d in ds if d.restaurant_id not in ids]:
        raise ValueError(f"dishes without a restaurant: {orphans[:5]}")

    Base.metadata.create_all(engine)
    with Session.begin() as db:
        for city in sorted({r.city for r in rs}):
            pts = [r for r in rs if r.city == city]
            db.merge(City(name=city, lat=round(statistics.median(r.lat for r in pts), 5),
                          lng=round(statistics.median(r.lng for r in pts), 5)))
        db.flush()
        have_r = {r.id: r for r in db.query(Restaurant)}
        have_d = {d.id: d for d in db.query(Dish)}

        def put(have, cls, id_, **vals):
            row = have.get(id_)
            if row is None:
                db.add(cls(id=id_, **vals))
            else:
                for k, v in vals.items():
                    if getattr(row, k) != v:
                        setattr(row, k, v)

        for r in rs:
            put(have_r, Restaurant, r.id, name=r.name, city=r.city, cuisine=r.cuisine, rating=r.rating,
                price_band=r.price_band, lat=r.lat, lng=r.lng, is_open=r.is_open, open_hours=r.open_hours,
                description_untrusted=r.description)
        db.flush()
        for d in ds:
            put(have_d, Dish, d.id, restaurant_id=d.restaurant_id, name=d.name, diet_class=d.veg_type,
                jain=d.jain_friendly, spice=d.spice_level, allergens=canonical_allergens(d.allergens),
                price=d.price * 100, prep_min=d.prep_minutes, rating=d.rating)
    return {
        "cities": len({r.city for r in rs}), "restaurants": len(rs), "dishes": len(ds),
        "closed_restaurants": sum(not r.is_open for r in rs),
        "descriptions_that_differ_from_the_template": [
            r.id for r in rs if r.description != f"{r.cuisine} favourites in {r.city}, cooked fresh."],
        "allergens_only_visible_in_the_name": sorted({
            f"{d.name.split(' (')[0]}: {a}" for d in ds
            for a in name_allergens(d.name) - set(canonical_allergens(d.allergens))}),
    }


if __name__ == "__main__":
    print(json.dumps(load(), indent=2))
