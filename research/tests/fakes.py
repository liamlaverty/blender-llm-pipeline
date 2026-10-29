"""A fake Anthropic SDK: scripted responses and errors, recorded requests. No network."""

import json
import types


class APIStatusError(Exception):
    """Shaped like anthropic.APIStatusError: a status code, response headers and the error body."""

    def __init__(self, status_code, headers=None, error_type=None):
        super().__init__("status {}".format(status_code))
        self.status_code = status_code
        self.response = types.SimpleNamespace(headers=headers or {})
        self.body = {"type": "error", "error": {"type": error_type, "message": "…"}} if error_type else None


class APIConnectionError(Exception):
    pass


class APITimeoutError(APIConnectionError):
    pass


class TransportError(Exception):
    """Shaped like httpx's base transport error."""


class RemoteProtocolError(TransportError):
    """A connection dropped mid-stream; it escapes the SDK unwrapped."""


def message(text=None, stop_reason="end_turn", model="claude-opus-5-5", plan="a plan", source=None,
            input_tokens=1000, output_tokens=500, cache_read=0, cache_write=0):
    """A final message. ``source`` builds the rewriter's JSON; ``text`` overrides it verbatim."""
    if text is None:
        text = json.dumps({"plan": plan, "source": source or ""})
    usage = types.SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                                  cache_read_input_tokens=cache_read, cache_creation_input_tokens=cache_write)
    content = [types.SimpleNamespace(type="thinking", thinking="summary of thinking"),
               types.SimpleNamespace(type="text", text=text)]
    return types.SimpleNamespace(model=model, stop_reason=stop_reason, usage=usage, content=content)


class _Stream:
    def __init__(self, final):
        self._final = final

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self._final


class FakeSDK:
    """``sdk.beta.messages.stream(**request)``: pops the next scripted message or raises the next error."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.beta = self
        self.messages = self

    def stream(self, **request):
        self.requests.append(request)
        if not self.script:
            raise AssertionError("the fake SDK ran out of scripted responses")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return _Stream(item)
