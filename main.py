from contextlib import asynccontextmanager
from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware
from core.database import engine, Base
import core.models  # Import models so Base knows about them
from routes import api_router
from core.background import start_scheduler, shutdown_scheduler
from core.admin import setup_admin

# Create all tables in the SQLite database
Base.metadata.create_all(bind=engine)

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

# Include application routes
app.include_router(api_router)

# Initialize the SQLAdmin dashboard
setup_admin(app, engine)