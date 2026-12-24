"""Best-seat recommendations for one person or a group."""
from services import layout


def _runs(seats, size, aisles):
    """Every group of `size` neighbouring free seats that no aisle splits."""
    by_row = {}
    for seat in seats:
        by_row.setdefault(seat["row"], []).append(seat)
    for row in by_row.values():
        row.sort(key=lambda s: s["number"])
        for i in range(len(row) - size + 1):
            block = row[i:i + size]
            adjacent = all(b["number"] - a["number"] == 1 and a["number"] not in aisles
                           for a, b in zip(block, block[1:]))
            if adjacent:
                yield block


def _quality(block, geometry):
    scores = [layout.view_score(s["row"], s["number"], geometry) for s in block]
    # Reward the average view, but do not sacrifice the worst seat in the group.
    return 0.75 * sum(scores) / len(scores) + 0.25 * min(scores)


def best_seats(seats, geometry, size, budget=None, category=None, accessible=False):
    """Return (seat list, explanation).

    seats:    dicts with id, row, number, label, category, price, status
    budget:   most the customer will pay for all tickets together, in paise
    Accessible seats are only offered when asked for.
    """
    free = [s for s in seats if s["status"] in ("available", "selected")
            and (s["category"] == "Accessible") == bool(accessible)
            and (not category or accessible or s["category"] == category)]
    aisles = set(geometry["aisles"])

    def affordable(block):
        return budget is None or sum(s["price"] for s in block) <= budget

    options = [b for b in _runs(free, size, aisles) if affordable(b)]
    if options:
        best = max(options, key=lambda b: _quality(b, geometry))
        return best, f"{size} together in row {best[0]['label'][0]}" if size > 1 else "Best single view"

    # No single row fits: split the group into two blocks, as close as possible.
    for first in range(size - 1, (size - 1) // 2, -1):
        pairs = []
        big = sorted(_runs(free, first, aisles), key=lambda b: -_quality(b, geometry))[:25]
        for a in big:
            taken = {s["id"] for s in a}
            for b in _runs(free, size - first, aisles):
                if taken.isdisjoint(s["id"] for s in b) and affordable(a + b):
                    gap = abs(a[0]["row"] - b[0]["row"]) * 2 + abs(
                        sum(s["number"] for s in a) / len(a) - sum(s["number"] for s in b) / len(b))
                    pairs.append((_quality(a + b, geometry) - 6 * gap, a + b))
        if pairs:
            return max(pairs, key=lambda p: p[0])[1], f"Split {first} + {size - first}, close together"
    return [], "No seats match that group size, category and budget."
