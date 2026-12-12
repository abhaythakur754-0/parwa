'use client';

/**
 * /dashboard/integrations — one recommendations area and one provider catalogue.
 * The CRM Analyzer recommends what the company needs; PARWA owns connection status.
 */

import React, { useCallback, useState } from 'react';
import { IntegrationStep } from '@/components/onboarding/IntegrationStep';
import { CRMAnalyzerCard } from '@/components/integrations/CRMAnalyzerCard';
import { useAuth } from '@/hooks/useAuth';

export default function IntegrationsPage() {
  const [focusKey, setFocusKey] = useState<string>('');
  const [focusName, setFocusName] = useState<string>('');
  const [focusCategory, setFocusCategory] = useState<string>('');
  const [focusGuidance, setFocusGuidance] = useState<string>('');
  const [hasConnectedCrm, setHasConnectedCrm] = useState(false);
  const [connectionsLoaded, setConnectionsLoaded] = useState(false);
  const [analysisReady, setAnalysisReady] = useState(false);
  const { user } = useAuth();

  const handleConnectionsChanged = useCallback((connections: Array<{
    type?: string;
    integration_type?: string;
    status: string;
    is_crm?: boolean;
    is_verified?: boolean;
  }>) => {
    const connectedCrm = connections.some((connection) =>
      connection.is_crm === true && connection.is_verified === true
    );
    setHasConnectedCrm(connectedCrm);
    if (!connectedCrm) setAnalysisReady(false);
    setConnectionsLoaded(true);
  }, []);

  const handleAnalysisSettled = useCallback(() => {
    setAnalysisReady(true);
  }, []);

  // Send a recommendation to its built-in card or prefill the Superglue fallback.
  const handleConnectRecommendation = (
    integrationKey: string,
    name?: string,
    category?: string,
    connectionGuidance?: string,
  ) => {
    setFocusKey(integrationKey);
    setFocusName(name || integrationKey);
    setFocusCategory(category || '');
    setFocusGuidance(connectionGuidance || '');
    document.getElementById('integration-catalog')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Integrations</h1>
        <p className="text-sm text-zinc-500 mt-1">
          {!connectionsLoaded
            ? 'Checking your connected systems...'
            : hasConnectedCrm
              ? 'Manage your connected systems and add more as your support needs grow.'
              : 'Connect the CRM your business already uses. PARWA will analyse it and prepare the integrations your support team needs.'}
        </p>
      </div>

      {hasConnectedCrm && (
        <section aria-labelledby="integration-recommendations-heading" className="space-y-3">
          <div>
            <h2 id="integration-recommendations-heading" className="text-sm font-medium text-white">
              Recommendations from your CRM analysis
            </h2>
            <p className="text-xs text-zinc-500 mt-1">
              PARWA analyses your connected CRM first, then recommends additional systems based on your support needs.
            </p>
          </div>
          <CRMAnalyzerCard companyId={user?.company_id} onConnect={handleConnectRecommendation} onAnalysisSettled={handleAnalysisSettled} />
        </section>
      )}

      <section id="integration-catalog" aria-labelledby="integration-catalog-heading" className="scroll-mt-20 space-y-3">
        {hasConnectedCrm && (
          <div>
            <h2 id="integration-catalog-heading" className="text-sm font-medium text-white">Your integrations</h2>
            <p className="text-xs text-zinc-500 mt-1">
              Connect more systems whenever new customer-support requirements arise.
            </p>
          </div>
        )}
        <div hidden={hasConnectedCrm && !analysisReady}>
          <IntegrationStep
            focusKey={focusKey}
            focusName={focusName}
            focusCategory={focusCategory}
            focusGuidance={focusGuidance}
            crmOnly={!hasConnectedCrm}
            onConnectionsChanged={handleConnectionsChanged}
          />
        </div>
      </section>
    </div>
  );
}