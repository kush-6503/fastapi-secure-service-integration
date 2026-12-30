import os,time,uuid
import httpx,jwt,pytest
from common import make_token,SECRET,ISSUER,AUDIENCE
V=os.getenv('VENDOR_URL','http://127.0.0.1:8002')
O=os.getenv('ORDER_URL','http://127.0.0.1:8003')

def ready(url):
    for _ in range(25):
        try:
            if httpx.get(url+'/health',timeout=1).status_code==200:return
        except httpx.HTTPError:pass
        time.sleep(.2)
    raise RuntimeError('Service not ready: '+url)
@pytest.fixture(scope='module')
def endpoints():
    ready(V);ready(O)
    return V,O
@pytest.fixture
def auth():return {'Authorization':'Bearer '+make_token()}

def test_no_public_token_or_unauthenticated_access(endpoints):
    assert httpx.post(V+'/token').status_code==404
    assert httpx.get(V+'/vendors/1').status_code==401
    assert httpx.get(O+'/deliveries').status_code==401

def test_expired_and_bad_audience_rejected(endpoints):
    from datetime import datetime,timedelta,timezone
    bad=jwt.encode({'sub':'demo','iss':ISSUER,'aud':AUDIENCE,'exp':datetime.now(timezone.utc)-timedelta(seconds=5)},SECRET,algorithm='HS256')
    assert httpx.get(V+'/vendors/1',headers={'Authorization':'Bearer '+bad}).status_code==401
    bad2=jwt.encode({'sub':'demo','iss':ISSUER,'aud':'other','exp':datetime.now(timezone.utc)+timedelta(hours=1)},SECRET,algorithm='HS256')
    assert httpx.get(V+'/vendors/1',headers={'Authorization':'Bearer '+bad2}).status_code==401

def test_cross_service_and_idempotency(endpoints,auth):
    vendor=httpx.post(V+'/vendors',json={'name':'Test-'+uuid.uuid4().hex[:8],'contact':'test@example.com'},headers=auth)
    assert vendor.status_code==201,vendor.text
    vid=vendor.json()['id']
    key=uuid.uuid4().hex
    headers={**auth,'Idempotency-Key':key}
    missing=httpx.post(O+'/orders',json={'vendor_id':999999999,'sku':'X'},headers={**auth,'Idempotency-Key':uuid.uuid4().hex})
    assert missing.status_code==404
    payload={'vendor_id':vid,'sku':'SKU-100'}
    r=httpx.post(O+'/orders',json=payload,headers=headers)
    assert r.status_code==201,r.text
    again=httpx.post(O+'/orders',json=payload,headers=headers)
    assert again.status_code==201 and again.json()['deduplicated'] and again.json()['id']==r.json()['id']
    assert httpx.post(O+'/orders',json={**payload,'sku':'OTHER'},headers=headers).status_code==409
    assert httpx.post(O+'/orders',json=payload,headers=auth).status_code==400

def test_ssrf_rejected(endpoints,auth):
    headers={**auth,'Idempotency-Key':uuid.uuid4().hex}
    for endpoint in ('http://169.254.169.254/latest/meta-data/','http://127.0.0.1:1234/','https://unapproved.example.com/'):
        r=httpx.post(O+'/orders',json={'vendor_id':1,'sku':'X','webhook_url':endpoint},headers=headers)
        assert r.status_code==400,(endpoint,r.status_code,r.text)

def test_webhook_outbox_retry_and_delivery(endpoints,auth):
    import threading,subprocess,sys
    from http.server import HTTPServer,BaseHTTPRequestHandler
    calls=[]
    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            length=int(self.headers.get('Content-Length','0'))
            calls.append(self.rfile.read(length))
            self.send_response(503 if len(calls)<3 else 204)
            self.end_headers()
        def log_message(self,*a):pass
    server=HTTPServer(('127.0.0.1',8765),Receiver)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        vendor=httpx.post(V+'/vendors',json={'name':'Webhook Test','contact':'webhook@example.com'},headers=auth)
        assert vendor.status_code==201
        key=uuid.uuid4().hex
        payload={'vendor_id':vendor.json()['id'],'sku':'WEBHOOK','webhook_url':'http://127.0.0.1:8765/notification'}
        r=httpx.post(O+'/orders',json=payload,headers={**auth,'Idempotency-Key':key})
        assert r.status_code==201,r.text
        assert r.json()['webhook_status']=='pending'
        result=subprocess.run([sys.executable,'dispatch_worker.py'],capture_output=True,text=True,timeout=20)
        assert result.returncode==0,result.stderr
        found=[x for x in httpx.get(O+'/deliveries',headers=auth).json() if x['order_id']==r.json()['id']]
        assert len(found)==1 and found[0]['status']=='success' and found[0]['attempts']==3
        assert len(calls)==3
        again=httpx.post(O+'/orders',json=payload,headers={**auth,'Idempotency-Key':key})
        assert again.json()['deduplicated']
    finally:server.shutdown();server.server_close()

def test_webhook_persistent_failure(endpoints,auth):
    import threading,subprocess,sys
    from http.server import HTTPServer,BaseHTTPRequestHandler
    seen=[]
    class FailReceiver(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(True)
            self.send_response(503)
            self.end_headers()
        def log_message(self,*a):pass
    server=HTTPServer(('127.0.0.1',8765),FailReceiver)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        vendor=httpx.post(V+'/vendors',json={'name':'Failure Test','contact':'failure@example.com'},headers=auth)
        assert vendor.status_code==201
        r=httpx.post(O+'/orders',json={'vendor_id':vendor.json()['id'],'sku':'FAILED','webhook_url':'http://127.0.0.1:8765/fail'},headers={**auth,'Idempotency-Key':uuid.uuid4().hex})
        assert r.status_code==201
        worker=subprocess.run([sys.executable,'dispatch_worker.py'],capture_output=True,text=True,timeout=20)
        assert worker.returncode==0,worker.stderr
        found=[x for x in httpx.get(O+'/deliveries',headers=auth).json() if x['order_id']==r.json()['id']]
        assert len(found)==1 and found[0]['status']=='failed' and found[0]['attempts']==3 and found[0]['error']
        assert len(seen)==3
    finally:server.shutdown();server.server_close()
