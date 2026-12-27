from src.repository import laboratory as repo
from src.repository import visits as visits_repo
from src.repository import doctors as doctors_repo
from src.repository import employees as employee_repo

VALID_STATUSES = ('pending', 'in_progress', 'completed')

# normalize whitespace and return None if the value is missing or blank
def _clean_str(value):
    if value is None:
        return None
    text = ' '.join(str(value).split())
    return text if text else None

# validate that the given employee exists and holds the lab_tech role
def _validate_lab_tech(conn, employee_id):
    employee = employee_repo.get_employee_by_id(conn, employee_id)
    if employee is None:
        raise LookupError(f"Employee {employee_id} not found")
    if employee.get('employee_role') != 'lab_tech':
        raise ValueError("Employee must have the 'lab_tech' role")


# attach child lab results to a list of lab request dicts
def _attach_results(conn, requests):
    for req in requests:
        req['results'] = repo.get_lab_results_by_request_id(conn, req['lab_request_id']) or []
    return requests


# return all lab requests optionally filtered by status, visit_id, or doctor_id
def get_lab_requests(conn, status=None, visit_id=None, doctor_id=None):
    if status is not None and status not in VALID_STATUSES:
        raise ValueError("Status must be 'pending', 'in_progress', or 'completed'")
    requests = repo.get_all_lab_requests(
        conn,
        status=status,
        visit_id=visit_id,
        doctor_id=doctor_id,
    ) or []
    return _attach_results(conn, requests)


# return all lab requests for a specific visit or None if the visit does not exist
def get_visit_lab_requests(conn, visit_id):
    if visits_repo.get_visit_by_id(conn, visit_id) is None:
        return None
    requests = repo.get_all_lab_requests(conn, visit_id=visit_id) or []
    return _attach_results(conn, requests)


# fetch a single lab request along with its test results
def get_lab_request(conn, lab_request_id):
    lab_request = repo.get_lab_request_by_id(conn, lab_request_id)
    if lab_request is None:
        return None
    lab_request['results'] = repo.get_lab_results_by_request_id(conn, lab_request_id) or []
    return lab_request


# validate foreign keys and create a new lab request with its initial test rows
def add_lab_request(conn, visit_id, doctor_id, instructions, test_names):
    if visits_repo.get_visit_by_id(conn, visit_id) is None:
        raise LookupError(f"Visit {visit_id} not found")
    if doctors_repo.get_doctor_by_id(conn, doctor_id) is None:
        raise LookupError(f"Doctor {doctor_id} not found")

    cleaned_tests = [c for c in (_clean_str(name) for name in test_names) if c]
    if not cleaned_tests:
        raise ValueError("At least one test name is required")
    if any(len(name) > 150 for name in cleaned_tests):
        raise ValueError("Each test name must be 150 characters or fewer")

    lab_request_id = repo.create_lab_request(
        conn,
        visit_id=visit_id,
        doctor_id=doctor_id,
        instructions=_clean_str(instructions),
        test_names=cleaned_tests,
    )
    if lab_request_id is None:
        raise RuntimeError("Failed to create lab request")
    return get_lab_request(conn, lab_request_id)


# validate and update a lab request's workflow status
def set_lab_request_status(conn, lab_request_id, status):
    lab_request = repo.get_lab_request_by_id(conn, lab_request_id)
    if lab_request is None:
        return None
    if status not in VALID_STATUSES:
        raise ValueError("Status must be 'pending', 'in_progress', or 'completed'")
    if status == 'completed' and repo.count_unverified_results(conn, lab_request_id) > 0:
        raise ValueError("Cannot complete request while unverified results remain")
    if not repo.update_lab_request_status(conn, lab_request_id, status):
        raise RuntimeError("Failed to update lab request status")
    return get_lab_request(conn, lab_request_id)


# record or update lab test values and move pending requests to in_progress
def record_lab_result(conn, lab_result_id, result_value, unit, reference_range, comments, entered_by):
    result = repo.get_lab_result_by_id(conn, lab_result_id)
    if result is None:
        return None
    if bool(result['is_verified']):
        raise ValueError("Cannot edit a verified lab result")

    cleaned_value = _clean_str(result_value)
    if not cleaned_value:
        raise ValueError("Result value is required")
    _validate_lab_tech(conn, entered_by)

    if not repo.update_lab_result(
        conn,
        lab_result_id=lab_result_id,
        result_value=cleaned_value,
        unit=_clean_str(unit),
        reference_range=_clean_str(reference_range),
        comments=_clean_str(comments),
        entered_by=entered_by,
    ):
        raise RuntimeError("Failed to update lab result")

    parent = repo.get_lab_request_by_id(conn, result['lab_request_id'])
    if parent and parent['status'] == 'pending':
        repo.update_lab_request_status(conn, parent['lab_request_id'], 'in_progress')

    return repo.get_lab_result_by_id(conn, lab_result_id)


# verify a lab result and auto-complete the parent request when all tests are verified
def confirm_lab_result(conn, lab_result_id, verified_by):
    result = repo.get_lab_result_by_id(conn, lab_result_id)
    if result is None:
        return None
    if bool(result['is_verified']):
        raise ValueError("Lab result is already verified")
    if not result['result_value']:
        raise ValueError("Cannot verify a lab result without a result value")
    _validate_lab_tech(conn, verified_by)

    if not repo.verify_lab_result(conn, lab_result_id, verified_by):
        raise RuntimeError("Failed to verify lab result")

    if repo.count_unverified_results(conn, result['lab_request_id']) == 0:
        repo.update_lab_request_status(conn, result['lab_request_id'], 'completed')

    return repo.get_lab_result_by_id(conn, lab_result_id)