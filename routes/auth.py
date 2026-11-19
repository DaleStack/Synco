from fastapi import APIRouter, Request, Form, Depends
from fastapi.templating import Jinja2Templates
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from core.database import get_db
from core.models import User
from core.security import verify_password


router = APIRouter(tags=["Authentication"])
templates = Jinja2Templates(directory="templates")

# --- Public & Authentication Routes ---


@router.get("/")
async def landing_page(request: Request):
    return {
        "message": "Welcome to Synco Gym Management. Go to /login to access the system."
    }


@router.get("/login")
async def login_page(request: Request):
    if request.session.get("user_id"):
        if request.session.get("role") == "admin":
            return RedirectResponse(url="/admin/dashboard", status_code=303)
        return RedirectResponse(url="/chat", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html", context={})


@router.post("/login")
async def process_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.username == username).first()

    if not user or not verify_password(password, user.password_hash):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Invalid username or password"},
        )

    request.session["user_id"] = user.id
    request.session["role"] = user.role.value

    if user.role.value == "admin":
        return RedirectResponse(url="/admin/dashboard", status_code=303)
    return RedirectResponse(url="/chat", status_code=303)


@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)
