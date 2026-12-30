const { Worker, isMainThread, workerData, parentPort } = require('worker_threads');
const crypto = require('crypto');

if (isMainThread) {
  const cells = new Int32Array(new SharedArrayBuffer(4));
  let left = 4;
  for (let me = 0; me < 4; me++) {
    new Worker(__filename, { workerData: { cells, me } }).on('message', (said) => {
      console.log(said);
      if (--left === 0) console.log(cells[0], new Date().toISOString(), Math.random(), crypto.randomUUID());
    });
  }
} else {
  for (let i = 0; i < 100000; i++) Atomics.add(workerData.cells, 0, 1);
  parentPort.postMessage(`worker ${workerData.me} is done at ${process.hrtime.bigint()}`);
}
