from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field

class DocumentType(str, Enum):
    CONTRACT = "CONTRACT"
    EXPENSE = "EXPENSE"
    EMAIL = "EMAIL"

class KeyValuePair(BaseModel):
    """A generic key-value pair to avoid generic dictionaries in JSON schemas."""
    key: str = Field(..., description="The name of the metadata field.")
    value: str = Field(..., description="The value of the metadata field.")

class DocumentExtraction(BaseModel):
    """Router Agent output schema for document type classification."""
    document_type: DocumentType = Field(
        ..., 
        description="The classified type of the business document."
    )
    metadata: List[KeyValuePair] = Field(
        default_factory=list,
        description="Extracted key metadata fields from the document."
    )

class ComplianceRuleCheck(BaseModel):
    """Results of a specific deterministic compliance rule check."""
    rule_name: str = Field(
        ..., 
        description="The name of the compliance rule verified."
    )
    passed: bool = Field(
        ..., 
        description="Whether the document meets the criteria for this rule."
    )
    details: str = Field(
        ..., 
        description="Detailed explanation of the check outcome, including any missing elements."
    )

class AuditReport(BaseModel):
    """Auditor Agent output schema for deterministic compliance audit."""
    document_type: DocumentType = Field(
        ..., 
        description="The type of the audited document."
    )
    overall_status: str = Field(
        ..., 
        description="Overall status, e.g., 'COMPLIANT' or 'NON_COMPLIANT'."
    )
    checks: List[ComplianceRuleCheck] = Field(
        ..., 
        description="List of specific compliance rules that were checked."
    )
    suggested_remediations: List[str] = Field(
        default_factory=list,
        description="Fix-It checklist containing concrete remediation steps for any failures."
    )

class RemediationApproval(BaseModel):
    """Structured response for Human-in-the-Loop approval stage."""
    approved: bool = Field(
        ..., 
        description="Whether the human approved the suggested remediations."
    )
    notes: Optional[str] = Field(
        None, 
        description="Optional human feedback or reason for approval/rejection."
    )
