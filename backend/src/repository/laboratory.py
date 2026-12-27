LAB_REQUEST_SELECT = (
    'select r.lab_request_id, r.visit_id, v.patient_id, '
    'p.full_name as patient_name, r.doctor_id, '
    'de.full_name as doctor_name, d.specialty, '
    'r.instructions, r.status, r.created_at, r.updated_at '
    'from labrequest r '
    'join VISIT v on v.visit_id = r.visit_id '
    'join PATIENT p on p.patient_id = v.patient_id '
    'join DOCTOR d on d.doctor_id = r.doctor_id '
    'join EMPLOYEE de on de.employee_id = d.employee_id '
)

LAB_RESULT_SELECT = (
    'select res.lab_result_id, res.lab_request_id, res.test_name, '
    'res.result_value, res.unit, res.reference_range, res.comments, '
    'res.is_verified, res.entered_by, e1.full_name as entered_by_name, '
    'res.verified_by, e2.full_name as verified_by_name, '
    'res.verified_at, res.created_at '
    'from labresult res '
    'left join EMPLOYEE e1 on e1.employee_id = res.entered_by '
    'left join EMPLOYEE e2 on e2.employee_id = res.verified_by '
)

# return all lab requests optionally filtered by status, visit_id, or doctor_id
def get_all_lab_requests(conn, status=None, visit_id=None, doctor_id=None):
    query = LAB_REQUEST_SELECT
    conditions = []
    params = []
    if status:
        conditions.append('r.status = %s')
        params.append(status)
    if visit_id is not None:
        conditions.append('r.visit_id = %s')
        params.append(visit_id)
    if doctor_id is not None:
        conditions.append('r.doctor_id = %s')
        params.append(doctor_id)
    if conditions:
        query += 'where ' + ' and '.join(conditions) + ' '
    query += 'order by r.created_at desc'
    with conn.cursor(dictionary=True) as cur:
        cur.execute(query, tuple(params))
        return cur.fetchall()


# fetch a single lab request by lab_request_id
def get_lab_request_by_id(conn, lab_request_id):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(
            LAB_REQUEST_SELECT + 'where r.lab_request_id = %s',
            (lab_request_id,),
        )
        return cur.fetchone()


# create a lab request and its initial test rows in one transaction
def create_lab_request(conn, visit_id, doctor_id, instructions, test_names):
    try:
        with conn.cursor() as cur:
            cur.execute(
                'insert into labrequest (visit_id, doctor_id, instructions, status) '
                "values (%s, %s, %s, 'pending')",
                (visit_id, doctor_id, instructions),
            )
            lab_request_id = cur.lastrowid
            cur.executemany(
                'insert into labresult (lab_request_id, test_name) values (%s, %s)',
                [(lab_request_id, name) for name in test_names],
            )
        conn.commit()
        return lab_request_id
    except Exception:
        conn.rollback()
        return None


# update the workflow status of a lab request
def update_lab_request_status(conn, lab_request_id, status):
    try:
        with conn.cursor() as cur:
            cur.execute(
                'update labrequest set status = %s where lab_request_id = %s',
                (status, lab_request_id),
            )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False


# return all lab results belonging to a specific lab request
def get_lab_results_by_request_id(conn, lab_request_id):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(
            LAB_RESULT_SELECT + 'where res.lab_request_id = %s order by res.lab_result_id',
            (lab_request_id,),
        )
        return cur.fetchall()


# fetch a single lab result by lab_result_id
def get_lab_result_by_id(conn, lab_result_id):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(
            LAB_RESULT_SELECT + 'where res.lab_result_id = %s',
            (lab_result_id,),
        )
        return cur.fetchone()


# enter or update test measurements recorded by a lab technician
def update_lab_result(conn, lab_result_id, result_value, unit, reference_range, comments, entered_by):
    try:
        with conn.cursor() as cur:
            cur.execute(
                'update labresult '
                'set result_value = %s, unit = %s, reference_range = %s, '
                'comments = %s, entered_by = %s '
                'where lab_result_id = %s',
                (result_value, unit, reference_range, comments, entered_by, lab_result_id),
            )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False


# mark a lab result as verified by a lab technician
def verify_lab_result(conn, lab_result_id, verified_by):
    try:
        with conn.cursor() as cur:
            cur.execute(
                'update labresult '
                'set is_verified = 1, verified_by = %s, verified_at = now() '
                'where lab_result_id = %s',
                (verified_by, lab_result_id),
            )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False


# count how many results on a request are still unverified
def count_unverified_results(conn, lab_request_id):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(
            'select count(*) as remaining from labresult '
            'where lab_request_id = %s and is_verified = 0',
            (lab_request_id,),
        )
        row = cur.fetchone()
        return row['remaining'] if row else 0