"""RollyPay sandbox protocol helpers only. No HTTP, billing or entitlement changes."""
from urllib.parse import urlsplit
from billing_sandbox import SandboxOrder, SANDBOX_AMOUNT, SANDBOX_CURRENCY

def create_test_request(order):
    if not isinstance(order, SandboxOrder):
        raise ValueError('invalid sandbox order')
    return {'amount': SANDBOX_AMOUNT, 'payment_currency': SANDBOX_CURRENCY,
            'order_id': order.order_id, 'description': 'VELTRIX PRO sandbox test',
            'test': True}

def valid_payment_id(value):
    return isinstance(value,str) and value.startswith('pay_') and 5<len(value)<=128 and value.isascii() and all(c.isalnum() or c in '_-' for c in value)

def valid_pay_url(value):
    if not isinstance(value,str) or len(value)>2048 or any(ord(c)<33 for c in value):
        return False
    try:
        u=urlsplit(value)
        return (u.scheme=='https' and u.netloc=='pay.rollypay.io'
                and u.path.startswith('/pay/') and len(u.path)>5
                and not u.query and not u.fragment and '\\' not in value)
    except ValueError:
        return False

def matches_test_payment(order, payment):
    return (isinstance(order,SandboxOrder) and isinstance(payment,dict)
            and payment.get('test') is True and payment.get('environment')=='sandbox'
            and payment.get('order_id')==order.order_id
            and payment.get('amount')==SANDBOX_AMOUNT
            and payment.get('payment_currency')==SANDBOX_CURRENCY
            and valid_payment_id(payment.get('payment_id')))

def created_test_payment(order,payment):
    return (matches_test_payment(order,payment)
            and payment.get('status')=='created'
            and valid_pay_url(payment.get('pay_url')))

def verified_test_success(order,expected_id,payment):
    """Call only with an authenticated API response, never a browser assertion.
    Successful test payments must never activate real subscriptions.
    """
    return (valid_payment_id(expected_id) and matches_test_payment(order,payment)
            and payment.get('payment_id')==expected_id
            and payment.get('status')=='paid')
