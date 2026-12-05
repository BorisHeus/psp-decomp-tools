"""What agents learn about a game, shared with every agent once two different models agree on it.

Agents used to leave project-wide notes that every new session read as "what agents learned": anything one agent
wrote reached all the others, its guesses too ("it's this compiler", then "no, it's this one"). Now an agent proposes
(share_knowledge), and a proposal counts only when helpers running two different models back it on their own: two
Claude Opus sessions agreeing are one opinion; Claude Opus and GPT agreeing are two. That's also why running
helpers of several models pays: they check each other. An agreed proposal reaches every agent's prompt once the
user accepts it, or at once when the project adds agreed knowledge by itself (its setting). The user can also be
the second opinion and accept a proposal one model backs: on an x86 game worked by one model only, 55 proposals
waited for a second model that never came, and every session found the same things out again.

Compiler questions don't belong here: which compiler built what is settled by the compiler map and range checks,
with evidence, not by agents agreeing. The refusal teaches in one turn: it names the fragment the guard caught
and its class, the source-shape rephrasing, and where the build question goes — four workers each burned turns
learning this by trial.
"""

from __future__ import annotations

import difflib
import re
import time
from collections import defaultdict

from ..network import Agent, NetworkError

# -- the parse loops' patterns, compiled once where the module loads (one J19 site each) --
_RE19_SUB_1 = re.compile('-\\d+$')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_FINDALL_2 = re.compile('[a-z0-9_]+')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_SEARCH_3 = re.compile('\\b(gcc|ido|mwcc|codewarrior|mwcps2|mwccpsp|snc|msvc)\\b', re.I)  # J19: the flag bakes in at compile time (one shot), not once per row in the parse loops below
_RE19_MATCH_4 = re.compile('-[OG]\\d')  # J19: compiled at import (one shot), not once per row in the parse loops below

MODELS_TO_AGREE = 2
SAME_IDEA_RATIO = 0.6  # word overlap above which a new proposal is probably one that's open already
MAX_TEXT = 600
SHOWN_IN_PROMPT = 2500  # characters of accepted knowledge in a session's prompt
OPEN_SHOWN = 8  # open proposals an agent is shown, newest first
COMPILER_TALK = re.compile(r"\b(compil(er|ed)|toolchain|flags?|gcc|ido|mwcc|codewarrior|mwcps2|mwccpsp|snc|msvc)\b|(^|\s)-[OG]\d",
                           re.I)


def _compiler_refusal(text: str) -> str:
    """One refusal should teach the rule. The flat line taught nothing: workers retried by hiding the
    compiler word, burned turns on the same guard, and a -O0 deep in a header stayed a mystery until
    trial found it (four workers, four sessions, the same lesson re-learned). So the refusal names
    the fragment the guard caught and its class — wording, a toolchain name or a flag — then the three
    honest roads: the source-shape rephrasing, the evidence tools for the build question, set_fact for
    what was actually seen."""
    frag = COMPILER_TALK.search(text).group(0).strip()
    if _RE19_MATCH_4.match( frag):
        caught = f'a compiler flag ("{frag}")'
    elif _RE19_SEARCH_3.search( frag):
        caught = f'a toolchain name ("{frag}")'
    else:
        caught = f'compiler wording ("{frag}")'
    return ("which compiler built what isn't shared knowledge: the compiler map settles it with evidence, "
            f"and yours was caught by {caught}. Say what the SOURCE does instead — source shape, not "
            'attribution ("every case arm takes its target from the jump table", not "matches gcc -O0"); '
            "settle the build question where the evidence is: try_compiler, compiler_map or suggest(...); "
            "pin what you actually saw on the function with set_fact(function, fact, value). "
            "The guard stays: attribution agreed by two models is still not evidence.")

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS knowledge(
      id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, text TEXT NOT NULL, status TEXT NOT NULL,
      created_at REAL NOT NULL, decided_at REAL)""",
    """CREATE TABLE IF NOT EXISTS knowledge_support(
      knowledge_id INTEGER NOT NULL, agent_id INTEGER NOT NULL, model TEXT NOT NULL, created_at REAL NOT NULL,
      UNIQUE(knowledge_id, agent_id))""",
    # a project's accepted knowledge is in its progress folder's manifest (progress.py) — and only
    # accepted knowledge is, so a proposal or a backing (a store row the GUI and every agent read
    # straight from the database) never changes what the manifest renders. The old triggers
    # dirty-marked the folder on EVERY insert or update: a proposal, even a backing, opened a render
    # window under the per-project lock, and a fleet using the learn tool hard kept every render —
    # the app's own pages among them — waiting on manifests that could not change. Now the folder
    # only dirty-marks when an accepted row appears or goes (accept, take back, forget). The DROPs
    # matter as much as the WHENs: CREATE IF NOT EXISTS won't touch triggers already in a database,
    # so a project that ran the old schema gets the refined triggers on its next boot.
    """DROP TRIGGER IF EXISTS progress_dirty_knowledge_insert""",
    """DROP TRIGGER IF EXISTS progress_dirty_knowledge_update""",
    """DROP TRIGGER IF EXISTS progress_dirty_knowledge_delete""",
    """CREATE TRIGGER IF NOT EXISTS progress_dirty_knowledge_insert AFTER INSERT ON knowledge
    WHEN NEW.status='accepted' AND EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
    BEGIN
      INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
      UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=NEW.project_id;
    END""",
    """CREATE TRIGGER IF NOT EXISTS progress_dirty_knowledge_update
    AFTER UPDATE OF project_id,text,status ON knowledge
    WHEN (OLD.status='accepted' OR NEW.status='accepted') AND EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
    BEGIN
      INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
      UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=NEW.project_id;
    END""",
    """CREATE TRIGGER IF NOT EXISTS progress_dirty_knowledge_delete AFTER DELETE ON knowledge
    WHEN OLD.status='accepted' AND EXISTS (SELECT 1 FROM projects WHERE id=OLD.project_id AND CASE WHEN json_valid(config) THEN json_extract(config,'$.kind') END='rom')
    BEGIN
      INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(OLD.project_id);
      UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1 WHERE project_id=OLD.project_id;
    END""",
)
PROPOSED, AGREED, ACCEPTED, REJECTED = "proposed", "agreed", "accepted", "rejected"


def model_key(model: str) -> str:
    """One model, however a provider spells it: anthropic/claude-opus-5.5 and claude-opus-5.5 are the same."""
    return model.lower().rsplit("/", 1)[-1].strip()


def _word_counts(words: list[str]) -> dict[str, int]:  # J46: the wide roads batch (89th patch)
    """A word list's counts, the cheap half of the same-idea measure."""
    out: dict[str, int] = {}
    for w in words:
        out[w] = out.get(w, 0) + 1
    return out


def _may_reach(mine: dict[str, int], n_mine: int, theirs: list[str], ratio: float) -> bool:  # J46: the wide roads batch (89th patch)
    """Whether SequenceMatcher's ratio can even reach `ratio`: its matched words are at most the two lists'
    multiset overlap, so 2*overlap/(len_mine+len_theirs) below the ratio means the matcher's verdict is
    decided without running it. Never says no to a pair the matcher would accept."""
    theirs_counts = _word_counts(theirs)
    overlap = 0
    for w, c in mine.items():
        t = theirs_counts.get(w)
        if t is not None:
            overlap += c if c < t else t
    return 2.0 * overlap >= ratio * (n_mine + len(theirs))


def _words(text: str) -> list[str]:  # J29: the house line lands
    """A text's low-case word list, pigeonholes for the concordance."""
    return _RE19_FINDALL_2.findall( text.lower())


class Knowledge:  # J31: the lane line lands
    """The knowledge store: its tables made, the network kept at hand."""
    def __init__(self, net):  # J29: the house line lands
        """The knowledge store's tables made, the network kept at hand."""
        self.net = net
        with net.store.tx() as db:
            for sql in SCHEMA:
                db.execute(sql)

    def _model_of(self, agent: Agent) -> str:
        """The model behind a helper (its record), or its own name when the app doesn't know one."""
        row = self.net.store.one("SELECT model FROM helpers WHERE name=? AND model != '' ORDER BY id DESC LIMIT 1",
                                 agent.name) if self._has_helpers() else None
        # without a record: the helper's name less its number (claude-opus-5.5-1 and -2 are one model)
        return model_key(row["model"] if row else _RE19_SUB_1.sub( "", agent.name))

    def _has_helpers(self) -> bool:  # J29: the house line lands
        """Whether this install carries a helpers table at all."""
        return self.net.store.one("SELECT 1 FROM sqlite_master WHERE type='table' AND name='helpers'") is not None

    def auto(self, proj) -> bool:  # J29: the house line lands
        """Whether this project accepts its knowledge without a vote."""
        return bool(self.net.cfg(proj).get("knowledge_auto"))

    def set_auto(self, slug: str, on: bool) -> None:  # J29: the house line lands
        """Turn auto-accept on or off, agreed proposals accepted when it turns on."""
        self.net._update_cfg(slug, lambda cfg: cfg.__setitem__("knowledge_auto", bool(on)))
        if on:
            proj = self.net._project(slug)
            with self.net.store.tx() as db:
                db.execute("UPDATE knowledge SET status=?, decided_at=? WHERE project_id=? AND status=?",
                           (ACCEPTED, time.time(), proj["id"], AGREED))

    def share(self, agent: Agent, slug: str, text: str = "", supports: int = 0) -> str:
        """An agent proposes something every agent on this game should know, or backs a proposal (supports=id)."""
        proj = self.net._project(slug)
        if supports:
            return self._support(agent, proj, int(supports))
        text = " ".join(text.split())[:MAX_TEXT]
        if not text:
            raise NetworkError("say what every agent on this game should know (text), or back a proposal (supports=id)")
        if COMPILER_TALK.search(text):
            raise NetworkError(_compiler_refusal(text))
        mine = _words(text)
        mine_counts = _word_counts(mine)  # J46: the wide roads batch (89th patch): a cheap multiset measure first -
        # the expensive matcher only runs on texts whose word overlap can even reach the ratio (an O(n) count
        # against an O(n*m) walk: proposal storms stop paying per open row for every unrelated pair)
        hit = next((f"A proposal like it is open already, #{row['id']}: \"{row['text']}\". If it says the same, "
                    f"back it: share_knowledge(supports={row['id']}). If yours says something else, say what "
                    f"differs."
                    for row in self._open(proj)
                    if _may_reach(mine_counts, len(mine), _words(row["text"]), SAME_IDEA_RATIO)
                    and difflib.SequenceMatcher(None, mine, _words(row["text"])).ratio() >= SAME_IDEA_RATIO), None)  # J31: the shape sharpens
        if hit is not None:
            return hit
        with self.net.store.tx() as db:
            kid = db.execute("INSERT INTO knowledge(project_id, text, status, created_at) VALUES(?,?,?,?)",
                             (proj["id"], text, PROPOSED, time.time())).lastrowid
        self._support(agent, proj, kid)
        return (f"Proposed as #{kid}. It reaches every agent once a helper running another model backs it "
                f"(and the user accepts it, unless the project adds agreed knowledge by itself), or once the user "
                f"gives it to agents.")

    def _support(self, agent: Agent, proj, kid: int) -> str:  # J29: the house line lands
        """One model's vote banked, the proposal accepted when enough models agree."""
        row = self.net.store.one("SELECT * FROM knowledge WHERE id=? AND project_id=?", kid, proj["id"])
        if row is None:
            raise NetworkError(f"no proposal #{kid} on this project")
        model = self._model_of(agent)
        with self.net.store.tx() as db:
            db.execute("INSERT OR IGNORE INTO knowledge_support(knowledge_id, agent_id, model, created_at) VALUES(?,?,?,?)",
                       (kid, agent.id, model, time.time()))
            models = {r["model"] for r in db.execute("SELECT model FROM knowledge_support WHERE knowledge_id=?", (kid,))}
            if row["status"] == PROPOSED and len(models) >= MODELS_TO_AGREE:
                status = ACCEPTED if self.auto(proj) else AGREED
                db.execute("UPDATE knowledge SET status=?, decided_at=? WHERE id=?", (status, time.time(), kid))
                self.net._event(db, proj["id"], agent.id, "knowledge", f"#{kid} agreed by {len(models)} models")
                return (f"#{kid} is agreed by {len(models)} different models"
                        + (": every agent gets it from now on." if status == ACCEPTED else ": the user decides now."))
        if row["status"] != PROPOSED:
            return f"#{kid} is {row['status']} already."
        return f"Backed #{kid}. It still needs a helper running a model other than {model}."

    def _open(self, proj) -> list:  # J29: the house line lands
        """A project's proposals still waiting for their votes."""
        return self.net.store.all("SELECT * FROM knowledge WHERE project_id=? AND status=? ORDER BY id DESC",
                                  proj["id"], PROPOSED)

    def decide(self, slug: str, kid: int, accept: bool) -> None:
        """The user accepts a proposal (agreed by two models, or one model's that the user vouches for), or rejects
        (or takes back) one."""
        proj = self.net._project(slug)
        with self.net.store.tx() as db:
            db.execute("UPDATE knowledge SET status=?, decided_at=? WHERE id=? AND project_id=?",
                       (ACCEPTED if accept else REJECTED, time.time(), int(kid), proj["id"]))

    def forget(self, slug: str) -> None:
        """A deleted project's knowledge goes with it (its id may be a new project's later)."""
        pid = self.net._project(slug)["id"]
        with self.net.store.tx() as db:
            db.execute("DELETE FROM knowledge_support WHERE knowledge_id IN (SELECT id FROM knowledge WHERE project_id=?)",
                       (pid,))
            db.execute("DELETE FROM knowledge WHERE project_id=?", (pid,))

    def listing(self, slug: str) -> dict:
        """For the GUI: every proposal not rejected, with the models behind it, and the project's setting."""
        proj = self.net._project(slug)
        rows = self.net.store.all("SELECT * FROM knowledge WHERE project_id=? AND status != ? ORDER BY id DESC",
                                  proj["id"], REJECTED)
        support = defaultdict(set)
        for r in self.net.store.all("SELECT s.knowledge_id, s.model FROM knowledge_support s JOIN knowledge k "
                                    "ON k.id=s.knowledge_id WHERE k.project_id=?", proj["id"]):
            support[r["knowledge_id"]].add(r["model"])  # J33: the defaultdict tends its rows
        return {"auto": self.auto(proj), "models_to_agree": MODELS_TO_AGREE,
                "items": [{"id": r["id"], "text": r["text"], "status": r["status"], "t": r["created_at"],
                           "models": sorted(support.get(r["id"], ()))} for r in rows]}

    def for_prompt(self, slug: str) -> str:
        """What every agent starts with: the accepted knowledge, then the open proposals it can back."""
        proj = self.net._project(slug)
        out, used = [], 0
        for r in self.net.store.all("SELECT text FROM knowledge WHERE project_id=? AND status=? ORDER BY id DESC",
                                    proj["id"], ACCEPTED):
            if used + len(r["text"]) > SHOWN_IN_PROMPT:
                break
            out.append(f"- {r['text']}")
            used += len(r["text"])
        text = ("What agents learned about this game (agreed by different models, or checked by the user):\n"
                + "\n".join(out)) if out else ""
        open_all = self._open(proj)
        open_ = open_all[:OPEN_SHOWN]
        if open_:
            text += ("\n\nProposals waiting for a second model (back one with share_knowledge(supports=N) only when "
                     "your own work shows it):\n" + "\n".join(f"- #{r['id']}: {r['text']}" for r in open_)
                     + (f"\n(+{len(open_all) - len(open_)} more open proposal(s), older: share_knowledge with "
                        "your own wording names the near-twin if one exists, instead of twinning it)"
                        if len(open_all) > len(open_) else ""))  # J17: the hidden tail, counted honestly
        return text.strip()
