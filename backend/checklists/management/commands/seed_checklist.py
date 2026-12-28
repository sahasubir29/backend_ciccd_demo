"""
Replace DPACOMPASS checklist master data from an Excel checklist.

Install this file at:
    backend/checklists/management/commands/seed_checklist.py

Run from the Django backend directory:
    python manage.py seed_checklist --excel "E:\\path\\to\\checklist.xlsx" --replace
Optional safe preview:
    python manage.py seed_checklist --excel "E:\\path\\to\\checklist.xlsx" --dry-run

The command only deletes existing ChecklistItem / ChecklistDomain master records.
It refuses to replace checklist items referenced by audit or automated results.
ChecklistEvidence mappings attached to removed items are deleted by the model's
CASCADE relation. Run against a backup/staging DB first.
"""

from pathlib import Path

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


class Command(BaseCommand):
    help = "Replace checklist domains and items from the DPDP checklist Excel file."

    def add_arguments(self, parser):
        parser.add_argument(
            "--excel",
            required=True,
            help="Path to the Excel workbook containing the checklist.",
        )
        parser.add_argument(
            "--sheet",
            default="Sheet1",
            help="Worksheet name (default: Sheet1; use 'DPDP Audit Checklist' for v8.3 workbook).",
        )
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Explicitly replace current ChecklistDomain and ChecklistItem master data.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate and count records without changing the database.",
        )

    def handle(self, *args, **options):
        excel_path = Path(options["excel"]).expanduser()

        if not excel_path.is_file():
            raise CommandError(f"Excel file not found: {excel_path}")

        if not options["replace"] and not options["dry_run"]:
            raise CommandError(
                "No database changes made. Pass --replace to replace the current "
                "checklist data, or --dry-run to validate the workbook."
            )

        domains, items = self._read_excel(excel_path, options["sheet"])

        self.stdout.write(
            self.style.NOTICE(
                f"Validated Excel: {len(domains)} domains, {len(items)} checklist items."
            )
        )

        if options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("Dry run complete. Database unchanged."))
            return

        # Protect audit history. PROTECT on ChecklistItem.checklist can otherwise
        # prevent deletion; this explicit check provides a readable error first.
        referenced_ids = list(
            AuditChecklistResult.objects.values_list("checklist_id", flat=True)
        )
        automated_ids = list(
            AutomatedChecklistResult.objects.values_list("checklist_id", flat=True)
        )
        referenced_ids = set(referenced_ids) | set(automated_ids)

        if referenced_ids:
            raise CommandError(
                f"Replacement stopped: {len(referenced_ids)} existing checklist item(s) "
                "are referenced by audit/automated results. Preserve audit history; "
                "do not delete these records blindly. Use a reviewed migration strategy "
                "or run this seed on a clean database."
            )

        with transaction.atomic():
            # Delete child master records first. Related ChecklistEvidence rows
            # cascade from ChecklistItem according to the model definition.
            ChecklistItem.objects.all().delete()
            ChecklistDomain.objects.all().delete()

            domain_objects = {}
            for domain_name in domains:
                domain_objects[domain_name] = ChecklistDomain.objects.create(
                    name=domain_name,
                    description="",
                    is_active=True,
                )

            created_items = []
            for item in items:
                domain_obj = domain_objects[item["domain"]]
                created_items.append(
                    ChecklistItem(
                        domain=domain_obj,  # persisted FK: item -> domain
                        clause=item["clause"],  # full legal reference from Excel
                        description=item["description"],
                        version=DEFAULT_VERSION,
                        status="draft",
                        remedial_suggestion=REMEDIAL_PLACEHOLDER,
                    )
                )

            ChecklistItem.objects.bulk_create(created_items, batch_size=500)

        self.stdout.write(
            self.style.SUCCESS(
                f"Replacement completed: {len(domains)} domains and "
                f"{len(items)} checklist items inserted. "
                f"Every remedial_suggestion is '{REMEDIAL_PLACEHOLDER}'."
            )
        )
        self.stdout.write(
            self.style.WARNING(
                "Excel checklist identifiers (e.g. A1) and Level values (L1/L2/L3) "
                "are not stored because the current ChecklistItem model has no "
                "dedicated fields for them. Add fields if these values must be "
                "persisted and exposed by the API."
            )
        )

    def _read_excel(self, excel_path, sheet_name):
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise CommandError(
                "openpyxl is required to read .xlsx files. Install it in your environment."
            ) from exc

        try:
            workbook = load_workbook(excel_path, read_only=True, data_only=True)
        except Exception as exc:
            raise CommandError(f"Could not open Excel workbook: {exc}") from exc

        if sheet_name not in workbook.sheetnames:
            raise CommandError(
                f"Worksheet '{sheet_name}' not found. Available sheets: "
                f"{', '.join(workbook.sheetnames)}"
            )

        worksheet = workbook[sheet_name]
        rows = list(worksheet.iter_rows(values_only=True))
        workbook.close()

        # Locate the actual header row instead of relying on a fixed row number.
        header_row_index = None
        for index, row in enumerate(rows):
            normalized = [str(value).strip() if value is not None else "" for value in row]
            if (
                "#" in normalized
                and "Compliance Area" in normalized
                and "Digital Personal Data Protection (DPDP) Act Chapter/Clause" in normalized
                and "Audit checklist / Question(s)" in normalized
            ):
                header_row_index = index
                headers = normalized
                break

        if header_row_index is None:
            raise CommandError(
                "Could not locate the expected checklist header row in the selected sheet."
            )

        col = {
            "identifier": headers.index("#"),
            "area": headers.index("Compliance Area"),
            "clause": headers.index(
                "Digital Personal Data Protection (DPDP) Act Chapter/Clause"
            ),
            "question": headers.index("Audit checklist / Question(s)"),
            "level": headers.index("Level") if "Level" in headers else None,
        }

        domains = []
        items = []
        current_domain = None

        for row_number, row in enumerate(
            rows[header_row_index + 1 :], start=header_row_index + 2
        ):
            values = list(row)
            values += [None] * max(0, len(headers) - len(values))

            identifier = values[col["identifier"]]
            area = values[col["area"]]
            clause = values[col["clause"]]
            question = values[col["question"]]
            level = values[col["level"]] if col["level"] is not None else None

            # A domain header row has a text identifier (e.g. "A"), its domain
            # title in Compliance Area, and no clause/question values.
            is_domain_header = (
                isinstance(identifier, str)
                and bool(identifier.strip())
                and bool(area)
                and not clause
                and not question
            )

            if is_domain_header:
                current_domain = str(area).strip()
                if current_domain not in domains:
                    domains.append(current_domain)
                continue

            # Checklist question rows have a numeric serial number, a checklist
            # identifier (e.g. A1) in Compliance Area, legal clause, and question.
            if (
                isinstance(identifier, (int, float))
                and area
                and clause
                and question
            ):
                if not current_domain:
                    raise CommandError(
                        f"Checklist row {row_number} appears before a domain heading."
                    )

                clause_text = str(clause).strip()
                question_text = str(question).strip()
                if len(clause_text) > 255:
                    raise CommandError(
                        f"Clause reference at Excel row {row_number} exceeds "
                        "ChecklistItem.clause max_length=255."
                    )

                items.append(
                    {
                        "domain": current_domain,
                        "identifier": str(area).strip(),
                        "clause": clause_text,
                        "description": question_text,
                        "level": str(level).strip() if level is not None else "",
                    }
                )

        if not domains or not items:
            raise CommandError(
                f"No checklist data was parsed from worksheet '{sheet_name}'."
            )

        # Ensure every parsed item points to a parsed domain.
        domain_names = set(domains)
        missing_domains = sorted(
            {item["domain"] for item in items if item["domain"] not in domain_names}
        )
        if missing_domains:
            raise CommandError(
                "Checklist items refer to unknown domain(s): "
                + ", ".join(missing_domains)
            )

        return domains, items
