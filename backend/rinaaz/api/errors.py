"""Request-validation errors in plain words: {"detail": "<first problem>", "errors": [{field, message}]}.
The submitted input is never echoed back."""
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

_FIXED = {
    "missing": "is required",
    "int_parsing": "must be a valid whole number", "int_type": "must be a valid whole number",
    "int_from_float": "must be a valid whole number",
    "decimal_parsing": "must be a valid number", "decimal_type": "must be a valid number",
    "float_parsing": "must be a valid number", "float_type": "must be a valid number",
    "finite_number": "must be a valid number", "decimal_max_digits": "has too many digits",
    "decimal_max_places": "has too many decimal places", "decimal_whole_digits": "has too many digits",
    "date_parsing": "must be a valid date (YYYY-MM-DD)", "date_type": "must be a valid date (YYYY-MM-DD)",
    "date_from_datetime_parsing": "must be a valid date (YYYY-MM-DD)",
    "date_from_datetime_inexact": "must be a valid date (YYYY-MM-DD)",
    "string_type": "must be text", "bool_parsing": "must be true or false", "bool_type": "must be true or false",
    "extra_forbidden": "is not allowed", "literal_error": "is not an allowed value",
    "json_invalid": "request body is not valid JSON", "model_attributes_type": "must be an object",
    "dict_type": "must be an object",
}
_BOUNDS = {"greater_than": ("must be greater than", "gt"), "greater_than_equal": ("must be at least", "ge"),
           "less_than": ("must be less than", "lt"), "less_than_equal": ("must be at most", "le")}


def _plural(n) -> str:
    return "character" if n == 1 else "characters"


def _message(err: dict) -> str:
    kind, ctx = err.get("type", ""), err.get("ctx") or {}
    if kind in _FIXED:
        return _FIXED[kind]
    if kind in _BOUNDS:
        text, key = _BOUNDS[kind]
        return f"{text} {ctx.get(key)}"
    if kind == "string_too_short":
        return f"must be at least {ctx.get('min_length')} {_plural(ctx.get('min_length'))}"
    if kind == "string_too_long":
        return f"must be at most {ctx.get('max_length')} {_plural(ctx.get('max_length'))}"
    return "is invalid"


def _field(loc) -> str:
    names = [p for p in loc if isinstance(p, str) and p not in ("body", "query", "path", "header", "cookie")]
    return names[-1] if names else "body"


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{"field": _field(e.get("loc", ())), "message": _message(e)} for e in exc.errors()]
    first = errors[0] if errors else {"field": "body", "message": "is invalid"}
    return JSONResponse({"detail": f"{first['field']}: {first['message']}", "errors": errors}, status_code=422)
