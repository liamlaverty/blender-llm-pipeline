"""Asset whose build() tries to exit Blender — the run must still be recorded as a build error."""

PALETTE = {
    "Body": (0.5, 0.5, 0.5, 1.0),
}


def build(palette):
    raise SystemExit("asset tried to exit")
