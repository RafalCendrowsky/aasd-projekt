import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import Journey from "./Journey";
import ProfileEditor from "./ProfileEditor";
import type { Health, MessageInput, ProfileFields, Session, SupportFormat, UserProfile } from "./types";

const SESSION_KEY = "skillpath.sessionId";

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [sessionId, setSessionId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [conflict, setConflict] = useState(false);
  const inFlight = useRef(false);
  const profileRef = useRef<UserProfile | null>(null);

  function storeProfile(next: UserProfile, checkForExternalChanges = true) {
    const previous = profileRef.current;
    if (checkForExternalChanges && previous && previous.userId === next.userId &&
      (previous.careerSummary !== next.careerSummary ||
       JSON.stringify(previous.workExperience) !== JSON.stringify(next.workExperience) ||
       previous.preferredEnvironment !== next.preferredEnvironment ||
       JSON.stringify(previous.declaredSkills) !== JSON.stringify(next.declaredSkills))) {
      setConflict(true);
    }
    if (previous?.userId !== next.userId) setConflict(false);
    profileRef.current = next;
    setProfile(next);
  }

  async function readSession(id: string) {
    const found = await api.getSession(id);
    const owner = await api.getProfile(found.userId);
    setSession(found);
    storeProfile(owner);
    setSessionId(found.sessionId);
    try {
      localStorage.setItem(SESSION_KEY, found.sessionId);
    } catch {
      setNotice("This browser could not save the session ID. Copy it to resume later.");
    }
  }

  useEffect(() => {
    let active = true;
    api.health().then(
      (result) => { if (active) setHealth(result); },
      () => { if (active) setError("Cannot reach the backend. Check that it is running."); },
    );
    try {
      const saved = localStorage.getItem(SESSION_KEY);
      if (saved) {
        setBusy(true);
        inFlight.current = true;
        api.getSession(saved).then(async (found) => {
          const owner = await api.getProfile(found.userId);
          if (active) {
            setSession(found);
            storeProfile(owner);
            setSessionId(found.sessionId);
          }
        }).catch((reason: unknown) => {
          if (active) setError(`Could not resume the saved session: ${errorText(reason)}`);
        }).finally(() => {
          if (active) {
            setBusy(false);
            inFlight.current = false;
          }
        });
      }
    } catch {
      setNotice("Browser storage is unavailable. Use the session ID to resume manually.");
    }
    return () => { active = false; };
  }, []);

  async function run(action: () => Promise<void>): Promise<boolean> {
    if (inFlight.current) return false;
    inFlight.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      return true;
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 409 && session) {
        try {
          await readSession(session.sessionId);
          setConflict(true);
          setError("The profile changed elsewhere. Review the latest values before saving again; your unsaved entries are preserved.");
        } catch (reloadError) {
          setError(`The profile changed elsewhere, and the latest state could not be loaded: ${errorText(reloadError)}`);
        }
      } else {
        setError(errorText(reason));
      }
      return false;
    } finally {
      setBusy(false);
      inFlight.current = false;
    }
  }

  async function newProfile() {
    await run(async () => {
      const created = await api.createUser();
      storeProfile(created);
      setSession(null);
      try {
        const createdSession = await api.createSession(created.userId);
        await readSession(createdSession.sessionId);
      } catch (reason) {
        throw new Error(`Profile ${created.userId} was created, but its session could not be opened: ${errorText(reason)}. Use “New session” to try again.`);
      }
    });
  }

  async function newSession() {
    if (!profile) return;
    await run(async () => {
      const created = await api.createSession(profile.userId);
      await readSession(created.sessionId);
    });
  }

  async function refreshAfter(action: () => Promise<unknown>) {
    if (!session) throw new Error("No session is open.");
    await action();
    try {
      await readSession(session.sessionId);
    } catch (reason) {
      throw new Error(`The action was submitted, but the latest session could not be loaded: ${errorText(reason)}. Reload before retrying.`);
    }
  }

  async function saveProfile(fields: ProfileFields) {
    if (!profile) return false;
    return run(async () => {
      const updated = await api.updateProfile(profile.userId, profile.profileVersion, fields);
      storeProfile(updated, false);
      setConflict(false);
      setNotice("Profile saved. Refresh the analysis if the profile changed.");
    });
  }

  async function sendMessage(input: MessageInput) {
    if (!session) return false;
    return run(() => refreshAfter(() => api.sendMessage(session.sessionId, input)));
  }

  async function selectDirection(direction: string) {
    if (!session || !profile) return false;
    return run(() => refreshAfter(() => api.selectDirection(session.sessionId, direction, profile.profileVersion)));
  }

  async function setFormat(format: SupportFormat) {
    if (!session || !profile) return false;
    return run(() => refreshAfter(() => api.setFormat(session.sessionId, format, profile.profileVersion)));
  }

  function forgetSession() {
    try {
      localStorage.removeItem(SESSION_KEY);
    } catch {
      setError("Could not remove the saved session ID from browser storage.");
      return;
    }
    setProfile(null);
    profileRef.current = null;
    setSession(null);
    setSessionId("");
    setConflict(false);
    setError("");
    setNotice("Session forgotten on this browser. Server data was not deleted.");
  }

  const stale = Boolean(session && profile && session.profileVersion !== profile.profileVersion);

  return (
    <>
      <header className="site-header">
        <div className="header-inner">
          <a className="brand" href="/" aria-label="SkillPath home"><span className="brand-mark">✳</span> SkillPath</a>
          <span className="header-note">A little clarity for what comes next.</span>
        </div>
      </header>
      <main className="container">
        <div className="intro">
          <div><p className="eyebrow">YOUR NEXT CHAPTER STARTS HERE</p>
            <h1>Make a path <em>forward.</em></h1>
            <p>Turn your experience and interests into a direction worth exploring.</p>
          </div>
          <div className="intro-mark" aria-hidden="true">✳</div>
        </div>
        <div className="disclaimer">
          <strong>Local demo.</strong> No sign-in or access control is provided. Use synthetic data only.
          {health?.llmProvider === "fake" && " The fake provider produces illustrative, generic results."}
          {health?.llmProvider === "openai-compatible" && " Your submitted context is sent to external LLM providers."}
        </div>
        {error && <div className="notice error" role="alert">{error}</div>}
        {notice && <div className="notice info" role="status">{notice}</div>}
        {busy && <p className="loading" role="status">Working on it...</p>}
        {!profile && <section className="panel welcome" aria-labelledby="welcome-title">
          <p className="eyebrow">LET'S GET STARTED</p>
          <h2 id="welcome-title">Your experience is a starting point.</h2>
          <p className="muted">Create a profile, or return to an existing session using its ID.</p>
          <button className="button primary" disabled={busy} onClick={() => void newProfile()}>Start a new profile <span aria-hidden="true">→</span></button>
          <div className="divider" />
          <form onSubmit={(event) => { event.preventDefault(); void run(() => readSession(sessionId.trim())); }}>
            <label htmlFor="resume">Session ID</label>
            <div className="input-row">
              <input id="resume" value={sessionId} onChange={(event) => setSessionId(event.target.value)} placeholder="session-..." />
              <button className="button secondary" disabled={busy || !sessionId.trim()}>Resume session</button>
            </div>
          </form>
        </section>}
        {profile && <div className="session-bar">
          <div><span className="session-label">PROFILE</span> <code>{profile.userId}</code>
            {session && <><span className="session-label">SESSION</span> <code>{session.sessionId}</code></>}
          </div>
          <div className="session-actions">
            <button className="text-button" disabled={busy} onClick={() => void newSession()}>New session</button>
            {session && <button className="text-button" disabled={busy} onClick={() => void run(() => readSession(session.sessionId))}>Reload session</button>}
            <button className="text-button" disabled={busy} onClick={forgetSession}>Forget on this browser</button>
          </div>
        </div>}
        {profile && <div className="workspace">
          <ProfileEditor key={profile.userId} profile={profile} busy={busy} conflict={conflict} onAcknowledgeConflict={() => setConflict(false)} onSave={saveProfile} />
          {session ? <Journey session={session} busy={busy} stale={stale} onMessage={sendMessage} onDirection={selectDirection} onFormat={setFormat} /> :
            <section className="panel"><h2>No session is open</h2><p>Use “New session” to continue with this profile.</p></section>}
        </div>}
      </main>
      <footer>SkillPath <span>·</span> A space to explore, not a substitute for professional advice.</footer>
    </>
  );
}

function errorText(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason);
}
