"""고객 정보 유스케이스 구현."""

from uuid import UUID

from apps.admin.app.dtos.customer_dtos import (
    Customer,
    CustomerDetail,
    CustomerPage,
    CustomerRecord,
    RevealedEmail,
    RevealEmail,
)
from apps.admin.app.ports.input.customer_use_cases import GetCustomer, ListCustomers, RevealCustomerEmail
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.customer_reader import CustomerReader
from apps.admin.domain.errors import CustomerNotFound
from apps.admin.domain.value_objects.customer_cursor import CustomerCursor
from apps.admin.domain.value_objects.masked_email import mask_email

PAGE_SIZE = 50


def _masked(record: CustomerRecord) -> Customer:
    data = record.model_dump(exclude={"email"})
    return Customer(**data, email_masked=mask_email(record.email))


class ListCustomersService(ListCustomers):
    def __init__(self, reader: CustomerReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    def execute(self, cursor: str | None) -> CustomerPage:
        after = CustomerCursor.parse(cursor) if cursor else None
        rows = self._reader.page(after, PAGE_SIZE + 1, self._clock.now())
        page = rows[:PAGE_SIZE]
        last = page[-1] if len(rows) > PAGE_SIZE else None
        return CustomerPage(
            items=[_masked(r) for r in page],
            next_cursor=CustomerCursor(last.last_active_at, last.id).encode() if last else None,
        )


class GetCustomerService(GetCustomer):
    def __init__(self, reader: CustomerReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    def execute(self, user_id: UUID) -> CustomerDetail:
        record = self._reader.get(user_id, self._clock.now())
        if record is None:
            raise CustomerNotFound("사용자가 없어요")
        return CustomerDetail(customer=_masked(record), projects=self._reader.projects(user_id))


class RevealCustomerEmailService(RevealCustomerEmail):
    def __init__(self, reader: CustomerReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    def execute(self, command: RevealEmail) -> RevealedEmail:
        record = self._reader.get(command.user_id, self._clock.now())
        if record is None:
            raise CustomerNotFound("사용자가 없어요")
        return RevealedEmail(email=record.email)
