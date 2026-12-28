import json
from django.apps import apps
from django.db import transaction

# Source data: final B1-B34 subcheck JSON supplied for this task.
DATA = json.loads(r'''
[
  {
    "checklist_id": 243,
    "code": "B1",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Review whether an enterprise-wide data mapping exercise has been conducted and documented",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 244,
    "code": "B2",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Determine whether the organisation uses a Consent Manager",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify Consent Manager registration with the Data Protection Board of India, if used",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 245,
    "code": "B3",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify registration conditions and obligations when the auditee itself operates as a Consent Manager",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 246,
    "code": "B4",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify whether standardized consent forms are formally documented",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify consent form version control",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Identify and capture consent form evidence where available",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-04",
          "result_key": "forms",
          "json_path": "step_04.forms[*].evidence.items[*]",
          "related_keys": [
            "step_04.forms[*].form.action",
            "step_04.forms[*].form.method",
            "step_04.forms[*].status",
            "step_04.forms[*].evidence.items[*].evidence_type",
            "step_04.forms[*].evidence.items[*].capture_status"
          ],
          "mapping_rule": "The scanner can identify and attach captured form evidence; this does not prove formal standardization or version control."
        }
      }
    ]
  },
  {
    "checklist_id": 247,
    "code": "B5",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Detect whether a notice is present for identified personal-data collection fields",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-02",
          "result_key": "notice_results",
          "json_path": "notice_results[*].notice_found",
          "related_keys": [
            "summary.total_pii",
            "summary.notice_found",
            "summary.notice_not_found",
            "notice_results[*].name",
            "notice_results[*].page_url",
            "notice_results[*].position"
          ],
          "mapping_rule": "COMPLIANCE when notice_found is true for all detected fields; NON_COMPLIANCE when notice_not_found > 0; PARTIAL for mixed results."
        }
      },
      {
        "subcheck_id": null,
        "name": "Verify notice version control",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 248,
    "code": "B6",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify that the notice explains how consent can be withdrawn",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 249,
    "code": "B7",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Identify any processing-purpose information detected by the scanner",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-05",
          "result_key": "processing_activities",
          "json_path": "step_05.processing_activities[*]",
          "related_keys": [
            "step_05.summary.total_processing_activities",
            "step_05.summary.consent_dependent",
            "step_05.summary.necessary_service_processing"
          ],
          "mapping_rule": "Report identified processing activities only. An empty list means no activities were detected in this result; it does not prove that purpose disclosure is compliant."
        }
      },
      {
        "subcheck_id": null,
        "name": "Manually verify that each collection purpose is clearly disclosed to the Data Principal",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 250,
    "code": "B8",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify that the authorised representative contact information is published in the application",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 251,
    "code": "B9",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify the age-verification mechanism for children is reasonable, proportionate and risk-based",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify that child consent is obtained and logged before processing",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 252,
    "code": "B10",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify that the Data Principal can deny consent at the point of request",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 253,
    "code": "B11",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify technical controls stop processing after consent withdrawal",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify administrative controls support cessation of processing after withdrawal",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 254,
    "code": "B12",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Review consent request wording for clarity, concision and plain language",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 255,
    "code": "B13",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify consent mechanisms are available in relevant regional languages",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify language accessibility of consent mechanisms",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 256,
    "code": "B14",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Identify the consent withdrawal mechanism and its steps",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Compare withdrawal steps with consent acquisition steps for equivalence or ease",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 257,
    "code": "B15",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify that the notice explains how Data Principals can exercise their rights",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 258,
    "code": "B16",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify that the notice explains how to make a complaint to the Board",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 259,
    "code": "B17",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Identify specified processing purposes detected in scanner results",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-05",
          "result_key": "processing_activities",
          "json_path": "step_05.processing_activities[*]",
          "related_keys": [
            "step_05.summary.total_processing_activities",
            "step_05.summary.consent_dependent"
          ],
          "mapping_rule": "List detected processing activities/purposes for review; this result alone cannot prove separate consent was collected for each purpose."
        }
      },
      {
        "subcheck_id": null,
        "name": "Verify consent is obtained separately for each specified purpose",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 260,
    "code": "B18",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify that a Data Privacy Policy is formally established and disclosed",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify policy content covers purpose, security and DPDP compliance",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify policy review periodicity and publication in the application",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 261,
    "code": "B19",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Determine whether consent is collected by the Data Fiduciary or Data Processor",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 262,
    "code": "B20",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify verifiable parental consent is obtained before processing children’s personal data",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify parental consent is logged",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 263,
    "code": "B21",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify whether personal data is tokenized or encrypted",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 264,
    "code": "B22",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify notice detection and timing for each identified personal-data field",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-02",
          "result_key": "notice_results",
          "json_path": "notice_results[*].notice_found",
          "related_keys": [
            "notice_results[*].name",
            "notice_results[*].page_url",
            "notice_results[*].position"
          ],
          "mapping_rule": "COMPLIANCE when notice_found is true and position is BEFORE_OR_AT for every detected field; NON_COMPLIANCE when any field has notice_found=false or notice is after collection; PARTIAL for mixed results."
        }
      },
      {
        "subcheck_id": null,
        "name": "Verify the notice is comprehensive and standalone",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 265,
    "code": "B23",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Extract detected processing activities/purposes for comparison with the data inventory",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-05",
          "result_key": "processing_activities",
          "json_path": "step_05.processing_activities[*]",
          "related_keys": [
            "step_05.summary.total_processing_activities"
          ],
          "mapping_rule": "Provide detected activity records for comparison; automated result cannot establish that every purpose is mapped to the organisation’s actual inventory."
        }
      },
      {
        "subcheck_id": null,
        "name": "Verify each purpose is clearly stated in the notice and mapped to the actual data inventory",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 266,
    "code": "B24",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify consent records are protected against tampering",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify access to consent forms is restricted",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify safeguards such as encryption, WORM storage and audit trails",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 267,
    "code": "B25",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify Consent Manager accessibility against applicable WCAG criteria",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify Consent Manager interoperability through APIs",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 268,
    "code": "B26",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify identity-verification controls",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify transport security controls",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 269,
    "code": "B27",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify that a Record of Processing Activities is maintained",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify ROPA includes purposes, personal-data categories and processing methods",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify ROPA is kept up to date",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 270,
    "code": "B28",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify business contact information is published in the application",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 271,
    "code": "B29",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Identify detected personal-data fields and collection points",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-01",
          "result_key": "summary",
          "json_path": "summary.personal_data_collection_points",
          "related_keys": [
            "summary.personal_data_categories",
            "summary.forms_with_personal_data_collection",
            "summary.pages_with_personal_data_collection",
            "summary.confirmed_personal_data_collection_points",
            "personal_data_summary.category_counts",
            "personal_data_summary.classification_status_counts"
          ],
          "mapping_rule": "Use counts and categories to report detected collection points. Detection alone is not a compliance verdict."
        }
      },
      {
        "subcheck_id": null,
        "name": "Determine whether data is collected directly from the Data Principal or from another source",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Identify the mode of collection (online, assisted, paper, API, upload, IVR, etc.)",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 272,
    "code": "B30",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Identify cookies and browser-storage records found by the scanner",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-13",
          "result_key": "records",
          "json_path": "records[*]",
          "related_keys": [
            "records[*].name",
            "records[*].type",
            "records[*].result",
            "records[*].classification",
            "records[*].reason",
            "records[*].source_page",
            "summary.total",
            "summary.unknown",
            "summary.need_review"
          ],
          "mapping_rule": "Report detected identifiers and their classification. NEED_REVIEW or UNKNOWN results require review and do not prove analytics, behavioural analysis or consent compliance."
        }
      },
      {
        "subcheck_id": null,
        "name": "Determine whether personal data is used for AI, analytics, prediction or behavioural analysis",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 273,
    "code": "B31",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Detect whether Aadhaar is collected, if the scanner explicitly identifies it",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-01",
          "result_key": "summary",
          "json_path": "summary.personal_data_categories",
          "related_keys": [
            "summary.personal_data_collection_points",
            "personal_data_summary.category_counts"
          ],
          "mapping_rule": "Only map when the returned category/findings explicitly identify Aadhaar; the provided summary categories name name, email and phone, so Aadhaar is not established by this sample."
        }
      },
      {
        "subcheck_id": null,
        "name": "Verify lawful necessity and supporting authority for Aadhaar collection",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify Aadhaar processing method and UIDAI AUA/Sub-AUA audit status",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 274,
    "code": "B32",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Identify cookies and storage records found before consent",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-13",
          "result_key": "records",
          "json_path": "records[*]",
          "related_keys": [
            "records[*].name",
            "records[*].type",
            "records[*].result",
            "records[*].classification",
            "records[*].reason",
            "summary.need_review",
            "summary.non_personal"
          ],
          "mapping_rule": "Inventory records only. The supplied STEP-13 output has NEED_REVIEW records and does not establish whether non-essential cookies were blocked until consent."
        }
      },
      {
        "subcheck_id": null,
        "name": "Verify non-essential cookies, trackers and SDKs are blocked until consent",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify essential cookies are disclosed in the notice",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 275,
    "code": "B33",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Verify that notice was provided to Data Principals for pre-commencement consent",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      },
      {
        "subcheck_id": null,
        "name": "Verify timing was as soon as reasonably practicable",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  },
  {
    "checklist_id": 276,
    "code": "B34",
    "sub_checks": [
      {
        "subcheck_id": null,
        "name": "Identify captured notice and form evidence available for sample review",
        "source_module": "CONSENT_MANAGEMENT",
        "evaluation_mode": "AUTOMATED",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": {
          "result_step": "STEP-04",
          "result_key": "forms",
          "json_path": "step_04.forms[*].evidence.items[*]",
          "related_keys": [
            "step_04.forms[*].status",
            "step_04.forms[*].evidence.items[*].evidence_id",
            "step_04.forms[*].evidence.items[*].evidence_type",
            "step_04.forms[*].evidence.items[*].capture_status",
            "step_04.forms[*].evidence.items[*].source_url"
          ],
          "mapping_rule": "List captured or referenced evidence for auditor sampling; screenshots alone do not prove notice delivery and consent were legally obtained."
        }
      },
      {
        "subcheck_id": null,
        "name": "Verify for sampled Data Principals that notice was given and consent was obtained in accordance with the Act and Rules",
        "source_module": null,
        "evaluation_mode": "MANUAL",
        "status": null,
        "comment": "",
        "evidence": null,
        "consent_evidence": [],
        "response_mapping": null
      }
    ]
  }
]
''')

ChecklistItem = apps.get_model("checklists", "ChecklistItem")
SourceModule = apps.get_model("checklists", "SourceModule")
SubCheck = apps.get_model("checklists", "SubCheck")

EXPECTED_CODES = [f"B{i}" for i in range(1, 35)]
assert [item["code"] for item in DATA] == EXPECTED_CODES, "Source JSON must contain B1-B34 in order."
assert sum(len(item["sub_checks"]) for item in DATA) == 64, "Unexpected source subcheck count."

# Resolve existing parent checklist records by stable business keys, not source JSON IDs.
parents = {}
for item in DATA:
    matches = ChecklistItem.objects.filter(
        code=item["code"], version="1.0", domain_id=11
    )
    if matches.count() != 1:
        raise RuntimeError(
            f"Expected exactly one ChecklistItem for {item['code']} "
            f"(version 1.0, domain 11); found {matches.count()}. No rows inserted."
        )
    parents[item["code"]] = matches.get()

# JSON source label CONSENT_MANAGEMENT maps to the existing DB module code CONSENT.
consent_module = SourceModule.objects.get(code="CONSENT", is_active=True)

created = 0
existing = 0
with transaction.atomic():
    for item in DATA:
        parent = parents[item["code"]]
        for sub in item["sub_checks"]:
            source_module = None
            if sub.get("source_module") == "CONSENT_MANAGEMENT":
                source_module = consent_module
            elif sub.get("source_module") is not None:
                raise RuntimeError(
                    f"Unsupported source_module {sub['source_module']!r} in {item['code']}"
                )

            obj, was_created = SubCheck.objects.get_or_create(
                checklist=parent,
                name=sub["name"],
                defaults={
                    "source_module": source_module,
                    "evaluation_mode": sub["evaluation_mode"],
                    "response_mapping": sub.get("response_mapping"),
                },
            )
            if was_created:
                created += 1
            else:
                # Do not silently overwrite existing auditor/configuration data on reruns.
                existing += 1
                if (
                    obj.evaluation_mode != sub["evaluation_mode"]
                    or obj.source_module_id != (source_module.id if source_module else None)
                    or obj.response_mapping != sub.get("response_mapping")
                ):
                    raise RuntimeError(
                        f"Existing subcheck differs from source: {item['code']} - {sub['name']}"
                    )

print(f"B1-B34 population finished. Created: {created}; already present and matching: {existing}.")
print("Total SubChecks for B1-B34:", SubCheck.objects.filter(checklist__code__in=EXPECTED_CODES, checklist__version="1.0", checklist__domain_id=11).count())
