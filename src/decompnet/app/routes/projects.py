"""Everything under one project: its overview and live feed, the function drawer and diffs, the compiler and its
ranges, the compiler map's survey, export, priorities, notes, suggestions and function-end reports, autopilot.
Each is fn(slug, request, data) wrapped by with_project, which checks the request and answers errors.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ... import consoles, hostenv, toolchains
from ...forks.project import SCOPES
from ...network import NetworkError
from .. import deep_permuter, saves
from ..engine import parse_ranges
from . import App


def register(app: App) -> None:  # J29: the house line lands
    """The project routes: one board of /api/project handlers, every one wrapped the same way."""
    net, mcp, manager, jobs = app.net, app.mcp, app.manager, app.jobs
    settings, guard, body, call, fail = app.settings, app.guard, app.body, app.call, app.fail
    comparison_jobs: dict[str, str] = {}

    def with_project(fn):  # J29: the house line lands
        """The wrapper every project route wears: guard, body, slug, and the click lane's sync behind writes."""
        async def handler(request: Request) -> Response:  # J29: the house line lands
            """The wrapped route: its work off the loop, the project re-synced when the write earned it."""
            if (bad := guard(request, write=request.method == "POST")):
                return bad
            data = await body(request) if request.method == "POST" else {}
            slug = data.get("slug") or request.query_params.get("slug", "")
            try:
                def perform():  # J29: the house line lands
                    """The route's own work, then the forced sync its write earned."""
                    result = fn(slug, request, data)
                    project = net.store.one("SELECT * FROM projects WHERE slug=?", slug)
                    if (request.method == "POST" and project and not net.project_missing(project)
                            and request.url.path not in ("/api/compiler/test-default", "/api/compiler/cleanup")):
                        # J24: the click lane. The handler's own work is done; nothing changed, so this check may
                        # answer from the last walk memo instead of statting every file again. What the handler
                        # changed in the database makes sync publish it with a fresh walk.
                        net.progress.sync(slug, force=True, reuse=True)
                    return result
                return JSONResponse(await call(perform))
            except (NetworkError, ValueError, toolchains.ToolchainError, OSError) as e:
                return fail(e)
        return handler

    def p_overview(slug, request, data):  # J29: the house line lands
        """/api/overview: the project's page numbers, the project marked warm for its agents."""
        # J43: no lane waits on another's wall - the browser's tour over the
        # projects neither wakes the disk nor queues on its flush: the marker moves only when
        # the project moves.
        if settings.data.get("last_project") != slug:
            settings.data["last_project"] = slug
            settings.save()
        net.progress.touch(slug)  # its page is open: an editor's edit in its folder is saved within a second
        overview = net.overview(slug)
        if not overview.get("missing"):
            net.warm_briefs_soon(slug)  # the project is open: agents' first briefs come next
        return overview

    def p_live(slug, request, data):  # J29: the house line lands
        """/api/live: the poll's new events, attempts and sessions since last time."""
        q = request.query_params
        net.progress.touch(slug)  # its page is open (this is its poll): Progress.hot
        out = net.live(slug, int(q.get("e", 0) or 0), int(q.get("a", 0) or 0))
        try:
            since = json.loads(q.get("s") or "{}")
        except ValueError:
            since = {}
        out["sessions"] = [s for s in manager.snapshot(since) if s["slug"] == slug]
        return out

    profile_jobs = {}

    def p_compiler_default_test(slug, request, data):  # J29: the house line lands
        """The compiler profile trial buttons: test, non-matches, replace and apply-matches, each its own job."""
        from .. import compiler_default_test as trial

        action = data.get("action", "test")
        handlers = {
            "test": lambda log: trial.run(net, slug, data.get("profile"), log),
            "nonmatches": lambda log: trial.run(net, slug, data.get("profile"), log, nonmatches=True),
            "replace": lambda log: trial.replace_default(net, slug, data.get("profile"), log),
            "apply-matches": lambda log: trial.apply_matches(net, slug, data.get("profile"), data.get("functions"), log),
        }
        if action not in handlers:
            raise NetworkError("Choose a compiler profile action from the list.")
        key = (slug, action, json.dumps(data.get("profile"), sort_keys=True),
               json.dumps(data.get("functions"), sort_keys=True))
        with jobs._lock:
            for old, jid in list(profile_jobs.items()):
                if jobs.jobs.get(jid, {}).get("state") != "running":
                    profile_jobs.pop(old, None)
            previous = profile_jobs.get(key)
            if previous and jobs.jobs.get(previous, {}).get("state") == "running":
                return {"job": previous}
            titles = {"test": "Test compiler profile as default", "nonmatches": "Test non-matching functions",
                      "replace": "Replace default compiler", "apply-matches": "Apply verified matches"}
            profile_jobs[key] = jobs.start(titles[action], handlers[action])
            return {"job": profile_jobs[key]}

    def p_compiler_cleanup(slug, request, data):  # J29: the house line lands
        """/api/compiler/cleanup: the cleanup job on one profile against the default."""
        from ..compiler_cleanup import cleanup

        net._rom_only(slug, "comparing a compiler profile with the default")
        return {"job": jobs.start("compiler-cleanup", lambda log:
                                 cleanup(net, slug, log=log, source_profile=data.get("profile")))}

    def p_compiler(slug, request, data):  # J29: the house line lands
        """/api/compiler: the project's own compiler set, or its auto-adjust toggle."""
        if net.fork_slug(slug) and "auto" not in data:  # its source files each have a compiler (DS)
            tc = str(data.get("toolchain", ""))
            if not str(data.get("ranges") or "").strip():  # the whole game: every file, one at a time
                return {"job": jobs.start("compiler", lambda log: net.forks.set_compiler_everywhere(slug, tc, log))}
            said = net.forks.set_compiler_ranges(slug, parse_ranges(str(data["ranges"])), None if data.get("remove") else tc)
            return net.overview(slug) | {"said": said, "reopened": []}
        reopened = []
        if "auto" in data:  # this project's suggestions apply by themselves once proven, or wait for the user
            net.set_auto_adjust(slug, bool(data["auto"]))
        elif str(data.get("ranges") or "").strip():  # these address ranges only (or back to the project's: remove)
            reopened = net.set_compiler_ranges(slug, parse_ranges(str(data["ranges"])),
                                               None if data.get("remove") else str(data.get("toolchain", "")),
                                               data.get("flags") or None, reopen=bool(data.get("reopen")))
        else:
            net.set_compiler(slug, str(data.get("toolchain", "")), data.get("flags") or None)
        return net.overview(slug) | {"reopened": reopened}

    def p_export(slug, request, data):  # J29: the house line lands
        """/api/export: the ROM export job, its log tailed for the card."""
        def work(log):  # J29: the house line lands
            """The export job's body: build the ROM, keep the tail of its log."""
            res = net.export_rom(slug, log=log)
            return {k: v for k, v in res.items() if k != "log"} | {"log": res.get("log", "")[-1500:]}
        return {"job": jobs.start("export", work)}

    def p_reimport(slug, request, data):  # J29: the house line lands
        """/api/reimport: the legality confirmation, the checks, then the job started."""
        if not data.get("confirmed"):
            raise ValueError("confirm that this is your own legally obtained copy of the game")
        path = hostenv.local_path(str(data.get("path") or ""))
        if not path.is_file():
            raise ValueError("choose a game file to reimport")
        proj = net.project_row(slug)
        cfg = json.loads(proj["config"])
        fork = bool(net.fork_slug(slug))
        if cfg.get("kind") != "rom" and not (fork and net.forks.overview(slug).get("reimports")):
            raise NetworkError("only ROM projects and PC projects started from scratch can be reimported")
        if slug in net.rooms or slug in net.links:
            raise NetworkError("leave the shared room before reimporting this game")
        if consoles.identify(path).id != consoles.of(cfg).id:
            raise NetworkError("choose a game for the same console as this project")
        if net.surveys.get(slug, {}).get("state") == "running":
            raise NetworkError("wait for the compiler survey to finish before reimporting this game")
        manager.stop_project(slug)
        net.stop_autopilot(slug)
        net.twins.stop(slug)
        net.permuter.stop(slug)
        if app.invalidate_map:
            app.invalidate_map(slug)

        def work(log):  # J29: the house line lands
            """The reimport job's body: the fork's own analysis or the ROM's re-split, the map invalidated behind."""
            try:
                if fork:  # (its own analysis again: Console.reimport)
                    return net.forks.reimport(slug, path, log=log)
                return net.reimport_rom(slug, path, confirmed=True, name=path.name, log=log)
            finally:
                if app.invalidate_map:
                    app.invalidate_map(slug)
        return {"job": jobs.start("reimport", work)}

    def p_compilermap(slug, request, data):
        """The compiler answer (GET): which compiler built the game, and its parts; the app checks by itself when the
        answer is old. POST: check again now (the survey and the applied ranges)."""
        if request.method == "POST" and data.get("apply_compiler_result"):
            fn, tc, flags = data.get("function"), data.get("toolchain"), data.get("flags")
            if not isinstance(fn, str) or not isinstance(tc, str) or not isinstance(flags, list) or not all(
                    isinstance(flag, str) for flag in flags):
                raise NetworkError("Choose a tested function and compiler profile.")
            return net.apply_compiler_test_result(slug, fn, tc, flags)
        if request.method == "POST" and data.get("find_better_settings"):
            options = {key: data.get(key, default) for key, default in (
                ("flags_only", False), ("used_profiles_only", False),
                ("untested_only", True), ("auto_apply", False))}
            with jobs._lock:
                existing = comparison_jobs.get(slug)
                if existing and jobs.jobs.get(existing, {}).get("state") == "running":
                    return {"job": existing}
                jid = jobs.start("compiler settings comparison", lambda log:
                                 net.find_better_compiler_settings(slug, log=log, **options))
                comparison_jobs[slug] = jid
            return {"job": jid}
        if request.query_params.get("compiler_results") == "1":
            active = comparison_jobs.get(slug)
            results = net.compiler_comparison_results(slug)
            return {"results": results, "ran": bool(results) or active is not None,
                    "job": active if active and jobs.jobs.get(active, {}).get("state") == "running" else None}
        return net.compiler_answer(slug, check_now=request.method == "POST",
                                   include_functions=request.query_params.get("summary") != "1")

    def p_open(slug, request, data):  # J29: the house line lands
        """/api/open: the project folder opened in the desktop's own way."""
        why = hostenv.open_folder(Path(net.project_row(slug)["root"]))
        return {"ok": why is None, "message": why}

    def p_delete(slug, request, data):  # J29: the house line lands
        """/api/delete: the project unlinked, forgotten and revoked, its files taken when asked."""
        manager.forget_project(slug)  # (it stopped every project's helpers)
        proj = net.project_row(slug)
        net.knowledge.forget(slug)
        from .. import manual_mcp
        for connection in list(manual_mcp.connections(settings)):
            if connection['slug'] == slug:
                manual_mcp.revoke(net, settings, connection['id'])
        net.remove_project(slug)
        if app.invalidate_map:
            app.invalidate_map(slug)
        if data.get("files"):
            shutil.rmtree(proj["root"], ignore_errors=True)
        if settings.data.get("last_project") == slug:
            settings.data["last_project"] = None
            settings.save()
        return {"ok": True}

    def p_try(slug, request, data):
        """You, editing a function in the GUI: judged like an agent's attempt (and credited to "you")."""
        agent, _ = net.local_agent("you")
        res = net.attempt(agent, str(data.get("name", "")), str(data.get("source", "")), slug)
        return {"score": res["score"], "matched": res["matched"], "text": res["text"][-4000:]}

    def p_release(slug, request, data):  # J29: the house line lands
        """/api/release: hand a claim back, when it was yours to give."""
        agent, _ = net.local_agent("you")
        try:
            net.release(agent, str(data.get("name", "")), "", slug)
        except NetworkError:  # J32: the miss says why once
            pass  # not yours (any more): nothing to give back
        return {"ok": True}

    def p_recheck(slug, request, data):
        """Check again: the project looked at with what this version knows (Core.recheck), in the background."""
        return {"job": jobs.start("recheck", lambda log: {
            "said": net.recheck(slug, log=log) or "nothing to do on this computer, as the room's host checks the game"})}

    def p_set_aside(slug, request, data):
        """You set a function aside: no C makes it (Network.set_aside_by_you)."""
        net.set_aside_by_you(str(data.get("name", "")), slug, str(data.get("why", "")))
        return {"ok": True}

    def p_reopen(slug, request, data):
        """You give a set-aside function back to the agents."""
        net.reopen(str(data.get("name", "")), slug)
        return {"ok": True}

    def p_instructions(slug, request, data):  # J29: the house line lands
        """/api/instructions: the project's own instructions text set."""
        net.set_instructions(slug, str(data.get("text", "")))
        return net.overview(slug)

    def p_claim_order(slug, request, data):  # J29: the house line lands
        """/api/claim-order: the project's claim order set."""
        net.set_claim_order(slug, str(data.get("order", "")))
        return net.overview(slug)

    def p_title(slug, request, data):  # J29: the house line lands
        """/api/title: the project's title set."""
        net.set_title(slug, str(data.get("title", "")))
        return net.overview(slug)

    def p_priority(slug, request, data):  # J29: the house line lands
        """/api/priority: a function starred or unstarred."""
        return {"priority": net.set_priority(slug, str(data.get("name", "")), bool(data.get("on", True)))}

    def p_scope(slug, request, data):
        """What the project covers ({scope: "game" | "program"}): kept in its manifest, then the project is measured
        again (a job: a big project takes a while), so its set-aside functions open to agents and count, or stop."""
        scope = str(data.get("scope", ""))
        if scope not in SCOPES:
            raise ValueError(f"a project covers the game's own code or the whole program, not {scope!r}")
        if not net.fork_slug(slug):
            raise ValueError("only projects started from scratch or forked have code set aside to choose for")

        def work(log):  # J29: the house line lands
            """The scope job's body: the fork's scope set, the overview back."""
            net.forks.set_scope(slug, scope, log=log)
            return net.overview(slug)
        return {"job": jobs.start("scope", work)}

    def p_unanalysed(slug, request, data):
        """Bring in the code the project's import left unanalysed (Console.unanalysed), once: a new analysis of that
        code alone (a job: it runs the console's analysis, Ghidra for some), then the project measured again."""
        if not net.fork_slug(slug):
            raise ValueError("only projects started from scratch have code a new analysis can bring in")

        def work(log):  # J29: the house line lands
            """The analysis job's body: the fork's unanalysed files read, the overview back."""
            net.forks.analyse_unanalysed(slug, log=log)
            return net.overview(slug)
        return {"job": jobs.start("analysis", work)}

    def p_note(slug, request, data):
        """A note from you on a function (or the whole project): agents read notes when they claim it."""
        agent, _ = net.local_agent("you")
        text = str(data.get("text", "")).strip()
        if not text:
            raise ValueError("write the note first")
        return {"message": net.add_note(agent, slug, text[:2000], str(data.get("function", "")) or None)}

    def p_suggestion(slug, request, data):  # J29: the house line lands
        """/api/suggestion: one suggestion resolved, applied or parked."""
        net.resolve_suggestion(slug, int(data.get("id", 0)), data.get("action") == "apply")
        return net.overview(slug)

    def p_boundary(slug, request, data):  # J29: the house line lands
        """/api/boundary: one boundary resolved, applied or parked."""
        net.resolve_boundary(slug, int(data.get("id", 0)), data.get("action") == "apply")
        return net.overview(slug)

    def p_decisions(slug, request, data):  # J29: the house line lands
        """/api/decisions: the digest — and the apply-all button's answer when it was pressed."""
        if request.method == "POST" and data.get("action") == "apply_all":
            # J27: the apply-all button - every confirmed check whose range never went live, in one click
            said = net.rangechecks.apply_confirmed(net._project(slug))
        else:
            said = ""
        return net.decisions_digest(slug) | {"said": said}

    def p_autopilot(slug, request, data):  # J29: the house line lands
        """/api/autopilot: the run started or stopped."""
        if data.get("action") == "stop":
            net.stop_autopilot(slug)
        else:
            net.start_autopilot(slug)
        return net.overview(slug)

    def p_deep_permuter(slug, request, data):  # J29: the house line lands
        """/api/deep-permuter: the running job's id on a read, a fresh bounded job on a write."""
        if request.method == "GET":
            name = request.query_params.get("name", "")
            latest = next((job for job in reversed(list(jobs.jobs.values())) if job["kind"] == "deep-permuter"
                           and job.get("slug") == slug and job.get("function") == name), None)
            return {"job": latest["id"] if latest and latest["state"] == "running" else None, "last": latest}
        name = str(data.get("name", ""))
        minutes = data.get("minutes", 10)
        variants = data.get("variants", 500)
        with jobs._lock:
            running = [job for job in jobs.jobs.values() if job["kind"] == "deep-permuter"
                       and job["state"] == "running"]
            active = next((job for job in running if job.get("slug") == slug and job.get("function") == name), None)
            if active:
                return {"job": active["id"]}
            if any(job.get("slug") == slug for job in running):
                raise NetworkError("Another function is being deep permuted in this project; stop it or wait for it to finish.")
            if len(running) >= deep_permuter.max_searches():
                raise NetworkError(f"{len(running)} deep {'search is' if len(running) == 1 else 'searches are'} "
                                   "already running, as many as this computer runs at once. Wait for one to finish.")
            deep_permuter.validate(net, slug, name, minutes, variants)
            jid = jobs.start("deep-permuter", lambda log: deep_permuter.run(net, slug, name, minutes, variants, log))
            jobs.jobs[jid].update({"slug": slug, "function": name})
        return {"job": jid}

    def p_save(slug, request, data):
        """Save the project's work as plain files (app/saves.py): to its progress/ folder, or one the user picks."""
        return saves.save(net, slug, hostenv.local_path(data["folder"]) if data.get("folder") else None)

    def p_knowledge(slug, request, data):
        """What agents learned: GET lists it; POST accepts or rejects one ({id, accept}), or sets whether agreed
        knowledge is added by itself ({auto})."""
        if request.method == "POST":
            if "auto" in data:
                net.knowledge.set_auto(slug, bool(data["auto"]))
            else:
                net.knowledge.decide(slug, int(data.get("id") or 0), bool(data.get("accept")))
        return net.knowledge.listing(slug)

    routes = {
        "/api/project": (p_overview, ["GET"]),
        "/api/knowledge": (p_knowledge, ["GET", "POST"]),
        "/api/modelcosts": (lambda s, r, d: manager.costs(s), ["GET"]),
        "/api/save": (p_save, ["POST"]),
        "/api/live": (p_live, ["GET"]),
        "/api/function": (lambda s, r, d: net.function_detail(s, r.query_params.get("name", "")), ["GET"]),
        "/api/diff": (lambda s, r, d: net.function_diff(s, r.query_params.get("name", ""),
                                                        r.query_params.get("which", "latest")), ["GET"]),
        "/api/compiler/test-default": (p_compiler_default_test, ["POST"]),
        "/api/compiler/cleanup": (p_compiler_cleanup, ["POST"]),
        "/api/compiler": (p_compiler, ["POST"]), "/api/export": (p_export, ["POST"]), "/api/open": (p_open, ["POST"]),
        "/api/reimport": (p_reimport, ["POST"]),
        "/api/delete": (p_delete, ["POST"]),
        "/api/try": (p_try, ["POST"]), "/api/release": (p_release, ["POST"]), "/api/reopen": (p_reopen, ["POST"]), "/api/setaside": (p_set_aside, ["POST"]),
        "/api/recheck": (p_recheck, ["POST"]),
        "/api/autopilot": (p_autopilot, ["POST"]), "/api/instructions": (p_instructions, ["POST"]), "/api/title": (p_title, ["POST"]),
        "/api/deep-permuter": (p_deep_permuter, ["GET", "POST"]),
        "/api/claim-order": (p_claim_order, ["POST"]),
        "/api/priority": (p_priority, ["POST"]), "/api/note": (p_note, ["POST"]), "/api/scope": (p_scope, ["POST"]),
        "/api/unanalysed": (p_unanalysed, ["POST"]),
        "/api/suggestion": (p_suggestion, ["POST"]), "/api/boundary": (p_boundary, ["POST"]),
        "/api/decisions": (p_decisions, ["GET", "POST"]),  # the Agents page's Decisions block; POST = the apply-all button
        "/api/stats": (lambda s, r, d: net.stats(s), ["GET"]),
        "/api/compilermap": (p_compilermap, ["GET", "POST"]),
    }
    for path, (fn, methods) in routes.items():
        mcp.custom_route(path, methods=methods)(with_project(fn))

    app.with_project = with_project
