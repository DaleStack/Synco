from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from core.database import get_db
from core.models import RoleEnum, User
from core.schemas import UserCreate, UserPasswordUpdate, UserUpdate
from core.security import get_current_admin, get_current_staff, hash_password, verify_password


router = APIRouter(prefix="/api/users", tags=["Users API"])

# --- User Management API Endpoints ---

@router.get("/list")
def api_users_list(
    page: int = 1,
    limit: int = 15,
    search: str = "",
    sort_col: str = "id",
    sort_asc: str = "true",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    """Server-side filtering, sorting, and pagination for the Users table."""
    query = db.query(User)

    if search:
        query = query.filter(User.username.ilike(f"%{search}%"))

    all_users = query.all()
    
    data = [
        {
            "id": u.id,
            "username": u.username,
            "role": u.role.value
        } for u in all_users
    ]

    # Execute dynamic sort
    is_asc = sort_asc.lower() == "true"
    if sort_col == "username":
        data.sort(key=lambda x: x["username"].lower(), reverse=not is_asc)
    elif sort_col == "role":
        data.sort(key=lambda x: x["role"].lower(), reverse=not is_asc)
    else:
        data.sort(key=lambda x: x["id"], reverse=not is_asc)

    # Slice for strict server pagination
    total_items = len(data)
    total_pages = max(1, (total_items + limit - 1) // limit)
    page = min(max(1, page), total_pages)
    
    start_idx = (page - 1) * limit
    paginated_data = data[start_idx : start_idx + limit]

    return {
        "items": paginated_data,
        "total": total_items,
        "page": page,
        "total_pages": total_pages,
        "limit": limit
    }

@router.post("")
def create_system_user(
    payload: UserCreate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    """Creates a new staff or admin account."""
    if db.query(User).filter(User.username.ilike(payload.username)).first():
        raise HTTPException(status_code=400, detail=f"Username '{payload.username}' is already taken.")
        
    role_enum = RoleEnum.admin if payload.role.lower() == "admin" else RoleEnum.staff
    
    new_user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=role_enum
    )
    
    db.add(new_user)
    db.commit()
    return {"status": "success", "message": "Account created successfully."}

@router.put("/{user_id}")
def update_system_user(
    user_id: int,
    payload: UserUpdate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    """Updates an existing user's username, role, and optionally their password."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
        
    # Check for username collision if they are changing their username
    if payload.username.lower() != user.username.lower():
        if db.query(User).filter(User.username.ilike(payload.username)).first():
            raise HTTPException(status_code=400, detail="Username is already taken.")
            
    user.username = payload.username
    user.role = RoleEnum.admin if payload.role.lower() == "admin" else RoleEnum.staff
    
    # Only update the password hash if a new password was typed in the edit form
    if payload.password and payload.password.strip():
        user.password_hash = hash_password(payload.password)
        
    db.commit()
    return {"status": "success", "message": "Account updated."}

@router.delete("/{user_id}")
def delete_system_user(
    user_id: int, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    """Deletes a user account. Prevents an admin from deleting their own account."""
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own active session account.")
        
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
        
    db.delete(user)
    db.commit()
    return {"status": "success", "message": "Account deleted."}


@router.put("/me/password")
def update_own_password(
    payload: UserPasswordUpdate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_staff)
):
    """Allows a logged-in user to change their own password."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect current password.")
        
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"status": "success", "message": "Password updated successfully."}
