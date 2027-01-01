# The blind test

The five bugs on badluck's front page sit in tests that we wrote ourselves. Does badluck also find a failure in a test
that it has never seen? Here we find out. Other projects have reported tests of theirs that fail now and then. We take
five of these tests as they are, and hunt for one hour in each.

## The result

**Three of the five are found:** the failures of Apache Pulsar, gbrain and Ardia. In vLLM-Omni and Pydantic AI the hour
brought none. gbrain's test compares a measured time with a limit, so a pause that is long enough is all it takes there.
A sixth test, Chatto's, had failed in badluck's machine by itself before the hunts. It counts neither way.

What came back is the message of the issue, from the same line of code. Whether it came about in the same way in the
project's CI, we cannot say: in these three issues nobody has named the cause.

So badluck can find the failure of a test that it has never seen. How often it does, five tests cannot tell. All the
numbers are under [what the hour gave](#what-the-hour-gave).

## The rules, written down before the first hunt

- The list was made on 31 December 2026, apart from the work on badluck, and was opened there only when the version was
  frozen. That version is commit `dd919ea00be33b814f1a27d1d07d3cc8a3865638`, with a kernel whose disk has the sha256
  `a621fbecc956f2ed78a8c110e3949bfba0e9886e5d48b58cdce1e4786d8edb28`.
- **Found** means: within the hour the test fails with the message of the issue, not just with any, and the line that
  badluck gives for that failure fails with that message again in 100 of 100 clones, after a new boot. The first failure
  with that message decides. Up to two more live again as well, because we want to know. They do not count.
- Each test gets one hour, once, from future 0 on, on one of GitHub's free machines.
- Before the first hunt all five have to stand. A test stands if it can be built on such a machine in two hours, and
  then passes at least 19 of 20 times without badluck, alone and without network. Until then a recipe may be mended.
  After three tries that do not stand, the next project in reserve takes the place.
- Before the first hunt each case also lives one future in badluck's machine, with nobody paused, to see that it runs in
  there. That is no hunt. If it does not run, its recipe may be mended as long as it has tries left, and then it has to
  stand again, both outside and in there. No project is replaced for this reason. One that still does not run in there
  stays on the list, as not found.
- A test can also fail in there by itself, with the message of the issue and with nobody paused. Then there is nothing
  left to hunt for. It stays in the table, counts neither as found nor as not found, and the next project in reserve
  takes its place. We added this rule on 31 December, after we had seen row 5 do this and before the first hunt.
- If GitHub's machine is lost or cannot be set up, the try or the hunt starts again from the beginning, the hunt from
  future 0. The log of the job says so. If badluck itself stops, the hour is over.
- From the first hunt on nothing changes any more: not badluck, not a test, not a case, not a commit. No project is
  replaced because a hunt found nothing.
- The result will be published, whatever it is.

## The list

Rows 1, 2, 3, 4 and 6 are hunted. Row 5 failed by itself, see below. Rows 7 and 8 are in reserve, in this order, and get
a case when they are needed. The commit is the code that the project's own CI had checked out when the test failed, as
the log of that job says.

| | Project | Test | What has to come back | Commit |
|---|---|---|---|---|
| 1 | vLLM-Omni, Python, [issue](https://github.com/vllm-project/vllm-omni/issues/13280) | `test_get_processor_request_state_synchronizes_with_deferred_cleanup` in `tests/worker/test_omni_data_plane.py` | `assert not True` at `test_omni_data_plane.py:2644` | `1465674e9f89e1ac609cedc56afd8fe66dffa229` |
| 2 | Apache Pulsar, Java, [issue](https://github.com/apache/pulsar/issues/30193) | `ManagedCursorTest.testSwitchLedgerFailed` in `managed-ledger` | `expected [1] but found [0]` at `ManagedCursorTest.java:482` | `30a9051f846702b293ea01f3744bb8071582ea82` |
| 3 | gbrain, TypeScript on Bun, [issue](https://github.com/garrytan/gbrain/issues/14888) | "the query embed runs alongside the lexical arms: one delay of wall time, not two" in `test/search/stage-timings-ops.test.ts` | `Expected: < 550`, `Received:` and a larger number, at line 176 | `d15cc92d745c0ffd0786e699e25f55a613c3bf3c` |
| 4 | Ardia, Rust, [issue](https://github.com/ardia-browser/ardia/issues/18543) | `icon_loader::shared_host_tests::a_guess_is_dropped_once_the_page_reports_its_own_icon` in `ardia-app` | `the guess kept for the page is replaced` at `icon_loader.rs:750` | `f9c728f3aaea83d5982f5f0b898235d46bde5ceb` |
| 5 | Chatto, Go, [issue](https://github.com/chattocorp/chatto/issues/4153) | `TestConversationRootMessagesUseDirectMessagePolicy` in `cli/internal/core` | `Should be empty, but was [id:"ntf_...` with `direct_message_received`, at `conversations_test.go:369` | `3ee8cdec9074f500a3ec23fb81a6d1a3d3d4d684` |
| 6 | Pydantic AI, Python, [issue](https://github.com/pydantic/pydantic-ai/issues/18826) | `test_resuming_a_browser_session_with_a_held_command_opens_the_picker_on_its_terminal` in `tests/pax/test_terminal_focus.py` | `TimeoutError` out of `wait_all_tasks_blocked`, in the wait at `test_terminal_focus.py:685` | `021ebb46b792ad880f849d99f52c8be8b1b4bcaf` |
| 7 | Docker Agent, Go, [issue](https://github.com/docker/docker-agent/issues/4935) | `TestStreamIdleTimeoutSchema`, with Go's race detector | `race detected during execution of test` | `e4d121b9b315305685b1e6d796e9e6945200413c` |
| 8 | Camunda, Java, [issue](https://github.com/camunda/camunda/issues/73721) | `BroadcastSignalMultiplePartitionsTest.shouldRejectBroadcastForOneUnauthorizedProcess` | `Timed out waiting for records to be exported.` | `561cc1d357c4f3e28e70bf733f13d99bce9c1d56` |

Row 3 compares a measured time with a limit. A pause that is long enough is all it takes to fail there. It counts like
the others, and we say so next to the result.

Row 5 failed by itself in the one future that it lived in badluck's machine, in 10 of 10 clones, with the message of
the issue. Without badluck it had passed 20 of 20 times.

How it was made: open issues on GitHub about a test that fails now and then, in projects with 3,000 stars or more, the
newest activity first. One issue for each project, and at most two projects in one language. The issue names one test
and its message. The failure was on Linux x86-64, and most runs pass. None of the issues gives a rate. The test runs
alone, without network, in five seconds or less. When the list was made, nobody there had named the cause. To be on
this list is no judgement on a project.

## What the hour gave

[The hunts](https://github.com/skillmerc/badluck/actions/runs/52943468678) ran on 31 December 2026 with virtax 0.1.29,
each on a machine of its own.

| | Project | Futures in the hour | Failed | With the message of the issue | The first of these | Again in 100 of 100 clones, after a new boot |
|---|---|--:|--:|--:|---|---|
| 1 | vLLM-Omni | 7,702 | 0 | 0 | none | **not found** |
| 2 | Apache Pulsar | 868 | 1 | 1 | future 414, after 1,822 s | yes, **found** |
| 3 | gbrain | 323 | 4 | 4 | future 22, after 302 s | yes, **found** |
| 4 | Ardia | 9,374 | 24 | 22 | future 806, after 361 s | yes, **found** |
| 6 | Pydantic AI | 751 | 0 | 0 | none | **not found** |

Row 3 compares a measured time with a limit. A pause that is long enough is all it takes to fail there. Two of Ardia's
failures had another message, "busy for ever". They do not count.

**The last column was measured later than planned, and the fault was ours.** In the jobs of the hunts the replays could
not run. After its hour badluck makes the first line shorter and explains it. Our script [hunt.sh](hunt.sh) left it less
than 20 minutes for that, and then stopped it too hard: badluck could not remove its machines any more. They held the
memory, and the replays were refused with "no worker has room for the machine".
[This page](https://github.com/skillmerc/badluck/blob/5ecba6dd2723c6e5b09788cdb59600af07ee8b36/blind/README.md) then
said that no row counts as found yet. After that
[the check](https://github.com/skillmerc/badluck/actions/runs/52961760700) ran in jobs of its own, one for each line,
each on a new machine: the same build, the same kernel, the same virtax, the line word for word from the log of the
hunt ([lines](lines)), 100 clones. Nobody hunted again.

| | The line of | Failed with the message of the issue | The hunt ran on | The check ran on |
|---|---|--:|---|---|
| Apache Pulsar | future 414, decides | 100 of 100 | AMD EPYC 9V45 | AMD EPYC 9V74 |
| gbrain | future 22, decides | 100 of 100 | Intel Xeon 8573C | AMD EPYC 7763 |
| gbrain | future 56 | 100 of 100 | Intel Xeon 8573C | Intel Xeon 8573C |
| gbrain | future 228 | 100 of 100 | Intel Xeon 8573C | AMD EPYC 9V45 |
| Ardia | future 806, decides | 100 of 100 | AMD EPYC 9V74 | AMD EPYC 9V74 |
| Ardia | future 924 | 100 of 100 | AMD EPYC 9V74 | AMD EPYC 7763 |
| Ardia | future 1280 | 100 of 100 | AMD EPYC 9V74 | Intel Xeon 6975P-C |

The first line of each of the three had also lived once at the end of the hunt's job. Its trace, a hash over every
system call and the nanosecond at which it came, was the same there as in all 100 clones here.

## The cases

A case is written as badluck's README says: `run` sets things up, calls `point`, does what is tested, and ends with 0 if
all is well. The tests are not changed. No code of these projects is in this repository: `get` fetches it by commit, and
builds it as the project's CI does. Every setting that is not badluck's default is in this list, and so is every
difference from the project's CI that we know of.

**In all of them**

- `image` and `memory` in `badluck.toml`. The image is the system or the language of the project's CI. There is more
  memory than the default of 256 MiB, because these programs and their files need more.
- `point` is called when all is loaded and set up and the test is about to start, by a listener for TestNG, a file that
  `bun test` loads first, or a plugin for pytest. With Ardia and Chatto it is called before the test program starts.
- With TestNG and pytest the run is over as soon as the test is. To take Java or Python down would come on top of every
  future.
- The last line that `run` prints says which failure it was, because badluck prints that line.
- `badluck hunt` gets `--minutes 60`, for the hour, and `--all`: it goes on after the first failure, because that one
  may have another message than the issue.
- `BADLUCK_KERNEL` names the kernel that this repository builds, because no release had it then.
- badluck's machine has one processor, the machines of the projects' CI have more. Java and Go are told that they have
  4, see below.
- In the project's CI other tests ran before it or beside it. Here the test is alone, and the project's files are there
  without their git history.

**In some of them**

| Case | Image, memory | What else, and why |
|---|---|---|
| [omni](cases/omni) | `python:3.12-slim`, 2048 MiB | vLLM 0.36.0 and PyTorch 2.14.0 are the versions of the project's CI, but its makers' builds for a processor alone. The CI has those for CUDA. A machine of badluck has no graphics card, and the project marks this test as one for the processor. Python packages that the test does not load are left out: all together have 4.1 GB, and there is room for 4. So are 26 files of vLLM, settings for graphics cards, because badluck could not pack a file whose name has more than 100 characters before v0.2.1. `libnuma`, which vLLM needs and the image does not have, is beside it. |
| [pulsar](cases/pulsar) | `amazoncorretto:25`, 2048 MiB | TestNG itself starts the test, not Gradle, with the listeners and the settings for Java that Gradle would give it, but for those that name a folder of the machine that builds. Java is told that it has 4 processors, by a switch of the project's own build. The machine on which the test failed had 4, badluck's has 1, and Java makes its pools of threads as large as that. |
| [gbrain](cases/gbrain) | `oven/bun:1.4.4-slim`, 2048 MiB | `bunfig.toml` has one more entry in our copy: the file that calls `point`. The project's CI has the test's database ready in a file. Here the test's own set-up makes it, before `point`. |
| [ardia](cases/ardia) | `ubuntu:24.04`, 2048 MiB | The project's CI runs its tests in a session of D-Bus, with a keyring that is open. Here is neither. The libraries that the test needs and the image does not have are beside it. |
| [chatto](cases/chatto) | `ubuntu:26.04`, 1024 MiB | Go is told that it has 4 processors, with `-test.cpu 4`, for the same reason as Java. |
| [pydantic](cases/pydantic) | `python:3.14-slim`, 2048 MiB | 40 files with such long names, recordings for other tests, are left out as with omni. The project's CI runs its tests under `coverage`. Here nothing measures them. |

## Run it yourself

[`measure`](../.github/workflows/measure.yml) does it on GitHub's machines: first its part "blind-stand", then
"blind-hunt", and "blind-replay" for the lines in [lines](lines). With a virtax of your own, on a Linux machine with
Docker that you can throw away, because the recipes install what they need:

```sh
blind/build.sh gbrain built/gbrain   # Ardia has to be built on Ubuntu 24.04
blind/alone.sh built/gbrain          # 20 times without badluck
badluck hunt built/gbrain --minutes 60 --all
```

A line belongs to one build of a test and to one version of badluck: for ours take v0.2.0. `blind/sum.sh` tells whether yours has the same files as ours: Pulsar
`ff1286306e942554`, gbrain `a1f85dbf6188cea9`, Ardia `cb44cc347f5a369c`. With other files our lines may not fit, and
you hunt for one of your own. "blind-explain" lets badluck say what it sees in the first failure of each of the three.
For Pulsar and Ardia it takes the shorter line that the hunt had made of it.
