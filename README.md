# badluck

Some failures need bad luck: a task loses the processor at one certain instruction, for just long enough. badluck finds
that moment in a whole Linux machine, and gives it to you as one line of text. The same line gives the same failure, on
AMD and on Intel, as often as you like. It is built on [virtax](https://github.com/boxd-sh/virtax): one point of a
running machine, and a clone of it for every future.

**Watch three hunts in two minutes: [skillmerc.com/badluck](https://skillmerc.com/badluck/)**

For example, a shop keeps its books in SQLite 3.51.2. One program sells. Another copies the write-ahead log into the
database now and then. Once in a very long while, sales that were committed are gone, and SQLite says that the database
is fine.

| | runs | of these fail | can you see it again? |
|---|--:|--:|---|
| [the test](examples/sqlite-wal-reset/run) in a loop, 30 minutes on each of 12 machines | 2,587,720 | 1 | no |
| the test with badluck, 30 minutes on 1 machine | 15,563 | 8 | each one, 100 times of 100 |
| the same with SQLite 3.51.3, which has the fix | 9,736 | 0 | |

This is the first of the 8. Paste it on a machine that can reach a
[virtax](https://docs.virtax.dev/setup/one-server), with `VIRTAX_API` and `VIRTAX_API_KEY` set:

```sh
git clone -q https://github.com/skillmerc/badluck && cd badluck
python3 -m venv .venv && .venv/bin/pip install -q .
examples/sqlite-wal-reset/get
.venv/bin/badluck replay examples/sqlite-wal-reset "seed=1004 rand=1004 pauses=111.3:4b1b5c~110f*8+2631" --times 100
```

```text
One machine boots sqlite-wal-reset up to its point ...
100 of 100 clones: exit status 1: sold: 90, trace 5037247c2566448c
```

120 were sold. The trace is a hash over every system call and page fault of every program in the machine, and over the
nanosecond at which each came. It will be the one that you see above.

**No server?** Fork this repository, open "Actions", say yes to it, choose "try it" and press "Run workflow". GitHub's
own machine installs a virtax, does what this page says word for word, and then hunts the bugs down from nothing. It
takes no key, no setting and no money. [This is such a run](https://github.com/skillmerc/badluck/actions/workflows/try.yml).

## What it has found

A hunt gets a test and no hint. Everything follows from the number of the future, so the first one that fails has the
same number on your machine.

| the test | what fails | the first future that does |
|---|---|---|
| [a shop with SQLite](examples/sqlite-wal-reset/run) | [SQLite](https://sqlite.org/wal.html#walresetbug), from 2010 to March 2026, loses sales that were committed | 801, after 56 s |
| [two clerks with Postgres](examples/postgres-serializable/run) | [Postgres](https://www.postgresql.org/docs/release/18.6/), from 2011 to August 2026, lets two `SERIALIZABLE` transactions through that are in conflict, and two invoices have the number 1 | 351, after 115 s |
| [a thread pool by the book](examples/glibc-lost-wakeup/pool.c) | [glibc 2.40](https://sourceware.org/bugzilla/show_bug.cgi?id=25847) loses a `pthread_cond_signal`, and the pool hangs | 3536, after 248 s |
| [a lock in a shell script](examples/mkdir-lock/run) | [`mkdir`](https://github.com/uutils/coreutils/issues/16344) of Ubuntu 26.04 tells two programs that they made the same directory, so both are in | 547, after 46 s |
| [two jobs of a parallel make](examples/parallel-install/run) | [`install -D`](https://bugs.launchpad.net/ubuntu/+source/rust-coreutils/+bug/2151166) of Ubuntu 26.04, "cannot create directory" | 111, after 18 s |

The first three we knew, and wrote tests in which they could happen. The other two we did not. They came out of a few
lines of shell, and when we looked them up, others had met them this year: the second one
[broke builds of Ubuntu's own kernel](https://patchwork.ozlabs.org/project/ubuntu-kernel/cover/178844239093.1086267.6421525167689570347@ecanepa-zbook.public/).
Ubuntu 26.04 still has both as of December 2026.

The pool in a loop, 30 minutes on each of 8 machines: 5,602,748 runs, and not one hangs. With badluck it is 3 in 16,894
futures, and with glibc 2.41 none in 19,333. The last two are not rare: in a loop, one run in 405 and one in 535 fails.
Nor is the one in Postgres, once you know that the table has to be empty: [a loop](bench/postgres_loop.py) that starts
from there again and again hits it once in @@PGLOOP@@ rounds. What a loop does not give you is the same failure again, and
the reason.

SQLite's bug can be made less rare as well. Give the loop a shop in which much more happens at a time, and it hits it
about once in 35,000 runs. Then you have a broken database, nothing that tells you what happened, and the next run is
fine again. SQLite's developers [write](https://sqlite.org/wal.html#walresetbug) that they were "unable to reproduce the
bug organically in the lab", and changed SQLite to provoke it. In August 2026 Phil Eaton
[did it without a change](https://theconsensus.dev/p/2026/08/23/another-look-at-sqlite-wal-reset.html), with a program
that widens the gap that he knew was there. Antithesis
[found it from an ordinary test](https://antithesis.com/blog/2026/wal-reset-bug), in 15 minutes. They run it in a
hypervisor of their own that is the same every time. badluck wants to be that for any virtax.

## It tells you why

```sh
.venv/bin/badluck explain examples/sqlite-wal-reset "seed=1004 rand=1004 pauses=111.3:4b1b5c~110f*8+2631"
```

```text
22.039 ms  sqlite3 (task 111) loses the processor for 2.631 ms, in
    walCheckpoint  sqlite3.c:68972
    sqlite3WalCheckpoint  sqlite3.c:71127
    ...
24.131 ms  sqlite3 (task 110): write, fcntl x 8, pwrite64 x 11, fsync x 2, clock_nanosleep
24.670 ms  sqlite3 (task 111) goes on

When is it decided? From moments inside this future clones go on into others ...
24.621 ms  sqlite3 (task 110) comes back from fcntl, in
    ...
    sqlite3WalEndReadTransaction  sqlite3.c:70248
    ...
    sqlite3BtreeCommitPhaseTwo  sqlite3.c:76834
    ...
From here on 40 of 40 other futures fail. One step earlier it is 20 of 40.
```

Line 68972 is `if( pInfo->nBackfill<pWal->hdr.mxFrame )`. The program that copies knows how long the log was, and is
about to look how much of it has been copied. Here it loses the processor. The other one finds that all has been copied,
starts the log again from the beginning, and commits a sale. Then the first one goes on with the old length, and notes
that the log is copied up to there. The sale in the new log is not, and nobody will look at it again.

Postgres has a process for every client, and all of them share memory. That makes no difference. Two clerks write
invoices. Each looks for the highest number and takes the next one, in a `SERIALIZABLE` transaction. Postgres promises
that it comes out as if one had waited for the other, or that one of them gets an error. In future 409 neither happens,
and two invoices have the number 1:

```sh
examples/postgres-serializable/get
.venv/bin/badluck explain examples/postgres-serializable "seed=409 rand=409 pauses=141.5:555555a557e9~aa8f*1+66"
```

```text
0.150 ms  postgres (task 141) loses the processor for 0.066 ms, in
    dlist_push_tail  ilist.h:371
    CreatePredicateLock  predicate.c:2499
    ...
    PredicateLockRelation  predicate.c:2586
    _bt_endpoint  nbtsearch.c:2720
    ...
0.179 ms  postgres (task 139): recvfrom, gettimeofday x 2, lseek x 2, brk, futex
...
0.216 ms  postgres (task 141) goes on
```

It has just looked into the index and found it empty. At
[line 2720](https://github.com/postgres/postgres/blob/REL_18_4/src/backend/access/nbtree/nbtsearch.c#L2712-L2720) it
notes that this transaction has read all of it, so that nobody can write there unseen. While it does so it loses the
processor, for 66 microseconds. The other clerk finds no note yet, and writes. This was so
[since 2011](https://github.com/postgres/postgres/blob/REL9_1_0/src/backend/access/nbtree/nbtsearch.c#L1439-L1447).
[The fix](https://github.com/postgres/postgres/commit/d560e730e) came with Postgres 18.6, right behind that line: when
the note is made, look into the index again.

In the pool it is one pause of 61 microseconds at line 539 of `pthread_cond_wait.c`, where a worker has taken a signal
and looks whether it was meant for another one. This was reported in April 2020 and
[fixed](https://github.com/bminor/glibc/commit/1db84775f831a1494993ce9c118deaf9537cc50a) in glibc 2.41, in January 2025.

## Your own test

A case is a directory with a program `run`. It sets things up, calls `point`, does what you want to test, and ends with
0 if all is well. This is [`examples/mkdir-lock`](examples/mkdir-lock):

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

In a workflow of your own repository no server is needed. The job's machine gets a virtax for itself. For the lock above
that takes [a little over three minutes](https://github.com/skillmerc/badluck/actions/runs/52751923684/job/163270770270), from an empty machine to the reason:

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

**A machine that nothing gets into.** badluck brings its own guest kernel: Linux 6.18 with 2,400 lines of ours in
[`kernel/badluck`](kernel/badluck) and [270 lines](kernel/hooks.patch) that call them. virtax boots it as a plain `efi`
machine. Before the first program starts, it stops to listen: no interrupt from outside gets in any more. From then on
its clock moves only when a program enters or leaves the kernel. The disk is ready when the seed says so, random numbers
follow from the seed, and which task runs is up to us. Nothing in virtax or in KVM is changed, and nothing in your
program.

**One point, many futures.** At a moment that the test chooses, virtax takes a point. Every future is a clone of it on
copies of its disks: ready in 42 ms where a boot takes 1,755, and thrown away after its run. A clone reads one line from
its serial port, such as `seed=7 rand=7 pauses=110.3:40b560~1f3d*2+81`. That is: which order, which random numbers, and
"hold task 110, in its third program, for 81 microseconds when it comes to this address for the second time". `1f3d` is
a sum of the code that is there.

**What it asks of virtax.** A disk from the image. A small `oci` machine that has it mounted, and into which `exec` sends
the kernel and the case, to fill two more disks. One `efi` machine that boots from copies of these. A point of it, and
for each future copies of the point's disks and a machine from the point, with its console as the only wire. For
`explain`, points of clones in the middle of their run. No network anywhere, and tags on all of it, so that nothing is
left behind. All of this is in [`lab.py`](badluck/lab.py).

**Where to pause.** A test runs through millions of instructions. But tasks only affect each other in system calls and
in memory that both can reach. So the first 8 clones find out where that is. The kernel closes such memory to programs,
sees every access, and keeps the few hundred addresses where two tasks touch the same word and one of them writes. All
pauses go there, and most bugs need only one or two. In one future of four the tasks also take turns, as they do on many
processors: when one leaves the kernel, another may go on.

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
| The processor has breakpoints, just right for the pauses. In a nested machine a write to a debug register gets lost, about once in 40,000 times. | A trap in the code, one byte, that is there only while the task it is for is in user space. Others share that code and never see it. |
| The processor can stop after a single instruction. In a nested machine that means a trip to the hypervisor each time. | We decode the instruction and put the trap where it leads. |
| When virtax wakes a machine, it rings for every device. That waits behind the interrupt mask, and on AMD each move of the mask is then a trip to the hypervisor, two for each system call. | It is let in once and ignored. 400,000 system calls went from 6.3 s to 0.1 s. |
| A file system that was made outside is a little different each time. | The machine makes it after it was sealed, from an archive. |
| Linux does work of its own, and how far it is with that when the machine is sealed depends on the boot. In one boot of four it started a thread more, and every program after that had another number. In one of ten it drew a random number later, and every program had another one. | Its threads get their process numbers and their random numbers elsewhere, each pool of them begins with two, and `/proc` does not show them. |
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
  and live two futures on each of six machines. A job then compares the traces. CI does not choose the processors. In
  [this run](https://github.com/skillmerc/badluck/actions/runs/52751923684) it had three EPYC 7763, two EPYC 9V74 and a
  Xeon 6975P-C. Postgres does its `initdb`, a start and a first filling before the point. Then `pgbench` moves money
  with four clients, and programs enter or leave the kernel 25,851 times, each time at the same nanosecond on all six.
- A clone is killed in the middle of a run, a disk is full, a test never ends or never calls `point`, and `badluck`
  itself is killed. Each is a test.

## Numbers

From [this run](https://github.com/skillmerc/badluck/actions/runs/52741340105) on GitHub's own machines, where virtax
runs nested in a virtual machine with 4 processors. Here it was an AMD EPYC 9V45. Median, and in brackets the 99th
percentile of 200 clones and of 10 or 20 boots.

| | the shop with SQLite | Postgres 18 with `pgbench` |
|---|--:|--:|
| a new machine boots to its point | 1,755 ms (1,867) | 8,376 ms (8,988) |
| a clone of it stands there | 42 ms (54) | 93 ms (174) |
| it lives its future | 58 ms (78) | 377 ms (458) |
| it is removed | 79 ms (137) | 105 ms (165) |
| futures a second, five at a time | 12.0 | 4.2 |

The same run has the hunts and most of the loops above. The other loops are in
[the](https://github.com/skillmerc/badluck/actions/runs/52689635630)
[two](https://github.com/skillmerc/badluck/actions/runs/52727244040) before it. The one failure of 2,587,720 was on the
first day, and it is as gone as this kind of failure is.

## What it cannot do

- There is one virtual processor. A failure that needs two to be in the middle of something at the same time is only
  found if one of them can be paused there instead. What a processor does with its store buffer is not modelled.
- A hunt that finds nothing proves nothing. SQLite 3.51.3, Postgres 18.6 and the pool with glibc 2.41 are fine in
  thousands of futures. That is all it says.
- It needs thousands of futures, so a test should be over in less than a second.
- It runs on x86-64 with AVX2, on AMD and Intel. There is no arm64 yet. All of the numbers here are from GitHub's
  machines, where virtax is nested. We had no bare metal to try it on.
- A new boot can leave a few pages more or less of memory free. A program that decides by that number can part there.
- A program that uses `RDRAND` without asking `CPUID` whether it is there gets real chance.
- A machine has no network but `localhost`. What the test needs has to be inside.
- A program that computes for 25 seconds without a system call is reported as "busy for ever".
- A line belongs to its files. It names places by address, so another build of your program needs another hunt.

## What we met in virtax

It did its work: more than 90,000 clones in the run above, on nine machines, and it lost 8 of them. Four things for its
developers, all with 0.1.27:

1. The worker gets slower with every machine that it has had. A hunt on an Intel Xeon 8573C went from 13 futures a second
   to 8 within 30 minutes and 16,834 clones. After five hours, `systemctl restart virtax-worker` brought it from 5.5 back
   to 8.7, and a clone was there after 114 ms instead of 300. `perf` finds 18 percent of the worker's time in a `memcmp`
   below `link::Order::same`: the list of orders that the storage server has not answered is gone through for each new
   one, and it seems to grow. Another 16 percent is the `fork` for each vmm, which copies and drops the page tables of a
   worker that is 690 MB large by then.
2. About once in 10,000 clones the worker says `the vmm at ... is not reached: ECONNREFUSED`. It takes another one, but
   the first stays: `pgrep -af virtax-vmm` finds it hours later. Sometimes the machine is lost as well, and the client
   reads `the machine's worker, or init in the machine, does not answer`. `badluck hunt` counts these.
3. A disk that goes while its frozen layer is still copied to storage leaves three lines in the log, `a sync of this
   frozen layer's copy failed ... No such file or directory`, as errors and warnings. No harm is done, but after a hunt
   there is little else in the log.
4. `disk.from_image(..., wait=True)` never comes back when a registry answers 429, and says nothing. The disk knows very
   well: its `waiting` reads `unexpected status code 429 Too Many Requests: TOOMANYREQUESTS; asked 2 times since 12:45
   UTC, again in 2s`. GitHub's machines share their addresses, so `public.ecr.aws` answers them like this a lot. Now
   badluck looks at `waiting` itself, and asks another registry after ten seconds.

## What is new, and what is not

All of this repository was made during the hackathon: the guest kernel, the search, the command, the tests. It stands on
Linux, BusyBox and virtax's Python SDK.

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

The tool is under the [AGPL-3.0](LICENSE), the kernel part under the [GPL-2.0](kernel/COPYING). Copyright 2026 SKILLMERC
(Pty) Ltd. Made by SKILLMERC.
