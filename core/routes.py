from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

# Initialize router and point Jinja to the root templates directory
router = APIRouter()
templates = Jinja2Templates(directory="templates")

@router.get("/")
async def staff_chat_interface(request: Request):
    """Primary conversational interface for Staff."""
    return templates.TemplateResponse(
        request=request, 
        name="chat.html", 
        context={"role": "staff"}
    )

@router.get("/admin/dashboard")
async def admin_dashboard(request: Request):
    """Secured financial and analytics dashboard for the Admin."""
    return templates.TemplateResponse(
        request=request, 
        name="dashboard.html", 
        context={"role": "admin"}
    )