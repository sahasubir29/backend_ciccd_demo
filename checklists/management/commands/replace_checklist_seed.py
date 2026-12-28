"""
Embedded DPDP checklist seed data extracted from checklist.xlsx.

Install at:
    checklists/management/commands/replace_checklist_seed.py

Run preview:
    python manage.py replace_checklist_seed --dry-run

Replace current checklist master data:
    python manage.py replace_checklist_seed --replace

No Excel workbook is required at runtime.

Safety:
- Stops if checklist items are referenced by AuditChecklistResult or
  AutomatedChecklistResult, to preserve audit history.
- ChecklistEvidence mappings for deleted ChecklistItems cascade as configured
  in the model. Back up the database before replacement.
- Excel identifiers are written to ChecklistItem.code.
- Levels remain embedded in the source data because ChecklistItem has no level field.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from checklists.models import (
    AuditChecklistResult,
    AutomatedChecklistResult,
    ChecklistDomain,
    ChecklistItem,
)

REMEDIAL_PLACEHOLDER = "Will be updated soon"
DEFAULT_VERSION = "1.0"

# Data extracted from the uploaded Excel workbook. This is the seed payload;
# the command does not read an Excel file.
SEED_DATA = {
  "domains": [
    "Governance and Oversight",
    "Consent Management and Processing - Section 6, Chapter II",
    "Data Minimization and Purpose Limitation",
    "Data Accuracy and Retention -Section 8(7), Chapter II",
    "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
    "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
    "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
    "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
    "Employee Training and Awareness",
    "Data Processing Obligations (Section 4, Chapter II)",
    "Data Processor",
    "Children and persons with disability",
    "Legitimate Uses without consent and Exemptions"
  ],
  "items": [
    {
      "domain": "Governance and Oversight",
      "excel_identifier": "A1",
      "clause": "Section 8 (General) & Section 10 (SDF)",
      "description": "Has the organization formally established, approved, and implemented a comprehensive Data Protection Policy?",
      "level": "L1"
    },
    {
      "domain": "Governance and Oversight",
      "excel_identifier": "A2",
      "clause": "Section 15 (Chapter III)",
      "description": "verify whether procedures exist to document and report  Data Principal (DP) duty violations are handled as per law?",
      "level": "L1"
    },
    {
      "domain": "Governance and Oversight",
      "excel_identifier": "A3",
      "clause": "Section  33;  34",
      "description": "Are monetary penalties imposed by the Board tracked, reported to management, and paid into the Consolidated Fund of India as required?                          Note : Applicable only where a penalty order has been issued",
      "level": "L3"
    },
    {
      "domain": "Governance and Oversight",
      "excel_identifier": "A4",
      "clause": "Section 3",
      "description": "Does the DPDP Act apply to the processing under audit (digital personal data, or non-digital data subsequently digitised, processed within India; or processing outside India in connection with offering goods or services to Data Principals in India), and has the organisation documented this applicability assessment?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B1",
      "clause": "Section 2(x);  8(1)",
      "description": "Has the organisation conducted an enterprise-wide data mapping exercise identifying all personal data flows, systems and stakeholders?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B2",
      "clause": "Section 6(7) & 6(9)",
      "description": "Does the organisation use a Consent Manager (CM)? If yes, is the CM registered with the Data Protection Board of India?  Note: use of a Consent Manager is optional under Section 6(7); mark Not Applicable where none is used.",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B3",
      "clause": "Rule 4; First Schedule",
      "description": "Where the auditee is itself a Consent Manager, does it meet the conditions of registration and obligations under Rule 4 and the First Schedule? (Where the auditee only uses a registered Consent Manager, mark Not Applicable and rely on B2.)",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B4",
      "clause": "Section 5(1) & Section 6(1)",
      "description": "Are standardized, formally documented consent forms utilized to securely capture informed consent with version controls?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B5",
      "clause": "Rule-3",
      "description": "Is notice presented to the Data Principal and whether version controls are available for the same?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B6",
      "clause": "Rule-3 C(II)",
      "description": "Does the notice contain the data related to withdrawal of consent",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B7",
      "clause": "Section 5(1)(i)",
      "description": "Is the explicit purpose of data collection transparently and comprehensively disclosed to the Data Principal (DP)?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B8",
      "clause": "Section 8(9)& rule-9",
      "description": "Is the contact information of the authorized representative of the Data Fiduciary (DF) made available in the application?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B9",
      "clause": "Section 9(1) & Rule 10",
      "description": "What verifiable mechanisms does the Data Fiduciary (DF) employ to validate the Data Principal (DP) when obtaining consent for data pertaining to children?  a. verify whether the age verification mechanism is reasonable, proportionate, and risk-based, rather than requiring a specific technology.",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B10",
      "clause": "Section 6(1)",
      "description": "Is a provision in place to allow the Data Principal to formally deny consent at the point of request (in addition to later withdrawal)?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B11",
      "clause": "Section 6(4) & Section 6(6)",
      "description": "What technical and administrative controls ensure the immediate cessation of data processing upon the withdrawal of consent?",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B12",
      "clause": "Section 6(3)",
      "description": "Are all consent requests drafted using clear, concise, and plain language that is easily comprehensible?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B13",
      "clause": "Section 5(3)",
      "description": "Are consent mechanisms localized and accessible in multiple regional languages as required?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B14",
      "clause": "Section 6(4)",
      "description": "Are formal mechanisms provisioned to allow Data Principals (DPs) to withdraw consent utilizing steps that are equivalent to or easier than the consent acquisition process?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B15",
      "clause": "Section 5(1)(ii)",
      "description": "Is the information of how Data Principal (DP) can exercise their rights mentioned in notice?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B16",
      "clause": "Section 5(1)(iii)",
      "description": "Is the information of how to make a complaint to the Board included in the Notice?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B17",
      "clause": "Section 6(1)",
      "description": "Is consent obtained separately for each specified purpose of data processing?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B18",
      "clause": "Implied/Expected but not Explicitly mentioned",
      "description": "Has the organization formally established a Data Privacy Policy disclosed by the Data Fiduciary (DF) to inform the Data Principal (DP) about the purpose, security and compliance to Digital Personal Data Protection Act (DPDPA) is ensured and is it reviewed periodically and published in the application?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B19",
      "clause": "Generic Check",
      "description": "Is consent given by the Data Principal (DP) on the platform collected by                                                                                                   a.Data Fiduciary                                                                                                     b. Data Processors",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B20",
      "clause": "Section 9(1)",
      "description": "Is verifiable parental consent strictly obtained and logged before processing personal data of individuals below the age of 18 (children)?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B21",
      "clause": "Rule 6(a)",
      "description": "Does the Data Principal personal data is mapped to tokens or any encryption is used?",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B22",
      "clause": "Section 5(1)",
      "description": "Has a comprehensive and standalone privacy notice been formally presented to the Data Principal (DP) prior to the collection of personal data?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B23",
      "clause": "Section 5(1)(i)",
      "description": "Does the notice clearly and unambiguously state each specific purpose for data processing and the same is  mapped to the organization's actual data inventory ?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B24",
      "clause": "Implied Technical Control",
      "description": "Are safeguards implemented to prevent tampering with consent records and unauthorised access to consent forms (e.g., WORM storage, encryption, audit trails)?",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B25",
      "clause": "Implied Technical Control",
      "description": "Is the Consent Manager (CM) platform accessible (Web Content Accessibility Guidelines (WCAG)) and interoperable (Application Programming Interfaces (APIs))?",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B26",
      "clause": "Section 8(5) & Implied Technical Control",
      "description": "Are security controls implemented for identity verification & transport security?",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B27",
      "clause": "Section 8(1) & 8(4) (implied; good practice)",
      "description": "Does the organization maintain a Record of Processing Activities (ROPA) that includes purposes of processing, categories of personal data and methods of processing and is it updated?",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B28",
      "clause": "rule 9",
      "description": "Is the business contact information published in the application?",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B29",
      "clause": "Section 5(1)(i); Rule 3",
      "description": "Is personal data collected directly from the Data Principal or from another source? If from another source, identify the source(s). Specify the mode of collection (online self-service, assisted/CSC, digitised paper form, API pull, bulk upload, IVR).",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B30",
      "clause": "Section 5(1)(i); Section 6(1)",
      "description": "Does the application, website, or AI/ML system use cookies or any such online identifiers? (use of personal data for analytics activities)    or     Is personal data collected being used for processing involve AI, analytics, prediction, behavioural analysis ?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B31",
      "clause": "Section 6(1); Aadhaar Act, 2016 (Sections 7, 8, 29)",
      "description": "Is Aadhaar number collected? If yes: (a) is its collection necessary and backed by law (notification under Section 7 of the Aadhaar Act, or approval under the Aadhaar Authentication for Good Governance Rules, 2020); (b) how is it processed (OTP/biometric authentication, e-KYC, offline XML/QR verification); and (c) has the UIDAI AUA/Sub-AUA audit been performed?",
      "level": "L2"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B32",
      "clause": "Section 6(1); Section 5(1)",
      "description": "Are non-essential cookies, trackers and SDKs blocked until the Data Principal gives consent, and are essential cookies disclosed in the notice?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B33",
      "clause": "Section 5(2)",
      "description": "For personal data processed on the basis of consent given before the commencement of the Act, has a notice under Section 5(2) been given to the Data Principals as soon as reasonably practicable?",
      "level": "L1"
    },
    {
      "domain": "Consent Management and Processing - Section 6, Chapter II",
      "excel_identifier": "B34",
      "clause": "Section 6(10)",
      "description": "Can the organisation demonstrate, for a sample of Data Principals, that a notice was given and consent was obtained in accordance with the Act and the Rules?",
      "level": "L2"
    },
    {
      "domain": "Data Minimization and Purpose Limitation",
      "excel_identifier": "C1",
      "clause": "Section 6(1)",
      "description": "Does the organization collect only the minimum amount of personal data necessary for the specified purpose(s)?                                                                                                                                            a. Verify that optional data fields are clearly distinguished from mandatory fields, preventing unnecessary collection of personal data.",
      "level": "L2"
    },
    {
      "domain": "Data Minimization and Purpose Limitation",
      "excel_identifier": "C2",
      "clause": "Section 8 and rule-3(b)(ii)",
      "description": "Has the organization clearly identified, documented, and kept up to date the purpose(s) for which personal data is processed?                                                                                                a. Verify that every documented processing purpose is reflected consistently across the notice, consent records, internal documentation, and system implementation.",
      "level": "L2"
    },
    {
      "domain": "Data Minimization and Purpose Limitation",
      "excel_identifier": "C3",
      "clause": "Section 8(7) & rule-8",
      "description": "Are periodic reviews conducted for data relevance?",
      "level": "L2"
    },
    {
      "domain": "Data Minimization and Purpose Limitation",
      "excel_identifier": "C4",
      "clause": "Section 4(1) & Section 6(1)",
      "description": "Is personal data collected for specified, explicit and legitimate purposes, and ensured not to be further processed in a manner incompatible with those purposes?                                                            a.Whether controls exist to prevent function creep, i.e., reuse of personal data for new purposes without fresh notice and, where applicable, fresh consent.",
      "level": "L2"
    },
    {
      "domain": "Data Minimization and Purpose Limitation",
      "excel_identifier": "C5",
      "clause": "Section 4 & Section 5(1)(i)",
      "description": "Does the organization map every data item collected to a specific, documented and lawful purpose?",
      "level": "L1"
    },
    {
      "domain": "Data Minimization and Purpose Limitation",
      "excel_identifier": "C6",
      "clause": "Section 6(1)",
      "description": "Are there mechanisms to ensure personal data is not repurposed or processed for any secondary use without obtaining fresh notice and consent except for Certain Legitimate Uses?",
      "level": "L2"
    },
    {
      "domain": "Data Minimization and Purpose Limitation",
      "excel_identifier": "C7",
      "clause": "Section 7",
      "description": "verify whether data collected under one legal basis (e.g., employment or legal obligation) is prevented from being processed under another incompatible basis without satisfying the Act.",
      "level": "L2"
    },
    {
      "domain": "Data Minimization and Purpose Limitation",
      "excel_identifier": "C8",
      "clause": "Section 6(1); Section 8(7)",
      "description": "Are all personal data elements collected actually stored? Specify the categories of personal data stored and the storage format (structured database, scanned images/PDF, file store, logs, physical records), and verify that data meant to be discarded after verification is not retained.",
      "level": "L2"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D1",
      "clause": "Section 8(3)",
      "description": "Review and verify whether personal data is accurate and up-to-date and adequate?                                                              a. when personal data is likely to be used for decisions affecting the Data Principal or disclosed to another Data Fiduciary.",
      "level": "L2"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D2",
      "clause": "Section 8(7)",
      "description": "Does the organization have a defined data retention policy specifying how long personal data is retained and the criteria for its deletion or anonymization?                      a. The retention policy should clearly define different retention periods for different categories of personal data, rather than prescribing a single organizational retention period.",
      "level": "L2"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D3",
      "clause": "Rule 8",
      "description": "What is the defined process and procedure for deleting or anonymizing personal data once the retention period has expired?                                                                             a.whether anonymization techniques are irreversible and whether anonymized data can reasonably be re-identified.",
      "level": "L1"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D4",
      "clause": "Rule 8 (2)",
      "description": "Has the organization formally established a mechanism to notify users at least 48 hours in advance before their personal data is deleted?  Note: Applicable to Data Fiduciaries of the classes in the Third Schedule (Rule 8(1)); mark Not Applicable otherwise.",
      "level": "L2"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D5",
      "clause": "Rule 8 / Third Schedule",
      "description": "Does the organization fall under any of the following operational categories?",
      "level": "L1"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D6",
      "clause": "Section 8(7)",
      "description": "Are there  any verified legal, regulatory, or contractual obligations that require the organization to retain personal data beyond the defined retention period?",
      "level": "L2"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D7",
      "clause": "Generic Check",
      "description": "Has the organization documented and mapped data retention timelines across all databases, applications and storage systems, including third-party/cloud systems and unstructured repositories (file shares, e-mail, scanned documents, shared drives)?",
      "level": "L2"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D8",
      "clause": "Rule 6(1)(e)and Rules  8(3); Seventh Schedule",
      "description": "Are processing logs, associated traffic data and personal data retained for a minimum of one year from the date of processing (Seventh Schedule purposes)?",
      "level": "L2"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D9",
      "clause": "Rules  8(1); Third Schedule",
      "description": "For organisations in Third Schedule categories (e-commerce entities ≥2 cr users; online gaming intermediaries ≥50 lakh users; social media intermediaries ≥2 cr users): is the three-year erasure window being tracked and enforced?",
      "level": "L2"
    },
    {
      "domain": "Data Accuracy and Retention -Section 8(7), Chapter II",
      "excel_identifier": "D10",
      "clause": "Section 8(5); Section 8(7)",
      "description": "Where storage media or records containing personal data are disposed of through third-party vendors (e-waste, shredding, media destruction), are the vendors contractually bound to secure destruction and are destruction certificates obtained?",
      "level": "L2"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E1",
      "clause": "Section 11(1)",
      "description": "Are Data Principal Access Requests fulfilled within prescribed Service Level Agreement (SLA)?",
      "level": "L2"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E2",
      "clause": "Section 11(1)(a) & (b)",
      "description": "Does the  information shared by Data Fiduciary (DF) to the Data Principal (DP) cover these content?                 1.Summary of personal data and processing activities.  2. Data processors with whom the data is shared and the shared data description  3. any other information related to personal data and it’s processing",
      "level": "L1"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E3",
      "clause": "Section 12(1)",
      "description": "Has the organization formally established a workflow to correct/complete/update/erase data?",
      "level": "L1"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E4",
      "clause": "Section 12(1)",
      "description": "How do you rectify inaccurate personal data and having incomplete personal data completed",
      "level": "L2"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E5",
      "clause": "Section 12(2)",
      "description": "Are inaccuracies and incompleteness corrected within Service Level Agreement (SLA)?",
      "level": "L2"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E6",
      "clause": "Section 12(3) & Rule 8",
      "description": "Do deletion workflows trigger upon withdrawal or purpose completion?",
      "level": "L2"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E7",
      "clause": "Section 12(3) & Rule 8",
      "description": "Verify if the organization adheres to timelines for responding to data erasure requests.",
      "level": "L1"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E8",
      "clause": "Section 14(1)",
      "description": "Has the organization formally established a process for nominating representatives who can exercise rights in relation to the Data Principal (DP)’s personal data in the event of their death or incapacity?",
      "level": "L1"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E9",
      "clause": "Rule 14(2) & rule 11",
      "description": "Is incapacity handling documented in case of nomination?",
      "level": "L2"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E10",
      "clause": "Section 13 & Rule 9",
      "description": "Is a formalized helpdesk or ticketing system securely available to Data Principals (DPs) for lodging queries and grievances?",
      "level": "L1"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E11",
      "clause": "Section 13",
      "description": "Are grievances answered within the prescribed Service Level Agreement (SLA)?",
      "level": "L1"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E12",
      "clause": "Section 13 & Section 19",
      "description": "Do responses state escalation path and Board recourse?",
      "level": "L2"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E13",
      "clause": "Generic Check",
      "description": "Is there an escalation matrix upto Data Protection Officer (DPO)?",
      "level": "L1"
    },
    {
      "domain": "Rights of Data Principals (DPs) and Grievance Redressal (Section 11, Chapter III)",
      "excel_identifier": "E14",
      "clause": "Section 11(1)9(a) and (b)",
      "description": "Are third-party details redacted appropriately?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F1",
      "clause": "Section 8(5) , Rule6",
      "description": "Are technical and organizational safeguards in place for data breach?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F2",
      "clause": "Section 8(5) , Rule6",
      "description": "Are security measures inplace for securing personal data at different stages in the application?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F3",
      "clause": "Section 8(5) , Rule6",
      "description": "Verify if appropriate measures to control access to such data processing  system are in place?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F4",
      "clause": "Section 8(5)  & Rule 6(1)c & 6(1)e",
      "description": "Verify the access to personal data is logged for monitoring purpose.",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F5",
      "clause": "Section 8(5) , Rule 6",
      "description": "Verify if backup is available for personal data, access to backup repositories is restricted to authorised personnel, and access to backups is logged?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F6",
      "clause": "Section 8(6)",
      "description": "Is there any data breach faced by Data Fiduciary (DF) earlier?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F7",
      "clause": "Section 8(6) & Rule 7",
      "description": "Verify how data principal is informed about the breach?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F8",
      "clause": "Rule-7(1)",
      "description": "Is the notification to Data Principal about the Breach includes the following information mentioned as per the rule-7(1)     (a) a description of the breach, including its nature, extent and the timing of its occurrence; \n(b) the consequences relevant to her, that are likely to arise from the breach; \n(c) the measures implemented and being implemented by the Data Fiduciary, if any, to mitigate risk; \n(d) the safety measures that she may take to protect her interests; and \n(e) business contact information of a person who is able to respond on behalf of the Data Fiduciary, to \nqueries, if any, of the Data Principal.",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F9",
      "clause": "Section 8(6)  & Rule 7(2)(b)",
      "description": "Verify how data fiduciary is informing Data Protection Board  within expected(72 hours as mentioned in the rules) timeframe?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F10",
      "clause": "Rule-7(2)",
      "description": "Does the breach notification to the board include the following details as per rule-7(2)                                                    (i) \nupdated and detailed information in respect of such description; \n(ii) the broad facts related to the events, circumstances and reasons leading to the breach; \n(iii) measures implemented or proposed, if any, to mitigate risk;  \n(iv) any findings regarding the person who caused the breach;  \n(v) remedial measures taken to prevent recurrence of such breach; and \n(vi) a report regarding the intimations given to affected Data Principals.",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F11",
      "clause": "Generic Check",
      "description": "Review and verify for effective reporting mechanisms for data protection compliance, including how non-compliance issues are escalated and resolved.",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F12",
      "clause": "Section 8(5)  & Rule6",
      "description": "Are reasonable safeguards implemented and tested (Vulnerability Assessment (VA)/Penetration Testing (PT), backups, Disaster Recovery (DR))?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F13",
      "clause": "Section 8(6) & Rule 7",
      "description": "Has the organization formally established a breach notification Standard Operating Procedure (SOP) with timelines & templates?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F14",
      "clause": "Section 8(5) & Section 8(6)",
      "description": "Are all incidents logged with root cause and remediation?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F15",
      "clause": "Section 8(5)",
      "description": "Can priority mitigations be executed and evidenced?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F16",
      "clause": "Section 7(h)",
      "description": "Are processing logs maintained for personal data processed without consent to ensure safety of, or provide assistance or services to, individuals during a disaster or breakdown of public order?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F17",
      "clause": "Technical Control",
      "description": "Are privacy and security controls integrated in Software Development LifeCycle?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F18",
      "clause": "Section 8(5)",
      "description": "Is TLS enforced for all external/internal transfers?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F19",
      "clause": "Section 8(5)",
      "description": "Is encryption at rest enabled for all data stores?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F20",
      "clause": "Rules  6(1)(d); Section- 8(5)-Sec-4",
      "description": "Are backups encrypted, tested for restorability and retained per the data retention policy?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F21",
      "clause": "Section 8(5)",
      "description": "Are periodic Vulnerability Assessment (VA)/Penetration Testing (PT) scans performed and remediated?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F22",
      "clause": "Section 8(5)",
      "description": "Is the Incident Response Manual tested against simulated attacks.",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F23",
      "clause": "Section 8(5)",
      "description": "How do you ensure compliance with the Digital Personal Data Protection (DPDP) Act when using outdated components in the processing of personal data, and what measures are taken to mitigate any associated risks?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F24",
      "clause": "Section 8(5)",
      "description": "Is there an Information Security Management System (ISMS) and periodic internal audits conducted?",
      "level": "L3"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F25",
      "clause": "Section 8(2)",
      "description": "Is a data processing inventory maintained listing all Data Processors, processing activities, contract status and last review date?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F26",
      "clause": "Section 36; Rule 23; Seventh Schedule",
      "description": "Is there a documented process for responding to a Section 36 / Rule 23 information request, including a non-disclosure direction?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F27",
      "clause": "Section 8(5)",
      "description": "Is personal data processed using appropriate technical and organizational measures to ensure its security, including protection against unauthorized or unlawful processing, and against accidental loss, destruction, or damage?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F28",
      "clause": "Section 8(4)",
      "description": "Are technical and organizational measures documented and reviewed periodically?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F29",
      "clause": "Section 8(5); Rule 6(1)",
      "description": "Has a Data Security Audit (e.g., by a CERT-In empanelled auditor, or an ISO/IEC 27001 certification audit) covering the hosting facility been conducted?  a. If yes, verify from the audit report that physical access controls for server rooms or data centres hosting personal data are in place and that findings are closed.  b. If no, verify the physical access controls directly (access cards/biometrics, visitor register, CCTV, restricted entry, periodic access review).",
      "level": "L3"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F30",
      "clause": "Section 8(5); Rule 6(1)(b)",
      "description": "Is automatic session timeout implemented for all applications and administrative consoles processing personal data?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F31",
      "clause": "Section 8(5); Rule 6(1)(b)",
      "description": "Are inactive user and privileged accounts deactivated or removed after a defined period of inactivity?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F32",
      "clause": "Section 8(5); Rule 6(1)(a)",
      "description": "Which data elements (e.g., Aadhaar, PAN, bank account, health data) are encrypted, tokenised, masked, pseudonymised or anonymised, and where are the encryption keys stored and managed (KMS/HSM), separately from the data?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F33",
      "clause": "Section 8(5); Aadhaar (Data Security) Regulations, 2016; UIDAI circulars",
      "description": "Where Aadhaar numbers are stored, is an Aadhaar Data Vault with reference-key tokenisation and HSM-based key management implemented, and is the full Aadhaar number masked in all displays and outputs?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F34",
      "clause": "Section 8(5); Section 8(6); Rule 7",
      "description": "Is a designated personal data breach response team constituted, with documented roles and responsibilities, and is there an internal mechanism for personnel and Data Processors to report and escalate suspected breaches to that team?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F35",
      "clause": "Section 5(1)(i); Section 6(1); Section 8(1)",
      "description": "For each AI/ML system (including third-party AI services) processing personal data, are the purpose, the categories of personal data used for training and for inference, and the source of training data documented?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F36",
      "clause": "Section 8(5); Rule 6(1)",
      "description": "Are access controls, authentication and encryption applied to AI/ML models, training datasets, prompt/output logs and inference endpoints that contain or process personal data?",
      "level": "L2"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F37",
      "clause": "Section 8(4); Section 8(5)",
      "description": "Are applications, websites and AI/ML systems processing personal data periodically tested and reviewed for privacy risks (e.g., excess collection, leakage of personal data in outputs) and, for AI/ML systems, for bias or unfair outcomes affecting Data Principals?",
      "level": "L3"
    },
    {
      "domain": "Data Protection Measures (Technical Safeguards) and Breach Management -  Section 8(5), Chapter II",
      "excel_identifier": "F38",
      "clause": "Section 8(4); Section 10(2)(c)(i) & Rule 13(1) for SDF",
      "description": "Is a Data Protection Impact Assessment carried out before a new or significantly changed application, website or AI/ML system goes live?  Note: mandatory once in every twelve months for Significant Data Fiduciaries (Rule 13(1)); good practice for others.",
      "level": "L2"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G1",
      "clause": "Section 10(1)",
      "description": "Has the Organization been designated as Significant Data Fiduciary (SDF) as per central govt assessment/notification.",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G2",
      "clause": "Section 10(2)(b)",
      "description": "Is an independent data auditor appointed are there any conflict of interest's noticed ?",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G3",
      "clause": "Section 10(2)(c)(ii)",
      "description": "Are internal data protection audits systematically conducted on a periodic basis to thoroughly assess continuous compliance with the Digital Personal Data Protection (DPDP) Act and tracked to closure?",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G4",
      "clause": "Section 10(2)(c)(i)  & Rule 13",
      "description": "Is Data Protection Impact Assessments (DPIAs) formally conducted and documented annually for all the processing activities?",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G5",
      "clause": "Rule 13(2)",
      "description": "Has the person carrying out the Data Protection Impact Assessment and audit furnished to the Board a report containing the significant observations of the DPIA and audit?",
      "level": "L2"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G6",
      "clause": "Section 10(2)(a)(i) & rule -9",
      "description": "Is a Data Protection Officer (DPO) formally appointed to represent the Significant Data Fiduciary (SDF)?                     a. Is the contact details of the DPO made available in the application to address data processing related queries",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G7",
      "clause": "Section 10(2)(a)(iii)",
      "description": "Is the Data Protection Officer (DPO) an individual responsible to the Board of Directors or similar governing body of the Significant Data Fiduciary?",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G8",
      "clause": "Section 10(2)(a)(iv)",
      "description": "Is Data Protection Officer (DPO) listed as grievance Point of Contact?",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G9",
      "clause": "Section 10(2)(c)(iii)",
      "description": "Are any additional mandated measures implemented?",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G10",
      "clause": "Rules  13(3)",
      "description": "Is due diligence conducted on algorithmic software (for hosting/display/uploading/sharing/transmission of personal data) to verify it does not pose a risk to Data Principal rights?",
      "level": "L3"
    },
    {
      "domain": "Compliance as a Significant Data Fiduciary (SDF) -  Section 10, Chapter II",
      "excel_identifier": "G11",
      "clause": "Rules  13(4)",
      "description": "Are cross border data transfers requirements for SDF-specified personal data (per Central Government notification based on committee recommendations) being implemented?",
      "level": "L3"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H1",
      "clause": "Section 16  & Section 8(2)",
      "description": "Does the data processor transfer or share data cross border?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H2",
      "clause": "Section 16",
      "description": "If data is not shared cross border, is there evidence to ensure the same?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H3",
      "clause": "Section 8(5) & Section 5(1), Rule 6",
      "description": "When transferring or disclosing personal information are technical safeguards inplace, do you encrypt data and only send necessary data?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H4",
      "clause": "Section 16(1)",
      "description": "Are cross border data transfers authorized by the Central Government or appropriately safeguarded in addition to preserving Data Principal (DP) rights and legal remedies?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H5",
      "clause": "Section 16(1)  & Rule 15",
      "description": "Are stringent technical and administrative controls actively blocking or restricting cross-border data transfers to explicitly prohibited countries?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H6",
      "clause": "Sectoral Laws",
      "description": "Are data backups stored in the same country where the data was originally received?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H7",
      "clause": "Section 16(2)",
      "description": "Any other applicable laws mapped for each transfer request?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H8",
      "clause": "Section 8(2) & rule-6(1)(f) & rule-15",
      "description": "Do contracts contain transfer restrictions and audit rights?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H9",
      "clause": "Section 8(1); Section 5(1)(i); Section 11(1)(b)",
      "description": "Is personal data shared with other Government Departments or other Data Fiduciaries? If yes, are the purpose of sharing, the data elements shared, the frequency and the mode of transfer (API, SFTP, e-mail, physical media) documented, and is sharing limited to the data necessary for that purpose?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H10",
      "clause": "Section 8(1); Section 8(5)",
      "description": "Is there an inter-departmental MoU or data-sharing agreement for each recurring sharing arrangement, covering purpose limitation, minimisation, security safeguards, retention, deletion and breach intimation?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H11",
      "clause": "Section 8(7)",
      "description": "Is there a mechanism for the receiving Department or Data Fiduciary to confirm erasure of the personal data received once the purpose of sharing is served?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H12",
      "clause": "Section 8(6); Rule 7",
      "description": "Is there a mechanism for personal data breach intimation between the sharing and receiving Departments, so that the responsible Data Fiduciary can meet its Rule 7 obligations?",
      "level": "L2"
    },
    {
      "domain": "Cross-Border Data Transfers and Sharing - Section 16, Chapter IV",
      "excel_identifier": "H13",
      "clause": "Section 16; Section 5(1)(i)",
      "description": "Is the purpose of each cross-border transfer defined and recorded in the transfer register, and is it consistent with the purpose stated in the notice?",
      "level": "L2"
    },
    {
      "domain": "Employee Training and Awareness",
      "excel_identifier": "I1",
      "clause": "Section 8(4)  & Rule 6(1)(g)",
      "description": "Are employees trained on data protection roles?   Review the frequency and effectiveness of data protection training sessions.  Are awareness programs conducted for employees about DPDP Act and its implementation?",
      "level": "L3"
    },
    {
      "domain": "Employee Training and Awareness",
      "excel_identifier": "I2",
      "clause": "Section 8(4)  & Rule 6(1)(g)",
      "description": "Is refresher training conducted at least annually and whenever significant legal or policy changes occur (e.g., new Rules notified)?",
      "level": "L3"
    },
    {
      "domain": "Employee Training and Awareness",
      "excel_identifier": "I3",
      "clause": "Section 8(4)",
      "description": "Do employee onboarding packs include data protection obligations, confidentiality commitments and DPDP Act awareness?",
      "level": "L3"
    },
    {
      "domain": "Employee Training and Awareness",
      "excel_identifier": "I4",
      "clause": "Section 8(2)",
      "description": "Are third-party/vendor staff who process personal data on behalf of the organisation included in training scope?",
      "level": "L3"
    },
    {
      "domain": "Data Processing Obligations (Section 4, Chapter II)",
      "excel_identifier": "J1",
      "clause": "Section 5(1)(i)",
      "description": "Is the  purpose of data collection and processing clearly understandable?",
      "level": "L2"
    },
    {
      "domain": "Data Processing Obligations (Section 4, Chapter II)",
      "excel_identifier": "J2",
      "clause": "Section 8(4) & Rule 6 (RoPA implied; good practice)",
      "description": "Are records of data processing activities maintained?",
      "level": "L2"
    },
    {
      "domain": "Data Processing Obligations (Section 4, Chapter II)",
      "excel_identifier": "J3",
      "clause": "Section 8(2)",
      "description": "How is Data Fiduciary (DF), ensuring that the engaged data processor is complied to Digital Personal Data Protection Act (DPDPA) and rules?",
      "level": "L2"
    },
    {
      "domain": "Data Processing Obligations (Section 4, Chapter II)",
      "excel_identifier": "J4",
      "clause": "Section 8(1) & Section 8(2)",
      "description": "Is accountability documented as per RACI Framework (Responsible, Accountable, Consulted, and Informed) for Data Fiduciary (DF) and processors?",
      "level": "L2"
    },
    {
      "domain": "Data Processing Obligations (Section 4, Chapter II)",
      "excel_identifier": "J5",
      "clause": "Section 8",
      "description": "Are vendors assessed and monitored for data protection?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K1",
      "clause": "Section 8(2)",
      "description": "Do all processors have signed DPAs before processing?",
      "level": "L1"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K2",
      "clause": "Section 8(2)",
      "description": "Are policies and procedures maintained for contracting and conducting due diligence on processors and subprocessors and how Data processor is informing to Data Fiduciary?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K3",
      "clause": "Section 8(4)",
      "description": "Does data processors ensure protection of Data Principal (DP) rights using appropriate technical and organizational measures?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K4",
      "clause": "Section 8(2)",
      "description": "Are all processors governed by a contract that establishes the subject matter of processing, duration of processing, nature and purpose of processing, type of personal data and obligation of the Data Fiduciaries (DFs)?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K5",
      "clause": "Section 8(2), rule-6(1)(f)",
      "description": "Do contracts and SLAs with processors outline cross border data transfers restrictions, ensure confidentiality from persons processing personal data, ensure deletion or return of personal data to Data Fiduciaries (DFs) at the end of services, allow Data Fiduciaries (DFs) to obtain information necessary for audits?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K6",
      "clause": "Rule 5",
      "description": "Do processors act only on documented instructions?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K7",
      "clause": "Rule 5",
      "description": "Are confidentiality obligations signed and enforced?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K8",
      "clause": "Technical Control",
      "description": "Is sub-processor onboarding approved with flow-down clauses?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K9",
      "clause": "Generic Check",
      "description": "Do processors assist Data Fiduciary (DF) to meet obligations promptly?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K10",
      "clause": "Section 8(7)",
      "description": "Is erasure propagated to all processors/recipients, and is a deletion certificate obtained from each Data Processor after completion of processing?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K11",
      "clause": "Rule 6",
      "description": "Do Data Processing Agreement (DPA)/Standard Contractual Clauses (SCCs) include security, sub-processing, breach & deletion terms?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K12",
      "clause": "Section 8(2)",
      "description": "Do processors ensure data protection by design and default in all processing activities?",
      "level": "L2"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K13",
      "clause": "Section 8(2)",
      "description": "Do we rely on third-party service providers or cloud services for handling personal data?",
      "level": "L1"
    },
    {
      "domain": "Data Processor",
      "excel_identifier": "K14",
      "clause": "Rules  6(1)(f); Act  8(2)",
      "description": "Do contracts with Data Processors include explicit obligations to implement the same reasonable security safeguards?",
      "level": "L2"
    },
    {
      "domain": "Children and persons with disability",
      "excel_identifier": "L1",
      "clause": "Section 9(1) & rule 10",
      "description": "Is parental consent collected for the  child related data and is parental consent verified (KYC/token) before processing child related data?",
      "level": "L1"
    },
    {
      "domain": "Children and persons with disability",
      "excel_identifier": "L2",
      "clause": "Section 9(2) & rule 10",
      "description": "Does the child's data collected/processed by Data Fiduciary (DF) will have any detrimental effect to the well-being of a child?",
      "level": "L2"
    },
    {
      "domain": "Children and persons with disability",
      "excel_identifier": "L3",
      "clause": "Section 9(3)",
      "description": "Does the Data Fiduciary (DF) track or engage in behavioural monitoring of children or use targeted advertising directed at children?",
      "level": "L2"
    },
    {
      "domain": "Children and persons with disability",
      "excel_identifier": "L4",
      "clause": "Act  9(4); Rules  12; Fourth Schedule",
      "description": "Are any exemptions from  9(1)/(3) applicable to the organisation (e.g., healthcare, education, childcare transport) — documented with conditions from Fourth Schedule?",
      "level": "L2"
    },
    {
      "domain": "Children and persons with disability",
      "excel_identifier": "L5",
      "clause": "Act  9(4); Rules  12; Fourth Schedule Pt B",
      "description": "What are the exception cases where parental consent is not obtained before processing children's health data — and are these formally documented per Fourth Schedule?",
      "level": "L2"
    },
    {
      "domain": "Children and persons with disability",
      "excel_identifier": "L6",
      "clause": "Rules  12; Fourth Schedule Pt A, item 1",
      "description": "If the organisation is a clinical establishment: is data processing restricted to provision of health services to the child, to the extent necessary for health protection?",
      "level": "L2"
    },
    {
      "domain": "Children and persons with disability",
      "excel_identifier": "L7",
      "clause": "Section 9(1)  and Rule-11(1)",
      "description": "Is lawful guardian consent obtained for processing data of a person with a disability ?",
      "level": "L1"
    },
    {
      "domain": "Children and persons with disability",
      "excel_identifier": "L8",
      "clause": "Section 9(1)",
      "description": "verifying whether parental consent is periodically revalidated, particularly where a child subsequently attains the age of majority and should thereafter exercise rights independently.",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M1",
      "clause": "Section 7(a)-(i)",
      "description": "Have all 'certain legitimate uses' ( 7(a)– 7(i)) been documented with evidence that no separate consent is required for each?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M2",
      "clause": "Section 7(a)",
      "description": "Is voluntary-provided data processed only for the specified purpose unless Data Principal (DP) opts-out?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M3",
      "clause": "Section 7(b); Rules  5; Second Schedule",
      "description": "For State/instrumentality processing under  7(b), are the prescribed subsidy/benefit/service/certificate/licence/permit types documented, and are Second Schedule processing standards applied?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M4",
      "clause": "Section 7(c)",
      "description": "Is processing limited to the lawful function with minimization?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M5",
      "clause": "Section 7(e)",
      "description": "Are court/legal orders tracked and fulfilled accurately?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M6",
      "clause": "Section 7(f)",
      "description": "Is Standard Operating Procedure (SOP) defined and logged when the data principal is facing life threats such as medical emergency.",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M7",
      "clause": "Section 7(g)",
      "description": "Are public health processing controls documented?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M8",
      "clause": "Section 7(i)",
      "description": "Is employee processing documented with confidentiality controls?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M9",
      "clause": "Section  17(2)(a)",
      "description": "Does the entity fall under any government-issued exemption (e.g., national security, public order) — and if so, is the formal legal basis documented?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M10",
      "clause": "Section  17(2)(b); Rules  16",
      "description": "For processing for research, archiving or statistical purposes claimed as exempt, are the Second Schedule standards fully implemented (no DP-specific decisions, anonymisation)?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M11",
      "clause": "Section 17(1)(a)",
      "description": "For legal-right processing cases under  17(1)(a), are they logged with legal basis and scoped to the specific legal right?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M12",
      "clause": "Section 17(1)(b) & 17(1)(c)",
      "description": "Are regulator/law enforcement requests handled via secure, controlled, lawful channels — and logged?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M13",
      "clause": "Section  17(1)(e)",
      "description": "Is M&A data processing (mergers, demergers, amalgamation) compliant with confidentiality requirements and court/tribunal approval under  17(1)(e)?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M14",
      "clause": "Section  17(1)(f)",
      "description": "Are financial default processing cases under  17(1)(f) documented, lawful and within the scope of the Insolvency and Bankruptcy Code definitions?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M15",
      "clause": "Section 17(3)",
      "description": "If the organisation claims the exemption under Section 17(3) (e.g., as a startup), has the Central Government notified it, or its class, under Section 17(3), and are the exempted provisions (Section 5, Section 8(3), Section 8(7), Section 10 and Section 11) formally documented?  Note: DPIIT recognition alone does not confer the exemption.",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M16",
      "clause": "Section 17(4)",
      "description": "For processing by the State or its instrumentalities, are Section 8(7) and Section 12(3), and, where the processing does not involve a decision affecting the Data Principal, Section 12(2), correctly scoped out under Section 17(4)?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M17",
      "clause": "Technical control",
      "description": "Is a compliance monitoring dashboard or equivalent mechanism in place to track the organisation's compliance status across all rules and provisions?",
      "level": "L3"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M18",
      "clause": "Section 33(1)",
      "description": "Is a penalty exposure assessment been documented and placed before management, and has any voluntary undertaking under Section 32 or penalty order under Section 33 been tracked to closure",
      "level": "L3"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M19",
      "clause": "Section 17",
      "description": "Is processing carried out under an applicable exemption restricted to the defined scope and purpose of that exemption?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M20",
      "clause": "Section 17",
      "description": "Have exemptions been evaluated and the same has been evaluated, and is the scope of each exemption formally documented with legal assessment?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M21",
      "clause": "Section 7(d)",
      "description": "Where personal data is disclosed to the State to fulfil an obligation under any law, is the specific law identified and is the disclosure made in accordance with the disclosure provisions of that law?",
      "level": "L2"
    },
    {
      "domain": "Legitimate Uses without consent and Exemptions",
      "excel_identifier": "M22",
      "clause": "Section 17(1)(d)",
      "description": "Does the organisation process personal data of Data Principals not within India under a contract with a person outside India? If yes, is this processing identified and documented, and are Section 8(1) and Section 8(5) obligations still applied to it?",
      "level": "L2"
    }
  ]
}


class Command(BaseCommand):
    help = "Replace ChecklistDomain and ChecklistItem data using embedded DPDP seed data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Explicitly replace current checklist master data.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show seed counts and validate data without modifying the database.",
        )

    def handle(self, *args, **options):
        domains = SEED_DATA["domains"]
        items = SEED_DATA["items"]

        if len(domains) != 13 or len(items) != 185:
            raise CommandError(
                f"Embedded seed data validation failed: {len(domains)} domains, "
                f"{len(items)} items; expected 13 and 185."
            )

        domain_names = set(domains)
        if len(domain_names) != len(domains):
            raise CommandError("Duplicate domain names exist in embedded seed data.")

        for index, item in enumerate(items, start=1):
            if item["domain"] not in domain_names:
                raise CommandError(
                    f"Item {index} points to unknown domain: {item['domain']}"
                )
            if not item["excel_identifier"]:
                raise CommandError(f"Item {index} has an empty Excel identifier.")
            if not item["clause"] or not item["description"]:
                raise CommandError(f"Item {index} has an empty clause or description.")
            if len(item["clause"]) > 255:
                raise CommandError(
                    f"Item {index} clause exceeds ChecklistItem.clause max_length=255."
                )

        item_codes = [(item["domain"], item["excel_identifier"], DEFAULT_VERSION) for item in items]
        if len(item_codes) != len(set(item_codes)):
            raise CommandError(
                "Duplicate Excel identifiers found within a domain/version in seed data."
            )

        self.stdout.write(
            self.style.NOTICE(
                f"Embedded seed data validated: {len(domains)} domains, "
                f"{len(items)} checklist items."
            )
        )

        if options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("Dry run complete; database unchanged."))
            return

        if not options["replace"]:
            raise CommandError(
                "No changes made. Use --dry-run to preview or --replace to replace "
                "the existing checklist master data."
            )

        # Synchronize without deleting master records. Existing checklist items may
        # be referenced by audit comments, evidence, application mappings, or results.
        # Preserve their primary keys and all dependent records.
        created_count = 0
        updated_count = 0

        with transaction.atomic():
            domain_map = {}
            for name in domains:
                domain, _ = ChecklistDomain.objects.get_or_create(
                    name=name,
                    defaults={
                        "description": "",
                        "is_active": True,
                    },
                )
                domain_map[name] = domain

            for source in items:
                domain = domain_map[source["domain"]]
                code = source["excel_identifier"]

                # Prefer the newly introduced stable Excel identifier.
                existing = ChecklistItem.objects.filter(
                    domain=domain,
                    code=code,
                    version=DEFAULT_VERSION,
                )

                if existing.count() > 1:
                    raise CommandError(
                        f"Multiple ChecklistItem rows found for {source['domain']} / "
                        f"{code} / version {DEFAULT_VERSION}."
                    )

                checklist_item = existing.first()

                # Backward compatibility for rows created before ChecklistItem.code
                # was added. Match only an exact legacy domain/clause/description.
                if checklist_item is None:
                    legacy_matches = ChecklistItem.objects.filter(
                        domain=domain,
                        code__isnull=True,
                        clause=source["clause"],
                        description=source["description"],
                        version=DEFAULT_VERSION,
                    )

                    if legacy_matches.count() > 1:
                        raise CommandError(
                            "Ambiguous legacy checklist match for "
                            f"{source['domain']} / {code}. No changes committed."
                        )

                    checklist_item = legacy_matches.first()

                if checklist_item is None:
                    ChecklistItem.objects.create(
                        domain=domain,
                        code=code,
                        clause=source["clause"],
                        description=source["description"],
                        version=DEFAULT_VERSION,
                        status="draft",
                        remedial_suggestion=REMEDIAL_PLACEHOLDER,
                    )
                    created_count += 1
                else:
                    checklist_item.code = code
                    checklist_item.clause = source["clause"]
                    checklist_item.description = source["description"]
                    checklist_item.version = DEFAULT_VERSION
                    checklist_item.save(
                        update_fields=[
                            "code",
                            "clause",
                            "description",
                            "version",
                        ]
                    )
                    updated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                "Checklist synchronization completed: "
                f"{created_count} created, {updated_count} updated. "
                "Existing IDs and related audit data were preserved."
            )
        )
        self.stdout.write(
            self.style.WARNING(
                "This command does not delete checklist items or domains that are "
                "absent from the embedded seed. Excel identifiers are saved to "
                "ChecklistItem.code. Levels (L1/L2/L3) remain in SEED_DATA because "
                "ChecklistItem currently has no level field."
            )
        )
