
import { useState } from 'react'
import { supabase } from './lib/supabase'
import { AudioLines, Mail, Lock, User, ArrowRight } from 'lucide-react'

function Auth() {
  const [isSignup, setIsSignup] = useState(false)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setMessage('')
    setLoading(true)

    try {
      const cleanEmail = email.trim().toLowerCase()

      if (isSignup) {
        const cleanName = fullName.trim()

        if (!cleanName) {
          throw new Error('Please enter your full name.')
        }

        const { data, error } = await supabase.auth.signUp({
          email: cleanEmail,
          password,
          options: {
            data: { full_name: cleanName },
            emailRedirectTo: window.location.origin,
          },
        })

        if (error) throw error

        if (data.session) {
          setMessage('Account created successfully.')
        } else {
          setMessage(
            'Account created! Please verify your email before signing in.'
          )
        }
      } else {
        const { error } = await supabase.auth.signInWithPassword({
          email: cleanEmail,
          password,
        })

        if (error) throw error

        // App.tsx detects the authentication change automatically.
      }
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : 'Something went wrong. Please try again.'
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#080914] px-5 py-10 text-slate-100">
      <div className="w-full max-w-md rounded-3xl border border-white/10 bg-[#111222] p-8 shadow-2xl">
        <div className="mb-8 flex items-center gap-3">
          <div className="rounded-xl bg-purple-600 p-3">
            <AudioLines size={26} />
          </div>
          <div>
            <h1 className="text-xl font-bold">
              MeetMind<span className="text-purple-400"> AI</span>
            </h1>
            <p className="text-xs text-slate-400">Intelligent meetings</p>
          </div>
        </div>

        <h2 className="text-2xl font-bold">
          {isSignup ? 'Create your account' : 'Welcome back'}
        </h2>

        <p className="mt-2 text-sm text-slate-400">
          {isSignup
            ? 'Create your private meeting workspace.'
            : 'Sign in to access your meetings.'}
        </p>

        <form onSubmit={handleSubmit} className="mt-7 space-y-5">
          {isSignup && (
            <div>
              <label className="mb-2 block text-sm">Full name</label>
              <div className="flex items-center gap-3 rounded-xl border border-white/10 bg-white/5 px-4">
                <User size={18} className="text-slate-400" />
                <input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Your full name"
                  className="w-full bg-transparent py-3 outline-none"
                />
              </div>
            </div>
          )}

          <div>
            <label className="mb-2 block text-sm">Email address</label>
            <div className="flex items-center gap-3 rounded-xl border border-white/10 bg-white/5 px-4">
              <Mail size={18} className="text-slate-400" />
              <input
                required
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full bg-transparent py-3 outline-none"
              />
            </div>
          </div>

          <div>
            <label className="mb-2 block text-sm">Password</label>
            <div className="flex items-center gap-3 rounded-xl border border-white/10 bg-white/5 px-4">
              <Lock size={18} className="text-slate-400" />
              <input
                required
                type="password"
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 6 characters"
                className="w-full bg-transparent py-3 outline-none"
              />
            </div>
          </div>

          {message && (
            <p className="rounded-xl border border-purple-500/20 bg-purple-500/10 p-3 text-sm text-purple-200">
              {message}
            </p>
          )}

          <button
            disabled={loading}
            type="submit"
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-purple-600 py-3 font-semibold transition hover:bg-purple-500 disabled:opacity-50"
          >
            {loading
              ? 'Please wait...'
              : isSignup
                ? 'Create account'
                : 'Sign in'}
            {!loading && <ArrowRight size={18} />}
          </button>
        </form>

        <p className="mt-7 text-center text-sm text-slate-400">
          {isSignup ? 'Already have an account?' : "Don't have an account?"}{' '}
          <button
            type="button"
            onClick={() => {
              setIsSignup(!isSignup)
              setMessage('')
            }}
            className="font-semibold text-purple-400 hover:text-purple-300"
          >
            {isSignup ? 'Sign in' : 'Sign up'}
          </button>
        </p>
      </div>
    </main>
  )
}

export default Auth
