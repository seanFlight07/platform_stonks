import logging
import os
from datetime import time

from dotenv import load_dotenv
from utils import db, security
from sqlalchemy import text

from web.services import company_service, price_service

load_dotenv()

logger = logging.getLogger(__name__)

SEED_EXCHANGES = [
    {
        "exchange": "AX",
        "name": "Australian Securities Exchange",
        "timezone": "Australia/Sydney",
        "blackout_start": time(8, 30),
        "blackout_end": time(18, 0),
    },
    {
        "exchange": "L",
        "name": "London Stock Exchange",
        "timezone": "Europe/London",
        "blackout_start": time(7, 0),
        "blackout_end": time(17, 30),
    },
    {
        "exchange": "ST",
        "name": "Stockholm Stock Exchange",
        "timezone": "Europe/Stockholm",
        "blackout_start": time(8, 0),
        "blackout_end": time(18, 30),
    },
]

SEED_COMPANIES = [
    # Australia
    {"code": "BHP", "exchange": "AX"},
    {"code": "CBA", "exchange": "AX"},
    {"code": "WES", "exchange": "AX"},
    {"code": "WAA", "exchange": "AX"},

    # United Kingdom
    {"code": "SHEL", "exchange": "L"},
    {"code": "BARC", "exchange": "L"},

    # Sweden
    {"code": "VOLV-B", "exchange": "ST"},
    {"code": "ERIC-B", "exchange": "ST"},
]

def seed_admin():
    email = os.getenv("SEED_ADMIN_EMAIL")
    password = os.getenv("SEED_ADMIN_PWD")

    if not email:
        raise ValueError("SEED_ADMIN_EMAIL is required")

    existing_user = db.get_user_by_email(email)

    if existing_user:
        if existing_user["role"] != "admin":
            raise ValueError(
                "Seed account exists but is not an admin"
            )

        if not existing_user["active"]:
            raise ValueError("Seed admin account is disabled")

        logger.info("Admin account already exists")
        return

    if not password:
        raise ValueError("SEED_ADMIN_PASSWORD is required")

    password_hash = security.hash_password(password)

    created = db.create_user(
        email,
        password_hash,
        role="admin",
    )

    if not created:
        raise RuntimeError("Failed to create admin account")

    logger.info("Admin account successfully created")


def seed_exchanges():
    query = text("""
        INSERT INTO exchange (
            exchange,
            name,
            timezone,
            blackout_start,
            blackout_end
        )
        VALUES (
            :exchange,
            :name,
            :timezone,
            :blackout_start,
            :blackout_end
        )
        ON CONFLICT (exchange) DO NOTHING
    """)

    with db.engine.begin() as connection:
        connection.execute(query, SEED_EXCHANGES)

    logger.info("Exchange seeding completed")


def seed_companies():
    failed = []

    for company in SEED_COMPANIES:
        code = company["code"]
        exchange = company["exchange"]

        existing = company_service.company_repository.get_company(code)

        if existing:
            if existing["exchange"] != exchange:
                logger.error("Exchange conflict for %s", code)
                failed.append(code)
                continue

            if price_service.get_prices(code):
                logger.info("Company %s already seeded", code)
                continue

        logger.info("Seeding company %s.%s", code, exchange)

        try:
            _, error = company_service.onboard_company(
                code,
                exchange,
            )

            if error:
                logger.error("Failed to seed %s: %s", code, error)
                failed.append(code)
                continue

            logger.info("Company %s successfully seeded", code)

        except Exception:
            logger.exception("Failed to seed company %s", code)
            failed.append(code)

    if failed:
        raise RuntimeError(
            f"Company seeding failed for: {', '.join(failed)}"
        )

    logger.info("Company seeding completed")
def main():
    logger.info("Starting database seed")

    seed_admin()
    seed_exchanges()
    seed_companies()

    logger.info("Database seed completed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
