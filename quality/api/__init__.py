"""The API (/api/v1/): read-only access to the reports with a key, limited to what the key's owner may see.
One file per part:

- core.py: checking the key, answering in JSON, and reading the query string
- limit.py: how many requests a key may make in a minute
- shapes.py: how a branch, a person and a report look in the answers
- data.py: the data each endpoint gives (also used by the Claude (MCP) connection)
- endpoints.py: the URLs themselves
- docs.py: the OpenAPI description and the documentation page

Everything is imported here, so urls.py keeps writing `api.branches`."""
from .core import (
    TYPE_LABELS, MAX_LIMIT, ApiError, _jsonable, _json, _token, endpoint, _report_types, _as_date, _as_int,
    _report, _reports,
)
from .shapes import _grade, _user, _branch, _place, _counts, _eval_summary, _photo_url
from .data import data_branches, data_items, data_evaluations, data_evaluation, data_report, data_shifts, photo_for
from .endpoints import index, _scope, branches, items, evaluations, evaluation, report_view, shifts, photo
from .docs import openapi, openapi_spec, _base_url, docs
