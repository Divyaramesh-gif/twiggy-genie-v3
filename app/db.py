"""Relational schema. Money is stored in integer paise so totals are exact."""
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        TypeDecorator, UniqueConstraint, create_engine)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from . import config


def now() -> datetime:
    return datetime.now(timezone.utc)


class UTC(TypeDecorator):
    """Always hand back UTC: SQLite drops the timezone and Postgres returns the session's."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


class City(Base):
    __tablename__ = "cities"
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    lat: Mapped[float] = mapped_column(Float)  # median of its restaurants: the default drop point
    lng: Mapped[float] = mapped_column(Float)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(200))  # null = eval user, cannot log in
    name: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(UTC, default=now)
    profile: Mapped["Profile"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    diet: Mapped[str] = mapped_column(String(12))
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    budget: Mapped[int] = mapped_column(Integer)  # paise
    city: Mapped[str] = mapped_column(ForeignKey("cities.name"))
    address: Mapped[str] = mapped_column(String(300), default="")
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    user: Mapped[User] = relationship(back_populates="profile")


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(ForeignKey("cities.name"), index=True)
    cuisine: Mapped[str] = mapped_column(String(60), index=True)
    rating: Mapped[float] = mapped_column(Float)
    price_band: Mapped[int] = mapped_column(Integer)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    is_open: Mapped[bool] = mapped_column(Boolean)  # the only thing that decides whether it takes orders
    open_hours: Mapped[str] = mapped_column(String(20), default="")  # shown to users, not enforced
    # UNTRUSTED free text, kept only for audit. No API or tool ever returns it.
    description_untrusted: Mapped[str] = mapped_column(Text, default="")
    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    diet_class: Mapped[str] = mapped_column(String(10))  # veg | egg | nonveg
    jain: Mapped[bool] = mapped_column(Boolean, default=False)
    spice: Mapped[int] = mapped_column(Integer)  # 0 to 5
    allergens: Mapped[list | None] = mapped_column(JSON(none_as_null=True))  # null = unknown, treated as unsafe
    price: Mapped[int] = mapped_column(Integer)  # paise
    prep_min: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")


class Cart(Base):
    __tablename__ = "carts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)  # one cart per user
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)  # +1 on every change; confirmations pin it
    # Extra restrictions stated for this order only. They can tighten the profile, never loosen it.
    extra_allergens: Mapped[list] = mapped_column(JSON, default=list)
    extra_diet: Mapped[str | None] = mapped_column(String(12))
    items: Mapped[list["CartItem"]] = relationship(cascade="all, delete-orphan", order_by="CartItem.id")
    restaurant: Mapped[Restaurant | None] = relationship()


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("user_id", "dish_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("carts.user_id"))
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    dish: Mapped[Dish] = relationship()


class Confirmation(Base):
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    stage: Mapped[str] = mapped_column(String(12))  # standard | second
    cart_version: Mapped[int] = mapped_column(Integer)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    snapshot: Mapped[list] = mapped_column(JSON)  # [[dish_id, qty, unit_price], ...]
    total: Mapped[int] = mapped_column(Integer)
    max_total: Mapped[int | None] = mapped_column(Integer)  # hard limit the user stated for this order
    max_eta: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(UTC)
    consumed_at: Mapped[datetime | None] = mapped_column(UTC)
    order_id: Mapped[str | None] = mapped_column(String(40))


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (Index("ix_orders_user_placed", "user_id", "placed_at"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="PLACED")
    subtotal: Mapped[int] = mapped_column(Integer)
    delivery_fee: Mapped[int] = mapped_column(Integer)
    tax: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    eta_minutes: Mapped[int] = mapped_column(Integer)
    address: Mapped[str] = mapped_column(String(300), default="")
    placed_at: Mapped[datetime] = mapped_column(UTC, default=now)
    items: Mapped[list["OrderItem"]] = relationship(cascade="all, delete-orphan")
    history: Mapped[list["OrderEvent"]] = relationship(cascade="all, delete-orphan", order_by="OrderEvent.at")
    restaurant: Mapped[Restaurant] = relationship()


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)


class OrderEvent(Base):
    __tablename__ = "order_events"
    __table_args__ = (UniqueConstraint("order_id", "status"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime] = mapped_column(UTC)


class GroupLink(Base):
    __tablename__ = "group_links"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTC)


class GroupPick(Base):
    __tablename__ = "group_picks"  # who added what, for the host to see
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    guest: Mapped[str] = mapped_column(String(30))
    quantity: Mapped[int] = mapped_column(Integer)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    messages: Mapped[list] = mapped_column(JSON, default=list)
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(UTC, default=now, onupdate=now)


_sqlite = config.DATABASE_URL.startswith("sqlite")
engine = create_engine(config.DATABASE_URL, pool_pre_ping=True,
                       **({"connect_args": {"check_same_thread": False, "timeout": 15}} if _sqlite
                          else {"pool_size": 10, "max_overflow": 10}))
Session = sessionmaker(engine, expire_on_commit=False)
