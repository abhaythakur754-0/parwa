'use client';

/**
 * SuperglueIntegrationsSection — replaces the removed NangoConnectButton.
 *
 * Shows a grid of popular systems (Shopify, Gmail, Slack, etc.) that users
 * can connect via Superglue. Each card has a "Connect" button that opens
 * an inline form (name + URL + API key). Connected systems show a green
 * "Connected — Click to disconnect" button.
 *
 * Used in:
 *   - Onboarding Step 2 (IntegrationStep.tsx)
 *   - /dashboard/integrations page
 */

import React, { useState, useEffect, useCallback } from 'react';
import { Loader2, CheckCircle2, Link2, X, Plug } from 'lucide-react';
import toast from 'react-hot-toast';
import { cn } from '@/lib/utils';

// ── Types ────────────────────────────────────────────────────────────

interface AuthSchemaField {
  key: string;
  label: string;
  type: 'text' | 'email' | 'password' | 'textarea';
  required?: boolean;
  placeholder?: string;
}

interface CatalogSystem {
  id: string;
  name: string;
  icon: string;
  url_hint: string;
  category: string;
  auth_type?: string;  // oauth | api_key | database | smtp
  auth_schema?: AuthSchemaField[];
  db_type?: string;
  connection_supported?: boolean;
  unsupported_reason?: string | null;
}

interface ConnectedSystem {
  id: string;
  name: string;
  url: string;
  icon: string;
  status?: string;
  metadata?: { local_status?: string };
}

// ── Component ────────────────────────────────────────────────────────

export function SuperglueIntegrationsSection() {
  const [catalog, setCatalog] = useState<CatalogSystem[]>([]);
  const [connected, setConnected] = useState<ConnectedSystem[]>([]);
  const [loading, setLoading] = useState(true);
  const [connectingId, setConnectingId] = useState<string | null>(null);
  const [disconnectingId, setDisconnectingId] = useState<string | null>(null);
  // Inline connect form state
  const [formOpen, setFormOpen] = useState(false);
  const [formSystem, setFormSystem] = useState<CatalogSystem | null>(null);
  const [formName, setFormName] = useState('');
  const [formUrl, setFormUrl] = useState('');
  const [formApiKey, setFormApiKey] = useState('');
  const [formExtraFields, setFormExtraFields] = useState<Record<string, string>>({});
  // Database-specific fields
  const [formDbType, setFormDbType] = useState('postgresql');
  const [formDbHost, setFormDbHost] = useState('');
  const [formDbPort, setFormDbPort] = useState('5432');
  const [formDbName, setFormDbName] = useState('');
  const [formDbUsername, setFormDbUsername] = useState('');
  const [formDbPassword, setFormDbPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // ── Fetch catalog + connected systems ────────────────────────────
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [catalogRes, systemsRes] = await Promise.all([
        fetch('/api/superglue/systems/catalog'),
        fetch('/api/superglue/systems'),
      ]);
      const catalogData = catalogRes.ok ? await catalogRes.json() : { systems: [] };
      const systemsData = systemsRes.ok ? await systemsRes.json() : { systems: [] };
      setCatalog(catalogData.systems || []);
      setConnected(systemsData.systems || []);
    } catch {
      // Silently fail — catalog is static, systems list is best-effort
      setCatalog([]);
      setConnected([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // ── Open connect form for a catalog system ────────────────────────
  const openConnectForm = (sys: CatalogSystem) => {
    setFormSystem(sys);
    setFormName(sys.name === 'Custom System' ? '' : sys.name);
    setFormUrl(sys.url_hint || '');
    setFormApiKey('');
    setFormExtraFields({});
    setFormDbHost('');
    setFormDbPort(sys.db_type === 'mysql' ? '3306' : sys.db_type === 'mongodb' ? '27017' : '5432');
    setFormDbName('');
    setFormDbUsername('');
    setFormDbPassword('');
    setFormOpen(true);
  };

  // ── Submit connect ───────────────────────────────────────────────
  const handleConnect = async () => {
    if (!formSystem || !formName.trim()) {
      toast.error('Name is required');
      return;
    }
    if (
      formSystem.connection_supported === false
      || formSystem.auth_type === 'oauth'
      || (formSystem.auth_type === 'database' && formSystem.db_type !== 'postgres' && formSystem.db_type !== 'postgresql')
    ) {
      toast.error(formSystem.unsupported_reason || 'This connection method is not supported by the current service configuration.');
      return;
    }
    if (formSystem.auth_type === 'api_key' && !formApiKey.trim()) {
      toast.error('A valid API key is required');
      return;
    }
    const missingAuthField = formSystem.auth_schema?.find(
      (field) => field.required && !formExtraFields[field.key]?.trim(),
    );
    if (missingAuthField) {
      toast.error(`${missingAuthField.label} is required`);
      return;
    }

    const isOAuth = formSystem.auth_type === 'oauth';
    let oauthPopup: Window | null = null;
    if (isOAuth) {
      // Open synchronously from the click handler so the provider popup is not blocked.
      oauthPopup = window.open('about:blank', 'parwa-provider-oauth', 'width=620,height=760');
      if (!oauthPopup) {
        toast.error('Allow popups for PARWA to authorize this provider securely');
        return;
      }
    }

    // Build credentials from the catalog schema and the API-key field.
    // OAuth tokens are never collected by PARWA; Superglue receives them after consent.
    const credentials: Record<string, string> = {};
    if (formSystem.auth_schema) {
      for (const field of formSystem.auth_schema) {
        if (formExtraFields[field.key]?.trim()) {
          credentials[field.key] = formExtraFields[field.key].trim();
        }
      }
    }
    if (formApiKey.trim()) credentials.api_key = formApiKey.trim();

    setSubmitting(true);
    setConnectingId(formSystem.id);
    try {
      const payload: Record<string, any> = {
        system_id: formSystem.id,
        name: formName.trim(),
        url: formUrl.trim(),
        credentials: isOAuth ? {} : credentials,
        icon: formSystem.icon,
      };
      for (const [key, value] of Object.entries(credentials)) {
        payload.url = String(payload.url || '').replaceAll(`{${key}}`, value);
      }

      if (formSystem.auth_type === 'database') {
        payload.db_type = formSystem.db_type || formDbType;
        payload.db_host = formDbHost.trim();
        payload.db_port = parseInt(formDbPort) || 5432;
        payload.db_name = formDbName.trim();
        payload.db_username = formDbUsername.trim();
        payload.db_password = formDbPassword;
        payload.url = '';
      }

      const res = await fetch('/api/superglue/systems', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || data.error?.message || 'Failed to create integration connection');
      }

      if (isOAuth) {
        const startRes = await fetch(
          `/api/superglue/systems/${encodeURIComponent(formSystem.id)}/oauth/start`,
          { method: 'POST' },
        );
        const startData = await startRes.json();
        if (!startRes.ok || !startData.authorization_url) {
          throw new Error(startData.detail || 'Could not start provider authorization');
        }
        oauthPopup!.location.href = startData.authorization_url;

        let authorized = false;
        for (let attempt = 0; attempt < 90; attempt += 1) {
          if (attempt > 0) await new Promise((resolve) => setTimeout(resolve, 2000));
          const statusRes = await fetch(
            `/api/superglue/systems/${encodeURIComponent(formSystem.id)}/oauth/status`,
          );
          if (statusRes.ok) {
            const statusData = await statusRes.json();
            if (statusData.connected === true) {
              authorized = true;
              break;
            }
          }
        }
        oauthPopup?.close();
        if (!authorized) {
          throw new Error('Provider authorization was not completed. Reconnect and approve access to continue.');
        }
      }

      // Saving a connection is not enough: ask the backend to verify it.
      const testRes = await fetch(
        `/api/superglue/systems/${encodeURIComponent(formSystem.id)}/test`,
        { method: 'POST' },
      );
      const testData = await testRes.json();
      if (!testRes.ok || testData.works !== true) {
        await load();
        throw new Error(testData.message || 'The provider connection could not be verified');
      }

      toast.success(isOAuth
        ? `${formName} authorization completed and verified`
        : `${formName} connected and verified`);
      setFormOpen(false);
      setFormSystem(null);
      await load();
    } catch (error) {
      oauthPopup?.close();
      toast.error(error instanceof Error ? error.message : 'Network error during connection');
      await load();
    } finally {
      setSubmitting(false);
      setConnectingId(null);
    }
  };

  // ── Disconnect ───────────────────────────────────────────────────
  const handleDisconnect = async (sys: ConnectedSystem) => {
    setDisconnectingId(sys.id);
    try {
      const res = await fetch(`/api/superglue/systems/${encodeURIComponent(sys.id)}`, {
        method: 'DELETE',
      });
      if (res.ok) {
        toast.success(`${sys.name} disconnected`);
        await load();
      } else {
        const data = await res.json().catch(() => ({}));
        toast.error(data.detail || 'Failed to disconnect');
      }
    } catch {
      toast.error('Network error');
    } finally {
      setDisconnectingId(null);
    }
  };

  // ── Render ───────────────────────────────────────────────────────
  if (loading) {
    return (
      <div className="flex items-center justify-center py-8">
        <Loader2 className="w-5 h-5 animate-spin text-violet-400" />
        <span className="ml-2 text-sm text-zinc-500">Loading integrations...</span>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Superglue badge */}
      <div className="flex items-center gap-2 mb-3">
        <div className="px-2 py-1 rounded-md bg-violet-500/10 border border-violet-500/20 text-violet-300 text-[10px] font-bold uppercase tracking-wider">
          ⚡ Powered by Superglue
        </div>
        <span className="text-xs text-zinc-500">Connect your apps — Superglue handles tool execution &amp; retries; credentials stay encrypted</span>
      </div>

      {/* Integration cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {catalog.map((sys) => {
          const connectedSys = connected.find((s) => s.id === sys.id);
          const connectionStatus = connectedSys?.metadata?.local_status || connectedSys?.status;
          const connectionSupported = sys.connection_supported !== false
            && sys.auth_type !== 'oauth'
            && (sys.auth_type !== 'database' || sys.db_type === 'postgres' || sys.db_type === 'postgresql');
          // Older API responses without a status represented an established connection.
          const isConnected = Boolean(connectedSys && (!connectionStatus || ['active', 'verified'].includes(connectionStatus)));
          const needsSetup = Boolean(connectedSys && !isConnected);
          return (
            <div
              key={sys.id}
              data-testid={`integration-card-${sys.id}`}
              className={cn(
                'rounded-xl border p-4 flex items-center justify-between transition-all duration-200',
                isConnected
                  ? 'border-emerald-500/20 bg-emerald-500/[0.02]'
                  : 'border-white/[0.06] bg-white/[0.02] hover:border-violet-500/20 hover:bg-violet-500/[0.02]',
              )}
            >
              <div className="flex items-center gap-3">
                <span className="text-2xl">{sys.icon}</span>
                <div>
                  <p className="text-sm font-medium text-white">{sys.name}</p>
                  <p className="text-[10px] text-zinc-500">{sys.category}</p>
                </div>
              </div>
              {isConnected ? (
                <button
                  onClick={() => connectedSys && handleDisconnect(connectedSys)}
                  disabled={disconnectingId === sys.id}
                  className="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 hover:bg-red-500/10 hover:text-red-400 hover:border-red-500/20 transition-all"
                >
                  {disconnectingId === sys.id ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <CheckCircle2 className="w-3.5 h-3.5" />
                  )}
                  {disconnectingId === sys.id ? 'Disconnecting...' : 'Connected — Click to disconnect'}
                </button>
              ) : connectedSys ? (
                <button
                  onClick={() => connectedSys && handleDisconnect(connectedSys)}
                  disabled={disconnectingId === sys.id}
                  className="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-500/10 text-amber-300 border border-amber-500/20"
                >
                  {disconnectingId === sys.id ? 'Disconnecting...' : 'Remove incomplete connection'}
                </button>
              ) : connectionSupported ? (
                <button
                  onClick={() => openConnectForm(sys)}
                  disabled={connectingId === sys.id}
                  className="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium bg-violet-500/15 text-violet-300 border border-violet-500/30 hover:bg-violet-500/25 hover:border-violet-500/40 transition-all"
                >
                  {connectingId === sys.id ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Link2 className="w-3.5 h-3.5" />
                  )}
                  {connectingId === sys.id ? 'Connecting...' : needsSetup ? 'Finish setup' : 'Connect'}
                </button>
              ) : (
                <span className="text-[10px] text-amber-300" title={sys.unsupported_reason || 'Connection method is not supported'}>
                  Not available
                </span>
              )}
            </div>
          );
        })}
      </div>

      {/* Inline Connect Form Modal */}
      {formOpen && formSystem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="w-full max-w-md rounded-2xl border border-white/10 bg-zinc-900 p-6 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-sm font-medium text-white flex items-center gap-2">
                <span className="text-xl">{formSystem.icon}</span>
                Connect {formSystem.name}
              </h3>
              <button
                onClick={() => { setFormOpen(false); setFormSystem(null); }}
                className="text-zinc-500 hover:text-white transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3">
              <div>
                <label className="block text-xs text-zinc-400 mb-1">Display Name *</label>
                <input
                  type="text"
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder={formSystem.auth_type === 'database' ? 'Payment Database' : 'My Shopify Store'}
                  className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50"
                />
              </div>

              {formSystem.auth_type === 'oauth' && (
                <div className="p-3 rounded-lg bg-violet-500/10 border border-violet-500/20 space-y-2">
                  <p className="text-xs text-violet-200 font-medium">Secure OAuth authorization</p>
                  <p className="text-xs text-zinc-400">
                    Continue to {formSystem.name} in a secure popup and approve the requested access.
                    Superglue stores and refreshes the OAuth tokens; PARWA never receives the token values.
                  </p>
                  {formSystem.auth_schema?.map((field) => (
                    <div key={field.key}>
                      <label className="block text-xs text-zinc-400 mb-1">{field.label}{field.required ? ' *' : ''}</label>
                      <input
                        type={field.type === 'password' ? 'password' : 'text'}
                        value={formExtraFields[field.key] || ''}
                        onChange={(e) => setFormExtraFields((prev) => ({ ...prev, [field.key]: e.target.value }))}
                        placeholder={field.placeholder || ''}
                        className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50"
                      />
                    </div>
                  ))}
                </div>
              )}

              {/* Database: show host/port/db/user/pass form */}
              {formSystem.auth_type === 'database' && (
                <>
                  {/* Auth schema extra fields (Snowflake account/warehouse, BigQuery project_id) */}
                  {formSystem.auth_schema?.map((field) => (
                    <div key={field.key}>
                      <label className="block text-xs text-zinc-400 mb-1">{field.label}{field.required ? ' *' : ''}</label>
                      {field.type === 'textarea' ? (
                        <textarea
                          value={formExtraFields[field.key] || ''}
                          onChange={(e) => setFormExtraFields(prev => ({...prev, [field.key]: e.target.value}))}
                          placeholder={field.placeholder || ''}
                          rows={3}
                          className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono"
                        />
                      ) : (
                        <input
                          type={field.type === 'password' ? 'password' : 'text'}
                          value={formExtraFields[field.key] || ''}
                          onChange={(e) => setFormExtraFields(prev => ({...prev, [field.key]: e.target.value}))}
                          placeholder={field.placeholder || ''}
                          className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono"
                        />
                      )}
                    </div>
                  ))}
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="block text-xs text-zinc-400 mb-1">Host *</label>
                      <input type="text" value={formDbHost} onChange={(e) => setFormDbHost(e.target.value)} placeholder="mydb.company.com"
                        className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono" />
                    </div>
                    <div>
                      <label className="block text-xs text-zinc-400 mb-1">Port</label>
                      <input type="text" value={formDbPort} onChange={(e) => setFormDbPort(e.target.value)} placeholder="5432"
                        className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono" />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs text-zinc-400 mb-1">Database Name *</label>
                    <input type="text" value={formDbName} onChange={(e) => setFormDbName(e.target.value)} placeholder="payments"
                      className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono" />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="block text-xs text-zinc-400 mb-1">Username * (read-only)</label>
                      <input type="text" value={formDbUsername} onChange={(e) => setFormDbUsername(e.target.value)} placeholder="readonly_user"
                        className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono" />
                    </div>
                    <div>
                      <label className="block text-xs text-zinc-400 mb-1">Password</label>
                      <input type="password" value={formDbPassword} onChange={(e) => setFormDbPassword(e.target.value)} placeholder="••••••••"
                        className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono" />
                    </div>
                  </div>
                </>
              )}

              {/* API Key: show URL + dynamic schema fields + API key */}
              {formSystem.auth_type !== 'oauth' && formSystem.auth_type !== 'database' && (
                <>
                  <div>
                    <label className="block text-xs text-zinc-400 mb-1">System URL{formSystem.auth_type !== 'smtp' ? ' *' : ''}</label>
                    <input
                      type="text"
                      value={formUrl}
                      onChange={(e) => setFormUrl(e.target.value)}
                      placeholder={formSystem.url_hint || 'https://api.example.com'}
                      className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono"
                    />
                  </div>
                  {/* Dynamic auth_schema fields */}
                  {formSystem.auth_schema?.map((field) => (
                    <div key={field.key}>
                      <label className="block text-xs text-zinc-400 mb-1">{field.label}{field.required ? ' *' : ''}</label>
                      <input
                        type={field.type === 'password' ? 'password' : 'text'}
                        value={formExtraFields[field.key] || ''}
                        onChange={(e) => setFormExtraFields(prev => ({...prev, [field.key]: e.target.value}))}
                        placeholder={field.placeholder || ''}
                        className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono"
                      />
                    </div>
                  ))}
                  <div>
                    {formSystem.auth_type !== 'smtp' && (
                      <>
                        <label className="block text-xs text-zinc-400 mb-1">
                          {formSystem.id === 'razorpay' ? 'Key Secret' : 'API Key / Token'}
                          {formSystem.auth_type === 'api_key' ? ' *' : ''}
                        </label>
                        <input
                          type="password"
                          value={formApiKey}
                          onChange={(e) => setFormApiKey(e.target.value)}
                          placeholder={formSystem.id === 'razorpay' ? 'Razorpay Key Secret' : 'sk_••••••••••••'}
                          className="w-full px-3 py-2 rounded-lg bg-white/5 border border-white/10 text-sm text-white placeholder-zinc-600 focus:outline-none focus:border-violet-500/50 font-mono"
                        />
                        <p className="text-[10px] text-zinc-600 mt-1">Stored securely in Superglue. Never exposed to the frontend.</p>
                      </>
                    )}
                  </div>
                </>
              )}
            </div>

            <div className="flex gap-2 mt-5">
              <button
                onClick={() => { setFormOpen(false); setFormSystem(null); }}
                className="flex-1 px-4 py-2 rounded-lg text-xs font-medium bg-white/5 border border-white/10 text-zinc-400 hover:bg-white/10 transition-all"
              >
                Cancel
              </button>
              <button
                onClick={handleConnect}
                disabled={
                  submitting || formSystem.connection_supported === false || formSystem.auth_type === 'oauth' || (formSystem.auth_type === 'database' && formSystem.db_type !== 'postgres' && formSystem.db_type !== 'postgresql') || !formName.trim() ||
                  ((formSystem.auth_type === 'api_key' || formSystem.auth_type === 'oauth') && !formUrl.trim()) ||
                  (formSystem.auth_type === 'api_key' && !formApiKey.trim()) ||
                  Boolean(formSystem.auth_schema?.some((field) => field.required && !formExtraFields[field.key]?.trim()))
                }
                className="flex-1 flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-xs font-medium bg-violet-500/20 text-violet-300 border border-violet-500/40 hover:bg-violet-500/30 transition-all disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {submitting ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Plug className="w-3.5 h-3.5" />
                )}
                {submitting ? 'Connecting...' : formSystem.auth_type === 'oauth' ? `Authorize with ${formSystem.name}` : 'Connect & Verify'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
