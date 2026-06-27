"""One Euro filter -- low-latency smoothing for noisy signals.
Reference: Casiez, Roussel & Vogel, "1 Euro Filter" (CHI 2012).

Why this and not a moving average: a moving average that's smooth enough to
kill landmark jitter adds enough lag to make sculpting feel like steering a
boat. The One Euro filter smooths hard when the signal is slow and barely at
all when it's fast, so jitter dies at rest without adding lag in motion.
"""
import math


class _LowPass:
    def __init__(self):
        self.y = None

    def __call__(self, x, alpha):
        if self.y is None:
            self.y = x
        else:
            self.y = alpha * x + (1.0 - alpha) * self.y
        return self.y


def _alpha(cutoff, dt):
    tau = 1.0 / (2.0 * math.pi * cutoff)
    return 1.0 / (1.0 + tau / dt)


class OneEuro:
    def __init__(self, min_cutoff=1.0, beta=0.0, d_cutoff=1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x = _LowPass()
        self._dx = _LowPass()
        self._prev = None

    def __call__(self, x, dt):
        if dt <= 0:
            dt = 1e-3
        dx = 0.0 if self._prev is None else (x - self._prev) / dt
        edx = self._dx(dx, _alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        ex = self._x(x, _alpha(cutoff, dt))
        self._prev = x
        return ex


class OneEuroVec:
    """One Euro applied independently to each component of a vector."""

    def __init__(self, n, **kw):
        self.filters = [OneEuro(**kw) for _ in range(n)]

    def __call__(self, vec, dt):
        return [f(v, dt) for f, v in zip(self.filters, vec)]
