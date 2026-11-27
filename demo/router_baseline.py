from collections.abc import Mapping


def route_request(request: Mapping[str, object]) -> str:
    return "manual_review"
