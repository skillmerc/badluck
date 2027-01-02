# Falsim in the same tests

[Falsim](https://github.com/semistrict/falsim) is free, under the MIT licence, and does what badluck does: it runs a
program in a machine whose every run can be had again, runs it under other schedules of its threads, and names the step
that decides a failure. It does much more than that, see its README. So which of the two finds the failure of a flaky
test? Here both get the same tests, the same kind of machine, and one hour for each test.

badluck's hours are over. For the tests of other projects they are in [the blind test](../blind/README.md), for our own
example in [this run](https://github.com/skillmerc/badluck/actions/runs/52896004989). **Falsim's hours began on
2 January 2027**, in [this run](https://github.com/skillmerc/badluck/actions/runs/53271139109). This page and the
scripts beside it were public before the first of them, and the result will stand here, whatever it is. Since then one
part has been added: both tools get [a later hour](#a-later-hour-for-apache-pulsar) in one of the tests.

badluck is ours, so read this with care. We use Falsim the way its documentation says. If you know a better one, please
[open an issue](https://github.com/skillmerc/badluck/issues), and this page will say so.

## The rules, written down before the first hour

- Falsim is [v0.4.0](https://github.com/semistrict/falsim/releases/tag/v0.4.0) of 31 December 2026, the file
  `falsim-x86_64-linux.tar.gz` of its release with the sha256
  `c3d5860abdd9ec1f35651b8880ee1ef88f0967eac31bd54d0adefad180a1c58c`. [get.sh](get.sh) installs it.
- The tests are the ones that badluck hunted in, built by [the same recipes](../blind/cases), and SQLite 3.51.2 from
  [our examples](../examples/sqlite-wal-reset), which has a known bug. Each job prints a sum over all files of the built
  test. The jobs of the blind test printed it too, so anybody can see whether the files are the same.
- Each test of another project runs in the image in which it had passed without badluck, made as in
  [alone.sh](../blind/alone.sh). SQLite's runs in busybox, the image that badluck takes when a case names none. In all
  of them `point` does nothing. With it a case tells badluck that all is set up and the test is about to start.
- Each test gets one hour, once, on one of GitHub's free machines with 4 processors. `falsim check` then runs 4 machines
  at once, one for each processor, which is its default.
- The hour has two parts, both from Falsim's documentation. First what [its tutorial][tutorial] does: 64 schedules from
  the start of the program. Then, for the rest of the hour, as many schedules as there is time for
  [from a step][from a step] on. That is the step at which the case calls `point`, and badluck's futures start there
  too. For gbrain the two commands are

  ```sh
  falsim check --image falsim-gbrain --mem 2048 --all --no-narrow -- ./run
  falsim check --run RUN --schedule-from STEP --schedules 1000000 --all --no-narrow
  ```

  RUN is the test once with nothing disturbed, just before the hour begins, and STEP is where it calls `point`. That run
  and the making of the image do not count.

- Everything else is as Falsim has it if you say nothing, but for three settings. `--all` goes on after the first
  failure, because that one may have another message than the issue. `--no-narrow` leaves out the search for the
  deciding step, which would come off the hour. badluck's hour is without that search as well. `--mem` gives a test as
  much memory as it has with badluck, where that is more than Falsim's 1,024 MiB.
- Falsim has [two clocks](https://github.com/semistrict/falsim/blob/v0.4.0/docs/pmu.md) and tests itself which one a
  machine allows. On AMD we do before that what its documentation asks for. Each job prints which clock it was. On exit
  time, the one it takes where the processor shows no exact counter, computing takes no time.
- **Found** means what it means in the blind test: within the hour the test fails with the message of the issue, and
  this failure comes back 100 of 100 times. With Falsim that is `falsim replay`, each time with a machine that boots
  anew. It compares every event and every switch between threads with the recording. That asks more than the blind test
  asked of badluck, where each clone only had to fail with the message again. The first failure with the message
  decides, and its 100 replays take as long as they take. Up to two more are replayed after it if there is time: 15
  minutes later no replay starts any more, and then we say how many there were.
- Our own example has no issue. Every run of it that ends with exit status 1 counts, which is how its last check says
  that the books are wrong.
- Chatto's test had failed in badluck's machine by itself, so badluck had no hour in it. Falsim gets none either, only
  the first part, so that we can say whether it fails in there by itself too.
- Before the first hour each test lives once in Falsim's machine with nothing disturbed, and in 8 schedules. That is no
  hunt. If a test does not run in there, our scripts may be mended until the first hour starts. One that still does not
  run stays in the table as that. One that fails with nothing disturbed counts neither way, as in the blind test.
- If an hour finds nothing with the message of the issue, ten more minutes follow with `--stall-max 500ms`. They do not
  count, and what they give is said beside the table. The reason is below.
- If GitHub's machine is lost or cannot be set up, that hour starts again from the beginning. If its disk is full before
  the hour is over, a second try would fill it too, so the hour ends there and the table says when. If Falsim itself
  stops in the first part, the second still begins. If it stops in the second, the hour is over.
- From the first hour on nothing changes any more: not Falsim, not a test, not a script.

## Where the two are not alike

- **Where they can hold a task.** badluck at the addresses where tasks make system calls or touch memory that others can
  reach. Falsim where the program makes a system call, and nowhere else, as [its documentation][points] says. For a race
  with no system call inside, it has a line of its SDK to put into the program, and then it can switch there too. We
  change no test, so we do not use it. On a processor with an exact counter, [`--preempt`][preempt] can also interrupt a
  program that computes. It is off if you say nothing, and we leave it.
- **How long they hold a task.** badluck up to a third of a test's own run time for one pause, by itself. Falsim's
  pauses are 1.28 ms at most, and [`--stall-max`][longer] makes them longer. Its documentation says when one needs that,
  and also that a search then finds less of what needs only a short pause. gbrain's test compares a measured time with a
  limit that is about 250 ms away, so with Falsim's default it can hardly fail. That is what the ten more minutes are
  for: with 500 ms one pause can be long enough.
- **Random numbers.** badluck gives every future its own, so what a program draws from the kernel, the order of a hash
  map for example, changes from try to try. Falsim's schedules keep those of the first run. [`--seeds`][seeds] would try
  others, but it is 1 if you say nothing, and we leave it.
- **How many processors a program sees.** One, in both. Falsim can say another number with `--cores`, badluck cannot, so
  we leave it. Java and Go are told 4 by the cases themselves, for both tools.
- **How badluck's numbers were made.** On 31 December 2026, by commit `dd919ea`. Its hunt in SQLite's example had two
  machines for half an hour each, not one for an hour.

## A later hour, for Apache Pulsar

Written down on 2 January 2027, after the first hours had begun and before this one. It changes nothing in them.

Pulsar's test had not ended in Falsim's machine when we stopped it. Without a tool it took 1.4 to 2.5 seconds, 20 times
[before the blind test](https://github.com/skillmerc/badluck/actions/runs/52935450299). In Falsim's machine, with
nothing disturbed, it was still running after 15 minutes, so we stopped
[the look](https://github.com/skillmerc/badluck/actions/runs/53269002005). By the rules above that means no hour.

But our case has a part in it. It tells Java that there are 4 processors, and with 4 processors and 2 GB Java takes G1 as
its garbage collector. We tried what that does, for two minutes at most, in jobs that are not public:

| What Java is told | The collector it takes | In Falsim's machine |
|---|---|---|
| 4 processors, by our case | G1 | still running after two minutes |
| 4 processors, by Falsim's `--cores 4` and not by our case | G1 | still running after two minutes |
| 1 processor | the serial one | passed |
| 4 processors, and to take the serial collector | the serial one | passed |

What holds it up with G1 we do not know. When the two minutes were over, the same thread of G1 was trying to get a lock
in both runs. Falsim said that the machine was still making exits, and [its documentation][hung] calls such a run slow,
not stuck. So the test may end there after a longer time. We did not wait longer than 15 minutes. A thread that waits
without yielding [keeps the one processor][limits]. That could have a part in it, but Falsim has another message for a
machine that is stuck in this way, and we did not get that one. `--preempt` is made for such a thread, but it needs an
exact counter of the processor, and the machines of GitHub on which we looked have none.

So both tools get one more hour in Pulsar's test, with one more setting for Java:

- It is `-XX:+UseSerialGC`, one more line in the `jvm.args` of the built case. [later.sh](later.sh) adds it and prints
  the difference. Java is still told 4 processors.
- badluck needs a new hour as well, because this is no longer the test of the blind test. It is the same badluck as
  there, with the same kernel and the same virtax. If it finds the failure, the 100 clones come in a job of their own,
  as there.
- Before its hour the test has to pass without a tool, at least 19 of 20 times, and then with each tool while nobody is
  paused. Where it does not, there is no hour.
- Everything else is as in the rules above and in those of [the blind test](../blind/README.md): one hour for each tool,
  once, and "found" means the same.
- We chose this collector because Falsim gets through the test with it. We have not hunted in this test yet, with either
  tool. In the tries above Falsim also ran 8 schedules of it, as in every look, and all passed. We do not know whether
  the failure of the issue can come at all without G1.
- The result will stand below in a row of its own, whatever it is. The row of Pulsar's test as it was will say that
  Falsim had no hour in it, and why.

## What the hours gave

Nothing yet. The first hours began on 2 January 2027 at 08:17 UTC. The later one waits until they are over.

## Run it yourself

[`measure`](../.github/workflows/measure.yml) does it on GitHub's machines, first its part "falsim-look", then
"falsim-hunt". The later hour is its part "pulsar-serial", for both tools. On a Linux machine with KVM and Docker that
you can throw away, because the recipes install what they need, and with `falsim` on the path:

```sh
blind/build.sh gbrain built/gbrain   # Ardia has to be built on Ubuntu 24.04
falsim/image.sh built/gbrain
python3 falsim/hour.py hunt built/gbrain
```

For the later hour `falsim/later.sh built/pulsar later/pulsar` comes after the build, and `later/pulsar` is the case.

[tutorial]: https://github.com/semistrict/falsim/blob/v0.4.0/docs/tutorial-container.md#find-a-failing-interleaving
[from a step]: https://github.com/semistrict/falsim/blob/v0.4.0/docs/tutorial-advanced.md#count-the-schedules-that-fail-from-a-step
[longer]: https://github.com/semistrict/falsim/blob/v0.4.0/docs/design.md#longer-stalls
[preempt]: https://github.com/semistrict/falsim/blob/v0.4.0/docs/pmu.md#preempting-a-computing-thread
[points]: https://github.com/semistrict/falsim/blob/v0.4.0/docs/tutorial-points.md
[hung]: https://github.com/semistrict/falsim/blob/v0.4.0/docs/tutorial-advanced.md#find-where-a-run-hung
[limits]: https://github.com/semistrict/falsim/blob/v0.4.0/docs/design.md#limits
[seeds]: https://github.com/semistrict/falsim/blob/v0.4.0/docs/tutorial-advanced.md#try-other-seeds-from-a-step
