# Screenshots / demo GIF

Drop captures here, named exactly as below, and they'll show up in the
main README automatically (already wired in).

## What to capture

1. **`dashboard.png`** -- the main control-room view with the live load
   chart populated (wait ~1-2 min after startup for enough readings).
2. **`alert.png`** -- the alerts feed with at least one entry visible.
   Easiest way to get one on demand: temporarily lower
   `ANOMALY_PROBABILITY` in `kafka/producers/meter_simulator.py` (or
   `demo_seed.py`'s equivalent) isn't necessary -- just leave it running
   a few minutes, spikes happen on their own (~0.3% per reading locally,
   1% in demo mode).
3. **`copilot.png`** -- a copilot chat exchange (needs `GEMINI_API_KEY`
   set). Ask it something like "what's the current load in the north
   region?" so the screenshot shows grounded, specific numbers.
4. **`demo.gif`** -- 10-15 seconds of the dashboard with the chart
   actively updating. This one matters most: a moving chart is the
   fastest way to convince someone the "real-time" claim is real.

## How, on Ubuntu

```bash
# GIF recorder -- draw a region, hit record, hit stop, save as gif
sudo apt install peek
```

Open Peek, drag its window over the dashboard in your browser, hit the
record button, let it run 10-15s while the chart updates, stop, export.

For the PNGs, any screenshot tool works -- GNOME's built-in one is
`Screenshot` (or `Shift+Print Screen` for a region capture).

## Then

```bash
cp ~/Pictures/dashboard.png docs/screenshots/dashboard.png
# ...same for alert.png, copilot.png, demo.gif
git add docs/screenshots/
git commit -m "docs: add dashboard screenshots and demo GIF"
git push
```
