import unittest
from billing_sandbox import new_order
import billing_rollypay as r

class RollyPaySandboxTests(unittest.TestCase):
    def setUp(self):
        self.order=new_order('owner')
        self.payment={'payment_id':'pay_fake123','order_id':self.order.order_id,
                      'amount':'100.00','payment_currency':'RUB','test':True,
                      'environment':'sandbox','status':'created',
                      'pay_url':'https://pay.rollypay.io/pay/tok_fake'}

    def test_request_always_test(self):
        body=r.create_test_request(self.order)
        self.assertIs(body['test'],True)
        self.assertEqual(body['order_id'],self.order.order_id)
        self.assertNotIn('customer_id',body)

    def test_creation(self):
        self.assertTrue(r.created_test_payment(self.order,self.payment))
        for url in ('http://pay.rollypay.io/pay/t','https://evil.example/pay/t',
                    'https://pay.rollypay.io@evil.example/pay/t',
                    'https://pay.rollypay.io/pay/t?x=y'):
            self.assertFalse(r.created_test_payment(self.order,dict(self.payment,pay_url=url)))

    def test_verification_fails_closed(self):
        paid=dict(self.payment,status='paid')
        self.assertTrue(r.verified_test_success(self.order,'pay_fake123',paid))
        for key,value in [('test',False),('test',1),('environment','prod'),
                          ('status','refunded'),('status','canceled'),('amount','1.00'),
                          ('payment_currency','EUR'),('order_id','wrong'),
                          ('payment_id','pay_other')]:
            self.assertFalse(r.verified_test_success(self.order,'pay_fake123',dict(paid,**{key:value})))
