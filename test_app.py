import os,tempfile,io,json,unittest
from http.cookies import SimpleCookie
tmp=tempfile.TemporaryDirectory()
os.environ['TMNZ_DB_FILE']=tmp.name+'/test.sqlite3'
os.environ.pop('DATABASE_URL',None)
os.environ['TMNZ_PRODUCTION']='0'
import app
class Client:
 def __init__(self):self.cookie=''
 def request(self,path,body=None,origin=None):
  obj={}
  def start(status,headers):obj['status']=int(status.split()[0]);obj['headers']=dict(headers)
  p,_,q=path.partition('?');data=json.dumps(body).encode() if body is not None else b''
  env={'PATH_INFO':p,'QUERY_STRING':q,'REQUEST_METHOD':'POST' if body is not None else 'GET','CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(data)),'wsgi.input':io.BytesIO(data),'HTTP_COOKIE':self.cookie,'HTTP_HOST':'localhost','REMOTE_ADDR':'127.0.0.1'}
  if origin:env['HTTP_ORIGIN']=origin
  r=b''.join(app.application(env,start));c=obj['headers'].get('Set-Cookie')
  if c:self.cookie=c.split(';')[0]
  return obj['status'],json.loads(r) if obj['headers']['Content-Type'].startswith('application/json') else r
 def post(self,path,body):return self.request('/api/'+path,body)
 def get(self,path):return self.request('/api/'+path)
class Messenger(unittest.TestCase):
 def test_end_to_end(self):
  a,b,c=Client(),Client(),Client()
  self.assertEqual(a.request('/')[0],200)
  self.assertEqual(a.get('contacts')[0],401)
  for client,name in [(a,'alejandro'),(b,'tony'),(c,'tercero')]:
   self.assertEqual(client.post('register',{'username':name,'password':'a_long_test_password','name':name.title()})[0],200)
  self.assertEqual(c.post('register',{'username':'alejandro','password':'a_long_test_password','name':'Another'})[0],409)
  self.assertEqual(a.post('messages',{'with':'tony','kind':'text','body':'sin agregar'})[0],403)
  self.assertEqual(a.post('contacts',{'username':'tony'})[0],200)
  self.assertEqual(a.get('contacts')[1]['contacts'][0]['username'],'tony')
  b.post('logout',{})
  m=a.post('messages',{'with':'tony','kind':'text','body':'Hola Tony'})
  self.assertEqual(m[0],200)
  self.assertEqual(a.post('messages',{'with':'tony','kind':'asset','body':'e-like'})[0],200)
  self.assertEqual(a.post('messages',{'with':'tony','kind':'asset','body':'bad'})[0],400)
  self.assertEqual(c.get('messages?with=tony')[0],403)
  self.assertEqual(b.get('contacts')[0],401)
  self.assertEqual(b.post('login',{'username':'tony','password':'wrong'})[0],401)
  self.assertEqual(b.post('login',{'username':'tony','password':'a_long_test_password'})[0],200)
  self.assertEqual(b.get('contacts')[1]['contacts'][0]['unread'],2)
  msgs=b.get('messages?with=alejandro')[1]['messages']
  self.assertEqual([x['body'] for x in msgs],['Hola Tony','e-like'])
  self.assertTrue(all(not x['mine'] for x in msgs))
  self.assertEqual(b.post('read',{'with':'alejandro','upto':msgs[-1]['id']})[0],200)
  self.assertEqual(b.get('contacts')[1]['contacts'][0]['unread'],0)
  self.assertTrue(all(x['read_at'] for x in a.get('messages?with=tony')[1]['messages']))
  self.assertEqual(b.post('messages',{'with':'alejandro','kind':'asset','body':'s-win'})[0],200)
  self.assertEqual(a.get('messages?with=tony')[1]['messages'][-1]['body'],'s-win')
  self.assertEqual(a.request('/api/logout',{},origin='https://evil.example')[0],403)
  self.assertEqual(a.get('me')[1]['user']['username'],'alejandro')
  self.assertEqual(a.post('logout',{})[0],200)
  self.assertIsNone(a.get('me')[1]['user'])
  with app.DB() as db:
   self.assertNotEqual(db.one('SELECT password FROM users WHERE username=?',('alejandro',))['password'],'a_long_test_password')
   self.assertEqual(db.one('SELECT COUNT(*) AS n FROM messages')['n'],3)
if __name__=='__main__':unittest.main()
