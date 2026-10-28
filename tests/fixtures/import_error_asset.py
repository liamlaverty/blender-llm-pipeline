"""Asset that raises at import time — used to verify ContractError on load failure."""
raise ImportError("This asset is intentionally broken at import for testing purposes")
