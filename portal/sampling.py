"""Non-overlapping numeric averages for one confirmed hold."""

import math


class Windows:
    def __init__(self, start, end, interval, sensors, write):
        self.start = start
        self.end = end
        self.interval = interval
        self.write = write
        self.channels = {key: [] for key in sensors}
        self.missing = set()

    def add(self, now, key, value):
        self.advance(now)
        if now >= self.end:
            return
        samples = self.channels.setdefault(key, [])
        if value is None:
            self.missing.add(key)
        else:
            samples.append(float(value))

    def advance(self, now, final=False):
        until = min(now, self.end)
        while self.start < until:
            boundary = self.start + self.interval
            if until < boundary and not final and until < self.end:
                return
            stop = min(boundary, until)
            seconds = stop - self.start
            for key, samples in self.channels.items():
                n = len(samples)
                quality = []
                if seconds < self.interval - 0.001:
                    quality.append("Partial")
                if key in self.missing or n < max(1, math.floor(seconds)):
                    quality.append("Missing")
                value = str(math.fsum(samples) / n) if n else "Unknown"
                self.write(key, value, n, round(seconds, 3), ", ".join(quality) or "Complete")
                samples.clear()
            self.missing.clear()
            self.start = stop
