"""Capture a test or XADC trace, classify its samples, and export a snapshot."""
import csv
from dataclasses import dataclass
from math import sqrt

import acquisition as a
import fault_link
import fault_model as model


@dataclass(frozen=True)
class Diagnosis:
    record: a.Record
    profile: model.Profile
    variation: int | None
    label: int | None
    scores: tuple
    cycles: int | None
    regions: tuple
    issue: str | None = None

    @property
    def name(self):
        return model.NAMES[self.label] if self.label is not None else "No result"

    @property
    def residual_mv(self):
        p = self.profile
        return tuple(1000*(v-p.reference[i % p.period])/4096
                     for i,v in enumerate(self.record.codes))

    @property
    def rms_mv(self):
        return sqrt(sum(x*x for x in self.residual_mv)/a.N)


def diagnose(case_id, variation=0, period=64, exchange=None, port=None):
    if type(case_id) is not int or case_id not in range(8):
        raise ValueError("Unsupported signal.")
    if case_id == 7:
        if exchange is None:
            raise ValueError("The external input requires an FPGA connection.")
        if type(period) is not int or not 32 <= period <= 96:
            raise ValueError("Expected 32 to 96 samples per cycle.")
        codes = a.capture(exchange, 0, 1)
        rec = a.Record(0, 1, "FPGA "+str(port or ""), codes, a.measure(codes,a.RATES[1]),
                       None, None, None)
        variation = None
    else:
        rec = fault_link.capture(case_id, variation, exchange, port)
        period = 64
    # From here on, the model only sees values derived from the sample vector
    # and the expected repetition interval. No stimulus IDs go over E2.
    p = model.profile(rec.codes, period)
    if p.swing < 200:
        return Diagnosis(rec, p, variation, None, (), None, (),
                         "Weak cycle or wrong period")
    expected = model.scores(p.vector)
    if exchange is None:
        logits = expected
        winner = max(range(len(model.NAMES)), key=logits.__getitem__)
        cycles = None
    else:
        winner, logits, cycles = fault_link.infer(exchange, p.vector)
        if list(logits) != expected:
            raise ValueError("FPGA anomaly scores differ from the CPU reference. " + a.HINT)
    return Diagnosis(rec, p, variation, winner, tuple(logits), cycles, p.regions(winner))


def save_diagnosis(d, path):
    """One row per sample. All voltages are nominal, regions are visual guides."""
    rec, p = d.record, d.profile
    with open(path, "x", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(["sample", "time_s", "code", "nominal_v", "cycle_median_v",
                         "residual_mv", "marked", "input", "variation", "backend",
                         "rate_hz", "period_samples", "prediction", "issue", "inference_clocks",
                         *("score_"+name.lower().replace(" ", "_") for name in model.NAMES)])
        for i, (code, delta) in enumerate(zip(rec.codes, d.residual_mv)):
            writer.writerow([i, i/rec.rate, code, code/4096, p.reference[i%p.period]/4096,
                             delta, int(any(a <= i < b for a,b in d.regions)),
                             a.SOURCES[rec.source], d.variation, rec.backend, rec.rate, p.period,
                             d.name, d.issue, d.cycles, *(d.scores[:6] or [None]*6)])
