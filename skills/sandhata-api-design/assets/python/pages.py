"""Cursors for lists that stay right while rows are added and removed.

    after = Cursor.read(cursor, "invoices by newest", filters) if cursor else None
    where = "and (created_at, id) < (%s, %s)" if after else ""
    ... order by created_at desc, id desc limit <limit + 1>

If limit + 1 rows come back, there's a next page: drop the last row, and return
`Cursor(last.created_at, last.id).text("invoices by newest", filters)` of the last row that's left as
`next_cursor`. The text names the list and its order, so that a cursor of another list is refused.
"""

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from http import HTTPStatus
from typing import Self
from uuid import UUID

from .problems import ProblemError


def _fingerprint(name: str, filters: Mapping[str, str]) -> str:
    return sha256(json.dumps([name, sorted(filters.items())]).encode()).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class Cursor:
    """The place of the last row that was returned. It isn't a permission.

    Anyone can decode or change it, so the query must still filter by tenant. Keep the microseconds:
    with a rounded time, the next page skips or repeats rows.
    """

    created_at: datetime
    id: UUID

    def text(self, name: str, filters: Mapping[str, str]) -> str:
        """Encode it for the client, tied to this list, its order and its filters."""
        data = [_fingerprint(name, filters), self.created_at.isoformat(), str(self.id)]
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    @classmethod
    def read(cls, text: str, name: str, filters: Mapping[str, str]) -> Self:
        """Decode a cursor, or raise a 400 if it's broken or belongs to another list."""
        try:
            data = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))
            fingerprint, created_at, row_id = data
            found = cls(datetime.fromisoformat(created_at), UUID(row_id))
            if fingerprint == _fingerprint(name, filters) and found.created_at.tzinfo:
                return found
        except (ValueError, TypeError, AttributeError, RecursionError):
            pass
        raise ProblemError(
            HTTPStatus.BAD_REQUEST,
            "invalid-cursor",
            "This cursor can't be used here",
            "Start again without a cursor, and keep the filters the same on every page.",
        )
