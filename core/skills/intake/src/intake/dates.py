"""Inclusive day ranges for --from/--to."""

from datetime import date, timedelta


class DateRangeError(ValueError):
    pass


def parse_day(day_text: str, flag: str) -> date:
    try:
        return date.fromisoformat(day_text)
    except ValueError as error:
        raise DateRangeError(f"{flag} must be a date as YYYY-MM-DD, got {day_text!r}") from error


def parse_day_range(from_text: str, to_text: str) -> list[date]:
    first_day = parse_day(from_text, "--from")
    last_day = parse_day(to_text, "--to")
    if last_day < first_day:
        raise DateRangeError(f"--to {last_day} is before --from {first_day}")
    day_count = (last_day - first_day).days + 1
    return [first_day + timedelta(days=offset) for offset in range(day_count)]
