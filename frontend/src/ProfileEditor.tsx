import { useState } from "react";
import type { FormEvent } from "react";
import type { ProfileFields, UserProfile } from "./types";

type Props = {
  profile: UserProfile;
  busy: boolean;
  conflict: boolean;
  onAcknowledgeConflict: () => void;
  onSave: (fields: ProfileFields) => Promise<boolean>;
};

const items = (value: string) =>
  value.split(/[\n,]/).map((item) => item.trim()).filter(Boolean);

export default function ProfileEditor({ profile, busy, conflict, onAcknowledgeConflict, onSave }: Props) {
  const [summary, setSummary] = useState(profile.careerSummary ?? "");
  const [industry, setIndustry] = useState(profile.workExperience.industry ?? "");
  const [roles, setRoles] = useState(profile.workExperience.roles.join(", "));
  const [experience, setExperience] = useState(profile.workExperience.description ?? "");
  const [environment, setEnvironment] = useState(profile.preferredEnvironment ?? "");
  const [skills, setSkills] = useState("");
  const [skillLevels, setSkillLevels] = useState<Record<string, string>>({});
  const [interests, setInterests] = useState("");
  const [motivations, setMotivations] = useState("");
  const [tasks, setTasks] = useState("");
  const [constraints, setConstraints] = useState("");
  const [targets, setTargets] = useState("");
  const [validation, setValidation] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const newSkills = items(skills);
    const existing = new Set(profile.declaredSkills.map((skill) => skill.name.trim().toLowerCase()));
    if (newSkills.some((skill) => existing.has(skill.toLowerCase()))) {
      setValidation("A skill is already in your profile. Add only new skills here.");
      return;
    }
    if (profile.preferredEnvironment && !environment.trim()) {
      setValidation("The current API cannot clear the preferred environment. Restore its value to save.");
      return;
    }
    setValidation("");
    const saved = await onSave({
      ...(summary.trim() || profile.careerSummary ? { careerSummary: summary.trim() } : {}),
      workExperience: {
        industry: industry.trim() || null,
        roles: items(roles),
        description: experience.trim() || null,
      },
      ...(environment.trim() ? { preferredEnvironment: environment.trim() } : {}),
      declaredSkills: [
        ...profile.declaredSkills
          .filter((skill) => skillLevels[skill.name] !== undefined && skillLevels[skill.name] !== (skill.level ?? ""))
          .map((skill) => ({ ...skill, level: skillLevels[skill.name] || null })),
        ...newSkills.map((name) => ({
          name, level: null, evidence: "SELF_DECLARED" as const, note: null,
        })),
      ],
      interests: items(interests),
      motivations: items(motivations),
      preferredTasks: items(tasks),
      constraints: items(constraints),
      targetCompetencies: items(targets),
    });
    if (saved) {
      setSkillLevels({});
      setSkills("");
      setInterests("");
      setMotivations("");
      setTasks("");
      setConstraints("");
      setTargets("");
    }
  }

  return (
    <section className="panel profile-panel" aria-labelledby="profile-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">01 / YOUR CONTEXT</p>
          <h2 id="profile-title">Your profile</h2>
        </div>
        <span className="version">v{profile.profileVersion}</span>
      </div>
      <p className="muted">Share what you know today. You can add more as you go.</p>
      {conflict && <div className="notice warning" role="alert">
        <strong>Review the latest saved profile before saving your draft.</strong>
        <p>Saved summary: {profile.careerSummary || "not specified"}.</p>
        <p>Saved experience: {profile.workExperience.industry || "No industry"}; {profile.workExperience.roles.join(", ") || "no roles"}; {profile.workExperience.description || "no description"}. Preferred environment: {profile.preferredEnvironment || "not specified"}.</p>
        <p>Your editable fields still contain your unsaved draft. Saving may replace the latest summary and work experience.</p>
        <button type="button" className="text-button" onClick={onAcknowledgeConflict}>I reviewed the latest profile; keep my draft</button>
      </div>}
      <form onSubmit={submit}>
        <fieldset disabled={busy}>
        <label>About you
          <textarea value={summary} onChange={(event) => setSummary(event.target.value)} rows={5} placeholder="Describe your experience, skills, interests and what you want to explore." />
        </label>
        <p className="hint">A short description is enough to get started. Add details below if you wish.</p>
        <details>
          <summary>Detailed profile (optional)</summary>
        <div className="field-grid">
          <label>Industry
            <input value={industry} onChange={(event) => setIndustry(event.target.value)} placeholder="e.g. Software" />
          </label>
          <label>Roles <span className="hint">(comma-separated)</span>
            <input value={roles} onChange={(event) => setRoles(event.target.value)} placeholder="e.g. Backend developer" />
          </label>
        </div>
        <label>Work experience
          <textarea value={experience} onChange={(event) => setExperience(event.target.value)} rows={3} placeholder="What kind of work have you done?" />
        </label>
        <label>Preferred environment
          <input value={environment} onChange={(event) => setEnvironment(event.target.value)} placeholder="e.g. Remote, collaborative team" />
        </label>
        <div className="divider" />
        <p className="hint">Skills, interests and preference lists are additive; existing items cannot be removed here. Separate new entries with commas or new lines.</p>
        {profile.declaredSkills.length > 0 && <div className="skill-levels">
          <p className="report-label">Declared skills</p>
          {profile.declaredSkills.map((skill) => <label className="skill-level" key={skill.name}>
            <span>{skill.name}</span>
            <select value={skillLevels[skill.name] ?? skill.level ?? ""} onChange={(event) => setSkillLevels({ ...skillLevels, [skill.name]: event.target.value })}>
              <option value="">Not specified</option>
              {skill.level && !["beginner", "intermediate", "advanced", "expert"].includes(skill.level) && <option value={skill.level}>{skill.level}</option>}
              <option value="beginner">Beginner</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
              <option value="expert">Expert</option>
            </select>
          </label>)}
        </div>}
        <label>Add skills
          <input value={skills} onChange={(event) => setSkills(event.target.value)} placeholder="e.g. Java, SQL" />
        </label>
        <ProfileList title="Interests" values={profile.interests} />
        <label>Add interests
          <input value={interests} onChange={(event) => setInterests(event.target.value)} placeholder="e.g. AI, data" />
        </label>
        <details>
          <summary>More preferences</summary>
          <ProfileList title="Motivations" values={profile.motivations} />
          <label>Add motivations<input value={motivations} onChange={(event) => setMotivations(event.target.value)} /></label>
          <ProfileList title="Preferred tasks" values={profile.preferredTasks} />
          <label>Add preferred tasks<input value={tasks} onChange={(event) => setTasks(event.target.value)} /></label>
          <ProfileList title="Constraints" values={profile.constraints} />
          <label>Add constraints<input value={constraints} onChange={(event) => setConstraints(event.target.value)} /></label>
          <ProfileList title="Target competencies" values={profile.targetCompetencies} />
          <label>Add target competencies<input value={targets} onChange={(event) => setTargets(event.target.value)} /></label>
        </details>
        </details>
        {validation && <p className="notice error" role="alert">{validation}</p>}
        <button className="button secondary" disabled={conflict} type="submit">Save profile</button>
        </fieldset>
      </form>
    </section>
  );
}

function ProfileList({ title, values }: { title: string; values: string[] }) {
  if (!values.length) return null;
  return <p className="existing"><strong>{title}:</strong> {values.join(", ")}</p>;
}
