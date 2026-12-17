export type Role = "student" | "placement_officer" | "recruiter" | "university_admin";

export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  detail: string;
  code: string;
  requestId?: string;
  fieldErrors?: Array<{ field: string; message: string }>;
}

export interface User {
  id: string;
  institutionId: string;
  email: string;
  displayName: string;
  role: Role;
  status: "active" | "deactivated";
  studentId?: string | null;
  createdAt: string;
}

export interface Institution {
  id: string;
  name: string;
  cgpaScale: number;
  allowedStages: string[];
  policyConfig: {
    allow_needs_review_apply: boolean;
    withdrawal_allowed_statuses: string[];
    recruiter_visible_fields: string[];
    confirmed_placement_statuses: string[];
    acknowledgement_version: string;
    retention_days: number;
    recruiter_can_create_opportunity: boolean;
  };
}

export interface EligibilityCheck {
  key: string;
  status: "pass" | "fail" | "unknown";
  actual: unknown;
  required: unknown;
  reason: string;
}

export interface EligibilityResult {
  status: "eligible" | "ineligible" | "needs_review";
  criteriaVersion: number;
  evaluatedAt: string;
  checks: EligibilityCheck[];
}

export interface StudentProfile {
  id: string;
  userId?: string;
  rollNumber?: string;
  displayName: string;
  department?: string | null;
  graduationYear?: number | null;
  cgpa?: number | null;
  cgpaScale?: number | null;
  backlogCount?: number | null;
  academicSource?: string | null;
  academicUpdatedAt?: string | null;
  skills?: string[];
  projects?: Array<{ name: string; summary: string; skills: string[] }>;
  experience?: Array<{ organization: string; role: string; duration: string; summary: string }>;
  activeResumeId?: string | null;
  version?: number;
  completeness?: {
    percent: number;
    checks: Record<string, boolean>;
  };
}

export interface Criteria {
  minimumCgpa?: { value: number; scale: number } | null;
  allowedBranches?: string[] | null;
  graduationYears?: number[] | null;
  maximumBacklogs?: number | null;
  requiredSkills?: string[] | null;
}

export interface Opportunity {
  id: string;
  institutionId: string;
  companyName: string;
  title: string;
  description: string;
  locations: string[];
  compensation?: Record<string, unknown> | null;
  applicationDeadline: string;
  status: "draft" | "published" | "paused" | "closed" | "archived";
  currentCriteriaVersion: number;
  etag: string;
  criteria: Criteria;
  myEligibility?: EligibilityResult;
}

export interface ApplicationTransition {
  id: string;
  fromStatus: string | null;
  toStatus: string;
  actorUserId: string;
  reason?: string | null;
  createdAt: string;
}

export interface ApplicationNote {
  id: string;
  authorUserId: string;
  visibility: string;
  body: string;
  createdAt: string;
}

export interface ApplicationItem {
  id: string;
  opportunityId: string;
  opportunityTitle?: string | null;
  companyName?: string | null;
  studentId: string;
  studentDisplayName?: string | null;
  status: string;
  criteriaVersion: number;
  eligibilitySnapshot: EligibilityResult;
  acknowledgementVersion: string;
  resumeIdSnapshot?: string | null;
  version: number;
  submittedAt: string;
  updatedAt: string;
  profileSnapshot?: StudentProfile;
  timeline?: ApplicationTransition[];
  notes?: ApplicationNote[];
  rankingSignals?: {
    cgpa?: number | null;
    skillMatchCount: number;
    projectsCount: number;
    disclosedInputs: string[];
    advisoryOnly: boolean;
  };
}

export interface NotificationItem {
  id: string;
  eventType: string;
  title: string;
  body: string;
  resourceType?: string | null;
  resourceId?: string | null;
  readAt?: string | null;
  createdAt: string;
}

export interface PlacementAnalytics {
  asOf: string;
  metricDefinitionVersion: string;
  filters: Record<string, unknown>;
  definitions: Record<string, string>;
  counts: {
    totalStudents: number;
    totalOpportunities: number;
    publishedOpportunities: number;
    totalApplications: number;
    participatingStudents: number;
    offersIssued: number;
    confirmedPlacements: number;
    placementRatePercent: number;
  };
  byStage: Record<string, number>;
  byDepartment: Array<{
    department: string;
    totalStudents: number;
    participatingStudents: number;
    confirmedPlacements: number;
  }>;
}

export interface ImportJob {
  id: string;
  status: string;
  totalRows: number;
  createdCount: number;
  updatedCount: number;
  failedCount: number;
  errors: Array<{ row: number; rollNumber?: string | null; message: string }>;
  createdAt: string;
}

export interface AuditEventItem {
  id: string;
  actorUserId?: string | null;
  action: string;
  resourceType: string;
  resourceId: string;
  before?: Record<string, unknown> | null;
  after?: Record<string, unknown> | null;
  requestId?: string | null;
  createdAt: string;
}
