from fastapi import APIRouter

from app.modules.assistant.router import router as assistant_router
from app.modules.audio.router import router as audio_router
from app.modules.auth.router import router as auth_router
from app.modules.families.router import router as families_router
from app.modules.invitations.router import (
    global_invitations_router,
    router as invitations_router,
)
from app.modules.recipes.router import router as recipes_router
from app.modules.users.router import router as users_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(families_router)
api_router.include_router(invitations_router)
api_router.include_router(global_invitations_router)
api_router.include_router(recipes_router)
api_router.include_router(audio_router)
api_router.include_router(assistant_router)
