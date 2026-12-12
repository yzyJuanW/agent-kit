const { basename } = require('node:path');

// Keep only the latest identity per open terminal. A disconnect immediately
// hides the row, but a replay after /reload can reuse its alias and read mark.
class Sessions {
  #items = new Map();

  list() { return [...this.#items.values()].filter(item => item.connected); }

  update(terminal, snapshot) {
    let item = this.#items.get(terminal);
    if (!item || item.pid !== snapshot.pid || item.id !== snapshot.id) {
      item = { terminal, label: `${basename(snapshot.cwd) || '/'} · ${snapshot.id.slice(-6)}` };
      this.#items.set(terminal, item);
    }
    Object.assign(item, snapshot, { connected: true });
    if (item.phase === 'ended' && item.since === item.readTurn) {
      item.phase = 'idle';
      item.since = item.readAt;
    }
  }

  rename(terminal, label) {
    const item = this.#items.get(terminal);
    if (item) item.label = label;
  }

  disconnect(terminal) {
    const item = this.#items.get(terminal);
    if (item) item.connected = false;
  }

  remove(terminal) {
    this.#items.delete(terminal);
  }

  read(terminal, now = Date.now()) {
    const item = this.#items.get(terminal);
    if (!item?.connected || item.phase !== 'ended') return;
    item.readTurn = item.since;
    item.readAt = now;
    item.phase = 'idle';
    item.since = now;
  }
}

module.exports = { Sessions };
