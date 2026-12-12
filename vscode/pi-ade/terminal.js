const fs = require('node:fs');
const net = require('node:net');

const { execFile } = require('node:child_process');
const { promisify } = require('node:util');

function parse(line) {
  if (Buffer.byteLength(line) > 8192) throw new Error('oversized Pi frame');
  let state;
  try { state = JSON.parse(line); }
  catch { throw new Error('invalid Pi JSON'); } // Never log the received payload.
  if (!state || Object.keys(state).length !== 5 ||
      typeof state.id !== 'string' || !/^[a-zA-Z0-9_-]{1,128}$/.test(state.id) ||
      !Number.isSafeInteger(state.pid) || state.pid <= 1 ||
      !Number.isSafeInteger(state.since) || state.since < 0 ||
      typeof state.cwd !== 'string' || !state.cwd.startsWith('/') || /[\x00-\x1f]/.test(state.cwd) ||
      !['idle', 'working', 'waiting', 'ended'].includes(state.phase)) {
    throw new Error('invalid Pi snapshot');
  }
  return state;
}

// Check the claimed process against this terminal before accepting any state.
// This guards routing mistakes, not hostile processes running as the same user.
async function belongsTo(pid, root) {
  if (pid === root) return true;
  const { stdout } = await promisify(execFile)('/bin/ps', ['-axo', 'pid=,ppid='], { timeout: 3000 });
  const parents = new Map();
  for (const line of stdout.trim().split('\n')) {
    const [child, parent] = line.trim().split(/\s+/).map(Number);
    parents.set(child, parent);
  }
  while (pid > 1 && parents.has(pid)) {
    const parent = parents.get(pid);
    if (parent === root) return true;
    parents.delete(pid);
    pid = parent;
  }
  return false;
}

// One endpoint per shell PID, not per workspace: two windows may share a cwd.
function listen(pid, update, diagnose) {
  const dir = `/tmp/pi-ade-${process.getuid()}`;
  const path = `${dir}/${pid}.sock`;
  const sockets = new Set();
  let disposed = false;
  let active;
  let sequence = 0;
  let newest = 0;
  const server = net.createServer(socket => {
    sockets.add(socket);
    const order = ++sequence;
    socket.on('close', () => {
      sockets.delete(socket);
      if (socket === active) {
        active = undefined;
        update(undefined);
      }
    });
    receive(socket, order).catch(error => {
      if (error.code !== 'ERR_STREAM_PREMATURE_CLOSE') diagnose(error);
      socket.destroy();
    });
  });
  async function receive(socket, order) {
    let pending = '';
    let clientPid;
    socket.setEncoding('utf8');
    for await (const chunk of socket) {
      const lines = (pending + chunk).split('\n');
      pending = lines.pop();
      if (Buffer.byteLength(pending) > 8192) throw new Error('oversized Pi frame');
      for (const line of lines) {
        const state = parse(line);
        if (!clientPid) {
          if (!await belongsTo(state.pid, pid)) throw new Error('Pi is outside this terminal');
          // A slower handshake from the previous runtime must not reclaim ownership.
          if (socket.destroyed || order < newest) return;
          newest = order;
          active?.destroy();
          active = socket;
          clientPid = state.pid;
        }
        if (state.pid !== clientPid) throw new Error('changed Pi process');
        update(state);
      }
    }
  }

  server.on('error', diagnose);
  try {
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    const info = fs.lstatSync(dir);
    if (!info.isDirectory() || info.uid !== process.getuid() || (info.mode & 0o777) !== 0o700) {
      throw new Error('unsafe directory: ' + dir);
    }
    if (!fs.existsSync(path)) {
      server.listen(path);
    } else {
      // SIGKILL leaves a socket file. Never unlink another live listener.
      const info = fs.lstatSync(path);
      if (!info.isSocket()) throw new Error('not a socket: ' + path);
      const probe = net.createConnection(path, () => {
        probe.destroy();
        diagnose(new Error('terminal already registered: ' + pid));
      });
      probe.on('error', /** @param {NodeJS.ErrnoException} error */ error => {
        if (disposed) return;
        try {
          if (error.code === 'ECONNREFUSED' && fs.lstatSync(path).ino === info.ino) {
            fs.unlinkSync(path);
          } else if (error.code !== 'ENOENT') {
            throw error;
          }
          server.listen(path);
        } catch (cause) {
          diagnose(cause);
        }
      });
    }
  } catch (error) {
    diagnose(error);
  }
  return {
    dispose() {
      disposed = true;
      if (server.listening) server.close();
      for (const socket of sockets) socket.destroy();
    },
  };
}

module.exports = { listen };
