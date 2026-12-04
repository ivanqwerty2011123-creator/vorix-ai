"""Sandbox-only YooKassa adapter; not exposed through any HTTP route."""
import re
import requests
from billing_sandbox import create_payment_request, verified_sandbox_success, UUID_RE, SANDBOX_AMOUNT, SANDBOX_CURRENCY

BASE='https://api.yookassa.ru/v3'

class SandboxError(Exception):
    pass

class SandboxClient:
    def __init__(self,shop_id,secret):
        if not isinstance(shop_id,str) or not re.fullmatch(r'[0-9]{1,20}',shop_id):
            raise SandboxError('Invalid shop ID')
        if not isinstance(secret,str) or not secret.startswith('test_') or len(secret)<12:
            raise SandboxError('Test credentials required')
        self._auth=(shop_id,secret)

    def _request(self,method,path,**kwargs):
        try:
            response=requests.request(method,BASE+path,auth=self._auth,timeout=(4,12),
                                      allow_redirects=False,**kwargs)
            if not 200<=response.status_code<300:
                raise SandboxError('Provider rejected request')
            data=response.json()
            if not isinstance(data,dict):
                raise SandboxError('Invalid provider response')
            return data
        except (requests.RequestException,ValueError):
            raise SandboxError('Provider unavailable') from None

    def _verify_shop(self):
        shop=self._request('GET','/me')
        if shop.get('test') is not True or str(shop.get('account_id'))!=self._auth[0]:
            raise SandboxError('Sandbox shop not verified')

    def create(self,order):
        self._verify_shop()
        key,body=create_payment_request(order)
        data=self._request('POST','/payments',headers={'Idempotence-Key':key},json=body)
        self._validate_payment(order,data)
        return data

    def _validate_payment(self,order,data):
        if data.get('test') is not True or not isinstance(data.get('id'),str) or not UUID_RE.fullmatch(data['id']):
            raise SandboxError('Invalid test payment')
        if data.get('amount')!={'value':SANDBOX_AMOUNT,'currency':SANDBOX_CURRENCY}:
            raise SandboxError('Incorrect amount')
        meta=data.get('metadata')
        if not isinstance(meta,dict) or meta.get('order_id')!=order.order_id:
            raise SandboxError('Incorrect order binding')

    def verify(self,order,payment_id):
        if not isinstance(payment_id,str) or not UUID_RE.fullmatch(payment_id):
            raise SandboxError('Invalid payment ID')
        self._verify_shop()
        data=self._request('GET','/payments/'+payment_id)
        self._validate_payment(order,data)
        return verified_sandbox_success(order,payment_id,data)
