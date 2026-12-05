"""Which compiler builds which part of a game: the project's compiler and its address ranges, agents'
suggestions and try_compiler, and the compiler map with the judge's survey (compilermap.py).
"""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import re
import threading
import time
from bisect import bisect_left, bisect_right

from ... import arch, compilermap, consoles, toolchains
from ...network import Agent, NetworkError, _ago
from ...project import compiler_for
from .common import parse_ranges


def _judged(judge, proj, fn, toolchain: str, flags: list[str], source: str, header: str | None):
    """`judge` with the header handed down when it takes one.

    The engine's own _judge_with does - the header is read once per function for a whole lap instead of once per
    candidate - but a stub of the old five-argument shape (a test's, another engine's) does not: reading the
    signature keeps the saving where it exists and never turns it into a TypeError where it doesn't."""
    try:
        takes = "header" in inspect.signature(judge).parameters
    except (TypeError, ValueError):  # a builtin or a C callable: the plain call is the only one it can take
        takes = False
    return (judge(proj, fn, toolchain, flags, source, header=header) if takes
            else judge(proj, fn, toolchain, flags, source))

# -- the parse loops' patterns, compiled once where the module loads (one J19 site each) --
_RE19_SEARCH_1 = re.compile("does not match|doesn't compile")  # J19: compiled at import (one shot), not once per row in the parse loops below

# Flag search (search_flags): the flags of each compiler family worth trying, at most MAX_FLAG_VARIANTS compiles
FLAG_FAMILIES = (("ido", "ido"), ("mwcps2", "mwcps2"), ("mwccpsp", "mwcps2"), ("ee-gcc", "ee"), ("gcc", "gcc"),
                 ("psp-gcc", "gcc"), ("pspsnc", "snc"))
FLAG_LEVELS = {"gcc": ("-O1", "-O2", "-O3", "-Os"), "ee": ("-O1", "-O2", "-O3", "-Os"),
               "ido": ("-O1", "-O2", "-O3", "-g"), "mwcps2": ("-O1", "-O2", "-O3", "-O4"),
               "snc": ("-O0", "-O1", "-O2", "-O4")}  # SNC: -O3 builds as -O2 and -O5 as -O4; it has no -Os
FLAG_EXTRAS = {"gcc": ("-fno-strength-reduce", "-fno-schedule-insns"),
               "ee": ("-fno-strength-reduce", "-fno-schedule-insns", "-fno-common"),
               "ido": (), "mwcps2": (), "snc": ("-Xsched=0",)}  # SNC's instruction scheduling off
SMALL_DATA_SIZES = (0, 8)
MAX_FLAG_VARIANTS = 12
FLAGS_SHOWN = 6


GRID_MAX = 12  # one probe grid's candidate cap: a ranked answer stays a slice, never a dump


class CompilerMixin:  # J31: the lane line lands
    # Settings: auto-adjust compiler. A suggested compiler is applied without asking once it's proven (a function's
    # C matches with it) or three agents agree on it (see suggest)
    """The engine's compiler lane: the settings and thresholds behind the answer that names its compilers."""
    auto_compiler = False

    AGREE = 3

    SURVEY_MIN_INSNS = 12  # a shorter function comes out the same from several compilers: it proves nothing
    # The compiler answer's own checking: the survey runs again by itself at most this often (it skips C it tried, so
    # a run where little changed is quick)
    SURVEY_AGAIN_SECONDS = 3600
    ANSWER_STRETCHES = 12  # stretches that look built by another compiler, listed in the answer

    def compiler_map(self, proj, fresh: bool = False) -> compilermap.CompilerMap | None:
        """Which compiler built each part of a MIPS game: matches, the judge's confirmations and the habits that rule
        compilers out. Rebuilt when a match, a range or a confirmation changes it, one build at a time per project;
        meanwhile the last map answers, unless `fresh` (wait for the one that's current). GTA San Andreas: each match
        made the map stale, and every waiting brief and map request rebuilt it at once, 600-870 ms each.
        None: not MIPS code."""
        if not self.is_rom(proj) or arch.COMPILER_MAP not in self.console(proj).features:
            return None
        cached = self._cmaps.get(proj["id"])
        if cached and cached[0] == self._cmap_key(proj):
            return cached[1]
        building = self._cmap_builds.setdefault(proj["id"], threading.Lock())
        if cached and not fresh:
            if building.acquire(blocking=False):  # nobody builds it yet: in the background
                threading.Thread(target=self._rebuild_cmap, args=(proj["slug"], building), daemon=True,
                                 name=f"compiler-map-{proj['slug']}").start()
            return cached[1]
        with building:  # the first map, or a fresh one: build it, or wait for the build under way
            return self._build_cmap(proj)

    def _cmap_key(self, proj) -> tuple:
        """What the compiler map is built from, summed up: matches, the compilers and ranges, confirmations."""
        cfg = self.cfg(proj)
        done = self.store.one("SELECT COUNT(*) AS n, COALESCE(SUM(status='matched'), 0) AS m, COALESCE(MAX(matched_at), 0) "
                              "AS t FROM functions WHERE project_id=?", proj["id"])
        confirmed = (cfg.get("compiler_survey") or {}).get("confirmed", {})
        return tuple(done), json.dumps([cfg.get("compiler"), cfg.get("compiler_ranges")], sort_keys=True), len(confirmed)

    def _rebuild_cmap(self, slug: str, building: threading.Lock) -> None:  # J29: the house line lands
        """Rebuild the compiler map off the asking thread; on failure the last map keeps answering and the lock goes free."""
        try:
            self._build_cmap(self._project(slug))  # its settings now, not those of the request that asked
        except Exception:  # noqa: BLE001  the last map keeps answering
            logging.getLogger("decompdecomp").exception("the compiler map failed")
        finally:
            building.release()

    def _build_cmap(self, proj) -> compilermap.CompilerMap:  # J29: the house line lands
        """The project's compiler map from its own settings and rows, keyed so two builders meet on one build."""
        key = self._cmap_key(proj)
        cached = self._cmaps.get(proj["id"])
        if cached and cached[0] == key:  # built while this one waited
            return cached[1]
        cfg = self.cfg(proj)
        confirmed = (cfg.get("compiler_survey") or {}).get("confirmed", {})

        def label(c: dict) -> compilermap.Label:  # J29: the house line lands
            """A check row's own label: its toolchain and its flags."""
            return c["toolchain"], tuple(c["flags"])
        rows = self.store.all("SELECT vram, size, target, status FROM functions WHERE project_id=? AND target IS NOT NULL",
                              proj["id"])
        built = compilermap.build(
            [(r["vram"], r["size"], r["target"], label(compiler_for(cfg, r["vram"])), r["status"] == "matched",
              (lambda c: (c[0], tuple(c[1])) if c else None)(confirmed.get(str(r["vram"])))) for r in rows],
            bool(cfg.get("big_endian", True)))
        self._cmaps[proj["id"]] = (key, built)
        return built

    def _short(self, lab: compilermap.Label) -> str:  # J29: the house line lands
        """A label in its short spoken form."""
        return f"{consoles.compiler_name(lab[0])} {' '.join(lab[1])}".strip()

    def compiler_map_text(self, slug: str, survey: bool = False, check_ranges: bool = False) -> str:
        """The map for agents: where it differs from the compiler the game builds with today, and why. A project
        whose source files each have a compiler (PC, DS) has it over its files (app/filecompilers.py)."""
        if self.filecompilers.applies(slug):
            return self.filecompilers.text(slug, survey, check_ranges)
        if self.fork_slug(slug):
            raise NetworkError("this project's own build sets its compilers: there's no compiler map to read")
        proj = self._project(slug)
        cmap = self.compiler_map(proj, fresh=True)  # an agent asked: what the evidence says now
        if cmap is None:
            raise NetworkError("the compiler map reads MIPS code (PlayStation 2, PlayStation, N64) for now")
        started = ""
        if survey:
            started = f"{self.start_survey(slug)['state']}. "  # J32: the splice becomes the f-string
        if check_ranges:
            started += (f"Checking {self.rangechecks.audit(proj)} applied range(s) again, with the evidence their "
                        f"neighbours already give (in the background). ")
        cfg = self.cfg(proj)
        syms = self.symbols(proj["id"])
        lines = [f"{started}The game builds with {self._short((cfg['compiler']['toolchain'], tuple(cfg['compiler']['flags'])))}"
                 f" and {len(cfg.get('compiler_ranges', []))} address ranges with others.",
                 "Evidence, matched or confirmed by the judge, per compiler: "
                 + ", ".join(f"{t} {s}".strip() + f": {n}" for (t, s), n in cmap.examples.most_common())]
        if cmap.never:
            lines.append("Habits that rule a compiler out (its matched code never shows them): "
                         + "; ".join(f"{f'{t} {s}'.strip()}: {', '.join(h)}" for (t, s), h in cmap.never.items()))  # J32: the splice becomes the f-string
        differ = [r for r in cmap.runs if r.differs()]
        if differ:
            lines.append("Where the code looks built by another compiler than today's (runs of neighbouring functions):")
            lines.extend(f"- 0x{r.start:08X}-0x{r.end:08X}: {self._short(r.label)}, {r.functions} functions "
                         f"({r.confirmed} confirmed by the judge, {r.matched} matched); "
                         f"today {self._short(r.assigned.most_common(1)[0][0])}" for r in differ[:30])  # J32: one extend carries the rows
        else:
            lines.append("The code agrees with the compilers the game builds it with today.")
        if cmap.contradicted:
            names = ", ".join(syms.label(a) for a in sorted(cmap.contradicted)[:12])
            lines.append(f"{len(cmap.contradicted)} functions show a habit their compiler never does: {names}"
                         + (", ..." if len(cmap.contradicted) > 12 else "") + ". try_compiler them with another one.")
        lines += self.rangechecks.text(proj)
        state = self.surveys.get(slug) or {}
        last = (cfg.get("compiler_survey") or {})
        lines.append("The judge's survey (agents' C built with each compiler the project uses): "
                     + (f"running, {state.get('tried', 0)} tried, {state.get('confirmed', 0)} confirmed" if state.get("state") == "running"
                        else f"{len(last.get('confirmed', {}))} confirmed in {len(last.get('tried', {}))} functions tried"
                        if last else "not run yet")
                     + ". compiler_map(survey=true) runs it in the background; runs with confirmations become suggestions, "
                       "checked against every matched function before they apply.")
        return "\n".join(lines)

    def start_survey(self, slug: str, limit: int = 400) -> dict:
        """The survey in the background (one per project)."""
        state = self.surveys.get(slug)
        if state and state["state"] == "running":
            return state
        state = self.surveys[slug] = {"state": "running", "tried": 0, "confirmed": 0, "suggested": [], "error": None,
                                      "t": time.time()}

        def run():  # J29: the house line lands
            """The survey job's body: done, or its error said for the panel."""
            try:
                state.update(self.survey_compilers(slug, limit=limit, state=state))
                state["state"] = "done"
            except Exception as e:  # noqa: BLE001  a background job says why it stopped
                logging.getLogger("decompdecomp").exception("compiler survey failed")
                state.update(state="error", error=str(e))
        threading.Thread(target=run, daemon=True, name=f"survey-{slug}").start()
        return state

    def _compiler_comparison_profiles(self, proj, *, flags_only=False, used_profiles_only=False):  # J29: the house line lands
        """The profiles worth comparing: installed, usable, and filtered as the caller asks — none installed refuses in words."""
        cfg = self.cfg(proj)
        installed = {c.id for c in consoles.of(cfg).compilers if toolchains.installed(c.id)
                     and (toolchains.get(c.id).supported or toolchains.installed(c.id).get("own"))
                     and not toolchains.runtime_error(c.id)}
        if not installed:
            raise NetworkError("Install a usable compiler in Compilers & tools before comparing settings.")
        if used_profiles_only:
            assignments = {((own := compiler_for(cfg, r["vram"]))["toolchain"], tuple(own["flags"]))
                           for r in self.store.all("SELECT vram FROM functions WHERE project_id=?", proj["id"])}
            return sorted(p for p in assignments if p[0] in installed)
        if flags_only:
            return sorted((tc, ()) for tc in installed)  # each function supplies its own flags
        return sorted({(tc, tuple(flags)) for tc in installed
                       for flags in self.flag_variants(tc, consoles.default_flags(cfg, tc))})

    def _compiler_comparison_digest(self, proj, fn, source, profiles):  # J29: the house line lands
        """The digest of one comparison's inputs: same source, header and settings, same digest."""
        cfg = self.cfg(proj)
        context = self._context(proj["id"], fn["unit"])
        header = context["header"] if context is not None else ""
        inputs = [source, header, fn["target"].hex() if fn["target"] else None,
                  fn["relocs"], fn["vram"], cfg.get("gp"), cfg.get("big_endian"),
                  compiler_for(cfg, fn["vram"]), profiles]
        return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()

    def find_better_compiler_settings(self, slug: str, log=print, *, flags_only=False,
                                      used_profiles_only=False, untested_only=True, auto_apply=False) -> dict:
        """Compare saved C locally, persist results, and optionally apply each guarded improvement."""
        if any(not isinstance(v, bool) for v in (flags_only, used_profiles_only, untested_only, auto_apply)):  # J32: the check names its type
            raise NetworkError("Choose valid compiler comparison options.")
        if flags_only and used_profiles_only:
            raise NetworkError("Choose either flag variations or used profiles, not both.")
        self._rom_only(slug, "the compiler comparison")
        proj = self._project(slug)
        cfg = self.cfg(proj)
        profiles = self._compiler_comparison_profiles(proj, flags_only=flags_only,
                                                       used_profiles_only=used_profiles_only)
        rows = self.store.all("SELECT * FROM functions WHERE project_id=? AND status NOT IN ('matched','asm') "
                              "ORDER BY best_score IS NULL, best_score, id", proj["id"])
        prior = {r["function_id"]: r["input_digest"] for r in self.store.all(
            "SELECT t.function_id,t.input_digest FROM compiler_tests t JOIN functions f ON f.id=t.function_id "
            "WHERE f.project_id=?", proj["id"])} if untested_only else {}
        pending = []
        skipped = 0
        progress = getattr(log, "progress", lambda value: None)
        check_cancel = getattr(log, "check_cancel", lambda: None)
        for scanned, fn in enumerate(rows, 1):
            check_cancel()
            source = self._source_of(fn)
            if not source:
                continue
            own = compiler_for(cfg, fn["vram"])
            candidates = ([(own["toolchain"], tuple(flags)) for flags in self.flag_variants(
                own["toolchain"], list(own["flags"]), consoles.of(cfg).flag_extras)]
                if flags_only and own["toolchain"] in {tc for tc, _ in profiles}
                else profiles)
            if not candidates:
                continue
            candidates = sorted(set(candidates) | {(own["toolchain"], tuple(own["flags"]))})
            digest = self._compiler_comparison_digest(proj, fn, source, candidates)
            if prior.get(fn["id"]) == digest:
                skipped += 1
            else:
                pending.append((fn, source, candidates, digest))
            if scanned % 25 == 0:
                progress({"phase": "eligibility", "checked": scanned, "scan_total": len(rows),
                          "eligible": len(pending), "skipped": skipped})
        results = []
        improved = exact = applied = 0
        # J50: the wide laps ride light (93rd patch): the project read rides once above the lap,
        # not a fetch per pending function
        proj = self._project(slug)
        for index, (fn, source, candidates, digest) in enumerate(pending, 1):
            check_cancel()
            baseline = (max(0.0, 100 * (1 - fn["best_score"] / max(1, (fn["n_insns"] or 0) * 100)))
                        if fn["best_score"] is not None else None)
            best = baseline
            best_profile = None
            ranked = []
            # J52: the whole machine works (95th patch): the candidates judge wide together on the
            # judge lanes (the compile slot gate still paces the compiles themselves) instead of one
            # at a time, the header read once per function, the digest carried in the pending tuple
            # (the lap re-derived both per candidate, so the machine never filled)
            context = self._context(proj["id"], fn["unit"])  # a row, or None: the saving is never a requirement
            header = context["header"] if context is not None else None
            verdicts = self._judge_wide(
                candidates, lambda pair, fn=fn, source=source, header=header: _judged(self._judge_with, proj, fn,
                                                                                       pair[0], list(pair[1]),
                                                                                       source, header))
            for n, ((tc, flags), (matched, diff, _)) in enumerate(zip(candidates, verdicts), 1):
                percent = 100.0 if matched else diff.percent if diff is not None else None
                ranked.append({"toolchain": tc, "flags": list(flags), "percent": percent, "exact": matched})
                if percent is not None and (best is None or percent > best + 0.001):
                    best = percent
                    best_profile = [tc, list(flags)]
                progress({"phase": "testing", "function": fn["name"], "tested": n,
                          "combinations": len(candidates), "completed": index - 1, "total": len(pending),
                          "before": baseline, "best": best, "profile": best_profile,
                          "improved": improved, "exact": exact, "skipped": skipped})
            ranked.sort(key=lambda r: (not r["exact"], r["percent"] is None,
                                       -(r["percent"] or 0), r["toolchain"], r["flags"]))
            own = compiler_for(self.cfg(proj), fn["vram"])
            result = {"function": fn["name"], "before": baseline, "best": best,
                      "before_profile": [own["toolchain"], list(own["flags"])],
                      "profile": best_profile, "improved": best_profile is not None,
                      "exact": any(r["exact"] for r in ranked), "ranked": ranked,
                      "candidates": [[tc, list(flags)] for tc, flags in candidates],
                      "flags_only": flags_only, "used_profiles_only": used_profiles_only,
                      "applied": False, "apply_error": ""}
            check_cancel()
            with self.store.tx() as db:
                db.execute("INSERT OR REPLACE INTO compiler_tests VALUES(?,?,?,?)",
                           (fn["id"], digest, time.time(), json.dumps(result)))
            if result["improved"]:
                improved += 1
                log(f"{fn['name']}: {baseline:.2f}% → {best:.2f}% with {best_profile[0]} {' '.join(best_profile[1])}"
                    if baseline is not None else f"{fn['name']}: best {best:.2f}% with {best_profile[0]} {' '.join(best_profile[1])}")
            if result["exact"]:
                exact += 1
            if auto_apply and best_profile and result["exact"]:
                progress({"phase": "applying", "function": fn["name"], "completed": index - 1,
                          "total": len(pending), "before": baseline, "best": best,
                          "improved": improved, "exact": exact, "skipped": skipped,
                          "applied": applied})
                try:
                    self.apply_compiler_test_result(slug, fn["name"], best_profile[0], best_profile[1])
                    result["applied"] = True
                    applied += 1
                except NetworkError as error:
                    result["apply_error"] = str(error)
                    log(f"{fn['name']}: auto-apply skipped: {error}")
                with self.store.tx() as db:
                    db.execute("UPDATE compiler_tests SET result=? WHERE function_id=?",
                               (json.dumps(result), fn["id"]))
            results.append(result)
            # counts only: /api/job sends the progress every 500 ms, and every result so far grew to megabytes on a
            # large game (#241). The results drawer fetches the saved results (compiler_comparison_results) instead.
            progress({"phase": "testing", "completed": index, "total": len(pending),
                      "improved": improved, "exact": exact, "applied": applied,
                      "skipped": skipped})
        log(f"Finished: {len(pending)} functions tested; {skipped} unchanged skipped; "
            f"{improved} improved, {exact} exact, {applied} applied.")
        # J51: the quiet majors speak up (94th patch): the whole comparison lap says itself in the
        # app's log too, where the story outlives the window that watched it
        logging.getLogger("decompdecomp").info(
            "compilers: %s: %d function(s) compared: %d improved, %d exact, %d applied, %d skipped",
            slug, len(pending), improved, exact, applied, skipped)
        return {"tried": len(pending), "skipped": skipped, "total": len(pending),
                "improved": improved, "confirmed": exact, "applied_count": applied}

    def compiler_comparison_results(self, slug: str) -> list[dict]:  # J29: the house line lands
        """The stored comparison answers, each marked stale when its source has moved on since."""
        proj = self._project(slug)
        rows = self.store.all("SELECT f.*,t.input_digest,t.completed_at,t.result FROM functions f "
                              "JOIN compiler_tests t ON t.function_id=f.id WHERE f.project_id=? "
                              "ORDER BY t.completed_at DESC", proj["id"])
        results = []
        for fn in rows:
            result = json.loads(fn["result"])
            candidates = [(tc, tuple(flags)) for tc, flags in result["candidates"]]
            source = self._source_of(fn)
            stale = not source or fn["input_digest"] != self._compiler_comparison_digest(proj, fn, source, candidates)
            results.append({**result, "completed_at": fn["completed_at"], "stale": stale})
        return results

    def apply_compiler_test_result(self, slug: str, function: str, toolchain: str, flags: list[str]) -> dict:
        """Apply a saved profile to one function only after validating inputs and the fresh byte comparison."""
        self._rom_only(slug, "applying compiler settings")
        proj = self._project(slug)
        fn = self._function(function, slug)
        if fn["status"] in ("matched", "asm"):
            raise NetworkError("This function is no longer unmatched. Run a fresh comparison.")
        if fn["vram"] is None or not fn["size"]:
            raise NetworkError("This function has no isolated address range for compiler settings.")
        saved = self.store.one("SELECT input_digest,result FROM compiler_tests WHERE function_id=?", fn["id"])
        if saved is None:
            raise NetworkError("Run a compiler comparison for this function first.")
        result = json.loads(saved["result"])
        if not any(r["toolchain"] == toolchain and r["flags"] == flags and r["percent"] is not None
                   for r in result["ranked"]):
            raise NetworkError("Choose a tested compiler profile.")
        candidates = [(tc, tuple(candidate_flags)) for tc, candidate_flags in result["candidates"]]
        source = self._source_of(fn)
        if not source or saved["input_digest"] != self._compiler_comparison_digest(proj, fn, source, candidates):
            raise NetworkError("Code or build inputs changed. Run a fresh comparison before applying.")
        if self.store.one("SELECT 1 FROM claims WHERE function_id=?", fn["id"]):
            raise NetworkError("An agent is working on this function. Apply the result after it finishes.")
        others = self.store.all("SELECT id,vram FROM functions WHERE project_id=? AND vram>=? AND vram<?",
                                proj["id"], fn["vram"], fn["vram"] + fn["size"])
        if any(r["id"] != fn["id"] for r in others):
            raise NetworkError("Another function shares this address range; settings cannot be isolated safely.")
        matched, diff, _ = self._judge_with(proj, fn, toolchain, flags, source)
        if diff is None or (not matched and fn["best_score"] is not None and diff.score >= fn["best_score"]):
            raise NetworkError("These settings no longer improve this function. Run a fresh comparison.")
        default = self.cfg(proj)["compiler"]
        is_default = toolchain == default["toolchain"] and flags == default["flags"]
        # split: the functions around this one in a range keep the range's compiler (a default winner just leaves
        # this function out of it)
        self.set_compiler_ranges(slug, [[fn["vram"], fn["vram"] + fn["size"]]],
                                 None if is_default else toolchain, flags, split=True)
        agent, _ = self.local_agent("autopilot")
        self.try_quietly(agent, self._project(slug), self._function(function, slug), source)
        fresh = self._function(function, slug)
        current_source = self._source_of(fresh)
        current_digest = (self._compiler_comparison_digest(self._project(slug), fresh,
                          current_source, candidates) if current_source else saved["input_digest"])
        with self.store.tx() as db:
            row = db.execute("SELECT result FROM compiler_tests WHERE function_id=?", (fn["id"],)).fetchone()
            if row:
                updated = json.loads(row["result"])
                updated["applied"] = True
                db.execute("UPDATE compiler_tests SET result=?,input_digest=? WHERE function_id=?",
                           (json.dumps(updated), current_digest, fn["id"]))
        return {"function": function, "matched": fresh["status"] == "matched"}

    def survey_compilers(self, slug: str, log=lambda line: None, limit: int = 400, state: dict | None = None) -> dict:
        """The judge's part of the compiler map. Agents' C for functions that don't match yet, built with each other
        compiler the project uses: C that matches the game with another compiler (and not with today's) confirms that
        compiler for its function. Contradicted functions first, then the closest attempts; C already tried is
        skipped. Then each run of the map with confirmations becomes a suggestion, checked like an agent's."""
        self._rom_only(slug, "the compiler survey")
        proj = self._project(slug)
        if self.compiler_map(proj) is None:
            raise NetworkError("the compiler map reads MIPS code (PlayStation 2, PlayStation, N64) for now")
        cmap = self.compiler_map(proj)
        cfg = self.cfg(proj)
        candidates = sorted({(cfg["compiler"]["toolchain"], tuple(cfg["compiler"]["flags"]))}
                            | {(r["toolchain"], tuple(r["flags"])) for r in cfg.get("compiler_ranges", [])})
        old = cfg.get("compiler_survey") or {}
        tried, confirmed = dict(old.get("tried", {})), dict(old.get("confirmed", {}))
        rows = self.store.all("SELECT * FROM functions WHERE project_id=? AND status NOT IN ('matched', 'asm') AND n_insns>=?",
                              proj["id"], self.SURVEY_MIN_INSNS)
        rows.sort(key=lambda f: (f["vram"] not in cmap.contradicted, f["best_score"] if f["best_score"] is not None else 1 << 30))
        state = state if state is not None else {}
        n = found = 0
        rides: list = []  # (fn, source, digest, today, others): one lap per function worth a try
        for fn in rows:
            if len(rides) >= limit:
                break
            source = self._source_of(fn)
            if not source:
                continue
            digest = hashlib.sha1(source.encode()).hexdigest()[:16]
            if tried.get(str(fn["vram"])) == digest:
                continue
            own = compiler_for(cfg, fn["vram"])
            today = (own["toolchain"], tuple(own["flags"]))
            # J52: the whole machine works (95th patch): the survey's other candidates judge wide
            # together, then today's compiler confirms the one hit serially: one candidate at a
            # time kept the survey's lap on a single core
            others = [pair for pair in candidates if pair != today]
            rides.append((fn, source, digest, today, others))
        # J54: the checks ride together (97th patch) - the WHOLE window rides at once now: every
        # function's other candidates flatten into one judge-lane pass (the J52 per-function wide
        # lap was still one function at a time), the fold per function keeping the old books and
        # today's serial confirmation of its one hit where the serial road kept it
        flat = [(fn, source, pair) for fn, source, _, _, others in rides for pair in others]
        verdicts = self._judge_wide(flat, lambda ride: self._judge_with(proj, ride[0], ride[2][0],
                                                                       list(ride[2][1]), ride[1])[0])
        at = 0
        for fn, source, digest, today, others in rides:
            n += 1
            hits = {pair for pair, ok in zip(others, verdicts[at:at + len(others)]) if ok}
            at += len(others)
            hit = next((pair for pair in others if pair in hits), None)
            # it matches with today's compiler too: no evidence (and an agent's next compile matches it)
            if hit is not None and not self._judge_with(proj, fn, today[0], list(today[1]), source)[0]:
                confirmed[str(fn["vram"])] = [hit[0], list(hit[1])]
                found += 1
                log(f"{fn['name']}: its C matches the game with {self._short(hit)}, not with {self._short(today)}")
            tried[str(fn["vram"])] = digest
            state.update(tried=n, confirmed=found)
            if n % 25 == 0:
                log(f"{n} functions tried, {found} confirmed")
        self._update_cfg(slug, lambda c: c.__setitem__("compiler_survey", {"tried": tried, "confirmed": confirmed,
                                                                           "t": time.time()}))
        suggested = self._suggest_from_map(proj, confirmed)
        for line in suggested:
            log(line)
        if found:
            with self.store.tx() as db:
                self._event(db, proj["id"], None, "compiler",
                            f"the compiler survey: {found} function(s) match with another compiler than today's")
        return {"tried": n, "confirmed": found, "suggested": suggested}

    def _suggest_from_map(self, proj, confirmed: dict) -> list[str]:
        """Each run of the map that the judge says another compiler built, as a suggestion from the autopilot (applied
        by itself only where the user lets proven compiler changes apply; checked against matched functions)."""
        proj = self._project(proj["slug"])  # its settings as the survey left them
        cmap = self.compiler_map(proj, fresh=True)  # with the survey's confirmations
        agent, _ = self.local_agent("autopilot")
        out = []
        for run in cmap.proposals(self.RANGE_PROOF_BYTES, self.RANGE_PROOF_FUNCTIONS):
            proof = next((int(a) for a, lab in sorted(confirmed.items())
                          if run.start <= int(a) < run.end and compilermap.kind((lab[0], tuple(lab[1]))) == compilermap.kind(run.label)), None)
            if proof is None:
                continue
            fn = self.store.one("SELECT * FROM functions WHERE project_id=? AND vram=?", proj["id"], proof)
            source = self._source_of(fn) if fn else None
            if not source:
                continue
            tc, flags = confirmed[str(proof)][0], tuple(confirmed[str(proof)][1])
            text = (f"The compiler map: {run.functions} functions at 0x{run.start:X}-0x{run.end:X} look built by "
                    f"{self._short((tc, flags))}; {run.confirmed} of them match the game with it and not with today's "
                    f"compiler ({fn['name']}'s C is the check).")
            try:
                said = self.suggest(agent, proj["slug"], text, compiler=tc, flags=" ".join(flags), function=fn["name"],
                                    ranges=f"0x{run.start:X}-0x{run.end:X}", source=source)
            except NetworkError as e:
                said = f"not suggested: {e}"
            out.append(f"0x{run.start:X}-0x{run.end:X} {self._short((tc, flags))}: {said}")
        return out

    def _compiler_brief(self, fn, proj) -> list[str]:
        """What get_function says when the map disagrees with the compiler a function is built with."""
        try:
            cmap = self.compiler_map(proj)
        except Exception:  # never stands between an agent and the function
            logging.getLogger("decompdecomp").exception("the compiler map failed")
            return []
        if cmap is None or fn["status"] == "matched":
            return []
        own = compiler_for(self.cfg(proj), fn["vram"])
        today = (own["toolchain"], tuple(own["flags"]))
        looks = cmap.of.get(fn["vram"])
        lines = []
        if looks and compilermap.kind(looks) != compilermap.kind(today):
            lines.append(f"The compiler map says this part of the game looks built by {self._short(looks)}, not "
                         f"{self._short(today)}: if it won't match, try_compiler(\"{fn['name']}\", \"{looks[0]}\", "
                         f"\"{' '.join(looks[1])}\").")
        if fn["vram"] in cmap.contradicted:
            habits = ", ".join(cmap.never.get(compilermap.kind(today), []))
            lines.append(f"Its code shows a habit {self._short(today)} never has here ({habits}): it was probably "
                         f"built by another compiler. compiler_map() shows which compilers this game uses.")
            lines.extend(self.rangechecks.task_text(c, fn["name"]) for c in self.rangechecks.checks_on(proj, fn["vram"]))  # J31: the shape sharpens
        return ["", "### Compiler"] + lines if lines else []

    def suggest(self, agent: Agent, slug: str, text: str, compiler: str = "", flags: str = "",
                function: str | None = None, ranges: str = "", source: str = "") -> str:
        """A change to the project's setup an agent can't make itself (the compiler, its flags, anything), for the user
        to apply or dismiss. With a compiler and a function whose C is ready, it's checked first: that C, built with the
        suggested compiler, matches the game or doesn't (GTA San Andreas: agents said EE-GCC 2.96, then 2.95.3). The
        same compiler and flags suggested again counts as another agent agreeing. `ranges` ("0x10BFD0-0x10CD40, ..."):
        the compiler built those address ranges only (a game built by several compilers). With `function`, it is kept
        with the suggestion and the claim queue hands that function out first while the suggestion is open."""
        text = " ".join(text.split())[:1000]
        spans = parse_ranges(ranges)
        if spans and not compiler:
            raise NetworkError("say which compiler built those ranges (compiler=...)")
        if not text:
            raise NetworkError("say what should change, and what you saw that says so")
        proj = self._project(slug)
        cfg = self.cfg(proj)
        tc, flag_list, check = None, [], None
        if compiler and self.filecompilers.applies(slug):  # its files each have one: a range is checked on files
            return self.filecompilers.suggest(agent, slug, text, compiler, function, ranges)
        if compiler:
            if self.fork_slug(slug):
                raise NetworkError("a fork builds with its project's own compilers: suggest the change in words only")
            tc = self._toolchain_named(cfg, compiler)
            flag_list = flags.split() or consoles.default_flags(cfg, tc)
            if not spans and (tc, flag_list) == (cfg["compiler"]["toolchain"], cfg["compiler"]["flags"]):
                raise NetworkError("that's already the project's compiler and flags")
            if function:
                check = self._check_compiler(proj, tc, flag_list, function, source)
                if _RE19_SEARCH_1.search( check):
                    raise NetworkError(f"not suggested: {check.removeprefix('checked: ')}. Test compilers with "
                                       "try_compiler first; suggest the one its C matches with")

        def change(cfg):  # J29: the house line lands
            """Fold a suggestion onto the board: word-alike plain rows back each other, twins reuse one row."""
            items = cfg.setdefault("suggestions", [])
            same = next((s for s in items if tc and s["status"] == "open" and s["toolchain"] == tc
                         and s["flags"] == flag_list and s.get("ranges", []) == spans), None)
            if same is None and not tc and not spans:
                # J16: a plain-text repeat of an open row's wording backs it — the live board carried dozens
                # of one-agree rows nobody voted on, one per worker, all saying the same words
                same = next((s for s in items if s["status"] == "open" and not s.get("toolchain")
                             and (s.get("text") or "") == text), None)
                if same is not None:
                    merged.append(same)
            if same is None:
                same = {"id": max((s["id"] for s in items), default=0) + 1, "text": text, "toolchain": tc,
                        "flags": flag_list, "ranges": spans, "agents": [], "check": None, "status": "open",
                        "t": time.time()}
                items.append(same)
            same["agents"] = sorted({*same["agents"], agent.name})
            if function:               # J7: the suggestion's function rides the head of the claim queue
                same["function"] = function
            if check and (not same["check"] or "matches the game" in check):
                same["check"] = check
            found.append(same)
        found: list[dict] = []
        merged: list[dict] = []
        # J10's two reads of the board before the receipt lands: the row this receipt would MERGE with
        # (suggesting the same compiler and flags again is a vote, not a twin), and a different open
        # suggestion already carrying this function (a second receipt splits the count and buries both).
        # J11/J16: a plain no-compiler repeat of an open row's wording MERGES into it above — the live
        # board's one-agree rows were mostly exact text repeats nobody voted on.
        same_now = next((x for x in cfg.get("suggestions") or [] if tc and x["status"] == "open"
                         and x["toolchain"] == tc and x["flags"] == flag_list
                         and x.get("ranges", []) == spans), None)
        prior = [x for x in cfg.get("suggestions") or [] if x["status"] == "open"
                 and function and x.get("function") == function
                 and x is not same_now]
        twin = ""
        if prior and same_now is None:
            oldest = min(prior, key=lambda x: x.get("t") or 0)
            twin = (f" Suggestion #{oldest['id']} already rides {function or 'the same wording'}"
                    + (f" (filed {_ago(oldest.get('t'))})" if oldest.get("t") else "")
                    + ": suggesting the same compiler and flags again counts your agreement on its receipt - "
                    "a second one-line twin only splits the count and buries the board.")
        votes = ""
        if same_now is not None and tc:                       # this call merged into a receipt that exists
            n_back = len(same_now["agents"]) + 1              # the merge adds this agent's own name
            votes = f" {n_back} agent(s) now back it"
        # J17: a different wording of the same ground — named on the receipt, not merged (words differ, the
        # live board filed twins like #82/#86 saying one fix two ways; the digest names them as same ground too)
        near = ""
        if same_now is None and not tc and not spans:
            sig = " ".join(text.split()[:8]).lower()
            hit = next((x for x in cfg.get("suggestions") or [] if x["status"] == "open"
                        and not x.get("toolchain")
                        and " ".join((x.get("text") or "").split()[:8]).lower() == sig), None)
            if hit is not None:
                near = (f" Suggestion #{hit['id']} looks like the same ground in different words: "
                        "decisions() shows both, and agreeing with either counts the same.")
        self._update_cfg(slug, change)
        s = found[0]
        note = f" ({check})" if check else ""
        ride = " Its function rides the head of the claim queue." if function else ""
        board = f" Suggestion #{s['id']} is on the board; decisions() shows where it stands."  # J9
        if merged:  # J16: the wording already had its row: this receipt backs it, it doesn't twin it
            return (f"Suggested: suggestion #{s['id']}'s wording already rides the board"
                    + (f" (filed {_ago(s.get('t'))})" if s.get("t") else "")
                    + f" - your receipt counts as your agreement on it, {len(s['agents'])} agent(s) backing it "
                    "now, and a one-line twin would only split the count and bury the board. decisions() shows "
                    "where it stands.")
        if votes and self.auto_adjusts(proj) and len(s["agents"]) < self.AGREE and not spans:
            votes += " - one more backer and the app can apply it by itself"
        route = "" if (tc or spans or function) else \
            " A note the whole fleet should read rides add_note or facts() instead; the user reads this board."  # J16
        if spans and tc:  # a hypothesis: its neighbours decide (rangecheck.py), not its size
            return f"Suggested.{note}{ride} " + self.rangechecks.propose(proj, s, function, tc, flag_list,
                                                                         spans, source) + board + twin
        if tc and self.auto_adjusts(proj) and ("matches the game" in (s["check"] or "") or len(s["agents"]) >= self.AGREE):
            try:
                self.resolve_suggestion(slug, s["id"], apply=True, guard=True)
            except NetworkError as e:  # it would break matched code: it waits for the user
                return f"Suggested, not applied by itself: {e}.{note}{board}"
            where = f"{', '.join(f'0x{a:X}-0x{b:X}' for a, b in spans)} build" if spans else "the project builds"
            return (f"Applied (the user lets agreed compiler changes apply themselves): {where} with "
                    f"{consoles.compiler_name(tc)} {' '.join(flag_list)} from now on.{note}{ride}"
                    f" That was suggestion #{s['id']}, closed the moment it agreed.")
        return (f"Suggested: the user sees it on the project page and can apply it."
                f"{note}{ride}{board}{twin}{votes}{route}{near}")

    def auto_adjusts(self, proj) -> bool:
        """Whether this project's proven compiler suggestions apply by themselves: the project's own setting (a game
        whose agents keep finding quirks, like Ridge Racer V, wants it off while another wants it on), else the app's
        older global one, which projects without their own keep."""
        own = self.cfg(proj).get("auto_compiler")
        return self.auto_compiler if own is None else bool(own)

    def compiler_answer(self, slug: str, check_now: bool = False, *, include_functions: bool = True) -> dict:
        """Which compiler built the game, as one answer for the GUI: the project's compiler, the parts built with
        another one (each with what checking it said), and the stretches whose code looks like another compiler's
        that nothing applies yet. The app does the checking itself: the judge's survey runs in the background when
        it's older than SURVEY_AGAIN_SECONDS, and every applied range gets looked at again once. "Survey again" and
        "Check the applied ranges" were buttons nobody could say when to press, the owner and their author included.
        `check_now`: both at once, whatever their age."""
        if self.fork_slug(slug):  # a project whose source files each have a compiler (PC, DS): the files are its parts
            files = self.filecompilers
            if files.applies(slug):  # the survey and the checks, as below, over its files (app/filecompilers.py)
                last = self.cfg(self._project(slug)).get("file_survey") or {}
                if len(files.candidates(slug)) > 1 and (check_now or time.time() - (last.get("t") or 0) >
                                                         self.SURVEY_AGAIN_SECONDS):
                    files.start_survey(slug)
                if check_now:
                    files.recheck(slug)
            return self.forks.compiler_answer(slug, include_functions=include_functions)
        self._rom_only(slug, "the compiler answer")
        self.rangechecks.normalise(slug)  # (#260: a saved "checking" with no run behind it never spins the panel)
        proj = self._project(slug)
        cfg = self.cfg(proj)
        main = (cfg["compiler"]["toolchain"], tuple(cfg["compiler"]["flags"]))
        ranges = cfg.get("compiler_ranges", [])
        cmap = self.compiler_map(proj)  # None: not MIPS code (no map, no survey)
        state = self.surveys.get(slug) or {}
        if cmap is not None:
            last = cfg.get("compiler_survey") or {}
            several = len({main} | {(r["toolchain"], tuple(r["flags"])) for r in ranges}) > 1  # (one compiler: nothing to try)
            if several and state.get("state") != "running" and (check_now or time.time() - (last.get("t") or 0) > self.SURVEY_AGAIN_SECONDS):
                state = self.start_survey(slug)
            audited = {(tuple(map(tuple, c["spans"])), c["toolchain"]) for c in cfg.get("range_checks", []) if c.get("audit")}
            if ranges and (check_now or any((((r["start"], r["end"]),), r["toolchain"]) not in audited for r in ranges)):
                self.rangechecks.audit(proj)
                cfg = self.cfg(self._project(slug))
        checks = cfg.get("range_checks", [])
        audits = {tuple(map(tuple, c["spans"])): c for c in checks if c.get("audit")}
        parts = []
        function_rows = sorted(self.rangechecks._rows(proj), key=lambda f: f["vram"])
        addresses = [f["vram"] for f in function_rows]
        for r in ranges:
            c = audits.get(((r["start"], r["end"]),)) or {}
            members = function_rows[bisect_left(addresses, r["start"]):bisect_left(addresses, r["end"])]
            parts.append({"start": r["start"], "end": r["end"], "compiler": consoles.compiler_name(r["toolchain"]),
                          "flags": " ".join(r["flags"]), "flag_list": list(r["flags"]), "toolchain": r["toolchain"],
                          "default": (r["toolchain"], tuple(r["flags"])) == main,
                          "family": toolchains.compiler_family(r["toolchain"]) or r["toolchain"],
                          "functions": len(members),
                          **({"function_list": [{k: f[k] for k in ("name", "vram", "status")} for f in members]}
                             if include_functions else {}),
                          "check": c.get("status", ""), "said": c.get("said", "")})
        elsewhere = sorted((r for r in (cmap.runs if cmap else []) if r.differs()), key=lambda r: -r.functions)
        ordered = sorted(ranges, key=lambda r: r["start"])
        starts = [r["start"] for r in ordered]
        disjoint = all(a["end"] <= b["start"] for a, b in zip(ordered, ordered[1:]))
        def uses_default(fn):  # J29: the house line lands
            """True when a function sits in the project's default compiler, its ranges included."""
            if disjoint:
                index = bisect_right(starts, fn["vram"]) - 1
                part = ordered[index] if index >= 0 and fn["vram"] < ordered[index]["end"] else None
                own = part or cfg["compiler"]
            else:
                own = compiler_for(cfg, fn["vram"])
            return (own["toolchain"], tuple(own["flags"])) == main
        default_rows = [f for f in function_rows if uses_default(f)]
        has_map = cmap is not None
        # the compiler's name and its flags apart: "built with KMC GCC 2.7.2" reads at a glance, the flags are details
        # (`mips` is what older pages called this fact: a map now also covers a project's source files, PC and DS)
        return {"compiler": consoles.compiler_name(main[0]), "flags": " ".join(main[1]), "parts": parts,
                **({"default_function_list": [dict(f) for f in default_rows]} if include_functions else {}),
                "default_functions": len(default_rows), "compiler_map": has_map, "mips": has_map,
                "elsewhere": [{"start": r.start, "end": r.end, "compiler": self._short(r.label), "functions": r.functions,
                               "confirmed": r.confirmed} for r in elsewhere[:self.ANSWER_STRETCHES]],
                "elsewhere_count": len(elsewhere),
                "checking": (state.get("state") == "running" or self.rangechecks.working(slug)
                             or any(c["status"] == "checking" for c in checks)),
                "survey": {"state": state.get("state"), "tried": len((cfg.get("compiler_survey") or {}).get("tried", {})),
                           "confirmed": len((cfg.get("compiler_survey") or {}).get("confirmed", {})),
                           "running_tried": state.get("tried", 0), "t": (cfg.get("compiler_survey") or {}).get("t")},
                "checks": [{"id": c["id"], "audit": bool(c.get("audit")), "status": c["status"], "said": c.get("said") or "",
                            "ranges": c["spans"], "compiler": self._short((c["toolchain"], tuple(c["flags"])))} for c in checks]}

    def install_compilers(self, slug: str, accept_license: bool, retest: bool = True, log=print) -> dict:
        """Every compiler of the project's console the app installs and this computer lacks (a proprietary one only
        with the user's consent), then, unless the user picked the compiler (`retest`), the compiler test again with
        all of them: the import's test could only try what was installed, and a guess from the program alone can
        miss (a game linked by CodeWarrior was GCC's code). Returns what was installed, left out, and the test's
        counts."""
        proj = self._project(slug)
        console = self.console(proj)
        installed, left_out = [], []
        for tid in console.installable_compilers():
            if toolchains.installed(tid) is not None:
                continue
            if toolchains.get(tid).proprietary and not accept_license:
                left_out.append(tid)
                continue
            log(f"installing {consoles.compiler_name(tid)}")
            toolchains.install(tid, accept_license=accept_license, log=log)
            installed.append(tid)
        if left_out:
            log(f"left out, as proprietary: {', '.join(consoles.compiler_name(t) for t in left_out)}")
        counts = self.test_compilers(slug, console.installable_compilers(), log=log) if retest and self.is_rom(proj) else {}
        return {"installed": installed, "left_out": left_out, "test": counts}

    def set_auto_adjust(self, slug: str, on: bool) -> None:  # J29: the house line lands
        """Turn the project's automatic compiler adjustments on or off."""
        self._update_cfg(slug, lambda cfg: cfg.__setitem__("auto_compiler", bool(on)))

    def _toolchain_named(self, cfg: dict, compiler: str) -> str:  # J29: the house line lands
        """Resolve a compiler's name to its platform's own id, refusing in words when it isn't one of them."""
        names = [c.id for c in consoles.of(cfg).compilers]
        tc = next((t for t in names if compiler.strip().lower() in (t, consoles.compiler_name(t).lower())), None)
        if tc is None:
            raise NetworkError(f"no compiler {compiler!r} for this game; its platform's: {', '.join(names)}")
        return tc

    def _check_compiler(self, proj, toolchain: str, flags: list[str], function: str, source: str = "") -> str:
        """Whether a function's C (`source`, else its best attempt, else its latest) matches the game when built with
        this compiler."""
        fn = self._function(function, proj["slug"])
        source = source.strip() or self._source_of(fn)
        if not source:
            return f"not checked: {fn['name']} has no attempt yet"
        ok, d, _ = self._judge_with(proj, fn, toolchain, flags, source)
        if d is None:
            return f"checked: {fn['name']}'s C doesn't compile with it"
        return f"checked: {fn['name']}'s C {'matches the game byte for byte' if ok else 'does not match'} with it"

    RANGE_PROOF_BYTES, RANGE_PROOF_FUNCTIONS = 256, 3

    def try_compiler(self, agent: Agent, slug: str, function: str, compiler: str, flags: str = "",
                     source: str = "", label: str = "", grid: str = "") -> str:
        """A function's C (`source`, else its best attempt) built with another compiler and flags, judged like an
        attempt but never kept as one: nothing is scored or banked, only history(function) lists the probe so the
        next agent knows this road was walked. `label` names the variant tried (a spelling, a hunch) and is kept
        with the probe: the name shows in history(function), so a probe grid reads as a story instead of raw
        compiler/flags pairs. Work out which compiler built a part of the game this way before
        suggesting it (on GTA San Andreas an agent tried compilers by suggesting them: 128 of its 149 suggestions
        were disproved)."""
        if grid.strip():  # the grid: every candidate spelling under the one compiler, one call, one ranked answer
            if source.strip():
                raise NetworkError("pass either source (one spelling) or grid (the many), not both")
            return self._probe_grid(agent, slug, function, compiler, flags, grid)
        if self.fork_slug(slug):  # where the project lets each file have its own compiler (DS), the fork engine's
            return self.forks.try_compiler(agent, slug, function, compiler, flags, source, label)
        proj = self._project(slug)
        cfg = self.cfg(proj)
        tc = self._toolchain_named(cfg, compiler)
        flag_list = flags.split() or consoles.default_flags(cfg, tc)
        fn = self._function(function, slug)
        source = source.strip() or self._source_of(fn)
        if not source:
            raise NetworkError(f"{fn['name']} has no attempt yet: pass the C as source")
        ok, d, problem = self._judge_with(proj, fn, tc, flag_list, source)
        self._record_probe(agent, fn, tc, flag_list, source, (d.score if d is not None else None), ok, label)
        what = f"{consoles.compiler_name(tc)} {' '.join(flag_list)}"
        if d is None:
            return f"{what}: doesn't compile:\n{problem.strip()[-1500:]}"
        if ok:
            banked = self.rangechecks.tried(proj, fn, tc, flag_list, source, True)
            return (f"{what}: MATCHES the game byte for byte. Suggest it: suggest(compiler=\"{tc}\", flags=\"{' '.join(flag_list)}\", "
                    f"function=\"{fn['name']}\", ranges=<the address range it built>, source=<this C>)"
                    + self.rangechecks.probe_tail(banked))
        if fed := self.rangechecks.feeds(proj, fn):  # J11: a probe that missed still faces the check it
            c = min(fed, key=lambda x: (x.get("t") or 0, x.get("id") or 0))  # could settle — say which, and
            n = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))  # its recipe
            where = ", ".join(f"0x{a:X}-0x{b:X}" for a, b in c.get("spans") or [])
            miss_tail = ("\n🎯 this probe didn't settle range check #" + str(c["id"]) + " ("
                         + self._short((c["toolchain"], tuple(c["flags"])))
                         + (f" over {where}" if where else "")
                         + (f", weighing since {_ago(c.get('t'))})" if c.get("t") else "")
                         + (f", {n} verdict(s) banked" if n else "")
                         + ": a probe that MATCHES here settles it claim-free — try_compiler(\""
                         + fn["name"] + "\", \"" + c["toolchain"] + "\", \""
                         + " ".join(c["flags"]) + "\") is the one that confirms it)")
        else:
            miss_tail = ""
        return (f"{what}: score {d.score} ({d.percent:.1f}%), not a match\n{d.render(context=1, max_rows=40)}"
                + miss_tail)

    def _record_probe(self, agent: Agent, fn, toolchain: str, flags: list[str], source: str,
                      score: int | None, ok: bool, label: str = "") -> None:
        """One try_compiler judgement for the ledger (history): never scored, never a best attempt — a probe is how
        the next agent sees which spellings, compilers and flag sets already lost, instead of re-running them."""
        with self.store.tx() as db:
            db.execute("INSERT INTO probes(function_id,agent_id,compiler,flags,score,matched,source_id,label,created_at) "
                       "VALUES(?,?,?,?,?,?,?,?,?)",
                       (fn["id"], agent.id, toolchain, " ".join(flags), score, int(ok),
                        hashlib.sha1(source.strip().encode()).hexdigest()[:12], label.strip()[:80], time.time()))

    def _grid_entries(self, grid: str) -> list[tuple[str, str]]:
        """Split a grid into its labelled candidates: one "### <label>" line before each candidate's C."""
        entries, label, buf = [], None, []
        for line in grid.splitlines():
            if line.startswith("###"):
                new = line[3:].strip()[:80]
                if not new:
                    raise NetworkError('a grid names every candidate first: one "### <label>" line before its C')
                if label is not None:
                    entries.append((label, "\n".join(buf).strip()))
                elif any(l.strip() for l in buf):
                    raise NetworkError('a grid names every candidate first: one "### <label>" line before '
                                       "its C (this C sits before the first name)")
                label, buf = new, []
            else:
                buf.append(line)
        if label is not None:
            entries.append((label, "\n".join(buf).strip()))
        if label is None and any(l.strip() for l in buf):
            raise NetworkError('a grid names every candidate first: one "### <label>" line before its C')
        if not entries:
            raise NetworkError('a grid is empty: pass candidates, each a "### <label>" line followed by its C')
        if any(not c for _, c in entries):
            raise NetworkError("a grid candidate has no C: every '### <label>' line needs its spelling after it")
        return entries

    def _probe_grid(self, agent: Agent, slug: str, function: str, compiler: str, flags: str, grid: str) -> str:
        """try_compiler's spelling grid: every candidate compiled under the one compiler and flags, each probed
        exactly like the single call (nothing scored or banked; the probe ledger is all that changes), ONE
        answer ranked best first. The fleet's probe-grid move in one call: the gateway's per-call pacing goes
        to the judge's compiles, not to the round trips."""
        if self.fork_slug(slug):
            raise NetworkError("a grid probes spellings under one compiler; a fork's files each keep their own: "
                               "probe one spelling at a time there")
        proj = self._project(slug)
        cfg = self.cfg(proj)
        tc = self._toolchain_named(cfg, compiler)
        flag_list = flags.split() or consoles.default_flags(cfg, tc)
        fn = self._function(function, slug)
        entries = self._grid_entries(grid)
        cut, entries = entries[GRID_MAX:], entries[:GRID_MAX]
        what = f"{consoles.compiler_name(tc)} {' '.join(flag_list)}"
        rows, best, fed_by_label = [], None, {}

        def probed(entry):
            label, cand = entry
            return label, cand, *self._judge_with(proj, fn, tc, flag_list, cand)

        for label, cand, ok, d, problem in self._judge_wide(entries, probed):  # J43: the probe grid goes wide
            self._record_probe(agent, fn, tc, flag_list, cand, (d.score if d is not None else None), ok, label)
            if d is None:
                tail = problem.strip().splitlines()[-1][:120] if problem.strip() else "nothing to compile"
                rows.append((2, len(rows), label, f"doesn't compile: {tail}"))
            elif ok:
                fed_by_label[label] = self.rangechecks.tried(proj, fn, tc, flag_list, cand, True)
                rows.append((-1, len(rows), label, "MATCHES the game byte for byte"))
            else:
                rows.append((0, d.score * 100 + len(rows), label, f"score {d.score} ({d.percent:.1f}%), not a match"))
                if best is None or d.score < best[0]:
                    best = (d.score, d.render(context=1, max_rows=20), label)
        rows.sort(key=lambda r: (r[0], r[1]))
        out = [f"### probe grid on {fn['name']}: {len(entries)} spelling{'' if len(entries) == 1 else 's'} "
               f"under {what}",
               "best first (a match ranks on top with its suggest line; every candidate probed exactly like "
               "try_compiler, and history() lists each with its label):"]
        first_match = next((r[2] for r in rows if r[3].startswith("MATCHES")), None)
        for i, (_, _, label, text) in enumerate(rows, 1):
            line = f"{i}. {label}: {text}"
            if label == first_match:
                line += (f". Suggest it: suggest(compiler=\"{tc}\", flags=\"{' '.join(flag_list)}\", "
                         f"function=\"{fn['name']}\", ranges=<the address range it built>, source=<that spelling>)")
                line += self.rangechecks.probe_tail(fed_by_label.get(label, []))
            out.append(line)
        if best is not None and first_match is None:
            out.append(f"the closest miss ({best[2]})'s rows:")
            out.append(best[1])
        if cut:
            out.append(f"... and {len(cut)} more candidate{'' if len(cut) == 1 else 's'} were cut: "
                       f"{GRID_MAX} max per grid (finish them in a second call)")
        return "\n".join(out)


    def flag_variants(self, toolchain: str, base: list[str], more: tuple[str, ...] = ()) -> list[list[str]]:
        """The flags worth trying for a function on this compiler: its optimisation levels, small data on and off
        (MIPS GCC's -G; CodeWarrior's -sdatathreshold), and the few options that change the shape of code most.
        Each variant changes the project's flags in one place, so what matches says which flag it was. `more`: the
        console's own (Console.flag_extras)."""
        family = next((f for prefix, f in FLAG_FAMILIES if toolchain.startswith(prefix)), "gcc")
        levels, extras = FLAG_LEVELS[family], FLAG_EXTRAS[family] + tuple(more)
        current = next((f for f in base if f in levels), None)
        out = [base]
        out.extend([level if f == current else f for f in base] if current else [*base, level] for level in levels if level != current)  # J31: the shape sharpens
        if family in ("gcc", "ee", "snc"):
            small = next((f for f in base if f.startswith("-G") and f[2:].isdigit()), None)
            out.extend([f"-G{g}" if f == small else f for f in base] for g in SMALL_DATA_SIZES if small and small != f"-G{g}")  # J31: the shape sharpens
        elif family == "mwcps2" and "-sdatathreshold" in base:
            at = base.index("-sdatathreshold") + 1
            out.extend(base[:at] + [str(g)] + base[at + 1:] for g in SMALL_DATA_SIZES if base[at] != str(g))  # J31: the shape sharpens
        out += [[*base, extra] for extra in extras if extra not in base]
        return out[:MAX_FLAG_VARIANTS]

    def named_flag_variants(self, toolchain: str, base: list[str], named: str, more: tuple[str, ...] = ()) -> list[list[str]]:
        """The variants of `base` an agent's `named` flags make (search_flags(flags=...)): all of them together, then
        each alone when there are several, each replacing the flag of its kind (an optimisation level the level, -G<n>
        the -G). Only flag_variants' own flags of the compiler may be named: anything else reaches no command line."""
        family = next((f for prefix, f in FLAG_FAMILIES if toolchain.startswith(prefix)), "gcc")
        levels, extras = FLAG_LEVELS[family], FLAG_EXTRAS[family] + tuple(more)
        small = tuple(f"-G{g}" for g in SMALL_DATA_SIZES) if family in ("gcc", "ee", "snc") else ()
        allowed = (*levels, *small, *extras)
        wanted = list(dict.fromkeys(named.split()))
        if bad := [f for f in wanted if f not in allowed]:
            raise NetworkError(f"{bad[0]!r} isn't a flag search_flags tries on {consoles.compiler_name(toolchain)}: "
                               f"name some of {' '.join(allowed)}")
        for kind in (levels, small):
            if len([f for f in wanted if f in kind]) > 1:
                raise NetworkError(f"{' and '.join(f for f in wanted if f in kind)} are one choice: name one of them")

        def put(flags: list[str], flag: str) -> list[str]:
            kind = levels if flag in levels else small if flag in small else ()
            return [f for f in flags if f not in kind and f != flag] + [flag] if kind else \
                (flags if flag in flags else [*flags, flag])
        together = list(base)
        for flag in wanted:
            together = put(together, flag)
        out = [list(base)]
        for v in [together, *([put(list(base), f) for f in wanted] if len(wanted) > 1 else [])]:
            if v not in out:
                out.append(v)
        return out

    def search_flags(self, agent: Agent, slug: str, function: str, compiler: str = "", source: str = "",
                     flags: str = "") -> str:
        """A function's C (its best attempt, or `source`) built with the variants of its compiler's flags
        (flag_variants, or the `flags` an agent named: named_flag_variants), each judged like an attempt and recorded
        nowhere: when the C looks right but won't match, the flags are often what's wrong, and agents tried them one
        compile at a time."""
        if self.fork_slug(slug):  # where the project lets each file have its own flags (PC), the fork engine's
            return self.forks.search_flags(agent, slug, function, compiler, source, flags)
        proj = self._project(slug)
        cfg = self.cfg(proj)
        fn = self._function(function, slug)
        own = compiler_for(cfg, fn["vram"])
        tc = self._toolchain_named(cfg, compiler) if compiler else own["toolchain"]
        base = list(own["flags"]) if tc == own["toolchain"] else consoles.default_flags(cfg, tc)
        variants = self.named_flag_variants(tc, base, flags, consoles.of(cfg).flag_extras) if flags.strip() else \
            self.flag_variants(tc, base, consoles.of(cfg).flag_extras)
        if flags.strip() and len(variants) == 1:
            raise NetworkError(f"{fn['name']} builds with {flags.strip()} already")
        source = source.strip() or self._source_of(fn)
        if not source:
            raise NetworkError(f"{fn['name']} has no attempt yet: pass the C as source")
        results = []
        for variant in variants:
            ok, d, _ = self._judge_with(proj, fn, tc, variant, source)
            if d is not None:
                results.append((0 if ok else max(1, d.score), variant))
        if not results:
            return f"{consoles.compiler_name(tc)}: the C doesn't compile with any of its flag variants"
        results.sort(key=lambda r: r[0])
        lines = [f"- score {score:>5}  {' '.join(flags)}" + ("   ← the project's flags" if flags == base else "")
                 for score, flags in results[:FLAGS_SHOWN]]
        best_score, best = results[0]
        head = f"{consoles.compiler_name(tc)}, {len(results)} flag variants for {fn['name']} (lower is better):\n"
        if best_score == 0 and best != base:
            banked = []
            if tc == own["toolchain"]:
                banked = self.rangechecks.tried(proj, fn, tc, best, source, True)
            return (head + "\n".join(lines) + f"\nIt MATCHES with {' '.join(best)}. Suggest it: suggest(compiler=\"{tc}\", "
                    f"flags=\"{' '.join(best)}\", function=\"{fn['name']}\", ranges=<the address range it built>, "
                    f"source=<this C>)" + self.rangechecks.probe_tail(banked))
        own_score = next((score for score, flags in results if flags == base), None)
        verdict = ("The flags aren't the problem: the project's are as good as any." if own_score == best_score
                   else "Other flags come closer, but none matches: look at the C again first.")
        return head + "\n".join(lines) + "\n" + verdict

    def resolve_suggestion(self, slug: str, sid: int, apply: bool, guard: bool = False) -> None:
        """The user's answer to a suggestion: apply it (a compiler: the project switches to it) or dismiss it."""
        hit = next((s for s in self.cfg(self._project(slug)).get("suggestions", []) if s["id"] == sid), None)
        if hit is None:
            raise NetworkError(f"no suggestion {sid}")
        if apply and hit["toolchain"] and hit.get("ranges") and self.fork_slug(slug):  # (its files: each if it holds)
            self.forks.set_compiler_ranges(slug, hit["ranges"], hit["toolchain"])
        elif apply and hit["toolchain"] and hit.get("ranges"):
            self.set_compiler_ranges(slug, hit["ranges"], hit["toolchain"], hit["flags"])
        elif apply and hit["toolchain"]:
            self.set_compiler(slug, hit["toolchain"], hit["flags"], guard=guard)
        self._update_cfg(slug, lambda cfg: next(s for s in cfg["suggestions"] if s["id"] == sid).__setitem__(
            "status", "applied" if apply else "dismissed"))

    def set_compiler_ranges(self, slug: str, ranges: list[list[int]], toolchain: str | None,
                            flags: list[str] | None = None, reopen: bool = False, split: bool = False) -> list[str]:
        """Address ranges built by another compiler than the rest of the game (replacing ranges they overlap), or
        with toolchain None: those ranges back to the project's compiler. Matched functions that wouldn't match any
        more stop it, unless `reopen` (removing a range the user judged a quirk: Ridge Racer V's two GCC 2.96 ranges
        held two functions whose C only matched with 2.96): then they're open again, their C their best attempt.
        Returns the functions `reopen` opened, so the page can say which the range no longer matches.

        `split`: a range these overlap keeps its parts outside them, at its own compiler, instead of going whole. One
        function's applied comparison result (#241) took a whole range from the functions around it otherwise, matched
        ones too, and with no check, since only the functions inside the new ranges are checked. The page and the
        suggestions name a whole range to replace or remove, so they keep the replacing."""
        if self.fork_slug(slug):
            raise NetworkError("a fork builds with the project's own compilers and flags")
        if toolchain:
            cfg = self.cfg(self._project(slug))
            toolchain = toolchains.get(toolchain).id
            flags = flags or consoles.default_flags(cfg, toolchain)
        flags = flags or []

        before = self.cfg(self._project(slug)).get("compiler_ranges", [])

        def outside(r):
            """The parts of range r that none of `ranges` covers."""
            parts = [(r["start"], r["end"])]
            for a, b in ranges:
                parts = [piece for s, e in parts for piece in ((s, min(e, a)), (max(s, b), e)) if piece[0] < piece[1]]
            return [{**r, "start": s, "end": e} for s, e in parts]

        def change(cfg):  # J29: the house line lands
            """The config mutation: ranges kept or carved around the new one, sorted by start."""
            if split:
                keep = [part for r in cfg.get("compiler_ranges", []) for part in outside(r)]
            else:
                keep = [r for r in cfg.get("compiler_ranges", [])
                        if all(r["end"] <= a or r["start"] >= b for a, b in ranges)]
            if toolchain:
                keep += [{"start": a, "end": b, "toolchain": toolchain, "flags": flags} for a, b in ranges]
            cfg["compiler_ranges"] = sorted(keep, key=lambda r: r["start"])
        self._update_cfg(slug, change)
        proj = self._project(slug)
        # functions already matched in those ranges must still match with it (auto-adjust runs unattended)
        # J47: the writes ride in one lap (90th patch): only the ranges' own inside rides over from the
        # store - the old whole-matched-table read hauled every matched function's source past Python to
        # drop the rows outside the ranges on the floor
        span_sql = " OR ".join("(f.vram >= ? AND f.vram < ?)" for _ in ranges) or "0"
        inside = self.store.all(
            f"SELECT * FROM functions f WHERE f.project_id=? AND f.status='matched' AND ({span_sql})",
            *([proj["id"]] + [v for a, b in ranges for v in (a, b)])) if ranges else []
        broken = self.regression_test(proj, None, only=inside,
                                      header_for=lambda f: self._context(proj["id"], f["unit"])["header"]) if inside else []
        reopened = []
        if broken and reopen and not toolchain:
            reopened = self._reopen(proj, [n for n, _ in broken], "its range was removed")
        elif broken:
            self._update_cfg(slug, lambda cfg: cfg.__setitem__("compiler_ranges", before))
            raise NetworkError(f"{len(broken)} matched function(s) in those ranges wouldn't match with it any more "
                               f"({', '.join(n for n, _ in broken[:5])}): narrow the ranges"
                               + ("" if toolchain else ", or remove them and reopen those functions"))
        with self.store.tx() as db:
            where = ", ".join(f"0x{a:X}-0x{b:X}" for a, b in ranges)
            self._event(db, proj["id"], None, "compiler", f"{consoles.compiler_name(toolchain)} {' '.join(flags)} for {where}"
                        if toolchain else f"the project's compiler again for {where}")
        self._mark_judge_change(proj, ranges, before, self.cfg(self._project(proj["slug"])))
        return reopened

    def _mark_judge_change(self, proj, spans: list[list[int]], before: list[dict], cfg: dict) -> list[str]:
        """After attribution changed over `spans` (the ranges set_compiler_ranges just applied or removed, whose
        previous state was `before`; `cfg` is the settings now): open functions there with a banked best get a
        'judge-changed' fact, so the next agent knows its best attempt and scores were judged with the old one.
        Only actually-changed ones, and only those with a best to re-anchor from; nothing banked judges fresh."""
        old = {**cfg, "compiler_ranges": before}
        now = time.time()
        rows = self.store.all("SELECT id, name, vram FROM functions WHERE project_id=? AND status='open' "
                              "AND best_source IS NOT NULL AND vram IS NOT NULL", proj["id"])
        marked, facts = [], []
        for r in rows:
            if not any(a <= r["vram"] < b for a, b in spans):
                continue
            new_j, old_j = compiler_for(cfg, r["vram"]), compiler_for(old, r["vram"])
            if (new_j["toolchain"], tuple(new_j["flags"])) == (old_j["toolchain"], tuple(old_j["flags"])):
                continue
            value = (f"judge changed: was {old_j['toolchain']} {' '.join(old_j['flags'])}, now "
                     f"{new_j['toolchain']} {' '.join(new_j['flags'])} (its banked best and scores were judged "
                     f"with the old one; judge_info explains, history() re-anchors as the new judge's compiles land)")
            facts.append((r["id"], "judge-changed", value, None, now))  # J47: the writes ride in one lap (90th patch)
            marked.append(r["name"])
        if facts:  # J47: the writes ride in one lap (90th patch): every judge-changed fact lands in one
            # ride - an attribution change over a wide span wrote one transaction per open function here
            with self.store.tx() as db:
                db.executemany("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?,?,?,?,?) "
                               "ON CONFLICT(function_id,key) DO UPDATE SET value=excluded.value, agent_id=NULL, "
                               "created_at=excluded.created_at", facts)
        return marked

    def _reopen(self, proj, names: list[str], why: str) -> list[str]:
        """Matched functions open again: their matching C becomes their best attempt, scored with the compiler they're
        built with now, so the next agent starts from it. Returns the ones it opened."""
        cfg = self.cfg(proj)
        if names:
            # J47: the writes ride in one lap (90th patch): the reopen's candidates read once into hand -
            # a per-name lookup rode the store once per broken name
            rows = {r["name"]: r for r in self.store.all(
                f"SELECT * FROM functions WHERE project_id=? AND name IN ({','.join('?' * len(names))})",
                *([proj["id"]] + list(names)))}
        updates, events, opened = [], [], []
        ride = [name for name in names if (r := rows.get(name)) is not None and r["status"] == "matched"]
        try:  # J47: the writes ride in one lap (90th patch): a judge that dies mid-list still leaves
            # the reopens that already heard its verdict standing, exactly as one-by-one commits did
            # J54: the checks ride together (97th patch) - the reopen's re-judges ride the judge lane
            # together; a lane that dies carries its error back, and the fold re-raises it exactly
            # in the fold's own order, so the verdicts heard before it (and only those) land, the
            # law exactly as the serial road kept it
            def one(name):
                fn = rows[name]
                own = compiler_for(cfg, fn["vram"])
                try:
                    return (self._judge_with(proj, fn, own["toolchain"], list(own["flags"]),
                                            fn["matched_source"] or ""), None)
                except BaseException as e:  # noqa: BLE001  the lane's death rides back: the fold raises it in order
                    return (None, e)
            for name, (verdict, died) in zip(ride, self._judge_wide(ride, one)):
                if died is not None:
                    raise died
                _, d, _ = verdict
                fn = rows[name]
                updates.append((d.score if d is not None else None, fn["id"]))
                events.append(f"{name}: open again ({why})")
                opened.append(name)
        except BaseException:
            if updates:  # J47: the writes ride in one lap (90th patch): the verdicts already heard stand,
                # exactly as one-by-one commits left them, and the crash still speaks
                self._reopen_write(proj, updates, events)
            raise
        if updates:
            self._reopen_write(proj, updates, events)
        return opened

    def _reopen_write(self, proj, updates, events) -> None:  # J47: the writes ride in one lap (90th patch)
        """The reopen's own landing: every verdict's update and feed row in one ride of the store."""
        with self.store.tx() as db:
            db.executemany("UPDATE functions SET status='open', best_source=matched_source, "
                           "best_agent_id=matched_agent_id, best_score=?, matched_source=NULL, "
                           "matched_agent_id=NULL, matched_at=NULL WHERE id=?", updates)
            self._events_many(db, proj["id"], None, "reopen", events)
    def set_compiler(self, slug: str, toolchain: str, flags: list[str] | None = None, guard: bool = False) -> None:
        """`guard` (auto-adjust, unattended): matched functions must still match with it, checked on up to 40 of them
        across the game, or nothing changes."""
        if self.fork_slug(slug):
            raise NetworkError("a fork builds with the project's own compilers and flags")
        proj = self._project(slug)
        tc = toolchains.get(toolchain)
        cfg = json.loads(proj["config"])  # a copy of its own: changed below
        before = cfg["compiler"]
        cfg["compiler"] = {"toolchain": tc.id, "flags": flags or consoles.default_flags(cfg, tc.id),
                           "timeout": 20}
        with self.store.tx() as db:
            db.execute("UPDATE projects SET config=? WHERE id=?", (json.dumps(cfg), proj["id"]))
            db.execute("UPDATE functions SET seed=NULL WHERE project_id=? AND status='open'", (proj["id"],))
            self._event(db, proj["id"], None, "compiler",
                        f"the project's compiler is now {tc.name} {' '.join(cfg['compiler']['flags'])}")
            # J16: the feed's bare "CodeWarrior for PSP 3.0.1 (b219) -O3" was a compiler change nobody
            # could attribute — the subject rides the sentence now
        # J48: the state rides once (91st patch): the guard's sample comes out of the store already
        # strided - the old read hauled every matched function's C past Python to keep 40 of them
        n = self.store.one("SELECT COUNT(*) AS n FROM functions WHERE project_id=? AND status='matched'",
                           proj["id"])["n"]
        sample = self.store.all(
            "SELECT * FROM (SELECT *, ROW_NUMBER() OVER (ORDER BY vram) AS _rn FROM functions "
            "WHERE project_id=? AND status='matched') WHERE (_rn - 1) % ? = 0 ORDER BY _rn LIMIT 40",
            proj["id"], max(1, n // 40)) if n else []
        broken = self.regression_test(self._project(slug), None, only=sample,
                                      header_for=lambda f: self._context(proj["id"], f["unit"])["header"]) if guard and sample else []
        if broken:
            self._update_cfg(slug, lambda c: c.__setitem__("compiler", before))
            raise NetworkError(f"{len(broken)} matched function(s) wouldn't match with it any more "
                               f"({', '.join(n for n, _ in broken[:5])})")
