from fastapi import APIRouter
from . import (
    auth,
    pages,
    api_chat,
    api_members,
    api_users,
    api_subscriptions,
    api_system,
    api_admin,
)

# This is the api_router you are importing in main.py
api_router = APIRouter()

# It bundles all your individual files into one master router
api_router.include_router(auth.router)
api_router.include_router(pages.router)
api_router.include_router(api_chat.router)
api_router.include_router(api_members.router)
api_router.include_router(api_users.router)
api_router.include_router(api_subscriptions.router)
api_router.include_router(api_system.router)
api_router.include_router(api_admin.router)
