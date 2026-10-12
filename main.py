from fastapi import FastAPI
from core.routes import router

app = FastAPI(title="Synco Gym Management System")

# Include the routes defined in core/routes.py
app.include_router(router)

# Optional: Add any startup/shutdown lifespan events here later