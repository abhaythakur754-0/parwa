'use client';

import React, { useState } from 'react';
import { Loader2, ShieldCheck, Sparkles } from 'lucide-react';
import toast from 'react-hot-toast';

interface CustomIntegrationFormProps {
  onSaved: (integration: { id: string; integration_type: string; name: string | null; status: string }) => void;
  initialName?: string;
  initialCategory?: string;
  initialUseCase?: string;
}

// Unified credential-field shape: manual auth types identify fields by
// `name`, Superglue-discovered schemas use `key`. Both may set `required`.
interface CredentialField {
  name?: string;
  key?: string;
  label: string;
  type: string;
  required?: boolean;
  placeholder?: string;
}

const fieldId = (f: CredentialField): string => f.name || f.key || '';

const AUTH_TYPES: { value: string; label: string; fields: CredentialField[] }[] = [
  { value: 'bearer', label: 'Bearer Token', fields: [{ name: 'api_key', label: 'API Key / Token', type: 'password', required: true }] },
  { value: 'api_key_header', label: 'API Key (Header)', fields: [{ name: 'header_name', label: 'Header Name', type: 'text' }, { name: 'api_key', label: 'API Key', type: 'password', required: true }] },
  { value: 'api_key_query', label: 'API Key (Query Param)', fields: [{ name: 'param_name', label: 'Param Name', type: 'text' }, { name: 'api_key', label: 'API Key', type: 'password', required: true }] },
  { value: 'basic_auth', label: 'Basic Auth', fields: [{ name: 'username', label: 'Username', type: 'text', required: true }, { name: 'password', label: 'Password', type: 'password', required: true }] },
];

export function CustomIntegrationForm({ onSaved, initialName = '', initialCategory = '', initialUseCase = '' }: CustomIntegrationFormProps) {
  const [categoryName, setCategoryName] = useState(initialCategory);
  const [integrationName, setIntegrationName] = useState(initialName);
  const [baseUrl, setBaseUrl] = useState('');
  const [authType, setAuthType] = useState('bearer');
  const [credentials, setCredentials] = useState<Record<string, string>>({});
  const [testUrl, setTestUrl] = useState('');
  const [useCase, setUseCase] = useState(initialUseCase);
  const [saving, setSaving] = useState(false);
  const [askingSuperglue, setAskingSuperglue] = useState(false);
  const [superglueFields, setSuperglueFields] = useState<CredentialField[]>([]);

  React.useEffect(() => {
    if (initialName) setIntegrationName(initialName);
    if (initialCategory) setCategoryName(initialCategory);
    if (initialUseCase) setUseCase(initialUseCase);
  }, [initialName, initialCategory, initialUseCase]);

  // If Superglue returned fields, use those. Otherwise use the selected auth type's fields.
  const selectedAuthType = AUTH_TYPES.find(a => a.value === authType) || AUTH_TYPES[0];
  const activeFields = superglueFields.length > 0 ? superglueFields : selectedAuthType.fields;

  const handleFieldChange = (name: string, value: string) => {
    setCredentials((prev) => ({ ...prev, [name]: value }));
  };

  // ── Ask Superglue for auth schema ────────────────────────────────────
  // When user types a platform name, we ask Superglue "What auth does this
  // need?" instead of making the user manually pick auth type + fields.
  const handleAskSuperglue = async () => {
    if (!integrationName.trim()) {
      toast.error('Please enter the integration name first');
      return;
    }
    setAskingSuperglue(true);
    try {
      const res = await fetch('/api/superglue/discover-auth', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          platform_name: integrationName,
          platform_type: 'integration',
        }),
      });
      const data = await res.json();

      // The backend labels its generic credential form as a fallback. It is not
      // a provider-specific schema, so keep the auth selector visible.
      if (
        data.success
        && Array.isArray(data.fields)
        && data.fields.length > 0
        && data.discovery_source !== 'parwa_fallback'
      ) {
        const credentialFields = data.fields.filter((field: CredentialField) => fieldId(field) !== 'base_url');
        setSuperglueFields(credentialFields);
        const discoveredBaseUrl = data.url_hint || data.fields.find((field: CredentialField) => fieldId(field) === 'base_url')?.placeholder;
        if (discoveredBaseUrl && !baseUrl) setBaseUrl(discoveredBaseUrl);
        if (data.auth_type && AUTH_TYPES.some((type) => type.value === data.auth_type)) setAuthType(data.auth_type);
        toast.success(`Connection details found for "${integrationName}"`);
      } else {
        setSuperglueFields([]);
        if (data.discovery_source === 'parwa_fallback') {
          toast(`No provider-specific authentication details were found for "${integrationName}" — choose the authentication type manually`, { icon: 'ℹ️' });
        } else {
          toast(`Automatic setup details weren't found for "${integrationName}" — enter the connection details manually`, { icon: 'ℹ️' });
        }
      }
    } catch {
      setSuperglueFields([]);
      toast.error('Could not look up connection details. You can enter them manually.');
    } finally {
      setAskingSuperglue(false);
    }
  };

  const handleSave = async () => {
    if (!categoryName.trim()) { toast.error('Please enter a category name'); return; }
    if (!integrationName.trim()) { toast.error('Please enter an integration name'); return; }
    if (!baseUrl.trim()) { toast.error('Please enter a base URL'); return; }
    if (!testUrl.trim()) { toast.error('Please enter an authenticated test endpoint'); return; }
    try {
      const parsedTestUrl = new URL(testUrl);
      if (parsedTestUrl.protocol !== 'https:') throw new Error('HTTPS is required');
    } catch {
      toast.error('The test endpoint must be a valid HTTPS URL');
      return;
    }

    const requiredFields = activeFields.filter(f => f.required && !fieldId(f).startsWith('header') && !fieldId(f).startsWith('param'));
    const missing = requiredFields.filter(f => !credentials[fieldId(f)]?.trim());
    if (missing.length > 0) { toast.error(`Please fill in: ${missing.map(f => f.label).join(', ')}`); return; }

    setSaving(true);
    try {
      const slug = (value: string) => value.toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
      const systemId = `custom-${slug(categoryName)}-${slug(integrationName)}`.slice(0, 100);
      const res = await fetch('/api/superglue/systems', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          system_id: systemId,
          name: integrationName,
          url: baseUrl,
          credentials,
          icon: '🔌',
          metadata: {
            custom_provider: true,
            category: categoryName,
            is_crm: /crm|help.?desk|customer.?support|ticket/i.test(categoryName),
            auth_type: authType,
            test_url: testUrl,
          },
          specific_instructions: useCase.trim() || `Customer-care integration in the ${categoryName} category. Use only supported provider API operations and respect PARWA's read/write safety rules.`,
        }),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || err.message || 'Failed to save the custom provider');
      }

      const created = await res.json();
      const testRes = await fetch(`/api/superglue/systems/${encodeURIComponent(created.id)}/test`, {
        method: 'POST',
        credentials: 'include',
      });
      const testData = await testRes.json().catch(() => ({}));
      const verified = Boolean(testRes.ok && testData.works === true);

      if (verified) {
        toast.success(`${integrationName} connected and verified`);
      } else {
        toast.error(`${integrationName} was saved but could not be verified: ${testData.message || 'Check the credentials and authenticated test endpoint.'}`);
      }

      onSaved({
        id: created.id,
        integration_type: created.id,
        name: created.name,
        status: verified ? 'verified' : 'error',
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to save integration');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Category name */}
      <div>
        <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
          Category Name (e.g., HR Tools, Accounting, Legal)
        </label>
        <input
          type="text"
          value={categoryName}
          onChange={(e) => setCategoryName(e.target.value)}
          placeholder="e.g., HR Tools"
          maxLength={50}
          className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
        />
      </div>

      {/* Integration name */}
      <div>
        <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
          Integration Name
        </label>
        <input
          type="text"
          value={integrationName}
          onChange={(e) => { setIntegrationName(e.target.value); setSuperglueFields([]); }}
          placeholder="e.g., Zoho Inventory, Paddle, Chargebee"
          maxLength={100}
          className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
        />
      </div>

      {/* Ask Superglue button — the key new feature */}
      <button
        type="button"
        onClick={handleAskSuperglue}
        disabled={askingSuperglue || !integrationName.trim()}
        className="flex items-center gap-2 w-full px-4 py-2.5 rounded-lg bg-purple-500/20 text-purple-400 text-sm font-medium border border-purple-500/30 hover:bg-purple-500/30 transition-colors disabled:opacity-50"
      >
        {askingSuperglue ? (
          <><Loader2 className="w-4 h-4 animate-spin" /> Looking up connection details...</>
        ) : (
          <><Sparkles className="w-4 h-4" /> Find connection details</>
        )}
      </button>
      <p className="text-[10px] text-zinc-500 -mt-2">
        PARWA checks for known connection details; providers without a specific schema can use manual authentication settings.
      </p>

      {/* Show Superglue-discovered fields if available */}
      {superglueFields.length > 0 && (
        <div className="rounded-lg border border-purple-500/20 bg-purple-500/5 p-3 space-y-2">
          <p className="text-xs text-purple-300 font-medium">Connection details found:</p>
          {superglueFields.map((field) => (
            <div key={fieldId(field)}>
              <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
                {field.label} {field.required && <span className="text-red-400">*</span>}
              </label>
              <input
                type={field.type === 'password' ? 'password' : 'text'}
                value={credentials[fieldId(field)] || ''}
                onChange={(e) => handleFieldChange(fieldId(field), e.target.value)}
                placeholder={field.placeholder || field.label}
                maxLength={255}
                className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
              />
            </div>
          ))}
        </div>
      )}

      {/* What PARWA should use this provider for */}
      <div>
        <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
          What should PARWA use this provider for? (optional)
        </label>
        <textarea
          value={useCase}
          onChange={(e) => setUseCase(e.target.value)}
          placeholder="e.g., Read customer profiles and order status for support requests"
          rows={2}
          maxLength={500}
          className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
        />
      </div>

      {/* Base URL */}
      <div>
        <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
          API Base URL
        </label>
        <input
          type="text"
          value={baseUrl}
          onChange={(e) => setBaseUrl(e.target.value)}
          placeholder="https://api.example.com/v1"
          maxLength={500}
          className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
        />
      </div>

      {/* Auth type selector — only show if Superglue didn't find fields */}
      {superglueFields.length === 0 && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
            Authentication Type
          </label>
          <select
            value={authType}
            onChange={(e) => { setAuthType(e.target.value); setCredentials({}); }}
            className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white focus:outline-none focus:border-orange-500/40 transition-colors"
          >
            {AUTH_TYPES.map(a => <option key={a.value} value={a.value} className="bg-[#2C2C31]">{a.label}</option>)}
          </select>

          {/* Dynamic credential fields based on auth type */}
          {activeFields.map((field) => (
            <div key={fieldId(field)} className="mt-3">
              <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
                {field.label}
              </label>
              <input
                type={field.type === 'password' ? 'password' : 'text'}
                value={credentials[fieldId(field)] || ''}
                onChange={(e) => handleFieldChange(fieldId(field), e.target.value)}
                placeholder={field.name === 'header_name' ? 'X-API-Key' : field.name === 'param_name' ? 'api_key' : 'Enter value...'}
                maxLength={255}
                className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
              />
            </div>
          ))}
        </div>
      )}

      {/* Authenticated provider-specific test URL */}
      <div>
        <label className="text-[10px] text-zinc-500 uppercase tracking-wider font-medium block mb-1">
          Authenticated test endpoint *
        </label>
        <input
          type="url"
          value={testUrl}
          onChange={(e) => setTestUrl(e.target.value)}
          placeholder="https://api.example.com/v1/me"
          maxLength={500}
          required
          className="w-full px-3 py-2 rounded-lg bg-white/[0.03] border border-white/[0.08] text-sm text-white placeholder:text-zinc-600 focus:outline-none focus:border-orange-500/40 transition-colors"
        />
        <p className="text-[10px] text-zinc-500 mt-1">Use a provider API endpoint that requires these credentials. PARWA will not treat a public API homepage as proof of connection.</p>
      </div>

      {/* Save & Verify button */}
      <button
        onClick={handleSave}
        disabled={saving || !testUrl.trim()}
        className="flex items-center gap-2 px-4 py-2.5 rounded-lg bg-orange-500/20 text-orange-400 text-sm font-medium border border-orange-500/30 hover:bg-orange-500/30 transition-colors disabled:opacity-50"
      >
        {saving ? <><Loader2 className="w-4 h-4 animate-spin" /> Saving...</> : <><ShieldCheck className="w-4 h-4" /> Save & Verify</>}
      </button>
    </div>
  );
}