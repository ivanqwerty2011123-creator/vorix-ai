"""YooKassa sandbox protocol helpers. No network calls, checkout or entitlements."""
from dataclasses import dataclass
import re
import uuid

# Demonstration amount only. Not a published tariff or a real purchase.
SANDBOX_AMOUNT='100.00'
SANDBOX_CURRENCY='RUB'
SANDBOX_RETURN_URL='https://vorix-ai.onrender.com/'
UUID_RE=re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')

@dataclass(frozen=True)
class SandboxOrder:
    order_id: str
    account_id: str

    def __post_init__(self):
        if not isinstance(self.order_id,str) or not UUID_RE.fullmatch(self.order_id):
            raise ValueError('invalid order ID')
        if not isinstance(self.account_id,str) or not re.fullmatch(r'owner|[0-9a-f]{32}',self.account_id):
            raise ValueError('invalid account ID')

def new_order(account_id):
    return SandboxOrder(str(uuid.uuid4()),account_id)

def create_payment_request(order):
    """Return idempotency key and request body, without sending anything."""
    return order.order_id, {
        'amount': {'value': SANDBOX_AMOUNT, 'currency': SANDBOX_CURRENCY},
        'capture': True,
        'confirmation': {'type': 'redirect', 'return_url': SANDBOX_RETURN_URL},
        'description': 'VELTRIX PRO sandbox test',
        'metadata': {'order_id': order.order_id},
    }

def verified_sandbox_success(order, expected_payment_id, payment):
    """Validate a payment fetched by a trusted server, never a browser/webhook body.

    Pure validation only: does not prove authenticity or grant a subscription.
    The future caller must obtain the payment via authenticated provider API,
    persist its ID on creation, and enforce exactly-once processing.
    """
    if not isinstance(expected_payment_id,str) or not UUID_RE.fullmatch(expected_payment_id):
        return False
    if not isinstance(payment,dict):
        return False
    if payment.get('id')!=expected_payment_id or payment.get('test') is not True:
        return False
    if payment.get('status')!='succeeded' or payment.get('paid') is not True:
        return False
    amount=payment.get('amount')
    metadata=payment.get('metadata')
    return (isinstance(amount,dict) and amount.get('value')==SANDBOX_AMOUNT
            and amount.get('currency')==SANDBOX_CURRENCY
            and isinstance(metadata,dict) and metadata.get('order_id')==order.order_id
            and payment.get('refunded_amount',{'value':'0.00','currency':'RUB'})=={'value':'0.00','currency':'RUB'})
