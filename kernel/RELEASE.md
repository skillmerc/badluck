What `badluck` and the README's example fetch, made by the workflow `release` from this tag:

- `badluck-boot.raw`: the boot disk of every badluck machine. It holds Linux 6.18.71 with this repository's
  [`kernel/`](https://github.com/skillmerc/badluck/tree/main/kernel) in it, our first program
  [`guest/init.c`](https://github.com/skillmerc/badluck/tree/main/guest/init.c), and BusyBox as Ubuntu 26.04 has it.
- `sqlite3-3.51.2` and `sqlite3-3.51.3`: SQLite's own source, built by
  [`examples/sqlite-wal-reset/build`](https://github.com/skillmerc/badluck/tree/main/examples/sqlite-wal-reset/build).
- the sources of Linux and BusyBox, which are under the GPL, version 2.
