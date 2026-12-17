import { useEffect, useState } from 'react';
import type Keycloak from 'keycloak-js';

export type Authenticator = { id: string; label: string };
export type AuthenticatorStatus = Authenticator[] | null | undefined;
export const configureAuthenticatorAction = 'CONFIGURE_TOTP';
export const removeAuthenticatorAction = 'delete_credential';

export function authenticatorPreferenceKey(subject: string) {
  return `rag.authenticatorPrompt.${subject}`;
}

export function useAuthenticators(keycloak: Keycloak): AuthenticatorStatus {
  const [authenticators, setAuthenticators] = useState<AuthenticatorStatus>();
  useEffect(() => {
    const controller = new AbortController();
    async function read() {
      await keycloak.updateToken(30);
      if (!keycloak.token) throw new Error('Authentication required.');
      const url = new URL(keycloak.createAccountUrl());
      url.pathname = url.pathname.replace(/\/$/, '') + '/credentials';
      url.search = '?type=otp&user-credentials=true';
      const response = await fetch(url, {
        signal: controller.signal,
        headers: { Accept: 'application/json', Authorization: `Bearer ${keycloak.token}` },
        cache: 'no-store',
        redirect: 'error',
      });
      if (!response.ok) throw new Error('Unable to read authenticator status.');
      const types: unknown = await response.json();
      if (!Array.isArray(types)) throw new Error('Invalid credential types.');
      const otp = types.find(item => item?.type === 'otp');
      if (otp && !Array.isArray(otp.userCredentialMetadatas)) throw new Error('Invalid authenticator metadata.');
      const authenticators: Authenticator[] = [];
      for (const entry of otp?.userCredentialMetadatas ?? []) {
        const credential = entry?.credential;
        if (typeof credential?.id === 'string' && credential.id) {
          authenticators.push({
            id: credential.id,
            label: typeof credential.userLabel === 'string' && credential.userLabel ? credential.userLabel : 'Authenticator app',
          });
        }
      }
      if (!controller.signal.aborted) setAuthenticators(authenticators);
    }
    void read().catch(() => {
      if (!controller.signal.aborted) setAuthenticators(null);
    });
    return () => controller.abort();
  }, [keycloak]);
  return authenticators;
}
