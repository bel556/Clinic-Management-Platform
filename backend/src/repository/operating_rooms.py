# returned by the *_if_free functions when another booking already uses the period
ROOM_BUSY = 'room_busy'

ROOM_SELECT = (
    'select room_id, room_name, room_type, status '
    'from OPERATINGROOM '
)

BLOCK_SELECT = (
    'select b.block_id, b.operation_type, b.start_time, b.end_time, b.status, '
    'b.created_at, timestampdiff(minute, b.start_time, b.end_time) as duration_minutes, '
    'r.room_id, r.room_name, r.room_type, '
    'd.doctor_id, e.full_name as doctor_name, d.specialty, '
    'p.patient_id, p.full_name as patient_name '
    'from OPERATIONBLOCK b '
    'join OPERATINGROOM r on r.room_id = b.room_id '
    'join DOCTOR d on d.doctor_id = b.doctor_id '
    'join EMPLOYEE e on e.employee_id = d.employee_id '
    'join PATIENT p on p.patient_id = b.patient_id '
)


# return all operating rooms ordered by name
def get_all_rooms(conn):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(ROOM_SELECT + 'order by room_name')
        return cur.fetchall()


# fetch a single operating room by room ID
def get_room_by_id(conn, room_id):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(ROOM_SELECT + 'where room_id = %s', (room_id,))
        return cur.fetchone()


# fetch a single operating room by exact name (case-insensitive)
def get_room_by_name(conn, room_name):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(ROOM_SELECT + 'where room_name = %s', (room_name,))
        return cur.fetchone()


# insert a new operating room and return the new room ID
def create_room(conn, room_name, room_type, status):
    try:
        with conn.cursor() as cur:
            cur.execute(
                'insert into OPERATINGROOM(room_name,room_type,status) '
                'values(%s,%s,%s)', (room_name, room_type, status)
            )
        conn.commit()
        return cur.lastrowid
    except Exception:
        conn.rollback()
        return None


# update an existing operating room by room ID
def update_room(conn, room_id, room_name, room_type, status):
    try:
        with conn.cursor() as cur:
            cur.execute(
                'update OPERATINGROOM '
                'set room_name = %s, room_type = %s, status = %s '
                'where room_id = %s', (room_name, room_type, status, room_id)
            )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False


# delete an operating room by ID and return whether a row was removed
def delete_room(conn, room_id):
    try:
        with conn.cursor() as cur:
            cur.execute(
                'delete from OPERATINGROOM '
                'where room_id = %s', (room_id,)
            )
            if cur.rowcount == 0:
                conn.rollback()
                return False
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False


# count booked operations in a room that have not finished yet
def count_upcoming_blocks(conn, room_id):
    with conn.cursor() as cur:
        cur.execute(
            'select count(*) from OPERATIONBLOCK '
            "where room_id = %s and status = 'booked' and end_time > now()",
            (room_id,),
        )
        return cur.fetchone()[0]


# return operation blocks optionally filtered by room, doctor, day, or status ordered by start time
def get_blocks(conn, room_id=None, doctor_id=None, day=None, status=None):
    query = BLOCK_SELECT
    clauses = []
    params = []
    if room_id is not None:
        clauses.append('b.room_id = %s')
        params.append(room_id)
    if doctor_id is not None:
        clauses.append('b.doctor_id = %s')
        params.append(doctor_id)
    if day is not None:
        clauses.append('date(b.start_time) = %s')
        params.append(day)
    if status is not None:
        clauses.append('b.status = %s')
        params.append(status)
    if clauses:
        query += 'where ' + ' and '.join(clauses) + ' '
    query += 'order by b.start_time, b.block_id'
    with conn.cursor(dictionary=True) as cur:
        cur.execute(query, tuple(params))
        return cur.fetchall()


# fetch a single operation block with room, doctor, and patient details by ID
def get_block_by_id(conn, block_id):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(BLOCK_SELECT + 'where b.block_id = %s', (block_id,))
        return cur.fetchone()


# return booked blocks in a room that overlap the given period, optionally ignoring one block
def find_overlapping_blocks(conn, room_id, start_time, end_time, exclude_block_id=None):
    query = (
        'select block_id, start_time, end_time from OPERATIONBLOCK '
        "where room_id = %s and status = 'booked' "
        'and start_time < %s and end_time > %s '
    )
    params = [room_id, end_time, start_time]
    if exclude_block_id is not None:
        query += 'and block_id <> %s '
        params.append(exclude_block_id)
    with conn.cursor(dictionary=True) as cur:
        cur.execute(query, tuple(params))
        return cur.fetchall()


# lock the room row, then return whether no other booked block overlaps the period
# (the lock makes concurrent bookings for the same room wait, so the check cannot go stale)
def _lock_room_and_check_free(cur, room_id, start_time, end_time, exclude_block_id=None):
    cur.execute(
        'select room_id from OPERATINGROOM where room_id = %s for update', (room_id,)
    )
    if cur.fetchone() is None:
        return None
    query = (
        'select block_id from OPERATIONBLOCK '
        "where room_id = %s and status = 'booked' "
        'and start_time < %s and end_time > %s '
    )
    params = [room_id, end_time, start_time]
    if exclude_block_id is not None:
        query += 'and block_id <> %s '
        params.append(exclude_block_id)
    cur.execute(query, tuple(params))
    return cur.fetchone() is None


# atomically check the room is free and insert a new block; returns the new block ID,
# ROOM_BUSY when the period overlaps another booking, or None on failure
def create_block_if_free(conn, room_id, doctor_id, patient_id, operation_type, start_time, end_time):
    try:
        conn.start_transaction()
        with conn.cursor(dictionary=True) as cur:
            free = _lock_room_and_check_free(cur, room_id, start_time, end_time)
            if free is None:
                conn.rollback()
                return None
            if not free:
                conn.rollback()
                return ROOM_BUSY
            cur.execute(
                'insert into OPERATIONBLOCK(room_id,doctor_id,patient_id,operation_type,'
                'start_time,end_time) values(%s,%s,%s,%s,%s,%s)',
                (room_id, doctor_id, patient_id, operation_type, start_time, end_time),
            )
            new_id = cur.lastrowid
        conn.commit()
        return new_id
    except Exception:
        conn.rollback()
        return None


# atomically check the target room is free (ignoring this block) and update the block;
# returns True, ROOM_BUSY when the period overlaps another booking, or False on failure
def update_block_if_free(conn, block_id, room_id, operation_type, start_time, end_time):
    try:
        conn.start_transaction()
        with conn.cursor(dictionary=True) as cur:
            free = _lock_room_and_check_free(
                cur, room_id, start_time, end_time, exclude_block_id=block_id
            )
            if free is None:
                conn.rollback()
                return False
            if not free:
                conn.rollback()
                return ROOM_BUSY
            cur.execute(
                'update OPERATIONBLOCK '
                'set room_id = %s, operation_type = %s, start_time = %s, end_time = %s '
                'where block_id = %s',
                (room_id, operation_type, start_time, end_time, block_id),
            )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False


# set the status of an operation block and return whether a row was updated
def set_block_status(conn, block_id, status):
    try:
        with conn.cursor() as cur:
            cur.execute(
                'update OPERATIONBLOCK set status = %s '
                'where block_id = %s', (status, block_id)
            )
            if cur.rowcount == 0:
                conn.rollback()
                return False
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False