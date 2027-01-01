"""Check a frame-time capture against a target frame rate. Python 3.10+."""

import argparse
import csv
import json
import math
import sys
from contextlib import nullcontext
from pathlib import Path


def read_frames(stream, column):
    reader = csv.reader(stream, strict=True)
    header = next(reader, [])
    names = [name.lstrip("\ufeff").strip() for name in header]
    if names.count(column) != 1:
        raise ValueError(f"expected exactly one column named {column!r}")
    index = names.index(column)
    frames = []
    for row in reader:
        if not row:
            continue
        try:
            value = float(row[index])
            if not math.isfinite(value) or value <= 0:
                raise ValueError
        except (ValueError, IndexError):
            raise ValueError(f"line {reader.line_num}: expected positive finite milliseconds in {column!r}") from None
        frames.append(value)
    if not frames:
        raise ValueError("no frame samples")
    return frames


def analyze(frames, target=60):
    """Frame positions are one-based. Equal-length streaks favor the first."""
    if not frames or any(not math.isfinite(ms) or ms <= 0 for ms in frames):
        raise ValueError("expected a nonempty series of positive finite frame times")
    if not math.isfinite(target) or target <= 0:
        raise ValueError("target must be a positive finite FPS")
    budget = 1000 / target
    ordered = sorted(frames)
    n = len(frames)
    over = streak = longest = 0
    start = None
    for index, ms in enumerate(frames, 1):
        if ms > budget:
            over += 1
            streak += 1
            if streak > longest:
                longest = streak
                start = index - streak + 1
        else:
            streak = 0

    def percentile(p):
        return ordered[(n * p - 1) // 100]

    slow_count = (n + 99) // 100
    result = dict(
        frames=n, target_fps=target, budget_ms=budget,
        average_fps=1000 * n / math.fsum(frames),
        one_percent_low_fps=1000 * slow_count / math.fsum(ordered[-slow_count:]),
        p50_ms=percentile(50), p95_ms=percentile(95), p99_ms=percentile(99),
        peak_ms=ordered[-1], peak_frame=frames.index(ordered[-1]) + 1,
        over_budget_frames=over, over_budget_pct=100 * over / n,
        longest_streak=longest, streak_start=start,
    )
    if not all(math.isfinite(v) for v in result.values() if v is not None):
        raise ValueError("numbers outside supported range")
    return result


def summary(r):
    start, count = r["streak_start"], r["longest_streak"]
    location = f" (frames {start}-{start + count - 1})" if count else ""
    return "\n".join([
        f"{r['frames']} frames at {r['target_fps']:g} FPS target ({r['budget_ms']:.2f} ms budget)",
        f"Average {r['average_fps']:.2f} FPS   1% low {r['one_percent_low_fps']:.2f} FPS",
        f"Frame time (ms)   p50 {r['p50_ms']:.2f}   p95 {r['p95_ms']:.2f}   p99 {r['p99_ms']:.2f}",
        f"Peak {r['peak_ms']:.2f} ms at frame {r['peak_frame']}",
        f"Over budget {r['over_budget_frames']}/{r['frames']} ({r['over_budget_pct']:.2f}%)",
        f"Longest over-budget streak {count}{location}",
    ])


def chart(frames, r):
    """Use the slowest frame in each bucket to keep single-frame spikes visible."""
    cols = min(440, len(frames))
    step = 880 / cols
    top = max(r["budget_ms"], r["peak_ms"])
    y = lambda ms: 320 - 156 * (ms / top)
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 390" role="img">',
        f'<title>{r["frames"]} frames, {r["over_budget_frames"]} over budget, peak at frame {r["peak_frame"]}</title>',
        '<rect width="960" height="390" rx="18" fill="#101923"/>',
        '<g font-family="monospace" fill="#a4bacb" font-size="14">',
        '<text x="40" y="38" fill="#f2f6fc" font-weight="bold" letter-spacing="2">FRAME TIME / MS</text>',
        f'<text x="920" y="38" text-anchor="end">{r["frames"]} FRAMES  /  {r["target_fps"]:g} FPS TARGET</text>',
    ]
    for x, label, val in [
        (40, "Average FPS", r["average_fps"]), (265, "1% low FPS", r["one_percent_low_fps"]),
        (490, "p99 ms", r["p99_ms"]), (715, "Over budget %", r["over_budget_pct"]),
    ]:
        svg.append(f'<text x="{x}" y="78">{label}</text>')
        svg.append(f'<text x="{x}" y="114" font-size="30" fill="#f2f6fc">{val:.2f}</text>')
    for line in (164, 216, 268, 320):
        svg.append(f'<path d="M40 {line}h880" stroke="#2b3b4b"/>')
    for i in range(cols):
        peak = max(frames[i * len(frames) // cols:(i + 1) * len(frames) // cols])
        color = "#ff9869" if peak > r["budget_ms"] else "#56dac1"
        svg.append(f'<path d="M{40 + (i + .5) * step:.2f} 320V{y(peak):.2f}" stroke="{color}" stroke-width="{step * .76:.2f}"/>')
    svg += [
        f'<path d="M40 {y(r["budget_ms"]):.2f}h880" stroke="#ffffff" stroke-width="1.5" stroke-dasharray="5 4"/>',
        f'<text x="40" y="149" fill="#ff9869">Peak {r["peak_ms"]:.2f} ms at frame {r["peak_frame"]}</text>',
        f'<text x="920" y="149" fill="#ffffff" text-anchor="end">- - - Budget {r["budget_ms"]:.2f} ms</text>',
        '<text x="40" y="355">Frame 1</text>',
        f'<text x="920" y="355" text-anchor="end">Frame {len(frames)}</text>',
        '</g></svg>',
    ]
    return "\n".join(svg) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", help="CSV file, or - for standard input")
    parser.add_argument("--column", default="frame_ms", help="frame duration column (default frame_ms)")
    parser.add_argument("--target", type=float, default=60, help="target FPS (default 60)")
    parser.add_argument("--json", action="store_true", help="print a machine-readable report")
    parser.add_argument("--svg", type=Path, metavar="PATH", help="write a new SVG chart")
    parser.add_argument("--max-over-pct", type=float, metavar="N", help="exit 1 if more than N percent exceed budget")
    args = parser.parse_args(argv)
    limit = args.max_over_pct
    if limit is not None and not 0 <= limit <= 100:
        parser.error("--max-over-pct must be between 0 and 100")
    try:
        source = nullcontext(sys.stdin) if args.capture == "-" else open(args.capture, encoding="utf-8-sig", newline="")
        with source as stream:
            frames = read_frames(stream, args.column)
        report = analyze(frames, args.target)
        if args.svg:
            with args.svg.open("x", encoding="utf-8", newline="\n") as output:
                output.write(chart(frames, report))
        print(json.dumps(report, indent=2, allow_nan=False) if args.json else summary(report))
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.error(str(error))
    return int(limit is not None and report["over_budget_pct"] > limit)


if __name__ == "__main__":
    sys.exit(main())
