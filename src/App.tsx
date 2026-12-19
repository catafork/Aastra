import { lazy, Suspense, useEffect, useState } from 'react';
import { AnimatePresence, MotionConfig } from 'framer-motion';
import type { PageId } from './types';
import { HomePage } from './pages/HomePage';
import { CapabilitiesPage } from './pages/CapabilitiesPage';
import { WorkflowPage } from './pages/WorkflowPage';
import { PrivacyPage } from './pages/PrivacyPage';
import { LoginPage } from './pages/LoginPage';
import { Footer } from './components/layout/Footer';
import { PageTransition } from './components/common/MotionPrimitives';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';
import { ErrorBoundary } from './components/common/ErrorBoundary';

const WorkspacePage = lazy(async () => ({ default: (await import('./pages/WorkspacePage')).WorkspacePage }));

const VALID_PAGES = new Set<PageId>([
  'home',
  'capabilities',
  'workflow',
  'security',
  'login',
  'workspace',
]);

function getPageFromLocation(): PageId {
  const rawHash = window.location.hash.replace(/^#\/?/, '').trim().toLowerCase() as PageId;
  if (VALID_PAGES.has(rawHash)) {
    return rawHash;
  }
  return 'home';
}

function AppShell() {
  const { user, authReady } = useAuth();
  const [activePage, setActivePage] = useState<PageId>(getPageFromLocation);

  useEffect(() => {
    const handleHashChange = () => {
      const next = getPageFromLocation();
      setActivePage(next);
      window.scrollTo({ top: 0, behavior: 'auto' });
    };
    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, []);

  const handleNavigate = (page: PageId, force = false) => {
    const resolved: PageId = page === 'workspace' && !user && !force ? 'login' : page;
    const targetHash = resolved === 'home' ? '#/' : `#/${resolved}`;
    if (window.location.hash !== targetHash) {
      window.location.hash = targetHash;
    }
    setActivePage(resolved);
    window.scrollTo({ top: 0, behavior: 'auto' });
  };

  useEffect(() => {
    if (!authReady) return;
    if (activePage === 'workspace' && !user) {
      handleNavigate('login');
    } else if (activePage === 'login' && user) {
      handleNavigate('workspace', true);
    }
  }, [activePage, authReady, user]);

  const isFullscreenWorkspace = activePage === 'workspace';

  return (
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen flex flex-col bg-white dark:bg-[#0b141a] text-[#101b22] dark:text-[#eef4f8] transition-colors duration-200">
        <main className="flex-1">
          <AnimatePresence mode="wait">
            {activePage === 'home' && (
              <PageTransition pageKey="home">
                <HomePage onNavigate={handleNavigate} />
              </PageTransition>
            )}
            {activePage === 'capabilities' && (
              <PageTransition pageKey="capabilities">
                <CapabilitiesPage onNavigate={handleNavigate} />
              </PageTransition>
            )}
            {activePage === 'workflow' && (
              <PageTransition pageKey="workflow">
                <WorkflowPage onNavigate={handleNavigate} />
              </PageTransition>
            )}
            {activePage === 'security' && (
              <PageTransition pageKey="security">
                <PrivacyPage onNavigate={handleNavigate} />
              </PageTransition>
            )}
            {activePage === 'login' && (
              <PageTransition pageKey="login">
                <LoginPage
                  onSuccess={() => handleNavigate('workspace', true)}
                  onNavigate={handleNavigate}
                />
              </PageTransition>
            )}
            {activePage === 'workspace' && (
              <PageTransition pageKey="workspace">
                <Suspense fallback={<p className="p-8">Loading workspace…</p>}>
                  <WorkspacePage
                    onSignedOut={() => handleNavigate('home')}
                    onNavigate={handleNavigate}
                  />
                </Suspense>
              </PageTransition>
            )}
          </AnimatePresence>
        </main>

        {!isFullscreenWorkspace && <Footer onNavigate={handleNavigate} />}
      </div>
    </MotionConfig>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <ThemeProvider>
        <AuthProvider>
          <AppShell />
        </AuthProvider>
      </ThemeProvider>
    </ErrorBoundary>
  );
}
