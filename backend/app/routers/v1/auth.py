"""Current user endpoint for the v1 API."""

from fastapi import APIRouter, Depends

from app import models, schemas
from app.deps import get_current_user

router = APIRouter()


@router.get("/me", response_model=schemas.UserOut)
def me(user: models.User = Depends(get_current_user)) -> models.User:
    """Return the authenticated user."""
    return user
