"""Offline sandbox protocol validation; never sends payment requests."""
import unittest
import uuid
from billing_sandbox import new_order,create_payment_request,verified_sandbox_success,SandboxOrder

class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.order=new_order('owner')
        self.payment_id=str(uuid.uuid4())
        self.payment={'id':self.payment_id,'test':True,'status':'succeeded','paid':True,
                      'amount':{'value':'100.00','currency':'RUB'},
                      'metadata':{'order_id':self.order.order_id}}

    def test_request_has_fixed_server_amount_and_stable_idempotency(self):
        key,body=create_payment_request(self.order)
        self.assertEqual(key,self.order.order_id)
        self.assertEqual(create_payment_request(self.order),(key,body))
        self.assertEqual(body['amount'],{'value':'100.00','currency':'RUB'})
        self.assertEqual(body['metadata'],{'order_id':self.order.order_id})
        self.assertNotEqual(new_order('owner').order_id,key)

    def test_valid_test_payment_only(self):
        self.assertTrue(verified_sandbox_success(self.order,self.payment_id,self.payment))
        for changes in [{'test':False},{'test':None},{'paid':False},{'paid':1},{'status':'pending'},
                        {'status':'canceled'},{'amount':{'value':'1.00','currency':'RUB'}},
                        {'amount':{'value':'100.00','currency':'USD'}},
                        {'metadata':{'order_id':str(uuid.uuid4())}},
                        {'id':str(uuid.uuid4())},{'refunded_amount':{'value':'1.00','currency':'RUB'}}]:
            with self.subTest(changes=changes):
                self.assertFalse(verified_sandbox_success(self.order,self.payment_id,{**self.payment,**changes}))

    def test_malformed_order_and_response(self):
        with self.assertRaises(ValueError):
            SandboxOrder('not-an-id','owner')
        with self.assertRaises(ValueError):
            new_order('invalid account')
        for payload in [None,[],{'amount':None},{}]:
            self.assertFalse(verified_sandbox_success(self.order,self.payment_id,payload))
        self.assertFalse(verified_sandbox_success(self.order,'invalid',self.payment))

if __name__=='__main__':
    unittest.main()
