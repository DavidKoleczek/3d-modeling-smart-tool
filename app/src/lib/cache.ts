/** Bounded FIFO promise cache that evicts rejected promises so failures can be retried. */
export class BoundedCache<Key, Value> {
  private readonly limit: number;
  private readonly entries = new Map<Key, Promise<Value>>();

  constructor(limit: number) {
    this.limit = limit;
  }

  get(key: Key, load: () => Promise<Value>): Promise<Value> {
    const existing = this.entries.get(key);
    if (existing) {
      return existing;
    }
    const pending = load().catch((cause: unknown) => {
      if (this.entries.get(key) === pending) {
        this.entries.delete(key);
      }
      throw cause;
    });
    if (this.entries.size >= this.limit) {
      const oldest = this.entries.keys().next().value;
      if (oldest !== undefined) {
        this.entries.delete(oldest);
      }
    }
    this.entries.set(key, pending);
    return pending;
  }

  peek(key: Key): Promise<Value> | undefined {
    return this.entries.get(key);
  }

  clear(): void {
    this.entries.clear();
  }
}
