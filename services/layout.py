"""Auditorium geometry, in metres.

The same numbers drive the Three.js room, the angle preview and the
best-seat recommendation, so what the customer sees is what is scored.
The screen stands at z = 0 and rows recede along +z.
"""
import math

SEAT_PITCH = 0.78        # centre-to-centre distance between neighbours
ROW_PITCH = 1.30
ROW_RISE = 0.34          # each row is this much higher than the one in front
FIRST_ROW_Z = 6.5
AISLE = 1.30
EYE_HEIGHT = 1.12
SCREEN_ASPECT = 2.2


def aisles_after(seats_per_row):
    """Seat numbers followed by a walking aisle (two aisles, or one if narrow)."""
    if seats_per_row < 8:
        return [seats_per_row // 2]
    side = max(2, round(seats_per_row / 5))
    return [side, seats_per_row - side]


def room(row_count, seats_per_row):
    aisles = aisles_after(seats_per_row)
    seating_width = seats_per_row * SEAT_PITCH + len(aisles) * AISLE
    screen_width = max(8.0, seating_width * 0.88)
    screen_height = screen_width / SCREEN_ASPECT
    return {
        "rows": row_count, "seats_per_row": seats_per_row, "aisles": aisles,
        "seat_pitch": SEAT_PITCH, "row_pitch": ROW_PITCH, "row_rise": ROW_RISE,
        "first_row_z": FIRST_ROW_Z, "aisle": AISLE, "eye_height": EYE_HEIGHT,
        "screen_width": screen_width, "screen_height": screen_height,
        "screen_y": 1.3 + screen_height / 2,           # centre of the screen
        "width": seating_width + 2 * AISLE + 0.6,
        "depth": FIRST_ROW_Z + row_count * ROW_PITCH + 2.2,
    }


def seat_position(row_index, number, seats_per_row):
    """(x, floor_y, z) of a seat."""
    aisles = aisles_after(seats_per_row)
    width = seats_per_row * SEAT_PITCH + len(aisles) * AISLE
    x = -width / 2 + (number - 0.5) * SEAT_PITCH + AISLE * sum(number > a for a in aisles)
    return x, row_index * ROW_RISE, FIRST_ROW_Z + row_index * ROW_PITCH


def viewing_angles(row_index, number, geometry):
    x, floor_y, z = seat_position(row_index, number, geometry["seats_per_row"])
    half = geometry["screen_width"] / 2
    off_axis = math.degrees(math.atan2(abs(x), z))
    fills = math.degrees(math.atan2(half - x, z) + math.atan2(half + x, z))
    vertical = math.degrees(math.atan2(geometry["screen_y"] - (floor_y + EYE_HEIGHT), z))
    return {"off_axis": off_axis, "fills": fills, "vertical": vertical,
            "distance": math.hypot(x, z)}


def view_score(row_index, number, geometry):
    """0-100 comfort score.

    Horizontal: sitting off to the side costs up to 35 points.
    Distance:   a screen filling about 45 degrees of vision is ideal (up to 40).
    Vertical:   looking up more than a few degrees strains the neck (up to 25).
    """
    a = viewing_angles(row_index, number, geometry)
    horizontal = 35 * min(1, a["off_axis"] / 40)
    distance = 40 * min(1, abs(a["fills"] - 45) / 45)
    vertical = 25 * min(1, max(0, abs(a["vertical"]) - 3) / 22)
    return round(100 - horizontal - distance - vertical)


def default_category(row_index, number, row_count, seats_per_row):
    """Front 30% Silver, back 20% Premium, the rest Gold, with two accessible
    seats at each end of the level front row."""
    if row_index == 0 and (number <= 2 or number > seats_per_row - 2):
        return "Accessible"
    if row_index < round(row_count * 0.3):
        return "Silver"
    if row_index >= row_count - max(1, round(row_count * 0.2)):
        return "Premium"
    return "Gold"


def build_seats(row_count, seats_per_row):
    return [(r, n, f"{chr(65 + r)}{n}", default_category(r, n, row_count, seats_per_row))
            for r in range(row_count) for n in range(1, seats_per_row + 1)]
