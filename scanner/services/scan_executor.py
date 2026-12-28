from scanner.registry import SCANNERS



def execute_scan(scanner_key, target, scanner_options=None):

    scanner_function = SCANNERS.get(
        scanner_key
    )

    if not scanner_function:

        return {
            "status": "error",
            "findings": "Scanner not found"
        }

    if scanner_key == "personal_data_discovery_check":

        return scanner_function(
            target,
            scanner_options or {}
        )

    return scanner_function(target)
