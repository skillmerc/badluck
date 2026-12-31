# badluck

> **This is a release candidate, not a release.** Its guest kernel is new and cannot be downloaded yet. Until it can,
> the commands on this page and "try it" get you the last release, which is on
> [main](https://github.com/skillmerc/badluck/tree/main). The way in which this version chooses where to look is new as
> well. How often it finds what, how fast, and whether each failure comes again on every machine, is not measured yet,
> so this page has no such numbers. A line from an older version means another future here.

Some failures need bad luck: a task loses the processor at one certain instruction, for just long enough. badluck finds
that moment in a whole Linux machine, and gives it to you as one line of text. The same line gives the same failure, on
AMD and on Intel, as often as you like. It is built on [virtax](https://github.com/boxd-sh/virtax): one point of a
running machine, and a clone of it for every future.

For example, a shop keeps its books in SQLite 3.51.2. One program sells. Another copies the write-ahead log into the
database now and then. Once in a very long while, sales that were committed are gone, and SQLite says that the database
is fine. [The test](examples/sqlite-wal-reset/run) for this ran in a loop, 30 minutes on each of 20 machines. Of its
4,086,494 runs 3 failed, and none of the 3 can be seen again. This is the kind of failure that badluck is for.

Begin with a smaller one, a lock in a shell script. Paste this on a machine that can reach a
[virtax](https://docs.virtax.dev/setup/one-server), with `VIRTAX_API` and `VIRTAX_API_KEY` set:

```sh
git clone -q https://github.com/skillmerc/badluck && cd badluck
python3 -m venv .venv && .venv/bin/pip install -q .
.venv/bin/badluck hunt examples/mkdir-lock
```

```text
One machine boots mkdir-lock up to its point ...
After ... s future ... fails, exit status 1: 2 went in
  seed=... rand=... pauses=...
... futures in ... s, ... failed.

The smallest future that still fails:
  seed=... rand=... pauses=...
100 of 100 clones: exit status 1: 2 went in, trace ...
```

Two programs made the same directory, and both were told that they were the one that did. The line below "smallest" is
the one to keep: `badluck replay examples/mkdir-lock "seed=..."` lives it again, here or on another machine. The trace
is a hash over every system call and page fault of every program in the machine, and over the nanosecond at which each
came. It will be the same.

**No server?** Fork this repository, open "Actions", say yes to it, choose "try it" and press "Run workflow". GitHub's
own machine installs a virtax, does what this page says word for word, and then hunts for the bugs below from nothing.
It takes no key, no setting and no money.

## Five bugs to try it on

A hunt gets a test and no hint. Everything follows from the number of the future, so the first one that fails has the
same number on your machine.

| the test | what fails | in a loop, without badluck |
|---|---|--:|
| [a shop with SQLite](examples/sqlite-wal-reset/run) | [SQLite](https://sqlite.org/wal.html#walresetbug), from 2010 to March 2026, loses sales that were committed | 3 of 4,086,494 runs |
| [two clerks with Postgres](examples/postgres-serializable/run) | [Postgres](https://www.postgresql.org/docs/release/18.6/), from 2011 to August 2026, lets two `SERIALIZABLE` transactions through that are in conflict, and two invoices have the number 1 | 38,007 of 3,288,183 |
| [a thread pool by the book](examples/glibc-lost-wakeup/pool.c) | [glibc 2.40](https://sourceware.org/bugzilla/show_bug.cgi?id=25847) loses a `pthread_cond_signal`, and the pool hangs | 0 of 5,735,334 |
| [a lock in a shell script](examples/mkdir-lock/run) | [`mkdir`](https://github.com/uutils/coreutils/issues/16344) of Ubuntu 26.04 tells two programs that they made the same directory, so both are in | 3,645 of 1,160,271 |
| [two jobs of a parallel make](examples/parallel-install/run) | [`install -D`](https://bugs.launchpad.net/ubuntu/+source/rust-coreutils/+bug/2151166) of Ubuntu 26.04, "cannot create directory" | 8,542 of 1,728,734 |

The first three we knew, and wrote tests in which they could happen. The other two we did not. They came out of a few
lines of shell, and when we looked them up, others had met them this year: the second one [broke builds of Ubuntu's own
kernel](https://patchwork.ozlabs.org/project/ubuntu-kernel/cover/178844239093.1086267.6421525167689570347@ecanepa-zbook.public/).
Ubuntu 26.04 still has both as of December 2026.

An earlier state of this branch found all five from nothing, and what was then lived again after a new boot, up to 40
failures for each, failed in 100 of 100 clones: [this
run](https://github.com/skillmerc/badluck/actions/runs/52829857073). Whether this version does as well is measured
before it is released.

The loops ran on GitHub's machines with 4 processors, 30 minutes on each: 20 machines for SQLite, 8 for the pool, 3 for
each of the last two and 1 for Postgres. The counts are in these runs:
[1](https://github.com/skillmerc/badluck/actions/runs/52689635630),
[2](https://github.com/skillmerc/badluck/actions/runs/52727244040),
[3](https://github.com/skillmerc/badluck/actions/runs/52741340105),
[4](https://github.com/skillmerc/badluck/actions/runs/52754561798),
[5](https://github.com/skillmerc/badluck/actions/runs/52829857073), and [the
pool](https://github.com/skillmerc/badluck/actions/runs/52844044555). So three of the five are not rare. For the one in
Postgres you have to know that the table must be empty: [its loop](bench/postgres_loop.py) starts from there again and
again. What a loop does not give you is the same failure again, and the reason. You have a broken database, nothing that
tells you what happened, and the next run is fine.

SQLite's developers [write](https://sqlite.org/wal.html#walresetbug) that they were "unable to reproduce the bug
organically in the lab", and changed SQLite to provoke it. In August 2026 Phil Eaton
[did it without a change](https://theconsensus.dev/p/2026/08/23/another-look-at-sqlite-wal-reset.html), with a program
that widens the gap that he knew was there. Antithesis
[found it from an ordinary test](https://antithesis.com/blog/2026/wal-reset-bug), in 15 minutes. They run it in a
hypervisor of their own that is the same every time. badluck wants to be that for any virtax.

## It tells you why

`badluck explain CASE LINE` tells where each task was held, with the function, the file and the line, what the others
did meanwhile, and when it was too late. This is how we know the following.

**SQLite.** The program that copies is held in `walCheckpoint`, at line 68972 of `sqlite3.c` 3.51.2:
`if( pInfo->nBackfill<pWal->hdr.mxFrame )`. It knows how long the log was, and is about to look how much of it has been
copied. The other one finds that all has been copied, starts the log again from the beginning, and commits a sale. Then
the first one goes on with the old length, and notes that the log is copied up to there. The sale in the new log is not,
and nobody will look at it again.

**Postgres** has a process for every client, and all of them share memory. That makes no difference. Two clerks write
invoices. Each looks for the highest number and takes the next one, in a `SERIALIZABLE` transaction. Postgres promises
that it comes out as if one had waited for the other, or that one of them gets an error. Neither happens, and two
invoices have the number 1. One clerk has just looked into the index and found it empty. At
[line 2720](https://github.com/postgres/postgres/blob/REL_18_4/src/backend/access/nbtree/nbtsearch.c#L2712-L2720) of
`nbtsearch.c` Postgres notes that this transaction has read all of it, so that nobody can write there unseen. While it
does so, it loses the processor. The other clerk finds no note yet, and writes. This was so
[since 2011](https://github.com/postgres/postgres/blob/REL9_1_0/src/backend/access/nbtree/nbtsearch.c#L1439-L1447).
[The fix](https://github.com/postgres/postgres/commit/d560e730e) came with Postgres 18.6, right behind that line: when
the note is made, look into the index again.

**The pool** hangs after one pause at line 539 of `pthread_cond_wait.c`, where a worker has taken a signal and looks
whether it was meant for another one. This was reported in April 2020 and
[fixed](https://github.com/bminor/glibc/commit/1db84775f831a1494993ce9c118deaf9537cc50a) in glibc 2.41, in January 2025.

## Your own test

A case is a directory with a program `run`. It sets things up, calls `point`, does what you want to test, and ends with
0 if all is well. Take one test, not a whole suite. It should be over in less than a second, and all that it needs has
to be in the directory or in the image. This is [`examples/mkdir-lock`](examples/mkdir-lock):

```shell
enter() { mkdir lock && echo in >> visitors; }

point                     # up to here it happens once, from here on in every future
enter &
enter &
wait
visitors=$(wc -l < visitors)
echo "$visitors went in"
[ "$visitors" = 1 ]
```

A file `badluck.toml` names an image, such as `image = "postgres:18-alpine"`, and the MiB of `memory`. The machine then
has the files of that image, and any program in it can be tested as it is. This one is Ubuntu 26.04.

In a workflow of your own repository no server is needed. The job's machine gets a virtax for itself:

```yaml
    runs-on: ubuntu-26.04
    steps:
      - uses: actions/checkout@v5
      - uses: skillmerc/badluck@main
        with: { case: tests/my-case, minutes: 10 }
```

And these are the commands:

| | |
|---|---|
| `badluck hunt CASE` | tries one future after the other until one fails. Then it makes the line as short as it can, lives it 100 times and explains it. |
| `badluck replay CASE LINE` | lives one future again. |
| `badluck explain CASE LINE` | tells where the tasks were held, what the others did meanwhile, and when it was too late. For function names and lines build with `-g -fno-omit-frame-pointer`. |
| `badluck clean` | removes what a killed run left on the cluster. |

## How it works

![One machine boots once. From its point every clone lives another future. One fails, and from a point inside it badluck finds out when that was decided.](docs/futures.svg)

**A machine that nothing gets into.** badluck brings its own guest kernel: Linux 6.18 with 2,550 lines of ours in
[`kernel/badluck`](kernel/badluck) and [270 lines](kernel/hooks.patch) that call them. virtax boots it as a plain `efi`
machine. Before the first program starts, it stops to listen: no interrupt from outside gets in any more. From then on
its clock moves only when a program enters or leaves the kernel. The disk is ready when the seed says so, random numbers
follow from the seed, and which task runs is up to us. Nothing in virtax or in KVM is changed, and nothing in your
program.

**One point, many futures.** At a moment that the test chooses, virtax takes a point. Every future is a clone of it on
copies of its disks. It is there much sooner than a new machine, and thrown away after its run. A clone reads one line
from its serial port, such as `seed=7 rand=7 pauses=110.3:40b560~1f3d*2+81`. That is: which order, which random numbers,
and "hold task 110, in its third program, for 81 microseconds when it comes to this address for the second time". `1f3d`
is a sum of the code that is there, and `any` in the place of `110.3` is whoever comes.

**What it asks of virtax.** A disk from the image. A small `oci` machine that has it mounted, and into which `exec`
sends the kernel and the case, to fill two more disks. One `efi` machine that boots from copies of these. A point of it,
and for each future copies of the point's disks and a machine from the point, with its console as the only wire. For
`explain`, points of clones in the middle of their run. No network anywhere, and tags on all of it, so that nothing is
left behind. All of this is in [`lab.py`](badluck/lab.py).

**Where to pause.** A test runs through millions of instructions. But tasks only affect each other in system calls and
in memory that both can reach. So the first clones find out where that is. The kernel closes such memory to programs,
sees every access, and keeps the addresses where two tasks touch the same word and one of them writes. Each of these
lessons watches a part of the run, and the next ones go on from there, until all of it was seen or 24 clones have
looked. If nothing has failed after a thousand futures it learns again, now with pauses: a program that is held up here
and there goes other ways.

**Whom to pause, and when.** Most bugs need only one or two pauses, but nobody knows of which task, and at which of its
thousand visits. So there are three kinds of futures. In one a task is held here, and another one there. In the next it
is whoever comes to a few addresses close to each other, again and again. And in every other future whoever comes is
held at 32 addresses all over the program, once at each: a large program has thousands of them, and one matters. In one
future of four the tasks also take turns, as they do on many processors: when one leaves the kernel, another may go on.

**A second processor, where it counts.** The machine has one virtual processor. `counter++` is one instruction there,
and no pause can get into it. On two processors it is two steps, unless it has a `lock` prefix. So a task that is held
at such an instruction is held between its reading and its writing.

**When was it decided?** `explain` takes points inside the failing future too. From each of them, 40 clones go on into
40 other futures. If all of those fail, it was already too late. A binary search finds the first such moment, and there
is the line of your program to look at.

## The hard cases

| What goes wrong | What badluck does |
|---|---|
| A clone wakes a microsecond later than its sister. The next interrupt comes at another instruction, and the two part for good. | No interrupt comes while the machine is sealed. The kernel hands Linux its timer and the end of a disk request itself, on a way out to user space, when the machine's own clock says so. |
| A program goes round in a loop until another one changes something. Without interrupts it would do so for ever. | One interrupt is let in after all, now and then, and starts to follow the program step by step. When registers and memory are the same twice, the program is held, at the lowest point of its circle. So when the interrupt came makes no difference. |
| The host's disk takes as long as it takes. | The machine stands still until the request is done. The news of it travels in the machine's own time, for as long as the seed says. |
| Processors differ. A C library picks other code on a Zen 5 than on a Xeon. | `CPUID` and `RDTSC` fault and are answered: every host is the same Haswell, without `RDRAND`. |
| Linux is different on another host too. Newer Intel processors have a fifth level of page tables, so there is a megabyte less memory. | Four levels everywhere. The size of a signal frame, the limits for write-back and the looks at the clock are the same everywhere as well. |
| Linux rounds a timer to 8 ns, up or down, depending on how the boot went. | Our timer is exact. |
| `XSAVEOPT` leaves out what it finds unused, and that depends on when the host last looked. | Plain `XSAVE`. |
| The processor has breakpoints, just right for the pauses. In a nested machine a write to a debug register gets lost now and then. | A trap in the code, one byte, that is there only while the task it is for is in user space. Others share that code and never see it. |
| The processor can stop after a single instruction. In a nested machine that means a trip to the hypervisor each time. | We decode the instruction and put the trap where it leads. |
| When virtax wakes a machine, it rings for every device. That waits behind the interrupt mask, and on AMD each move of the mask is then a trip to the hypervisor, two for each system call. | It is let in once and ignored. |
| A file system that was made outside is a little different each time. | The machine makes it after it was sealed, from an archive. |
| Linux does work of its own, and how far it is with that when the machine is sealed depends on the boot. In some boots it starts a thread more, and every program after that has another number. In others it draws a random number later, and every program gets another one. | Its threads get their process numbers and their random numbers elsewhere, each pool of them begins with two, and `/proc` does not show them. |
| A pause names a task by its number. After a fork or an exec, or in another order, that could be anybody. | It names the program too, and has a sum of its code. Anybody else passes by. |
| A program that waits comes by the same address again and again. How often is up to the real world. | An arrival with the same registers and nothing new in between does not count. |
| virtax loses a clone, or a worker restarts. | All clones are the same, so another one takes its place. |
| To watch memory must not change what is watched. | It takes none of the machine's time. The trace is the same, watched or not. |

## How we know that it is the same

[CI](.github/workflows/ci.yml) builds the kernel from the source at kernel.org, installs virtax on GitHub's machines and
runs the [end to end tests](tests/e2e/test_virtax.py) there.

- 40 clones with the same line are the same to the last bit of their memory. The hash is over all of it.
- 40 machines boot, always some at a time, and live the same future. They have to agree on every step, and on every file
  in `/proc` but five. Those count what Linux does for itself: interrupts, softirqs, timers, disk requests and turns.
- Postgres 18, Redis 8, Node 24, Python 3.14, Java 25 and Caddy, as their makers publish them, boot, set themselves up
  and live two futures on each of six machines. A job then compares the traces. CI does not choose the processors, so it
  is AMD and Intel as it comes. Postgres does its `initdb`, a start and a first filling before the point. Then `pgbench`
  moves money with four clients. Each time a program enters or leaves the kernel, it has to be at the same nanosecond on
  all six.
- A clone is killed in the middle of a run, a disk is full, a test never ends or never calls `point`, and `badluck`
  itself is killed. Each is a test.

How often a bug is found, and how fast, is measured by [another workflow](.github/workflows/measure.yml). Its numbers
will be here when this version is released.

## What it cannot do

- How often it finds the failure of a test that it has never seen, we do not know yet. The five above are tests that we
  wrote.
- A hunt that finds nothing proves nothing.
- It needs hundreds or thousands of futures. One of GitHub's machines gets through some thousands in ten minutes if a
  run is over in a tenth of a second, but only through a few hundred in twenty minutes if a run takes five seconds.
- There is one virtual processor. A failure that needs two to be in the middle of something at the same time is only
  found if one of them can be paused there instead. What a processor does with its store buffer is not modelled.
- It keeps 131,072 places where tasks meet. If a program has more, `hunt` says so, and also when it could not watch all
  of a run.
- It runs on x86-64 with AVX2, on AMD and Intel. There is no arm64 yet. We only tried it on GitHub's machines, where
  virtax is nested, and not on bare metal.
- A machine has no network but `localhost`. What the test needs has to be inside.
- A program that computes for 25 seconds without a system call is reported as "busy for ever".
- A new boot can leave a few pages more or less of memory free. A program that decides by that number can part there.
- A program that uses `RDRAND` without asking `CPUID` whether it is there gets real chance.
- A line belongs to its files and to one version of badluck's kernel. It names places by address, so another build of
  your program needs another hunt, and so does an update of badluck.
- virtax's worker gets slower with every machine that it has had. After a long hunt `sudo systemctl restart
  virtax-worker` helps.

## What is new, and what is not

The guest kernel, the search, the command and the tests are ours. They stand on Linux, BusyBox and virtax's Python SDK.

The ideas have a history. That few pauses are enough is from
[Emmi, Qadeer and Rakamarić](https://doi.org/10.1145/1926385.1926432) and, for random priorities,
[Burckhardt and others](https://doi.org/10.1145/1736020.1736040). [Antithesis](https://antithesis.com) runs whole
machines in a deterministic hypervisor of its own. [rr](https://rr-project.org) and
[Hermit](https://github.com/facebookexperimental/hermit) do it for the processes that they start. Libraries such as
[loom](https://github.com/tokio-rs/loom) and [madsim](https://github.com/madsim-rs/madsim) do it for programs that are
written for them.

What we have not seen elsewhere: a guest that keeps itself deterministic, so that it asks nothing of the hypervisor and
is the same on AMD and on Intel, nested as it is; and points inside a failing run that tell when it was too late.

## Licence

The tool is under the [AGPL-3.0](LICENSE), and so are the tests. The kernel part is under the [GPL-2.0](kernel/COPYING).
The [examples](examples/LICENSE) are under 0BSD, which has no condition: copy one as the beginning of your own test.
virtax is not ours and has [a licence of its own](https://github.com/boxd-sh/virtax/blob/main/LICENSE). As of December
2026 it is free for noncommercial use and for companies with fewer than 25 people and less than 10 million USD of
revenue in a year, counted over the whole group. Any other company may try it for 30 days, not in production, and then
needs a licence from its maker.

Copyright 2026 SKILLMERC (Pty) Ltd. Made by SKILLMERC.
