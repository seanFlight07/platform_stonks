from unittest.mock import MagicMock, call, patch

import pytest

from scripts import seed

# Admin seed tests


def test_seed_admin_creates_admin(monkeypatch):
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("SEED_ADMIN_PWD", "test-password")

    with (
        patch.object(
            seed.db, "get_user_by_email", return_value=None
        ) as get_user,
        patch.object(
            seed.security,
            "hash_password",
            return_value="hashed-password",
        ) as hash_password,
        patch.object(
            seed.db, "create_user", return_value=True
        ) as create_user,
    ):
        seed.seed_admin()

        get_user.assert_called_once_with("admin@example.com")
        hash_password.assert_called_once_with("test-password")
        create_user.assert_called_once_with(
            "admin@example.com",
            "hashed-password",
            role="admin",
        )


def test_seed_admin_skips_existing_admin(monkeypatch):
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "admin@example.com")
    monkeypatch.delenv("SEED_ADMIN_PWD", raising=False)

    with (
        patch.object(
            seed.db,
            "get_user_by_email",
            return_value={"role": "admin", "active": True},
        ),
        patch.object(seed.db, "create_user") as create_user,
        patch.object(seed.security, "hash_password") as hash_password,
    ):
        seed.seed_admin()

        create_user.assert_not_called()
        hash_password.assert_not_called()


def test_seed_admin_rejects_non_admin(monkeypatch):
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "admin@example.com")

    with patch.object(
        seed.db,
        "get_user_by_email",
        return_value={"role": "user", "active": True},
    ), pytest.raises(ValueError, match="not an admin"):
        seed.seed_admin()


def test_seed_admin_rejects_disabled_admin(monkeypatch):
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "admin@example.com")

    with patch.object(
        seed.db,
        "get_user_by_email",
        return_value={"role": "admin", "active": False},
    ), pytest.raises(ValueError, match="disabled"):
        seed.seed_admin()


def test_seed_admin_missing_email(monkeypatch):
    monkeypatch.delenv("SEED_ADMIN_EMAIL", raising=False)

    with pytest.raises(
        ValueError, match="SEED_ADMIN_EMAIL is required"
    ):
        seed.seed_admin()


def test_seed_admin_missing_password(monkeypatch):
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "admin@example.com")
    monkeypatch.delenv("SEED_ADMIN_PWD", raising=False)

    with patch.object(
        seed.db, "get_user_by_email", return_value=None
    ), pytest.raises(
        ValueError, match="SEED_ADMIN_PWD is required"
    ):
        seed.seed_admin()


def test_seed_admin_creation_failure(monkeypatch):
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("SEED_ADMIN_PWD", "test-password")

    with (
        patch.object(
            seed.db, "get_user_by_email", return_value=None
        ),
        patch.object(
            seed.security,
            "hash_password",
            return_value="hashed-password",
        ),
        patch.object(
            seed.db, "create_user", return_value=False
        ),pytest.raises(
        RuntimeError, match="Failed to create admin account"
    )
    ):
        seed.seed_admin()


# Exchange seed tests


def test_seed_exchanges():
    connection = MagicMock()

    with patch.object(seed.db, "engine") as engine:
        engine.begin.return_value.__enter__.return_value = (
            connection
        )

        seed.seed_exchanges()

        engine.begin.assert_called_once()
        connection.execute.assert_called_once()

        query, parameters = connection.execute.call_args.args

        assert "INSERT INTO exchange" in str(query)
        assert "ON CONFLICT (exchange) DO NOTHING" in str(query)
        assert parameters == seed.SEED_EXCHANGES

        assert {
            exchange["exchange"] for exchange in parameters
        } == {"AX", "L", "ST"}


# Company seed tests


@pytest.fixture
def single_company(monkeypatch):
    monkeypatch.setattr(
        seed,
        "SEED_COMPANIES",
        [{"code": "BHP", "exchange": "AX"}],
    )


def test_seed_new_company(single_company):
    with (
        patch.object(
            seed.company_service.company_repository,
            "get_company",
            return_value=None,
        ),
        patch.object(
            seed.company_service,
            "onboard_company",
            return_value=({"detail": "Success"}, None),
        ) as onboard,
    ):
        seed.seed_companies()

        onboard.assert_called_once_with("BHP", "AX")


def test_seed_existing_company_with_prices(single_company):
    with (
        patch.object(
            seed.company_service.company_repository,
            "get_company",
            return_value={"code": "BHP", "exchange": "AX"},
        ),
        patch.object(
            seed.price_service,
            "get_prices",
            return_value=[{"close": 40.0}],
        ) as get_prices,
        patch.object(
            seed.company_service, "onboard_company"
        ) as onboard,
    ):
        seed.seed_companies()

        get_prices.assert_called_once_with("BHP")
        onboard.assert_not_called()


def test_seed_existing_company_without_prices(single_company):
    with (
        patch.object(
            seed.company_service.company_repository,
            "get_company",
            return_value={"code": "BHP", "exchange": "AX"},
        ),
        patch.object(
            seed.price_service, "get_prices", return_value=[]
        ),
        patch.object(
            seed.company_service,
            "onboard_company",
            return_value=({"detail": "Success"}, None),
        ) as onboard,
    ):
        seed.seed_companies()

        onboard.assert_called_once_with("BHP", "AX")


def test_seed_company_exchange_conflict(single_company):
    with (
        patch.object(
            seed.company_service.company_repository,
            "get_company",
            return_value={"code": "BHP", "exchange": "L"},
        ),
        patch.object(
            seed.company_service, "onboard_company"
        ) as onboard,
    ):
        with pytest.raises(
            RuntimeError, match="Company seeding failed for: BHP"
        ):
            seed.seed_companies()

        onboard.assert_not_called()


def test_seed_company_onboarding_error(single_company):
    with (
        patch.object(
            seed.company_service.company_repository,
            "get_company",
            return_value=None,
        ),
        patch.object(
            seed.company_service,
            "onboard_company",
            return_value=(None, "company_not_found"),
        ),pytest.raises(
        RuntimeError, match="Company seeding failed for: BHP"
    )
    ):
        seed.seed_companies()


def test_seed_company_unexpected_exception(single_company):
    with (
        patch.object(
            seed.company_service.company_repository,
            "get_company",
            return_value=None,
        ),
        patch.object(
            seed.company_service,
            "onboard_company",
            side_effect=ConnectionError("API unavailable"),
        ),pytest.raises(
        RuntimeError, match="Company seeding failed for: BHP"
    )
    ):
        seed.seed_companies()


def test_seed_companies_continues_after_failure(monkeypatch):
    monkeypatch.setattr(
        seed,
        "SEED_COMPANIES",
        [
            {"code": "BHP", "exchange": "AX"},
            {"code": "CBA", "exchange": "AX"},
        ],
    )

    with (
        patch.object(
            seed.company_service.company_repository,
            "get_company",
            return_value=None,
        ),
        patch.object(
            seed.company_service,
            "onboard_company",
            side_effect=[
                (None, "company_not_found"),
                ({"detail": "Success"}, None),
            ],
        ) as onboard,
    ):
        with pytest.raises(
            RuntimeError, match="Company seeding failed for: BHP"
        ):
            seed.seed_companies()

        assert onboard.call_args_list == [
            call("BHP", "AX"),
            call("CBA", "AX"),
        ]


# Main execution tests


def test_main_execution_order():
    manager = MagicMock()

    with (
        patch.object(seed, "seed_admin", manager.seed_admin),
        patch.object(
            seed, "seed_exchanges", manager.seed_exchanges
        ),
        patch.object(
            seed, "seed_companies", manager.seed_companies
        ),
    ):
        seed.main()

        assert manager.mock_calls == [
            call.seed_admin(),
            call.seed_exchanges(),
            call.seed_companies(),
        ]
