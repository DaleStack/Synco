from pydantic import BaseModel, ConfigDict
from typing import List, Optional
from datetime import datetime
from core.models import RoleEnum, MemberStatus


# --- User Schemas ---
class UserBase(BaseModel):
    username: str
    role: RoleEnum = RoleEnum.staff


class UserCreate(UserBase):
    password: str  # Plain text here, will be hashed before saving to DB


class UserUpdate(BaseModel):
    username: str
    role: str
    password: Optional[str] = None  # Optional because they might not change it


class UserResponse(UserBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


# --- Profile & System Config Schemas ---
class UserPasswordUpdate(BaseModel):
    current_password: str
    new_password: str


class SystemConfigItem(BaseModel):
    key: str
    value: str


class SystemConfigUpdate(BaseModel):
    configs: List[SystemConfigItem]


# --- Dynamic Subscription Plan Schemas (NEW) ---
class SubscriptionPlanBase(BaseModel):
    name: str
    price: float
    duration_days: int
    is_active: bool = True


class SubscriptionPlanCreate(SubscriptionPlanBase):
    pass


class SubscriptionPlanUpdate(BaseModel):
    name: Optional[str] = None
    price: Optional[float] = None
    duration_days: Optional[int] = None
    is_active: Optional[bool] = None


class SubscriptionPlanResponse(SubscriptionPlanBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


# --- Member Schemas ---
class MemberBase(BaseModel):
    name: str
    contact_info: Optional[str] = None


class MemberCreate(MemberBase):
    # Defaulting to expired upon creation until they make a payment
    status: MemberStatus = MemberStatus.expired
    subscription_end_date: Optional[datetime] = None
    # We accept the plan ID or name when adding a member, typically passed dynamically now
    tier: str


class MemberUpdate(BaseModel):
    # Everything is optional for partial updates (PATCH)
    name: Optional[str] = None
    contact_info: Optional[str] = None
    status: Optional[MemberStatus] = None
    subscription_end_date: Optional[datetime] = None


class MemberResponse(MemberBase):
    id: int
    status: MemberStatus
    subscription_end_date: Optional[datetime]
    model_config = ConfigDict(from_attributes=True)


# --- Transaction Schemas ---
class TransactionBase(BaseModel):
    member_id: int
    tier: str  # Changed from strict Enum to String to preserve historical data
    amount: float


class TransactionCreate(TransactionBase):
    pass


class TransactionResponse(TransactionBase):
    id: int
    transaction_date: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Chat Schemas ---
class ChatMessageBase(BaseModel):
    role: str  # "user", "assistant", or "tool"
    content: str


class ChatMessageCreate(ChatMessageBase):
    session_id: int


class ChatMessageResponse(ChatMessageBase):
    id: int
    session_id: int
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ChatSessionBase(BaseModel):
    title: str = "New Chat"


class ChatSessionCreate(ChatSessionBase):
    pass


class ChatSessionResponse(ChatSessionBase):
    id: int
    user_id: int
    created_at: datetime
    # Nested messages to load the full chat history at once
    messages: List[ChatMessageResponse] = []
    model_config = ConfigDict(from_attributes=True)
