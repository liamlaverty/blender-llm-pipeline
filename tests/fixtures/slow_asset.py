"""Asset whose build() never returns — the timeout must kill it."""

PALETTE = {
    "Body": (0.5, 0.5, 0.5, 1.0),
}


def build(palette):
    while True:
        pass
