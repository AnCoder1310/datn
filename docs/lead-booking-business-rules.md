# Lead and booking business rules

This document records the MVP rules used while the showroom, lead assignment and appointment flows are implemented on the existing Sales Copilot data model.

## Current system boundary

The existing system stores customers, conversations, messages, tasks and appointments in the Sales Copilot repository. Authentication supports `customer`, `advisor` and `manager` identities. Public test-drive requests may be anonymous, while authenticated customer requests are linked to the customer account. Each request creates a customer conversation plus follow-up task in one database transaction.

## MVP assumptions

- A customer selects a showroom before advisor matching. A free-form location is retained on the customer and appointment records.
- Showroom identity is stored in the normalized showroom and advisor-membership tables, while the selected address is retained on the customer and appointment for display.
- Assignment must use an active advisor eligible for the selected showroom. If no eligible advisor is available, the request remains unassigned and is visible to a manager.
- Availability is calculated from advisor working intervals, leave intervals and existing non-cancelled appointments. Tasks without an appointment interval do not block a booking.
- Appointment creation and reassignment run in one database transaction. A conflict is rejected with HTTP 409 and the existing assignment remains unchanged.
- A customer has one active owner at a time. Handoffs require an explicit manager or current-owner action and are recorded in the audit trail.
- Cancellation releases the time interval and keeps the appointment history. Rescheduling is modeled as an update with conflict validation.
- Customer-facing access must be scoped to the customer identity. Advisors can read and update owned leads. Managers can manage showroom, advisor, assignment and schedule records.

## State transitions

- Lead: `new` → `assigned` → `contacted` → `qualified` → `appointment` → `won` or `lost`.
- Appointment: `requested` → `confirmed` → `completed`, with `cancelled` as a terminal state.
- Assignment: `pending` → `active` → `transferred` or `closed`.

Invalid transitions must return a validation error and must not partially write related records.

## Concurrency

Booking and assignment operations must validate conflicts under the same database transaction that writes the record. The database must enforce a uniqueness or exclusion strategy for overlapping active appointments when the production database supports it. SQLite tests must exercise the same conflict path through a transaction-level check.

## Notification and audit

A successful assignment, confirmation, transfer, cancellation or reschedule emits an in-app notification and an audit record. Failed transactions emit neither. Notification delivery is best-effort after commit and must not make the booking transaction appear successful when the write failed.

## Production hardening checklist

- Managers create actual locations under **Showroom** and select their active advisors. Public booking shows active showrooms. Initial assignment uses the selected showroom, or the central pool when no showroom is requested.
- A new request costs 4 load points. The default capacity is 24 points per advisor. Managers can override capacity or pause intake. The eligible advisor with the lowest workload/capacity ratio receives the lead. Ties go to the advisor who has waited longest since receiving a lead, then to the stable advisor ID.
- Each existing customer contributes once. Closed/won customers contribute zero. Other customers use the first matching condition in this order: open test-drive request (4), negotiation or deposit (4), awaiting advisor or overdue work (3), scheduled appointment (2), new without a human message (3), awaiting customer (1), other active consultation (2).
- A selected showroom with no eligible space keeps its request in the assignment queue. Managers can select a recipient or retry automatic assignment through Showroom. A returning customer retains their owner. If that owner becomes inactive and the customer submits a new request, the queue also flags the case for explicit handover.
- The application creates `sales_assignment_settings` and `sales_assignment_queue` alongside the existing CRM tables without rewriting profiles or previous assignments. Queue entries are unique per customer, and assignment history uses the existing customer events table. PostgreSQL obtains a transaction advisory lock before picking or moving an owner. SQLite uses `BEGIN IMMEDIATE`.
- Add a database-level exclusion/overlap constraint for active appointments on PostgreSQL.
- Configure verified customer identity and notification delivery providers before exposing the public portal.
- Run the full backend test suite in an environment with the pinned Python dependencies installed.


## Current implementation

- A public test-drive request creates a follow-up and preserves the requested Vietnam-local time in the request. A signed-in customer keeps the existing CRM profile and owner on subsequent requests. Public clients receive confirmation without CRM identifiers.
- A showroom selection uses its active catalog ID. Routing gives qualified showroom advisors priority, then uses qualified intake elsewhere. Production without a qualified intake returns 503. The demo inbox is available in development.
- Official appointments reserve a time interval when the advisor creates or approves them. Manual scheduling, rescheduling, approval and transfer validate conflicts while holding transaction locks. Adjacent intervals are valid and cancelled appointments release the slot.
- The manager dashboard shows up to 25 customers with active online test-drive follow-ups or overdue work. Overdue means an active task has reached its end time or due date. Transfer requires an active, qualified recipient and uses the owner last seen by the manager to detect stale actions.
- `copilot_customer_events` is created by the existing SQLAlchemy schema initializer. The table keeps internal notes and later stage, ownership and agenda changes. Customer Workspace combines these records with saved chat, tasks and milestones.

## Deployment verification

- Give the schema initialization job permission to create the CRM event table and its index. Back up and rehearse startup against a staging copy before restarting application workers.
- Check historical records with `dedupe_key` beginning `public-test-drive:` and `item_type = 'appointment'`. Older versions generated a four-hour appointment automatically. Verify each historical slot with its advisor before correcting it.
- PostgreSQL appointment writers in the application share advisor-level transaction locks. Direct database writers must follow the same rule. PostgreSQL exclusion constraints, booking capacity per vehicle and showroom and advisor shift rules are still pending.
