# ds-project-5

DS Project 5 - Public repository with tracked engineering issues.

## CI and Integration Tests

GitHub Actions (`.github/workflows/ci.yml`) runs syntax checks and the test suite on every push and pull request.

## Run Tests Locally

```bash
python -m compileall -q .
python -m unittest -v
```

## Permissions and monitoring

Pass a server-owned mapping of authenticated identities to roles to ItemService.
Supply actor from the trusted authentication layer on each call. Viewers can read,
editors can also create, and admins can also delete. Unknown identities are denied.
Enable INFO on items.audit and capture actor, action, target, outcome and timestamp
from the log record. Use health() for liveness and readiness() for store readiness.

## Local coverage

Run from the repository root. Set the GitHub repository variable COVERAGE_MIN
to override the default minimum of 85 percent.

```sh
python -m pip install coverage==7.18.0
python -m coverage run --source=. --omit='test_*.py' -m unittest -v
python -m coverage report -m --fail-under=85
```
