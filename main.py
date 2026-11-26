from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from core.database import engine, Base
from routes import api_router
from core.background import start_scheduler, shutdown_scheduler
from core.admin import setup_admin

# Create all tables in the database
Base.metadata.create_all(bind=engine)

templates = Jinja2Templates(directory="templates")

ERROR_TITLES = {
    400: "Bad Request",
    401: "Unauthorized",
    403: "Access Denied",
    404: "Page Not Found",
    405: "Method Not Allowed",
    500: "Internal Server Error",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Start the background scheduler for midnight tasks
    start_scheduler()
    yield
    # Shutdown: Stop the scheduler gracefully
    shutdown_scheduler()


app = FastAPI(title="Synco Gym Management System", lifespan=lifespan)

# Session middleware for cookie-based authentication
app.add_middleware(
    SessionMiddleware,
    secret_key="synco-super-secret-capstone-key",  # Replace with an environment variable in production
    max_age=86400 * 7,  # 7 days in seconds
)


# Global HTTP Exception Handler (404, 403, 401, etc.)
@app.exception_handler(StarletteHTTPException)
async def global_http_exception_handler(request: Request, exc: StarletteHTTPException):
    accept = request.headers.get("accept", "")
    if request.url.path.startswith("/api") or "application/json" in accept:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )

    title = ERROR_TITLES.get(exc.status_code, "Error")
    default_msg = (
        f"The route '{request.url.path}' does not exist."
        if exc.status_code == 404
        else str(exc.detail)
    )
    detail = default_msg if exc.detail == "Not Found" else str(exc.detail)

    return templates.TemplateResponse(
        request=request,
        name="error.html",
        context={
            "status_code": exc.status_code,
            "title": title,
            "detail": detail,
            "path": request.url.path,
        },
        status_code=exc.status_code,
    )


# Global Fallback Handler for Unhandled 500 Errors
@app.exception_handler(Exception)
async def global_unexpected_exception_handler(request: Request, exc: Exception):
    accept = request.headers.get("accept", "")
    if request.url.path.startswith("/api") or "application/json" in accept:
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred."},
        )

    return templates.TemplateResponse(
        request=request,
        name="error.html",
        context={
            "status_code": 500,
            "title": "Internal Server Error",
            "detail": "Something went wrong on our end. Please try again.",
            "path": request.url.path,
        },
        status_code=500,
    )


# Include application routes
app.include_router(api_router)

# Initialize the SQLAdmin dashboard
setup_admin(app, engine)