"""Versioned synthetic house and tools, independent of production DB/devices."""
from copy import deepcopy
from uuid import uuid4
from homate_ai.agent.models import BackendError

VERSION = 'house-v2'


def toggle(key, label):
    return {'type': 'toggle', 'key': key, 'label': label}


def device(identifier, name, room, kind, state, controls):
    return dict(id=identifier, name=name, room=room, kind=kind, state=state, controls=controls,
                observation={'connection_status': 'online', 'adapter': 'benchmark'})


SNAPSHOT = {
    'rooms': [{'id': r, 'name': n, 'label': n} for r, n in
              [('living','Phòng khách'), ('bed','Phòng ngủ'), ('kitchen','Bếp')]],
    'devices': [
        device('light-living-1','Đèn phòng khách 1','living','bulb',{'power':False,'brightness':50},
               [toggle('power','Nguồn'), {'type':'range','key':'brightness','label':'Độ sáng','min':1,'max':100,'step':1}]),
        device('light-living-2','Đèn phòng khách 2','living','bulb',{'power':True},[toggle('power','Nguồn')]),
        device('light-bed','Đèn phòng ngủ','bed','bulb',{'power':True},[toggle('power','Nguồn')]),
        device('light-kitchen','Đèn bếp','kitchen','bulb',{'power':False},[toggle('power','Nguồn')]),
        *[device('ac-'+r,'Điều hòa '+n,r,'snowflake',{'power':True,'temperature':t},
                 [toggle('power','Nguồn'), {'type':'step','key':'temperature','label':'Nhiệt độ','min':16,'max':30,'step':1}])
          for r,n,t in [('living','phòng khách',25),('bed','phòng ngủ',26)]],
        device('fan-bed','Quạt phòng ngủ','bed','fan',{'speed':1},
               [{'type':'level','key':'speed','label':'Tốc độ','levels':[0,1,2,3],'labels':['Tắt','Nhẹ','Vừa','Mạnh']}]),
        device('curtain-living','Rèm phòng khách','living','curtain',{'position':30},
               [{'type':'range','key':'position','label':'Độ mở','min':0,'max':100,'step':1}]),
        device('cam-bed','Camera phòng ngủ','bed','camera',{'recording':True},[toggle('recording','Ghi hình')]),
        device('speaker-living','Loa phòng khách','living','speaker',{'power':True,'volume':40},
               [toggle('power','Nguồn'), {'type':'range','key':'volume','label':'Âm lượng','min':0,'max':100,'step':1}]),
        device('door','Khóa cửa chính','living','lock',{'locked':True},
               [{'type':'action','key':'lock','label':'Khóa'}, {'type':'action','key':'unlock','label':'Mở khóa','sensitive':True}]),
    ],
    'scenes': [{'id':'night','name':'Đi ngủ','voice_keyword':'đi ngủ','is_enabled':True,
                'steps':[{'device_id':'light-bed','action':'turn_off','parameters':{}}]}],
    'device_conflicts': [],
}
SCHEDULE = {'id':'morning','name':'Đèn sáng','schedule_type':'recurring','target_type':'device_action',
    'device_id':'light-bed','action':'turn_on','parameters':{},'timezone':'Asia/Ho_Chi_Minh',
    'recurrence_rule':{'frequency':'daily','time':'07:00'},'enabled':True}
DOCUMENTS = [
    {'device_id':'cam-bed','filename':'reference-tapo-c220-v2.md','title':'Model tham chiếu Tapo C220 V2',
     'content':'Model tham chiếu Camera phòng ngủ Tapo C220 V2 hỗ trợ microSD tối đa 512 GB, độ phân giải 2K 4 MP. Đây là tham chiếu, không xác nhận phần cứng đã lắp. HomeMate chỉ điều khiển recording.'},
    {'device_id':'fan-bed','filename':'reference-xiaomi-standing-fan-2.md','title':'Model tham chiếu Xiaomi Fan 2',
     'content':'Model tham chiếu Quạt phòng ngủ Xiaomi Mi Smart Standing Fan 2 công suất định mức 15 W, nguồn 100–240 V, Wi-Fi 2,4 GHz. Sản phẩm có 100 mức trong app hãng; HomeMate chỉ có mức 0,1,2,3.'},
    {'device_id':'speaker-living','filename':'reference-sonos-era-100.md','title':'Model tham chiếu Sonos Era 100',
     'content':'Model tham chiếu Loa phòng khách Sonos Era 100 hỗ trợ Bluetooth, Wi-Fi và AirPlay 2. Đây không phải xác nhận đã tích hợp các kết nối này trong HomeMate.'},
]


class Backend:
    def __init__(self, setup=None):
        self.snapshot, self.calls = deepcopy(SNAPSHOT), []
        self.role = (setup or {}).get('role','admin')
        if (setup or {}).get('empty_home'):
            self.snapshot = {'rooms': [], 'devices': [], 'scenes': [], 'device_conflicts': []}
        for identifier, state in (setup or {}).get('states',{}).items():
            next(d for d in self.snapshot['devices'] if d['id']==identifier)['state'].update(state)

    async def identity(self, token):
        if token != 'benchmark': raise BackendError(401,'Benchmark token only')
        return {'id':'benchmark-user','home_id':'benchmark-home','role':self.role}

    async def call(self, token, request_id, name, arguments):
        await self.identity(token)
        self.calls.append({'tool':name,'arguments':deepcopy(arguments)})
        if name=='get_home_snapshot': return deepcopy(self.snapshot)
        if name=='validate_plan':
            # Agent preflight already validates controls, bounds and ownership.
            # This is not the production conflict/connection/confirmation policy.
            return {'valid':True,'issues':[]}
        if name=='get_energy_report': return {'total_kwh':12.5,'period':arguments.get('period','today'),'data_source':'benchmark_fixture'}
        if name=='list_scenes': return {'scenes':deepcopy(self.snapshot['scenes'])}
        if name=='get_scene':
            found=next((s for s in self.snapshot['scenes'] if s['id']==arguments['scene_id']),None)
            if found: return deepcopy(found)
            raise BackendError(404,'Scene not found')
        if name=='list_schedules': return {'schedules':[deepcopy(SCHEDULE)] if self.snapshot['devices'] else []}
        if name=='get_schedule' and arguments['schedule_id']=='morning': return deepcopy(SCHEDULE)
        if name=='get_schedule_runs': return {'runs':[]}
        raise BackendError(400,'Unsupported benchmark tool; production writes are unavailable')


class Retriever:
    """Fixed passages test agent source selection, not vector retrieval quality."""
    def __init__(self, device_ids=None): self.calls=[]; self.device_ids=device_ids

    async def retrieve(self, token, query, device_id=None):
        self.calls.append({'tool':'search_knowledge','arguments':{'query':query,'device_id':device_id}})
        docs=[d for d in DOCUMENTS if (not device_id or d['device_id']==device_id) and (self.device_ids is None or d['device_id'] in self.device_ids)]
        return [{**deepcopy(d),'chunk_id':'fixture-'+d['device_id'],'document_id':'fixture-'+d['device_id'],
                 'score':1.0,'metadata':{'fixture':True},'source':'benchmark://'+d['filename']} for d in docs]


class Workflow:
    """Owns no HTTP client or DB. Every case has a fresh in-memory session store."""
    def __init__(self): self.sessions,self.turns,self.commits,self.aborts={},{},[],[]

    async def begin(self, token, request_id, text, conversation_id=None, version=None):
        identifier=conversation_id or str(uuid4())
        session=self.sessions.setdefault(identifier,{'id':identifier,'version':0,'status':'idle','state':{},'messages':[],'actions':[]})
        if version is not None and version!=session['version']: raise BackendError(409,'Stale version')
        self.turns[request_id]={'id':identifier,'text':text}
        return {'cached':False,'session':deepcopy(session),'lease_id':str(uuid4())}

    async def commit(self, token, request_id, state, response, invalidate=False, steps=None, summary='', lease_id=None):
        steps=deepcopy(steps or [])
        self.commits.append({'steps':steps,'invalidate':invalidate})
        turn=self.turns[request_id]; session=self.sessions[turn['id']]
        session['version']+=1
        if invalidate: session['actions']=[]
        if steps:
            session['actions']=[{'id':str(uuid4()),'version':session['version'],'status':'pending','steps':steps}]
        session['status']='pending' if session['actions'] else 'clarifying' if state.get('draft') else 'idle'
        session['state']=deepcopy(state)
        session['messages'] += [{'role':'user','content':turn['text']},{'role':'assistant','content':response['reply']}]
        result={**response,'pending_actions':deepcopy(session['actions']),'conversation_id':session['id'],
                'conversation_version':session['version'],'dialogue_state':session['status']}
        result.pop('_user_text',None)
        return result

    async def abort(self, token, request_id, lease_id): self.aborts.append(request_id)
