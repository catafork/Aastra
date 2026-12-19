import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertCircle, Eye, EyeOff, Lock, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { BUSINESS_TYPES, FIELD_LIMITS, type BusinessType } from '../utils/validation';
import { EASE_SMOOTH } from '../components/common/MotionPrimitives';
import { SiteHeader } from '../components/layout/SiteHeader';
import { AastraLogo } from '../components/common/AastraLogo';
import { HERO_BACKDROP_IMAGE } from '../components/sections/HeroSection';
import type { PageId } from '../types';

interface LoginPageProps {
  onSuccess: () => void;
  onNavigate: (page: PageId) => void;
}

export function LoginPage({ onSuccess, onNavigate }: LoginPageProps) {
  const { signInWithPassword, signUpWithPassword } = useAuth();
  const [mode, setMode] = useState<'signin' | 'signup'>('signin');
  const [heroImgFailed, setHeroImgFailed] = useState(false);

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const [ownerName, setOwnerName] = useState('');
  const [businessName, setBusinessName] = useState('');
  const [email, setEmail] = useState('');
  const [businessType, setBusinessType] = useState<BusinessType>('Retail Shop');

  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSwitchMode = (next: 'signin' | 'signup') => {
    setMode(next);
    setError(null);
  };

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const cleanUsername = username.trim().toLowerCase();
    if (!cleanUsername) {
      setError('Enter your username.');
      return;
    }
    if (!password) {
      setError('Enter your password.');
      return;
    }

    setIsSubmitting(true);
    try {
      await signInWithPassword(cleanUsername, password);
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Incorrect username or password.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSignUp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (ownerName.trim().length < FIELD_LIMITS.ownerName.min) {
      setError('Enter the owner name (at least 2 characters).');
      return;
    }
    if (businessName.trim().length < FIELD_LIMITS.businessName.min) {
      setError('Enter your business name.');
      return;
    }
    const cleanUsername = username.trim().toLowerCase();
    if (
      cleanUsername.length < FIELD_LIMITS.username.min ||
      cleanUsername.length > FIELD_LIMITS.username.max ||
      !FIELD_LIMITS.username.pattern.test(cleanUsername)
    ) {
      setError('Username must be 3–32 characters using letters, numbers, ".", "_", or "-".');
      return;
    }
    if (email.trim() && !FIELD_LIMITS.email.pattern.test(email.trim())) {
      setError('Enter a valid email or leave the email field blank.');
      return;
    }
    if (password.length < 6) {
      setError('Choose a password with at least 6 characters.');
      return;
    }

    setIsSubmitting(true);
    try {
      await signUpWithPassword({
        username: cleanUsername,
        password,
        businessName: businessName.trim(),
        ownerName: ownerName.trim(),
        businessType,
        email: email.trim() || undefined,
      });
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create account. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <section className="relative min-h-screen flex flex-col justify-between bg-[#4d6f89] overflow-hidden">
      {/* Full-screen background picture */}
      {!heroImgFailed ? (
        <motion.img
          src={HERO_BACKDROP_IMAGE}
          alt="AASTRA matte-white and brushed-aluminum desktop voice console against a calm slate-blue sky"
          referrerPolicy="no-referrer"
          onError={() => setHeroImgFailed(true)}
          initial={{ scale: 1.03, opacity: 0.94 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ duration: 0.9, ease: EASE_SMOOTH }}
          className="absolute inset-0 w-full h-full object-cover object-[82%_32%] sm:object-[68%_42%] select-none"
        />
      ) : (
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-[radial-gradient(circle_at_76%_42%,#a7c0d2_0%,#5c7f9b_42%,#243846_100%)]"
        />
      )}

      {/* Contrast scrims */}
      <div
        aria-hidden="true"
        className="absolute inset-0 bg-[linear-gradient(125deg,rgba(12,14,17,0.72)_0%,rgba(16,20,24,0.46)_52%,rgba(12,14,17,0.42)_100%)]"
      />
      <div
        aria-hidden="true"
        className="absolute inset-x-0 bottom-0 h-[35%] bg-gradient-to-t from-[#0c0c0e]/75 via-[#0c0c0e]/20 to-transparent"
      />

      <SiteHeader activePage="login" onNavigate={onNavigate} variant="overlay" />

      <div className="relative z-10 flex-1 flex items-center justify-center px-4 sm:px-8 py-10 sm:py-14">
        <div className="w-full max-w-[1040px] grid grid-cols-1 lg:grid-cols-12 bg-white border border-[#dfe6ec] squircle-xl overflow-hidden shadow-[0_28px_70px_-28px_rgba(0,0,0,0.45)]">
          <div className="relative hidden lg:flex lg:col-span-5 flex-col justify-between bg-[#111114] text-white p-11 overflow-hidden">
            <img
              src="/assets/aistudio/login_counter_mood_1797701778471_9086f26b.jpg"
              alt="Quiet independent cafe and retail counter at dawn before opening"
              referrerPolicy="no-referrer"
              className="absolute inset-0 w-full h-full object-cover object-center select-none"
            />
            <div
              aria-hidden="true"
              className="absolute inset-0 bg-gradient-to-b from-black/65 via-black/52 to-black/82"
            />
            <div className="relative z-10">
              <div className="mb-6">
                <AastraLogo surface="dark" height={34} alt="AASTRA" />
              </div>
              <h1
                className="mt-4 font-display text-[32px] font-semibold tracking-[-0.03em] leading-[1.12] text-white"
                style={{ textWrap: 'balance' }}
              >
                Sign in to manage your business ledger.
              </h1>
              <p className="mt-4 text-[14px] leading-[1.65] text-white/82">
                Track sales, sales returns, purchases, purchase returns, expenses, and stock with
                your own username and password.
              </p>
            </div>

            <div className="relative z-10 pt-8 border-t border-white/15 space-y-3 text-[13px] text-white/88">
              <div className="flex items-center gap-2.5">
                <Lock className="w-4 h-4 text-[#cdfa2e] shrink-0" />
                <span>Hashed passwords and isolated business records</span>
              </div>
              <div className="flex items-center gap-2.5">
                <ShieldCheck className="w-4 h-4 text-[#cdfa2e] shrink-0" />
                <span>Always asks before saving voice entries</span>
              </div>
            </div>
          </div>

          <div className="lg:col-span-7 p-7 sm:p-11 flex flex-col justify-center bg-white">
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="font-display text-[21px] sm:text-[25px] font-semibold tracking-[-0.025em] text-[#101b22]">
                {mode === 'signin' ? 'Sign in' : 'Create business account'}
              </h2>
              <button
                type="button"
                onClick={() => onNavigate('home')}
                className="text-[13px] font-medium text-[#4d5f6b] hover:text-[#101b22] transition-colors whitespace-nowrap cursor-pointer"
              >
                Back to home
              </button>
            </div>
            <p className="mt-1.5 text-[14px] text-[#60717d]">
              {mode === 'signin'
                ? 'Enter your username and password.'
                : 'Create a username and password for your business ledger.'}
            </p>

            <div
              className="mt-6 grid grid-cols-2 p-1 bg-[#f0f4f7] squircle-btn"
              role="tablist"
              aria-label="Account mode"
            >
              {(
                [
                  { id: 'signin', label: 'Sign in' },
                  { id: 'signup', label: 'Create account' },
                ] as const
              ).map((tab) => {
                const active = mode === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => handleSwitchMode(tab.id)}
                    className={`py-2.5 text-[13px] font-semibold squircle-sm transition-all cursor-pointer ${
                      active
                        ? 'bg-[#101b22] text-white shadow-sm'
                        : 'text-[#60717d] hover:text-[#101b22]'
                    }`}
                  >
                    {tab.label}
                  </button>
                );
              })}
            </div>

            {error && (
              <div
                role="alert"
                className="mt-5 flex items-start gap-2.5 squircle-sm border border-[#e7c4b8] bg-[#fdf3ef] px-4 py-3 text-[13px] leading-[1.5] text-[#8d3719]"
              >
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            <AnimatePresence mode="wait">
              {mode === 'signin' ? (
                <motion.form
                  key="signin-form"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.18, ease: EASE_SMOOTH }}
                  onSubmit={handleSignIn}
                  noValidate
                  className="mt-6 space-y-4"
                >
                  <div>
                    <label
                      htmlFor="login-username"
                      className="block text-[13px] font-medium text-[#101b22] mb-1.5"
                    >
                      Username
                    </label>
                    <input
                      id="login-username"
                      type="text"
                      autoComplete="username"
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      placeholder="e.g. malabar-store"
                      className="w-full px-4 py-3 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] text-[#101b22] placeholder:text-[#8b99a4] focus:outline-none focus:bg-white focus:border-[#101b22]"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="login-password"
                      className="block text-[13px] font-medium text-[#101b22] mb-1.5"
                    >
                      Password
                    </label>
                    <div className="relative">
                      <input
                        id="login-password"
                        type={showPassword ? 'text' : 'password'}
                        autoComplete="current-password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="Enter your password"
                        className="w-full pl-4 pr-11 py-3 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] text-[#101b22] placeholder:text-[#8b99a4] focus:outline-none focus:bg-white focus:border-[#101b22]"
                      />
                      <button
                        type="button"
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        onClick={() => setShowPassword((p) => !p)}
                        className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-[#60717d] hover:text-[#101b22] cursor-pointer"
                      >
                        {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="w-full mt-2 py-3 px-4 squircle-btn bg-[#cdfa2e] text-[#0e1710] text-[14px] font-semibold hover:bg-[#bef015] disabled:opacity-60 transition-colors cursor-pointer"
                  >
                    {isSubmitting ? 'Signing in...' : 'Sign in to Ledger'}
                  </button>
                </motion.form>
              ) : (
                <motion.form
                  key="signup-form"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.18, ease: EASE_SMOOTH }}
                  onSubmit={handleSignUp}
                  noValidate
                  className="mt-6 space-y-3.5"
                >
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                    <div>
                      <label
                        htmlFor="signup-owner"
                        className="block text-[13px] font-medium text-[#101b22] mb-1"
                      >
                        Owner name
                      </label>
                      <input
                        id="signup-owner"
                        type="text"
                        value={ownerName}
                        onChange={(e) => setOwnerName(e.target.value)}
                        placeholder="Full name"
                        className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] text-[#101b22] focus:outline-none focus:bg-white focus:border-[#101b22]"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="signup-type"
                        className="block text-[13px] font-medium text-[#101b22] mb-1"
                      >
                        Business type
                      </label>
                      <select
                        id="signup-type"
                        value={businessType}
                        onChange={(e) => setBusinessType(e.target.value as BusinessType)}
                        className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] text-[#101b22] focus:outline-none focus:bg-white focus:border-[#101b22]"
                      >
                        {BUSINESS_TYPES.map((t) => (
                          <option key={t} value={t}>
                            {t}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  <div>
                    <label
                      htmlFor="signup-business"
                      className="block text-[13px] font-medium text-[#101b22] mb-1"
                    >
                      Business name
                    </label>
                    <input
                      id="signup-business"
                      type="text"
                      value={businessName}
                      onChange={(e) => setBusinessName(e.target.value)}
                      placeholder="Your shop or business name"
                      className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] text-[#101b22] focus:outline-none focus:bg-white focus:border-[#101b22]"
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                    <div>
                      <label
                        htmlFor="signup-username"
                        className="block text-[13px] font-medium text-[#101b22] mb-1"
                      >
                        Username
                      </label>
                      <input
                        id="signup-username"
                        type="text"
                        autoComplete="username"
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                        placeholder="my-store"
                        className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] text-[#101b22] focus:outline-none focus:bg-white focus:border-[#101b22]"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="signup-password"
                        className="block text-[13px] font-medium text-[#101b22] mb-1"
                      >
                        Password
                      </label>
                      <div className="relative">
                        <input
                          id="signup-password"
                          type={showPassword ? 'text' : 'password'}
                          autoComplete="new-password"
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                          placeholder="Min 6 characters"
                          className="w-full pl-3.5 pr-10 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] text-[#101b22] focus:outline-none focus:bg-white focus:border-[#101b22]"
                        />
                        <button
                          type="button"
                          aria-label={showPassword ? 'Hide password' : 'Show password'}
                          onClick={() => setShowPassword((p) => !p)}
                          className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-[#60717d] hover:text-[#101b22] cursor-pointer"
                        >
                          {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                        </button>
                      </div>
                    </div>
                  </div>

                  <div>
                    <label
                      htmlFor="signup-email"
                      className="block text-[13px] font-medium text-[#101b22] mb-1"
                    >
                      Email <span className="text-[#6b7a85] font-normal">(optional)</span>
                    </label>
                    <input
                      id="signup-email"
                      type="email"
                      autoComplete="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="Optional recovery email"
                      className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] text-[#101b22] focus:outline-none focus:bg-white focus:border-[#101b22]"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="w-full mt-2 py-3 px-4 squircle-btn bg-[#cdfa2e] text-[#0e1710] text-[14px] font-semibold hover:bg-[#bef015] disabled:opacity-60 transition-colors cursor-pointer"
                  >
                    {isSubmitting ? 'Creating account...' : 'Create Account'}
                  </button>
                </motion.form>
              )}
            </AnimatePresence>
          </div>
        </div>
      </div>
    </section>
  );
}
