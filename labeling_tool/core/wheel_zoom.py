"""How far one wheel event zooms, for a mouse wheel and for a trackpad."""

from __future__ import annotations

NOTCH = 120     # angleDelta of one notch of an ordinary mouse wheel


def wheel_zoom_factor(angle_dx: int, angle_dy: int, step: float) -> float | None:
    """Zoom factor for a wheel event with this angleDelta, None for no zoom.

    A mouse wheel sends one event of +-120 (or a multiple) per notch and
    zooms by `step`, as it always did. A trackpad sends dozens of events
    with a few units each: taking each as a full notch made a short swipe
    zoom all the way, so a small delta zooms by its share of a notch.
    Events without vertical movement (the begin / end of a trackpad gesture,
    a sideways scroll) and mostly sideways swipes do not zoom at all.
    """
    if angle_dy == 0 or abs(angle_dx) > abs(angle_dy):
        return None
    share = max(-NOTCH, min(NOTCH, angle_dy)) / NOTCH
    return step ** share
