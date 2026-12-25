from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from src.database.connection import get_connection
from src.schemas import (
    OperatingRoomCreate,
    OperatingRoomUpdate,
    OperationBlockCreate,
    OperationBlockModify,
    BLOCK_STATUS,
)
from src.services import operating_room_service as service
from src.services.operating_room_service import UNSET

operating_room_router = APIRouter()


# return all operating rooms
@operating_room_router.get("/operating-rooms")
def list_rooms(conn=Depends(get_connection)):
    return service.get_rooms(conn)


# fetch a single operating room by room ID
@operating_room_router.get("/operating-rooms/{room_id}")
def room_detail(room_id: int, conn=Depends(get_connection)):
    room = service.get_room(conn, room_id)
    if room is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operating room not found",
        )
    return room


# create a new operating room
@operating_room_router.post("/operating-rooms", status_code=status.HTTP_201_CREATED)
def create_room(payload: OperatingRoomCreate, conn=Depends(get_connection)):
    try:
        return service.create_room(
            conn, payload.room_name, payload.room_type, payload.status
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


# update an operating room by room ID
@operating_room_router.patch("/operating-rooms/{room_id}")
def update_room(room_id: int, payload: OperatingRoomUpdate, conn=Depends(get_connection)):
    try:
        updated = service.update_room(
            conn,
            room_id,
            room_name=payload.room_name if payload.room_name is not None else UNSET,
            room_type=payload.room_type if payload.room_type is not None else UNSET,
            status=payload.status if payload.status is not None else UNSET,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operating room not found",
        )
    return updated


# delete an operating room by room ID
@operating_room_router.delete("/operating-rooms/{room_id}")
def delete_room(room_id: int, conn=Depends(get_connection)):
    try:
        result = service.delete_room(conn, room_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operating room not found",
        )
    return result


# return the free slots and existing bookings of a room for one day
@operating_room_router.get("/operating-rooms/{room_id}/availability")
def room_availability(
    room_id: int,
    day: date = Query(...),
    conn=Depends(get_connection),
):
    result = service.get_room_availability(conn, room_id, day)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operating room not found",
        )
    return result


# return operation blocks optionally filtered by room, doctor, day, or status
@operating_room_router.get("/operation-blocks")
def list_blocks(
    room_id: Optional[int] = Query(None),
    doctor_id: Optional[int] = Query(None),
    day: Optional[date] = Query(None),
    block_status: Optional[BLOCK_STATUS] = Query(None, alias="status"),
    conn=Depends(get_connection),
):
    return service.get_blocks(
        conn, room_id=room_id, doctor_id=doctor_id, day=day, status=block_status
    )


# fetch a single operation block by block ID
@operating_room_router.get("/operation-blocks/{block_id}")
def block_detail(block_id: int, conn=Depends(get_connection)):
    block = service.get_block(conn, block_id)
    if block is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operation block not found",
        )
    return block


# book an operating room for a patient's operation
@operating_room_router.post("/operation-blocks", status_code=status.HTTP_201_CREATED)
def create_block(payload: OperationBlockCreate, conn=Depends(get_connection)):
    try:
        return service.create_block(
            conn,
            payload.room_id,
            payload.doctor_id,
            payload.patient_id,
            payload.operation_type,
            payload.start_time,
            payload.duration_minutes,
        )
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


# reschedule or change a booked operation by block ID
@operating_room_router.patch("/operation-blocks/{block_id}")
def modify_block(block_id: int, payload: OperationBlockModify, conn=Depends(get_connection)):
    try:
        updated = service.modify_block(
            conn,
            block_id,
            room_id=payload.room_id if payload.room_id is not None else UNSET,
            operation_type=payload.operation_type
            if payload.operation_type is not None
            else UNSET,
            start_time=payload.start_time if payload.start_time is not None else UNSET,
            duration_minutes=payload.duration_minutes
            if payload.duration_minutes is not None
            else UNSET,
        )
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operation block not found",
        )
    return updated


# cancel a booked operation by block ID
@operating_room_router.patch("/operation-blocks/{block_id}/cancel")
def cancel_block(block_id: int, conn=Depends(get_connection)):
    try:
        cancelled = service.cancel_block(conn, block_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )
    if cancelled is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operation block not found",
        )
    return cancelled