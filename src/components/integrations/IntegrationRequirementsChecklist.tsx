'use client';
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { AlertTriangle, CheckCircle2, Loader2, RefreshCw } from 'lucide-react';
type AnswerStatus = 'already_provided_elsewhere' | 'available_not_connected' | 'not_sure' | 'not_available' | 'other';
interface Requirement {
  id: string; title: string; description?: string; why_needed?: string; category?: string; evidence?: string[];
  requirement_kind?: string; source_kind?: string; database_key?: string; database_type?: string;
  related_ticket_types?: string[]; alternatives?: string[]; priority?: string; confidence?: string;
  evidence_classification?: string; evidence_references?: string[]; integration_keys?: string[];
  data_entities?: string[]; required_fields?: string[]; access_mode?: string; data_freshness?: string;
  dependencies?: string[]; limitations?: string[];
  suggested_systems?: Array<{ key?: string; name: string; category?: string }>;
  linked_document_ids?: string[];
  linked_documents?: Array<{ id: string; filename: string }>;
  status: AnswerStatus | 'already_connected'; connection_verified_by_parwa: boolean;
  connection_state?: string; connection_evidence?: 'verified_integration' | 'schema_discovered' | null;
  customer_response?: { status?: AnswerStatus; source_system?: string; notes?: string };
}
interface KnowledgeDocument { id: string; filename: string; file_type?: string; created_at?: string | null; }
const ANSWERS: Array<{ value: AnswerStatus; label: string }> = [
  { value: 'already_provided_elsewhere', label: 'Already provided elsewhere' },
  { value: 'available_not_connected', label: 'Available, but not connected' },
  { value: 'not_sure', label: 'Not sure' },
  { value: 'not_available', label: 'Not available' },
  { value: 'other', label: 'Other' },
];
interface IntegrationRequirementsChecklistProps {
  onConnect?: (integrationKey: string, name?: string, category?: string, guidance?: string) => void;
  refreshKey?: string | number;
}
export function IntegrationRequirementsChecklist({ onConnect, refreshKey }: IntegrationRequirementsChecklistProps) {
  const [requirements, setRequirements] = useState<Requirement[]>([]);
  const [availableDocuments, setAvailableDocuments] = useState<KnowledgeDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [draftStatuses, setDraftStatuses] = useState<Record<string, AnswerStatus>>({});
  const [draftDocumentIds, setDraftDocumentIds] = useState<Record<string, string[]>>({});
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const response = await fetch('/api/integrations/requirements', { credentials: 'include' });
      if (!response.ok) throw new Error('Could not load information requirements (' + response.status + ').');
      const data = await response.json();
      setRequirements(Array.isArray(data.requirements) ? data.requirements : []);
      setAvailableDocuments(Array.isArray(data.available_documents) ? data.available_documents : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load requirements.');
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load, refreshKey]);
  const save = async (item: Requirement, status: AnswerStatus): Promise<boolean> => {
    setSavingId(item.id); setError('');
    const source = document.getElementById('requirement-source-' + item.id) as HTMLInputElement | null;
    const notes = document.getElementById('requirement-notes-' + item.id) as HTMLInputElement | null;
    try {
      const isKnowledgeRequirement = ['knowledge', 'document', 'policy'].includes(item.requirement_kind || '')
        || ['knowledge', 'document', 'policy'].includes(item.source_kind || '');
      const documentIds = draftDocumentIds[item.id] ?? item.linked_document_ids ?? [];
      const response = await fetch('/api/integrations/requirements/' + encodeURIComponent(item.id), {
        method: 'PATCH', credentials: 'include', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          status,
          source_system: source?.value || '',
          notes: notes?.value || '',
          ...(isKnowledgeRequirement ? { document_ids: documentIds } : {}),
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || 'Could not save your answer (' + response.status + ').');
      setRequirements((current) => current.map((row) => row.id === item.id ? data.requirement : row));
      setDraftStatuses((current) => { const next = { ...current }; delete next[item.id]; return next; });
      setDraftDocumentIds((current) => { const next = { ...current }; delete next[item.id]; return next; });
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save your answer.');
      return false;
    } finally { setSavingId(null); }
  };
  return (
    <Card className="border-zinc-800 bg-zinc-900/50">
      <CardHeader><div className="flex items-start justify-between gap-3"><div>
        <CardTitle className="text-lg text-white">Information your support team needs</CardTitle>
        <CardDescription className="mt-1 text-zinc-400">PARWA checks connected systems first. Tell us where remaining information lives so we avoid asking you to connect duplicates.</CardDescription>
      </div><Button variant="ghost" size="sm" onClick={() => void load()} disabled={loading}><RefreshCw className={'h-4 w-4 ' + (loading ? 'animate-spin' : '')} /></Button></div></CardHeader>
      <CardContent className="space-y-3">
        {error && <Alert variant="destructive"><AlertTriangle className="h-4 w-4" /><AlertDescription>{error}</AlertDescription></Alert>}
        {loading ? <div className="flex items-center gap-2 py-4 text-sm text-zinc-400"><Loader2 className="h-4 w-4 animate-spin" /> Loading requirements…</div>
        : requirements.length === 0 ? <p className="rounded-lg border border-dashed border-zinc-700 p-4 text-sm text-zinc-400">This analysis has not supplied field-level information requirements yet. Your integration recommendations remain available above. The checklist appears when the Analyzer returns these details.</p>
        : requirements.map((item) => {
          const answer = draftStatuses[item.id] || item.customer_response?.status || 'not_sure';
          const linkedDocumentIds = draftDocumentIds[item.id] ?? item.linked_document_ids ?? [];
          const isKnowledgeRequirement = ['knowledge', 'document', 'policy'].includes(item.requirement_kind || '')
            || ['knowledge', 'document', 'policy'].includes(item.source_kind || '');
          const connected = item.status === 'already_connected';
          const connectionLabels: Record<string, string> = {
            unverified: 'Connected — verification needed',
            pending: 'Connection pending verification',
            error: 'Connection test failed',
            schema_discovered_freshness_unconfirmed: 'Schema found — data freshness not verified',
            partial_schema: 'Some required data was found',
            provider_verified_data_unconfirmed: 'Provider connected — required data not verified',
            provider_verified_permissions_unconfirmed: 'Provider connected — required permissions not verified',
            provider_verified_knowledge_unconfirmed: 'Provider connected — knowledge content not verified',
            knowledge_documents_linked_unverified: 'Documents linked — content not verified',
          };
          const statusLabel = connected
            ? (item.connection_evidence === 'schema_discovered' ? 'Matching data structure found' : 'Verified by PARWA')
            : connectionLabels[item.connection_state || ''] || (ANSWERS.find((option) => option.value === item.status)?.label || 'Not sure');
          return <section key={item.id} className="space-y-3 rounded-lg border border-zinc-800 bg-zinc-950/50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-medium text-white">{item.title}</h3>
              <Badge variant="outline" className={connected ? 'border-emerald-800 text-emerald-300' : 'border-zinc-700 text-zinc-300'}>{connected && <CheckCircle2 className="mr-1 h-3 w-3" />}{statusLabel}</Badge>
            </div>
            {item.description && <p className="text-sm text-zinc-300">{item.description}</p>}
            {item.why_needed && <p className="text-xs text-zinc-500">Why it matters: {item.why_needed}</p>}
            {(item.requirement_kind || item.priority || item.confidence) && <p className="text-xs text-zinc-500">{[item.requirement_kind, item.priority && 'Priority: ' + item.priority, item.confidence && 'Confidence: ' + item.confidence].filter(Boolean).join(' · ')}</p>}
            {item.evidence_classification && <p className="text-xs text-zinc-500">Evidence type: {item.evidence_classification.replaceAll('_', ' ')}</p>}
            {item.evidence?.length ? <p className="text-xs text-zinc-500">Evidence: {item.evidence.join(' · ')}</p> : null}
            {item.evidence_references?.length ? <p className="text-xs text-zinc-500">Evidence references: {item.evidence_references.join(', ')}</p> : null}
            {item.data_entities?.length ? <p className="text-xs text-zinc-400">Data needed: {item.data_entities.join(', ')}</p> : null}
            {item.required_fields?.length ? <p className="text-xs text-zinc-400">Required fields: {item.required_fields.join(', ')}</p> : null}
            {(item.database_type || item.database_key) && <p className="text-xs text-zinc-400">Database: {[item.database_type, item.database_key].filter(Boolean).join(' · ')}</p>}
            {(item.access_mode || item.data_freshness) && <p className="text-xs text-zinc-500">Access: {item.access_mode || 'not specified'} · Freshness: {item.data_freshness || 'not specified'}</p>}
            {item.related_ticket_types?.length ? <p className="text-xs text-zinc-500">Related ticket types: {item.related_ticket_types.join(', ')}</p> : null}
            {item.dependencies?.length ? <p className="text-xs text-zinc-500">Depends on: {item.dependencies.join(', ')}</p> : null}
            {item.alternatives?.length ? <p className="text-xs text-zinc-500">Alternative sources: {item.alternatives.join(', ')}</p> : null}
            {item.limitations?.length ? <p className="text-xs text-amber-400">Analysis limitations: {item.limitations.join(' · ')}</p> : null}
            {item.suggested_systems?.length ? <p className="text-xs text-zinc-500">Possible sources: {item.suggested_systems.map((system) => system.name).join(', ')}</p> : null}
            {isKnowledgeRequirement && !connected && (
              <div className="space-y-2 rounded-md border border-zinc-800 bg-zinc-900/40 p-3">
                <p className="text-xs font-medium text-zinc-300">Link uploaded knowledge documents (optional)</p>
                {availableDocuments.length > 0 ? availableDocuments.map((document) => (
                  <label key={document.id} className="flex items-center gap-2 text-xs text-zinc-300">
                    <input
                      type="checkbox"
                      aria-label={`Link ${document.filename} to ${item.title}`}
                      checked={linkedDocumentIds.includes(document.id)}
                      disabled={savingId === item.id}
                      onChange={(event) => setDraftDocumentIds((current) => ({
                        ...current,
                        [item.id]: event.target.checked
                          ? [...linkedDocumentIds, document.id]
                          : linkedDocumentIds.filter((id) => id !== document.id),
                      }))}
                    />
                    <span>{document.filename}</span>
                  </label>
                )) : (
                  <p className="text-xs text-zinc-500">
                    No completed knowledge documents are available. Upload documents in the <a href="/dashboard/knowledge" className="text-orange-300 underline">Knowledge Base</a> first.
                  </p>
                )}
                {item.linked_documents?.length ? (
                  <p className="text-xs text-zinc-500">Currently linked: {item.linked_documents.map((document) => document.filename).join(', ')}</p>
                ) : null}
                <p className="text-[11px] text-amber-400">Linking a document does not automatically verify that its contents satisfy this requirement.</p>
              </div>
            )}
            {answer === 'available_not_connected' && onConnect && (
              <Button variant="outline" size="sm" onClick={async () => {
                const source = item.suggested_systems?.[0];
                const integrationKey = source?.key || item.integration_keys?.[0] || source?.name || item.title;
                const saved = await save(item, answer);
                if (saved) {
                  onConnect(
                    integrationKey,
                    source?.name || integrationKey,
                    source?.category || item.category,
                    [item.why_needed, item.description, item.required_fields?.length ? 'Required fields: ' + item.required_fields.join(', ') : ''].filter(Boolean).join('\n'),
                  );
                }
              }}>
                Connect this source
              </Button>
            )}
            {!connected && <>
              <div className="grid gap-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] md:items-end">
                <label className="block text-xs text-zinc-400">Where does this information stand?
                  <select aria-label={'Status for ' + item.title} value={answer} disabled={savingId === item.id}
                    onChange={(event) => setDraftStatuses((current) => ({ ...current, [item.id]: event.target.value as AnswerStatus }))}
                    className="mt-1 w-full rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white">
                    {ANSWERS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                  </select>
                </label>
                <label className="block text-xs text-zinc-400">System or location (optional)
                  <input id={'requirement-source-' + item.id} defaultValue={item.customer_response?.source_system || ''} maxLength={160}
                    placeholder="e.g. ERP, internal database, shared drive" className="mt-1 w-full rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white" />
                </label>
                <Button size="sm" onClick={() => void save(item, answer)} disabled={savingId === item.id}>
                  {savingId === item.id ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Save'}
                </Button>
              </div>
              <label className="block text-xs text-zinc-400">Extra context (optional)
                <input id={'requirement-notes-' + item.id} defaultValue={item.customer_response?.notes || ''} maxLength={1000}
                  placeholder="Add a short note for your integration setup" className="mt-1 w-full rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white" />
              </label>
            </>}
          </section>;
        })}
      </CardContent>
    </Card>
  );
}
