from datetime import datetime, time, timedelta
from src.repository import operating_rooms as repo
from src.repository import doctors as doctors_repo
from src.repository import patients as patients_repo

UNSET = object()

# only doctors whose specialty is not listed here may book operating rooms (FR-DOC-07)
_NON_SPECIALIST_SPECIALTIES = {'general practice'}
# hours shown when listing free slots for a room on a given day
_DAY_START = time(8, 0)
_DAY_END = time(20, 0)
_MAX_DURATION_MINUTES = 24 * 60
_ROOM_BUSY_MESSAGE = 'Operating room is already booked for this period'


# normalize whitespace and return None if a value is missing or blank
def _clean_str(value):
    if value is None:
        return None
    text = ' '.join(str(value).split())
    return text if text else None


# drop timezone info so values compare with the naive datetimes stored in MySQL
def _naive(value):
    return value.replace(tzinfo=None) if value.tzinfo else value


# validate a start time and duration and return the matching naive start and end datetimes
def _compute_period(start_time, duration_minutes):
    if duration_minutes is None or duration_minutes <= 0:
        raise ValueError('Duration must be greater than zero')
    if duration_minutes > _MAX_DURATION_MINUTES:
        raise ValueError('Duration cannot exceed 24 hours')
    start = _naive(start_time)
    if start < datetime.now():
        raise ValueError('Operation cannot start in the past')
    return start, start + timedelta(minutes=duration_minutes)


# early, friendly overlap check; the repository's *_if_free functions repeat it under a
# room lock so two simultaneous requests can never both succeed
def _ensure_room_free(conn, room_id, start, end, exclude_block_id=None):
    if repo.find_overlapping_blocks(conn, room_id, start, end, exclude_block_id):
        raise ValueError(_ROOM_BUSY_MESSAGE)


# return all operating rooms
def get_rooms(conn):
    return repo.get_all_rooms(conn) or []


# fetch a single operating room by ID
def get_room(conn, room_id):
    return repo.get_room_by_id(conn, room_id)


# validate inputs and create a new operating room
def create_room(conn, room_name, room_type=None, status='available'):
    name = _clean_str(room_name)
    if not name:
        raise ValueError('Room name is required')
    if repo.get_room_by_name(conn, name):
        raise ValueError(f"Operating room '{name}' already exists")
    new_id = repo.create_room(conn, name, _clean_str(room_type), status or 'available')
    if new_id is None:
        raise RuntimeError('Failed to create operating room')
    return repo.get_room_by_id(conn, new_id)


# validate and update an operating room, keeping unchanged fields as they are
def update_room(conn, room_id, room_name=UNSET, room_type=UNSET, status=UNSET):
    current = repo.get_room_by_id(conn, room_id)
    if current is None:
        return None
    new_name = current['room_name'] if room_name is UNSET else _clean_str(room_name)
    if not new_name:
        raise ValueError('Room name is required')
    new_type = current['room_type'] if room_type is UNSET else _clean_str(room_type)
    new_status = current['status'] if status is UNSET else status
    if new_name.lower() != current['room_name'].lower():
        if repo.get_room_by_name(conn, new_name):
            raise ValueError(f"Operating room '{new_name}' already exists")
    if new_status != 'available' and repo.count_upcoming_blocks(conn, room_id) > 0:
        raise ValueError('Room has upcoming booked operations; cancel or move them first')
    if not repo.update_room(conn, room_id, new_name, new_type, new_status):
        raise RuntimeError('Failed to update operating room')
    return repo.get_room_by_id(conn, room_id)


# delete an operating room if it has no upcoming booked operations
def delete_room(conn, room_id):
    if repo.get_room_by_id(conn, room_id) is None:
        return None
    if repo.count_upcoming_blocks(conn, room_id) > 0:
        raise ValueError('Room has upcoming booked operations; cancel or move them first')
    if not repo.delete_room(conn, room_id):
        raise RuntimeError('Failed to delete operating room')
    return {'room_id': room_id, 'deleted': True}


# return operation blocks optionally filtered by room, doctor, day, or status
def get_blocks(conn, room_id=None, doctor_id=None, day=None, status=None):
    return repo.get_blocks(
        conn, room_id=room_id, doctor_id=doctor_id, day=day, status=status
    ) or []


# fetch a single operation block by ID
def get_block(conn, block_id):
    return repo.get_block_by_id(conn, block_id)


# return the free time slots and existing bookings of a room for one day
def get_room_availability(conn, room_id, day):
    room = repo.get_room_by_id(conn, room_id)
    if room is None:
        return None
    bookings = repo.get_blocks(conn, room_id=room_id, day=day, status='booked') or []
    window_start = datetime.combine(day, _DAY_START)
    window_end = datetime.combine(day, _DAY_END)
    free = []
    if room['status'] == 'available':
        cursor = window_start
        for b in bookings:
            if b['start_time'] > cursor:
                free.append((cursor, min(b['start_time'], window_end)))
            cursor = max(cursor, b['end_time'])
        if cursor < window_end:
            free.append((cursor, window_end))
        free = [(s, e) for s, e in free if s < e]
    return {
        'room': room,
        'day': day,
        'free_slots': [
            {'start': s, 'end': e, 'duration_minutes': int((e - s).total_seconds() // 60)}
            for s, e in free
        ],
        'bookings': bookings,
    }


# validate rules (room, specialist, patient, overlap) and book a room for an operation
def create_block(conn, room_id, doctor_id, patient_id, operation_type, start_time, duration_minutes):
    room = repo.get_room_by_id(conn, room_id)
    if room is None:
        raise LookupError(f'Operating room {room_id} not found')
    if room['status'] != 'available':
        raise ValueError('Operating room is not available for booking')
    doctor = doctors_repo.get_doctor_by_id(conn, doctor_id)
    if doctor is None:
        raise LookupError(f'Doctor {doctor_id} not found')
    if (doctor.get('specialty') or '').strip().lower() in _NON_SPECIALIST_SPECIALTIES:
        raise ValueError('Only specialist doctors can book operating rooms')
    if patients_repo.get_patient_by_id(conn, patient_id) is None:
        raise LookupError(f'Patient {patient_id} not found')
    op_type = _clean_str(operation_type)
    if not op_type:
        raise ValueError('Operation type is required')
    start, end = _compute_period(start_time, duration_minutes)
    _ensure_room_free(conn, room_id, start, end)
    new_id = repo.create_block_if_free(conn, room_id, doctor_id, patient_id, op_type, start, end)
    if new_id == repo.ROOM_BUSY:
        raise ValueError(_ROOM_BUSY_MESSAGE)
    if new_id is None:
        raise RuntimeError('Failed to book operating room')
    return repo.get_block_by_id(conn, new_id)


# reschedule or change a booked operation, re-checking room status and overlaps
def modify_block(conn, block_id, room_id=UNSET, operation_type=UNSET,
                 start_time=UNSET, duration_minutes=UNSET):
    current = repo.get_block_by_id(conn, block_id)
    if current is None:
        return None
    if current['status'] != 'booked':
        raise ValueError('Only booked operations can be modified')
    new_room_id = current['room_id'] if room_id is UNSET else room_id
    new_type = current['operation_type'] if operation_type is UNSET else _clean_str(operation_type)
    if not new_type:
        raise ValueError('Operation type is required')
    new_start = current['start_time'] if start_time is UNSET else start_time
    new_duration = current['duration_minutes'] if duration_minutes is UNSET else duration_minutes
    if new_room_id != current['room_id']:
        room = repo.get_room_by_id(conn, new_room_id)
        if room is None:
            raise LookupError(f'Operating room {new_room_id} not found')
        if room['status'] != 'available':
            raise ValueError('Operating room is not available for booking')
    start, end = _compute_period(new_start, new_duration)
    _ensure_room_free(conn, new_room_id, start, end, exclude_block_id=block_id)
    result = repo.update_block_if_free(conn, block_id, new_room_id, new_type, start, end)
    if result == repo.ROOM_BUSY:
        raise ValueError(_ROOM_BUSY_MESSAGE)
    if not result:
        raise RuntimeError('Failed to update operation')
    return repo.get_block_by_id(conn, block_id)


# cancel a booked operation so its time slot becomes free again
def cancel_block(conn, block_id):
    existing = repo.get_block_by_id(conn, block_id)
    if existing is None:
        return None
    if existing['status'] != 'booked':
        raise ValueError('Only booked operations can be cancelled')
    if not repo.set_block_status(conn, block_id, 'cancelled'):
        raise RuntimeError('Failed to cancel operation')
    return repo.get_block_by_id(conn, block_id)