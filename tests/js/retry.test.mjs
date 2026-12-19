import test from 'node:test';
import assert from 'node:assert/strict';
import { computeBackoffMs, ResumeRetryBudget } from '../../web/js/app/retry.js';

test('computeBackoffMs grows exponentially and respects maxMs cap', () => {
  const d0 = computeBackoffMs(0, { baseMs: 500, maxMs: 4000, jitterRatio: 0 });
  const d1 = computeBackoffMs(1, { baseMs: 500, maxMs: 4000, jitterRatio: 0 });
  const d2 = computeBackoffMs(2, { baseMs: 500, maxMs: 4000, jitterRatio: 0 });
  const d5 = computeBackoffMs(5, { baseMs: 500, maxMs: 4000, jitterRatio: 0 });

  assert.equal(d0, 500);
  assert.equal(d1, 1000);
  assert.equal(d2, 2000);
  assert.equal(d5, 4000);
});

test('computeBackoffMs applies bounded jitter around base delay', () => {
  const low = computeBackoffMs(0, { baseMs: 1000, jitterRatio: 0.2, rng: () => 0 });
  const high = computeBackoffMs(0, { baseMs: 1000, jitterRatio: 0.2, rng: () => 1 });
  assert.equal(low, 800);
  assert.equal(high, 1200);
});

test('ResumeRetryBudget stops cleanly after maxRetries and resets on success', () => {
  const budget = new ResumeRetryBudget({ maxRetries: 2 });
  assert.equal(budget.exhausted, false);
  assert.equal(budget.nextDelayMs({ baseMs: 100, jitterRatio: 0 }), 100);
  assert.equal(budget.nextDelayMs({ baseMs: 100, jitterRatio: 0 }), 200);
  assert.equal(budget.exhausted, true);
  assert.equal(budget.nextDelayMs(), null);

  budget.reset();
  assert.equal(budget.attempts, 0);
  assert.equal(budget.exhausted, false);
});
