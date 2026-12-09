"""Sales Copilot HTTP API - composition root.

The endpoints used to live in this single module. They are now split by role:

* ``backend.app.modules.admin.router``                - ``/sales-copilot/manager/*`` (manager)
* ``backend.app.modules.admin.showroom_router``       - ``/sales-copilot/showroom-manager/*`` (showroom manager)
* ``backend.app.modules.admin.schedule_router``       - ``/sales-copilot/manager/advisors/{id}/availability/*``
* ``backend.app.modules.advisor.router``              - CRM, agenda, conversations, customer intelligence
* ``backend.app.modules.customer.router``             - ``/sales-copilot/public/*``, ``/sales-copilot/customer/me/*``
* ``backend.app.modules.shared.notifications_router`` - ``/sales-copilot/notifications*``

URL paths, methods, schemas and the ``Sales Copilot`` tag are unchanged. The names below are
re-exported so existing imports (``from backend.app.api.sales_copilot import router``) keep working.
"""

from __future__ import annotations

from fastapi import APIRouter

from backend.app.core.permissions import (  # noqa: F401
    role_value,
)
from backend.app.modules.admin.dependencies import (  # noqa: F401
    _require_showroom_manager,
    _showroom_manager_scope,
    require_manager,
)
from backend.app.modules.admin.router import router as admin_router
from backend.app.modules.admin.schedule_router import router as schedule_router
from backend.app.modules.admin.schemas import (  # noqa: F401
    AdvisorIntakeSettings,
    ManagerCustomerContact,
    ManagerCustomerCreate,
    QueueAssignmentRequest,
    QueueShowroomRequest,
    ShowroomSettings,
)
from backend.app.modules.admin.services import (  # noqa: F401
    showroom_audit,
)
from backend.app.modules.admin.showroom_router import router as showroom_manager_router
from backend.app.modules.advisor.dependencies import (  # noqa: F401
    get_current_user,
    intelligence_store,
    require_conversation_access,
    require_qualified_advisor,
)
from backend.app.modules.advisor.router import router as advisor_router
from backend.app.modules.advisor.schemas import (  # noqa: F401
    AnalyzeRequest,
    CreateFollowupTaskRequest,
    CreatePersonalTaskRequest,
    CustomerNoteRequest,
    HistoryChatRequest,
    MilestoneConfirmation,
    ProfileFactRequest,
    ProposalChanges,
    ProposalReviewRequest,
    RescheduleAppointmentRequest,
    SalesChatRequest,
    TransferCustomerRequest,
    UpdateLeadStageRequest,
    UpdateTaskStatusRequest,
)
from backend.app.modules.customer.dependencies import (  # noqa: F401
    _portal,
    require_customer,
)
from backend.app.modules.customer.router import router as customer_router
from backend.app.modules.customer.schemas import (  # noqa: F401
    PortalBookingRequest,
    PortalContact,
    PortalHold,
    PortalModel,
    PortalReschedule,
    PortalSlot,
    PublicEnquiryRequest,
    PublicTestDriveRequest,
)
from backend.app.modules.customer.services import (  # noqa: F401
    _portal_assignment_result,
    _record_test_drive,
)
from backend.app.modules.shared.dependencies import (  # noqa: F401
    get_authenticated_identity,
)
from backend.app.modules.shared.http_errors import (  # noqa: F401
    appointment_conflict,
)
from backend.app.modules.shared.lead_assignment import (  # noqa: F401
    assignment_context,
)
from backend.app.modules.shared.notifications_router import router as notifications_router
from backend.app.modules.shared.schemas import (  # noqa: F401
    NotificationPreference,
    NotificationType,
)

router = APIRouter(prefix="/sales-copilot", tags=["Sales Copilot"])
router.include_router(schedule_router)
for role_router in (showroom_manager_router, admin_router, advisor_router, notifications_router, customer_router):
    router.include_router(role_router)
