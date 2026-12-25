import test from 'node:test';
import assert from 'node:assert/strict';
import {move, start} from '../src/rehearsal.js';

const run = (...events) => events.reduce(move, start());
test('STOP is terminal before or after delivery', () => {
  for (const path of [[], ['approve'], ['approve', 'deliver']]) {
    const stopped = run('halt', ...path, 'stop');
    assert.equal(stopped.optedOut, true);
    for (const event of ['approve', 'deliver', 'receipt', 'match', 'stop'])
      assert.equal(move(stopped, event), stopped);
  }
});
test('declined, failed and mismatched outcomes never settle', () => {
  for (const state of [run('halt','decline'), run('halt','approve','fail'),
    run('halt','approve','deliver','receipt','mismatch')]) {
    assert.equal(move(state, 'match').paidBy, null);
    assert.deepEqual(move(state, 'reset'), start());
  }
});
test('duplicates cannot double count or reopen an invoice', () => {
  const paid = run('halt','approve','approve','deliver','receipt','match');
  assert.equal(paid.messages, 1);
  assert.equal(paid.paidBy, 'reminder');
  for (const event of ['halt', 'match', 'bank']) assert.equal(move(paid, event), paid);
});
