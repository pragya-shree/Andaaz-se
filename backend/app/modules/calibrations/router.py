"""API endpoints for Andaaz Calibration Engine, Sensory Observations, and Cooking Events."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import DomainError
from app.core.http_errors import to_http_exception
from app.models.domain import User
from app.modules.auth.dependencies import get_current_user
from app.modules.calibrations.service import CalibrationService
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyRecipeRepository,
)
from app.schemas.calibration import (
    CalibrationCreateRequest,
    CalibrationResponse,
    CalibrationVerifyRequest,
    CookingEventCreateRequest,
    CookingEventResponse,
    MeasurementSampleAddRequest,
    SensoryObservationCreateRequest,
    SensoryObservationResponse,
)

router = APIRouter(tags=["calibrations"])


def _get_service(db: Session = Depends(get_db)) -> CalibrationService:
    return CalibrationService(
        families=SQLAlchemyFamilyRepository(db),
        recipes=SQLAlchemyRecipeRepository(db),
        db=db,
    )


@router.post(
    "/recipes/{recipe_id}/calibrations",
    response_model=CalibrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_calibration(
    recipe_id: str,
    payload: CalibrationCreateRequest,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> CalibrationResponse:
    try:
        return service.create_calibration(recipe_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/recipes/{recipe_id}/calibrations",
    response_model=list[CalibrationResponse],
)
def list_recipe_calibrations(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> list[CalibrationResponse]:
    try:
        return service.list_recipe_calibrations(recipe_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/families/{family_id}/calibrations",
    response_model=list[CalibrationResponse],
)
def list_family_calibrations(
    family_id: str,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> list[CalibrationResponse]:
    try:
        return service.list_family_calibrations(family_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/calibrations/{calibration_id}/measurements",
    response_model=CalibrationResponse,
)
def add_measurement_sample(
    calibration_id: str,
    payload: MeasurementSampleAddRequest,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> CalibrationResponse:
    try:
        return service.add_measurement_sample(calibration_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/calibrations/{calibration_id}/verify",
    response_model=CalibrationResponse,
)
def verify_calibration(
    calibration_id: str,
    payload: CalibrationVerifyRequest,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> CalibrationResponse:
    try:
        return service.verify_calibration(calibration_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/recipes/{recipe_id}/sensory-observations",
    response_model=SensoryObservationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_sensory_observation(
    recipe_id: str,
    payload: SensoryObservationCreateRequest,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> SensoryObservationResponse:
    try:
        return service.create_sensory_observation(recipe_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/recipes/{recipe_id}/sensory-observations",
    response_model=list[SensoryObservationResponse],
)
def list_sensory_observations(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> list[SensoryObservationResponse]:
    try:
        return service.list_sensory_observations(recipe_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/recipes/{recipe_id}/cooking-events",
    response_model=CookingEventResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_cooking_event(
    recipe_id: str,
    payload: CookingEventCreateRequest,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> CookingEventResponse:
    try:
        return service.create_cooking_event(recipe_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/recipes/{recipe_id}/cooking-events",
    response_model=list[CookingEventResponse],
)
def list_cooking_events(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    service: CalibrationService = Depends(_get_service),
) -> list[CookingEventResponse]:
    try:
        return service.list_cooking_events(recipe_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc
