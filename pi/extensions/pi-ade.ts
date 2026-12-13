// @version 0.2.0
import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { execFile } from 'node:child_process';
import { lstatSync, existsSync } from 'node:fs';
import { createConnection, type Socket } from 'node:net';
import { promisify } from 'node:util';

type Phase = 'idle' | 'working' | 'waiting' | 'ended';

// Shell wrappers can sit between Pi and the integrated terminal. Read IDs only,
// once per runtime, including Pi itself for a terminal launched directly as pi.
async function ancestors() {
  const { stdout } = await promisify(execFile)('/bin/ps', ['-axo', 'pid=,ppid='], { timeout: 3000 });
  const parents = new Map(stdout.trim().split('\n').map(line => {
    const [pid, parent] = line.trim().split(/\s+/).map(Number);
    return [pid, parent];
  }));
  const ids = [];
  let pid = process.pid;
  while (pid > 1 && parents.has(pid)) {
    ids.push(pid);
    const parent = parents.get(pid)!;
    parents.delete(pid);
    pid = parent;
  }
  return ids;
}

function reporter(pi: ExtensionAPI, cwd: string, id: string, idle: boolean) {
  // The active tool set reflects manual --tools +codemode as well as a
  // VS Code launch. Never inspect argv (which may contain a prompt).
  const mode = pi.getActiveTools().includes('codemode') ? 'picode' : 'pi';
  let phase: Phase = idle ? 'idle' : 'working';
  let since = Date.now();
  let waitingSince: number | undefined;
  let socket: Socket | undefined;
  let retry: NodeJS.Timeout | undefined;
  let stopped = false;
  let ids: number[] | undefined;
  let lastError = '';

  function diagnose(error: unknown) {
    const message = String(error);
    if (lastError !== message) console.error('[pi-ade]', message);
    lastError = message;
  }

  function publish() {
    if (!socket || socket.connecting || socket.destroyed) return;
    // Waiting overlays the run. Closing an unrelated dialog must restore the
    // original completion time, not create a new unread turn in the window.
    const state = waitingSince === undefined ? { phase, since } : { phase: 'waiting', since: waitingSince };
    const snapshot = { pid: process.pid, id, cwd, ...state, mode };
    const name = pi.getSessionName();
    // A bad or oversized optional name must not disconnect a valid session.
    const named = name?.trim() && !/[\x00-\x1f\x7f]/.test(name)
      ? JSON.stringify({ ...snapshot, name }) : undefined;
    const line = named && Buffer.byteLength(named) <= 8192 ? named : JSON.stringify(snapshot);
    socket.write(line + '\n');
  }

  function later() {
    if (!stopped) retry = setTimeout(connect, 1500).unref();
  }

  // Do not block Pi startup. The extension host can appear after the shell or
  // restart during a turn; each new connection starts with the latest snapshot.
  async function connect() {
    try {
      ids ??= await ancestors();
      if (stopped) return;
      const uid = process.getuid!();
      const dir = `/tmp/pi-ade-${uid}`;
      if (!existsSync(dir)) return later();
      const info = lstatSync(dir);
      if (!info.isDirectory() || info.uid !== uid || (info.mode & 0o777) !== 0o700) {
        throw new Error('unsafe directory: ' + dir);
      }
      const path = ids.map(id => `${dir}/${id}.sock`).find(p => existsSync(p));
      if (!path) return later();
      socket = createConnection(path, publish);
      socket.unref();
      socket.on('error', diagnose);
      socket.once('close', later);
    } catch (error) {
      diagnose(error);
      later();
    }
  }
  void connect();
  return {
    publish,
    run(next: Phase) {
      if (phase === next) return;
      phase = next;
      since = Date.now();
      if (waitingSince === undefined) publish();
    },
    prompt(open: boolean) {
      waitingSince = open ? Date.now() : undefined;
      publish();
    },
    stop() {
      stopped = true;
      clearTimeout(retry);
      socket?.destroy();
    },
  };
}

export default function piAde(pi: ExtensionAPI) {
  let client: ReturnType<typeof reporter> | undefined;
  pi.on('session_start', (_, ctx) => {
    if (ctx.mode !== 'tui' || process.env.TERM_PROGRAM !== 'vscode' || !process.getuid) return;
    client = reporter(pi, ctx.cwd, ctx.sessionManager.getSessionId(), ctx.isIdle());
  });
  pi.on('session_info_changed', () => client?.publish());
  pi.on('before_agent_start', () => client?.run('working'));
  pi.on('agent_start', () => client?.run('working'));
  pi.on('agent_settled', () => client?.run('ended'));
  pi.on('ui_prompt_start', () => client?.prompt(true));
  pi.on('ui_prompt_end', () => client?.prompt(false));
  pi.on('session_shutdown', () => {
    client?.stop();
    client = undefined;
  });
}
