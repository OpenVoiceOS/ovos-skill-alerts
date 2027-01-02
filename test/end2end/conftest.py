import os

# ovos-skill-alerts is the heaviest skill in the fleet (~35 intents). Under coverage
# instrumentation on 2-core CI runners its MiniCroft training exceeds the 180s
# ovoscope trained-wait default (times out at 180, verified green at 300), so raise
# the ceiling here per the ovoscope heavy-skill convention. The multilang fixture
# sets its own higher 480 explicitly and still wins.
os.environ.setdefault("OVOSCOPE_TRAINED_TIMEOUT", "300")


def pytest_collection_modifyitems(items):
    """Put the golden and negative rows of one language together, so that the
    engine of each language boots once."""
    rows = [i for i, item in enumerate(items) if item.name.startswith(
        ("test_golden_row_routes_to_its_intent[",
         "test_negative_row_reaches_no_intent_of_the_skill["))]
    by_lang = sorted((items[i] for i in rows), key=lambda item: item.callspec.params["row"]["lang"])
    for i, item in zip(rows, by_lang):
        items[i] = item
