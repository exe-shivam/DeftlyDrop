// Bounded exponential backoff with jitter for resilient transfer resumption & reconnects.

export function computeBackoffMs(attempt, { baseMs = 500, maxMs = 15_000, jitterRatio = 0.25, rng = Math.random } = {}) {
  const safeAttempt = Math.max(0, Math.floor(attempt));
  const raw = Math.min(maxMs, baseMs * 2 ** safeAttempt);
  const spread = raw * Math.max(0, Math.min(1, jitterRatio));
  const jitter = (rng() * 2 - 1) * spread;
  return Math.max(0, Math.round(raw + jitter));
}

export class ResumeRetryBudget {
  #maxRetries;
  #attempts = 0;

  constructor({ maxRetries = 5 } = {}) {
    this.#maxRetries = Math.max(0, Math.floor(maxRetries));
  }

  get attempts() { return this.#attempts; }
  get maxRetries() { return this.#maxRetries; }
  get exhausted() { return this.#attempts >= this.#maxRetries; }

  nextDelayMs(options = {}) {
    if (this.exhausted) return null;
    const delay = computeBackoffMs(this.#attempts, options);
    this.#attempts += 1;
    return delay;
  }

  reset() {
    this.#attempts = 0;
  }
}
