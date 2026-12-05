"""Autopilot: every open function's machine draft through the judge, in the background, before agents spend a
token; what happens when a function matches (its twins are tried); and the parallel project's matched C, when
the project names one (replays before drafts).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import defaultdict

from ... import scoring, seeds, toolchains
from ...network import TWIN_DELTA_WINDOW, Agent, NetworkError, _parse_delta
from ...project import compiler_for, unknown_compiler_message
from .. import workers

# Autopilots that compile at once, across every project: importing a hundred games started a hundred, three compiles
# each, all fighting for the same cores. The others wait their turn ("queued"), first come first served. Each
# running one's width follows the machine now, so two of them can already fill a wide one. The width truth (J57):
# a wide machine drafts more projects at once - the floor of 2 stands on narrow boxes, the cap stays 6.
MAX_RUNNING = max(2, min(6, workers.WORKERS // 4))  # J57: the wide machine drafts more projects at once (100th patch)
_slots = threading.Semaphore(MAX_RUNNING)
QUEUE_POLL_SECONDS = 0.5  # how often a queued one looks for a slot (and whether it was stopped meanwhile)


class AutopilotMixin:  # J31: the lane line lands
    """The engine's autopilot lane: machine drafts tried smallest first, held only while a draft compiles."""
    def start_autopilot(self, slug: str, width: int | None = None) -> dict:
        """Try every open function's machine draft (m2c, compilable form) through the judge, smallest first, in the
        background. Whatever already matches is saved before any agent spends a token on it; drafts that compile
        become the function's best attempt, so agents start from them. Agents and autopilot never collide: a
        function is held only while its draft compiles, and claimed ones are skipped. Without a width the machine's
        is used (workers.py: the app may use all of it when it needs it). Between the twins and the drafts comes the
        parallel-project pass: when the project's config key "reference" names another project here, that one's
        matched (or parked-best) C for an open function's counterpart is tried under this project's judge first
        — the replay feedstock as free machine work, provenance in the source."""
        state = self.autopilots.get(slug)
        if state and state["state"] == "running":
            return state
        width = max(1, width or workers.WORKERS)  # the machine's width unless the caller has its own reason  # J35: the test answers to truth
        if missing := self.project_missing(self._project(slug)):
            raise NetworkError(missing)
        fork = self.fork_slug(slug)
        # #118: a project from another tool may name a compiler decompdecomp doesn't have. Say which and where to pick
        # one, rather than failing later as "m2c can't read this project's code" or the registry's list of ids.
        if not fork:
            tc = self.cfg(self._project(slug))["compiler"]["toolchain"]
            if not toolchains.known(tc):
                raise NetworkError(unknown_compiler_message(tc))
        # first the twins (identical code to something matched: every project), then the parallel project's
        # replays (its config key "reference"), then machine drafts where m2c reads the code and the project's
        # headers are fit for them (ROM projects; games started from scratch)
        try:
            if fork:  # a GameCube, Wii or DS game started from scratch: its own build judges
                ids = self.forks.autopilot_prepare(fork)
                try_one, width = self.forks.autopilot_one, min(width, max(2, workers.WORKERS))  # J53: the full workout at last (96th patch) - a fork's file builds ride the whole machine too
            else:
                if not seeds.available():
                    raise NetworkError("autopilot's drafts need m2c, the draft decompiler: install it in Setup")
                proj = self._project(slug)
                tc = self.cfg(proj)["compiler"]["toolchain"]
                if not seeds.m2c_target(tc):
                    raise NetworkError("m2c can't read this project's code (no draft decompiler for it yet)")
                ids = [r["id"] for r in self.store.all(
                    "SELECT id FROM functions WHERE project_id=? AND status='open' "
                    "AND (size IS NULL OR size > 0) ORDER BY n_insns, vram", proj["id"])]
                try_one = self._autopilot_one
            no_drafts = ""
        except NetworkError as e:
            ids, try_one, no_drafts = [], None, str(e)
        state = {"state": "running", "total": len(ids), "tried": 0, "matched": 0, "near": 0, "twins": 0,
                 "parallel": 0, "parallel_matched": 0,
                 "phase": "queued", "no_drafts": no_drafts, "started_at": time.time(), "stop": threading.Event()}
        self.autopilots[slug] = state
        threading.Thread(target=self._autopilot_run, args=(slug, ids, state, width, try_one),
                         daemon=True, name=f"autopilot-{slug}").start()
        return state

    def stop_autopilot(self, slug: str) -> None:  # J29: the house line lands
        """Ask a running autopilot to stop."""
        if (state := self.autopilots.get(slug)) and state["state"] == "running":
            state["stop"].set()

    def autopilot_status(self, slug: str) -> dict | None:  # J29: the house line lands
        """The autopilot's live state, or the last run's own record after a restart."""
        state = self.autopilots.get(slug)
        if state:
            return {k: v for k, v in state.items() if k != "stop"}
        last = self.cfg(self._project(slug)).get("autopilot")  # the last run, from before the app restarted
        return {"state": "done", **last} if last else None

    def _autopilot_run(self, slug: str, ids: list[int], state: dict, workers: int, try_one=None) -> None:
        """One project's autopilot, once a slot is free (MAX_RUNNING): until then its phase is "queued"."""
        while not _slots.acquire(timeout=QUEUE_POLL_SECONDS):
            if state["stop"].is_set():
                break
        else:
            try:
                self._autopilot_work(slug, ids, state, workers, try_one)
            finally:
                _slots.release()
            return
        self._autopilot_work(slug, [], state, workers, try_one)  # stopped while queued: recorded as stopped

    def _autopilot_work(self, slug: str, ids: list[int], state: dict, workers: int, try_one=None) -> None:  # J29: the house line lands
        """The autopilot's run: twins first, drafts across the lane pool, every phase on the state."""
        from concurrent.futures import ThreadPoolExecutor

        agent, _ = self.local_agent("autopilot")
        proj = self._project(slug)
        try_one = try_one or self._autopilot_one
        state["phase"] = "twins"
        try:  # identical code first: free, and it takes those functions off the drafts' list
            if slug not in self.links and not state["stop"].is_set():  # (a room member's matches come from the host)
                job = self.twins.full_pass(slug)
                if job.state == "running":  # J43: a pass already holds the project - its card came back live,
                    pass  # its matches land on the board on their own; nothing here double-counts a partial pass
                else:
                    state["twins"] = job.matched
                    state["matched"] += job.matched
        except Exception as e:
            logging.getLogger("decompdecomp").info("autopilot twins: %s", e)
        state["phase"] = "parallel"
        try:  # the parallel project's replays (Boris's steer): reference C first, drafts are the fallback
            if not state["stop"].is_set():
                self._autopilot_parallel(agent, proj, state, workers)
        except Exception as e:
            logging.getLogger("decompdecomp").info("autopilot parallel: %s", e)
        state["phase"] = "drafts"
        ids = [fid for fid in ids if (r := self.store.one("SELECT status FROM functions WHERE id=?", fid)) and r["status"] == "open"]
        state["total"] = len(ids)

        def one(fid: int) -> None:  # J29: the house line lands
            """One draft on one lane: a stop stays stopped, one odd failure never stops the rest."""
            if state["stop"].is_set():
                return
            try:
                outcome = try_one(agent, proj, fid)
            except Exception:  # one odd function must not stop the rest
                outcome = "fail"
            state["tried"] += 1
            if outcome in ("match", "near"):
                state[{"match": "matched", "near": "near"}[outcome]] += 1

        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(one, ids))
        finally:
            state["state"] = "stopped" if state["stop"].is_set() else "done"
            state["finished_at"] = time.time()
            with self.store.tx() as db:
                cfg = json.loads(db.execute("SELECT config FROM projects WHERE id=?", (proj["id"],)).fetchone()["config"])
                cfg["autopilot"] = {k: state.get(k) for k in ("total", "tried", "matched", "near", "twins",
                                                              "parallel", "parallel_matched", "started_at",
                                                              "finished_at")}
                db.execute("UPDATE projects SET config=? WHERE id=?", (json.dumps(cfg), proj["id"]))
            drafts = state["matched"] - state.get("twins", 0) - state.get("parallel_matched", 0)
            if drafts:  # (twins announce their own)
                with self.store.tx() as db:
                    self._event(db, proj["id"], agent.id, "autopilot",
                                f"{drafts} of {state['tried']} functions matched from machine drafts")

    def _autopilot_parallel(self, agent, proj, state: dict, workers: int) -> None:
        """The parallel-project pass ("program the autopilot to be referencing the parallel project"): the
        reference project's matched (or parked-best) C for an open function's counterpart, tried under this
        project's own judge before any m2c draft — X2's replay and X3's sweep pattern as free machine work,
        with exactly the twins' discipline (a claim held only while it compiles, claimed ones refused and
        counted as skips, provenance in the source). The reference is the project's config key "reference"
        (the stack's own default key, the one compare_projects reads); unset, self-named or unknown means
        the pass has nothing to do, and the drafts follow as before. Twins recorded for that reference name
        the counterpart outright; otherwise the neighbourhood's recorded deltas pair by address
        (twin_candidates' ranking, window and family — families never mix), and the project's config key
        "delta" is the last resort. Nothing is invented: no recorded twins nearby and no config delta means
        the function simply keeps waiting for its draft."""
        cfg = self.cfg(proj)
        reference = str(cfg.get("reference") or "").strip()
        if not reference or reference == proj["slug"]:
            return
        try:
            ref = self._project(reference)
        except NetworkError:
            logging.getLogger("decompdecomp").info(
                "autopilot parallel: config reference %r is not a project here", reference)
            return
        ref_key = None if reference.lower() in ("", "tf1") else reference  # record_twin's family rule
        cfg_delta = None
        try:
            if cfg.get("delta") is not None:
                cfg_delta = _parse_delta(cfg.get("delta"))
        except NetworkError:
            logging.getLogger("decompdecomp").info(
                "autopilot parallel: config delta %r is not a number like +0x38", cfg.get("delta"))
        ids = self.store.all("SELECT id, name, vram AS vram, n_insns AS n_insns FROM functions "
                             "WHERE project_id=? AND status='open' AND vram IS NOT NULL ORDER BY vram",
                             proj["id"])
        if not ids:
            return

        def one(fn: dict) -> None:  # J29: the house line lands
            """One replay from the parallel project: stopped stays stopped, a refusal passes quietly."""
            if state["stop"].is_set():
                return
            try:
                row = self._parallel_counterpart(fn, proj["id"], ref, ref_key, cfg_delta)
                if row is None:
                    return
                source = row["matched_source"] or row["best_source"]
                note = f"/* replayed from {ref['slug']}'s {row['name']} by autopilot (the parallel project) */\n"
                res = self.try_quietly(agent, proj, fn, note + source)
            except NetworkError:  # claimed or closed meanwhile: the drafts' own refusal discipline
                return
            except Exception as e:  # one odd function must not stop the pass
                logging.getLogger("decompdecomp").info("autopilot parallel %s: %s", fn["name"], str(e)[:120])
                return
            state["parallel"] += 1
            if res.get("matched"):
                state["parallel_matched"] += 1
                state["matched"] += 1

        from concurrent.futures import ThreadPoolExecutor

        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(one, ids))
        finally:
            if state.get("parallel_matched"):
                with self.store.tx() as db:
                    self._event(db, proj["id"], agent.id, "autopilot",
                                f"{state['parallel_matched']} matched from {ref['slug']}'s replays "
                                "(the parallel-project pass)")

    def _parallel_counterpart(self, fn: dict, proj_id: int, ref: dict, ref_key: str | None,
                              cfg_delta: int | None) -> dict | None:
        """The reference project's function whose source this open function should try (None: no counterpart).
        A twin recorded for THIS function and reference names the pair outright — its delta first, then its
        label as the counterpart's name; without one, the neighbourhood's recorded deltas pair by address
        (the family's own rows, twin_candidates' window and ranking); a recorded nothing nearby leaves the
        project's config delta. Only a counterpart WITH source (matched, or a parked best) is worth a
        compile."""
        if fn["vram"] is None:
            return None
        for row in self.store.all("SELECT ref_addr, delta FROM project_twins WHERE function_id=? "
                                  "AND reference IS ? ORDER BY id", fn["id"], ref_key):
            if row["delta"] is not None:
                r = self.store.one("SELECT name, status, matched_source, best_source FROM functions "
                                   "WHERE project_id=? AND vram=?", ref["id"], fn["vram"] - row["delta"])
                if r is not None and (r["matched_source"] or r["best_source"]):
                    return r
            r = self.store.one("SELECT name, status, matched_source, best_source FROM functions "
                               "WHERE project_id=? AND name=?", ref["id"], row["ref_addr"])
            if r is not None and (r["matched_source"] or r["best_source"]):
                return r
        rows = self.store.all(
            "SELECT f.vram AS vram, t.delta AS delta FROM project_twins t "
            "JOIN functions f ON f.id=t.function_id WHERE f.project_id=? AND t.reference IS ? "
            "AND t.delta IS NOT NULL AND f.vram IS NOT NULL AND abs(f.vram - ?) <= ?",
            proj_id, ref_key, fn["vram"], TWIN_DELTA_WINDOW)
        ranked = defaultdict(list)
        for r in rows:  # twin_candidates' own rule: most-recorded delta first, nearest neighbour breaking ties
            ranked[r["delta"]].append(r["vram"])  # J32: the dict's first use makes its list
        best = min(((-len(v), min(abs(v - fn["vram"]) for v in v), d) for d, v in ranked.items()),
                   default=None)
        delta = best[2] if best is not None else cfg_delta
        if delta is None:
            return None
        r = self.store.one("SELECT name, status, matched_source, best_source FROM functions "
                           "WHERE project_id=? AND vram=?", ref["id"], fn["vram"] - delta)
        if r is not None and (r["matched_source"] or r["best_source"]):
            return r
        return None

    def on_match(self, proj, function_id: int, agent: Agent | None = None) -> None:
        """Its twins get its code, at once. (Not for the full twins pass's own matches while it runs: it tries
        those twins itself.)"""
        if proj is None:
            return
        if self.progress.applying:
            return  # importing authoritative progress must not start new work before all its headers are loaded
        if agent is not None and agent.name == "autopilot" and self.twins._full_running(proj["slug"]):
            return
        self.twins.after_match(proj, function_id)
        if any(c["status"] in ("checking", "waiting") for c in self.cfg(proj).get("range_checks", [])):
            self.rangechecks.recheck(proj["slug"])  # a neighbour of a suggested range may have spoken

    def try_quietly(self, agent, proj, fn, source: str) -> dict:
        """Judge one candidate for a function nobody holds (autopilot's tries): held only while it compiles,
        recorded as an attempt like any other. {"matched", "score"}."""
        with self.progress.judging(proj["slug"]):
            return self._try_quietly(agent, proj, fn, source)

    def _try_quietly(self, agent, proj, fn, source: str) -> dict:  # J29: the house line lands
        """Claim and try one function without the story: open, unclaimed, the claim to the end."""
        fn = self.store.one("SELECT * FROM functions WHERE id=?", fn["id"])
        if fn is None or fn["status"] != "open":
            raise NetworkError("This function is no longer open. Read the updated project before trying another draft.")
        now = time.time()
        with self.store.tx() as db:
            self._expire_claims(db)
            if db.execute("SELECT 1 FROM claims WHERE function_id=?", (fn["id"],)).fetchone():
                raise NetworkError(f"{fn['name']} is claimed")
            db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn["id"], agent.id, now, now + 300))
        try:
            ctx = self._context(proj["id"], fn["unit"])
            result = self._compile(proj, ctx["header"], source, fn)
            if not result.ok:
                return {"matched": False, "score": None}
            cand, verdict, _ = self._evaluate(fn, proj, result.obj)
            if cand is None:
                return {"matched": False, "score": None}
            d = scoring.diff(self._target_obj(fn, proj), cand)
            if verdict is not None:
                d = scoring.DiffResult(0 if verdict else max(1, d.score), d.max_score, d.rows, verdict)
            self._record(fn, agent, d.score, source, ctx["version"], matched=d.bytes_match)
            return {"matched": d.bytes_match, "score": d.score}
        finally:
            with self.store.tx() as db:
                db.execute("DELETE FROM claims WHERE function_id=? AND agent_id=?", (fn["id"], agent.id))
            from . import judging as _judging  # J57: the wait wakes on time (100th patch): the release rings the bell
            _judging.draft_released(fn["id"])

    def _autopilot_one(self, agent, proj, fid: int) -> str:
        """match | near | far | fail | skip, for one function's draft. A draft autopilot already judged with the same
        header is skipped: autopilot tries a function again when its draft changed (the background drafter asks it
        to after the header or the compiler changed, app/drafts.py), not to judge the same C twice."""
        now = time.time()
        with self.store.tx() as db:
            self._expire_claims(db)
            fn = db.execute("SELECT * FROM functions WHERE id=?", (fid,)).fetchone()
            if fn is None or fn["status"] != "open" or db.execute("SELECT 1 FROM claims WHERE function_id=?", (fid,)).fetchone():
                return "skip"
            db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fid, agent.id, now, now + 300))
        try:
            self._seed_for(fn, proj)  # the readable draft, for the agents that come after
            with self.progress.judging(proj["slug"]):
                ctx = self._context(proj["id"], fn["unit"])
                _, toolchain, context = self._draft_plan(fn, proj, ctx=ctx)
                own = compiler_for(self.cfg(proj), fn["vram"])
                data_asm = "\n".join(self._jtbl_asm(proj, fn)) if "jtbl_" in (fn["asm"] or "") else None
                draft = seeds.generate_from_asm(self._asm_text(fn, proj), fn["name"], toolchain, context,
                                                data_asm, valid=True)
                if not draft:
                    return "fail"
                # (its compiler named in it: the same draft is worth judging again with another compiler)
                source = (f"/* machine draft (m2c) for {toolchain} {' '.join(own.get('flags', []))}, tried by autopilot */\n"
                          f"{seeds.M2C_MACROS}\n{draft}\n")
                if self.store.one("SELECT 1 FROM attempts WHERE function_id=? AND agent_id=? AND context_version=? "
                                  "AND source=?", fid, agent.id, ctx["version"], source):
                    return "skip"
                result = self._compile(proj, ctx["header"], source, fn)
                if not result.ok:
                    return "fail"
                cand, verdict, _ = self._evaluate(fn, proj, result.obj)
                if cand is None:
                    return "fail"
                d = scoring.diff(self._target_obj(fn, proj), cand)
                if verdict is not None:
                    d = scoring.DiffResult(0 if verdict else max(1, d.score), d.max_score, d.rows, verdict)
                self._record(fn, agent, d.score, source, ctx["version"], matched=d.bytes_match)
                return "match" if d.bytes_match else "near" if d.percent >= 90 else "far"
        finally:
            with self.store.tx() as db:
                db.execute("DELETE FROM claims WHERE function_id=? AND agent_id=?", (fid, agent.id))
            from . import judging as _judging  # J57: the wait wakes on time (100th patch): the release rings the bell
            _judging.draft_released(fid)
