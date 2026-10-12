from fastapi import FastAPI
from core.routes import router
from core.database import engine, Base
import core.models # Import models so Base knows about them

# Create all tables in the SQLite database
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Synco Gym Management System")
app.include_router(router)