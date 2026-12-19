import { useEffect, useState } from 'react';
import { AnimatePresence, MotionConfig } from 'framer-motion';
import { SiteHeader, type PageId } from './components/SiteHeader';
import { HomePage } from './components/HomePage';
import { CapabilitiesPage } from './components/CapabilitiesPage';
import { WorkflowPage } from './components/WorkflowPage';
import { SecurityAndRequestSection } from './components/SecurityAndRequestSection';
import { LoginPage } from './components/LoginPage';
import { WorkspacePage } from './components/WorkspacePage';
import { Footer } from './components/Footer';
import { PageTransition } from './components/MotionPrimitives';
import { AuthProvider, useAuth } from './components/AuthContext';
import { ErrorBoundary } from './components/ErrorBoundary';
import { INITIAL_WORKSPACE_STATE } from './data/seedData';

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
      <div className="min-h-screen flex flex-col bg-white text-[#101b22]">
        {activePage !== 'home' && !isFullscreenWorkspace && (
          <SiteHeader activePage={activePage} onNavigate={handleNavigate} variant="solid" />
        )}

        <main className="flex-1">
          <AnimatePresence mode="wait">
            {activePage === 'home' && (
              <PageTransition pageKey="home">
                <HomePage onNavigate={handleNavigate} />
              </PageTransition>
            )}
            {activePage === 'capabilities' && (
              <PageTransition pageKey="capabilities">
                <CapabilitiesPage
                  workspace={INITIAL_WORKSPACE_STATE}
                  onNavigate={handleNavigate}
                />
              </PageTransition>
            )}
            {activePage === 'workflow' && (
              <PageTransition pageKey="workflow">
                <WorkflowPage onNavigate={handleNavigate} />
              </PageTransition>
            )}
            {activePage === 'security' && (
              <PageTransition pageKey="security">
                <SecurityAndRequestSection />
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
                <WorkspacePage
                  onSignedOut={() => handleNavigate('home')}
                  onNavigate={handleNavigate}
                />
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
      <AuthProvider>
        <AppShell />
      </AuthProvider>
    </ErrorBoundary>
  );
}
