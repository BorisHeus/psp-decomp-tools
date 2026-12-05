"""Rooms (collab.py), the engine's side: a project linked to a friend's room forwards claims and attempts to
the host, and the host's events (matches, notes, the header, the layout) arrive here.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from collections import defaultdict

from ...network import NetworkError
from ...rom.symbols import AUTO_NAME, Symbol

_WORD_RE = re.compile(r"\b[A-Za-z_]\w*\b")  # J31: the shape sharpens

log = logging.getLogger("decompdecomp")  # the room lane's file log: its quiet majors speak below


class RoomMixin:  # J31: the lane line lands
    """The engine's room lane: a project joined to its room, its saved progress riding."""
    def link_project(self, slug: str, info: dict, client=None, start: bool = True):  # J29: the house line lands
        """Join a project to its room: the link stored, the saved progress riding, the room's state landing beside it."""
        from ..collab import Link

        proj = self._project(slug)
        cfg = json.loads(proj["config"])  # a copy of its own: changed below
        old_link = cfg.get("link") or {}
        same_room = old_link.get("room") == info.get("room") and (
            str(old_link.get("url") or "").rstrip("/") == str(info.get("url") or "").rstrip("/"))
        queued = old_link.get("saved_progress") if same_room else None
        info = dict(info)
        info.pop("saved_progress", None)
        if queued:
            info["saved_progress"] = queued
        cfg["link"] = info
        with self.store.tx() as db:
            db.execute("UPDATE projects SET config=? WHERE id=?", (json.dumps(cfg), proj["id"]))
        link = Link(self, slug, info["url"], info["room"], info["token"], info["member"], client=client)
        self.links[slug] = link
        if start:
            link.run()
        return link

    def restore_links(self) -> None:  # J29: the house line lands
        """At boot, every linked project finds its room again."""
        for p in self.store.all("SELECT slug, config FROM projects"):
            info = json.loads(p["config"]).get("link")
            if info and p["slug"] not in self.links:
                self.link_project(p["slug"], info)

    def unlink(self, slug: str) -> None:  # J29: the house line lands
        """Leave a room: the link stopped, the host told, the config's link row dropped."""
        link = self.links.pop(slug, None)
        if link is not None:
            link.stop()
            try:
                link._req("POST", "/collab/leave", {})
            except NetworkError as e:  # J19: a leave that never lands names itself (the host's sweep still reaps the seat)
                logging.getLogger("decompdecomp").debug("rooms: leaving %s told the host nothing (%s); the lease ends there anyway", slug, e)
        proj = self._project(slug)
        cfg = json.loads(proj["config"])  # a copy of its own: changed below
        cfg.pop("link", None)
        with self.store.tx() as db:
            db.execute("UPDATE projects SET config=? WHERE id=?", (json.dumps(cfg), proj["id"]))

    def _link(self, project: str | None):  # J29: the house line lands
        """The project's room link, or None for locals and the standalone."""
        if not self.links:
            return None
        try:
            return self.links.get(self._project(project)["slug"])
        except NetworkError:
            return None

    def _remote_agent(self, name: str) -> int:  # J29: the house line lands
        """A room member's agent row, minted once under its @name label."""
        label = f'@{name}'  # J32: the splice becomes the f-string
        if label in self._remote_ids:
            return self._remote_ids[label]
        row = self.store.one("SELECT id FROM agents WHERE name=?", label)
        if row is None:
            with self.store.tx() as db:
                aid = db.execute("INSERT INTO agents(name,owner,token_hash,created_at,trusted,origin) VALUES(?,?,?,?,1,?)",
                                 (label, "room", f'remote:{secrets.token_hex(16)}', time.time(), "remote")).lastrowid  # J32: the splice becomes the f-string
        else:
            aid = row["id"]
        self._remote_ids[label] = aid
        return aid

    def remote_event(self, project_id: int, kind: str, detail: str, agent_name: str, created_at: float) -> None:  # J29: the house line lands
        """Bank one room event under its member's own name."""
        self.remote_events_many(project_id, [(kind, detail, agent_name, created_at)])

    def remote_events_many(self, project_id: int, events: list) -> None:  # J48: the state rides once (91st patch)
        """The room's whole story in ONE ride of the store: a sync that carried a hundred events wrote
        a hundred transactions of its own, one INSERT each - the batch is one lap, the members' ids
        already-minted ones read from the memo, and an empty story touches nothing."""
        if not events:
            return
        rows = [(project_id, self._remote_agent(name), kind, detail, at)
                for kind, detail, name, at in events]
        with self.store.tx() as db:
            db.executemany("INSERT INTO events(project_id,agent_id,kind,detail,created_at) VALUES(?,?,?,?,?)",
                           rows)

    def apply_remote_match(self, slug: str, vram: int, source: str, agent_name: str) -> None:  # J29: the house line lands
        """Land a room member's match: status, source, agent and the claim row cleared."""
        proj = self._project(slug)
        aid = self._remote_agent(agent_name)
        with self.store.tx() as db:
            row = db.execute("SELECT id, status FROM functions WHERE project_id=? AND vram=?", (proj["id"], vram)).fetchone()
            if row is None or row["status"] == "matched":
                return
            db.execute("UPDATE functions SET status='matched', matched_source=?, matched_agent_id=?, matched_at=?, "
                       "best_score=0, best_source=? WHERE id=?", (source, aid, time.time(), source, row["id"]))
            db.execute("DELETE FROM claims WHERE function_id=?", (row["id"],))

    def apply_remote_match_named(self, slug: str, name: str, agent_name: str) -> None:
        """A git project's room: who matched a function (the code itself arrives with the host's commits)."""
        proj = self._project(slug)
        aid = self._remote_agent(agent_name)
        with self.store.tx() as db:
            row = db.execute("SELECT id, status, matched_agent_id FROM functions WHERE project_id=? AND name=?",
                             (proj["id"], name)).fetchone()
            if row is None:
                return
            if row["status"] != "matched":
                db.execute("UPDATE functions SET status='matched', matched_agent_id=?, matched_at=? WHERE id=?",
                           (aid, time.time(), row["id"]))
            elif row["matched_agent_id"] is None:
                db.execute("UPDATE functions SET matched_agent_id=? WHERE id=?", (aid, row["id"]))
            db.execute("DELETE FROM claims WHERE function_id=?", (row["id"],))

    def apply_remote_note_named(self, slug: str, function: str | None, text: str, agent_name: str, created_at: float) -> None:  # J29: the house line lands
        """Land a room member's note, once, on the function it names."""
        proj = self._project(slug)
        row = self.store.one("SELECT id FROM functions WHERE project_id=? AND name=?", proj["id"], function) if function else None
        fid = row["id"] if row else None
        if self.store.one("SELECT 1 FROM notes WHERE project_id=? AND text=? AND function_id IS ?", proj["id"], text, fid):
            return
        aid = self._remote_agent(agent_name)
        with self.store.tx() as db:
            db.execute("INSERT INTO notes(project_id,function_id,agent_id,text,created_at) VALUES(?,?,?,?,?)",
                       (proj["id"], fid, aid, text, created_at))

    def remote_matches_many(self, slug: str, arrivals: list) -> None:  # J53: the full workout at last (96th patch)
        """A git room's whole match list in one ride of the store: the names are read in chunks
        (not one SELECT per arrival), the per-item law kept whole in memory - a duplicate name
        sequences exactly as the row-on-row did (the first arrival flips the function, the second
        lands on a matched row and only its unnamed agent still fills) - and the writes land as
        one batch of UPDATEs plus one batch of claim clears."""
        if not arrivals:
            return
        proj = self._project(slug)
        names = list(dict.fromkeys(m["name"] for m in arrivals if m.get("name")))
        rows = {}
        for i in range(0, len(names), 200):   # the name reads ride in chunks: a room with hundreds of matches
            chunk = names[i:i + 200]          # reads the table a chunk at a time, never a lap per arrival
            found = self.store.all(
                f"SELECT id, name, status, matched_agent_id FROM functions "
                f"WHERE project_id=? AND name IN ({','.join('?' * len(chunk))})", proj["id"], *chunk)
            for r in found:
                rows.setdefault(r["name"], {"id": r["id"], "status": r["status"], "agent": r["matched_agent_id"]})
        flips, fills, claims, aids = [], [], {}, {}
        for m in arrivals:   # per-item law, in memory, in arrival order
            row = rows.get(m["name"])
            if row is None:
                continue
            agent = m["agent"] or "host"
            if agent not in aids:
                aids[agent] = self._remote_agent(agent)
            if row["status"] != "matched":
                flips.append((aids[agent], time.time(), row["id"]))
                row["status"], row["agent"] = "matched", aids[agent]
            elif row["agent"] is None:
                fills.append((aids[agent], row["id"]))
                row["agent"] = aids[agent]
            claims.setdefault(row["id"])
        with self.store.tx() as db:
            if flips:
                db.executemany("UPDATE functions SET status='matched', matched_agent_id=?, matched_at=? WHERE id=?",
                               flips)
            if fills:
                db.executemany("UPDATE functions SET matched_agent_id=? WHERE id=? AND matched_agent_id IS NULL",
                               fills)
            if claims:
                db.executemany("DELETE FROM claims WHERE function_id=?", [(cid,) for cid in claims])

    def remote_notes_many(self, slug: str, arrivals: list) -> None:  # J53: the full workout at last (96th patch)
        """A git room's whole note list in one ride: the functions' names read in chunks, the notes
        that already exist read in text chunks, and the per-item law kept whole - a note that was
        here stays, a note that appears twice in the same page lands once (the in-page duplicate
        guard the row-on-row's own transaction bought), the rest in one batch of INSERTs."""
        if not arrivals:
            return
        proj = self._project(slug)
        names = list(dict.fromkeys(n["function"] for n in arrivals if n.get("function")))
        fids = {}
        for i in range(0, len(names), 200):
            chunk = names[i:i + 200]
            for r in self.store.all(f"SELECT id, name FROM functions WHERE project_id=? "
                                    f"AND name IN ({','.join('?' * len(chunk))})", proj["id"], *chunk):
                fids.setdefault(r["name"], r["id"])
        texts = list(dict.fromkeys(n["text"] for n in arrivals if n.get("text")))
        here = set()
        for i in range(0, len(texts), 200):
            chunk = texts[i:i + 200]
            for r in self.store.all(f"SELECT text, function_id FROM notes WHERE project_id=? "
                                    f"AND text IN ({','.join('?' * len(chunk))})", proj["id"], *chunk):
                here.add((r["text"], r["function_id"]))
        rows, seen, aids = [], set(), {}
        for n in arrivals:   # arrival order kept: the first of a page lands once, its twin inside the page holds
            fid = fids.get(n["function"]) if n.get("function") else None
            key = (n["text"], fid)
            if key in here or key in seen:
                continue
            seen.add(key)
            agent = n["agent"] or "host"
            if agent not in aids:
                aids[agent] = self._remote_agent(agent)
            rows.append((proj["id"], fid, aids[agent], n["text"], n["created_at"]))
        if rows:
            with self.store.tx() as db:
                db.executemany("INSERT INTO notes(project_id,function_id,agent_id,text,created_at) "
                               "VALUES(?,?,?,?,?)", rows)

    def apply_remote_best(self, slug: str, vram: int, score: int, source: str) -> None:  # J29: the house line lands
        """Land a room member's best score, only when it beats what's already here."""
        proj = self._project(slug)
        with self.store.tx() as db:
            db.execute("UPDATE functions SET best_score=?, best_source=?, "
                       "last_improved=CASE WHEN ? < COALESCE(n_insns,0)*100 THEN ? ELSE last_improved END "
                       "WHERE project_id=? AND vram=? AND status='open' AND (best_score IS NULL OR best_score > ?)",
                       (score, source, score, time.time(), proj["id"], vram, score))

    def apply_remote_note(self, slug: str, host_id: int, vram: int | None, text: str, agent_name: str, created_at: float) -> None:  # J29: the house line lands
        """Land a room member's note, once, on the function at that address when there is one."""
        proj = self._project(slug)
        fid = None
        if vram is not None:
            row = self.store.one("SELECT id FROM functions WHERE project_id=? AND vram=?", proj["id"], vram)
            fid = row["id"] if row else None
        if self.store.one("SELECT 1 FROM notes WHERE project_id=? AND text=? AND function_id IS ?", proj["id"], text, fid):
            return
        aid = self._remote_agent(agent_name)
        with self.store.tx() as db:
            db.execute("INSERT INTO notes(project_id,function_id,agent_id,text,created_at) VALUES(?,?,?,?,?)",
                       (proj["id"], fid, aid, text, created_at))

    def apply_remote_context(self, slug: str, header: str, host_version: int) -> None:  # J29: the house line lands
        """Land the room's shared header as a new context version, saying where it came from."""
        proj = self._project(slug)
        if self._context(proj["id"])["header"] == header:
            return
        with self.store.tx() as db:
            version = self._next_version(db, proj["id"])
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at,unit) "
                       "VALUES(?,?,?,?,?,?,?)", (proj["id"], version, header, None, f"from the room (host v{host_version})",
                                                  time.time(), ""))
            self._event(db, proj["id"], None, "collab", f"v{version}: the room's shared header (host v{host_version})")  # J47: the writes ride in one lap (90th patch): a room's header banks the generation too

    def apply_remote_layout(self, slug: str, functions: list[dict], symbols: list[dict]) -> None:
        """Mirror the room's splits and names. The host already regression-tested them on the same ROM."""
        proj = self._project(slug)
        pid = proj["id"]
        console = self.console(proj)
        local = {r["id"]: r for r in self.store.all("SELECT * FROM functions WHERE project_id=?", pid)}
        by_vram: dict[int, list] = defaultdict(list)
        for row in local.values():
            by_vram[row["vram"]].append(row)  # J32: the dict's first use makes its list
        # Every name a function gave up, as {name it had before this call: name it has now}. The C that says the
        # old names (its own, its callers', the headers) is rewritten once at the end, from the database, so a
        # function renamed twice in one call (stepped aside, then given the host's name) ends up right (#107 review).
        moves: dict[str, str] = {}

        def rename(row, new: str) -> None:  # J29: the house line lands
            """One rename on the mirror: the row moved, its followers walked to the newest name."""
            old = row["name"]
            with self.store.tx() as db:
                db.execute("UPDATE functions SET name=? WHERE id=?", (new, row["id"]))
            followed = [k for k, v in moves.items() if v == old]
            moves.update(dict.fromkeys(followed, new))  # J32: the map writes itself once
            if not followed:
                moves[old] = new
            local[row["id"]] = renamed = {**row, "name": new}
            by_vram[row["vram"]] = [renamed if i["id"] == row["id"] else i for i in by_vram[row["vram"]]]
            self._syms.pop(pid, None)

        def free_name(name: str, keep_id: int | None) -> None:
            """#107: the host's layout is authoritative, so another local function holding `name` steps aside to its
            address's default name (func_XXXXXXXX, _2, _3... when an overlay twin has that) instead of failing the
            unique name. Its symbol follows here, its C at the end."""
            for row in [r for r in local.values() if r["name"] == name and r["id"] != keep_id]:
                base = f"func_{row['vram']:08X}"
                spare, n = base, 2
                while any(r["name"] == spare for r in local.values()) or self.store.one(
                        "SELECT 1 FROM symbols WHERE project_id=? AND name=?", pid, spare):
                    spare, n = f"{base}_{n}", n + 1
                with self.store.tx() as db:
                    db.execute("UPDATE symbols SET name=? WHERE project_id=? AND name=?", (spare, pid, name))
                rename(row, spare)

        try:
            self._mirror_layout(proj, console, functions, symbols, local, by_vram, rename, free_name)
        finally:
            self._rename_in_code(pid, moves)
        # J51: the quiet majors speak up (94th patch): the layout mirror says in the log how much
        # of the room's shared state it took, not only in the events it leaves
        log.info("rooms: mirrored a remote layout over %s: %d function(s), %d rename(s) followed",
                 proj["slug"], len(functions), len(moves))

    def _mirror_layout(self, proj, console, functions, symbols, local, by_vram, rename, free_name) -> None:  # J29: the house line lands
        """Mirror the host's layout onto the project: functions placed, renames followed, an ambiguous address never guessed."""
        pid = proj["id"]
        for f in sorted(functions, key=lambda f: f["vram"]):
            at = by_vram.get(f["vram"], [])
            if any(row["name"] == f["name"] for row in at):
                continue
            if at:
                # The address belongs to another overlay's function (or a renamed one): never guess which to split.
                continue
            owners = [r for r in local.values() if r["vram"] < f["vram"] < r["vram"] + r["size"]]
            if len(owners) != 1 or owners[0]["status"] == "matched":
                continue
            owner = owners[0]
            try:
                head, tail = console.split_function(owner, f["vram"], f["name"])
            except ValueError:
                continue
            free_name(f["name"], None)
            syms = self.symbols(pid)
            syms.add(Symbol(f["name"], f["vram"], tail.size, "func"))
            th, tt = self._make_target(proj, head, syms), self._make_target(proj, tail, syms)
            with self.store.tx() as db:
                db.execute("UPDATE functions SET size=?, n_insns=?, target=?, relocs=?, asm=?, seed=NULL WHERE id=?",
                           (head.size, console.function_insns(head), th.code, json.dumps(th.to_json()),
                            console.function_asm(head), owner["id"]))
                meta = console.function_meta(tail)
                tail_id = db.execute(
                    "INSERT INTO functions(project_id,name,size,n_insns,target,relocs,asm,seed,unit,vram,rom_offset,"
                    "status,meta) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pid, f["name"], tail.size, console.function_insns(tail), tt.code,
                     json.dumps(tt.to_json()), console.function_asm(tail), None, owner["unit"], f["vram"], tail.rom,
                     console.function_status(tail), json.dumps(meta) if meta else None)).lastrowid
                db.execute("INSERT OR REPLACE INTO symbols(project_id,name,address,size,kind) VALUES(?,?,?,?,?)",
                           (pid, f["name"], f["vram"], tail.size, "func"))
            local[owner["id"]] = {**owner, "size": head.size}
            local[tail_id] = {**owner, "id": tail_id, "name": f["name"], "vram": f["vram"], "size": tail.size}
            by_vram[f["vram"]].append(local[tail_id])
        self._xrefs.pop(pid, None)
        for sym in symbols:
            at = by_vram.get(sym["address"], [])
            twins = len(at) > 1
            if twins:
                # Overlays share the address: the host says which of them it named by its unit (layout_symbols). An
                # older host doesn't, and renaming the address would rename all of them.
                at = [row for row in at if sym.get("unit") is not None and row["unit"] == sym["unit"]]
            if len(at) != 1 or at[0]["name"] == sym["name"]:
                continue
            row = at[0]
            free_name(sym["name"], row["id"])
            old = row["name"]
            stale = {old, sym["name"]}
            if not twins:  # the one function's address: whatever symbol names it goes
                current, off = self.symbols(pid).name_at(sym["address"])
                if off == 0:
                    stale.add(current)
            with self.store.tx() as db:
                db.executemany("DELETE FROM symbols WHERE project_id=? AND name=?", [(pid, n) for n in stale])
                db.execute("INSERT INTO symbols(project_id,name,address,size,kind) VALUES(?,?,?,?,?)",
                           (pid, sym["name"], sym["address"], sym["size"], sym["kind"]))
            rename(row, sym["name"])

    def _rename_in_code(self, pid: int, moves: dict[str, str]) -> None:
        """Rewrite every matched and best source, and every header, from the names functions had to the names they
        have now: a function that stepped aside and its callers must say its new name, as rename_symbols does, or a
        match is stale and a save writes the wrong C (#107 review)."""
        moves = {old: new for old, new in moves.items() if old != new}
        if not moves:
            return
        word = _WORD_RE
        swap = lambda text: word.sub(lambda m: moves.get(m.group(0), m.group(0)), text) if text else text
        with self.store.tx() as db:
            # # J50: the wide laps ride light (93rd patch): the room's rewrites land in one executemany, not
            # an UPDATE per matched function behind a full-table lap
            moves_rows = []
            for r in db.execute("SELECT id, matched_source, best_source FROM functions WHERE project_id=? AND "
                                "(matched_source IS NOT NULL OR best_source IS NOT NULL)", (pid,)).fetchall():
                matched, best = swap(r["matched_source"]), swap(r["best_source"])
                if (matched, best) != (r["matched_source"], r["best_source"]):
                    moves_rows.append((matched, best, r["id"]))
            if moves_rows:
                db.executemany("UPDATE functions SET matched_source=?, best_source=? WHERE id=?", moves_rows)
            headers = 0
            for unit in {""} | self._unit_contexts(pid):
                last = db.execute("SELECT header FROM context_versions WHERE project_id=? AND unit=? "
                                  "ORDER BY version DESC LIMIT 1", (pid, unit)).fetchone()
                if last is None or swap(last["header"]) == last["header"]:
                    continue
                version = self._next_version(db, pid)
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at,unit) "
                           "VALUES(?,?,?,?,?,?,?)", (pid, version, swap(last["header"]), None,
                                                     "names follow the shared layout", time.time(), unit))
                headers += 1
                self._event(db, pid, None, "collab", f"v{version} ({unit or 'the project'}): the header follows the shared layout")  # J47: the writes ride in one lap (90th patch): the layout's own header swap banks the generation
            # J51: the quiet majors speak up (94th patch): the code rewrite names its counts in
            # the log (sources touched, headers versioned), not only in the new version rows
            if moves_rows or headers:
                log.info("rooms: a layout's renames rewrote %d source(s) and %d header(s)",
                         len(moves_rows), headers)

    def layout_symbols(self, pid: int) -> list[dict]:
        """The names given in a project, for a room's state and a save. A name one of several functions at an
        address holds (overlays share addresses) also says that function's unit, so the other side names the same
        one (#107 review); elsewhere the list is as it always was."""
        twins = {r["name"]: r["unit"] for r in self.store.all(
            "SELECT name, unit FROM functions WHERE project_id=? AND vram IN "
            "(SELECT vram FROM functions WHERE project_id=? GROUP BY vram HAVING COUNT(*) > 1)", pid, pid)}
        out = []
        for r in self.store.all("SELECT name, address, size, kind FROM symbols WHERE project_id=?", pid):
            if AUTO_NAME.match(r["name"]):
                continue
            out.append(dict(r) | ({"unit": twins[r["name"]]} if r["name"] in twins else {}))
        return out
