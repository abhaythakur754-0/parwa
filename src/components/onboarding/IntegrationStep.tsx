'use client';

/**
 * IntegrationStep — the single customer-facing provider catalogue.
 * Native connectors use PARWA's provider checks; supported OAuth and custom
 * providers use the tenant-scoped Superglue connection flow.
 *
 * `focusKey` (optional): when the recommendation cards send a user here,
 * the search box is pre-filled with that integration's key.
 */

import React, { useState, useEffect, useMemo } from 'react';
import {
  Loader2, CheckCircle2, ChevronDown, ChevronUp,
  Plug, Search, AlertTriangle, ShieldCheck, Plus,
} from 'lucide-react';
import toast from 'react-hot-toast';
import { cn } from '@/lib/utils';
import {
  INTEGRATION_CATALOG,
  CATEGORY_META,
  type IntegrationDefinition,
  type IntegrationCategory,
  type AuthField,
} from '@/lib/integration-catalog';
import { CustomIntegrationForm } from './CustomIntegrationForm';

// ── Props ────────────────────────────────────────────────────────────

interface IntegrationStepProps {
  focusKey?: string; // provider identifier from a CRM Analyzer recommendation
  focusName?: string;
  focusCategory?: string;
  focusGuidance?: string;
  crmOnly?: boolean;
  onConnectionsChanged?: (connections: ConnectedIntegration[]) => void;
}

interface ConnectedIntegration {
  id: string;
  type?: string;
  integration_type?: string;
  name: string | null;
  status: string;
  is_verified?: boolean;
  last_test_result?: string | null;
  is_superglue_managed?: boolean;
  is_crm?: boolean;
}

interface SuperglueCatalogSystem {
  id: string;
  name: string;
  icon: string;
  url_hint: string;
  category: string;
  auth_type?: string;
  auth_schema?: Array<{ key: string; label: string; type: string; required?: boolean; placeholder?: string }>;
  db_type?: string;
  connection_supported?: boolean;
  unsupported_reason?: string | null;
}

const CRM_SYSTEM_KEYS = new Set(['hubspot', 'salesforce', 'pipedrive', 'zendesk', 'freshdesk', 'intercom', 'zoho']);

function isKnownCrmSystem(systemId: string): boolean {
  return CRM_SYSTEM_KEYS.has(systemId.toLowerCase());
}

export function mergeConnectionRecords(nativeResponse: unknown, superglueResponse: unknown): ConnectedIntegration[] {
  const nativeData = Array.isArray(nativeResponse)
    ? nativeResponse as ConnectedIntegration[]
    : nativeResponse && typeof nativeResponse === 'object' && Array.isArray((nativeResponse as { items?: unknown }).items)
      ? (nativeResponse as { items: ConnectedIntegration[] }).items
      : [];
  const superglueData = superglueResponse && typeof superglueResponse === 'object'
    && Array.isArray((superglueResponse as { systems?: unknown }).systems)
      ? (superglueResponse as { systems: Array<{ id?: string; name?: string; metadata?: { local_status?: string; local_verified?: boolean; auth_type?: string; is_crm?: boolean; category?: string } }> }).systems
      : [];

  const merged = nativeData.map((item) => {
    const systemId = item.type || item.integration_type || '';
    return { ...item, is_crm: Boolean(item.is_crm || isKnownCrmSystem(systemId)) };
  });
  for (const system of superglueData) {
    if (!system.id) continue;
    const managed = Boolean(system.metadata?.auth_type);
    const existingIndex = merged.findIndex((item) => (item.type || item.integration_type) === system.id);
    if (existingIndex >= 0) {
      merged[existingIndex] = {
        ...merged[existingIndex],
        is_superglue_managed: Boolean(merged[existingIndex].is_superglue_managed || managed),
        is_verified: Boolean(merged[existingIndex].is_verified || system.metadata?.local_verified),
        is_crm: Boolean(
          merged[existingIndex].is_crm || system.metadata?.is_crm || isKnownCrmSystem(system.id)
          || ['crm', 'helpdesk'].includes(String(system.metadata?.category || '').toLowerCase())
        ),
      };
      continue;
    }
    merged.push({
      id: system.id,
      type: system.id,
      name: system.name || system.id,
      status: system.metadata?.local_status || 'connected',
      is_verified: Boolean(system.metadata?.local_verified),
      is_superglue_managed: managed,
      is_crm: Boolean(
        system.metadata?.is_crm || isKnownCrmSystem(system.id)
        || ['crm', 'helpdesk'].includes(String(system.metadata?.category || '').toLowerCase())
      ),
    });
  }
  return merged;
}

// ── Category icons ───────────────────────────────────────────────────

const CATEGORY_ICONS: Record<IntegrationCategory, string> = {
  crm: '🎯',
  ecommerce: '🛒',
  helpdesk: '🎫',
  communication: '💬',
  analytics: '📊',
  marketing: '📧',
  payments: '💳',
  shipping: '📦',
  dev_tools: '🔧',
  productivity: '📝',
  custom: '🔌',
};

// ── Component ────────────────────────────────────────────────────────

export function IntegrationStep({
  focusKey, focusName, focusCategory, focusGuidance,
  crmOnly = false, onConnectionsChanged,
}: IntegrationStepProps) {
  const [existingIntegrations, setExistingIntegrations] = useState<ConnectedIntegration[]>([]);
  const [superglueCatalog, setSuperglueCatalog] = useState<SuperglueCatalogSystem[]>([]);
  const [disconnectingId, setDisconnectingId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [selectedCategory, setSelectedCategory] = useState<IntegrationCategory | 'all'>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedIntegration, setExpandedIntegration] = useState<string | null>(null);
  const [credentialValues, setCredentialValues] = useState<Record<string, Record<string, string>>>({});
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [verifyResults, setVerifyResults] = useState<Record<string, { verified: boolean; message: string }>>({});
  const [showCustomForm, setShowCustomForm] = useState(false);

  // Load both connection stores plus the provider catalogue for one unified dashboard.
  useEffect(() => {
    Promise.all([
      fetch('/api/integrations', { credentials: 'include' }),
      fetch('/api/superglue/systems', { credentials: 'include' }),
      fetch('/api/superglue/systems/catalog', { credentials: 'include' }),
    ])
      .then(async ([integrationsRes, systemsRes, catalogRes]) => {
        const [integrationsData, systemsData] = await Promise.all([
          integrationsRes.ok ? integrationsRes.json() : Promise.resolve([]),
          systemsRes.ok ? systemsRes.json() : Promise.resolve({ systems: [] }),
        ]);
        const mergedConnections = mergeConnectionRecords(integrationsData, systemsData);
        setExistingIntegrations(mergedConnections);
        onConnectionsChanged?.(mergedConnections);
        if (catalogRes.ok) {
          const data = await catalogRes.json();
          setSuperglueCatalog(Array.isArray(data?.systems) ? data.systems : []);
        }
      })
      .catch(() => { onConnectionsChanged?.([]); })
      .finally(() => setIsLoading(false));
  }, [onConnectionsChanged]);

  // Pre-fill search when a recommendation card points the user here
  useEffect(() => {
    if (!focusKey) return;
    const normalizedKey = focusKey.toLowerCase().replace(/-/g, '_');
    const nativeConnector = INTEGRATION_CATALOG.find(
      (integration) => integration.key === focusKey || integration.key === normalizedKey,
    );
    setSearchQuery(nativeConnector?.key || '');
    setSelectedCategory('all');
    setExpandedIntegration(nativeConnector?.key || null);
    if (!nativeConnector) {
      const superglueMatch = superglueCatalog.find((system) =>
        system.id === focusKey || system.id.replace(/-/g, '_') === normalizedKey
      );
      if (superglueMatch) {
        setExpandedIntegration(`superglue:${superglueMatch.id}`);
        setShowCustomForm(false);
      } else {
        setShowCustomForm(true);
      }
    }
  }, [focusKey, superglueCatalog]);

  // Filter integrations by category + search
  const filteredIntegrations = useMemo(() => {
    let list = INTEGRATION_CATALOG.filter((integration) =>
      integration.available !== false
      && (!crmOnly || (['crm', 'helpdesk'].includes(integration.category) && integration.authSchema.type !== 'oauth2'))
    );
    if (selectedCategory !== 'all') {
      list = list.filter(i => i.category === selectedCategory);
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      list = list.filter(i =>
        i.key.toLowerCase().includes(q) ||
        i.name.toLowerCase().includes(q) ||
        i.description.toLowerCase().includes(q)
      );
    }
    return list;
  }, [selectedCategory, searchQuery, crmOnly]);

  // Group by category
  const grouped = useMemo(() => {
    const groups: Record<string, IntegrationDefinition[]> = {};
    for (const integration of filteredIntegrations) {
      if (!groups[integration.category]) groups[integration.category] = [];
      groups[integration.category].push(integration);
    }
    // Sort categories by order
    return Object.entries(groups).sort((a, b) => {
      const orderA = CATEGORY_META[a[0] as IntegrationCategory]?.order ?? 99;
      const orderB = CATEGORY_META[b[0] as IntegrationCategory]?.order ?? 99;
      return orderA - orderB;
    });
  }, [filteredIntegrations]);

  // Check if an integration is already connected
  const getSuperglueSystem = (key: string): SuperglueCatalogSystem | null => {
    const aliases: Record<string, string> = { google_analytics: 'google-analytics' };
    const id = aliases[key] || key;
    return superglueCatalog.find((system) => system.id === id) || null;
  };

  const getExistingStatus = (key: string): ConnectedIntegration | null => {
    const superglueId = getSuperglueSystem(key)?.id;
    return existingIntegrations.find((item) =>
      item.status !== 'disconnected' &&
      ((item.type || item.integration_type) === key ||
        Boolean(superglueId && (item.type || item.integration_type) === superglueId))
    ) || null;
  };

  const refreshIntegrations = async () => {
    const [integrationsResponse, systemsResponse] = await Promise.all([
      fetch('/api/integrations', { credentials: 'include' }),
      fetch('/api/superglue/systems', { credentials: 'include' }),
    ]);
    const [integrationsData, systemsData] = await Promise.all([
      integrationsResponse.ok ? integrationsResponse.json() : Promise.resolve([]),
      systemsResponse.ok ? systemsResponse.json() : Promise.resolve({ systems: [] }),
    ]);
    const mergedConnections = mergeConnectionRecords(integrationsData, systemsData);
    setExistingIntegrations(mergedConnections);
    onConnectionsChanged?.(mergedConnections);
  };

  const handleSuperglueOAuthConnect = async (integration: { key: string; name: string }, system: SuperglueCatalogSystem) => {
    const values = credentialValues[integration.key] || {};
    const missingField = system.auth_schema?.find((field) => field.required && !values[field.key]?.trim());
    if (missingField) {
      toast.error(`${missingField.label} is required`);
      return;
    }

    const popup = window.open('about:blank', 'parwa-provider-oauth', 'width=620,height=760');
    if (!popup) {
      toast.error('Allow popups for PARWA to authorize this provider securely');
      return;
    }

    setSavingKey(integration.key);
    try {
      let url = system.url_hint || '';
      for (const [key, value] of Object.entries(values)) {
        url = url.replaceAll(`{${key}}`, value.trim());
      }

      const createRes = await fetch('/api/superglue/systems', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          system_id: system.id,
          name: integration.name,
          url,
          credentials: {},
          icon: system.icon,
          metadata: { auth_type: 'oauth' },
        }),
      });
      const createData = await createRes.json().catch(() => ({}));
      if (!createRes.ok) throw new Error(createData.detail || 'Could not prepare provider connection');

      const startRes = await fetch(`/api/superglue/systems/${encodeURIComponent(system.id)}/oauth/start`, {
        method: 'POST',
        credentials: 'include',
      });
      const startData = await startRes.json().catch(() => ({}));
      if (!startRes.ok || !startData.authorization_url) {
        throw new Error(startData.detail || 'Could not start provider authorization');
      }
      popup.location.href = startData.authorization_url;

      let authorized = false;
      for (let attempt = 0; attempt < 90; attempt += 1) {
        if (attempt > 0) await new Promise((resolve) => setTimeout(resolve, 2000));
        const statusRes = await fetch(`/api/superglue/systems/${encodeURIComponent(system.id)}/oauth/status`, {
          credentials: 'include',
        });
        if (statusRes.ok) {
          const statusData = await statusRes.json();
          if (statusData.connected === true) {
            authorized = true;
            break;
          }
        }
      }
      popup.close();
      if (!authorized) throw new Error('Authorization was not completed. Reconnect and approve access to continue.');

      const testRes = await fetch(`/api/superglue/systems/${encodeURIComponent(system.id)}/test`, {
        method: 'POST',
        credentials: 'include',
      });
      const testData = await testRes.json().catch(() => ({}));
      if (!testRes.ok || testData.works !== true) {
        throw new Error(testData.message || 'The provider account could not be verified');
      }

      setVerifyResults((previous) => ({
        ...previous,
        [integration.key]: { verified: true, message: testData.message || 'Verified' },
      }));
      toast.success(`${integration.name} connected and verified`);
      await refreshIntegrations();
    } catch (error) {
      popup.close();
      toast.error(error instanceof Error ? error.message : 'Provider authorization failed');
      await refreshIntegrations();
    } finally {
      setSavingKey(null);
    }
  };

  const handleSuperglueCatalogConnect = async (system: SuperglueCatalogSystem) => {
    const existingConnection = Boolean(getExistingStatus(system.id));
    if (
      system.connection_supported === false
      || system.auth_type === 'oauth'
      || (system.auth_type === 'database' && !['postgres', 'postgresql', 'mongodb', 'sqlserver'].includes(system.db_type || ''))
    ) {
      toast.error(system.unsupported_reason || 'This connection method is not supported by the current service configuration.');
      return;
    }
    if (system.auth_type === 'oauth') {
      await handleSuperglueOAuthConnect({ key: system.id, name: system.name }, system);
      return;
    }
    const values = credentialValues[system.id] || {};
    const fields = system.auth_schema?.length
      ? system.auth_schema
      : system.auth_type === 'api_key'
        ? [{ key: 'api_key', label: 'API Key', type: 'password', required: true }]
        : [];
    const missingField = fields.find((field) => field.required && !values[field.key]?.trim());
    if (missingField) {
      toast.error(`${missingField.label} is required`);
      return;
    }
    if (system.auth_type === 'database') {
      const requiredDatabaseFields = ['db_host', 'db_name', 'db_username', 'db_password'];
      const missingDatabaseField = requiredDatabaseFields.find((field) => !values[field]?.trim());
      if (missingDatabaseField) {
        toast.error(`${missingDatabaseField.replace('db_', '').replace('_', ' ')} is required`);
        return;
      }
    }

    setSavingKey(system.id);
    try {
      let url = system.url_hint || '';
      for (const [key, value] of Object.entries(values)) url = url.replaceAll(`{${key}}`, value.trim());
      const payload: Record<string, unknown> = {
        system_id: system.id,
        name: system.name,
        url,
        credentials: values,
        icon: system.icon,
        metadata: { auth_type: system.auth_type || 'api_key' },
      };
      if (system.auth_type === 'database') {
        payload.db_type = system.db_type || 'postgresql';
        payload.db_host = values.db_host?.trim() || '';
        const defaultPort = system.db_type === 'mongodb' ? 27017 : system.db_type === 'sqlserver' ? 1433 : 5432;
        payload.db_port = values.db_port?.trim() ? Number(values.db_port) : defaultPort;
        payload.db_name = values.db_name?.trim() || '';
        payload.db_username = values.db_username?.trim() || '';
        payload.db_password = values.db_password || '';
        payload.url = '';
      }
      const createRes = await fetch('/api/superglue/systems', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify(payload),
      });
      const createData = await createRes.json().catch(() => ({}));
      if (!createRes.ok) throw new Error(createData.detail || 'Could not create provider connection');
      const testRes = await fetch(`/api/superglue/systems/${encodeURIComponent(system.id)}/test`, {
        method: 'POST',
        credentials: 'include',
      });
      const testData = await testRes.json().catch(() => ({}));
      if (!testRes.ok || testData.works !== true) throw new Error(testData.message || 'The provider connection could not be verified');
      setVerifyResults((previous) => ({ ...previous, [system.id]: { verified: true, message: testData.message || 'Verified' } }));
      toast.success(existingConnection ? `${system.name} updated and verified` : `${system.name} connected and verified`);
      await refreshIntegrations();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Provider connection failed');
      await refreshIntegrations();
    } finally {
      setSavingKey(null);
    }
  };

  const handleDisconnectIntegration = async (connection: ConnectedIntegration) => {
    setDisconnectingId(connection.id);
    try {
      const providerKey = connection.type || connection.integration_type || '';
      const nativeProvider = INTEGRATION_CATALOG.find((item) => item.key === providerKey);
      const superglueSystem = getSuperglueSystem(providerKey);
      const shouldRevokeThroughSuperglue = Boolean(
        connection.is_superglue_managed ||
        (superglueSystem && (!nativeProvider || superglueSystem.auth_type === 'oauth'))
      );

      if (shouldRevokeThroughSuperglue) {
        const systemId = superglueSystem?.id || providerKey;
        const response = await fetch(`/api/superglue/systems/${encodeURIComponent(systemId)}`, {
          method: 'DELETE',
          credentials: 'include',
        });
        if (!response.ok) {
          const data = await response.json().catch(() => ({}));
          throw new Error(data.detail || 'Could not revoke this provider connection');
        }
      } else {
        const response = await fetch(`/api/integrations/${encodeURIComponent(connection.id)}/disconnect`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({ reason: 'user_action' }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || data.success !== true) throw new Error(data.error || data.detail || 'This provider could not be safely disconnected');
      }
      toast.success(`${connection.name || providerKey || 'Provider'} disconnected`);
      await refreshIntegrations();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not disconnect provider');
      await refreshIntegrations();
    } finally {
      setDisconnectingId(null);
    }
  };

  const handleDisconnectCustom = async (connection: ConnectedIntegration) => {
    const systemId = connection.type || connection.integration_type;
    if (!systemId) return;
    setDisconnectingId(systemId);
    try {
      const response = await fetch(`/api/superglue/systems/${encodeURIComponent(systemId)}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.detail || 'Could not disconnect this provider');
      }
      toast.success(`${connection.name || systemId} disconnected`);
      await refreshIntegrations();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not disconnect provider');
    } finally {
      setDisconnectingId(null);
    }
  };

  // Handle credential field change
  const handleFieldChange = (integrationKey: string, fieldName: string, value: string) => {
    setCredentialValues((prev) => ({
      ...prev,
      [integrationKey]: {
        ...(prev[integrationKey] || {}),
        [fieldName]: value,
      },
    }));
  };

  // Save & Verify integration
  const handleSaveAndVerify = async (integration: IntegrationDefinition) => {
    const values = credentialValues[integration.key] || {};
    const requiredFields = integration.authSchema.fields.filter(f => f.required);
    const missing = requiredFields.filter(f => !values[f.name]?.trim());

    if (missing.length > 0) {
      toast.error(`Please fill in: ${missing.map(f => f.label).join(', ')}`);
      return;
    }

    setSavingKey(integration.key);
    try {
      // Check if integration already exists
      const existing = getExistingStatus(integration.key);

      let integrationId = existing?.id;

      if (!integrationId) {
        // Create new integration
        const createRes = await fetch('/api/integrations', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({
            integration_type: integration.key,
            name: integration.name,
            config: values,
            validate_credentials: false,
          }),
        });

        if (!createRes.ok) {
          const err = await createRes.json().catch(() => ({}));
          throw new Error(err.detail || err.message || 'Failed to save integration');
        }

        const created = await createRes.json();
        integrationId = created.id;
      } else {
        // Replace credentials on an existing native connection, then run a fresh test.
        const updateRes = await fetch(`/api/integrations/${integrationId}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({ config: values }),
        });
        if (!updateRes.ok) {
          const err = await updateRes.json().catch(() => ({}));
          throw new Error(err.detail || 'Failed to update integration credentials');
        }
      }

      // Test/verify the integration
      const testRes = await fetch(`/api/integrations/${integrationId}/test`, {
        method: 'POST',
        credentials: 'include',
      });

      const testData = await testRes.json().catch(() => ({}));

      if (testRes.ok && testData.success) {
        setVerifyResults((prev) => ({
          ...prev,
          [integration.key]: { verified: true, message: testData.message || 'Verified' },
        }));
        toast.success(`${integration.name} verified successfully!`);
      } else {
        setVerifyResults((prev) => ({
          ...prev,
          [integration.key]: { verified: false, message: testData.message || testData.error || 'Verification failed' },
        }));
        toast.error(`${integration.name} verification failed: ${testData.message || testData.error || 'Invalid credentials'}`);
      }

      await refreshIntegrations();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to save integration');
    } finally {
      setSavingKey(null);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="w-6 h-6 animate-spin text-orange-400" />
      </div>
    );
  }

  return (
    <div>
      {crmOnly && (
        <div className="mb-5 rounded-xl border border-orange-500/20 bg-orange-500/[0.05] p-4">
          <h2 className="text-sm font-semibold text-white">Connect your CRM first</h2>
          <p className="mt-1 text-xs leading-relaxed text-zinc-400">
            Choose the CRM or customer-support system your business already uses. Once PARWA verifies the connection, it will analyse your setup and show the integrations your team may need.
          </p>
        </div>
      )}
      {/* Search */}
      <div className="relative mb-4">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-zinc-500" />
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search integrations..."
          className="w-full pl-9 pr-4 py-2.5 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
        />
        {searchQuery && (
          <button
            onClick={() => setSearchQuery('')}
            className="absolute right-3 top-1/2 -translate-y-1/2 text-[11px] text-zinc-500 hover:text-zinc-300"
          >
            Clear
          </button>
        )}
      </div>

      {/* Category tabs */}
      <div className="flex flex-wrap gap-2 mb-6">
        <button
          onClick={() => setSelectedCategory('all')}
          className={cn(
            'px-3 py-1.5 rounded-lg text-xs font-medium transition-colors',
            selectedCategory === 'all'
              ? 'bg-orange-500/20 text-orange-400 border border-orange-500/30'
              : 'bg-white/[0.03] text-zinc-400 border border-white/[0.06] hover:bg-white/[0.06]'
          )}
        >
          All
        </button>
        {Object.entries(CATEGORY_META)
          .filter(([cat]) => !crmOnly || cat === 'crm' || cat === 'helpdesk')
          .map(([cat, meta]) => (
          <button
            key={cat}
            onClick={() => setSelectedCategory(cat as IntegrationCategory)}
            className={cn(
              'px-3 py-1.5 rounded-lg text-xs font-medium transition-colors flex items-center gap-1.5',
              selectedCategory === cat
                ? 'bg-orange-500/20 text-orange-400 border border-orange-500/30'
                : 'bg-white/[0.03] text-zinc-400 border border-white/[0.06] hover:bg-white/[0.06]'
            )}
          >
            <span>{CATEGORY_ICONS[cat as IntegrationCategory]}</span>
            {meta.label}
          </button>
        ))}
      </div>

      {/* Integration list grouped by category */}
      <div className="space-y-6 mb-6">
        {grouped.length === 0 && (
          <p className="text-sm text-zinc-500 text-center py-8">
            No integrations match &ldquo;{searchQuery}&rdquo;.
          </p>
        )}
        {grouped.map(([category, integrations]) => (
          <div key={category}>
            <h3 className="text-xs text-zinc-600 uppercase tracking-wider font-medium mb-3">
              {CATEGORY_ICONS[category as IntegrationCategory]} {CATEGORY_META[category as IntegrationCategory]?.label || category}
            </h3>
            <div className="space-y-2">
              {integrations.map((integration) => {
                const existing = getExistingStatus(integration.key);
                const isExpanded = expandedIntegration === integration.key;
                const verifyResult = verifyResults[integration.key];
                const isSaving = savingKey === integration.key;
                const values = credentialValues[integration.key] || {};
                const oauthSystem = getSuperglueSystem(integration.key);
                const useSuperglueOAuth = oauthSystem?.auth_type === 'oauth'
                  && oauthSystem.connection_supported !== false
                  && integration.authSchema.type === 'oauth2';
                const oauthUnsupported = integration.authSchema.type === 'oauth2' && !useSuperglueOAuth;
                const existingIsVerified = Boolean(existing && (existing.is_verified === true || existing.status === 'verified'));

                return (
                  <div
                    key={integration.key}
                    data-testid={`integration-card-${integration.key}`}
                    className={cn(
                      'rounded-xl border overflow-hidden transition-all duration-200',
                      existingIsVerified
                        ? 'border-emerald-500/20 bg-emerald-500/[0.02] hover:border-emerald-500/30'
                        : existing
                        ? 'border-amber-500/20 bg-amber-500/[0.02] hover:border-amber-500/30'
                        : 'border-white/[0.06] bg-white/[0.02] hover:border-white/[0.12] hover:bg-white/[0.03]'
                    )}
                  >
                    {/* Header row */}
                    <button
                      onClick={() => setExpandedIntegration(isExpanded ? null : integration.key)}
                      className="w-full flex items-center justify-between px-4 py-3.5 hover:bg-white/[0.02] transition-colors group"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <span className="text-xl transition-transform group-hover:scale-110">{CATEGORY_ICONS[integration.category]}</span>
                        <div className="min-w-0 text-left">
                          <p className="text-sm font-medium text-white truncate">{integration.name}</p>
                          <p className="text-[10px] text-zinc-600 truncate">{integration.description}</p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        {/* Status badge */}
                        {existingIsVerified && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 flex items-center gap-1">
                            <CheckCircle2 className="w-3 h-3" /> Verified
                          </span>
                        )}
                        {existing && existing.status === 'connected' && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-white/[0.05] text-zinc-300 border border-white/[0.08]">Connected</span>
                        )}
                        {existing && !existingIsVerified && existing.status !== 'connected' && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/20 flex items-center gap-1">
                            <AlertTriangle className="w-3 h-3" />
                            {existing.status === 'error' ? 'Needs attention' : 'Pending verification'}
                          </span>
                        )}
                        {isExpanded ? <ChevronUp className="w-4 h-4 text-zinc-500 transition-transform" /> : <ChevronDown className="w-4 h-4 text-zinc-500 transition-transform group-hover:text-zinc-400" />}
                      </div>
                    </button>

                    {/* Expanded credential form */}
                    {isExpanded && (
                      <div className="px-4 pb-4 pt-2 border-t border-white/[0.04] space-y-3">
                        {oauthUnsupported ? (
                          <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 p-3 space-y-1">
                            <p className="text-xs font-medium text-amber-300">OAuth connection is not available yet</p>
                            <p className="text-xs text-zinc-400">
                              This provider needs a complete authorization and token-refresh flow. Use a provider API token through a supported connector, or add it as a custom REST provider.
                            </p>
                          </div>
                        ) : useSuperglueOAuth ? (
                          <>
                            <div className="rounded-lg border border-violet-500/20 bg-violet-500/5 p-3 space-y-1">
                              <p className="text-xs font-medium text-violet-300">Secure authorization</p>
                              <p className="text-xs text-zinc-400">PARWA will open {integration.name} so you can approve access. You do not need to copy an access token.</p>
                            </div>
                            {oauthSystem?.auth_schema?.map((field) => (
                              <div key={field.key}>
                                <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
                                  {field.label} {field.required && <span className="text-red-400">*</span>}
                                </label>
                                <input
                                  type={field.type === 'password' ? 'password' : 'text'}
                                  value={values[field.key] || ''}
                                  onChange={(e) => handleFieldChange(integration.key, field.key, e.target.value)}
                                  placeholder={field.placeholder || ''}
                                  className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
                                />
                              </div>
                            ))}
                            <button
                              onClick={() => oauthSystem && handleSuperglueOAuthConnect(integration, oauthSystem)}
                              disabled={isSaving || Boolean(oauthSystem?.auth_schema?.some((field) => field.required && !values[field.key]?.trim()))}
                              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-violet-500/20 text-violet-300 text-xs font-medium border border-violet-500/30 hover:bg-violet-500/30 transition-colors disabled:opacity-50"
                            >
                              {isSaving ? <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Authorizing...</> : <><ShieldCheck className="w-3.5 h-3.5" /> Connect with {integration.name}</>}
                            </button>
                          </>
                        ) : integration.authSchema.fields.map((field: AuthField) => (
                          <div key={field.name}>
                            <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
                              {field.label} {field.required && <span className="text-red-400">*</span>}
                            </label>
                            <input
                              type={field.type === 'password' ? 'password' : 'text'}
                              value={values[field.name] || ''}
                              onChange={(e) => handleFieldChange(integration.key, field.name, e.target.value)}
                              placeholder={field.placeholder || ''}
                              className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
                            />
                          </div>
                        ))}

                        {/* Verify result message */}
                        {verifyResult && (
                          <div className={cn(
                            'rounded-lg px-3 py-2 text-xs',
                            verifyResult.verified
                              ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                              : 'bg-red-500/10 text-red-400 border border-red-500/20'
                          )}>
                            {verifyResult.verified ? '✓ ' : '✗ '}{verifyResult.message}
                          </div>
                        )}

                        {!useSuperglueOAuth && !oauthUnsupported && (
                          <button
                            onClick={() => handleSaveAndVerify(integration)}
                            disabled={isSaving}
                            className="flex items-center gap-2 px-4 py-2 rounded-lg bg-orange-500/20 text-orange-400 text-xs font-medium border border-orange-500/30 hover:bg-orange-500/30 transition-colors disabled:opacity-50"
                          >
                            {isSaving ? (
                              <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Saving...</>
                            ) : (
                              <><ShieldCheck className="w-3.5 h-3.5" /> Save & Verify</>
                            )}
                          </button>
                        )}

                        {existing && (
                          <button
                            type="button"
                            onClick={() => handleDisconnectIntegration(existing)}
                            disabled={disconnectingId === existing.id}
                            className="px-4 py-2 rounded-lg border border-red-500/20 text-red-300 text-xs disabled:opacity-50"
                          >
                            {disconnectingId === existing.id ? 'Disconnecting...' : 'Disconnect'}
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>


      {/* Extra Superglue providers are searchable here alongside PARWA's native catalogue. */}
      {superglueCatalog.filter((system) => {
        const nativeKeys = new Set(INTEGRATION_CATALOG.map((item) => item.key));
        const normalizedId = system.id.toLowerCase().replace(/-/g, '_');
        const category = system.category.toLowerCase();
        const categoryKey = category.includes('crm') ? 'crm'
          : category.includes('e-commerce') || category.includes('ecommerce') ? 'ecommerce'
          : category.includes('helpdesk') || category.includes('support') ? 'helpdesk'
          : category.includes('email') || category.includes('communication') ? 'communication'
          : category.includes('payment') ? 'payments'
          : category.includes('shipping') ? 'shipping'
          : category.includes('analytics') || category.includes('warehouse') ? 'analytics'
          : category.includes('dev') || category.includes('project') ? 'dev_tools'
          : category.includes('productivity') ? 'productivity' : 'custom';
        const matchesCategory = selectedCategory === 'all' || selectedCategory === categoryKey;
        const query = searchQuery.trim().toLowerCase();
        const matchesQuery = !query || system.name.toLowerCase().includes(query) || category.includes(query);
        return system.id !== 'custom' && !nativeKeys.has(system.id) && !nativeKeys.has(normalizedId)
          && matchesCategory && matchesQuery && (!crmOnly || (
            ['crm', 'helpdesk'].includes(categoryKey)
            && system.connection_supported !== false
            && system.auth_type !== 'oauth'
          ));
      }).length > 0 && (
        <div className="space-y-3 mb-6">
          <h3 className="text-xs text-zinc-600 uppercase tracking-wider font-medium">Additional integrations</h3>
          <div className="space-y-2">
            {superglueCatalog.filter((system) => {
              const nativeKeys = new Set(INTEGRATION_CATALOG.map((item) => item.key));
              const normalizedId = system.id.toLowerCase().replace(/-/g, '_');
              const category = system.category.toLowerCase();
              const categoryKey = category.includes('crm') ? 'crm'
                : category.includes('e-commerce') || category.includes('ecommerce') ? 'ecommerce'
                : category.includes('helpdesk') || category.includes('support') ? 'helpdesk'
                : category.includes('email') || category.includes('communication') ? 'communication'
                : category.includes('payment') ? 'payments'
                : category.includes('shipping') ? 'shipping'
                : category.includes('analytics') || category.includes('warehouse') ? 'analytics'
                : category.includes('dev') || category.includes('project') ? 'dev_tools'
                : category.includes('productivity') ? 'productivity' : 'custom';
              const matchesCategory = selectedCategory === 'all' || selectedCategory === categoryKey;
              const query = searchQuery.trim().toLowerCase();
              const matchesQuery = !query || system.name.toLowerCase().includes(query) || category.includes(query);
              return system.id !== 'custom' && !nativeKeys.has(system.id) && !nativeKeys.has(normalizedId)
                && matchesCategory && matchesQuery && (!crmOnly || (
            ['crm', 'helpdesk'].includes(categoryKey)
            && system.connection_supported !== false
            && system.auth_type !== 'oauth'
          ));
            }).map((system) => {
              const key = `superglue:${system.id}`;
              const isExpanded = expandedIntegration === key;
              const existing = getExistingStatus(system.id);
              const fields = system.auth_schema?.length ? system.auth_schema
                : system.auth_type === 'api_key'
                  ? [{ key: 'api_key', label: 'API Key', type: 'password', required: true }]
                  : [];
              const values = credentialValues[system.id] || {};
              const verifyResult = verifyResults[system.id];
              return (
                <div key={system.id} data-testid={`integration-card-${system.id}`} className="rounded-xl border border-white/[0.06] bg-white/[0.02] overflow-hidden">
                  <button type="button" onClick={() => setExpandedIntegration(isExpanded ? null : key)} className="w-full flex items-center justify-between px-4 py-3.5 text-left hover:bg-white/[0.02]">
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="text-xl">{system.icon || '🔌'}</span>
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-white">{system.name}</p>
                        <p className="text-[10px] text-zinc-500">{system.category}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {existing && <span className={`text-[10px] ${existing.is_verified === true ? 'text-emerald-400' : 'text-amber-400'}`}>{existing.is_verified === true ? 'Verified' : existing.status === 'error' ? 'Needs attention' : existing.status === 'disconnected' ? 'Disconnected' : 'Connected — verify'}</span>}
                      {isExpanded ? <ChevronUp className="w-4 h-4 text-zinc-500" /> : <ChevronDown className="w-4 h-4 text-zinc-500" />}
                    </div>
                  </button>
                  {isExpanded && (
                    <div className="px-4 pb-4 pt-3 border-t border-white/[0.04] space-y-3">
                      {system.auth_type === 'oauth' && <p className="text-xs text-zinc-400">Secure authorization: PARWA will open {system.name} so you can approve access.</p>}
                      {system.auth_type === 'database' && (
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          {([
                            ['db_host', 'Database host', 'db.example.com'],
                            ['db_port', 'Port', system.db_type === 'mongodb' ? '27017' : system.db_type === 'sqlserver' ? '1433' : system.db_type === 'mysql' ? '3306' : '5432'],
                            ['db_name', 'Database name', 'customer_support'],
                            ['db_username', 'Read-only username', 'parwa_readonly'],
                            ['db_password', 'Password', ''],
                          ] as const).map(([field, label, placeholder]) => (
                            <div key={field}>
                              <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">{label}</label>
                              <input type={field === 'db_password' ? 'password' : 'text'} value={values[field] || ''} onChange={(event) => handleFieldChange(system.id, field, event.target.value)} placeholder={placeholder} className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white" />
                            </div>
                          ))}
                        </div>
                      )}
                      {fields.map((field) => (
                        <div key={field.key}>
                          <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">{field.label} {field.required && <span className="text-red-400">*</span>}</label>
                          <input type={field.type === 'password' ? 'password' : 'text'} value={values[field.key] || ''} onChange={(event) => handleFieldChange(system.id, field.key, event.target.value)} placeholder={field.placeholder || ''} className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white" />
                        </div>
                      ))}
                      {(!system.connection_supported || system.auth_type === 'oauth' || (system.auth_type === 'database' && !['postgres', 'postgresql', 'mongodb', 'sqlserver'].includes(system.db_type || ''))) && (
                        <p className="text-xs text-amber-300" role="status">
                          {system.unsupported_reason || "This connection method is not supported by the current service configuration."}
                        </p>
                      )}
                      {verifyResult && <p className={verifyResult.verified ? 'text-xs text-emerald-400' : 'text-xs text-red-400'}>{verifyResult.message}</p>}
                      {existing && <p className="text-[11px] text-zinc-500">Enter fresh credentials to update this saved connection and verify it again.</p>}
                      <div className="flex flex-wrap gap-2">
                        <button type="button" onClick={() => handleSuperglueCatalogConnect(system)} disabled={system.connection_supported === false || system.auth_type === 'oauth' || (system.auth_type === 'database' && !['postgres', 'postgresql', 'mongodb', 'sqlserver'].includes(system.db_type || '')) || Boolean(savingKey === system.id) || Boolean(fields.some((field) => field.required && !values[field.key]?.trim()))} className="flex items-center gap-2 px-4 py-2 rounded-lg bg-violet-500/20 text-violet-300 text-xs font-medium border border-violet-500/30 disabled:opacity-50">
                          {savingKey === system.id ? <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Saving...</> : (system.connection_supported === false || system.auth_type === 'oauth' || (system.auth_type === 'database' && !['postgres', 'postgresql', 'mongodb', 'sqlserver'].includes(system.db_type || ''))) ? "Not available" : <><ShieldCheck className="w-3.5 h-3.5" /> {existing ? (['active', 'verified', 'connected'].includes(existing.status) ? 'Update & Verify' : 'Reconnect & Verify') : 'Connect & Verify'}</>}
                        </button>
                        {existing && <button type="button" onClick={() => handleDisconnectIntegration(existing)} disabled={disconnectingId === existing.id} className="px-4 py-2 rounded-lg border border-red-500/20 text-red-300 text-xs disabled:opacity-50">{disconnectingId === existing.id ? 'Disconnecting...' : 'Disconnect'}</button>}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Providers added by the customer through Superglue */}
      {existingIntegrations.filter((item) => {
        const key = item.type || item.integration_type || '';
        return key.startsWith('custom-') && (!crmOnly || item.is_crm === true);
      }).length > 0 && (
        <div className="space-y-2 mb-6">
          <h3 className="text-xs text-zinc-600 uppercase tracking-wider font-medium">Other connected providers</h3>
          {existingIntegrations.filter((item) => {
            const key = item.type || item.integration_type || '';
            return key.startsWith('custom-') && (!crmOnly || item.is_crm === true);
          }).map((item) => {
            const systemId = item.type || item.integration_type || item.id;
            const verified = item.is_verified === true || item.status === 'verified';
            return (
              <div key={systemId} className="flex items-center justify-between rounded-xl border border-white/[0.08] bg-white/[0.02] px-4 py-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-white truncate">{item.name || systemId}</p>
                  <p className="text-[10px] text-zinc-500">{systemId.replace(/^custom-/, '').replace(/-/g, ' ')}</p>
                </div>
                <div className="flex items-center gap-3 shrink-0">
                  <span className={cn('text-[10px]', verified ? 'text-emerald-400' : 'text-amber-400')}>
                    {verified ? 'Verified' : item.status === 'error' ? 'Needs attention' : 'Pending verification'}
                  </span>
                  <button
                    onClick={() => handleDisconnectCustom(item)}
                    disabled={disconnectingId === systemId}
                    className="text-xs text-zinc-400 hover:text-red-400 disabled:opacity-50"
                  >
                    {disconnectingId === systemId ? 'Disconnecting...' : 'Disconnect'}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {!crmOnly && (
      <>
      {/* Add Custom Integration button */}
      <div className="mb-6">
        <button
          onClick={() => setShowCustomForm(!showCustomForm)}
          className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white/[0.03] border border-dashed border-white/[0.12] text-sm text-zinc-400 hover:text-white hover:bg-white/[0.06] transition-colors w-full justify-center"
        >
          <Plus className="w-4 h-4" />
          {showCustomForm ? 'Cancel custom provider' : 'Add a custom provider'}
        </button>
      </div>

      {/* Custom Integration Form */}
      {showCustomForm && (
        <div className="mb-6 rounded-xl bg-white/[0.02] border border-orange-500/15 p-5">
          <h3 className="text-sm font-semibold text-white mb-2">Add another provider</h3>
          <p className="text-xs text-zinc-500 mb-4">PARWA can help identify the provider's connection details and verifies the account before marking it connected.</p>
          <CustomIntegrationForm
            initialName={focusName || ''}
            initialCategory={focusCategory || ''}
            initialUseCase={focusGuidance || ''}
            onSaved={(newIntegration) => {
              setExistingIntegrations((prev) => [
                ...prev.filter((item) => (item.type || item.integration_type) !== newIntegration.integration_type),
                newIntegration,
              ]);
              setShowCustomForm(false);
              toast.success(newIntegration.status === 'verified' ? 'Custom provider connected and verified' : 'Custom provider saved; verification is still needed.');
            }}
          />
        </div>
      )}
      </>
      )}
    </div>
  );
}