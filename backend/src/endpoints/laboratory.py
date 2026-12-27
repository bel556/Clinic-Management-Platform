from fastapi import APIRouter, Depends, HTTPException, Query, status
from typing import Optional
from src.database.connection import get_connection
from src.schemas import (
    LabRequestCreate,
    LabRequestStatusUpdate,
    LabResultUpdate,
    LabResultVerify,
)
from src.services import laboratory_service

laboratory_router = APIRouter()

# return all lab requests for a given visit
@laboratory_router.get("/visits/{visit_id}/lab-requests")
def get_lab_requests_for_visit(
    visit_id: int,
    conn=Depends(get_connection),
):
    requests = laboratory_service.get_visit_lab_requests(conn, visit_id)
    if requests is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visit {visit_id} not found",
        )
    return requests


# create a new lab request with one or more tests for a given visit
@laboratory_router.post(
    "/visits/{visit_id}/lab-requests",
    status_code=status.HTTP_201_CREATED,
)
def create_lab_request_for_visit(
    visit_id: int,
    payload: LabRequestCreate,
    conn=Depends(get_connection),
):
    try:
        return laboratory_service.add_lab_request(
            conn,
            visit_id=visit_id,
            doctor_id=payload.doctor_id,
            instructions=payload.instructions,
            test_names=payload.test_names,
        )
    except LookupError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


# return lab requests optionally filtered by status, visit_id, or doctor_id
@laboratory_router.get("/lab-requests")
def list_lab_requests(
    status_filter: Optional[str] = Query(None, alias="status"),
    visit_id: Optional[int] = Query(None),
    doctor_id: Optional[int] = Query(None),
    conn=Depends(get_connection),
):
    try:
        return laboratory_service.get_lab_requests(
            conn,
            status=status_filter,
            visit_id=visit_id,
            doctor_id=doctor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


# fetch a single lab request along with its test results by ID
@laboratory_router.get("/lab-requests/{lab_request_id}")
def lab_request_detail(
    lab_request_id: int,
    conn=Depends(get_connection),
):
    lab_request = laboratory_service.get_lab_request(conn, lab_request_id)
    if lab_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lab request {lab_request_id} not found",
        )
    return lab_request


# update a lab request's workflow status
@laboratory_router.patch("/lab-requests/{lab_request_id}/status")
def update_lab_request_status(
    lab_request_id: int,
    payload: LabRequestStatusUpdate,
    conn=Depends(get_connection),
):
    try:
        updated = laboratory_service.set_lab_request_status(
            conn, lab_request_id, payload.status
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lab request {lab_request_id} not found",
        )
    return updated


# enter or update test measurements for a single lab result
@laboratory_router.patch("/lab-results/{lab_result_id}")
def update_lab_result(
    lab_result_id: int,
    payload: LabResultUpdate,
    conn=Depends(get_connection),
):
    try:
        updated = laboratory_service.record_lab_result(
            conn,
            lab_result_id=lab_result_id,
            result_value=payload.result_value,
            unit=payload.unit,
            reference_range=payload.reference_range,
            comments=payload.comments,
            entered_by=payload.entered_by,
        )
    except LookupError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lab result {lab_result_id} not found",
        )
    return updated


# mark a lab result as verified by a lab technician
@laboratory_router.patch("/lab-results/{lab_result_id}/verify")
def verify_lab_result(
    lab_result_id: int,
    payload: LabResultVerify,
    conn=Depends(get_connection),
):
    try:
        verified = laboratory_service.confirm_lab_result(
            conn, lab_result_id, payload.verified_by
        )
    except LookupError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
    if verified is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lab result {lab_result_id} not found",
        )
    return verified