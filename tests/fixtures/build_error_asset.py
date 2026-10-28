"""Asset whose build() raises — used to verify non-zero exit code and traceback output."""

PALETTE = {
    "Body": (0.5, 0.5, 0.8, 1.0),
}


def build(palette):
    raise RuntimeError("build() intentionally failed for testing purposes")
