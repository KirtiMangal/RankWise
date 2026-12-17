from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


RoleType = Literal["student", "placement_officer", "recruiter", "university_admin"]
UserStatusType = Literal["active", "deactivated"]
OpportunityStatusType = Literal["draft", "published", "paused", "closed", "archived"]


class LoginRequest(BaseModel):
    email: str
    password: str
    institutionId: str | None = None


class UserCreateRequest(BaseModel):
    email: str
    displayName: str = Field(min_length=1, max_length=200)
    role: RoleType
    password: str = Field(min_length=8, max_length=128)


class UserUpdateRequest(BaseModel):
    role: RoleType | None = None
    status: UserStatusType | None = None
    displayName: str | None = Field(default=None, min_length=1, max_length=200)


class ProjectItem(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    summary: str = Field(default="", max_length=1000)
    skills: list[str] = Field(default_factory=list)


class ExperienceItem(BaseModel):
    organization: str = Field(min_length=1, max_length=160)
    role: str = Field(min_length=1, max_length=160)
    duration: str = Field(default="", max_length=80)
    summary: str = Field(default="", max_length=1000)


class StudentUpdateRequest(BaseModel):
    # Editable by student
    skills: list[str] | None = None
    projects: list[ProjectItem] | None = None
    experience: list[ExperienceItem] | None = None
    expectedVersion: int | None = None

    # Academic fields (only permitted for placement_officer / university_admin)
    department: str | None = None
    graduationYear: int | None = None
    cgpa: float | None = None
    cgpaScale: float | None = None
    backlogCount: int | None = None
    academicSource: str | None = None


class ResumeUploadInitRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    mimeType: str = Field(min_length=1, max_length=120)
    sizeBytes: int = Field(gt=0)


class ResumeUploadCompleteRequest(BaseModel):
    resumeId: str
    initiateParsing: bool = False


class MinimumCgpaRule(BaseModel):
    value: float
    scale: float = 10.0


class CriteriaPayload(BaseModel):
    minimumCgpa: MinimumCgpaRule | None = None
    allowedBranches: list[str] | None = None
    graduationYears: list[int] | None = None
    maximumBacklogs: int | None = None
    requiredSkills: list[str] | None = None
    minimumProjectsCount: int | None = None
    minimumExperienceCount: int | None = None


class OpportunityCreateRequest(BaseModel):
    companyName: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    locations: list[str] = Field(default_factory=list)
    compensation: dict[str, Any] | None = None
    applicationDeadline: datetime
    criteria: CriteriaPayload = Field(default_factory=CriteriaPayload)
    assignedRecruiterIds: list[str] = Field(default_factory=list)


class OpportunityUpdateRequest(BaseModel):
    companyName: str | None = Field(default=None, min_length=1, max_length=200)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1)
    locations: list[str] | None = None
    compensation: dict[str, Any] | None = None
    applicationDeadline: datetime | None = None
    status: OpportunityStatusType | None = None
    criteria: CriteriaPayload | None = None


class EligibilityPreviewRequest(BaseModel):
    criteria: CriteriaPayload


class RecruiterAssignRequest(BaseModel):
    recruiterUserId: str


class ApplicationSubmitRequest(BaseModel):
    acknowledgementVersion: str = Field(min_length=1, max_length=80)
    resumeId: str | None = None


class ApplicationTransitionRequest(BaseModel):
    toStatus: str = Field(min_length=1, max_length=30)
    reason: str | None = Field(default=None, max_length=500)
    expectedVersion: int = Field(ge=1)


class ApplicationNoteRequest(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    visibility: Literal["review_team"] = "review_team"


class ApplicationWithdrawRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class AnnouncementRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=2000)
    audience: Literal["all_eligible", "all_applicants"] = "all_applicants"
    previewOnly: bool = False


class ExportCreateRequest(BaseModel):
    exportType: Literal["placements_summary", "applications_roster"] = "applications_roster"
    department: str | None = None
    graduationYear: int | None = None
    opportunityId: str | None = None


class MatchSummaryRequest(BaseModel):
    studentId: str | None = None
    applicationId: str | None = None


class InstitutionPolicyUpdateRequest(BaseModel):
    allow_needs_review_apply: bool | None = None
    withdrawal_allowed_statuses: list[str] | None = None
    recruiter_visible_fields: list[str] | None = None
    confirmed_placement_statuses: list[str] | None = None
    acknowledgement_version: str | None = None
    retention_days: int | None = Field(default=None, ge=1)
    recruiter_can_create_opportunity: bool | None = None
    allowed_stages: list[str] | None = None
