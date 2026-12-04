import unittest
from unittest.mock import patch,Mock
from billing_sandbox import new_order
from billing_yookassa import SandboxClient,SandboxError

class YooKassaAdapterTests(unittest.TestCase):
    def setUp(self):
        self.order=new_order('owner')
        self.client=SandboxClient('123','test_dummy_key_not_real')
        self.pid='12345678-1234-4234-8234-123456789abc'
        self.payment={'id':self.pid,'test':True,'status':'succeeded','paid':True,
                      'amount':{'value':'100.00','currency':'RUB'},'metadata':{'order_id':self.order.order_id}}

    def reply(self,data,status=200):
        return Mock(status_code=status,json=Mock(return_value=data))

    @patch('billing_yookassa.requests.request')
    def test_create_and_verify(self,request):
        shop=self.reply({'test':True,'account_id':'123'})
        request.side_effect=[shop,self.reply(self.payment),shop,self.reply(self.payment)]
        self.assertEqual(self.client.create(self.order)['id'],self.pid)
        self.assertTrue(self.client.verify(self.order,self.pid))
        self.assertEqual(request.call_args_list[1].kwargs['headers']['Idempotence-Key'],self.order.order_id)
        self.assertFalse(request.call_args_list[1].kwargs['allow_redirects'])

    @patch('billing_yookassa.requests.request')
    def test_live_shop_never_creates_payment(self,request):
        request.return_value=self.reply({'test':False,'account_id':'123'})
        with self.assertRaises(SandboxError):
            self.client.create(self.order)
        request.assert_called_once()
        self.assertEqual(request.call_args.args[0],'GET')

    @patch('billing_yookassa.requests.request')
    def test_wrong_binding_and_redirect_rejected(self,request):
        shop=self.reply({'test':True,'account_id':'123'})
        request.side_effect=[shop,self.reply(dict(self.payment,test=False)),shop,self.reply({},302)]
        with self.assertRaises(SandboxError):
            self.client.create(self.order)
        with self.assertRaises(SandboxError):
            self.client.verify(self.order,self.pid)

    def test_live_credentials_rejected(self):
        with self.assertRaises(SandboxError):
            SandboxClient('123','live_dummy_key_not_real')
