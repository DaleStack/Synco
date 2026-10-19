from sqlalchemy import String, Integer, DateTime, ForeignKey, Float, Enum as SQLEnum, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime, timezone
import enum
from core.database import Base

# --- Enums for strict categorization ---
class RoleEnum(str, enum.Enum):
    admin = "admin"
    staff = "staff"

class SubscriptionTier(str, enum.Enum):
    daily = "daily"
    daily_treadmill = "daily-with treadmill"
    half_month = "half-month"
    half_month_treadmill = "half-month with treadmill"
    monthly = "monthly"
    monthly_treadmill = "monthly with treadmill"
    treadmill_only = "treadmill only"

class MemberStatus(str, enum.Enum):
    active = "Active"
    expiring_soon = "Expiring Soon"
    expired = "Expired"

# --- Authentication & RBAC ---
class User(Base):
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[RoleEnum] = mapped_column(SQLEnum(RoleEnum), default=RoleEnum.staff)
    
    # Relationships
    sessions: Mapped[list["ChatSession"]] = relationship(back_populates="user")

# --- Gym Management ---
class Member(Base):
    __tablename__ = "members"
    
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    status: Mapped[MemberStatus] = mapped_column(SQLEnum(MemberStatus), default=MemberStatus.expired)
    subscription_end_date: Mapped[datetime] = mapped_column(DateTime, nullable=True)

    # Relationships
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="member")

class Transaction(Base):
    __tablename__ = "transactions"
    
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    tier_purchased: Mapped[SubscriptionTier] = mapped_column(SQLEnum(SubscriptionTier))
    amount: Mapped[float] = mapped_column(Float)
    description: Mapped[str] = mapped_column(String(255), nullable=True)
    transaction_date: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    member: Mapped["Member"] = relationship(back_populates="transactions")

# --- AI Chat History ---
class ChatSession(Base):
    __tablename__ = "chat_sessions"
    
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(100), default="New Chat")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    # Relationships
    user: Mapped["User"] = relationship(back_populates="sessions")
    messages: Mapped[list["ChatMessage"]] = relationship(back_populates="session", cascade="all, delete-orphan")

class ChatMessage(Base):
    __tablename__ = "chat_messages"
    
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_sessions.id"))
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    # Relationships
    session: Mapped["ChatSession"] = relationship(back_populates="messages")

# --- System Configuration (NEW) ---
class SystemConfig(Base):
    __tablename__ = "system_config"
    
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    key: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    value: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))