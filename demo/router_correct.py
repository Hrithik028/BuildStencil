from collections.abc import Mapping


DESTINATIONS = {"billing": "finance", "access": "it"}


def route_request(request: Mapping[str, object]) -> str:
    category = request.get("category")
    if not isinstance(category, str) or not category.strip():
        return "manual_review"
    return DESTINATIONS.get(category.strip().casefold(), "manual_review")
