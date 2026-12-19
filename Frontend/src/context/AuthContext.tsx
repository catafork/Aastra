import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import {
  apiFetchMe,
  apiLogin,
  apiLogout,
  apiRegister,
  apiUpdateProfile,
  type BusinessProfile,
} from '../lib/apiClient';
import type { BusinessType } from '../utils/validation';

interface AuthContextValue {
  user: BusinessProfile | null;
  profile: BusinessProfile | null;
  authReady: boolean;
  signInWithPassword: (username: string, password: string) => Promise<void>;
  signUpWithPassword: (args: {
    username: string;
    password: string;
    businessName: string;
    ownerName: string;
    businessType: BusinessType;
    email?: string;
  }) => Promise<void>;
  saveProfile: (updates: {
    username: string;
    businessName: string;
    ownerName: string;
    businessType: BusinessType;
  }) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<BusinessProfile | null>(null);
  const [authReady, setAuthReady] = useState(false);

  useEffect(() => {
    let active = true;
    apiFetchMe()
      .then((loaded) => {
        if (active) setProfile(loaded);
      })
      .finally(() => {
        if (active) setAuthReady(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const signInWithPassword = useCallback(async (username: string, password: string) => {
    const res = await apiLogin(username, password);
    setProfile(res.profile);
  }, []);

  const signUpWithPassword = useCallback(
    async (args: {
      username: string;
      password: string;
      businessName: string;
      ownerName: string;
      businessType: BusinessType;
      email?: string;
    }) => {
      const res = await apiRegister(args);
      setProfile(res.profile);
    },
    []
  );

  const saveProfile = useCallback(
    async (updates: {
      username: string;
      businessName: string;
      ownerName: string;
      businessType: BusinessType;
    }) => {
      const updated = await apiUpdateProfile(updates);
      setProfile(updated);
    },
    []
  );

  const signOut = useCallback(async () => {
    await apiLogout();
    setProfile(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user: profile,
        profile,
        authReady,
        signInWithPassword,
        signUpWithPassword,
        saveProfile,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}
