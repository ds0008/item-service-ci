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

## Conditional updates

Each new item starts at `version=1`. Pass the version you read as
`expected_version` to `update_item` or to `handle` for PUT and PATCH.
Every successful update increments the version, including unconditional
updates that omit this argument. A stale update leaves the item unchanged,
records a conflict and raises `VersionConflict`. The handler returns HTTP 409
with `{"error": "version_conflict"}`. Read the item again before reconciling
changes. The check applies within one in-memory service instance.

## Local coverage

Run from the repository root. Set the GitHub repository variable COVERAGE_MIN
to override the default minimum of 85 percent.

```sh
python -m pip install coverage==7.18.0
python -m coverage run --source=. --omit='test_*.py' -m unittest -v
python -m coverage report -m --fail-under=85
```

## Recoverable deletion and listing

Deletion is permanent by default. Admins can use
`delete_item("b", actor="admin", soft_delete=True)` or pass `soft_delete=True`
to DELETE to reserve the ID and record a UTC `deleted_at`. Ordinary reads and
updates treat that item as missing. Only admins can list it with
`include_deleted=True` or recover it with `restore_item("b", actor="admin")`.
Both transitions increment the version and record an audit event. A permanent
delete also removes a reserved item and cannot be undone.

```python
page = svc.list_items(actor="viewer", prefix="book", limit=10)
if page:
    following = svc.list_items(actor="viewer", prefix="book", limit=10, cursor=page[-1]["id"])
```

Collection GET accepts the same listing options. Results remain a list ordered
by string ID. The cursor is an exclusive ID boundary, even if that ID has since
been removed. Each page reads current data. The case-insensitive name prefix
and visibility filters apply before the positive integer limit. Omit the limit
to return all matching items.
