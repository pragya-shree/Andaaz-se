"""Domain business logic for authenticated user profile updates."""

from sqlalchemy.orm import Session

from app.models.domain import User
from app.repositories.interfaces import UserRepository
from app.schemas.user import UserUpdate


class UserService:
    def __init__(self, users: UserRepository, db: Session) -> None:
        self._users = users
        self._db = db

    def update_profile(self, user: User, payload: UserUpdate) -> User:
        fields_set = payload.model_fields_set
        changed = False

        if "name" in fields_set and payload.name is not None:
            user.name = payload.name
            changed = True

        if "preferred_language" in fields_set and payload.preferred_language is not None:
            user.preferred_language = payload.preferred_language
            changed = True

        if changed:
            self._users.update(user)
            self._db.commit()
            self._db.refresh(user)

        return user
