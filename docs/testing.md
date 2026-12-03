# Testing

The tests need no network and no Home Assistant instance. API answers come
from real, shortened answers in `tests/fixtures/` (see the README there).

## Local setup

CI tests two Home Assistant versions: the declared minimum (`hacs.json`,
currently 2026.3) and the latest release. Each needs its own virtual
environment, because the test packages differ.

Latest Home Assistant, with Home Assistant's own test package:

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements-test.txt
```

Minimum version, with the older community test package (never install both
packages into one environment, their fixtures overlap):

```bash
python3.14 -m venv venv-ha2026.3
venv-ha2026.3/bin/pip install "homeassistant>=2026.3.0,<2026.4.0" \
  "pytest-homeassistant-custom-component>=0.13" pytest-cov
```

The tests import the test package through `tests/ha_testing.py`, which picks
whichever is installed.

## Running the checks

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy
.venv/bin/pytest --cov --cov-report=term-missing
venv-ha2026.3/bin/pytest --cov --cov-report=term-missing
```

Coverage must stay at or above the floor in `pyproject.toml` (`fail_under`).

## On a live instance

Copy `custom_components/gruenstromindex` into `/config/custom_components/` of
a test instance, restart Home Assistant and add the integration. Enable debug
logging on the entry to see each fetch, the token handling and the stored
forecast.
