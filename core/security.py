import bcrypt
from fastapi import Request, HTTPException, status, Depends
from sqlalchemy.orm import Session
from core.database import get_db
from core.models import User, RoleEnum


def hash_password(password: str) -> str:
    """Hashes a plain text password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plain text password against the stored hash."""
    return bcrypt.checkpw(
        plain_password.encode("utf-8"), hashed_password.encode("utf-8")
    )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Dependency to get the currently logged-in user from the session cookie."""
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        # Session exists but user was deleted
        request.session.clear()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User no longer exists",
        )
    return user


def get_current_staff(current_user: User = Depends(get_current_user)) -> User:
    """Dependency to ensure the user is at least staff."""
    # Both staff and admins can access staff routes
    if current_user.role not in [RoleEnum.staff, RoleEnum.admin]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not enough permissions",
        )
    return current_user


def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency to ensure the user is strictly an admin."""
    if current_user.role != RoleEnum.admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return current_user
