export type Status = "COMPLETED" | "INCOMPLETE" | "FAILED";
export type Stage =
  | "INTAKE"
  | "ASSESSING"
  | "AWAITING_CLARIFICATION"
  | "AWAITING_DIRECTION"
  | "AWAITING_FORMAT"
  | "PLANNING"
  | "COMPLETED"
  | "FAILED";
export type SupportFormat =
  | "ROADMAP"
  | "STUDY_PLAN"
  | "MATERIAL_LIST"
  | "COURSE_RECOMMENDATION";
export type Evidence = "SELF_DECLARED" | "INFERRED" | "VERIFIED";

export interface Skill {
  name: string;
  level: string | null;
  evidence: Evidence;
  note: string | null;
}

export interface SkillGap {
  skill: string;
  requiredLevel: string | null;
  currentLevel: string | null;
  recommendedAction: string | null;
}

export interface CandidateDirection {
  name: string;
  explanation: string;
  confidence: number | null;
}

export interface InterestReport {
  status: Status;
  candidateDirections: CandidateDirection[];
  profileVersion: number;
}

export interface CompetencyReport {
  status: Status;
  declaredSkills: Array<{ name: string; level: string | null; evidence: Evidence }>;
  transferableSkills: Array<{ name: string; level: string | null; evidence: Evidence }>;
  potentialGaps: SkillGap[];
  profileVersion: number;
}

export interface Recommendation {
  status: Status;
  roadmap: Array<{
    order: number;
    title: string;
    description: string;
    skills: string[];
    estimatedEffort: string | null;
  }>;
  rationale: string;
  sources: Array<{ title: string; url: string | null; verified: boolean }>;
  profileVersion: number;
}

export interface ProfileFields {
  careerSummary?: string | null;
  workExperience?: {
    industry: string | null;
    roles: string[];
    description: string | null;
  };
  declaredSkills?: Skill[];
  interests?: string[];
  motivations?: string[];
  preferredTasks?: string[];
  constraints?: string[];
  preferredEnvironment?: string | null;
  targetCompetencies?: string[];
}

export interface UserProfile {
  userId: string;
  profileVersion: number;
  careerSummary: string | null;
  workExperience: NonNullable<ProfileFields["workExperience"]>;
  declaredSkills: Skill[];
  interests: string[];
  motivations: string[];
  preferredTasks: string[];
  constraints: string[];
  preferredEnvironment: string | null;
  targetCompetencies: string[];
  selectedDirection: { name: string; status: string } | null;
  supportFormat: SupportFormat | null;
  reports: {
    interest: InterestReport | null;
    competency: CompetencyReport | null;
    recommendation: Recommendation | null;
  };
}

export interface Session {
  sessionId: string;
  userId: string;
  stage: Stage;
  profileVersion: number;
  goalKnown: boolean | null;
  selectedDirection: string | null;
  supportFormat: SupportFormat | null;
  pendingQuestions: string[];
  interestReport: InterestReport | null;
  competencyReport: CompetencyReport | null;
  recommendation: Recommendation | null;
  conversation: Array<{ role: string; content: string; createdAt: string }>;
  lastError: string | null;
}

export interface MessageInput {
  message: string;
  goalKnown?: boolean;
  targetDirection?: string;
  profileUpdates?: ProfileFields;
}

export interface Health {
  status: string;
  llmProvider: string;
  appName: string;
}
