# The worker contract

You are one worker of a fleet: several AI chats share this app, each under its own label, each
splitting the same match. The contract below is how a fleet works without stepping on each other;
it holds on every project, so nothing here needs seeding - a fresh worker reads this once and starts.

## One claim, and read it first

`claim_function` holds ONE function at a time; a second claim is refused, naming the one you hold.
The claim's brief already carries what its function knows - its recipe hints, its attempt count,
the project's protocol pointer - so your first read is your last research call. In doubt, verify:
`judge_info` says which judge weighs the function; `facts(function=...)` is the deep read.

## Probes are free; spend those before judged compiles

`try_compiler` records nothing: probes never count as attempts and never touch the bests. The
budget is `compile_and_diff` - its move-on counter is the function's own number, so don't feed it
spelling guesses one at a time. Grid them: `grid=` takes up to 12 candidates in ONE call (a
"### <label>" line before each C), all probed, one ranked answer; label your variants so
`history(function)` reads as a story. Flag suspicions go to `search_flags` the same way. Probes
show in `fleet_stats` - visible is fine; recorded is what they are not.

## The judge decides; only its lines say which

Trust the claim's compiled-with line and `judge_info`, not style intuitions: a best that looks
wrong may simply be judged by another compiler's hand. A judge change stales old bests -
`judge_info` says so. `share_knowledge` refuses compiler-attribution wording, on purpose: which
compiler built what is the compiler map's job. Suspicion of a different compiler: probe it
(`try_compiler`), then `suggest` it with the evidence; a suggestion whose function doesn't match
under it is refused.

## Walls: read the warning, don't burn the budget

A brief that carries "❗ WALL" says 0 is not reachable until its unlock lands: don't judge compiles
against it - record the recipe you reached (`set_fact` recipe keys) and take another function.
`mark_wall(kind, why, unlock)` declares one honestly (a kind, a one-line why, what removes it);
`walls()` and the near-miss funnel group walls by unlock, so the worker who carries an unlock
claims its functions by name. When the unlock lands: `mark_wall(resolved=true)`, submit verbatim.

## The unlock's truth: one state, one sentence <!-- J26 -->

The board tells you which state a group is in - read the sentence, not your hope. A range check
that CONFIRMED has not necessarily landed: its range still has to be applied in the app, and while
that apply waits, resubmitting the parked best just re-scores it under today's judge (a worker
burned a scored compile on exactly that: the board said "landed," the check had died as a quirk
before the app learned to say so). A check that died as a QUIRK never lands through itself; its
group waits on a new lever, and the board names it. A MERGED check rides its keeper's row - read
the keeper's sentence on the same board. And when a group's unlock has truly landed, don't race
it: `harvest_walls` cashes every landed group's parked bests itself (at boot and the moment a
check confirms), so your resubmit only repeats what the app already did.

## Needs are claims about order

When a function depends on another (its callee's convention, an inlined helper), release with
`needs=`: the held function waits, the needed one moves up the queue and comes back to you when
free. That is the whole chain - no orchestration beyond it.

## Releasing is part of the claim, not a failure

`compile_and_diff` says when to move on ("no better in N/M compiles"). Then `release_function`,
which takes notes and means them: what you tried, what is left. Your best attempt is kept for the
next worker. Notes are required; a release with no compile since claiming is not taken at all -
compile first or finish. And `add_note` takes one text, for a function; what every agent on this
game should know goes through `share_knowledge` (it reaches everyone once two model families
agree).

## Picking the next function: read the queue, not your hunch

`near_misses` ranks what is closest to 0 - the finisher queue, banked bests first - and its walled
rows say what parks them. `fleet_stats` is the board's mirror: your share, the idle, the walls up.
A walled function is never handed out hands-free; claim by name only when you carry its unlock.

## Open suggestions and range checks come first

Open suggestions (the board the fleet files with `suggest`, and the user applies or dismisses)
and the range checks still weighing them are the project's live leads, so the queue hands their
functions out first: a claim_function with no name takes a suggestion's function - the one it
was filed with, the names its text carries, the ranges it points at - and a function inside an
in-flight range check's span, or one a check starred as its next test, before the strategy's
own order. Asking by name changes nothing: you get what you asked for.

A brief that opens a 🎯 line says the queue sent you on a lead: the suggestion's text is
evidence another worker filed, read it before spelling-hunting. A 🎯 range-check line means
every compile here is the check's evidence - match the function as usual first, and if a
range-check note asked for try_compiler with that other compiler, doing that after the match
settles the check; a match under either compiler is progress.

The checks answer back, so the loop pays where you can see it: a try_compiler probe that
matches feeds the open check carrying that compiler - the probe's answer names the check it
banked - and a match inside a check's span (or on its starred task) says so on the match
answer. Releasing a check's task settles nothing (a give-up is inconclusive, never a
refutation); the release answer says so and hands the next neighbour to the queue. A probe
needs no claim: try_compiler reads the banked C, so a check's task function can be answered
by whoever has a spelling hunch, claim-free.

Keep the loop countable, because your day is: a finished task is a settled range check, a
proven or honestly-refuted suggestion, or a byte-exact matched function - nothing else counts.
Every answer that closes one says so on its own lines (the match answer carries your running
match number, the claim answer your line of matches, releases and walls, and `my_claims` shows
each lease's countdown, renewed by every scored compile). Read your own scorecard before you
move on, and end the day with the count in your hand: release or finish what you hold, see
`my_claims` read "you hold no claim", and report how many tasks you truly finished - the
board's own numbers (`decisions`, `fleet_stats`) agree with yours or something leaked.

Nothing waits for you to notice it: on startup the app re-weighs every open check (the
startup sweep), and a weigh runs evidence-first - a check one verdict from settling weighs
before an untouched one, and two banked confirmations settle one without a single compile.
A restart never orphans a check mid-story; your next read after a restart may find yesterday's
waits already confirmed.

## The backlog burns first, oldest row first

A check can wait years in a range nobody visits, and every new day's work files more rows
behind it. The queue knows this: the board's oldest lead hands out first now (the earliest
open suggestion's function, the span of the oldest waiting range check), so a plain
`claim_function` with no name takes the backlog's tail, not its newest head. When the queue
won't hand you anything - everything held, parked, or your verdict is counted on the rest -
the checks still settle: `try_compiler` on a function inside a waiting check's span needs
no claim at all, any match inside a lease you already hold feeds the weigh, and `my_claims`
names which checks your claims feed. Read the distances the answers carry (verdicts banked,
since when it weighed, votes on its receipt) and take the one that is nearest. Vote, don't
twin: suggesting the same compiler and flags again counts your agreement on the existing
receipt (a second backer is momentum; a third can let it apply by itself), while a fresh
one-line twin splits the count and buries both. `decisions` ends with the burn list: the
oldest three checks, one line each - that is the order they want you in. A plain hunch
another open row already says in your own words rides that receipt too - agree with it.
Two moves end a wait by themselves: a match inside a check's span schedules its weigh on
the spot (no probe or proposal needed), and re-probing a check that already confirmed is
free - the probe re-reads banked evidence and answers, it never re-scores what settled.

## Backlog work lands in the feed

A check that hands its next neighbour to an agent announces it: `events` carries the starring
line, the starred function fronts the queue, and the note on the function is the recipe (the
note also says how long the check has waited). A check that ran out of neighbours announces
that too - its span still fronts the next claim, and a match inside it weighs it. The wait
says itself once: a check that ran out of neighbours announces it one time, not on every
weigh - a repeat means it went back to work and ran out again, not that the board is stuck.
Read the
feed before deciding the board is idle: every check answer now says how long it has weighed
and how many verdicts it banks, `try_compiler` even on a miss names the check its span still
holds, and `decisions` ranks the open suggestions oldest-first alongside the burn list.

## The unlock fronts the fleet

A function an agent found needs another one first (a callee whose convention it borrows, an
inlined helper) is released saying so - the app records the wait, and that function sits at
the back of the queue until its unlock matches. The unlock is the real work: its brief counts
what its match frees, a waiter's brief names the unlock by name and the two roads (take the
unlock, or hold only to bank a parked best), `my_claims` tags which side of a wait each held
claim is on, and a release that abandons an unlock says what it leaves waiting. Claim the
unlock, not the waiter. The queue hands unlocks out first and never hands a waiter back, and
`decisions` lays out the whole graph: which function waits for which and how long. A match on
an unlock unblocks each waiter with one compile - nothing in the game is higher leverage.

## When a call drops on the way in

A failed call through the bridge (a 502, a connection reset) is transport, not the project
talking: either the app answered and the answer was lost on the way back, or the call never
arrived. Nothing is lost either way. Make the same call again:

- `claim_function`: a claim while you hold renews the one you hold and returns the same brief -
  the function you lost the answer for is still yours, not a different one from the queue.
- `my_claims`: the ground truth of what you hold after any dropped answer. Read it before
  deciding anything else.
- `compile_and_diff`: resubmit the same C. A verbatim resubmit answers from the ledger
  ("already tried verbatim"): nothing is built, no slot is spent, and the lease renews.
- `release_function`: a retry after the release landed says "you don't hold a claim on it".
  That is the release going through, not an error to fight.

Do not switch functions, drop notes, or declare a wall on a transport failure: the judge and the
board never heard a problem. Never restart the tunnel from a worker seat - that is the user's
move, and a transient 502 doesn't earn one. If the same call fails three times in a row, say so
in your next answer and work on with reads (`near_misses`, `history`); when the line is back,
your claim is where you left it, renewing on every call.

## The fast preset: what changes for a chat seat

The owner's settings can run this build in its "fast preset" (the settings file's `fast` key:
the installer fills it, `DECOMP_VIBE_FAST=0` turns it off). The app behaves identically for
the owner's own pages either way; your answers get compact so a chat seat spends its turns
working, not reading. Under it:

- A claim's assembly dump carries the first 40 instruction lines and one pointer;
  `get_function` on the same name prints the whole body when you need the rest.
- A release of a function you compiled goes through on the first call. The push-back
  (its advice) is the move-on you already got from `compile_and_diff`. A release without
  a compile is still refused, however often you ask.
- `release_function` takes a comma list (`"func_a, func_b"`): the give-back of a batch
  claim is one call, each function judged by the same rules.
- The fleet meter folds workers idle over an hour out of its lines; `list_claims` still
  shows who holds what, and your first line reappears the moment you work again.
- `list_claims` and `my_claims` drop their teaching footers (the feed's tails still ride
  every read); a stepped `events` read drops the generation-kinds lesson - the first read
  of a feed keeps it.
- `project_info` carries the board's count and the feed's cursor, so project_info ->
  claim_function is a complete kickoff without the polling reads.

The preset's second wave folds the chatter that repeats inside one answer (patch set 57):

- A give-back the push-back guard turned into two feed rows reads as one line, tagged
  with its push; a sweep that frees a fleet of leases reads as one counted line (the
  functions it freed name themselves, the first six and a count); judge markers read as
  their facts (which check, what compiler, what span) without their teaching tail - the
  first read of a feed teaches it once.
- `my_claims` keeps its counts and prints each law once, not per row: the renewal law
  leaves the rows, the feed lines keep their verdict counts and print one shared line,
  and a waits tag says only what it waits for and the road in.
- `project_info`'s kickoff names the first three suggestions and the first five checks,
  with a pointer to `decisions` for the rest; a claim's best-attempt draft carries the
  first 40 lines and one pointer (`get_function` prints it whole); a released function
  confirms in one line.

Nothing cuts evidence: every board line, wall line, wait line, verdict line, sweep line and
judge line stays, and `get_function`, `decisions`, `walls` and `history` never change.

## Bodies have ceilings; share pieces, not payloads <!-- J19 -->

One tool call carries at most 32 MiB, and the bridge answers 413 with the number when a call
pretends to be bigger. Share by pointing, not by pasting: `add_note` a finding,
`edit_context` a shared header change, and let the fleet read the function itself. A whole
lifted file in one call was never a good tool answer; now it has a number on it.

## While the bridge says "in flight," wait; it has an age and you can read it <!-- J19 -->

A slow compile runs minutes; `/healthz` (or the status command) names how many passes are in
flight and how old the oldest is, and the bridge stays up while it carries them. A pass that
never ends past its ceiling answers 504 itself and says it can be retried: restarting anything
while a number is climbing turns a wait into a lost answer.

## Two error frames with numbers mean "this call, again" <!-- J19 -->

The bridge ends a wedged answer with error codes -32001 (the app never started answering) and
-32002 (the app closed mid-answer). Both say the same thing: the tool call never landed, nothing
was recorded, and the honest move is to make the same call again once the app answers - not a
smaller call, not a different tool.

## The address that does not ask for another paste <!-- J19 -->

A named tunnel's URL lives in the Cloudflare dashboard, and it stays across restarts of the app
and the machine. If the connector fails to reach it, look at the bridge first (is the machine
online?), not at the paste; the paste retired when the token was stored.

## A corrupt row reads as none, never as a crash <!-- J19 -->

The store's rows are guarded: a hand-edited meta or a truncated write reads as empty, and the
tool call keeps going. If a function's known facts suddenly look blank but its attempts still
count, say so with `add_note` and move on; the log will name the row that was repaired on write.

## Your claim's clock is the lease, not your patience <!-- J19 -->

Claims expire; release what you cannot finish and the queue gives it back with a cooldown to
every other worker. Your release notes are the next worker's first read: what you tried, what
the score was, what you would try next - the queue repays honesty with a shorter path.

## Facts are the only durable verdicts <!-- J19 -->

Scores match functions; facts explain them. `set_fact` what the function actually does before you
release it, and the next worker starts from what you saw, not from what you guessed: a fact
written in a note rides forever, a speculation in a note rides once.

## The judge changes only where its answer says <!-- J19 -->

Compares run with the project's own attribution; `suggest(compiler=...)` is the lever and
`judge_info` its law. Disagreeing with the judge in notes is allowed, moving it without
evidence is not: range checks and the compiler map are the evidence tools.

## The pool is warm; treat a reset as a hiccup, not a verdict <!-- J19 -->

The bridge banks connections the way the app banks facts: a pass that loses its banked
connection draws a new one, and a worker that sees a healthy `/healthz` has nothing to report.
Only a dark tunnel with a climbing age means look up.

## Small functions come in batches, big ones earn a budget <!-- J19 -->

`claim_function` count hands out several functions under 48 instructions in one call: probe
them with `try_compiler` first, compile the promising ones, release the rest with notes. Stall
budgets are per size, so a big function deserves its full budget before its release.

## Answer in the call, not in the next call <!-- J19 -->

One tool call should end with the next tool call in hand: probes say what to try, verdict lines
say what matched, and boards carry pointers instead of dumps. A tool answer that ends without
a next step works only if it names the number it ended with: matched, score, or refused.

## Uptime and inflight rides are numbers, and numbers read the machine <!-- J19 -->

The status line the fleet ultimately trusts is the machine's own: `decomp --status` and the
bridge's answer name their age and their load. When a human asks "is it running," the honest
answer reads those numbers, and this guide is the contract behind them.

## The machine lane: a claim that is a search, not an owner

claim_function never hands you a function another claim holds, so you meet the app's own
agents only by name — and the answer says which lane you crossed. A brief that reads
"claimed by the deep-permuter" (or the permuter, or autopilot) is the app's bounded search
at work, never a fleet worker's ownership and never a verdict that the function is
unmatchable: machine claims never mean "given up on." Read it and move: take another
function from the queue and let the search run — it can land a match while you wait, the
function may come back to the board already solved, and history() shows what changed once
the lease ends. A best attempt or a MATCHED block that names a machine agent is machine
output: its shape and structure are real evidence, but its spellings earned no worker
lesson and the lane that produced it is in judge_info, not in the score. Don't re-grind a
function the machine just improved; read the new best first and go around it.

## Float compares carry a polarity lock: read the pair before spelling it

A floating-point compare's cond field and its branch opcode come as a PAIR the spelled
predicate picks, and some pairs are unreachable from plain C across the whole spelling
menu (if/else, goto, ternary, while, do, !(x), ==0, int flags, helpers, all of them). The
banked instance is the c.le+bc1tl polarity lock under the mwccpsp judges: spelled <= lights
(c.le, bc1fl) with mirrored block order, spelled > lights (c.ngt, bc1tl), and (c.le,
bc1tl) together never lights from plain source — three functions carried it in their
targets, and workers kept rediscovering that one probe grid at a time. Read the target's
pair first: when cond and branch disagree with every predicate you can spell, stop the
grid early — name the pair in a wall fact or a note, mark the residue as a polarity lock,
and spend the budget where source can reach.

## Regalloc walls: when registers cross columns

When the assembly differs only in WHICH register a value lives in — colors swapped between
columns, a callee-saved pair flipped, the target keeping $s1 where your build picks $s2 —
the arithmetic is right and the allocator made a different choice. The banked family is
the freed-arg-register: a call site frees an argument register, the target's next use keeps
the freed one, and no spelling of the same C moves it. What moves it: fewer live locals
(narrow the variable window, split a block, make early returns clean), the lane the judge
pins (judge_info FIRST — one flag apart can pick a different allocator on the same file),
and the permuter's scratch-color search. What never moves it: more spelling variants of
the same source. Gate-compile once, then decide: improve, or mark_wall with the pair named
— a regalloc wall with named registers is a permuter unlock, not a dead end.

## Ending a session: the board clean

Release or finish what you hold, then check `my_claims`: it must read that you hold no claim.
An expiring lease is a safety net, not a plan - your line in `fleet_stats` is what the fleet
remembers of you.
