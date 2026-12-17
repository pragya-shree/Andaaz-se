from collections.abc import Generator
from datetime import timedelta, timezone
import hashlib
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import SessionLocal, create_engine_from_url, get_db, init_db, utc_now
from app.models import (
    Family,
    FamilyMembership,
    FamilyRole,
    Ingredient,
    IngredientCertainty,
    Invitation,
    InvitationStatus,
    Recipe,
    RecipeInstruction,
    RecipeStatus,
    User,
)


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_andaaz_se.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        test_engine.dispose()


def _create_seed_family(session: Session) -> tuple[User, Family]:
    owner = User(
        name="Kamla Mehta",
        email="kamla@example.com",
        preferred_language="Hindi",
    )
    session.add(owner)
    session.flush()

    family = Family(
        family_name="Mehta Parivaar Kitchen",
        owner_id=owner.user_id,
    )
    session.add(family)
    session.flush()

    membership = FamilyMembership(
        family_id=family.family_id,
        user_id=owner.user_id,
        role=FamilyRole.OWNER,
        relation="Grandmother",
    )
    session.add(membership)
    session.commit()
    return owner, family


def test_sqlite_foreign_keys_enabled_and_utc_timestamps(db_session: Session) -> None:
    fk_pragma = db_session.execute(text("PRAGMA foreign_keys")).scalar_one()
    assert fk_pragma == 1

    owner, family = _create_seed_family(db_session)
    db_session.refresh(owner)
    db_session.refresh(family)

    assert owner.created_at.tzinfo == timezone.utc
    assert owner.updated_at.tzinfo == timezone.utc
    assert family.created_at.tzinfo == timezone.utc


def test_unique_family_membership_enforced(db_session: Session) -> None:
    owner, family = _create_seed_family(db_session)

    duplicate = FamilyMembership(
        family_id=family.family_id,
        user_id=owner.user_id,
        role=FamilyRole.MEMBER,
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_invitation_stores_hashes_and_default_expiry(db_session: Session) -> None:
    owner, family = _create_seed_family(db_session)

    code_hash = hashlib.sha256(b"RAW-SECRET-CODE").hexdigest()
    token_hash = hashlib.sha256(b"RAW-SECRET-TOKEN").hexdigest()

    before = utc_now()
    invitation = Invitation(
        family_id=family.family_id,
        code_hash=code_hash,
        token_hash=token_hash,
        status=InvitationStatus.PENDING,
        created_by=owner.user_id,
    )
    db_session.add(invitation)
    db_session.commit()
    db_session.refresh(invitation)

    assert invitation.code_hash == code_hash
    assert invitation.token_hash == token_hash
    assert invitation.expires_at.tzinfo == timezone.utc
    assert invitation.expires_at >= before + timedelta(days=6, hours=23)


def test_recipe_requires_valid_family(db_session: Session) -> None:
    owner, _ = _create_seed_family(db_session)

    orphan_recipe = Recipe(
        family_id="non-existent-family-id",
        contributor_id=owner.user_id,
        title="Orphan Dish",
        status=RecipeStatus.DRAFT,
    )
    db_session.add(orphan_recipe)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_recipe_ingredients_and_ordered_instructions_cascade(db_session: Session) -> None:
    owner, family = _create_seed_family(db_session)

    recipe = Recipe(
        family_id=family.family_id,
        contributor_id=owner.user_id,
        title="Dadi's Kali Dal",
        original_language="Hindi",
        original_transcript="Thoda sa namak aur andaaz se makkhan daalna.",
        status=RecipeStatus.DRAFT,
        ingredients=[
            Ingredient(
                name="White Butter",
                quantity="andaaz se",
                original_phrase="andaaz se makkhan",
                certainty=IngredientCertainty.EXPLICIT,
                display_order=1,
            ),
            Ingredient(
                name="Salt",
                quantity="thoda sa",
                original_phrase="thoda sa namak",
                certainty=IngredientCertainty.INFERRED,
                display_order=0,
            ),
        ],
        instructions=[
            RecipeInstruction(step_number=2, instruction="Simmer on low heat."),
            RecipeInstruction(step_number=1, instruction="Soak urad dal overnight."),
        ],
    )
    db_session.add(recipe)
    db_session.commit()
    db_session.expire_all()

    loaded = db_session.get(Recipe, recipe.recipe_id)
    assert loaded is not None
    assert [ing.name for ing in loaded.ingredients] == ["Salt", "White Butter"]
    assert loaded.ingredients[0].quantity == "thoda sa"
    assert loaded.ingredients[0].certainty == IngredientCertainty.INFERRED
    assert [step.step_number for step in loaded.instructions] == [1, 2]

    db_session.delete(loaded)
    db_session.commit()

    assert db_session.query(Ingredient).count() == 0
    assert db_session.query(RecipeInstruction).count() == 0


def test_duplicate_instruction_step_number_rejected(db_session: Session) -> None:
    owner, family = _create_seed_family(db_session)

    recipe = Recipe(
        family_id=family.family_id,
        contributor_id=owner.user_id,
        title="Duplicate Step Test",
        instructions=[
            RecipeInstruction(step_number=1, instruction="First step"),
            RecipeInstruction(step_number=1, instruction="Conflicting step"),
        ],
    )
    db_session.add(recipe)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_get_db_rolls_back_on_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "session_rollback.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    monkeypatch.setattr("app.core.database.SessionLocal", testing_session_local)

    gen = get_db()
    session = next(gen)
    session.add(User(name="Temp", email="temp@example.com"))
    with pytest.raises(RuntimeError):
        gen.throw(RuntimeError("simulated error"))

    with testing_session_local() as verify_session:
        assert verify_session.query(User).count() == 0
    assert SessionLocal is not None
    test_engine.dispose()
