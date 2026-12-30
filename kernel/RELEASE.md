What `badluck` and its examples fetch. GitHub's machines made it from this tag, with the workflow `release`.

- `badluck-boot.raw`: the boot disk of every badluck machine. It holds Linux 6.18.71 with
  [`kernel/`](https://github.com/skillmerc/badluck/tree/main/kernel) in it, our first program
  [`guest/init.c`](https://github.com/skillmerc/badluck/blob/main/guest/init.c), and BusyBox as Ubuntu 26.04 has it.
- `sqlite3-3.51.2` and `sqlite3-3.51.3`: SQLite's own source, built by
  [`examples/sqlite-wal-reset/build`](https://github.com/skillmerc/badluck/blob/main/examples/sqlite-wal-reset/build).
- `pool-2.40` and `pool-2.41`: [`pool.c`](https://github.com/skillmerc/badluck/blob/main/examples/glibc-lost-wakeup/pool.c)
  with glibc's own source, built by
  [`examples/glibc-lost-wakeup/build`](https://github.com/skillmerc/badluck/blob/main/examples/glibc-lost-wakeup/build).
- `postgres-18.4.tar.gz` and `postgres-18.6.tar.gz`: Postgres' own source, built by
  [`examples/postgres-serializable/build`](https://github.com/skillmerc/badluck/blob/main/examples/postgres-serializable/build).
- The sources of Linux and BusyBox, which are under the GPL, version 2, and of glibc, which is under the LGPL, version 2.1.
