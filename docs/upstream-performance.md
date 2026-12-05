# Upstream performance notes — the bridge and the app

This file is the upstream story for the performance work shipped with the Vibe fleet patches:
what was measured, what was cleared, what shipped, and what deliberately did not. It is written
so a PR reads as a proposal with evidence attached, not a stack of diffs with promises. Every
behavior below is default-identical — unset settings reproduce today's app exactly — and each
patch is standalone, so a PR can lift one concern without carrying the rest.

## What was measured

- **H1 (the forensic lines):** the bridge logs one rate-limited line per healthy `/mcp` pass into
  the app's own log — connect, first byte, stream time, bytes out, keepalives banked — and
  incident lines bypass the rate limit entirely (the one thing the bucket must never eat).
- **H2 (the fleet day meter):** `fleet_stats` banks pass/byte/latency counts per worker and
  reports them; the before/after evidence for this whole track lives there, on a real fleet day.
- **Honesty line:** everything in this track was verified loopback. The tunnel and the fleet are
  operator-side; no claim below rests on live numbers a sandbox could not produce.

## What shipped

- **H4 — chunked upstream streaming.** The proxy streams response bodies through in bounded
  chunks instead of buffering a whole answer per pass, with hop-by-hop response headers stripped.
- **H5 — the worker connection pool.** Each worker banks its fully-read upstream connections;
  passes borrow instead of dialing, with an idle bound so fd count stays honest.
- **H6 — the server pair named, not silent.** `uvicorn.Config` gets `http=`/`loop=` explicitly,
  the boot log and `--check` say which pair runs — httptools/uvloop when their wheels are
  importable, today's h11/asyncio honestly otherwise — and the installer adds the wheels as
  optional extras with a plain-install fallback.
- **H7 — resumable streams.** The low-level streamable HTTP app runs on an event store
  (`ResumeStore`), so a dropped GET replays the missed events after a bounded retry instead of
  losing the worker's thread; the store is bounded twice (a per-stream ring and an overall
  stream bound), so fleet-day notification traffic can never grow it.
- **H8 — the sizing lanes.** Server workers and threads sized from the box's own CPU/memory
  lanes instead of fixed guesses.

## What was downgraded, and why (H9)

The plan's deepest slot — render+publish moved off the request path onto a per-project
background renderer with revision-crowned reads — did **not** ship. The slot's own clause said
the surgery "ships only with" the H1/H2 before/after numbers, and three facts settled it:

1. The publishing path is already incremental: `_publish_changes` renders only the files the
   database actually marked dirty, so a write's render window is proportional to its own edit,
   not the project — the remaining win is latency-hiding of bounded work.
2. The judgment currency already is revisions (`judging` pins a revision, `check_result`
   compares it); revision-served reads would be observationally identical on any fixture that
   can be built — exactly the case the clause says "the win may not justify the surgery".
3. The acknowledgment machinery (signatures, baselines, still-failing carries, the forced-pair
   contract that an edit must land before the next call sees) is the most-reviewed surface in
   `progress.py`; a loopback fixture cannot demonstrate the fleet-shaped failure modes a
   botched move would create.

The slot records its no-go honestly rather than shipping surgery without its evidence.

## Settings (this wrap)

All five settings are environment variables read once at startup; unset means today's exact
behavior. No new tools, no roster change.

| Variable | Default | Meaning |
| --- | --- | --- |
| `DECOMP_VIBE_RESUME_RETRY_MS` | `1000` | how long a dropped GET stream is told to retry after (H7) |
| `DECOMP_VIBE_EVENTS_PER_STREAM` | `128` | events banked per stream in the ResumeStore ring (H7) |
| `DECOMP_VIBE_STREAMS_KEPT` | `256` | streams kept overall in the ResumeStore (H7) |
| `DECOMP_VIBE_CHUNK` | `65536` | the bridge's streaming read buffer, in bytes (H4) |
| `DECOMP_VIBE_FORENSICS` | `1` | `0` quiets the healthy-pass forensic lines — incident lines always speak (H1) |

## Proposal readiness

Each shipped concern is one standalone patch, default-identical, and pinned by its own loopback
test suite; the wrap's settings keep every knob default-off, so a PR carries no behavior
caveat. The suggested upstream order follows the evidence: H4/H5 (transport mechanics, smallest
blast radius), then H6/H7/H8 (named pair, resumability, sizing), with H2's meter along for the
review to see the numbers.
