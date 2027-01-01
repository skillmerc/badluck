# Five known failures

Five open issues of other projects, each about a test that fails now and then. The test is the project's own and is not
changed. The line in [lines](lines) makes it fail every time, with the message of the issue.

| Case | Test | What comes back | How rare, in the issue |
|---|---|---|---|
| cpython | CPython, [issue](https://github.com/python/cpython/issues/143143), `test_tracemalloc_track_race` | `Fatal Python error: Segmentation fault` | "not able to reproduce this even after running it in a loop for 100k times" |
| rust | Rust, [issue](https://github.com/rust-lang/rust/issues/162316), the compiler with 4 threads on `self-in-const-generics.rs` | `caller raced calls to put()` at `vec_cache.rs:179` | "should reproduce within 100_000 launches" |
| openssl | OpenSSL, [issue](https://github.com/openssl/openssl/issues/33348), `test_dtls_listener_clear_replace_race` | `'create_ssl_connection(...) == true' failed` at `dtls_multithread_test.c:534` | "three times in October" |
| grpc | gRPC for Go, [issue](https://github.com/grpc/grpc-go/issues/6637), `ProducerMultipleListeners` | `timed out waiting for reports received. got 5 3 3; want 6 3 3` | "35/100k" |
| kubernetes | Kubernetes, [issue](https://github.com/kubernetes/kubernetes/issues/143412), `TestApfWatchHandlePanic` | `Wanted 0 requests executing, got 1` | "4 failures" from 14 to 25 October |

```sh
known/cpython/get   # on Linux, with Docker for OpenSSL. Kubernetes takes some minutes
badluck replay known/cpython "$(sed -n 's/^cpython: //p' known/lines)"
```

**This was no blind test.** We worked on badluck with these five before our eyes. With nothing changed, neither the case
nor badluck, it brought back none of them. Then we mended badluck, three times for the very test that it then found
(gRPC, Kubernetes and Rust), and for Rust we first pointed it at the place by hand. What it does with tests that it has
never seen is in [blind](../blind).

## The hunts of 1 January 2027

With the badluck of v0.2.0, one hour for each, on GitHub's machines with 4 processors. Only failures with the message of
the issue are counted.

| Case | Copies in the hour | Failed with it | The first | Run |
|---|--:|--:|---|---|
| cpython | 17,965 | 134 | number 105, after 168 s | [first](https://github.com/skillmerc/badluck/actions/runs/53049117290) |
| rust | 13,782 | 2 | number 3,786, after 1,013 s | [first](https://github.com/skillmerc/badluck/actions/runs/53049117290) |
| openssl | 14,343 | 4 | number 686, after 199 s | [first](https://github.com/skillmerc/badluck/actions/runs/53049117290) |
| grpc | 14,656 | 76 | number 1,000,039, after 232 s | [second](https://github.com/skillmerc/badluck/actions/runs/53066533568) |
| kubernetes | 759 | 2 | number 2,000,337, after 2,053 s | [third](https://github.com/skillmerc/badluck/actions/runs/53076302971) |

Each line then ran in 100 copies on another, newly started machine: 100 of 100 for all five
([four of them](https://github.com/skillmerc/badluck/actions/runs/53075361192),
[Kubernetes](https://github.com/skillmerc/badluck/actions/runs/53086752684)).

gRPC's hunt began at copy 1,000,000 and the one of Kubernetes at 2,000,000, the others at 0. Of gRPC's copies 135 more
failed in another way: 134 with "got 2 1 0; want 3 2 1", and one with a crash in Go.

Two recipes were wrong at first. In Ubuntu's image `/etc/hosts` is empty, so `localhost` had no name. gRPC's test failed
before its hour began. The program beside Kubernetes' test starts servers on `localhost`. No log shows it, but from its
source we take it that they could not start. The failure needs them, so its first two hours, 1,091 copies without a
failure, are not in the table. Now the recipe writes the name and checks that the program is still there before the
hunt.

Three of the cases are not what we first took:

- **CPython:** 3.14.11. On 3.15.3 the test did not fail in about 8,000 futures.
- **OpenSSL:** the commit on which the project's CI saw the failure on 14 October 2026. On a commit of 30 December the
  test did not fail in about 16,000 futures.
- **Kubernetes:** the test program of a second package runs beside the test, as in the project's CI. Alone the test did
  not fail in 128 futures.

A line belongs to one version of badluck and to the files of its case. After any change to a file in the folder of a
case it has to be hunted for again. To be on this list is no judgement on a project.
