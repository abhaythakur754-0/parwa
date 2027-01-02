'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';

const REFRESH_INTERVAL_MS = 15_000;

export default function RefreshControlRoom() {
  const router = useRouter();
  const [updatesEnabled, setUpdatesEnabled] = useState(true);
  const [lastRefresh, setLastRefresh] = useState<number | null>(null);

  useEffect(() => {
    if (!updatesEnabled) return;

    const refreshWhenVisible = () => {
      if (document.visibilityState !== 'visible') return;
      router.refresh();
      setLastRefresh(Date.now());
    };

    const intervalId = window.setInterval(refreshWhenVisible, REFRESH_INTERVAL_MS);
    document.addEventListener('visibilitychange', refreshWhenVisible);

    return () => {
      window.clearInterval(intervalId);
      document.removeEventListener('visibilitychange', refreshWhenVisible);
    };
  }, [router, updatesEnabled]);

  const refreshNow = () => {
    router.refresh();
    setLastRefresh(Date.now());
  };

  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-[#A1A1AA]" aria-label="Live operations feed controls">
      <span>{updatesEnabled ? 'Auto-refresh every 15 seconds' : 'Auto-refresh paused'}</span>
      {lastRefresh !== null ? (
        <span className="text-[#71717A]">· Refreshed {new Date(lastRefresh).toLocaleTimeString()}</span>
      ) : null}
      <button
        type="button"
        onClick={() => setUpdatesEnabled((enabled) => !enabled)}
        className="rounded-md border border-[#71717A] px-2.5 py-1.5 text-[#E4E4E7] hover:bg-[#3A3A40]"
        aria-pressed={!updatesEnabled}
      >
        {updatesEnabled ? 'Pause updates' : 'Resume updates'}
      </button>
      <button
        type="button"
        onClick={refreshNow}
        className="rounded-md border border-[#71717A] px-2.5 py-1.5 text-[#E4E4E7] hover:bg-[#3A3A40]"
      >
        Refresh now
      </button>
    </div>
  );
}
