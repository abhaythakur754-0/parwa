'use client';

/**
 * /dashboard/integrations — one recommendations area and one provider catalogue.
 * The CRM Analyzer recommends what the company needs; PARWA owns connection status.
 */

import React, { useState } from 'react';
import { IntegrationStep } from '@/components/onboarding/IntegrationStep';
import { CRMAnalyzerCard } from '@/components/integrations/CRMAnalyzerCard';
import { useAuth } from '@/hooks/useAuth';

export default function IntegrationsPage() {
  const [focusKey, setFocusKey] = useState<string>('');
  const [focusName, setFocusName] = useState<string>('');
  const [focusCategory, setFocusCategory] = useState<string>('');
  const [focusGuidance, setFocusGuidance] = useState<string>('');
  const { user } = useAuth();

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
          PARWA recommends the tools your support team needs. You can also browse and connect any other supported provider below.
        </p>
      </div>

      <section aria-labelledby="integration-recommendations-heading" className="space-y-3">
        <div>
          <h2 id="integration-recommendations-heading" className="text-sm font-medium text-white">
            Recommendations from your CRM analysis
          </h2>
          <p className="text-xs text-zinc-500 mt-1">
            PARWA waits for the CRM Analyzer's completed result, then checks connection status separately.
          </p>
        </div>
        <CRMAnalyzerCard companyId={user?.company_id} onConnect={handleConnectRecommendation} />
      </section>

      <section id="integration-catalog" aria-labelledby="integration-catalog-heading" className="scroll-mt-20 space-y-3">
        <div>
          <h2 id="integration-catalog-heading" className="text-sm font-medium text-white">
            Browse all integrations
          </h2>
          <p className="text-xs text-zinc-500 mt-1">
            Choose a provider recommended by PARWA or connect another provider from the catalogue.
          </p>
        </div>
        <IntegrationStep
          focusKey={focusKey}
          focusName={focusName}
          focusCategory={focusCategory}
          focusGuidance={focusGuidance}
        />
      </section>
    </div>
  );
}