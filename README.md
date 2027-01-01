# Frame-time audit

A game can average 72 FPS and still hitch for six frames in a row. This small Python CLI finds those stretches in a CSV capture and tells you where to look in your profiler.

![Example frame-time chart with a cluster of spikes near frame 93](report.svg)

## Try it

Use Python 3.10 or newer. Everything runs locally with the standard library.

```sh
python frametime.py sample.csv --target 60 --svg run.svg
```

The included [synthetic capture](sample.csv) produces this report.

```text
180 frames at 60 FPS target (16.67 ms budget)
Average 71.79 FPS   1% low 20.00 FPS
Frame time (ms)   p50 13.09   p95 18.60   p99 42.30
Peak 57.70 ms at frame 93
Over budget 11/180 (6.11%)
Longest over-budget streak 6 (frames 91-96)
```

Frames 91 through 96 take 212.1 ms together. At a steady 60 FPS those six frames would take 100 ms. Check the profiler around that stretch to see what work coincided with the delay.

## Use your own capture

Supply a UTF-8, comma-separated file with a header and one **duration in milliseconds** per frame. The column defaults to `frame_ms`. To use a different header, pass its exact name with `--column`. Other columns are ignored.

```csv
scene,frame_ms
spawn,15.45
bridge,23.20
```

```sh
python frametime.py capture.csv --column "FrameTime" --target 120 --json
python frametime.py sample.csv --max-over-pct 5
```

Use `-` as the input path to read from standard input. The optional SVG output requires a new filename. The chart groups long captures into at most 440 bars and draws the slowest frame in each group. All metrics use the full capture.

| Exit code | Meaning |
| --- | --- |
| 0 | Report generated and any specified limit was met |
| 1 | The percentage of over-budget frames exceeded the limit |
| 2 | Invalid arguments, malformed data or a file error |

## How to read the numbers

- **Budget** is 1000 divided by target FPS. A frame exactly at budget passes. The limit check uses the unrounded percentage.
- **Average FPS** is frame count divided by total elapsed seconds.
- **1% low** is the reciprocal of the mean duration in seconds of the slowest 1% of frames, rounding the sample count up. For short captures this may be just one frame.
- **p50, p95 and p99** use nearest-rank percentiles. At least 99% of frames took at most the p99 duration.
- **Frame numbers** count data rows from 1, skipping blank lines. Ties for peak or longest streak use the first occurrence.

## Tests

```sh
python -m unittest -v
```
