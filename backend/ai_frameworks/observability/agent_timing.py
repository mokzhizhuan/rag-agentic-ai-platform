"""Monotonic, operation-local measurements; never includes arguments or outputs."""
from time import monotonic


def elapsed_ms(start, clock=monotonic):
    return round(max(0.0, (clock() - start) * 1000), 2)


class ToolMeasurement:
    """Wrap the actual callable, not the planning/reservation boundary."""
    def __init__(self, tool, clock=monotonic):
        self.tool = tool
        self.clock = clock
        self.duration = None
        self.returned = False

    def __call__(self, *args, **kwargs):
        start = self.clock()
        try:
            result = self.tool(*args, **kwargs)
            self.returned = True
            return result
        finally:
            self.duration = elapsed_ms(start, self.clock)

    def metadata(self):
        if self.duration is None:
            return {'tool_dispatched': False}
        return {'tool_dispatched': True, 'tool_dispatch_ms': self.duration}
