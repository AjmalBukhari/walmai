// Mobile connect screen: the phone app needs to know where the WalmAI server
// lives (the PC on the LAN). Shown once on native; desktop never sees it.
import { useState } from 'react';
import { normalizeBase, probeServer, setServerBase } from '../lib/server';

export function ConnectScreen({ onConnected }: { onConnected: () => void }) {
  const [addr, setAddr] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const connect = async () => {
    const base = normalizeBase(addr);
    if (!base) {
      setError('Enter the server address, e.g. 192.168.1.10:8002');
      return;
    }
    setBusy(true);
    setError('');
    const ok = await probeServer(base);
    setBusy(false);
    if (ok) {
      setServerBase(base);
      onConnected();
    } else {
      setError('No WalmAI server answered there. Same Wi-Fi? Server running?');
    }
  };

  return (
    <div className="setup">
      <div className="setup-card">
        <div className="setup-kicker">
          <span className="status-dot" />
          <span>WalmAI · connect</span>
        </div>
        <h1 className="setup-title">Find your WalmAI server</h1>
        <p className="setup-sub">
          The app runs on your phone; the AI runs on your computer. Enter the
          address of the machine running WalmAI (same Wi-Fi network).
        </p>
        <div className="setup-field">
          <label className="setup-label" htmlFor="server-addr">
            Server address
          </label>
          <input
            id="server-addr"
            className="setup-input"
            autoFocus
            value={addr}
            placeholder="192.168.1.10:8002"
            inputMode="url"
            onChange={(e) => setAddr(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && connect()}
          />
        </div>
        {error && <p className="setup-error">{error}</p>}
        <button className="btn btn-primary" disabled={busy} onClick={connect}>
          {busy ? 'Connecting…' : 'Connect'}
        </button>
        <p className="setup-foot">
          Find it on the PC: <code>walmai status</code>
        </p>
      </div>
    </div>
  );
}
