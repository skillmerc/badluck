// SPDX-License-Identifier: AGPL-3.0-only
// The point comes when the file's own set-up is done and the test is about to start.
import { beforeEach } from 'bun:test';

beforeEach(() => {
  const done = Bun.spawnSync(['point'], { stdio: ['ignore', 'inherit', 'inherit'] });
  if (done.exitCode !== 0) throw new Error('no point');
});
