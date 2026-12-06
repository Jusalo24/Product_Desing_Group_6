"""Provision the designated account and assign recipes created before ownership."""

from getpass import getpass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import models
from app.auth import hash_password, normalize_email
from app.config import settings
from app.database import (
    Base,
    SessionLocal,
    engine,
    ensure_account_columns,
    ensure_recipe_source_columns,
)


def assign_legacy_recipes(db: Session, owner_id: int) -> None:
    db.execute(
        update(models.Recipe)
        .where(models.Recipe.owner_id.is_(None))
        .values(owner_id=owner_id)
    )
    db.execute(
        update(models.RecipeSource)
        .where(
            models.RecipeSource.owner_id.is_(None),
            models.RecipeSource.recipe_id.in_(
                select(models.Recipe.id).where(models.Recipe.owner_id == owner_id)
            ),
        )
        .values(owner_id=owner_id)
    )


def main() -> None:
    email = settings.legacy_owner_email
    if not email:
        raise RuntimeError("Set LEGACY_OWNER_EMAIL before bootstrapping the legacy owner.")

    Base.metadata.create_all(bind=engine)
    ensure_recipe_source_columns(engine)
    ensure_account_columns(engine)

    with SessionLocal() as db:
        user = db.scalar(
            select(models.User).where(models.User.email == normalize_email(email))
        )
        if user is None:
            user = models.User(
                account_type="registered",
                email=normalize_email(email),
            )
            db.add(user)
            db.flush()
        elif user.account_type != "registered":
            raise RuntimeError("The configured legacy owner email belongs to a guest account.")

        if user.password_hash is None:
            password = getpass("Legacy owner password (12+ characters): ")
            confirmation = getpass("Confirm password: ")
            if len(password) < 12:
                raise ValueError("Password must contain at least 12 characters.")
            if password != confirmation:
                raise ValueError("Passwords do not match.")
            user.password_hash = hash_password(password)

        assign_legacy_recipes(db, user.id)
        db.commit()
        print(f"Assigned legacy recipes to {user.email}.")


if __name__ == "__main__":
    main()
