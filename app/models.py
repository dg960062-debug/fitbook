"""Modelos ORM SQLAlchemy 2.0 para FitBook."""

from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Clase base declarativa de SQLAlchemy."""


class Gym(Base):
    """Sede de gimnasio (5 sedes en la cadena FitBook)."""

    __tablename__ = "gyms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    address: Mapped[str] = mapped_column(String(200), nullable=False)

    classes: Mapped[list["FitnessClass"]] = relationship(
        back_populates="gym",
        cascade="all, delete-orphan",
    )


class User(Base):
    """Usuario de la plataforma con minimización estricta de datos (RGPD)."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('client', 'admin')", name="ck_user_role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="client")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )

    bookings: Mapped[list["Booking"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class FitnessClass(Base):
    """Clase dirigida impartida en una sede de FitBook."""

    __tablename__ = "fitness_classes"
    __table_args__ = (CheckConstraint("max_capacity > 0", name="ck_class_max_capacity_pos"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gym_id: Mapped[int] = mapped_column(
        ForeignKey("gyms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    instructor: Mapped[str] = mapped_column(String(100), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    max_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )

    gym: Mapped["Gym"] = relationship(back_populates="classes")
    bookings: Mapped[list["Booking"]] = relationship(
        back_populates="fitness_class",
        cascade="all, delete-orphan",
    )


class Booking(Base):
    """Reserva confirmada de un usuario para una clase dirigida."""

    __tablename__ = "bookings"
    __table_args__ = (UniqueConstraint("user_id", "class_id", name="uq_booking_user_class"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    class_id: Mapped[int] = mapped_column(
        ForeignKey("fitness_classes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship(back_populates="bookings")
    fitness_class: Mapped["FitnessClass"] = relationship(back_populates="bookings")
